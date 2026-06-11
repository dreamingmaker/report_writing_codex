#!/usr/bin/env python3
"""fetch_public_source.py — 리서처 헬퍼 스크립트.

리서처가 외부 1차 자료를 수집할 때 사용하는 표준 도구.

기능
----
1. URL → 원문을 `00_sources/_external/<source_id>.<ext>`에 저장
2. SHA256 해시 계산
3. `external_sources_inventory.json` 자동 갱신 (append)
4. `02_agent_notes/agent_messages.jsonl` 자동 기록 (kind=decision, kind=deliverable)
5. 표준 출력으로 JSON 결과 반환 (다른 도구에서 파이프 가능)

사용 예
-------
    python fetch_public_source.py \\
        --report-dir "D:/.../난임지원제도_불편사항_개선방안" \\
        --url "https://kostat.go.kr/board.es?mid=..." \\
        --source-id "src_kostat_2023_fertility" \\
        --category statistics \\
        --publisher "통계청" \\
        --reference-date 2024-02-28 \\
        --trust-level verified \\
        --title "2023년 인구동향조사 출생·사망 통계" \\
        --ssot-key stats_fertility_2023

기본 동작
---------
- HTTPS GET 요청 (urllib 표준 라이브러리).
- 응답 Content-Type 기반으로 확장자 결정 (.html/.pdf/.json/.txt).
- 한 번에 1개 URL 처리. 여러 개는 호출자(리서처)가 반복 호출.

주의
----
- 본 스크립트는 네트워크 fetch만 담당. 실제 자료 해석은 리서처가 수행.
- WebSearch·korean-law MCP는 별도 도구로 호출 (본 스크립트는 직접 URL 접근만).
- fetch 실패 시 `<source_id>.fetch_failed.json`을 저장하고 exit code 2.

호환
----
- Python 3.8+
- 표준 라이브러리만 사용 (urllib, hashlib, json, argparse, datetime, mimetypes).
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import hashlib
import json
import mimetypes
import os
import re
import ssl
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

_EXT_BY_CT = {
    "text/html": ".html",
    "application/xhtml+xml": ".html",
    "application/pdf": ".pdf",
    "application/json": ".json",
    "text/plain": ".txt",
    "text/csv": ".csv",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/zip": ".zip",
}

_USER_AGENT = "Researcher-Agent/1.0 (+https://example.local; for public source verification)"

# DATA-011 SoR (P-028): 한글 식별자 허용. 영문/숫자/한글/언더스코어/하이픈만.
_SOURCE_ID_RE = re.compile(r"^[\w가-힣\-]+$", re.UNICODE)


def _safe_url(url: str) -> str:
    """DATA-011 SoR (P-028): 한글 path/query 포함 URL을 percent-encoding.

    한글 ASCII 영역만 그대로 두고 비-ASCII 문자를 UTF-8 percent-encoding.
    이미 인코딩된 URL은 멱등 (quote는 이미 %로 시작하는 시퀀스를 재인코딩 안 함).
    """
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError:
        return url
    safe_path = urllib.parse.quote(parsed.path, safe="/-_.~%:@!$&'()*+,;=")
    safe_query = urllib.parse.quote(parsed.query, safe="=&-_.~%:@!$'()*+,;/")
    safe_fragment = urllib.parse.quote(parsed.fragment, safe="-_.~%:@!$&'()*+,;=/?")
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, safe_path, safe_query, safe_fragment))


def _now_iso() -> str:
    """ISO 8601 timestamp 생성 (provenance_schema.md:41 SoR).

    external_fetched_at 등 provenance 필드에 사용. 자연어("오늘"/"방금") 금지.
    SHARED-052: append_agent_note._validate_iso8601이 동일 형식 강제.
    """
    return _dt.datetime.now(_dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def _pick_ext(content_type: str, fallback_url: str) -> str:
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct in _EXT_BY_CT:
        return _EXT_BY_CT[ct]
    guess = mimetypes.guess_extension(ct) if ct else None
    if guess:
        return guess
    base = fallback_url.split("?")[0]
    if "." in base.rsplit("/", 1)[-1]:
        return "." + base.rsplit(".", 1)[-1].lower()
    return ".bin"


def _ensure_report_dirs(report_dir: str) -> dict:
    paths = {
        "external_dir": os.path.join(report_dir, "00_sources", "_external"),
        "notes_dir": os.path.join(report_dir, "02_agent_notes"),
    }
    for p in paths.values():
        os.makedirs(p, exist_ok=True)
    paths["inventory"] = os.path.join(paths["notes_dir"], "external_sources_inventory.json")
    paths["messages"] = os.path.join(paths["notes_dir"], "agent_messages.jsonl")
    paths["trace"] = os.path.join(paths["notes_dir"], "researcher_external_trace.json")
    return paths


def _load_json(path: str, default):
    """ORCH-035 SoR: OSError/JSONDecodeError 시 stderr warning + default 반환."""
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        sys.stderr.write(
            f"⚠ JSON 로드 실패: {path} ({type(exc).__name__}: {exc}) — default 반환\n"
        )
        return default


def _save_json(path: str, data) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _append_jsonl(path: str, obj) -> None:
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def _event_id(actor: str, ts: str) -> str:
    return f"evt_{ts}_{actor}"


def _log_message(messages_path: str, kind: str, subject: str, refs: dict, summary: str,
                 basis: str = "", from_agent: str = "리서처") -> str:
    """DATA-051 SoR: from_agent 명시 전달. 기본 '리서처', 작성자/팩트체커 직접 호출 시 override."""
    ts = _now_iso()
    eid = _event_id(from_agent, ts.replace(":", ""))
    obj = {
        "ts": ts,
        "from": from_agent,
        "to": "오케스트레이터",
        "kind": kind,
        "subject": subject,
        "refs": refs,
        "summary": summary,
        "decision_basis": basis,
        "event_id": eid,
    }
    _append_jsonl(messages_path, obj)
    return eid


def _build_ssl_context(insecure: bool = False) -> tuple[ssl.SSLContext, str]:
    """SSL 컨텍스트 생성 (v13+ IMP-003).

    1차: certifi 인증서 번들로 검증 (Windows 시스템 저장소 오래된 경우 해결)
    2차: 사용자가 --insecure 명시한 경우만 검증 우회

    반환: (ctx, mode) — mode는 trace 기록용 ('certifi'/'system'/'insecure')
    """
    if insecure:
        ctx = ssl._create_unverified_context()
        return ctx, "insecure"
    try:
        import certifi  # type: ignore
        ctx = ssl.create_default_context(cafile=certifi.where())
        return ctx, "certifi"
    except ImportError:
        ctx = ssl.create_default_context()
        return ctx, "system"


def _detect_encoding(content_type: str, body: bytes = b"") -> str:
    """DATA-012 SoR: Content-Type 헤더에서 charset 추출 + HTML meta fallback.

    1. Content-Type charset=cp949/euc-kr/utf-8 ...→ 정규화 후 반환.
    2. 헤더에 charset 없으면 HTML <meta charset=...> 또는 <meta http-equiv> 1차 검사.
    3. 최종 폴백: utf-8.
    보존본은 bytes 그대로 저장하고 본 헬퍼가 반환한 인코딩은 entry["detected_encoding"]에 기록.
    후속 에이전트(작성자/팩트체커 등)가 디코딩 시 본 값 참조.
    """
    ct = content_type or ""
    m = re.search(r"charset\s*=\s*([\w\-]+)", ct, re.IGNORECASE)
    if m:
        enc = m.group(1).lower().strip()
        # 정규화: ms949/x-windows-949 → cp949, ks_c_5601-1987 → euc-kr
        if enc in ("ms949", "x-windows-949", "windows-949"):
            return "cp949"
        if enc in ("ks_c_5601-1987", "ksc5601", "ksc_5601"):
            return "euc-kr"
        return enc
    # HTML <meta> fallback (앞 4KB만 스캔 — 안전)
    head = body[:4096] if body else b""
    try:
        head_str = head.decode("ascii", errors="ignore").lower()
        m2 = re.search(r'<meta[^>]+charset\s*=\s*["\']?\s*([\w\-]+)', head_str)
        if m2:
            enc = m2.group(1).lower().strip()
            if enc in ("ms949", "x-windows-949", "windows-949"):
                return "cp949"
            if enc in ("ks_c_5601-1987", "ksc5601", "ksc_5601"):
                return "euc-kr"
            return enc
    except (UnicodeDecodeError, AttributeError):
        pass
    return "utf-8"


# DATA-031 SoR: 큰 응답 메모리 오버플로 방지.
# Content-Length 사전 검사 + chunk streaming (64KB)으로 점진 누적.
# 기본 max-bytes 100MB. 초과 시 RuntimeError로 즉시 중단.
_DEFAULT_MAX_BYTES = 100 * 1024 * 1024  # 100 MB
_CHUNK_SIZE = 64 * 1024  # 64 KB


def _read_with_limit(resp, max_bytes: int) -> bytes:
    """resp를 64KB chunk로 streaming read하면서 max_bytes 초과 시 중단.

    DATA-031 SoR: 메모리 오버플로 방지. resp.read() 단순 호출 대신 사용.
    """
    buf = bytearray()
    while True:
        chunk = resp.read(_CHUNK_SIZE)
        if not chunk:
            break
        buf.extend(chunk)
        if len(buf) > max_bytes:
            raise RuntimeError(
                f"응답 크기 max-bytes 초과 (>{max_bytes:,} bytes, 누적={len(buf):,}). "
                f"(DATA-031) --max-bytes 조정 또는 대상 URL 재검토 권장."
            )
    return bytes(buf)


def _check_robots_allowed(url: str, user_agent: str) -> bool:
    """DATA-052 SoR: robots.txt 검사. 차단 시 False, 허용/오류 시 True.

    robots.txt가 없거나 fetch 오류일 경우 보수적으로 True 반환(차단 안함).
    명시적 Disallow일 때만 False 반환. urllib.robotparser 사용.
    """
    try:
        from urllib import robotparser
        from urllib.parse import urlsplit
        parts = urlsplit(url)
        if not parts.scheme or not parts.netloc:
            return True
        robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
        rp = robotparser.RobotFileParser()
        rp.set_url(robots_url)
        rp.read()
        return rp.can_fetch(user_agent, url)
    except Exception:
        # robots.txt 미존재/오류 → 허용 (보수적)
        return True


def _fetch(url: str, timeout: int = 30, insecure: bool = False,
           allow_insecure_retry: bool = False,
           max_bytes: int = _DEFAULT_MAX_BYTES,
           user_agent: str = None) -> tuple[bytes, str, int, str, str, str]:
    """URL fetch.

    DATA-011 SoR: 한글 URL 자동 인코딩 (`_safe_url`).
    DATA-014 SoR: SSL 인증서 오류 시 `allow_insecure_retry`면 검증 우회 재시도.
    DATA-031 SoR: Content-Length 사전 검사 + streaming(64KB) + max_bytes 초과 시 중단.
    DATA-052 SoR: user_agent 인자로 User-Agent 헤더 override. 기본은 _USER_AGENT.

    반환: (data, ct, status, final_url, ssl_mode, warning).
    """
    safe = _safe_url(url)
    ua = user_agent or _USER_AGENT
    req = urllib.request.Request(safe, headers={"User-Agent": ua, "Accept": "*/*"})
    ctx, ssl_mode = _build_ssl_context(insecure=insecure)
    warning = ""
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            # DATA-031: Content-Length 사전 검사
            cl_raw = resp.headers.get("Content-Length")
            if cl_raw and cl_raw.isdigit() and int(cl_raw) > max_bytes:
                raise RuntimeError(
                    f"Content-Length={int(cl_raw):,} bytes > max-bytes={max_bytes:,}. "
                    f"(DATA-031) 다운로드 거부."
                )
            data = _read_with_limit(resp, max_bytes)
            ct = resp.headers.get("Content-Type", "")
            status = resp.status
            final_url = resp.geturl()
    except (ssl.SSLError, urllib.error.URLError) as e:
        # DATA-014 SoR: SSL 관련 URLError(SSL: CERT...)에 한해 fallback 시도
        ssl_related = isinstance(e, ssl.SSLError) or (
            isinstance(e, urllib.error.URLError) and "SSL" in str(e.reason if hasattr(e, "reason") else e)
        )
        if not (allow_insecure_retry and ssl_related and not insecure):
            raise
        print(f"⚠ SSL 인증 오류로 insecure 재시도 (DATA-014): {safe} | err={e}", file=sys.stderr)
        insecure_ctx = ssl._create_unverified_context()
        with urllib.request.urlopen(req, timeout=timeout, context=insecure_ctx) as resp:
            cl_raw = resp.headers.get("Content-Length")
            if cl_raw and cl_raw.isdigit() and int(cl_raw) > max_bytes:
                raise RuntimeError(
                    f"Content-Length={int(cl_raw):,} bytes > max-bytes={max_bytes:,}. "
                    f"(DATA-031) 다운로드 거부."
                )
            data = _read_with_limit(resp, max_bytes)
            ct = resp.headers.get("Content-Type", "")
            status = resp.status
            final_url = resp.geturl()
        ssl_mode = "insecure_retry"
        warning = f"SSL 인증 검증 실패 후 insecure 재시도 성공: {e}"
    return data, ct, status, final_url, ssl_mode, warning


# DATA-016 SoR (P-006 + P-018): inventory race condition 방지.
# OS-native advisory lock + tempfile atomic replace.

def _os_lock(file_handle):
    """append_agent_message._os_lock와 동일 패턴 (P-006 SoR fallback)."""
    if sys.platform == "win32":
        import msvcrt
        try:
            msvcrt.locking(file_handle.fileno(), msvcrt.LK_LOCK, 1)
        except OSError:
            pass
    else:
        import fcntl
        fcntl.flock(file_handle.fileno(), fcntl.LOCK_EX)


def _os_unlock(file_handle):
    if sys.platform == "win32":
        import msvcrt
        try:
            msvcrt.locking(file_handle.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
    else:
        import fcntl
        fcntl.flock(file_handle.fileno(), fcntl.LOCK_UN)


@contextlib.contextmanager
def _file_lock(target_path: str):
    """DATA-016: target_path.lock 파일에 OS-native advisory lock."""
    lock_path = target_path + ".lock"
    os.makedirs(os.path.dirname(lock_path) or ".", exist_ok=True)
    lf = open(lock_path, "a+", encoding="utf-8")
    try:
        _os_lock(lf)
        try:
            yield
        finally:
            _os_unlock(lf)
    finally:
        try:
            lf.close()
        except OSError:
            pass


def _atomic_write_json(path: str, data) -> None:
    """tempfile + fsync + os.replace 원자적 쓰기 (P-018 SoR)."""
    dir_ = os.path.dirname(path) or "."
    os.makedirs(dir_, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dir_, prefix=".tmp_inv_", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _update_inventory(inv_path: str, entry: dict) -> None:
    """DATA-016 SoR: file lock + atomic write로 race condition 방지."""
    with _file_lock(inv_path):
        inv = _load_json(inv_path, {"external_sources": [], "created_at": _now_iso()[:10], "created_by": "리서처"})
        # dedup by source_id
        inv["external_sources"] = [e for e in inv.get("external_sources", []) if e.get("source_id") != entry["source_id"]]
        inv["external_sources"].append(entry)
        inv["updated_at"] = _now_iso()
        _atomic_write_json(inv_path, inv)


def _find_entry(inv_path: str, source_id: str) -> dict | None:
    """DATA-015 SoR: 기존 inventory에서 source_id 매칭 entry 검색 (재시도 attempt_count 증가용)."""
    if not os.path.exists(inv_path):
        return None
    inv = _load_json(inv_path, {})
    for e in inv.get("external_sources", []):
        if e.get("source_id") == source_id:
            return e
    return None


# DATA-015 SoR: 재시도 한계 (3회 초과 시 자동 user_question 발의 권고).
_FETCH_MAX_ATTEMPTS = 3

# DATA-017 SoR: 24시간 캐시 윈도우 (researcher_external_trace.json 기반).
# 동일 URL 재요청 시 trace 이력의 local_path 재사용 → 외부 호출 절감.
_CACHE_WINDOW_HOURS = 24


def _check_recent_fetch(report_dir: str, url: str, cache_window_hours: int = _CACHE_WINDOW_HOURS):
    """DATA-017 SoR: 24시간 이내 동일 URL 호출이 있으면 local_path 재사용.

    researcher_external_trace.json의 calls[]을 역순으로 스캔, 동일 URL 발견 시
    파일이 실재하면 그 local_path(상대 경로)를 반환. 캐시 hit 없으면 None.

    - 비교 키: 정확히 동일 URL 문자열 (`_safe_url` 정규화 후 매칭).
    - ts는 _now_iso 포맷(ISO 8601 timezone aware) 기반.
    """
    trace_path = os.path.join(report_dir, "02_agent_notes", "researcher_external_trace.json")
    if not os.path.exists(trace_path):
        return None
    try:
        with open(trace_path, "r", encoding="utf-8") as f:
            trace = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None
    cutoff = _dt.datetime.now(_dt.timezone.utc).astimezone() - _dt.timedelta(hours=cache_window_hours)
    target = _safe_url(url)
    for entry in reversed(trace.get("calls", []) or []):
        entry_url = entry.get("url") or ""
        if not entry_url:
            continue
        if _safe_url(entry_url) != target:
            continue
        ts_str = entry.get("ts") or ""
        try:
            entry_ts = _dt.datetime.fromisoformat(ts_str)
        except (ValueError, TypeError):
            continue
        if entry_ts <= cutoff:
            continue
        local_path = entry.get("local_path")
        if local_path:
            abs_local = os.path.join(report_dir, local_path)
            if os.path.exists(abs_local):
                return local_path
    return None


def _record_failure(inv_path: str, source_id: str, url: str, category: str,
                    error_msg: str, fetched_at: str) -> dict:
    """DATA-015 SoR: fetch 실패 시 inventory에도 등록(재처리 불가 차단).

    - fetch_status="failed" + last_error + last_attempted_at + attempt_count 누적
    - 기존 entry 있으면 attempt_count 증가
    - SHA256/byte_size는 fail 시 None (실패 자체는 기록되어 추적 가능)
    - 3회 초과 시 caller가 user_question 발의 권고 (DATA-015 후속 처리)
    """
    existing = _find_entry(inv_path, source_id)
    attempt = (existing.get("attempt_count", 0) if existing else 0) + 1
    entry = {
        "source_id": source_id,
        "category": category,
        "url": url,
        "fetch_status": "failed",
        "last_error": str(error_msg),
        "last_attempted_at": fetched_at,
        "attempt_count": attempt,
        # 무결성 추적 위해 명시적 None
        "sha256": None,
        "byte_size": None,
    }
    _update_inventory(inv_path, entry)
    return entry


def _update_trace(trace_path: str, call: dict) -> None:
    """DATA-016 SoR: trace도 동일 패턴."""
    with _file_lock(trace_path):
        trace = _load_json(trace_path, {"calls": [], "created_at": _now_iso()[:10]})
        # v13+ IMP-004: 기존 파일이 다른 스키마(external_calls)로 작성된 경우 호환 처리
        trace.setdefault("calls", [])
        trace["calls"].append(call)
        trace["updated_at"] = _now_iso()
        _atomic_write_json(trace_path, trace)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="리서처 외부 자료 수집 헬퍼")
    parser.add_argument("--report-dir", required=True, help="보고서별 작업 폴더 경로 (절대 경로 권장)")
    parser.add_argument("--url", required=True, help="가져올 URL (HTTPS)")
    parser.add_argument("--source-id", required=True, help="자료 식별자 (예: src_kostat_2023_fertility)")
    parser.add_argument("--category", required=True, choices=["law", "gov_doc", "statistics", "news_or_3rd"])
    parser.add_argument("--publisher", default="", help="발행기관명")
    parser.add_argument("--reference-date", default="", help="자료 기준일 (YYYY-MM-DD)")
    parser.add_argument("--trust-level", required=True,
                        choices=["verified", "primary", "secondary", "tertiary"],
                        help="P-001 SoR 4등급. legacy 'official' → 'primary' 자동 매핑.")
    parser.add_argument("--title", default="", help="자료 제목")
    parser.add_argument("--ssot-key", action="append", default=[], help="연결된 SSOT 키 (반복 가능)")
    parser.add_argument("--license-note", default="",
                        help="(DATA-041 SoR) 라이선스 정보 — 기본 비어있음(사용자 명시 지정 의무). "
                             "공공누리·CC·기관 약관 등 비공공누리 자료가 잘못 등록되지 않도록 기본값을 부여하지 않음. "
                             "예: '공공누리 제1유형', 'CC BY 4.0', '기관 약관 별도'.")
    parser.add_argument("--summary", default="", help="한 줄 요약")
    parser.add_argument("--ext-override", default="", help="확장자 강제 (예: .html). 비우면 Content-Type 기반 추정")
    parser.add_argument("--no-log", action="store_true", help="agent_messages.jsonl 기록 생략 (테스트용)")
    parser.add_argument("--batch-summary", action="store_true",
                        help="(DATA-037 SoR) 배치 호출 모드 — 본 호출의 단건 이벤트 발행 생략. "
                             "호출측(리서처/orchestrator)이 N건 누적 후 summary 1건만 발행하도록 위임.")
    parser.add_argument("--insecure", action="store_true",
                        help="(v13+ IMP-003) SSL 인증서 검증 우회 (MITM 위험 — 정부 사이트 등 certifi로도 안 되는 경우만)")
    parser.add_argument("--allow-insecure-retry", action="store_true",
                        help="(DATA-014 SoR) SSL 인증 오류 발생 시 자동으로 insecure 재시도 (기본 False — 명시적 opt-in)")
    parser.add_argument("--allow-http", action="store_true",
                        help="(DATA-013 / P-014 SoR) HTTP URL 명시적 허용. 기본 False — HTTPS 우선 정책. HTTP 사용 시 보안 위험 경고 + entry.warning 기록.")
    parser.add_argument("--no-cache", action="store_true",
                        help="(DATA-017 SoR) 24시간 trace 캐시 무시. 명시 시 항상 재요청.")
    parser.add_argument("--cache-window-hours", type=int, default=_CACHE_WINDOW_HOURS,
                        help=f"(DATA-017 SoR) 캐시 윈도우 시간 (기본 {_CACHE_WINDOW_HOURS}h).")
    parser.add_argument("--max-bytes", type=int, default=_DEFAULT_MAX_BYTES,
                        help=f"(DATA-031 SoR) 응답 최대 바이트 수 (기본 {_DEFAULT_MAX_BYTES:,}=100MB). "
                             f"Content-Length 사전 검사 + streaming 누적 검사 모두 적용.")
    # DATA-051 SoR: 호출 주체 자동 기록 (agent_messages 발행 시 from 필드).
    parser.add_argument("--from-agent", default="리서처",
                        help="(DATA-051 SoR) agent_messages.jsonl 발행 시 from 필드 값. "
                             "기본 '리서처'. 작성자/팩트체커 등 다른 에이전트가 직접 호출하는 경우 명시.")
    # DATA-052 SoR: User-Agent 명시 옵션 (robots.txt 차단 회피·식별성).
    parser.add_argument("--user-agent", default="Researcher-Agent/1.0",
                        help="(DATA-052 SoR) HTTP User-Agent 헤더 값. 기본 'Researcher-Agent/1.0'. "
                             "외부 사이트에서 차단 시 변경 가능. robots.txt 검사는 별도 옵션(--check-robots).")
    parser.add_argument("--check-robots", action="store_true",
                        help="(DATA-052 SoR, 선택) robots.txt 검사 후 disallow면 거부.")
    args = parser.parse_args(argv)

    # DATA-011 SoR (P-028): 한글 source_id 허용.
    if not _SOURCE_ID_RE.match(args.source_id):
        print(f"⛔ source_id는 [\\w가-힣\\-]+ 패턴만 허용. 입력: {args.source_id!r}", file=sys.stderr)
        return 2

    # DATA-013 / P-014 SoR: HTTP URL 입력 차단. --allow-http 미지정 시 거부.
    http_warning = ""
    if args.url.startswith("http://"):
        if not args.allow_http:
            print(
                f"⛔ P-014 SoR — HTTP URL 입력 시 --allow-http 플래그 필수: {args.url}\n"
                f"   HTTPS 우선 정책. 보안 위험(MITM, 무결성 보장 불가)으로 HTTPS 사용 권장.",
                file=sys.stderr,
            )
            return 2
        http_warning = "non-HTTPS (--allow-http 명시) — 보안 위험"
        print(f"⚠ HTTP URL 사용: {args.url} (보안 위험 — DATA-013)", file=sys.stderr)

    paths = _ensure_report_dirs(args.report_dir)
    fetched_at = _now_iso()

    # DATA-017 SoR: 24시간 캐시 hit 시 외부 호출 생략(--no-cache 미명시).
    if not args.no_cache:
        cached_path = _check_recent_fetch(args.report_dir, args.url, args.cache_window_hours)
        if cached_path:
            print(json.dumps({
                "ok": True,
                "cache_hit": True,
                "source_id": args.source_id,
                "url": args.url,
                "local_path": cached_path,
                "cache_window_hours": args.cache_window_hours,
                "note": "DATA-017 cache hit — trace 이력 재사용. 강제 재요청은 --no-cache 사용.",
            }, ensure_ascii=False, indent=2))
            return 0

    # DATA-052 SoR: robots.txt 사전 검사 (선택, --check-robots).
    if args.check_robots and not _check_robots_allowed(args.url, args.user_agent):
        print(
            f"⛔ DATA-052 SoR — robots.txt에서 disallow된 URL: {args.url} (user-agent={args.user_agent})",
            file=sys.stderr,
        )
        return 2

    try:
        data, ct, status, final_url, ssl_mode, fetch_warning = _fetch(
            args.url, insecure=args.insecure, allow_insecure_retry=args.allow_insecure_retry,
            max_bytes=args.max_bytes, user_agent=args.user_agent,
        )
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as e:
        fail_path = os.path.join(paths["external_dir"], f"{args.source_id}.fetch_failed.json")
        _save_json(fail_path, {
            "source_id": args.source_id,
            "url": args.url,
            "fetched_at": fetched_at,
            "error": str(e),
        })
        # DATA-015 SoR: inventory에도 등록 (재처리 불가 차단). attempt_count 누적.
        fail_entry = _record_failure(
            paths["inventory"], args.source_id, args.url, args.category, str(e), fetched_at
        )
        attempt = fail_entry.get("attempt_count", 1)
        if attempt > _FETCH_MAX_ATTEMPTS:
            print(
                f"⚠ DATA-015: {args.source_id} fetch 실패 {attempt}회 누적 (한계 {_FETCH_MAX_ATTEMPTS}회 초과). "
                f"오케스트레이터에 자동 user_question 발의 권고.",
                file=sys.stderr,
            )
        if not args.no_log:
            _log_message(
                paths["messages"], "error",
                f"외부 자료 fetch 실패 — {args.source_id} (attempt {attempt})",
                {"files": [fail_path, os.path.relpath(paths["inventory"], args.report_dir).replace("\\", "/")]},
                f"URL: {args.url} / Error: {e} / attempt_count: {attempt}",
                "fetch_public_source.py 실패 (DATA-015 inventory 등록)",
                from_agent=getattr(args, "from_agent", "리서처"),
            )
        print(json.dumps({
            "ok": False, "error": str(e), "fail_path": fail_path,
            "attempt_count": attempt, "fetch_status": "failed",
        }, ensure_ascii=False))
        return 2

    ext = args.ext_override or _pick_ext(ct, final_url)
    out_path = os.path.join(paths["external_dir"], f"{args.source_id}{ext}")
    with open(out_path, "wb") as f:
        f.write(data)

    sha = hashlib.sha256(data).hexdigest()

    # DATA-012 SoR: Content-Type charset 파싱 + HTML meta fallback.
    # 보존본은 bytes 그대로 저장 (무결성 보장), 디코딩은 후속 에이전트 책임.
    detected_encoding = _detect_encoding(ct, data)

    entry = {
        "source_id": args.source_id,
        "category": args.category,
        "title": args.title,
        "publisher": args.publisher,
        "reference_date": args.reference_date,
        "url": args.url,
        "final_url": final_url,
        "http_status": status,
        "content_type": ct,
        "detected_encoding": detected_encoding,
        "fetched_at": fetched_at,
        "fetch_tool": "fetch_public_source.py",
        "ssl_mode": ssl_mode,
        "local_path": os.path.relpath(out_path, args.report_dir).replace("\\", "/"),
        "sha256": sha,
        "byte_size": len(data),
        "trust_level": args.trust_level,
        "license_note": args.license_note,
        "summary": args.summary,
        "related_ssot_keys": args.ssot_key,
    }
    # DATA-013/DATA-014 SoR: warning 누적(HTTP/SSL 모두 표시 가능).
    warnings_list = [w for w in (http_warning, fetch_warning) if w]
    if warnings_list:
        entry["warning"] = " | ".join(warnings_list)
    _update_inventory(paths["inventory"], entry)
    _update_trace(paths["trace"], {
        "ts": fetched_at,
        "url": args.url,
        "final_url": final_url,
        "status": status,
        "source_id": args.source_id,
        "sha256": sha,
        "local_path": entry["local_path"],  # DATA-017 SoR: 캐시 hit 시 재사용용
    })

    if not args.no_log:
        # DATA-037 SoR: 외부 호출당 1건만 발행(decision으로 통합).
        # 기존에는 decision + deliverable 2건이 발행되어 N건 수집 시 2N건 누적 → 과다 로깅.
        # decision 이벤트에 deliverable 정보(inventory 경로 + 신규 건수)를 함께 묶어 단일 이벤트로 발행.
        # batch 모드(`--batch-summary`)로 호출 시 본 함수는 로그를 생략하고 호출측에서 묶음 로깅을 수행한다.
        if not args.batch_summary:
            inv_rel = os.path.relpath(paths["inventory"], args.report_dir).replace("\\", "/")
            total = len(_load_json(paths["inventory"], {}).get("external_sources", []))
            _log_message(
                paths["messages"], "decision",
                f"외부 자료 수집 — {args.source_id}",
                {"files": [entry["local_path"], inv_rel]},
                f"URL: {args.url} / Tool: fetch_public_source.py / Trust: {args.trust_level} / SHA256: {sha[:16]}…",
                f"SSOT keys: {','.join(args.ssot_key) or '(none)'} / inventory 총 {total}건",
                from_agent=getattr(args, "from_agent", "리서처"),
            )

    print(json.dumps({"ok": True, "entry": entry}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
