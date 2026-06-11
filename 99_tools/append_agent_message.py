#!/usr/bin/env python3
"""append_agent_message.py — agent_messages.jsonl 안전 append 헬퍼 (v13+).

모든 에이전트가 `<보고서폴더>/02_agent_notes/agent_messages.jsonl`에 1줄을
일관된 포맷으로 append할 수 있도록 한다. 멀티 프로세스 환경에서도 충돌 없이
쓸 수 있도록 advisory lock(`portalocker`)을 사용하고, 미설치 시 OS-native
lock(Windows: `msvcrt.locking`, POSIX: `fcntl.flock`)으로 fallback. 모든 OS에서
동시성 안전. portalocker 설치 권장: `pip install portalocker>=2.0` (P-006 SoR).

본 헬퍼가 해결하는 v12 공백 (v13 MEDIUM-3):
  - v12에서는 모든 에이전트가 직접 파일에 append. multi-process 환경에서
    `portalocker` 사용을 "권장"만 했으나 실제 헬퍼는 미구현 (`99_tools`에
    `append_agent_message.py` 차후 보완 항목으로 명시).
  - 본 헬퍼로 모든 에이전트가 동일 entry point를 거치면 로그 손실·중복 위험
    제거. Claude 단일 세션 환경에서도 일관된 포맷 강제 효과.

스키마 준수
----------
최상위 `Agent.md §6.5` 스키마의 필수 필드(`ts`, `from`, `to`, `kind`,
`subject`, `event_id`)와 선택 필드(`refs`, `summary`, `decision_basis`)를
모두 지원.

`event_id`는 명시되지 않으면 `evt_<ISO 8601>_<from>` 형식으로 자동 생성.

사용법
------
CLI:
    python append_agent_message.py \\
        --report-dir "<보고서폴더>" \\
        --from 자료분석가 \\
        --to 오케스트레이터 \\
        --kind deliverable \\
        --subject "SSOT 후보 71건 제출" \\
        --ref-file 02_agent_notes/analyst_ssot_candidates.json \\
        --summary "원천자료 9개에서 SSOT 후보 71건 추출. 충돌 3건은 needs_check."

Python import:
    from append_agent_message import append_message
    event_id = append_message(
        report_dir="<보고서폴더>",
        from_="자료분석가",
        to="오케스트레이터",
        kind="deliverable",
        subject="SSOT 후보 71건 제출",
        refs={"files": ["02_agent_notes/analyst_ssot_candidates.json"]},
        summary="원천자료 9개에서 SSOT 후보 71건 추출.",
    )

⚠ `from` 키 표기 SoR (SCHEMA-012)
   - CLI 인자: `--from <에이전트명>` (언더스코어 없음)
   - Python import: `append_message(from_=...)` (언더스코어 필수 — Python 예약어 회피)
   - JSONL 결과 키: `"from"` (언더스코어 없음, 직렬화 시 자동 변환)
   세 표기를 혼동하지 말 것. JSONL의 진실은 `"from"`만 사용.

⚠ `summary` 길이 SoR (SCHEMA-020 / P-021)
   - Agent.md §6.5.2 권장 최대 200자. 본 헬퍼는 기본 truncate 안 함.
   - `--max-summary-len N` 지정 시 N자로 자동 truncate(+stderr warning).
   - dispatcher(dispatch_research_requests.py)는 자체 200자 컷 적용.

종료 코드:
    0 — 정상 append
    1 — 잘못된 인자 (kind/from/to 값 검증 실패)
    2 — 파일 쓰기 실패
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import sys

# ORCH-051 SoR (P-051): cp949 PowerShell 환경에서도 이모지/한글 출력이 깨지지 않도록
# stdout/stderr UTF-8 + errors=replace 강제. Python 3.7+ reconfigure 사용.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        pass


_VALID_KINDS = {
    "deliverable", "request", "decision", "warning", "error",
    "user_question", "user_answer",
}


def _now_iso(ms: bool = False) -> str:
    """ISO 8601 timestamp. ms=True 시 milliseconds 단위(P-018 SoR)."""
    spec = "milliseconds" if ms else "seconds"
    return _dt.datetime.now(_dt.timezone.utc).astimezone().isoformat(timespec=spec)


# P-018: ms 단위 + actor당 in-memory 카운터로 동일 ms 내 충돌 방지
_ACTOR_COUNTERS: dict = {}


def _build_event_id(from_actor):
    """event_id 생성. ms 단위 timestamp + actor당 카운터 (P-018 SoR)."""
    safe_actor = (from_actor or "unknown").replace(" ", "_")
    ts = _now_iso(ms=True).replace(":", "").replace(".", "")
    key = f"{ts}_{safe_actor}"
    _ACTOR_COUNTERS[key] = _ACTOR_COUNTERS.get(key, 0) + 1
    counter = _ACTOR_COUNTERS[key]
    suffix = f"_{counter}" if counter > 1 else ""
    return f"evt_{ts}_{safe_actor}{suffix}"


def _os_lock(file_handle):
    """portalocker 미설치 환경 fallback. OS-native advisory lock (P-006 SoR)."""
    if sys.platform == "win32":
        import msvcrt
        try:
            msvcrt.locking(file_handle.fileno(), msvcrt.LK_LOCK, 1)
        except OSError:
            pass  # 잠금 실패해도 진행 (advisory)
    else:
        import fcntl
        fcntl.flock(file_handle.fileno(), fcntl.LOCK_EX)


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


def append_message(
    report_dir,
    *,
    from_,
    to,
    kind,
    subject,
    refs=None,
    summary=None,
    decision_basis=None,
    event_id=None,
    ts=None,
    max_summary_len=None,
):
    """agent_messages.jsonl에 1건 append. event_id 반환.

    max_summary_len: None=무제한(기본). 양수 지정 시 summary가 해당 길이를 초과하면
    `…`을 부착하여 truncate + stderr에 warning 출력. SoR: Agent.md §6.5.2.
    """
    if kind not in _VALID_KINDS:
        raise ValueError(f"invalid kind: {kind} (allowed: {sorted(_VALID_KINDS)})")
    if not from_ or not to or not subject:
        raise ValueError("from_, to, subject는 필수")

    # SoR: Agent.md §6.5.2 summary 길이 권장 200자 (P-021/SCHEMA-020)
    if summary and max_summary_len and len(summary) > max_summary_len:
        print(
            f"⚠ summary {len(summary)}자 → {max_summary_len}자로 truncate (Agent.md §6.5.2 권장)",
            file=sys.stderr,
        )
        summary = summary[: max_summary_len - 1] + "…"

    # ORCH-038: decision/warning/error kind에 decision_basis 권장 (없으면 stderr warning)
    _event_id_preview = event_id or _build_event_id(from_)
    if kind in {"decision", "warning", "error"} and not decision_basis:
        print(
            f"⚠ kind={kind} 이벤트에 decision_basis 권장 (Agent.md §6.5.2). "
            f"event_id={_event_id_preview}",
            file=sys.stderr,
        )

    event = {
        "ts": ts or _now_iso(),
        "from": from_,
        "to": to,
        "kind": kind,
        "subject": subject,
        "event_id": _event_id_preview,
    }
    if refs:
        event["refs"] = refs
    if summary:
        event["summary"] = summary
    if decision_basis:
        event["decision_basis"] = decision_basis

    msg_path = os.path.join(report_dir, "02_agent_notes", "agent_messages.jsonl")
    os.makedirs(os.path.dirname(msg_path), exist_ok=True)

    line = json.dumps(event, ensure_ascii=False) + "\n"

    try:
        import portalocker  # type: ignore
        with open(msg_path, "a", encoding="utf-8") as f:
            portalocker.lock(f, portalocker.LOCK_EX)
            try:
                f.write(line)
                f.flush()
            finally:
                portalocker.unlock(f)
    except ImportError:
        # P-006: portalocker 미설치 시 OS-native lock으로 fallback
        with open(msg_path, "a", encoding="utf-8") as f:
            _os_lock(f)
            try:
                f.write(line)
                f.flush()
            finally:
                _os_unlock(f)

    return event["event_id"]


def _parse_refs(args):
    refs = {}
    if args.ref_file:
        refs["files"] = list(args.ref_file)
    if args.ref_json_path:
        refs["json_paths"] = list(args.ref_json_path)
    if args.ref_related_event_id:
        refs["related_event_id"] = args.ref_related_event_id
    if args.ref_request_id:
        refs["request_id"] = args.ref_request_id
    if args.ref_round is not None:
        refs["round"] = args.ref_round
    if args.ref_ssot_key:
        refs["ssot_keys"] = list(args.ref_ssot_key)
    return refs or None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report-dir", required=True, help="보고서별 작업 폴더")
    ap.add_argument("--from", dest="from_", required=True, help="발신 에이전트 (한국어 표시명)")
    ap.add_argument("--to", required=True, help="수신 에이전트")
    ap.add_argument("--kind", required=True, choices=sorted(_VALID_KINDS))
    ap.add_argument("--subject", required=True)
    ap.add_argument("--summary")
    ap.add_argument("--decision-basis")
    ap.add_argument("--event-id")
    ap.add_argument(
        "--max-summary-len",
        type=int,
        default=None,
        help="summary 최대 길이 (예: 200). 초과 시 자동 truncate + warning. SoR: Agent.md §6.5.2",
    )

    ap.add_argument("--ref-file", action="append", help="refs.files (반복 지정)")
    ap.add_argument("--ref-json-path", action="append", help="refs.json_paths")
    # ORCH-061 SoR (P-061): dash/underscore 표기 혼선 방지 — alias 양쪽 모두 허용.
    # 마스터 Agent.md §6.5.6 헬퍼 절에 인자명 SoR 명시(--ref-related-event-id 권장).
    ap.add_argument(
        "--ref-related-event-id", "--ref_related_event_id",
        dest="ref_related_event_id",
        help=(
            "이전 이벤트와의 관련성 참조 (event_id). "
            "dash/underscore 모두 허용 (--ref-related-event-id 권장). "
            "SoR: Agent.md §6.5.6 헬퍼 인자명 표기"
        ),
    )
    ap.add_argument("--ref-request-id")
    ap.add_argument("--ref-round", type=int)
    ap.add_argument("--ref-ssot-key", action="append")

    args = ap.parse_args()

    try:
        event_id = append_message(
            args.report_dir,
            from_=args.from_,
            to=args.to,
            kind=args.kind,
            subject=args.subject,
            refs=_parse_refs(args),
            summary=args.summary,
            decision_basis=args.decision_basis,
            event_id=args.event_id,
            max_summary_len=args.max_summary_len,
        )
    except ValueError as e:
        print(f"⛔ 인자 오류: {e}", file=sys.stderr)
        sys.exit(1)
    except OSError as e:
        print(f"⛔ 파일 쓰기 실패: {e}", file=sys.stderr)
        sys.exit(2)

    print(event_id)


if __name__ == "__main__":
    main()
