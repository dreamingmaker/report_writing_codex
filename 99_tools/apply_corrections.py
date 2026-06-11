#!/usr/bin/env python3
"""apply_corrections.py — factcheck_corrections.json status 전이 헬퍼 (FACT-011 / P-024).

배경:
  - 팩트체커는 `04_reviews/factcheck_corrections.json`의 corrections[]를 status=pending으로 생성.
  - 수정자가 본문에 정정 적용. status 변경 권한은 수정자에게 없음 (FACT-011 SoR).
  - 본 헬퍼가 단일 SoR로 status를 전이하며 revision_log.md + agent_messages.jsonl decision 이벤트를
    자동 기록. summary 카운터(applied_by_severity, applied, pending, rejected)도 동시 재계산.

허용 전이:
  pending → applied   (수정자 적용 완료 후 오케스트레이터가 호출)
  pending → rejected  (사용자 거부)
  applied → pending   (롤백, 예외 사례)
  rejected → pending  (재검토 요청)

사용법
------
    python apply_corrections.py \
        --report-dir "<보고서폴더>" \
        --correction-id COR-001 \
        --status applied \
        --reason "수정자가 본문 ch02 p-ch02-12345에 적용"

    # 거부:
    python apply_corrections.py \
        --report-dir "<보고서폴더>" \
        --correction-id COR-002 \
        --status rejected \
        --reason "본문 의도 보존 위해 거부" \
        --by 사용자

종료 코드:
    0 — 정상 (1건 이상 전이 + summary 갱신)
    1 — 인자 오류 또는 허용되지 않은 전이
    2 — 파일 입출력 오류 또는 correction_id 미존재
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import sys
import tempfile

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        pass

# 허용 전이 (SoR)
_ALLOWED_TRANSITIONS = {
    ("pending", "applied"),
    ("pending", "rejected"),
    ("applied", "pending"),
    ("rejected", "pending"),
}

_VALID_STATUS = {"pending", "applied", "rejected"}


def _now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def _atomic_write_json(path: str, obj) -> None:
    dirn = os.path.dirname(path) or "."
    os.makedirs(dirn, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".apply_", suffix=".json.tmp", dir=dirn)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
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


def _recompute_summary(corrections: list) -> dict:
    """ORCH-041 SoR 표준 스키마. by_severity + applied_by_severity 필수."""
    sev_total = {"blocking": 0, "warning": 0, "info": 0}
    sev_applied = {"blocking": 0, "warning": 0, "info": 0}
    applied = 0
    pending = 0
    rejected = 0
    for c in corrections:
        sev = c.get("severity", "warning")
        if sev in sev_total:
            sev_total[sev] += 1
        st = c.get("status", "pending")
        if st == "applied":
            applied += 1
            if sev in sev_applied:
                sev_applied[sev] += 1
        elif st == "pending":
            pending += 1
        elif st == "rejected":
            rejected += 1
    return {
        "total": len(corrections),
        "by_severity": sev_total,
        "applied_by_severity": sev_applied,
        "applied": applied,
        "pending": pending,
        "rejected": rejected,
    }


def _append_revision_log(report_dir: str, correction_id: str, old: str, new: str,
                         reason: str, by: str) -> None:
    path = os.path.join(report_dir, "06_logs", "revision_log.md")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    line = (f"| {_now_iso()} | apply_corrections | {correction_id} | "
            f"{old} → {new} | {by} | {reason} |\n")
    header_needed = not os.path.exists(path) or os.path.getsize(path) == 0
    with open(path, "a", encoding="utf-8") as f:
        if header_needed:
            f.write("# Revision Log\n\n")
            f.write("| 시각 | 헬퍼 | 대상 | 전이 | 주체 | 사유 |\n")
            f.write("|---|---|---|---|---|---|\n")
        f.write(line)


def _append_decision_event(report_dir: str, correction_id: str, old: str, new: str,
                           reason: str, by: str) -> None:
    """append_agent_message에 위임. 실패 시 silent (revision_log가 SoR)."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from append_agent_message import append_message  # type: ignore
        append_message(
            report_dir=report_dir,
            from_=by or "오케스트레이터",
            to="팩트체커",
            kind="decision",
            subject=f"correction {correction_id} {old}→{new}",
            summary=reason[:200],
            refs={"correction_id": correction_id},
        )
    except Exception:
        pass


def apply_correction(report_dir: str, correction_id: str, new_status: str,
                     reason: str, by: str) -> int:
    if new_status not in _VALID_STATUS:
        print(f"[error] new_status={new_status} not in {_VALID_STATUS}", file=sys.stderr)
        return 1
    path = os.path.join(report_dir, "04_reviews", "factcheck_corrections.json")
    if not os.path.exists(path):
        print(f"[error] factcheck_corrections.json missing: {path}", file=sys.stderr)
        return 2
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    corrections = data.get("corrections", [])
    target = None
    for c in corrections:
        if c.get("correction_id") == correction_id:
            target = c
            break
    if target is None:
        print(f"[error] correction_id={correction_id} not found", file=sys.stderr)
        return 2
    old_status = target.get("status", "pending")
    if (old_status, new_status) not in _ALLOWED_TRANSITIONS:
        print(f"[error] transition {old_status}→{new_status} not allowed", file=sys.stderr)
        return 1
    target["status"] = new_status
    if new_status == "rejected":
        target["rejected_reason"] = reason or target.get("rejected_reason", "")
        target["rejected_at"] = _now_iso()
        target["rejected_by"] = by or "사용자"
    elif new_status == "applied":
        target.setdefault("applied_at", _now_iso())
        target.setdefault("applied_by", by or "수정자")
    data["summary"] = _recompute_summary(corrections)
    _atomic_write_json(path, data)
    _append_revision_log(report_dir, correction_id, old_status, new_status, reason, by)
    _append_decision_event(report_dir, correction_id, old_status, new_status, reason, by)
    print(f"[ok] {correction_id}: {old_status} → {new_status}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="factcheck_corrections.json status 전이 헬퍼 (FACT-011)")
    p.add_argument("--report-dir", required=True)
    p.add_argument("--correction-id", required=True)
    p.add_argument("--status", required=True, choices=sorted(_VALID_STATUS))
    p.add_argument("--reason", default="")
    p.add_argument("--by", default="")
    args = p.parse_args(argv)
    return apply_correction(
        report_dir=args.report_dir,
        correction_id=args.correction_id,
        new_status=args.status,
        reason=args.reason,
        by=args.by,
    )


if __name__ == "__main__":
    sys.exit(main())
