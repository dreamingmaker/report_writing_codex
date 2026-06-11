#!/usr/bin/env python3
"""validate_spacing.py — 컨버터 호출 직전 spacing 사전 검증 헬퍼 (v18+ P-032).

배경 (P-032 신규 결정):
  - 컨버터가 HWPX를 생성한 직후에야 페이지 잘림/단락 붙음/글자 겹침이 발견되어
    재변환 비용이 큼. 컨버터 호출 *직전*에 spacing 값을 사전 검증하여 사전 차단.
  - paraPr별 linespacing, paraSpaceBefore/After, charSpacing, 표 cellMargin이
    양식 기준(<sample>_style.json의 spacing_baseline) 대비 부족·과다하지 않은지 확인.

검증 항목 (P-032 SoR):
  1) paraPr별 linespacing이 기준 ±20% 범위 내 (없으면 기본 160%)
  2) 본문 paragraph 사이 paraSpaceBefore/After 합계가 0이 아님 (단락 붙음 방지)
  3) charSpacing이 음수가 아님 (글자 겹침 방지)
  4) 표 셀 cellMargin이 음수가 아님
  5) heading paragraph의 paraSpaceBefore가 본문보다 큰지 (시각 위계)

종료 코드:
  0 — 위반 없음 (또는 warning만)
  2 — blocking 위반 검출 (linespacing 100% 미만, paraSpacing 0 등)
  3 — 입력 파일 오류
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

# ORCH-051 SoR: UTF-8 출력 강제
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        pass

# P-032 SoR 임계값
_LINE_SPACING_BASELINE_DEFAULT = 160  # 기본 가정 160%
_LINE_SPACING_TOLERANCE = 0.20  # ±20%
_LINE_SPACING_BLOCKING_MIN = 100  # 100% 미만은 blocking
_HEADING_ROLES = {"section_heading", "h2", "front_heading", "l3_heading"}
_BODY_ROLES = {"body", "body_sub", "note"}


def _load_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _extract_baseline(style_json: dict | None) -> dict[str, Any]:
    """style.json의 spacing_baseline 필드에서 기준값 추출.

    스키마:
      style.spacing_baseline = {
        "linespacing_default": 160,  # %
        "para_space_before_default": 100,  # HWPX 단위
        "para_space_after_default": 100,
        "heading_space_before_min": 200,
        "cell_margin_min": 0
      }
    """
    if not style_json:
        return {}
    style = style_json.get("style") or {}
    return style.get("spacing_baseline") or {}


def _iter_paragraphs(doc: dict) -> list[dict]:
    """final_report.json에서 paragraph dict 수집 (재귀).

    HWPX 변환 대상 단락은 sections[*].paragraphs[] 또는 chapters[*].sections[*].paragraphs[]
    또는 본문/표 셀 등 다양한 위치에 산재. 본 헬퍼는 보수적으로 흔한 키만 순회.
    """
    paras: list[dict] = []

    def walk(obj):
        if isinstance(obj, dict):
            if "text" in obj and ("paraPr" in obj or "role" in obj or "paragraph_id" in obj):
                paras.append(obj)
            for v in obj.values():
                walk(v)
        elif isinstance(obj, list):
            for v in obj:
                walk(v)

    walk(doc)
    return paras


def _para_role(para: dict) -> str:
    return (para.get("role") or para.get("style_hint") or "body").strip()


def validate(final_report: dict, style_json: dict | None) -> dict:
    """spacing 5개 항목 검증. 결과 dict 반환.

    Returns:
      {
        "status": "passed|warning|blocking",
        "violations": [{ "kind": "...", "severity": "blocking|warning|info",
                         "paragraph_id": "...", "detail": "...", "suggested_fix": "..." }],
        "baseline": {...},
        "checked_paragraphs": N
      }
    """
    baseline = _extract_baseline(style_json)
    line_baseline = baseline.get("linespacing_default", _LINE_SPACING_BASELINE_DEFAULT)
    para_before_default = baseline.get("para_space_before_default", 0)
    para_after_default = baseline.get("para_space_after_default", 0)
    heading_before_min = baseline.get("heading_space_before_min", 0)
    cell_margin_min = baseline.get("cell_margin_min", 0)

    violations: list[dict] = []
    paras = _iter_paragraphs(final_report)

    # 1) paraPr별 linespacing
    for p in paras:
        pp = p.get("paraPr") or {}
        ls = pp.get("linespacing")
        if ls is None:
            continue  # 정보 없으면 skip (style.json에서 ID로 해소 가정)
        try:
            ls_num = float(ls)
        except (TypeError, ValueError):
            continue
        if ls_num < _LINE_SPACING_BLOCKING_MIN:
            violations.append({
                "kind": "linespacing_too_small",
                "severity": "blocking",
                "paragraph_id": p.get("paragraph_id"),
                "detail": f"linespacing={ls_num}% (< {_LINE_SPACING_BLOCKING_MIN}%)",
                "suggested_fix": f"paraPr.linespacing를 {line_baseline}%로 복원",
            })
            continue
        lower = line_baseline * (1 - _LINE_SPACING_TOLERANCE)
        upper = line_baseline * (1 + _LINE_SPACING_TOLERANCE)
        if not (lower <= ls_num <= upper):
            violations.append({
                "kind": "linespacing_out_of_range",
                "severity": "warning",
                "paragraph_id": p.get("paragraph_id"),
                "detail": f"linespacing={ls_num}% (기준 {line_baseline}±{int(_LINE_SPACING_TOLERANCE*100)}%)",
                "suggested_fix": f"양식 기준 {line_baseline}% 범위로 조정",
            })

    # 2) paraSpaceBefore/After 합계 0 검출 (본문 단락 한정)
    body_paras = [p for p in paras if _para_role(p) in _BODY_ROLES]
    for p in body_paras:
        pp = p.get("paraPr") or {}
        before = pp.get("paraSpaceBefore", para_before_default)
        after = pp.get("paraSpaceAfter", para_after_default)
        try:
            total = float(before or 0) + float(after or 0)
        except (TypeError, ValueError):
            total = 0
        if total == 0:
            violations.append({
                "kind": "para_spacing_zero",
                "severity": "blocking",
                "paragraph_id": p.get("paragraph_id"),
                "detail": "paraSpaceBefore+After=0 (단락 붙음 위험)",
                "suggested_fix": "paraPr.paraSpaceBefore 또는 paraSpaceAfter > 0 설정",
            })

    # 3) charSpacing 음수 검출
    for p in paras:
        cp = p.get("charPr") or {}
        cs = cp.get("charSpacing")
        try:
            if cs is not None and float(cs) < 0:
                violations.append({
                    "kind": "char_spacing_negative",
                    "severity": "blocking",
                    "paragraph_id": p.get("paragraph_id"),
                    "detail": f"charSpacing={cs} (음수 → 글자 겹침)",
                    "suggested_fix": "charPr.charSpacing >= 0 으로 설정",
                })
        except (TypeError, ValueError):
            pass

    # 4) 표 셀 cellMargin 음수
    def walk_tables(obj):
        if isinstance(obj, dict):
            if obj.get("kind") == "table" or "cells" in obj or "rows" in obj:
                cells = obj.get("cells") or []
                for row in obj.get("rows") or []:
                    cells.extend(row.get("cells") or [])
                for cell in cells:
                    margin = cell.get("cellMargin")
                    try:
                        if margin is not None and float(margin) < cell_margin_min:
                            violations.append({
                                "kind": "cell_margin_negative",
                                "severity": "blocking",
                                "paragraph_id": cell.get("cell_id") or obj.get("table_id"),
                                "detail": f"cellMargin={margin} (< {cell_margin_min})",
                                "suggested_fix": f"cellMargin >= {cell_margin_min} 으로 설정",
                            })
                    except (TypeError, ValueError):
                        pass
            for v in obj.values():
                walk_tables(v)
        elif isinstance(obj, list):
            for v in obj:
                walk_tables(v)

    walk_tables(final_report)

    # 5) heading paraSpaceBefore가 본문보다 크지 않으면 시각 위계 결함
    heading_paras = [p for p in paras if _para_role(p) in _HEADING_ROLES]
    body_before_avg = 0
    if body_paras:
        vals = []
        for p in body_paras:
            pp = p.get("paraPr") or {}
            try:
                vals.append(float(pp.get("paraSpaceBefore") or para_before_default))
            except (TypeError, ValueError):
                pass
        if vals:
            body_before_avg = sum(vals) / len(vals)
    for p in heading_paras:
        pp = p.get("paraPr") or {}
        try:
            hb = float(pp.get("paraSpaceBefore") or para_before_default)
        except (TypeError, ValueError):
            continue
        if hb < max(body_before_avg, heading_before_min):
            violations.append({
                "kind": "heading_before_too_small",
                "severity": "warning",
                "paragraph_id": p.get("paragraph_id"),
                "detail": f"heading paraSpaceBefore={hb} (본문 평균 {body_before_avg:.0f}, 최소 {heading_before_min})",
                "suggested_fix": "heading paraSpaceBefore를 본문 평균보다 크게 설정 (시각 위계)",
            })

    has_blocking = any(v["severity"] == "blocking" for v in violations)
    has_warning = any(v["severity"] == "warning" for v in violations)
    status = "blocking" if has_blocking else ("warning" if has_warning else "passed")

    return {
        "status": status,
        "violations": violations,
        "baseline": {
            "linespacing_default": line_baseline,
            "para_space_before_default": para_before_default,
            "para_space_after_default": para_after_default,
            "heading_space_before_min": heading_before_min,
            "cell_margin_min": cell_margin_min,
        },
        "checked_paragraphs": len(paras),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report-dir", required=True, help="보고서별 작업 폴더")
    ap.add_argument("--final-report", default=None,
                    help="final_report.json 경로 (기본: <report-dir>/05_final/final_report.json)")
    ap.add_argument("--style-json", default=None,
                    help="<sample>_style.json 경로 (기본: <report-dir>/02_agent_notes/ 자동 탐색)")
    ap.add_argument("--out", default=None,
                    help="검증 보고서 출력 경로 (기본: <report-dir>/02_agent_notes/spacing_validation_report.json)")
    args = ap.parse_args()

    report_dir = args.report_dir
    final_path = args.final_report or os.path.join(report_dir, "05_final", "final_report.json")
    if not os.path.exists(final_path):
        print(f"final_report.json 없음: {final_path}", file=sys.stderr)
        return 3
    try:
        final_report = _load_json(final_path)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"final_report.json 읽기 실패: {exc}", file=sys.stderr)
        return 3

    style_json = None
    style_path = args.style_json
    if not style_path:
        notes_dir = os.path.join(report_dir, "02_agent_notes")
        if os.path.isdir(notes_dir):
            for name in sorted(os.listdir(notes_dir)):
                if name.endswith("_style.json"):
                    style_path = os.path.join(notes_dir, name)
                    break
    if style_path and os.path.exists(style_path):
        try:
            style_json = _load_json(style_path)
        except (OSError, json.JSONDecodeError) as exc:
            print(f"[warn] style.json 읽기 실패: {exc} — 기본값으로 진행", file=sys.stderr)

    result = validate(final_report, style_json)

    out_path = args.out or os.path.join(report_dir, "02_agent_notes", "spacing_validation_report.json")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    n = len(result["violations"])
    print(f"[validate_spacing] status={result['status']} violations={n} checked={result['checked_paragraphs']}")
    if n:
        for v in result["violations"][:10]:
            print(f"  - {v['severity']:8s} {v['kind']:30s} {v.get('paragraph_id') or '-':12s} {v['detail']}",
                  file=sys.stderr)
        if n > 10:
            print(f"  ... (총 {n}건, 자세한 내용: {out_path})", file=sys.stderr)

    if result["status"] == "blocking":
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
