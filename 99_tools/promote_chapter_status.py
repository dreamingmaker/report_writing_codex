#!/usr/bin/env python3
"""promote_chapter_status.py — 챕터 JSON `user_review_status` 강제 전이 헬퍼 (v14+ P-004).

배경 (SCHEMA-002 / STATE-001 / STATE-003 / STATE-006):
  - `99_tools/merge_chapter_drafts.py:59`의 `_VALID_STATUS = {"revised",
    "reviewed", "ready_for_convert", "auto_quality_round"}`는 `approved`를
    포함하지 않아, 작성자 상태머신의 `approved` 챕터를 컨버터 merge에
    그대로 투입할 수 없음.
  - 동시에 v13 상태머신은 `approved → revised → reviewed → ready_for_convert`
    경로를 갖지만, 수정자/리뷰어/팩트체커 통과 후 상태가 자동으로 전이되지
    않아 `merge_chapter_drafts.py`가 차단되는 사례 발생.

본 헬퍼의 역할 (P-004 옵션 B — 강제 전이 헬퍼):
  - 오케스트레이터가 컨버터 호출 직전 본 헬퍼를 실행하여 챕터 JSON의
    `user_review_status`를 명시 전이로 승격.
  - 전이 시 `revision_log.md`에 자동 기록 (날짜·챕터·이전상태·새상태·사유).
  - `agent_messages.jsonl`에 `kind: decision` 이벤트를 자동 append (P-018
    atomic write는 `append_agent_message.py`가 보장).

허용 전이 (v14+ SoR + v18+ P-035):
  - approved → ready_for_convert        (사용자 검수 통과 후 직행, 수정자 SKIP 시)
  - approved → revised                  (수정자 큐 진입)
  - revised → reviewed                  (리뷰어·팩트체커 통과)
  - reviewed → ready_for_convert        (체커 단락 품질 OK)
  - ready_for_convert ↔ auto_quality_round (체커 검출 → 작성자 자동 라운드)
  - auto_quality_round → auto_quality_round (라운드 N→N+1, P-008 max 3회)
  - needs_more_info → pending_user_review (사용자 답변 수신)
  - ready_for_convert ↔ render_quality_round (P-035: validate_render_output blocking 검출 → 재빌드 사이클)
  - render_quality_round → render_quality_round (P-035 라운드 N→N+1, max 3회)

P-008 정책 (auto_quality_round 카운터):
  - `--round-count N` 인자가 auto_quality_round → auto_quality_round 전이 시 필수
  - N > 3이면 AskUserQuestion(승인/반려/연장) 자동 발행 안내 후 exit 2 (대기)
  - 사용자 결정 전까지는 추가 전이 차단

사용법
------
CLI 단일:
    python promote_chapter_status.py \
        --report-dir "<보고서폴더>" \
        --from approved --to ready_for_convert \
        --chapter ch01 \
        --reason "사용자 챕터 1 즉시 변환 승인"

CLI 일괄(--chapter 미지정 시 from 상태인 모든 챕터에 적용):
    python promote_chapter_status.py \
        --report-dir "<보고서폴더>" \
        --from approved --to ready_for_convert \
        --reason "사용자 일괄 승인"

종료 코드:
    0 — 정상 (1건 이상 전이 또는 dry-run 성공)
    1 — 인자 오류 또는 허용되지 않은 전이
    2 — 파일 입출력 오류
    3 — 일치하는 챕터 없음 (--strict 시)
"""
from __future__ import annotations

import argparse
import datetime as _dt
import glob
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

# --- 허용 전이 표 (SoR) -----------------------------------------------------
_ALLOWED_TRANSITIONS = {
    ("approved", "ready_for_convert"),
    ("approved", "revised"),
    ("revised", "reviewed"),
    ("reviewed", "ready_for_convert"),
    ("reviewed", "revision_requested"),  # LOOP-003: 리뷰 통과 후 사용자 후속 거절 허용
    ("ready_for_convert", "auto_quality_round"),
    ("auto_quality_round", "ready_for_convert"),
    ("auto_quality_round", "auto_quality_round"),  # P-008 라운드 N→N+1
    ("needs_more_info", "pending_user_review"),
    ("pending_user_review", "revision_requested"),  # STATE-004 사용자 수정 요청
    ("revision_requested", "pending_user_review"),  # STATE-004 작성자 재제출
    ("pending_user_review", "approved"),
    ("pending_user_review", "needs_more_info"),
    # P-035 SoR: 렌더링 시각 결함 검출 시 재빌드·재검수 사이클 (auto_quality_round와 병렬)
    ("ready_for_convert", "render_quality_round"),
    ("render_quality_round", "ready_for_convert"),
    ("render_quality_round", "render_quality_round"),  # P-035 라운드 N→N+1
}

# P-008: auto_quality_round 자동 라운드 최대 횟수
_AUTO_QUALITY_MAX_ROUNDS = 3

# P-035: render_quality_round 자동 재빌드 라운드 최대 횟수 (P-008과 일관)
_RENDER_QUALITY_MAX_ROUNDS = 3

# STATE-004 SoR: revision_requested (사용자 수정 요청) 자기 라운드 최대 횟수.
# round_count > 3 이면 helper가 AskUserQuestion(승인/반려/연장) 안내 후 exit 2.
_REVISION_REQUESTED_MAX_ROUNDS = 3

# 모든 상태 (검증용)
_ALL_STATES = {
    "pending_user_review", "approved", "revision_requested", "needs_more_info",
    "revised", "reviewed", "ready_for_convert", "auto_quality_round",
    "render_quality_round",  # P-035 SoR
}


def _now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def _load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_json_atomic(path, obj):
    """P-018: tempfile + os.replace 로 atomic write."""
    import tempfile
    dir_ = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(prefix=".promote_", suffix=".json.tmp", dir=dir_)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise


def _find_chapter_files(report_dir, chapter=None):
    """`03_chapter_drafts/` 아래 챕터별 최신 JSON을 수집.

    파일 명명 규약: `ch01_*.json`, `ch02_*.json` 등. `chapter`가 주어지면
    해당 prefix만, 비어 있으면 모든 챕터.
    """
    drafts_dir = os.path.join(report_dir, "03_chapter_drafts")
    if not os.path.isdir(drafts_dir):
        return []
    pattern = f"{chapter}_*.json" if chapter else "ch*_*.json"
    matches = sorted(glob.glob(os.path.join(drafts_dir, pattern)))
    return matches


def _append_revision_log(report_dir, chapter_id, from_state, to_state, reason, file_path):
    log_path = os.path.join(report_dir, "03_chapter_drafts", "revision_log.md")
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    # ORCH-030 SoR: Windows backslash → forward slash 정규화.
    rel_path = os.path.relpath(file_path, report_dir).replace("\\", "/")
    line = (
        f"| {_now_iso()} | {chapter_id} | {from_state} → {to_state} | "
        f"promote_chapter_status.py | {reason} | `{rel_path}` |\n"
    )
    header_needed = not os.path.exists(log_path)
    with open(log_path, "a", encoding="utf-8") as f:
        if header_needed:
            f.write("# 챕터 상태 전이 로그 (revision_log.md)\n\n")
            f.write("| ts | chapter | transition | actor | reason | file |\n")
            f.write("|---|---|---|---|---|---|\n")
        f.write(line)


def _append_agent_message(report_dir, chapter_id, from_state, to_state, reason, file_path):
    """append_agent_message.append_message 사용 (있으면). 없으면 raw append."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from append_agent_message import append_message  # type: ignore
        append_message(
            report_dir,
            from_="오케스트레이터",
            to="컨버터",
            kind="decision",
            subject=f"챕터 {chapter_id} 상태 전이 {from_state} → {to_state}",
            # ORCH-030 SoR: forward slash 정규화.
            refs={"files": [os.path.relpath(file_path, report_dir).replace("\\", "/")]},
            summary=reason,
            decision_basis="P-004 (promote_chapter_status.py)",
        )
    except Exception as exc:  # pragma: no cover
        sys.stderr.write(f"[warn] agent_messages.jsonl append 실패: {exc}\n")


def promote(report_dir, from_state, to_state, *, chapter=None, reason="", dry_run=False, strict=False, round_count=None):
    if (from_state, to_state) not in _ALLOWED_TRANSITIONS:
        raise ValueError(
            f"허용되지 않은 전이: {from_state} → {to_state}. 허용 표 = {sorted(_ALLOWED_TRANSITIONS)}"
        )
    if from_state not in _ALL_STATES or to_state not in _ALL_STATES:
        raise ValueError(f"알 수 없는 상태 값: from={from_state} to={to_state}")
    if not reason:
        raise ValueError("--reason 은 필수 (사용자 결정 근거 또는 시스템 트리거 기록)")

    # P-008: auto_quality_round → auto_quality_round 카운터 검증
    if from_state == "auto_quality_round" and to_state == "auto_quality_round":
        if round_count is None:
            raise ValueError(
                "auto_quality_round → auto_quality_round 전이는 --round-count N 필수 (P-008)"
            )
        if round_count > _AUTO_QUALITY_MAX_ROUNDS:
            sys.stderr.write(
                f"⛔ P-008 위반: auto_quality_round {round_count}회 초과 (max {_AUTO_QUALITY_MAX_ROUNDS}). "
                f"AskUserQuestion(승인/반려/연장) 자동 발행 후 사용자 결정 대기 필요.\n"
            )
            sys.exit(2)

    # P-035: render_quality_round → render_quality_round 카운터 검증 (P-008과 동일 규칙)
    if from_state == "render_quality_round" and to_state == "render_quality_round":
        if round_count is None:
            raise ValueError(
                "render_quality_round → render_quality_round 전이는 --round-count N 필수 (P-035)"
            )
        if round_count > _RENDER_QUALITY_MAX_ROUNDS:
            sys.stderr.write(
                f"⛔ P-035 위반: render_quality_round {round_count}회 초과 (max {_RENDER_QUALITY_MAX_ROUNDS}). "
                f"AskUserQuestion(승인/반려/연장) 자동 발행 후 사용자 결정 대기 필요.\n"
            )
            sys.exit(2)

    # STATE-004 SoR: revision_requested 재라운드 카운터 검증 (사용자 수정 요청 무한 루프 방지).
    # pending_user_review → revision_requested 진입 시 --round-count N으로 누적 횟수를 전달.
    # N > 3이면 AskUserQuestion(승인/반려/연장) 안내 후 exit 2.
    if from_state == "pending_user_review" and to_state == "revision_requested":
        if round_count is not None and round_count > _REVISION_REQUESTED_MAX_ROUNDS:
            sys.stderr.write(
                f"⛔ STATE-004 위반: revision_requested {round_count}회 초과 "
                f"(max {_REVISION_REQUESTED_MAX_ROUNDS}). "
                f"AskUserQuestion(승인/반려/연장) 자동 발행 후 사용자 결정 대기 필요.\n"
            )
            sys.exit(2)

    files = _find_chapter_files(report_dir, chapter=chapter)
    if not files:
        msg = f"챕터 파일 없음 (report_dir={report_dir}, chapter={chapter})"
        if strict:
            raise FileNotFoundError(msg)
        sys.stderr.write(f"[warn] {msg}\n")
        return []

    transitioned = []
    for path in files:
        try:
            doc = _load_json(path)
        except (OSError, json.JSONDecodeError) as exc:
            sys.stderr.write(f"[skip] 읽기 실패 {path}: {exc}\n")
            continue

        current = doc.get("user_review_status")
        if current != from_state:
            sys.stderr.write(f"[skip] {os.path.basename(path)} 상태 불일치 (현재={current}, 기대={from_state})\n")
            continue

        chapter_id = doc.get("chapter_id") or os.path.basename(path).split("_")[0]

        if dry_run:
            print(f"[dry-run] {chapter_id}: {from_state} → {to_state} ({path})")
            transitioned.append({"chapter_id": chapter_id, "path": path, "from": from_state, "to": to_state})
            continue

        doc["user_review_status"] = to_state
        doc.setdefault("status_history", []).append({
            "ts": _now_iso(),
            "from": from_state,
            "to": to_state,
            "actor": "promote_chapter_status.py",
            "reason": reason,
        })

        _save_json_atomic(path, doc)
        _append_revision_log(report_dir, chapter_id, from_state, to_state, reason, path)
        _append_agent_message(report_dir, chapter_id, from_state, to_state, reason, path)

        print(f"✅ {chapter_id}: {from_state} → {to_state} ({os.path.relpath(path, report_dir).replace(chr(92), '/')})")
        transitioned.append({"chapter_id": chapter_id, "path": path, "from": from_state, "to": to_state})

    return transitioned


def auto_enter_quality_round(report_dir, *, dry_run=False, strict=False):
    """ORCH-017 (P-004/P-008): 체커 보고서에 violations 발견 시 자동 진입.

    `05_final/final_report_para_quality.json`을 읽어 violations[]가 있으면
    각 violation의 chapter_id 별로 그룹핑 후 `ready_for_convert → auto_quality_round`
    전이를 일괄 promote. 사용자 개입 없이 시스템 자동 진입을 지원한다.

    Returns:
        list[dict]: promote() 결과 (transitioned). violations 없거나 보고서 미존재 시 [].
    """
    para_path = os.path.join(report_dir, "05_final", "final_report_para_quality.json")
    if not os.path.exists(para_path):
        sys.stderr.write(f"[info] 체커 보고서 없음, 자동 진입 skip: {para_path}\n")
        return []
    try:
        data = _load_json(para_path)
    except (OSError, json.JSONDecodeError) as exc:
        sys.stderr.write(f"[warn] 체커 보고서 읽기 실패: {exc}\n")
        return []
    violations = data.get("violations") or []
    if not violations:
        return []
    chapters = sorted({v.get("chapter_id") for v in violations if v.get("chapter_id")})
    if not chapters:
        sys.stderr.write(
            "[warn] violations에 chapter_id 누락 — 단락 라운드 자동 진입 불가 (SHARED-023 참조)\n"
        )
        return []
    all_results = []
    reason = f"체커 단락 품질 위반 {len(violations)}건 자동 진입 (ORCH-017)"
    for ch_id in chapters:
        results = promote(
            report_dir,
            "ready_for_convert",
            "auto_quality_round",
            chapter=ch_id,
            reason=reason,
            dry_run=dry_run,
            strict=strict,
        )
        all_results.extend(results)
    return all_results


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report-dir", required=True, help="보고서별 작업 폴더")
    ap.add_argument("--from", dest="from_state", required=False, default=None,
                    choices=sorted(_ALL_STATES))
    ap.add_argument("--to", dest="to_state", required=False, default=None,
                    choices=sorted(_ALL_STATES))
    ap.add_argument("--chapter", default=None, help="단일 챕터 ID prefix (예: ch01). 미지정 시 일괄.")
    ap.add_argument("--reason", default=None, help="전이 사유 (사용자 결정/시스템 트리거)")
    ap.add_argument("--dry-run", action="store_true", help="파일 변경 없이 미리보기")
    ap.add_argument("--strict", action="store_true", help="대상 챕터 없으면 종료코드 3")
    ap.add_argument("--round-count", type=int, default=None,
                    help="auto_quality_round → auto_quality_round 전이 시 라운드 카운트 (P-008, max 3)")
    ap.add_argument("--auto-enter", action="store_true",
                    help="ORCH-017: 체커 보고서 violations 기반 ready_for_convert→auto_quality_round 자동 진입")
    args = ap.parse_args()

    # ORCH-017: 자동 진입 모드
    if args.auto_enter:
        result = auto_enter_quality_round(args.report_dir, dry_run=args.dry_run, strict=args.strict)
        if not result:
            sys.exit(0)
        sys.exit(0)

    if not args.from_state or not args.to_state:
        print("⛔ --auto-enter 미지정 시 --from/--to 필수", file=sys.stderr)
        sys.exit(1)
    if not args.reason:
        print("⛔ --reason 필수 (사용자 결정/시스템 트리거 기록)", file=sys.stderr)
        sys.exit(1)

    try:
        result = promote(
            args.report_dir,
            args.from_state,
            args.to_state,
            chapter=args.chapter,
            reason=args.reason,
            dry_run=args.dry_run,
            strict=args.strict,
            round_count=args.round_count,
        )
    except ValueError as exc:
        print(f"⛔ 인자 오류: {exc}", file=sys.stderr)
        sys.exit(1)
    except FileNotFoundError as exc:
        print(f"⛔ {exc}", file=sys.stderr)
        sys.exit(3)
    except OSError as exc:
        print(f"⛔ 파일 입출력 오류: {exc}", file=sys.stderr)
        sys.exit(2)

    if not result:
        sys.exit(3 if args.strict else 0)
    sys.exit(0)


if __name__ == "__main__":
    main()
