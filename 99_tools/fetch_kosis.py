#!/usr/bin/env python3
"""fetch_kosis.py — KOSIS Open API 통계 자료 수집기 (v13+ IMP-005).

리서처가 통계청·KOSIS 통계자료를 수집할 때 사용하는 전용 헬퍼.
KOSIS Open API (https://kosis.kr/openapi)를 호출하여 통계표 조회·자료 다운로드.

본 헬퍼가 해결하는 v13 공백 (IMP-005):
  - `fetch_public_source.py`로 통계청 사이트 직접 fetch 시 SSL/HTML 파싱 부담
  - KOSIS Open API는 구조화된 JSON 응답을 제공하므로 통계자료 신뢰성·재현성 우수
  - 리서처 §수집규칙에 "통계청은 kosis.kr 1차" 명시되어 있지만 실제 API 헬퍼는 미구현이었음

DATA-039 SoR — 공통 옵션 통일
-----------------------------
fetch_public_source.py와 다음 옵션은 **이름·기본 의미가 동일**해야 한다:
  --report-dir / --source-id / --ssot-key / --license-note / --summary / --trust-level
  --allow-http / --batch-summary
KOSIS 전용 옵션(--vw-cd, --tbl-id, --itm-id, --obj-l1 등)은 분리 유지.

TODO (v15+): 두 헬퍼의 공통 로직(`_log`, `_atomic_write_json`, `_file_lock`, `_update_inventory`,
`_update_trace`, `_format_external_entry`)을 `99_tools/_fetch_helpers_common.py` 모듈로 분리.
지금은 양쪽이 동일 구현을 가지고 있으나, 다음 라운드에서 SoR 모듈로 추출하여 중복 제거 + 동기
변경 보장.

API 키 관리
-----------
1. 환경변수 `KOSIS_API_KEY` 우선
2. fallback: `99_tools/_secrets/kosis_api_key.txt`
3. 없으면 fail (사용자에게 키 발급 안내)

KOSIS Open API 엔드포인트
-------------------------
- 통계목록 검색:  http://kosis.kr/openapi/statisticsList.do
- 통계자료 조회:  http://kosis.kr/openapi/Param/statisticsParameterData.do

사용 예
-------
1) 통계목록 검색 (제목 키워드)
    python fetch_kosis.py --report-dir "<폴더>" --action list --keyword "합계출산율"

2) 통계자료 조회 (테이블 ID 지정)
    python fetch_kosis.py --report-dir "<폴더>" --action data \\
        --org-id 101 --tbl-id DT_1B81A21 \\
        --itm-id T10 --obj-l1 ALL --prd-se Y --start 2018 --end 2023 \\
        --source-id src_kostat_fertility_2018_2023 \\
        --ssot-key stats_fertility_rate_2023

3) 단축 (합계출산율 — 자동 매핑)
    python fetch_kosis.py --report-dir "<폴더>" --preset fertility_rate \\
        --start 2018 --end 2023 \\
        --source-id src_kostat_fertility_2018_2023 \\
        --ssot-key stats_fertility_rate_2023

출력
----
- `00_sources/_external/<source_id>.json` (KOSIS 응답 원본 보존)
- `external_sources_inventory.json` 자동 추가
- `researcher_external_trace.json` 호출 trace
- `agent_messages.jsonl` 자동 로그
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import hashlib
import json
import os
import re
import ssl
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

# DATA-040 / DATA-011 SoR (P-028): source_id 정규식 검증.
# fetch_public_source.py와 동일 패턴 사용 — 영문/숫자/한글/언더스코어/하이픈만 허용.
_SOURCE_ID_RE = re.compile(r"^[\w가-힣\-]+$", re.UNICODE)

# DATA-029 SoR: `_secrets/kosis_api_key.txt` 파일 fallback은 v14에서 **deprecated**.
# 변수는 deprecation 경고 출력 용도로만 유지(읽지 않음). KOSIS_SETUP.md §0 마이그레이션 참조.
_API_KEY_FILE = os.path.join(os.path.dirname(__file__), "_secrets", "kosis_api_key.txt")
if os.path.exists(_API_KEY_FILE):
    sys.stderr.write(
        "⚠ DATA-029 deprecation: `99_tools/_secrets/kosis_api_key.txt`가 발견됐습니다.\n"
        "   v14부터 키 파일 fallback은 폐기되었습니다. 환경변수 KOSIS_API_KEY를 사용하세요.\n"
        "   상세: 99_tools/KOSIS_SETUP.md §0 마이그레이션\n"
    )
# DATA-003 SoR (P-014): HTTPS 1차, HTTP fallback. 경로만 보관, scheme는 _build_kosis_urls 결정.
# DATA-046 SoR: V1 vs V3 endpoint 분기 — V3는 향후 V1 EOL 대비 옵션. 기본은 V1(현행).
_LIST_PATH_V1 = "/openapi/statisticsList.do"
_DATA_PATH_V1 = "/openapi/Param/statisticsParameterData.do"
_LIST_PATH_V3 = "/openapi/V3.0/statisticsList.do"
_DATA_PATH_V3 = "/openapi/V3.0/getStatisticsParameterData.do"
_KOSIS_HOST = "kosis.kr"
# legacy 호환 (기존 호출부 — V1 기본값 사용)
_LIST_PATH = _LIST_PATH_V1
_DATA_PATH = _DATA_PATH_V1
_LIST_URL = f"http://{_KOSIS_HOST}{_LIST_PATH_V1}"
_DATA_URL = f"http://{_KOSIS_HOST}{_DATA_PATH_V1}"


def _resolve_kosis_paths(api_version: str = "v1") -> tuple[str, str]:
    """DATA-046 SoR: api_version에 따라 KOSIS endpoint 경로 결정.

    Args:
        api_version: "v1"(기본, 현행 안정) 또는 "v3"(차세대, V1 EOL 대비)

    Returns:
        (list_path, data_path) 튜플
    """
    if api_version == "v3":
        return _LIST_PATH_V3, _DATA_PATH_V3
    return _LIST_PATH_V1, _DATA_PATH_V1


def _build_kosis_urls(path: str, prefer_https: bool = True) -> list[str]:
    """P-014 SoR: HTTPS 우선 + HTTP fallback URL 목록 반환.

    --allow-http 옵션 미설정 시에도 HTTPS 시도 후 SSL/연결 실패 시만 HTTP fallback.
    """
    if prefer_https:
        return [f"https://{_KOSIS_HOST}{path}", f"http://{_KOSIS_HOST}{path}"]
    return [f"http://{_KOSIS_HOST}{path}"]


def _fetch_with_fallback(path: str, params: dict, *, allow_http: bool, timeout: int = 30) -> tuple[dict | list, str, str, str]:
    """HTTPS 1차 → 실패 시 HTTP fallback (P-014).

    반환: (data, final_url, sha, actual_scheme).
    allow_http=False면 HTTP 시도 자체 차단.
    """
    schemes = ["https"]
    if allow_http:
        schemes.append("http")
    last_err: Exception | None = None
    for scheme in schemes:
        url = f"{scheme}://{_KOSIS_HOST}{path}"
        try:
            data, final_url, sha = _fetch_json(url, params, insecure=(scheme == "https"), timeout=timeout)
            return data, final_url, sha, scheme
        except (urllib.error.URLError, ssl.SSLError, urllib.error.HTTPError, TimeoutError) as e:
            print(f"⚠ {scheme.upper()} 시도 실패: {e}. 다음 scheme 시도", file=sys.stderr)
            last_err = e
            continue
    raise RuntimeError(f"KOSIS 모든 scheme 시도 실패 ({','.join(schemes)}): {last_err}")

# 자주 사용되는 통계표 preset (조회 단순화)
# 정확한 itmId/objL1은 KOSIS 목록 검색으로 사전 확인 필요.
# DATA-004 SoR: description은 실제 호출 파라미터(objL1)와 일치시킨다.
# 시도별 데이터 필요 시 CLI에서 `--obj-l1 ALL`로 override 가능 (preset 값보다 우선).
#
# DATA-045 SoR — preset 카탈로그 확장 가이드
# -----------------------------------------
# preset의 objL1 단일값(예: "00" 전국)은 보고서 1개 케이스만 표준 처리한다.
# 시도별/시계열/세부 항목별 데이터가 필요하면 CLI에서 다음 override를 사용:
#   --obj-l1 ALL    : 시도별 전체 (preset의 "00"을 "ALL"로 강제)
#   --obj-l1 11     : 서울특별시 단독 (KOSIS 분류 코드)
#   --start 2010 --end 2024  : 시계열 범위 명시
#   --itm-id T2     : preset 기본 itmId를 다른 항목으로 변경
#
# 새 preset 추가 시 다음 절차를 따른다:
# 1) action=list 또는 action=probe로 정확한 itmId/objL1/tblId 사전 확정.
# 2) _PRESETS dict에 신규 키 추가, description에 "전국|시도별|시계열" 등 적용 스코프 명시.
# 3) note에 검증 시점·검증 값(보고서 일치 여부) 기록.
# 4) preset 등록 후에도 CLI override는 항상 우선하므로 단일 시나리오만 baseline으로 작성.
_PRESETS = {
    "fertility_rate": {
        "description": "전국 합계출산율 연도별 (시도별 필요 시 --obj-l1 ALL 명시)",
        "orgId": "101",
        "tblId": "DT_1B81A21",
        "itmId": "T1",
        "objL1": "00",  # 00 = 전국. 시도별: --obj-l1 ALL
        "prdSe": "Y",
        "note": "v14+ IMP-006 probe 검증. 2023년 전국 0.721 일치 (보고서 0.72).",
    },
    "unwed_birth": {
        "description": "혼인외 출생 (혼인이혼통계 — 전국 + 시도별 통합 ALL)",
        "orgId": "101",
        "tblId": "DT_1B83A33",
        "itmId": "T1",
        "objL1": "ALL",
        "prdSe": "Y",
        "note": "혼인이혼통계의 혼인외 출생 비율",
    },
}


def _now_iso() -> str:
    """ISO 8601 timestamp 생성 (provenance_schema.md:41 SoR).

    external_fetched_at 등 provenance 필드에 사용. 자연어("오늘"/"방금") 금지.
    SHARED-052: append_agent_note._validate_iso8601이 동일 형식 강제.
    """
    return _dt.datetime.now(_dt.timezone.utc).astimezone().isoformat(timespec="seconds")


_MISSING_KEY_GUIDE = (
    "\n❌ KOSIS API 키 미설정 (환경변수 KOSIS_API_KEY).\n\n"
    "📌 KOSIS API 키 발급 → 환경변수 설정 절차:\n"
    "  1. https://kosis.kr/openapi/index/index.jsp 회원가입\n"
    "  2. 마이페이지 > '활용신청' > 신청서 작성 → 인증키 발급\n"
    "  3. 환경변수 설정:\n"
    "     · Windows (PowerShell, 영구):  setx KOSIS_API_KEY \"발급받은키\"\n"
    "     · Linux/macOS (영구):  echo 'export KOSIS_API_KEY=\"발급받은키\"' >> ~/.bashrc && source ~/.bashrc\n"
    "  4. 새 터미널 열고 다시 실행\n\n"
    "💡 키 발급 지연 시 fallback 절차 (DATA-001 SoR):\n"
    "  · `--allow-skip-on-missing-key` 옵션 사용 시 exit 0 + skip 결과 반환\n"
    "  · 그 경우 inventory에 not_found 마커 + note_for_factchecker 자동 기록\n"
    "  · 리서처는 kostat.go.kr 보도자료/공표 PDF로 대체 수집 (P-022 fallback)\n\n"
    "자세한 안내: 99_tools/KOSIS_SETUP.md"
)


def _load_api_key() -> str:
    """환경변수 KOSIS_API_KEY 단독 로드 (v14 배포본).

    v13까지는 파일 fallback(`99_tools/_secrets/kosis_api_key.txt`)도 지원했으나,
    v14 배포본부터는 보안상 환경변수만 허용. 키 발급·환경변수 설정 절차는
    `99_tools/KOSIS_SETUP.md` 참조.

    DATA-001 SoR: 호출자가 RuntimeError를 catch 후 `--allow-skip-on-missing-key`
    분기 처리하면 데드락 방지.
    """
    key = os.environ.get("KOSIS_API_KEY", "").strip()
    if key:
        return key
    raise RuntimeError(_MISSING_KEY_GUIDE)


def _emit_skip_on_missing_key(args) -> int:
    """DATA-001 fallback: 키 미설정 + skip 옵션 시 inventory에 not_found 기록.

    리서처 데드락 방지 (P-022 fallback). exit 0 반환.
    """
    paths = _ensure_dirs(args.report_dir)
    fetched_at = _now_iso()
    source_id = args.source_id or f"kosis_skipped_{fetched_at[:10].replace('-', '')}"
    entry = {
        "source_id": source_id,
        "category": getattr(args, "category", "statistics"),  # DATA-054 SoR
        "title": args.title or "KOSIS 통계자료 (수집 보류)",
        "publisher": args.publisher or "통계청 (KOSIS)",
        "fetched_at": fetched_at,
        "fetch_tool": "fetch_kosis.py",
        "status": "not_found",
        "trust_level": "tertiary",  # P-022: 미수집 시 강등
        "note_for_factchecker": "KOSIS_API_KEY 미설정 — fallback 수집 필요 (kostat.go.kr 보도자료 등)",
        "related_ssot_keys": args.ssot_key,
    }
    _update_inventory(paths["inventory"], entry)
    _log(
        paths["messages"], "warning",
        f"KOSIS 수집 skip — {source_id} (DATA-001 fallback)",
        {"files": [os.path.relpath(paths["inventory"], args.report_dir).replace("\\", "/")]},
        "KOSIS_API_KEY 미설정. 리서처 fallback 절차 필요 (kostat.go.kr 등).",
        from_agent=getattr(args, "from_agent", "리서처"),
    )
    print(json.dumps({"ok": True, "skipped": True, "entry": entry}, ensure_ascii=False, indent=2))
    return 0


def _build_ssl_context(insecure: bool = False):
    if insecure:
        return ssl._create_unverified_context()
    try:
        import certifi  # type: ignore
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


# DATA-002 SoR: KOSIS 에러 코드 표 (공식 명세 기반).
# https://kosis.kr/openapi/devGuide/devGuide_0205.do 참조.
_KOSIS_ERROR_CODES = {
    "10": "필수 인자 누락",
    "20": "API 키 권한 없음 (사용 미승인 또는 정지)",
    "30": "API 키 만료/유효하지 않음",
    "31": "요청 횟수 초과",
    "32": "오늘의 호출 한도 초과",
    "40": "통계표 ID 조회 결과 없음",
    "50": "조회 결과 없음",
    "99": "기타 시스템 오류",
}


# DATA-030 SoR: URL 쿼리 마스킹 (apiKey 외 token/secret/password 등 민감 파라미터).
_SENSITIVE_QUERY_KEYS = {"apikey", "api_key", "token", "secret", "password",
                          "passwd", "auth", "authorization", "access_token"}


def _mask_sensitive_query(url: str) -> str:
    """URL 쿼리 파라미터에서 민감 키 값을 ***로 마스킹.

    DATA-030 SoR: 기존 `url.split("apiKey=")[0] + "apiKey=***"` 단순 split은
    apiKey 이외의 민감 파라미터를 누출하므로 urlsplit + parse_qsl 기반으로 정확화.
    대소문자 무시 매칭.
    """
    try:
        parts = urllib.parse.urlsplit(url)
        qs_pairs = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
        masked_pairs = [
            (k, "***" if k.lower() in _SENSITIVE_QUERY_KEYS else v)
            for k, v in qs_pairs
        ]
        masked_qs = urllib.parse.urlencode(masked_pairs)
        return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, masked_qs, parts.fragment))
    except Exception:
        # 안전 fallback (망가진 URL이라도 키 노출 최소화)
        return url.split("?")[0] + "?***masked***"


def _check_kosis_error(data) -> None:
    """KOSIS err 응답 검출 (DATA-002 SoR).

    KOSIS는 JSON 응답 본문에 `{"err": "30", "errMsg": "..."}` 형태로 에러를 반환.
    HTTP 200이라도 본문에 err가 있으면 명시 에러로 변환.
    """
    if isinstance(data, dict) and data.get("err"):
        err_code = str(data["err"])
        err_msg = data.get("errMsg", "알 수 없는 KOSIS 오류")
        explain = _KOSIS_ERROR_CODES.get(err_code, "알 수 없는 코드")
        raise RuntimeError(
            f"KOSIS API 에러 (err={err_code}): {err_msg} | 의미: {explain}\n"
            f"  · 키 만료(30)/권한(20) 시: KOSIS 마이페이지에서 재발급/재신청 후 setx KOSIS_API_KEY 갱신\n"
            f"  · 한도 초과(31/32) 시: 다음 날 재시도 또는 별도 키 사용"
        )


def _fetch_json(url: str, params: dict, *, insecure: bool = True, timeout: int = 30) -> tuple[dict | list, str, str]:
    """KOSIS API 호출 → JSON 응답 + 최종 URL + sha256.

    DATA-003 SoR: HTTPS 1차 시도 + HTTP fallback (P-014).
    DATA-002 SoR: 응답 본문 err 키 검출 시 RuntimeError로 명시 변환.
    응답이 list/dict 모두 가능 (KOSIS는 list로 반환하는 경우가 많음).
    """
    qs = urllib.parse.urlencode(params)
    full = f"{url}?{qs}"
    ctx = _build_ssl_context(insecure=insecure) if full.startswith("https://") else None
    req = urllib.request.Request(full, headers={"User-Agent": "Researcher-KOSIS/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        raw = resp.read()
        final_url = resp.geturl()
    text = raw.decode("utf-8", errors="replace")
    sha = hashlib.sha256(raw).hexdigest()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise RuntimeError(f"KOSIS 응답이 JSON 아님: {e}\n응답 head: {text[:300]}") from e
    _check_kosis_error(data)
    return data, final_url, sha


def _ensure_dirs(report_dir: str) -> dict:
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


def _save_json(path: str, data) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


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


def _append_jsonl(path: str, obj) -> None:
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def _log(messages_path: str, kind: str, subject: str, refs: dict, summary: str,
         from_agent: str = "리서처") -> str:
    """DATA-051 SoR: from_agent를 명시적으로 전달받아 agent_messages.jsonl 발행."""
    ts = _now_iso()
    eid = f"evt_{ts.replace(':', '')}_{from_agent}"
    obj = {
        "ts": ts, "from": from_agent, "to": "오케스트레이터",
        "kind": kind, "subject": subject, "refs": refs, "summary": summary,
        "event_id": eid,
    }
    _append_jsonl(messages_path, obj)
    return eid


# DATA-016 SoR (P-006 + P-018): inventory race condition 방지.
def _os_lock(file_handle):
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
    """tempfile + fsync + os.replace (P-018 SoR)."""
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
    """DATA-016 SoR: file lock + atomic write."""
    with _file_lock(inv_path):
        inv = _load_json(inv_path, {"external_sources": [], "created_at": _now_iso()[:10], "created_by": "리서처"})
        inv["external_sources"] = [e for e in inv.get("external_sources", []) if e.get("source_id") != entry["source_id"]]
        inv["external_sources"].append(entry)
        inv["updated_at"] = _now_iso()
        _atomic_write_json(inv_path, inv)


def _update_trace(trace_path: str, call: dict) -> None:
    """DATA-016 SoR: trace도 동일 패턴."""
    with _file_lock(trace_path):
        trace = _load_json(trace_path, {"calls": [], "created_at": _now_iso()[:10]})
        trace.setdefault("calls", [])
        trace["calls"].append(call)
        trace["updated_at"] = _now_iso()
        _atomic_write_json(trace_path, trace)


def action_probe(args, api_key: str) -> int:
    """v14+ IMP-006 — 통계표의 itmId 자동 brute-force 시도.

    tblId만 주면 itmId=T1~T20을 순차 호출하여 성공하는 항목들을 출력.
    사용자가 결과를 보고 원하는 항목의 itmId를 _PRESETS에 등록 가능.
    """
    if not args.tbl_id:
        print("⚠ --tbl-id 필수", file=sys.stderr)
        return 2
    org_id = args.org_id or "101"
    obj_l1 = args.obj_l1 or "ALL"
    prd_se = args.prd_se or "Y"
    start = args.start or "2023"
    end = args.end or "2023"

    print(f"🔍 KOSIS probe: orgId={org_id} tblId={args.tbl_id} (itmId T1-T20 시도)")
    print()
    found = []
    allow_http = getattr(args, "allow_http", True)
    for n in range(1, 21):
        itm = f"T{n}"
        params = {
            "method": "getList", "apiKey": api_key,
            "format": "json", "jsonVD": "Y",
            "orgId": org_id, "tblId": args.tbl_id,
            "itmId": itm, "objL1": obj_l1, "prdSe": prd_se,
            "startPrdDe": start, "endPrdDe": end,
        }
        try:
            data, _, _, _ = _fetch_with_fallback(_DATA_PATH, params, allow_http=allow_http)
        except Exception as e:
            print(f"  itmId={itm}: 호출 실패 ({type(e).__name__})")
            continue
        if isinstance(data, dict) and data.get("err"):
            # 에러 응답
            continue
        if isinstance(data, list) and data:
            sample = data[0]
            itm_nm = sample.get("ITM_NM", "?")
            dt = sample.get("DT", "?")
            unit = sample.get("UNIT_NM", "")
            print(f"  ✅ itmId={itm}: {itm_nm} = {dt}{unit} (행 {len(data)}개)")
            found.append({"itmId": itm, "ITM_NM": itm_nm, "sample_DT": dt, "rows": len(data)})

    print()
    print(f"=== 발견된 항목 {len(found)}개 ===")
    if found:
        print(_json_dumps_compact(found))
        print()
        print(f"💡 _PRESETS에 등록 예시 (가장 첫 항목):")
        f0 = found[0]
        print(f"""    "new_preset_name": {{
        "description": "{f0['ITM_NM']} ({args.tbl_id})",
        "orgId": "{org_id}",
        "tblId": "{args.tbl_id}",
        "itmId": "{f0['itmId']}",
        "objL1": "{obj_l1}",
        "prdSe": "{prd_se}",
        "note": "v14+ probe 검증. 샘플 값 {f0['sample_DT']}.",
    }},""")
    return 0


def _json_dumps_compact(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2)


def action_list(args, api_key: str) -> int:
    """통계목록 검색 — vwCd + searchNm 기반."""
    params = {
        "method": "getList",
        "apiKey": api_key,
        "vwCd": args.vw_cd or "MT_ZTITLE",
        "format": "json",
        "jsonVD": "Y",
    }
    if args.keyword:
        params["searchNm"] = args.keyword
    if args.parent_list_id:
        params["parentListId"] = args.parent_list_id

    allow_http = getattr(args, "allow_http", True)
    try:
        data, final_url, sha, scheme = _fetch_with_fallback(_LIST_PATH, params, allow_http=allow_http)
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
        return 2

    print(json.dumps({
        "ok": True,
        "url": final_url,
        "actual_scheme": scheme,
        "sha256": sha[:16] + "…",
        "result_count": len(data) if isinstance(data, list) else 1,
        "head": data[:5] if isinstance(data, list) else data,
    }, ensure_ascii=False, indent=2))
    return 0


def action_data(args, api_key: str) -> int:
    """통계자료 조회 — orgId+tblId+itmId 기반."""
    if args.preset:
        if args.preset not in _PRESETS:
            print(f"⚠ unknown preset: {args.preset}. available: {list(_PRESETS)}", file=sys.stderr)
            return 2
        p = _PRESETS[args.preset]
        # DATA-004 SoR: CLI 명시 인자가 preset 값을 override.
        params = {
            "method": "getList",
            "apiKey": api_key,
            "orgId": args.org_id or p["orgId"],
            "tblId": args.tbl_id or p["tblId"],
            "itmId": args.itm_id or p["itmId"],
            "objL1": args.obj_l1 or p["objL1"],
            "prdSe": args.prd_se or p["prdSe"],
            "format": "json",
            "jsonVD": "Y",
        }
        # override 발생 시 stderr에 안내
        overrides = []
        for key, preset_key in [("org_id", "orgId"), ("tbl_id", "tblId"), ("itm_id", "itmId"),
                                 ("obj_l1", "objL1"), ("prd_se", "prdSe")]:
            cli_val = getattr(args, key)
            if cli_val and cli_val != p[preset_key]:
                overrides.append(f"{preset_key}: preset={p[preset_key]} → CLI={cli_val}")
        if overrides:
            print(f"ℹ preset '{args.preset}' override (DATA-004):", file=sys.stderr)
            for ov in overrides:
                print(f"    · {ov}", file=sys.stderr)
    else:
        if not (args.org_id and args.tbl_id and args.itm_id):
            print("⚠ --org-id, --tbl-id, --itm-id 모두 필요 (또는 --preset 사용)", file=sys.stderr)
            return 2
        params = {
            "method": "getList",
            "apiKey": api_key,
            "orgId": args.org_id,
            "tblId": args.tbl_id,
            "itmId": args.itm_id,
            "objL1": args.obj_l1 or "ALL",
            "prdSe": args.prd_se or "Y",
            "format": "json",
            "jsonVD": "Y",
        }
    if args.start:
        params["startPrdDe"] = args.start
    if args.end:
        params["endPrdDe"] = args.end

    paths = _ensure_dirs(args.report_dir)
    fetched_at = _now_iso()
    allow_http = getattr(args, "allow_http", True)

    try:
        data, final_url, sha, actual_scheme = _fetch_with_fallback(_DATA_PATH, params, allow_http=allow_http)
    except Exception as e:
        fail_path = os.path.join(paths["external_dir"], f"{args.source_id}.kosis_fetch_failed.json")
        _save_json(fail_path, {"source_id": args.source_id, "url": _DATA_URL, "params": {k: v for k, v in params.items() if k != "apiKey"}, "error": str(e), "fetched_at": fetched_at})
        _log(paths["messages"], "error", f"KOSIS API 호출 실패 — {args.source_id}",
             {"files": [os.path.relpath(fail_path, args.report_dir).replace("\\", "/")]},
             f"Error: {str(e)[:200]}",
             from_agent=getattr(args, "from_agent", "리서처"))
        print(json.dumps({"ok": False, "error": str(e), "fail_path": fail_path}, ensure_ascii=False))
        return 2

    # 원본 JSON 응답 보존
    out_path = os.path.join(paths["external_dir"], f"{args.source_id}.json")
    _save_json(out_path, data)

    # DATA-027 SoR: KOSIS 빈 응답(list=[] / dict={})은 not_found로 강등.
    # 빈 응답을 verified로 등록하면 후행 단계가 잘못된 신뢰 등급으로 진행.
    is_empty_response = (isinstance(data, list) and not data) or (isinstance(data, dict) and not data)
    if is_empty_response:
        entry = {
            "source_id": args.source_id,
            "category": getattr(args, "category", "statistics"),  # DATA-054 SoR
            "title": args.title or "KOSIS 통계자료 (조회 결과 없음)",
            "publisher": args.publisher or "통계청 (KOSIS)",
            "reference_date": args.reference_date or "",
            "url": f"{_DATA_URL}?{urllib.parse.urlencode({k: v for k, v in params.items() if k != 'apiKey'})}",
            "final_url": _mask_sensitive_query(final_url),  # DATA-030
            "fetched_at": fetched_at,
            "fetch_tool": "fetch_kosis.py",
            "actual_scheme": actual_scheme,
            "ssl_mode": "verified" if actual_scheme == "https" else "insecure",
            "local_path": os.path.relpath(out_path, args.report_dir).replace("\\", "/"),
            "sha256": sha,
            "byte_size": os.path.getsize(out_path),
            "status": "not_found",
            "match_status": "not_found",
            "trust_level": "needs_check",  # DATA-027: 빈 응답은 needs_check 강등
            "license_note": getattr(args, "license_note", "공공누리 제1유형(KOSIS 표준 - 검증 필요)"),
            "summary": args.summary or "KOSIS API 조회 결과 0건 — params 재확인 필요",
            "related_ssot_keys": args.ssot_key,
            "note_for_factchecker": "KOSIS 빈 응답 — params(orgId/tblId/itmId/objL1/prdSe/기간) 재검토 필요",
            "extracted": {},
        }
        _update_inventory(paths["inventory"], entry)
        _log(paths["messages"], "warning",
             f"KOSIS 빈 응답 — {args.source_id} (DATA-027 not_found 등록)",
             {"files": [entry["local_path"]]},
             "응답 list/dict가 비어있어 needs_check로 강등 등록.",
             from_agent=getattr(args, "from_agent", "리서처"))
        print(json.dumps({"ok": True, "empty_response": True, "entry": entry}, ensure_ascii=False, indent=2))
        return 0

    # KOSIS 응답에서 핵심 값 추출 (가능한 경우)
    extracted = {}
    if isinstance(data, list) and data:
        sample = data[0]
        if isinstance(sample, dict):
            extracted = {
                "stat_name": sample.get("TBL_NM"),
                "item_name": sample.get("ITM_NM"),
                "period_count": len(data),
                "first_period": data[0].get("PRD_DE"),
                "last_period": data[-1].get("PRD_DE"),
                "first_value": data[0].get("DT"),
                "last_value": data[-1].get("DT"),
                "unit": sample.get("UNIT_NM"),
            }

    entry = {
        "source_id": args.source_id,
        "category": getattr(args, "category", "statistics"),  # DATA-054 SoR
        "title": args.title or (extracted.get("stat_name") or "KOSIS 통계자료"),
        "publisher": args.publisher or "통계청 (KOSIS)",
        "reference_date": args.reference_date or "",
        "url": f"{_DATA_URL}?{urllib.parse.urlencode({k: v for k, v in params.items() if k != 'apiKey'})}",
        "final_url": _mask_sensitive_query(final_url),  # DATA-030 SoR: apiKey 외 token/secret/password 등도 마스킹
        "fetched_at": fetched_at,
        "fetch_tool": "fetch_kosis.py",
        "actual_scheme": actual_scheme,  # DATA-003 P-014: 실제 사용된 scheme (https/http)
        "ssl_mode": "verified" if actual_scheme == "https" else "insecure",
        "local_path": os.path.relpath(out_path, args.report_dir).replace("\\", "/"),
        "sha256": sha,
        "byte_size": os.path.getsize(out_path),
        "trust_level": args.trust_level,
        "license_note": getattr(args, "license_note", "공공누리 제1유형(KOSIS 표준 - 검증 필요)"),
        "summary": args.summary or f"KOSIS API — {extracted.get('stat_name', '')} / 기간 {extracted.get('first_period', '?')}-{extracted.get('last_period', '?')}",
        "related_ssot_keys": args.ssot_key,
        "extracted": extracted,
    }
    _update_inventory(paths["inventory"], entry)
    _update_trace(paths["trace"], {
        "ts": fetched_at,
        "url": entry["final_url"],
        "source_id": args.source_id,
        "sha256": sha,
        "tool": "fetch_kosis.py",
        "extracted": extracted,
    })
    # DATA-037 SoR: 외부 호출당 1건만 발행(decision으로 통합).
    # 기존 decision+deliverable 2건 → decision 1건. batch-summary 모드 시 호출측 위임.
    if not getattr(args, "batch_summary", False):
        inv_rel = os.path.relpath(paths["inventory"], args.report_dir).replace("\\", "/")
        _log(paths["messages"], "decision", f"KOSIS API 수집 — {args.source_id}",
             {"files": [entry["local_path"], inv_rel]},
             f"Tool: fetch_kosis.py / Trust: {args.trust_level} / extracted: {extracted}",
             from_agent=getattr(args, "from_agent", "리서처"))

    print(json.dumps({"ok": True, "entry": entry, "data_sample": data[:3] if isinstance(data, list) else data}, ensure_ascii=False, indent=2))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="KOSIS Open API 통계 수집 헬퍼 (v13+)")
    ap.add_argument("--report-dir", required=True, help="보고서별 작업 폴더")
    ap.add_argument("--action", choices=["list", "data", "probe"], default="data",
                    help="list: 통계목록 검색 / data: 통계자료 조회 / probe: itmId 자동 brute-force (v14+)")
    # 공통 - list/data
    ap.add_argument("--vw-cd", help="vwCd (예: MT_ZTITLE)")
    ap.add_argument("--keyword", help="검색 키워드 (action=list)")
    ap.add_argument("--parent-list-id", help="상위 통계 ID (action=list)")
    # data 전용
    ap.add_argument("--preset", choices=list(_PRESETS.keys()),
                    help=f"통계표 preset 단축 사용 (사용 가능: {list(_PRESETS.keys())})")
    ap.add_argument("--org-id", help="orgId (101=통계청)")
    ap.add_argument("--tbl-id", help="tblId (통계표 ID)")
    ap.add_argument("--itm-id", help="itmId (항목 ID)")
    ap.add_argument("--obj-l1", help="objL1 분류 (기본: ALL)")
    ap.add_argument("--prd-se", help="prdSe 주기 (기본: Y=연간)")
    ap.add_argument("--start", help="startPrdDe (예: 2018)")
    ap.add_argument("--end", help="endPrdDe (예: 2023)")
    # 메타데이터
    ap.add_argument("--source-id", help="자료 ID (action=data 필수)")
    ap.add_argument("--ssot-key", action="append", default=[], help="연결 SSOT 키 (반복)")
    # DATA-026 SoR: ssot_key 빈 리스트 시 warning 또는 강제 (선택)
    ap.add_argument("--require-ssot-key", action="store_true",
                    help="(DATA-026) ssot_key 1개 이상 요구. 미지정 시 exit 2.")
    ap.add_argument("--title", default="", help="자료 제목")
    ap.add_argument("--publisher", default="", help="발행기관")
    ap.add_argument("--reference-date", default="", help="기준일 YYYY-MM-DD")
    ap.add_argument("--trust-level", default="verified",
                    choices=["verified", "primary", "secondary", "tertiary"],
                    help="P-001 SoR 4등급 (legacy 'official' → 'primary' 동의어 처리)")
    ap.add_argument("--summary", default="", help="한 줄 요약")
    # DATA-039/DATA-041 SoR: 공통 옵션 통일 (fetch_public_source와 대칭).
    # KOSIS는 기본 공공누리 제1유형이지만 사용자가 명시 지정 가능.
    ap.add_argument("--license-note", default="공공누리 제1유형(KOSIS 표준 - 검증 필요)",
                    help="라이선스 정보 (기본: 공공누리 제1유형 KOSIS 표준 — 사용자가 비공공누리 자료 수집 시 명시 override)")
    # DATA-001 SoR: 키 미설정 시 데드락 방지 옵션
    ap.add_argument("--allow-skip-on-missing-key", action="store_true",
                    help="KOSIS_API_KEY 미설정 시 exit 2 대신 skip + warning + inventory not_found 기록 (P-022 fallback)")
    # DATA-003 SoR: HTTPS 우선 + HTTP fallback (P-014)
    ap.add_argument("--allow-http", action="store_true", default=True,
                    help="(P-014 SoR) HTTPS 실패 시 HTTP fallback 허용 (KOSIS는 기본 True; --no-allow-http로 차단)")
    ap.add_argument("--no-allow-http", action="store_false", dest="allow_http",
                    help="HTTPS 실패 시에도 HTTP fallback 금지")
    # DATA-037 SoR: 배치 호출 시 단건 이벤트 발행 생략
    ap.add_argument("--batch-summary", action="store_true",
                    help="(DATA-037 SoR) 배치 호출 모드 — 단건 이벤트 발행 생략. "
                         "호출측에서 N건 묶음 summary 1건만 발행.")
    # DATA-046 SoR: V1/V3 endpoint 분기 (향후 V1 EOL 대비)
    ap.add_argument("--api-version", choices=["v1", "v3"], default="v1",
                    help="(DATA-046 SoR) KOSIS Open API 버전 선택. 기본 v1(안정). "
                         "v3는 차세대 endpoint(/openapi/V3.0/...) — V1 EOL 시 migration 경로.")
    # DATA-051 SoR: 호출 주체 자동 기록 (agent_messages 발행 시 from 필드).
    ap.add_argument("--from-agent", default="리서처",
                    help="(DATA-051 SoR) agent_messages.jsonl 발행 시 from 필드 값. "
                         "기본 '리서처'. 작성자/팩트체커 등 다른 에이전트가 직접 호출하는 경우 명시.")
    # DATA-054 SoR: KOSIS 통상 statistics이나 분류 메타데이터(법령/정부지침) 가져올 때 변경 가능.
    ap.add_argument("--category", choices=["law", "gov_doc", "statistics", "news_or_3rd"],
                    default="statistics",
                    help="(DATA-054 SoR) inventory 등록 시 category 필드. 기본 'statistics'. "
                         "KOSIS는 통상 statistics이나 분류 메타데이터/통계청 보도자료 가져올 때 변경 가능.")
    args = ap.parse_args(argv)

    # DATA-046 SoR: api_version에 따라 _LIST_PATH/_DATA_PATH 동적 재바인딩
    global _LIST_PATH, _DATA_PATH, _LIST_URL, _DATA_URL
    _LIST_PATH, _DATA_PATH = _resolve_kosis_paths(args.api_version)
    _LIST_URL = f"http://{_KOSIS_HOST}{_LIST_PATH}"
    _DATA_URL = f"http://{_KOSIS_HOST}{_DATA_PATH}"

    # P-001 legacy 호환
    if getattr(args, "trust_level", None) == "official":
        args.trust_level = "primary"

    try:
        api_key = _load_api_key()
    except RuntimeError as e:
        # DATA-001 SoR: skip 옵션 검사
        if getattr(args, "allow_skip_on_missing_key", False):
            print(f"⚠ KOSIS_API_KEY 미설정 → skip 모드 (DATA-001 P-022 fallback)\n{e}", file=sys.stderr)
            if args.action == "data":
                return _emit_skip_on_missing_key(args)
            # list/probe는 단순 종료
            print(json.dumps({"ok": True, "skipped": True, "reason": "missing_api_key"}, ensure_ascii=False))
            return 0
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False), file=sys.stderr)
        return 2

    if args.action == "list":
        return action_list(args, api_key)
    elif args.action == "probe":
        return action_probe(args, api_key)
    else:
        if not args.source_id:
            print("⚠ --source-id 필수 (action=data)", file=sys.stderr)
            return 2
        # DATA-040 SoR: source_id 정규식 검증 (fetch_public_source.py와 동일).
        if not _SOURCE_ID_RE.match(args.source_id):
            print(
                f"⛔ DATA-040 SoR — source_id는 [\\w가-힣\\-]+ 패턴만 허용. "
                f"입력: {args.source_id!r}",
                file=sys.stderr,
            )
            return 2
        # DATA-026 SoR: ssot_key 빈 리스트 검증
        if not args.ssot_key:
            if getattr(args, "require_ssot_key", False):
                print("⛔ --ssot-key 1개 이상 필수 (--require-ssot-key 지정)", file=sys.stderr)
                return 2
            print(
                f"⚠ ssot_key 빈 리스트 — inventory.related_ssot_keys=[]로 기록됨. "
                f"이후 작성자/팩트체커가 SSOT 매핑 불가. "
                f"의도하지 않은 경우 --ssot-key 또는 --require-ssot-key 사용 권장. (DATA-026)",
                file=sys.stderr,
            )
        return action_data(args, api_key)


if __name__ == "__main__":
    sys.exit(main())
