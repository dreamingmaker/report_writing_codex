#!/usr/bin/env python3
"""merge_external_evidence.py — 자료분석가 SSOT 후보 + 리서처 외부 증거 통합기 (v13+).

자료분석가의 `analyst_ssot_candidates.json`과 리서처의 `external_ssot_evidence.json`
및 `external_sources_inventory.json`을 결합하여 후속 에이전트(작성자·팩트체커)가
단일 파일만 읽어도 모든 SSOT 정보를 얻을 수 있는 `ssot_merged.json`을 만든다.

본 헬퍼가 해결하는 v12 공백 (v13 BLOCKING-2):
  - v12 자료분석가 Agent.md §입력에 "(v12+ 병합 입력) 리서처 산출물을 자체
    후보와 병합"이라는 표현이 있지만, 자료분석가는 SSOT 후보 제출 후 종료되고
    재실행 절차가 없어 시간 순서 모순.
  - 본 헬퍼가 명확한 책임자(오케스트레이터가 호출)·도구·산출 경로를 제공.

통합 규칙
---------
1. `analyst_ssot_candidates.json`의 `ssot_candidates[]`를 베이스로 사용. 원본은
   변경하지 않음 (다른 에이전트 산출물 덮어쓰기 금지 원칙 준수).
2. `external_ssot_evidence.json`의 `ssot_evidence[]`를 `ssot_key`로 매칭:
   - `match_status == "exact"`: candidate에 `external_evidence` 필드로 attach,
     `final_confidence`를 `external_ssot_evidence.confidence_after_research`로
     승격 (verified > official > secondary > tertiary > needs_check 순서).
   - `match_status == "partial"`: 동일하게 attach하되 `final_confidence`를
     한 단계만 보강 (needs_check → secondary 등).
   - `match_status == "conflict"`: candidate의 `conflicting_values[]`에 외부
     증거를 추가하고 `final_confidence: "needs_user_confirmation"`로 표시.
   - `match_status == "not_found"`: candidate에 `external_evidence_search`
     필드만 표시(추가 보강 필요).
3. 외부 증거에만 있고 자료분석가 후보에 없는 항목은 `ssot_merged.json`의
   `external_only_candidates[]`에 별도 보관 (작성자가 활용 가능).
4. 모든 변경은 `merge_provenance` 필드에 기록 (어느 외부 source_id에서 왔는지).

사용법
------
기본:
    python merge_external_evidence.py --report-dir "<보고서폴더>"

리서처 산출물이 없는 환경 (외부 자료 동의 거부):
    python merge_external_evidence.py --report-dir "<보고서폴더>"
    → analyst_ssot_candidates.json만 복사하여 ssot_merged.json 생성
       (작성자/팩트체커가 단일 파일 입력 원칙을 깨지 않게 함)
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


# P-001 SoR: trust_level 4등급 통일 (verified/primary/secondary/tertiary) + needs_check + needs_user_confirmation
# legacy confidence(high/medium/low) 및 legacy trust_level(official)은 1회 자동 매핑 (deprecated)
_TRUST_ORDER = {
    "needs_check": -1,
    "low": 1,         # legacy confidence — tertiary로 매핑
    "tertiary": 1,
    "medium": 2,      # legacy confidence — secondary로 매핑
    "secondary": 2,
    "primary": 3,
    "official": 3,    # legacy trust_level — primary로 매핑
    "high": 4,        # legacy confidence — verified로 매핑
    "verified": 4,
    "needs_user_confirmation": 5,
}

# 하위 호환 — 기존 코드 참조 보호 (deprecated, 다음 메이저에서 삭제)
_CONFIDENCE_ORDER = _TRUST_ORDER


# legacy 어휘 → 정규 어휘 자동 매핑 (1회 마이그레이션)
# DATA-021 SoR: confidence_after_research에 등장하던 `unconfirmed` / `pending` /
# `needs_review` 등의 비표준 값은 `needs_check`로 정규화 (P-001 4등급 + needs_check).
_LEGACY_TO_CANONICAL = {
    "high": "verified",
    "medium": "secondary",
    "low": "tertiary",
    "official": "primary",
    # DATA-021: 비표준 → needs_check 매핑
    "unconfirmed": "needs_check",
    "pending": "needs_check",
    "needs_review": "needs_check",
    "unknown": "needs_check",
}


def _canonicalize_trust(value):
    """legacy 어휘를 정규 어휘로 변환. None/미지정은 그대로 반환."""
    if value is None:
        return value
    return _LEGACY_TO_CANONICAL.get(value, value)


def _now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def _load_json(path, default=None):
    """ORCH-035 SoR: 실패 시 stderr warning + default 반환 (silent skip 금지)."""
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


def _save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def _apply_consent_denial_rule(merged_data, report_dir):
    """ORCH-043 / P-010 B SoR — 사용자 거부 시 외부 증거 trust_level: tertiary 강등.

    research_consent.json `consent_status=denied`인 경우, 기존 외부 증거 candidates의
    trust_level을 'tertiary'로 자동 강등하고 system_notes에 강등 기록을 남긴다.
    Keep + 강등 정책(P-010 B): 데이터 삭제 없음, trust 등급만 하향.

    DATA-005 SoR 보강: needs_check 항목은 거부 모드에서 영구 잔존하므로
    final_trust_level을 'user_must_decide'로 강등 + 사용자 결정 질문 자동 발행
    (analyst_open_questions.json).
    """
    consent_path = os.path.join(report_dir, "02_agent_notes", "research_consent.json")
    if not os.path.exists(consent_path):
        return merged_data
    try:
        with open(consent_path, "r", encoding="utf-8") as f:
            consent = json.load(f)
    except (OSError, json.JSONDecodeError):
        return merged_data
    if consent.get("consent_status") != "denied":
        return merged_data
    denied_at = consent.get("denied_at") or consent.get("decided_at") or "(unknown)"
    demoted = 0
    user_questions: list[dict] = []
    for cand in merged_data.get("ssot_candidates", []):
        current_trust = cand.get("final_trust_level") or cand.get("trust_level")
        # DATA-005 SoR: needs_check는 외부 증거 없어도 거부 모드에서 user_must_decide 강등 + 질문 발행
        if current_trust == "needs_check":
            cand["final_trust_level"] = "user_must_decide"
            cand["final_confidence"] = "user_must_decide"
            cand.setdefault("system_notes", []).append(
                f"DATA-005 SoR: needs_check → user_must_decide (consent denied at {denied_at}, 외부 보강 불가)"
            )
            user_questions.append({
                "question_id": f"q_data005_{cand.get('ssot_key', 'unknown')}",
                "topic": cand.get("ssot_key") or cand.get("topic") or "(unknown)",
                "current_status": "user_must_decide",
                "suggested_resolution": "외부 자료 동의 거부 → 본 SSOT 후보는 본문 사용 여부를 사용자가 결정해야 함. (1) 그대로 사용하되 trust=tertiary 표기 (2) 본문에서 제거 (3) 다른 자료로 대체",
                "related_files": ["02_agent_notes/research_consent.json", "02_agent_notes/ssot_merged.json"],
                "blocking_chapter": cand.get("chapter_id") or "ALL",
            })
            demoted += 1
            continue
        # 외부 증거를 가진 후보(external_only 또는 external_evidence 보유)만 강등
        has_external = cand.get("external_only") or cand.get("external_evidence")
        if not has_external:
            continue
        if current_trust in ("tertiary",):
            continue
        original = current_trust
        cand["final_trust_level"] = "tertiary"
        cand["final_confidence"] = "tertiary"
        cand.setdefault("system_notes", []).append(
            f"P-010 B SoR 적용: {original} → tertiary 강등 (consent denied at {denied_at})"
        )
        demoted += 1
    if demoted:
        merged_data.setdefault("summary", {})["consent_demoted"] = demoted
        print(f"⚠ ORCH-043 P-010 B: 사용자 거부 후 외부 증거 trust_level 강등 {demoted}건",
              file=sys.stderr)
    # DATA-005 SoR: user_question 자동 발행 (analyst_open_questions.json)
    if user_questions:
        oq_path = os.path.join(report_dir, "02_agent_notes", "analyst_open_questions.json")
        try:
            existing = {"questions": []}
            if os.path.exists(oq_path):
                with open(oq_path, "r", encoding="utf-8") as f:
                    existing = json.load(f)
            existing.setdefault("questions", [])
            existing_ids = {q.get("question_id") for q in existing["questions"]}
            for q in user_questions:
                if q["question_id"] not in existing_ids:
                    existing["questions"].append(q)
            existing["updated_at"] = _dt.datetime.now(_dt.timezone.utc).astimezone().isoformat(timespec="seconds")
            with open(oq_path, "w", encoding="utf-8") as f:
                json.dump(existing, f, ensure_ascii=False, indent=2)
            print(f"⚠ DATA-005 SoR: analyst_open_questions.json에 user_must_decide 질문 {len(user_questions)}건 발행",
                  file=sys.stderr)
        except OSError as exc:
            print(f"⚠ DATA-005 user_question 발행 실패: {exc}", file=sys.stderr)
    return merged_data


def _cross_validate_inventory(merged_data, sources_by_id):
    """DATA-057 SoR — external_ssot_evidence ↔ external_sources_inventory cross-reference.

    각 후보의 external_evidence[]의 evidence_source_id(=source_id)가
    external_sources_inventory의 sources_by_id 키에 존재하는지 검사한다.
    누락 시 stderr warning + 후보 dict에 cross_ref_missing=True 표시.
    """
    missing_count = 0
    inventory_ids = set(k for k in sources_by_id.keys() if k)
    for cand in merged_data.get("ssot_candidates", []) or []:
        external_ev = cand.get("external_evidence") or []
        missing_ids: list[str] = []
        for ev in external_ev:
            sid = ev.get("source_id")
            if not sid:
                continue
            if sid not in inventory_ids:
                missing_ids.append(sid)
        if missing_ids:
            cand["cross_ref_missing"] = True
            cand.setdefault("system_notes", []).append(
                f"DATA-057 SoR: external_evidence source_id 미등재 (inventory 누락) — {sorted(set(missing_ids))}"
            )
            missing_count += len(missing_ids)
    if missing_count:
        merged_data.setdefault("summary", {})["cross_ref_missing"] = missing_count
        print(
            f"⚠ DATA-057: external_evidence source_id가 external_sources_inventory에 미등재 — {missing_count}건",
            file=sys.stderr,
        )
    return merged_data


def _promote_confidence(local_conf, external_conf):
    """두 신뢰도 중 높은 쪽을 반환. legacy 어휘는 자동 정규화 (P-001).

    SCHEMA-007: needs_user_confirmation은 후속 evidence로 변경 불가
    (충돌 상태는 사용자 결정만 해소 가능). 따라서 local_conf가
    needs_user_confirmation이면 external_conf와 무관하게 그대로 유지하여
    충돌 표시를 보존한다. 신규 외부 증거의 트레이스는 호출부에서
    conflicting_values[]에 별도로 누적한다.
    """
    local_canon = _canonicalize_trust(local_conf)
    external_canon = _canonicalize_trust(external_conf)
    # 충돌 상태 잠금 (early return)
    if local_canon == "needs_user_confirmation":
        return local_canon
    local = _TRUST_ORDER.get(local_canon, 0)
    external = _TRUST_ORDER.get(external_canon, 0)
    if external > local:
        return external_canon
    return local_canon


def merge_evidence(report_dir, output_path=None, external_disabled=False):
    """DATA-047 SoR: external_disabled=True 명시 시 모든 후보 trust_level을
    user_must_decide로 강등(외부 증거 무관, ORCH-043과 동일 효과를 명시 인자로 부여).
    `--external-disabled` CLI 플래그 또는 호출측 인자로 발동되며,
    `research_consent.json` 없이도 거부 모드 동작이 보장된다."""
    analyst_path = os.path.join(report_dir, "02_agent_notes", "analyst_ssot_candidates.json")
    external_ev_path = os.path.join(report_dir, "02_agent_notes", "external_ssot_evidence.json")
    external_inv_path = os.path.join(report_dir, "02_agent_notes", "external_sources_inventory.json")
    out_path = output_path or os.path.join(report_dir, "02_agent_notes", "ssot_merged.json")

    # ORCH-002 SoR: 자료분석가 산출물 없음 → sys.exit(1) 금지.
    # P-010(거부 시 keep + tertiary 강등) 및 외부 동의 거부 워크플로 호환을 위해
    # 빈 후보로 진행. 다음 단계(작성자/팩트체커)가 단일 파일 입력을 깨지 않도록
    # ssot_merged.json은 항상 생성한다.
    analyst = _load_json(analyst_path)
    analyst_missing = analyst is None
    if analyst_missing:
        print(f"⚠ 자료분석가 산출물 없음 → 빈 후보로 진행: {analyst_path}", file=sys.stderr)
        analyst = {"ssot_candidates": []}

    external_ev = _load_json(external_ev_path, {"ssot_evidence": []}) or {"ssot_evidence": []}
    external_inv = _load_json(external_inv_path, {"external_sources": []}) or {"external_sources": []}
    external_missing = not os.path.exists(external_ev_path)
    if analyst_missing and external_missing:
        print(f"⚠ 양쪽 입력 모두 없음 → 빈 ssot_merged.json 생성 (다음 단계 차단 방지)", file=sys.stderr)

    candidates = analyst.get("ssot_candidates", [])
    external_evidence_by_key = {}
    for ev in external_ev.get("ssot_evidence", []) or []:
        external_evidence_by_key.setdefault(ev.get("ssot_key"), []).append(ev)

    sources_by_id = {s.get("source_id"): s for s in external_inv.get("external_sources", [])}

    matched_keys = set()
    merged_candidates = []
    for cand in candidates:
        new_cand = dict(cand)
        key = cand.get("key")
        evs = external_evidence_by_key.get(key, [])
        # P-001: trust_level 우선, legacy confidence fallback → 정규화
        local_trust = _canonicalize_trust(cand.get("trust_level") or cand.get("confidence") or "needs_check")
        if not evs:
            new_cand["final_trust_level"] = local_trust
            new_cand["final_confidence"] = local_trust  # backward compat 별칭
            merged_candidates.append(new_cand)
            continue

        matched_keys.add(key)
        attached = []
        promoted = local_trust
        conflict_added = []
        for ev in evs:
            match_status = ev.get("match_status", "partial")
            source = sources_by_id.get(ev.get("evidence_source_id"), {})
            entry = {
                "match_status": match_status,
                "source_id": ev.get("evidence_source_id"),
                "evidence_excerpt": ev.get("evidence_excerpt"),
                "confidence_after_research": ev.get("confidence_after_research"),
                "publisher": source.get("publisher"),
                "url": source.get("url"),
                "reference_date": source.get("reference_date"),
                "local_path": source.get("local_path"),
                "sha256": source.get("sha256"),
                "trust_level": source.get("trust_level"),
            }
            attached.append(entry)
            if match_status == "exact":
                promoted = _promote_confidence(promoted, ev.get("confidence_after_research", promoted))
            elif match_status == "conflict":
                # DATA-020 SoR: source_id(리서처 자동) + source_file(자료분석가 수동)
                # 양쪽 보존하여 팩트체커가 어느 쪽이든 읽을 수 있게 한다.
                src_file = ev.get("source_file") or source.get("local_path") or ""
                conflict_added.append({
                    "value": ev.get("evidence_excerpt"),
                    "source_id": ev.get("evidence_source_id"),
                    "source_file": src_file,
                    "note": "외부 증거와 충돌 — 사용자 확인 필요",
                })
                promoted = "needs_user_confirmation"

        new_cand["external_evidence"] = attached
        new_cand["final_trust_level"] = promoted
        new_cand["final_confidence"] = promoted  # backward compat 별칭
        if conflict_added:
            existing_conflicts = new_cand.get("conflicting_values", []) or []
            new_cand["conflicting_values"] = existing_conflicts + conflict_added
        new_cand["merge_provenance"] = {
            "merged_at": _now_iso(),
            "external_source_ids": [a["source_id"] for a in attached if a["source_id"]],
        }
        merged_candidates.append(new_cand)

    # ORCH-020 (P-026): external_only 후보를 ssot_candidates[]에 통합 (단일 SoR).
    # 작성자/팩트체커가 ssot_candidates만 읽어도 외부 증거를 누락하지 않도록 한다.
    # external_only=True 플래그 + external_only_candidates 별도 보존(backward compat).
    external_only = []
    for key, evs in external_evidence_by_key.items():
        if key in matched_keys or not key:
            continue
        attached_ev = []
        promoted_ext = "needs_check"
        for ev in evs:
            source = sources_by_id.get(ev.get("evidence_source_id"), {})
            attached_ev.append({
                "match_status": ev.get("match_status"),
                "evidence_excerpt": ev.get("evidence_excerpt"),
                "source_id": ev.get("evidence_source_id"),
                "confidence_after_research": ev.get("confidence_after_research"),
                "publisher": source.get("publisher"),
                "url": source.get("url"),
                "reference_date": source.get("reference_date"),
                "local_path": source.get("local_path"),
                "sha256": source.get("sha256"),
                "trust_level": source.get("trust_level"),
            })
            promoted_ext = _promote_confidence(promoted_ext, ev.get("confidence_after_research", "needs_check"))

        # 단일 SoR: ssot_candidates에 external_only 항목으로 합류
        unified = {
            "key": key,
            "ssot_key": key,  # legacy 별칭 보존
            "external_only": True,  # 자료분석가 후보 없이 외부 증거만 — 사용자 검토 필수
            "external_evidence": attached_ev,
            "final_trust_level": promoted_ext,
            "final_confidence": promoted_ext,
            "merge_provenance": {
                "merged_at": _now_iso(),
                "external_source_ids": [a["source_id"] for a in attached_ev if a["source_id"]],
                "note": "ORCH-020: 자료분석가 후보 없음 — 외부 증거만으로 생성, 사용자 검토 필수",
            },
        }
        merged_candidates.append(unified)
        # backward-compat 별도 분류 보존
        external_only.append({
            "ssot_key": key,
            "external_evidence": [
                {
                    "match_status": ev.get("match_status"),
                    "evidence_excerpt": ev.get("evidence_excerpt"),
                    "source_id": ev.get("evidence_source_id"),
                    "confidence_after_research": ev.get("confidence_after_research"),
                }
                for ev in evs
            ],
        })

    merged = {
        "ssot_candidates": merged_candidates,
        "external_only_candidates": external_only,
        "summary": {
            "local_candidates": len(candidates),
            "with_external_evidence": len(matched_keys),
            "external_only": len(external_only),
            "conflicts": sum(1 for c in merged_candidates
                             if c.get("final_trust_level") == "needs_user_confirmation"
                             or c.get("final_confidence") == "needs_user_confirmation"),
        },
        "_merged_by": "merge_external_evidence.py",
        "_merged_at": _now_iso(),
        # ORCH-030 SoR: Windows backslash → forward slash 정규화.
        "_sources": {
            "analyst": os.path.relpath(analyst_path, report_dir).replace("\\", "/"),
            "external_evidence": os.path.relpath(external_ev_path, report_dir).replace("\\", "/")
                if os.path.exists(external_ev_path) else None,
            "external_inventory": os.path.relpath(external_inv_path, report_dir).replace("\\", "/")
                if os.path.exists(external_inv_path) else None,
        },
    }

    # ORCH-043 / P-010 B SoR: 사용자 거부 시 외부 증거 trust_level → tertiary 자동 강등
    merged = _apply_consent_denial_rule(merged, report_dir)

    # DATA-047 SoR: --external-disabled 명시 시 모든 후보 trust_level을 user_must_decide로 강등
    if external_disabled:
        forced_demoted = 0
        for cand in merged.get("ssot_candidates", []):
            current = cand.get("final_trust_level") or cand.get("trust_level")
            if current == "user_must_decide":
                continue
            cand["final_trust_level"] = "user_must_decide"
            cand["final_confidence"] = "user_must_decide"
            cand.setdefault("system_notes", []).append(
                f"DATA-047 SoR: {current} → user_must_decide (--external-disabled 명시 — 사용자 결정 필요)"
            )
            forced_demoted += 1
        if forced_demoted:
            merged.setdefault("summary", {})["external_disabled_demoted"] = forced_demoted
            print(f"⚠ DATA-047: --external-disabled 명시 — 후보 trust_level user_must_decide 강등 {forced_demoted}건",
                  file=sys.stderr)

    # DATA-057 SoR: external_ssot_evidence ↔ external_sources_inventory cross-reference 검증
    merged = _cross_validate_inventory(merged, sources_by_id)

    _save_json(out_path, merged)

    print(f"✅ SSOT 통합 완료: {out_path}")
    print(f"   로컬 후보: {merged['summary']['local_candidates']}건")
    print(f"   외부 증거 매칭: {merged['summary']['with_external_evidence']}건")
    print(f"   외부 전용: {merged['summary']['external_only']}건")
    print(f"   사용자 확인 필요 (충돌): {merged['summary']['conflicts']}건")
    return merged


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report-dir", required=True, help="보고서별 작업 폴더")
    ap.add_argument("--output", help="출력 경로 (기본: <report-dir>/02_agent_notes/ssot_merged.json)")
    ap.add_argument(
        "--external-disabled",
        action="store_true",
        help="DATA-047: 외부 자료 수집 거부 모드 명시. 모든 후보 trust_level을 "
             "user_must_decide로 강등 (research_consent.json 없이도 동작).",
    )
    args = ap.parse_args()
    merge_evidence(args.report_dir, output_path=args.output, external_disabled=args.external_disabled)


if __name__ == "__main__":
    main()
