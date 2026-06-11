#!/usr/bin/env python3
"""append_agent_note.py — 공유 메모 헬퍼.

작성자·수정자·리뷰어·팩트체커·체커·그래퍼·작성자(질문) 등 모든 에이전트가
JSON 초안의 특정 paragraph에 `agent_notes[]` 메모 1개를 안전하게 추가하는 헬퍼.

기능
----
1. JSON 파일을 읽어 지정 paragraph(JSON pointer 또는 챕터/섹션/단락 인덱스)를 찾음.
2. `agent_notes[]` 배열을 보장하고 새 메모를 append.
3. 같은 (kind, author) 조합이 이미 있으면 중복 방지 (덮어쓰거나 거부 가능).
4. JSON 파일을 in-place로 저장 (UTF-8, 들여쓰기 2).
5. `02_agent_notes/agent_messages.jsonl`에 `kind: decision` 이벤트 자동 기록.

스키마는 01_Agent설정/_shared/hp_memo_skill.md §2 참조.

사용 (CLI)
---------
    python append_agent_note.py \\
        --report-dir "<보고서폴더>" \\
        --json-path "03_chapter_drafts/draft_ch01_추진개요.json" \\
        --json-pointer "$.sections[0].paragraphs[2]" \\
        --kind review \\
        --author 리뷰어 \\
        --text "이 단락의 결론이 약함. ⇒ 결론 단락 추가 권고" \\
        --severity warning

SSOT 키 참조 (SHARED-055 SoR)
-----------------------------
    # 단일 SSOT 키
    python append_agent_note.py --kind review --author 리뷰어 ... \\
        --ref-ssot-key ssot_2024_budget

    # 다중 SSOT 키 (--ref-ssot-key는 action="append", 여러 번 명시)
    python append_agent_note.py --kind factcheck --author 팩트체커 ... \\
        --ref-ssot-key ssot_2024_budget \\
        --ref-ssot-key ssot_2024_personnel \\
        --ref-ssot-key 통계_2024_출산율

또는 Python import:

    from append_agent_note import add_agent_note_to_paragraph
    add_agent_note_to_paragraph(paragraph_dict, kind="factcheck",
                                author="팩트체커", text="...", severity="info")
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import re
import sys
import tempfile
from contextlib import contextmanager

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass  # 드문 환경 안전


# ─── P-006 + P-018: 파일 잠금 + atomic write 헬퍼 ──────────────────────

def _os_lock(file_handle, exclusive: bool = True):
    """portalocker 미설치 환경 fallback. OS-native advisory lock (P-006 SoR)."""
    if sys.platform == "win32":
        import msvcrt
        try:
            msvcrt.locking(file_handle.fileno(), msvcrt.LK_LOCK, 1)
        except OSError:
            pass  # advisory — 실패해도 진행
    else:
        import fcntl
        mode = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
        fcntl.flock(file_handle.fileno(), mode)


def _os_unlock(file_handle):
    """OS-native advisory unlock."""
    if sys.platform == "win32":
        import msvcrt
        try:
            msvcrt.locking(file_handle.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
    else:
        import fcntl
        fcntl.flock(file_handle.fileno(), fcntl.LOCK_UN)


@contextmanager
def _file_lock(path, exclusive: bool = True):
    """read/modify/write 구간 보호용 context manager.

    portalocker 우선, 미설치 시 OS-native fallback. lockfile은 `<path>.lock` 사용
    (대상 파일 자체를 잠그지 않아 atomic replace와 호환).
    """
    lock_path = path + ".lock"
    os.makedirs(os.path.dirname(lock_path) or ".", exist_ok=True)
    lf = open(lock_path, "a+", encoding="utf-8")
    try:
        try:
            import portalocker  # type: ignore
            portalocker.lock(
                lf,
                portalocker.LOCK_EX if exclusive else portalocker.LOCK_SH,
            )
            try:
                yield
            finally:
                portalocker.unlock(lf)
        except ImportError:
            _os_lock(lf, exclusive=exclusive)
            try:
                yield
            finally:
                _os_unlock(lf)
    finally:
        lf.close()


def _atomic_write_json(path, obj):
    """tempfile + os.replace로 JSON 원자 쓰기 (P-018 SoR).

    쓰기 도중 강제 종료되어도 기존 파일은 그대로 유지. 임시 파일은 동일 디렉터리에
    생성하여 cross-device replace 실패를 회피.
    """
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=d, prefix=".tmp_", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise

# ──────────────────────────────────────────────────────────────────
# SoR: 01_Agent설정/_shared/hp_memo_skill.md §1.2 Kind SoR Table
# 본 사전 변경 시 SoR 표 + 07_컨버터/scripts/generate_hwpx.py의 _KIND_LABELS 동기화 필수
# P-023 + SHARED-013: 단일 SoR 위반 시 fixer 재라운드 트리거
# ──────────────────────────────────────────────────────────────────
VALID_KINDS = {"provenance", "review", "factcheck", "quality", "revision", "chart", "writer_question"}
VALID_SEVERITY = {"info", "warning", "blocking"}
VALID_TRUST_LEVELS = ("verified", "official", "secondary", "tertiary")
_TRUST_RANK = {"verified": 0, "official": 1, "secondary": 2, "tertiary": 3}

# SHARED-042: lenient 모드 경고 수집 버퍼 (CI 가시화 SoR).
# strict=False일 때 _emit_lenient_warning()이 stderr와 본 리스트에 동시 누적.
# main()이 종료 시 종료 코드 1 + warnings 파일로 출력.
_LENIENT_WARNINGS: list = []


def _emit_lenient_warning(message: str, *, source: str = "validation") -> None:
    """lenient 모드 경고 1건 발행. stderr + 메모리 버퍼 동시 기록.

    SHARED-042 SoR: lenient 모드도 CI에서 검출 가능해야 함.
    호출 측은 기존 sys.stderr.write 호출을 본 함수로 교체.
    """
    sys.stderr.write(f"⚠ {message}\n")
    _LENIENT_WARNINGS.append({
        "source": source,
        "message": message,
        "ts": _now_iso() if "_now_iso" in globals() else _dt.datetime.now(_dt.timezone.utc).astimezone().isoformat(timespec="seconds"),
    })

# SHARED-039: style_hint 6종 SoR (hp_memo_skill.md §3.4 / 컨버터 _STYLE_HINT_TO_ROLE 동기화)
VALID_STYLE_HINTS = ("memo", "memo_field", "footnote", "sidebar", "warning", "reference")

# SHARED-029: ts ISO 8601 형식 검증. 자연어("어제", "방금") 입력 차단.
# 허용 형식: 2026-05-27T12:34:56 / 2026-05-27T12:34:56.123 / 2026-05-27T12:34:56Z
#           2026-05-27T12:34:56+09:00 / 2026-05-27T12:34:56-0500 등
_ISO8601_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:?\d{2})?$"
)


def _validate_iso8601(ts):
    """ISO 8601 형식 검증. None/빈문자열이면 _now_iso() 자동 생성.

    SHARED-029 SoR: kind=provenance/agent_note 모두 ts 필드는 ISO 8601만 허용.
    자연어 입력 "어제", "방금" 등은 ValueError로 차단.
    """
    if ts is None or (isinstance(ts, str) and not ts.strip()):
        return _now_iso()
    ts_str = str(ts).strip()
    if not _ISO8601_RE.match(ts_str):
        raise ValueError(
            f"ts는 ISO 8601 형식 필수 (예: 2026-05-27T12:34:56+09:00). 입력: {ts!r}"
        )
    return ts_str


# SoR: hp_memo_skill.md §1.2 Kind SoR Table — authors 컬럼
# SHARED-030: author 별명(prefix 매칭) 허용. set → list로 변경.
# 매칭 규칙: exact 또는 "<canon>_<별명>" / "<canon>-<별명>" prefix 매칭.
# 예) "체커_v2", "체커-라운드3", "작성자_자동" 모두 허용.
_KIND_AUTHORS = {
    "provenance": ["리서처", "작성자"],
    "review": ["리뷰어"],
    "factcheck": ["팩트체커", "컨버터(자동)"],
    "quality": ["체커"],
    "revision": ["수정자"],
    "chart": ["그래퍼"],
    "writer_question": ["작성자"],
}

# SHARED-043: 영문 author alias → 한글 canonical 매핑 (CLI/외부 시스템 호환).
# 본 매핑 변경 시 _shared/hp_memo_skill.md §1.2 SoR 표 동기화 필수.
_AUTHOR_ALIASES = {
    "writer": "작성자",
    "reviewer": "리뷰어",
    "researcher": "리서처",
    "factchecker": "팩트체커",
    "fact_checker": "팩트체커",
    "checker": "체커",
    "reviser": "수정자",
    "grapher": "그래퍼",
    "orchestrator": "오케스트레이터",
    "analyst": "리서처",  # 자료분석가 → 리서처 (provenance 작성 권한)
    "auto_converter": "컨버터(자동)",
    "converter_auto": "컨버터(자동)",
}


def _canonicalize_author(author):
    """SHARED-043: 영문 author 입력을 한글 canonical로 변환.

    매칭 우선순위:
      1) lowercased exact match → _AUTHOR_ALIASES
      2) "<eng_canon>_*" / "<eng_canon>-*" prefix → canon
    매칭 실패 시 원본 그대로 반환 (한글 canonical 등은 통과).
    """
    if not author:
        return author
    key = author.lower().replace("-", "_").replace(" ", "_")
    if key in _AUTHOR_ALIASES:
        return _AUTHOR_ALIASES[key]
    # prefix alias: "writer_v2" → "작성자"
    for eng_canon, ko_canon in _AUTHOR_ALIASES.items():
        if key.startswith(eng_canon + "_"):
            return ko_canon
    return author


def _author_allowed(author, kind):
    """SHARED-030 + SHARED-043: author가 kind의 canonical authors 또는 별명에 속하는지 검사.

    매칭 우선순위:
      1) exact match (author in canon_list)
      2) prefix 매칭 — author가 `<canon>_` 또는 `<canon>-` 로 시작
      3) 영문 alias 변환 후 exact/prefix 재매칭 (SHARED-043)
    """
    canon_list = _KIND_AUTHORS.get(kind, [])
    if not canon_list:
        return True  # kind 미정의 시 차단하지 않음(상위에서 별도 검사)
    if author in canon_list:
        return True
    for canon in canon_list:
        if author.startswith(canon + "_") or author.startswith(canon + "-"):
            return True
    # SHARED-043: 영문 alias 변환 후 재매칭
    canon_author = _canonicalize_author(author)
    if canon_author != author:
        if canon_author in canon_list:
            return True
        for canon in canon_list:
            if canon_author.startswith(canon + "_") or canon_author.startswith(canon + "-"):
                return True
    return False
# SoR: hp_memo_skill.md §1.2 Kind SoR Table — severity 기본값 컬럼
_KIND_DEFAULT_SEVERITY = {
    "provenance": "info",
    "review": "info",
    "factcheck": "warning",
    "quality": "warning",
    "revision": "info",
    "chart": "info",
    "writer_question": "info",
}


def _emit_trust_conflict_user_question(
    report_dir,
    *,
    paragraph_id,
    source_id,
    existing_trust,
    new_trust,
    author,
):
    """SHARED-044: trust 충돌 발견 시 user_question 이벤트 자동 발행.

    오케스트레이터가 본 이벤트를 감지 → 평문 옵션 번호 발의 (AGENTS.md §2.3 표준 양식)로 사용자 결정 유도.
    `append_agent_message.append_message`에 위임. 실패 시 silent (필수 부수효과 아님).
    """
    if not report_dir:
        return
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "99_tools"))
        from append_agent_message import append_message  # type: ignore
        recommended = "기존(작성자/리서처 기록)을 유지하고 신규를 conflicting_values로 보관"
        options = [
            f"옵션 A: 기존 trust={existing_trust} 유지(권장)",
            f"옵션 B: 신규 trust={new_trust}로 갱신",
            "옵션 C: worst(최저) trust로 강등 후 사용자 후속 검증",
        ]
        return append_message(
            report_dir,
            from_="컨버터(자동)" if author == "컨버터(자동)" else author,
            to="사용자",
            kind="user_question",
            subject=f"출처 trust 충돌 — source_id={source_id}",
            refs={
                "paragraph_id": paragraph_id or "unknown",
                "source_id": source_id,
                "conflict": {"existing_trust": existing_trust, "new_trust": new_trust},
                "options": options,
                "recommended": recommended,
            },
            summary=(
                f"단락 {paragraph_id or 'unknown'}: source_id={source_id}의 trust가 "
                f"기존={existing_trust}, 신규={new_trust}로 충돌. 사용자 결정 필요."
            ),
            decision_basis="_shared/provenance_schema.md:148 / SHARED-005·SHARED-044",
        )
    except Exception as exc:
        sys.stderr.write(f"⚠ user_question 발행 실패(silent): {exc}\n")
        return None


def _add_provenance_to_paragraph(
    paragraph,
    author,
    text,
    *,
    source_id,
    trust_level,
    evidence_excerpt,
    publisher="",
    reference_date="",
    local_path="",
    local_anchor="",
    external_url="",
    external_fetched_at="",
    external_sha256="",
    ssot_key="",
    ptype="",
    ts=None,
    strict=True,
    report_dir=None,
):
    """P-023 SoR: kind=provenance는 paragraph.provenance[]로 강제 라우팅.

    필수 필드(source_id/trust_level/evidence_excerpt) 검증.
    충돌(SHARED-005): 동일 source_id가 이미 존재하며 trust_level이 다르면 strict는 ValueError,
    lenient는 conflicting_values[]에 누적 + worst(최저) trust로 강등.
    """
    if not source_id:
        msg = "kind=provenance에는 --source-id 필수 (P-023 SoR)"
        if strict:
            raise ValueError(msg)
        _emit_lenient_warning(msg, source="provenance.source_id")
    if trust_level not in VALID_TRUST_LEVELS:
        msg = f"invalid trust_level: {trust_level!r} (allowed: {list(VALID_TRUST_LEVELS)})"
        if strict:
            raise ValueError(msg)
        _emit_lenient_warning(msg, source="provenance.trust_level")
    if not (evidence_excerpt or "").strip():
        msg = "kind=provenance에는 --evidence-excerpt 필수"
        if strict:
            raise ValueError(msg)
        _emit_lenient_warning(msg, source="provenance.evidence_excerpt")

    # SHARED-036: type=local + local_path가 text/pdf 확장자이면 local_anchor 필수.
    # xlsx/csv는 권장(누락 허용), image/audio/video는 선택.
    _local_path_check = (local_path or "").lower().rstrip()
    _is_text_pdf = _local_path_check.endswith((".txt", ".md", ".pdf"))
    _effective_type = ptype or ("external" if external_url else "local")
    if _effective_type == "local" and _is_text_pdf and not (local_anchor or "").strip():
        msg = (
            f"local_anchor 필수 (text/pdf type): local_path={local_path!r}. "
            "예: 'L42' (텍스트 줄), 'p.3' (PDF 페이지). SHARED-036 SoR."
        )
        if strict:
            raise ValueError(msg)
        _emit_lenient_warning(msg, source="provenance.local_anchor")

    # SHARED-052: external_fetched_at ISO 8601 검증 (자연어 "오늘"/"방금" 차단).
    # provenance_schema.md:41 의무. 빈 문자열은 통과(필수 아님), 입력 시 ISO 8601 강제.
    if external_fetched_at:
        try:
            external_fetched_at = _validate_iso8601(external_fetched_at)
        except ValueError as exc:
            msg = f"external_fetched_at은 ISO 8601 형식 필수 (provenance_schema.md:41 SoR). {exc}"
            if strict:
                raise ValueError(msg)
            _emit_lenient_warning(msg, source="provenance.external_fetched_at")

    prov_list = paragraph.setdefault("provenance", [])
    if not isinstance(prov_list, list):
        raise TypeError("paragraph['provenance'] must be a list")

    new_entry = {
        "type": ptype or ("external" if external_url else "local"),
        "source_id": source_id,
        "local_path": local_path,
        "local_anchor": local_anchor,
        "external_url": external_url,
        "external_fetched_at": external_fetched_at,
        "external_sha256": external_sha256,
        "trust_level": trust_level,
        "publisher": publisher,
        "reference_date": reference_date,
        "evidence_excerpt": evidence_excerpt[:400],
        "ssot_key": ssot_key,
        "note": text or "",
        "_author": author,
        "_ts": _validate_iso8601(ts),  # SHARED-029: ISO 8601 검증
    }

    # SHARED-005 충돌 검증
    for existing in prov_list:
        if not isinstance(existing, dict):
            continue
        if existing.get("source_id") == source_id and existing.get("trust_level") != trust_level:
            msg = (
                f"trust 충돌. 기존={{source_id:{existing.get('source_id')}, "
                f"trust_level:{existing.get('trust_level')}}}, "
                f"신규={{source_id:{source_id}, trust_level:{trust_level}}}. 사용자 결정 필요."
            )
            if strict:
                # SHARED-044: strict에서도 user_question 자동 발행 후 raise
                _emit_trust_conflict_user_question(
                    report_dir,
                    paragraph_id=paragraph.get("paragraph_id") or paragraph.get("id"),
                    source_id=source_id,
                    existing_trust=existing.get("trust_level"),
                    new_trust=trust_level,
                    author=author,
                )
                raise ValueError(msg)
            _emit_lenient_warning(msg, source="provenance.trust_conflict")
            # lenient: worst(최저) trust로 강등 + conflicting_values 누적
            conflicting = existing.setdefault("conflicting_values", [])
            conflicting.append({"trust_level": trust_level, "author": author, "ts": new_entry["_ts"]})
            worst = max(
                (existing.get("trust_level") or "tertiary", trust_level),
                key=lambda lv: _TRUST_RANK.get(lv, 9),
            )
            existing["trust_level"] = worst
            # SHARED-044: lenient에서도 user_question 자동 발행 (사용자 최종 결정 요구)
            _emit_trust_conflict_user_question(
                report_dir,
                paragraph_id=paragraph.get("paragraph_id") or paragraph.get("id"),
                source_id=source_id,
                existing_trust=existing.get("trust_level"),
                new_trust=trust_level,
                author=author,
            )
            return existing

    prov_list.append(new_entry)
    return new_entry


def _now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def add_agent_note_to_paragraph(
    paragraph,
    kind,
    author,
    text,
    severity="info",
    refs=None,
    ts=None,
    *,
    replace_existing=False,
    strict=True,
    source_id=None,
    trust_level=None,
    evidence_excerpt=None,
    publisher="",
    reference_date="",
    local_path="",
    local_anchor="",
    external_url="",
    external_fetched_at="",
    external_sha256="",
    ssot_key="",
    ptype="",
    style_hint=None,
    report_dir=None,
):
    """paragraph dict의 `agent_notes[]`에 메모 1개를 추가.

    Parameters
    ----------
    paragraph : dict
        본문 단위 dict (text/provenance 등 보유).
    kind : str
        VALID_KINDS 중 하나.
    author : str
        에이전트 표시명. 권장 매핑은 _KIND_AUTHORS 참조.
    text : str
        메모 본문 (자연어).
    severity : str
        info | warning | blocking
    refs : dict | None
        SSOT 키·라운드·관련 이벤트 ID.
    ts : str | None
        ISO 8601. 없으면 현재 시각.
    replace_existing : bool
        True면 같은 (kind, author)가 이미 있을 때 덮어씀. False면 추가.
    strict : bool
        True면 권한·필드 검증 실패 시 ValueError. False면 경고만.

    Returns
    -------
    dict : 방금 추가된 메모 객체.
    """
    if not isinstance(paragraph, dict):
        raise TypeError("paragraph must be a dict")
    if kind not in VALID_KINDS:
        msg = f"invalid kind: {kind!r} (allowed: {sorted(VALID_KINDS)})"
        if strict:
            raise ValueError(msg)
        _emit_lenient_warning(msg, source="note.kind")

    # P-023 SoR: kind=provenance는 paragraph.provenance[]로 강제 라우팅
    if kind == "provenance":
        return _add_provenance_to_paragraph(
            paragraph,
            author=author,
            text=text,
            source_id=source_id,
            trust_level=trust_level,
            evidence_excerpt=evidence_excerpt or "",
            publisher=publisher,
            reference_date=reference_date,
            local_path=local_path,
            local_anchor=local_anchor,
            external_url=external_url,
            external_fetched_at=external_fetched_at,
            external_sha256=external_sha256,
            ssot_key=ssot_key,
            ptype=ptype,
            ts=ts,
            strict=strict,
            report_dir=report_dir,  # SHARED-044: user_question 자동 발행용
        )

    if severity not in VALID_SEVERITY:
        msg = f"invalid severity: {severity!r} (allowed: {sorted(VALID_SEVERITY)})"
        if strict:
            raise ValueError(msg)
        _emit_lenient_warning(msg, source="note.severity")
    # SHARED-030 + SHARED-043: prefix 별명 + 영문 alias 허용 _author_allowed 사용
    if not _author_allowed(author, kind):
        msg = (
            f"author {author!r} cannot write kind {kind!r} "
            f"(allowed canonical: {_KIND_AUTHORS.get(kind, [])}; prefix 별명 `<canon>_*`/`<canon>-*` 허용; "
            f"영문 alias는 _AUTHOR_ALIASES 매핑 참조)"
        )
        if strict:
            raise ValueError(msg)
        _emit_lenient_warning(msg, source="note.author")
    if not (text or "").strip():
        raise ValueError("text must be non-empty")

    note = {
        "kind": kind,
        "author": author,
        "ts": _validate_iso8601(ts),  # SHARED-029: ISO 8601 검증
        "text": text.strip(),
        "severity": severity,
    }
    if refs:
        note["refs"] = refs
    # SHARED-039: style_hint 보존 (None이면 미포함). 컨버터의 _normalize_agent_note도 동일 보존(SHARED-040).
    if style_hint:
        if style_hint not in VALID_STYLE_HINTS:
            msg = f"invalid style_hint: {style_hint!r} (allowed: {list(VALID_STYLE_HINTS)})"
            if strict:
                raise ValueError(msg)
            _emit_lenient_warning(msg, source="note.style_hint")
        else:
            note["style_hint"] = style_hint

    notes = paragraph.setdefault("agent_notes", [])
    if not isinstance(notes, list):
        raise TypeError("paragraph['agent_notes'] must be a list")

    # 중복 처리
    for i, existing in enumerate(notes):
        if isinstance(existing, dict) and existing.get("kind") == kind and existing.get("author") == author:
            if replace_existing:
                notes[i] = note
                return note
            # 중복 add — 동일 (kind, author) 다중 메모 (작성자가 의도한 경우)
            break
    notes.append(note)
    return note


# ─── 이하는 CLI 전용 ─────────────────────────────────────────────────

def _resolve_pointer(root, pointer):
    """간이 JSON pointer ($.sections[0].paragraphs[2]) 해석.

    SHARED-015: int(idx) 호출 전에 idx 유효성 검사. 매칭 그룹이 None이거나
    숫자가 아니면 ValueError로 변환하여 호출 측 except가 일괄 처리하도록 함.
    """
    if not pointer or pointer == "$":
        return root
    if not pointer.startswith("$"):
        raise ValueError(f"pointer must start with $: {pointer!r}")
    rest = pointer[1:]
    cur = root
    for token in re.finditer(r"\.([A-Za-z_][A-Za-z0-9_]*)|\[(-?\d+)\]", rest):
        key, idx = token.group(1), token.group(2)
        if key is not None:
            if not isinstance(cur, dict):
                raise ValueError(f"cannot key {key!r} on non-dict at {pointer!r}")
            if key not in cur:
                raise KeyError(f"key not found: {key!r} (at {pointer!r})")
            cur = cur[key]
        else:
            if not isinstance(cur, list):
                raise ValueError(f"cannot index [{idx}] on non-list at {pointer!r}")
            # SHARED-015: int 변환 안전 처리 (idx가 None/비숫자이면 ValueError로 변환)
            if idx is None or not re.fullmatch(r"-?\d+", str(idx)):
                raise ValueError(f"invalid index token {idx!r} at {pointer!r}")
            try:
                cur = cur[int(idx)]
            except (TypeError, ValueError) as exc:
                raise ValueError(f"index {idx!r} 변환 실패 at {pointer!r}: {exc}") from exc
    return cur


def _log_message(report_dir, kind_event, subject, refs, summary, from_actor, decision_basis=""):
    notes_dir = os.path.join(report_dir, "02_agent_notes")
    os.makedirs(notes_dir, exist_ok=True)
    path = os.path.join(notes_dir, "agent_messages.jsonl")
    # P-006 + P-018: append_agent_message의 _build_event_id 위임 (ms + 카운터)
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "99_tools"))
        from append_agent_message import append_message  # type: ignore
        eid = append_message(
            report_dir,
            from_=from_actor,
            to="오케스트레이터",
            kind=kind_event,
            subject=subject,
            refs=refs,
            summary=summary,
            decision_basis=decision_basis or None,
        )
        return eid
    except Exception:
        # 마지막 안전망 — 위임 실패 시 직접 fallback (잠금 포함)
        ts = _now_iso()
        ts_ms = _dt.datetime.now(_dt.timezone.utc).astimezone().isoformat(timespec="milliseconds")
        eid = f"evt_{ts_ms.replace(':', '').replace('.', '')}_{from_actor}"
        obj = {
            "ts": ts,
            "from": from_actor,
            "to": "오케스트레이터",
            "kind": kind_event,
            "subject": subject,
            "refs": refs,
            "summary": summary,
            "decision_basis": decision_basis,
            "event_id": eid,
        }
        with _file_lock(path, exclusive=True):
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(obj, ensure_ascii=False) + "\n")
                f.flush()
        return eid


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="에이전트 메모 추가 헬퍼 (공유)")
    parser.add_argument("--report-dir", required=True, help="보고서별 작업 폴더")
    parser.add_argument("--json-path", required=True, help="대상 JSON 상대 경로 (report-dir 기준)")
    parser.add_argument("--json-pointer", required=True, help="간이 JSON pointer (예: $.sections[0].paragraphs[2])")
    parser.add_argument("--kind", required=True, choices=sorted(VALID_KINDS))
    parser.add_argument("--author", required=True)
    parser.add_argument("--text", required=True)
    parser.add_argument("--severity", default="info", choices=sorted(VALID_SEVERITY))
    parser.add_argument("--ref-ssot-key", action="append", default=[], help="SSOT 키 (반복)")
    parser.add_argument("--ref-round", type=int, default=None)
    parser.add_argument("--ref-event-id", default=None)
    parser.add_argument("--replace-existing", action="store_true")
    parser.add_argument("--lenient", action="store_true", help="권한 검증 위반 시 경고만 (기본은 에러)")
    # SHARED-042: lenient 모드 CI 가시화 옵션
    parser.add_argument(
        "--lenient-exit-zero",
        action="store_true",
        help="lenient 모드에서도 경고 1건 이상이면 종료 코드 1 (기본). 본 옵션 지정 시에만 exit 0.",
    )
    parser.add_argument(
        "--lenient-warnings-file",
        default=None,
        help="lenient 경고를 JSON 파일로 출력 (기본: <json-path>.warnings.json).",
    )
    parser.add_argument("--no-log", action="store_true")
    # SHARED-029: ts ISO 8601 명시 입력 옵션 (생략 시 현재 시각)
    parser.add_argument(
        "--ts",
        default=None,
        help="ISO 8601 형식 ts (예: 2026-05-27T12:34:56+09:00). 미지정 시 현재 시각.",
    )
    # P-023 SoR: kind=provenance 필수/선택 필드
    parser.add_argument("--source-id", default=None, help="kind=provenance 시 필수")
    parser.add_argument("--trust-level", default=None, choices=list(VALID_TRUST_LEVELS) + [None], help="kind=provenance 시 필수")
    parser.add_argument("--evidence-excerpt", default=None, help="kind=provenance 시 필수 (P-017, 400자)")
    parser.add_argument("--prov-type", default="", choices=["", "local", "external"])
    parser.add_argument("--prov-publisher", default="")
    parser.add_argument("--prov-reference-date", default="")
    parser.add_argument("--prov-local-path", default="")
    parser.add_argument("--prov-local-anchor", default="")
    parser.add_argument("--prov-external-url", default="")
    parser.add_argument("--prov-external-fetched-at", default="")
    parser.add_argument("--prov-external-sha256", default="")
    parser.add_argument("--prov-ssot-key", default="")
    # SHARED-039: style_hint CLI 옵션 (P-023 SoR, hp_memo_skill.md §3.4)
    parser.add_argument(
        "--style-hint",
        choices=list(VALID_STYLE_HINTS),
        default=None,
        help="메모 렌더링 힌트(P-023). memo=본문 ※ 단락(기본), memo_field=정식 한컴 메모, footnote/sidebar/warning/reference=차후 구현·현재는 ※ fallback.",
    )
    args = parser.parse_args(argv)

    json_full = os.path.join(args.report_dir, args.json_path)
    if not os.path.exists(json_full):
        sys.stderr.write(f"❌ JSON 파일을 찾을 수 없습니다: {json_full}\n")
        return 2

    # P-006 + P-018: read → modify → write 구간을 락 + atomic write로 보호
    with _file_lock(json_full, exclusive=True):
        with open(json_full, "r", encoding="utf-8") as f:
            root = json.load(f)

        try:
            para = _resolve_pointer(root, args.json_pointer)
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            # SHARED-015: TypeError 추가 (예: int(None), 비호환 비교 등)
            sys.stderr.write(f"❌ JSON pointer 해석 실패: {exc}\n")
            sys.stderr.write(
                "   확인사항: --json-pointer 인자가 `$.sections[i].paragraphs[j]` 형식인지, "
                "대상 인덱스/키가 실제 존재하는지 점검하세요.\n"
            )
            return 2

        if not isinstance(para, dict):
            sys.stderr.write(f"❌ pointer 대상이 dict가 아님 (실제 type: {type(para).__name__}). paragraph dict로 감싸세요.\n")
            return 2

        refs = {}
        if args.ref_ssot_key:
            refs["ssot_keys"] = args.ref_ssot_key
        if args.ref_round is not None:
            refs["round"] = args.ref_round
        if args.ref_event_id:
            refs["related_event_id"] = args.ref_event_id

        # SHARED-029: CLI --ts 입력 사전 검증 (raise 시 사용자 가독 메시지)
        try:
            validated_ts = _validate_iso8601(args.ts) if args.ts is not None else None
        except ValueError as exc:
            sys.stderr.write(f"❌ --ts 검증 실패: {exc}\n")
            return 2

        # SHARED-043: 영문 author → 한글 canonical 변환 (검증/메모/이벤트 모두 정규화)
        canonical_author = _canonicalize_author(args.author)
        try:
            note = add_agent_note_to_paragraph(
                para,
                kind=args.kind,
                author=canonical_author,
                text=args.text,
                severity=args.severity,
                refs=refs or None,
                ts=validated_ts,
                replace_existing=args.replace_existing,
                strict=not args.lenient,
                source_id=args.source_id,
                trust_level=args.trust_level,
                evidence_excerpt=args.evidence_excerpt,
                publisher=args.prov_publisher,
                reference_date=args.prov_reference_date,
                local_path=args.prov_local_path,
                local_anchor=args.prov_local_anchor,
                external_url=args.prov_external_url,
                external_fetched_at=args.prov_external_fetched_at,
                external_sha256=args.prov_external_sha256,
                ssot_key=args.prov_ssot_key,
                ptype=args.prov_type,
                style_hint=args.style_hint,
                report_dir=args.report_dir,  # SHARED-044: trust 충돌 user_question 발행
            )
        except (TypeError, ValueError) as exc:
            sys.stderr.write(f"❌ 메모 추가 실패: {exc}\n")
            return 2

        _atomic_write_json(json_full, root)

    if not args.no_log:
        _log_message(
            args.report_dir,
            "decision",
            f"agent_note 추가 — {args.kind}/{canonical_author}",
            {"files": [args.json_path], "json_pointer": args.json_pointer},
            f"text: {note['text'][:80]}{'…' if len(note['text']) > 80 else ''} / severity: {note['severity']}",
            from_actor=canonical_author,  # SHARED-043: 한글 canonical 통일
            decision_basis=f"_shared/hp_memo_skill.md §2 스키마",
        )

    # SHARED-042: lenient 모드 경고 출력 + 종료 코드 결정 (CI 가시화 SoR)
    exit_code = 0
    if _LENIENT_WARNINGS:
        warnings_file = args.lenient_warnings_file or (json_full + ".warnings.json")
        try:
            with open(warnings_file, "w", encoding="utf-8") as wf:
                json.dump(
                    {
                        "ok": True,
                        "warnings_count": len(_LENIENT_WARNINGS),
                        "warnings": _LENIENT_WARNINGS,
                        "json_path": args.json_path,
                        "json_pointer": args.json_pointer,
                    },
                    wf,
                    ensure_ascii=False,
                    indent=2,
                )
            sys.stderr.write(
                f"⚠ lenient 경고 {len(_LENIENT_WARNINGS)}건 — {warnings_file} 기록\n"
            )
        except OSError as exc:
            sys.stderr.write(f"⚠ lenient warnings 파일 쓰기 실패: {exc}\n")
        # 기본: 경고 1건 이상이면 종료 코드 1 → CI에서 검출
        if not args.lenient_exit_zero:
            exit_code = 1

    print(json.dumps({"ok": True, "added": note, "json_path": args.json_path, "json_pointer": args.json_pointer, "lenient_warnings_count": len(_LENIENT_WARNINGS)}, ensure_ascii=False, indent=2))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
