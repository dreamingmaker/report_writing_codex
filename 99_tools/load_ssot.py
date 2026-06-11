#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SSOT 공통 로더 헬퍼 — SHARED-021 + P-025 SoR.

ssot_merged.json 우선, 없으면 analyst_ssot_candidates.json + external_ssot_evidence.json 합치기.
context_bridge / 리뷰어 / 팩트체커 / 작성자 / 컨버터 모두 본 헬퍼를 사용하여 로딩 정책 일원화.

사용:
  from load_ssot import load_ssot
  data, source = load_ssot(report_dir)
  # source ∈ {"merged", "fallback", "empty"}

데이터 구조 (반환 dict):
  {
    "ssot_candidates": [...],          # merged이면 ssot_merged.ssot_candidates, fallback이면 analyst의 것
    "external_only_candidates": [...],  # merged 시점에만
    "external_evidence": [...],         # external_ssot_evidence.ssot_evidence
    "_source": "merged" | "fallback" | "empty",
    "_paths": {                         # 로드된 실제 경로 (디버깅용)
       "merged": ".../ssot_merged.json" or None,
       "analyst": ".../analyst_ssot_candidates.json" or None,
       "external": ".../external_ssot_evidence.json" or None,
    },
  }
"""
import json
import os
import sys

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass  # 드문 환경 안전


def _load_json(path, default=None):
    """ORCH-035 SoR: OSError/JSONDecodeError 시 stderr warning + default 반환."""
    if not path or not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as exc:
        sys.stderr.write(
            f"⚠ JSON 로드 실패: {path} ({type(exc).__name__}: {exc}) — default 반환\n"
        )
        return default


def load_ssot(report_dir):
    """P-025 SoR — ssot_merged.json 우선, 없으면 fallback 합치기.

    인자:
      report_dir: 보고서 폴더 (예: 04_reviews/)

    반환: (data: dict, source: str)
      source ∈ {"merged", "fallback", "empty"}
    """
    notes_dir = os.path.join(report_dir, "02_agent_notes") if report_dir else ""
    merged_path = os.path.join(notes_dir, "ssot_merged.json") if notes_dir else ""
    analyst_path = os.path.join(notes_dir, "analyst_ssot_candidates.json") if notes_dir else ""
    external_path = os.path.join(notes_dir, "external_ssot_evidence.json") if notes_dir else ""

    paths = {"merged": None, "analyst": None, "external": None}

    # 1. ssot_merged.json 우선
    if merged_path and os.path.exists(merged_path):
        merged = _load_json(merged_path, None)
        if isinstance(merged, dict):
            paths["merged"] = merged_path
            data = {
                "ssot_candidates": list(merged.get("ssot_candidates") or []),
                "external_only_candidates": list(merged.get("external_only_candidates") or []),
                "external_evidence": list(merged.get("external_evidence") or []),
                "_source": "merged",
                "_paths": paths,
            }
            return data, "merged"

    # 2. fallback: analyst + external 합치기
    analyst = _load_json(analyst_path, None) if analyst_path else None
    external = _load_json(external_path, None) if external_path else None
    if analyst is None and external is None:
        return (
            {
                "ssot_candidates": [],
                "external_only_candidates": [],
                "external_evidence": [],
                "_source": "empty",
                "_paths": paths,
            },
            "empty",
        )

    if isinstance(analyst, dict):
        paths["analyst"] = analyst_path
    if isinstance(external, dict):
        paths["external"] = external_path

    data = {
        "ssot_candidates": list((analyst or {}).get("ssot_candidates") or []),
        "external_only_candidates": [],  # fallback은 full merge가 아니므로 비움
        "external_evidence": list((external or {}).get("ssot_evidence") or []),
        "_source": "fallback",
        "_paths": paths,
    }
    return data, "fallback"


def summarize_ssot(report_dir):
    """SHARED-021 + ORCH-008 SoR: context_bridge용 요약. _summarize_ssot 대체.

    P-025: ssot_merged > analyst+external > empty 우선순위.
    P-027: derivative view — source 표시 + needs_user_confirmation 카운트 포함.

    반환:
      total_candidates / by_trust_level / by_confidence(legacy alias) /
      conflicting_values / needs_user_confirmation / external_evidence_count /
      external_only_candidates / ssot_source
    """
    from collections import defaultdict
    data, source = load_ssot(report_dir)
    items = data.get("ssot_candidates", [])
    by_trust = defaultdict(int)
    by_conf = defaultdict(int)  # legacy alias (SCHEMA-010 호환)
    conflict = 0
    needs_uc = 0
    for it in items:
        trust = it.get("trust_level") or it.get("final_trust_level") or it.get("confidence") or "unknown"
        by_trust[trust] += 1
        by_conf[trust] += 1
        if it.get("conflicting_values"):
            conflict += 1
        # ORCH-008: 사용자 확정 대기 카운트 (SCHEMA-007 잠금 상태 추적)
        if trust == "needs_user_confirmation" or it.get("needs_user_confirmation"):
            needs_uc += 1
    external_count = len(data.get("external_evidence", []))
    return {
        "total_candidates": len(items),
        "by_trust_level": dict(by_trust),
        "by_confidence": dict(by_conf),
        "conflicting_values": conflict,
        "needs_user_confirmation": needs_uc,  # ORCH-008
        "external_evidence_count": external_count,
        "external_only_candidates": len(data.get("external_only_candidates", [])),
        "source": source,  # SHARED-021 호환 키 유지
        "ssot_source": source,  # ORCH-008 명시 alias (merged|fallback|empty)
    }


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python load_ssot.py <report_dir>")
        sys.exit(1)
    data, src = load_ssot(sys.argv[1])
    summary = summarize_ssot(sys.argv[1])
    print(f"source={src}")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
