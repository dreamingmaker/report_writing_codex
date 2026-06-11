#!/usr/bin/env python3
"""validate_analyst_inventory.py — 자료분석가 산출물 자동 검증 (v14+ SHARED-019).

`source_validation_checklist.md` §1~§3을 자동 검증하여 `analyst_validation_report.json`을
생성한다. §4~§6은 후속 단계 책임이므로 `skipped`로 기록.

검증 대상 입력:
  - `02_agent_notes/source_inventory.json` — 원천자료 인벤토리
  - `02_agent_notes/analyst_ssot_candidates.json` — SSOT 후보 목록

자동 검증 항목 (간소화 기본 검증):
  §1 입력자료 확인:
    - source_inventory.json 존재 + canonical 최상위 키 `files`에 최소 1건 이상 등록
      (구 `sources`는 호환 fallback alias로만 허용 — SoR은 자료분석가 Agent.md §6.6.1
       JSON 스키마 / source_inventory_skill.md §3, 최상위 키 = `files`)
    - 각 항목에 파일명(file_path)/성격(category)/기준일(reference_date) 필드 존재
  §2 SSOT 후보 검증:
    - analyst_ssot_candidates.json 존재 + 최소 1건 이상 candidate
    - 각 candidate에 ssot_key/value/unit/source_id 필드 존재
    - 충돌 미해소(conflicting_values 비어있지 않은 채로 confidence != needs_user_confirmation) 검출
  §3 합계·단위 검산:
    - 단위 필드 누락(unit이 빈 문자열인 수치 candidate) 검출
    - 동일 ssot_key가 여러 source에서 충돌하는데 needs_user_confirmation 미부여 검출

사용:
    python validate_analyst_inventory.py --report-dir "<보고서폴더>"
    python validate_analyst_inventory.py --report-dir "<보고서폴더>" --verbose

종료 코드:
    0 = passed (overall_status=passed)
    1 = 일반 오류
    2 = 보고서 폴더 미존재 또는 핵심 자산 누락
    3 = failed (overall_status=failed, blocking_items 있음)
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import sys

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass  # 드문 환경 안전


def _now_iso():
    return _dt.datetime.now(_dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def _today():
    return _dt.date.today().isoformat()


def _load_json(path, default=None):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        sys.stderr.write(f"⚠ JSON 로드 실패: {path} — {exc}\n")
        return default


def _atomic_write_json(path, obj):
    """tempfile + os.replace 원자적 쓰기 (P-018)."""
    import tempfile
    dir_ = os.path.dirname(path) or "."
    os.makedirs(dir_, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".validate_", suffix=".json", dir=dir_)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _check_section_1(report_dir):
    """§1 입력자료 확인."""
    path = os.path.join(report_dir, "02_agent_notes", "source_inventory.json")
    inv = _load_json(path, default=None)
    items = []
    if inv is None:
        return {"status": "failed", "items": items, "notes": f"{path} 미존재"}
    # canonical 최상위 키는 `files` (자료분석가 Agent.md §6.6.1 source_inventory.json 스키마 /
    # source_inventory_skill.md §3 SoR — 플래너·작성자·팩트체커·컨버터가 read).
    # `sources`는 구버전 호환 alias로만 허용 (files 우선). dict가 아니면(bare list) 그대로 사용.
    if isinstance(inv, dict):
        sources = inv.get("files")
        if sources is None:
            sources = inv.get("sources")
    else:
        sources = inv
    if not isinstance(sources, list):
        return {"status": "failed", "items": items,
                "notes": "files 배열 형식 아님 (canonical 최상위 키 `files` 누락 — Agent.md §6.6.1 / source_inventory_skill.md §3 SoR)"}
    if not sources:
        return {"status": "failed", "items": items, "notes": "source_inventory(`files`)가 비어 있음"}
    failed = 0
    for s in sources:
        if not isinstance(s, dict):
            continue
        # 필수 키: 파일명, 성격, 기준일 (canonical: file_path / category / reference_date — 한/영·alias 허용)
        has_name = bool(s.get("file_path") or s.get("path") or s.get("filename") or s.get("file"))
        has_kind = bool(s.get("category") or s.get("kind") or s.get("성격"))
        has_date = bool(s.get("reference_date") or s.get("기준일") or s.get("date"))
        item = {
            "source_id": s.get("source_id") or s.get("file_path") or s.get("file"),
            "has_file": has_name,
            "has_kind": has_kind,
            "has_date": has_date,
        }
        if not (has_name and has_kind and has_date):
            item["status"] = "failed"
            failed += 1
        else:
            item["status"] = "ok"
        items.append(item)
    return {
        "status": "passed" if failed == 0 else "failed",
        "items": items,
        "notes": f"총 {len(items)}건 중 {failed}건 누락",
    }


def _check_section_2(report_dir):
    """§2 SSOT 후보 검증."""
    path = os.path.join(report_dir, "02_agent_notes", "analyst_ssot_candidates.json")
    cand = _load_json(path, default=None)
    items = []
    if cand is None:
        return {"status": "failed", "items": items, "notes": f"{path} 미존재"}
    candidates = cand.get("ssot_candidates") if isinstance(cand, dict) else cand
    if not isinstance(candidates, list):
        return {"status": "failed", "items": items, "notes": "ssot_candidates 배열 형식 아님"}
    if not candidates:
        return {"status": "failed", "items": items, "notes": "ssot_candidates가 비어 있음"}
    failed = 0
    for c in candidates:
        if not isinstance(c, dict):
            continue
        ssot_key = c.get("ssot_key") or c.get("key") or ""
        value = c.get("value")
        source_id = c.get("source_id") or c.get("source_file")
        conflicting = c.get("conflicting_values") or []
        confidence = (c.get("trust_level") or c.get("confidence") or "").lower()
        item = {
            "ssot_key": ssot_key,
            "has_value": value is not None and value != "",
            "has_source_id": bool(source_id),
        }
        problem = []
        if not ssot_key:
            problem.append("ssot_key 누락")
        if value is None or value == "":
            problem.append("value 누락")
        if not source_id:
            problem.append("source_id 누락")
        # 충돌 미해소: conflicting_values가 있는데 needs_user_confirmation이 아니면 차단
        if conflicting and confidence != "needs_user_confirmation":
            problem.append(f"충돌 미해소(confidence={confidence!r})")
        item["problems"] = problem
        item["status"] = "failed" if problem else "ok"
        if problem:
            failed += 1
        items.append(item)
    return {
        "status": "passed" if failed == 0 else "failed",
        "items": items,
        "notes": f"총 {len(items)}건 중 {failed}건 문제",
    }


def _check_section_3(report_dir):
    """§3 합계·단위 검산 (간소화)."""
    path = os.path.join(report_dir, "02_agent_notes", "analyst_ssot_candidates.json")
    cand = _load_json(path, default=None)
    items = []
    if cand is None:
        return {"status": "skipped", "items": items, "notes": "ssot_candidates 미존재 — 검증 불가"}
    candidates = cand.get("ssot_candidates") if isinstance(cand, dict) else cand
    if not isinstance(candidates, list) or not candidates:
        return {"status": "skipped", "items": items, "notes": "candidates 비어 있음 — 검증 불가"}
    failed = 0
    for c in candidates:
        if not isinstance(c, dict):
            continue
        value = c.get("value")
        unit = c.get("unit") or ""
        ssot_key = c.get("ssot_key") or ""
        # 숫자 값인데 단위 누락 검출
        is_numeric = isinstance(value, (int, float)) or (
            isinstance(value, str) and value.replace(",", "").replace(".", "").replace("-", "").isdigit()
        )
        if is_numeric and not unit:
            items.append({"ssot_key": ssot_key, "issue": "수치 candidate에 unit 누락", "status": "failed"})
            failed += 1
    return {
        "status": "passed" if failed == 0 else "failed",
        "items": items,
        "notes": f"단위 누락 {failed}건",
    }


# ORCH-023 (P-010): trust_level 강제 검증 — 외부수집 거부 시 본문 provenance가 tertiary 이하인지 검사
_TRUST_LEVEL_RANK = {
    "needs_check": -1,
    "tertiary": 1,
    "secondary": 2,
    "primary": 3,
    "verified": 4,
    "needs_user_confirmation": 5,
}


def _check_trust_levels_when_denied(report_dir):
    """ORCH-023: research_consent.json이 denied인 경우 본문 paragraph.provenance[]의 trust_level
    이 tertiary 이하(공식 1차 출처 사용 금지)인지 검증.

    위반 시 02_agent_notes/trust_level_validation.json 별도 발행 + items에 위반 목록 누적.
    overall_status는 violations>0 시 failed.
    """
    consent_path = os.path.join(report_dir, "02_agent_notes", "research_consent.json")
    if not os.path.exists(consent_path):
        return {"status": "skipped", "notes": "research_consent.json 없음 — 거부 모드 미적용", "items": []}
    consent = _load_json(consent_path, {}) or {}
    decision = (consent.get("decision") or consent.get("status") or "").lower()
    if decision != "denied":
        return {"status": "skipped", "notes": f"research_consent.decision={decision} (denied 아님)", "items": []}

    # 본문 traverse: 03_chapter_drafts/*.json + 05_final/final_report.json
    import glob
    targets = []
    drafts_dir = os.path.join(report_dir, "03_chapter_drafts")
    if os.path.isdir(drafts_dir):
        targets.extend(sorted(glob.glob(os.path.join(drafts_dir, "*.json"))))
    final_path = os.path.join(report_dir, "05_final", "final_report.json")
    if os.path.exists(final_path):
        targets.append(final_path)

    violations = []

    def _walk(node, file_path):
        if isinstance(node, dict):
            provenance = node.get("provenance")
            if isinstance(provenance, list):
                for p in provenance:
                    if not isinstance(p, dict):
                        continue
                    tl = (p.get("trust_level") or "").lower()
                    rank = _TRUST_LEVEL_RANK.get(tl, 0)
                    # tertiary(1) 이하만 허용 — primary/verified는 위반
                    if rank > _TRUST_LEVEL_RANK["tertiary"]:
                        # ORCH-030 SoR: forward slash 정규화.
                        violations.append({
                            "file": os.path.relpath(file_path, report_dir).replace("\\", "/"),
                            "source_id": p.get("source_id"),
                            "trust_level": tl,
                            "paragraph_id": node.get("paragraph_id") or node.get("id"),
                            "rule": "P-010: 외부수집 거부 시 tertiary 이하 강제",
                        })
            for v in node.values():
                _walk(v, file_path)
        elif isinstance(node, list):
            for x in node:
                _walk(x, file_path)

    for path in targets:
        data = _load_json(path)
        if data is not None:
            _walk(data, path)

    # 별도 보고서 발행
    report_path = os.path.join(report_dir, "02_agent_notes", "trust_level_validation.json")
    _atomic_write_json(report_path, {
        "generated_at": _now_iso(),
        "generator": "validate_analyst_inventory.py::_check_trust_levels_when_denied",
        "research_consent": decision,
        "violations": violations,
        "violation_count": len(violations),
        "rule": "P-010: research_consent=denied → 본문 trust_level은 tertiary 이하만 허용",
    })

    status = "failed" if violations else "passed"
    notes = (
        f"P-010 위반 {len(violations)}건 — 외부수집 거부 모드에서 primary/verified 출처 사용 금지"
        if violations else "P-010 준수 — 본문 trust_level 모두 tertiary 이하"
    )
    return {"status": status, "notes": notes, "items": violations, "report_path": os.path.relpath(report_path, report_dir).replace("\\", "/")}


def build_report(report_dir):
    s1 = _check_section_1(report_dir)
    s2 = _check_section_2(report_dir)
    s3 = _check_section_3(report_dir)
    # ORCH-023: P-010 외부수집 거부 시 trust_level 검증
    s_trust = _check_trust_levels_when_denied(report_dir)
    blocking = []
    for sec_name, sec in (("section_1_input_check", s1), ("section_2_ssot_verify", s2), ("section_3_aggregation_unit", s3)):
        if sec.get("status") == "failed":
            for it in sec.get("items", []):
                if it.get("status") == "failed":
                    blocking.append({"section": sec_name, "detail": it})
    # ORCH-023: trust_level 위반도 blocking에 누적
    if s_trust.get("status") == "failed":
        for it in s_trust.get("items", []):
            blocking.append({"section": "trust_level_validation", "detail": it})
    overall = "failed" if any(s.get("status") == "failed" for s in (s1, s2, s3, s_trust)) else "passed"
    # SHARED-051: §5 자동 trigger — 자료 충돌(blocking)이 발견되면 user_question 이벤트 자동 발행
    section_5_items = []
    for b in blocking:
        # §3에서 검출된 충돌 항목을 §5 사용자 질문 후보로 매핑
        if b.get("kind") in ("conflict_unresolved", "unit_missing", "trust_conflict", "duplicate_value_unresolved"):
            section_5_items.append({
                "trigger_kind": b.get("kind"),
                "ssot_key": b.get("ssot_key"),
                "subject": f"자료 충돌 미해소 — {b.get('ssot_key')} ({b.get('kind')})",
                "options": [
                    "옵션 A: 자료분석가 재호출하여 충돌 해소",
                    "옵션 B: 신뢰도 높은 출처 1개 선택",
                    "옵션 C: needs_user_confirmation으로 잠금 + 후속 단계 차단",
                ],
                "recommended": "옵션 A (자료분석가 재호출)",
            })
    section_5 = {
        "status": "auto_triggered" if section_5_items else "skipped",
        "notes": (
            "SHARED-051: §5 자동 trigger — blocking_items 기반 user_question 이벤트 발행 대상"
            if section_5_items else "blocking_items 없음 — 사용자 확인 불필요"
        ),
        "items": section_5_items,
    }

    return {
        "report_id": _today(),
        "generated_at": _now_iso(),
        "generator": "validate_analyst_inventory.py",
        "checklist": {
            "section_1_input_check": s1,
            "section_2_ssot_verify": s2,
            "section_3_aggregation_unit": s3,
            "section_4_body_check": {"status": "skipped", "notes": "작성자/리뷰어/팩트체커 단계 책임"},
            "section_5_user_confirmation": section_5,
            "section_6_factcheck_fail": {"status": "skipped", "notes": "팩트체커 단계 책임"},
            "section_trust_level_p010": s_trust,  # ORCH-023
        },
        "overall_status": overall,
        "blocking_items": blocking,
    }


def _emit_section5_user_questions(report_dir, section_5_items):
    """SHARED-051: §5 trigger 항목별 user_question 이벤트 자동 발행.

    `append_agent_message.append_message`에 위임. 실패 시 silent.
    오케스트레이터가 agent_messages.jsonl을 폴링하여 AskUserQuestion 발행.
    """
    if not section_5_items:
        return 0
    sent = 0
    try:
        sys.path.insert(0, os.path.dirname(__file__))
        from append_agent_message import append_message  # type: ignore
        for item in section_5_items:
            try:
                append_message(
                    report_dir,
                    from_="자료분석가",
                    to="사용자",
                    kind="user_question",
                    subject=item["subject"],
                    refs={
                        "ssot_key": item.get("ssot_key"),
                        "options": item.get("options", []),
                        "recommended": item.get("recommended"),
                        "trigger_kind": item.get("trigger_kind"),
                    },
                    summary=item["subject"],
                    decision_basis="_shared/source_validation_checklist.md §5 / SHARED-051",
                )
                sent += 1
            except Exception as exc:
                sys.stderr.write(f"⚠ user_question 발행 실패(item={item.get('ssot_key')}): {exc}\n")
    except Exception as exc:
        sys.stderr.write(f"⚠ append_agent_message 위임 실패: {exc}\n")
    return sent


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "자료분석가 산출물 자동 검증 (v14+ SHARED-019). "
            "source_validation_checklist §1~§3 자동 검증 + analyst_validation_report.json 출력. "
            "Exit: 0=passed, 1=일반오류, 2=폴더/자산 미존재, 3=failed"
        )
    )
    parser.add_argument("--report-dir", required=True)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)
    if not os.path.isdir(args.report_dir):
        sys.stderr.write(f"❌ 보고서 폴더 미존재: {args.report_dir}\n")
        return 2
    notes_dir = os.path.join(args.report_dir, "02_agent_notes")
    if not os.path.isdir(notes_dir):
        sys.stderr.write(f"❌ 02_agent_notes 폴더 미존재: {notes_dir}\n")
        return 2
    report = build_report(args.report_dir)
    out_path = os.path.join(notes_dir, "analyst_validation_report.json")
    _atomic_write_json(out_path, report)
    # SHARED-051: §5 trigger 항목이 있으면 user_question 이벤트 발행
    section_5 = report["checklist"].get("section_5_user_confirmation", {})
    if section_5.get("status") == "auto_triggered":
        sent = _emit_section5_user_questions(args.report_dir, section_5.get("items", []))
        if args.verbose:
            print(f"   section_5 user_question 발행: {sent}건")
    if args.verbose:
        print(f"📝 {out_path}")
        print(f"   overall_status = {report['overall_status']}")
        print(f"   blocking_items = {len(report['blocking_items'])}")
        for sec_name, sec in report["checklist"].items():
            print(f"   - {sec_name}: {sec.get('status')}")
    if report["overall_status"] == "failed":
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
