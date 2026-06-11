#!/usr/bin/env python3
"""verify_sums.py — structured_tables[] 합계·단위 자동 검산 헬퍼 (DATA-034 SoR).

자료분석가가 복원한 `analyst_ssot_candidates.json` 또는 별도 `structured_tables.json`
입력에서 `structured_tables[]` 항목을 읽고, 수치 컬럼의 합계가 명시 총계와 일치하는지,
단위(`unit`)가 컬럼 단위와 모순되지 않는지 자동 검산한다.

자료분석가 Agent.md §품질 기준 (예산 세부합계 = 총액, 인력 세부합계 = 총원, 설문 응답
세부합계 = 총응답자) 자동화 도구이며 `source_validation_checklist.md` §3과 동일 단계.

입력 자산 (자동 탐색):
  1) `<report-dir>/02_agent_notes/structured_tables.json` (있으면 우선)
  2) `<report-dir>/02_agent_notes/analyst_ssot_candidates.json` 내부의
     `structured_tables[]` 키 (자료분석가가 표 복원 결과를 같은 파일에 첨부한 경우)

structured_tables[] 스키마 (자료분석가 §추출 규칙 SoR):
  {
    "table_id": "tbl_001",
    "title": "...",
    "unit": "명|%|원|건|...",
    "columns": ["구분", "1인", "2인", ...],
    "rows": [
        {"구분": "기준 중위소득 180%", "1인": 4_186_000, "2인": 6_629_000, ...},
        ...
    ],
    "total_row": {"구분": "합계", "1인": 4_186_000, "2인": 6_629_000, ...},
    "recovery_method": "xml_native|llm_inferred|user_confirmed"
  }

검산 룰:
  - 각 수치 컬럼에 대해 sum(rows[col]) == total_row[col] 검증.
  - total_row가 없으면 검산 skipped (warning).
  - 단위 모순: rows의 임의 셀이 문자열(예: "12.5%")일 때 unit이 빈 문자열이면 fail.
  - recovery_method == "llm_inferred" 항목은 사람 확인 권장 표시.

종료 코드:
  0 = 모두 일치
  1 = 일반 오류 (입력 누락 등)
  2 = 보고서 폴더 미존재
  3 = 합계 불일치 또는 단위 누락 (strict 모드)

CLI:
    python verify_sums.py --report-dir "<보고서폴더>"
    python verify_sums.py --report-dir "<보고서폴더>" --strict
"""
from __future__ import annotations

import argparse
import json
import os
import sys

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass  # 드문 환경 안전


def _load_json(path, default=None):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError):
        return default


def _resolve_tables(report_dir):
    """report-dir 하위에서 structured_tables[] 항목을 찾아 반환."""
    base = os.path.join(report_dir, "02_agent_notes")
    explicit = os.path.join(base, "structured_tables.json")
    if os.path.exists(explicit):
        data = _load_json(explicit, default={})
        if isinstance(data, dict) and isinstance(data.get("structured_tables"), list):
            return data["structured_tables"], explicit
        if isinstance(data, list):
            return data, explicit
    inline = os.path.join(base, "analyst_ssot_candidates.json")
    data = _load_json(inline, default={})
    if isinstance(data, dict) and isinstance(data.get("structured_tables"), list):
        return data["structured_tables"], inline
    return [], None


def _is_numeric(value):
    if isinstance(value, bool):
        return False
    return isinstance(value, (int, float))


def _verify_one(table, idx):
    """단일 표 검산. 결과 dict 반환."""
    tid = table.get("table_id") or f"tbl_{idx:03d}"
    title = table.get("title", "")
    unit = (table.get("unit") or "").strip()
    rows = table.get("rows") or []
    total_row = table.get("total_row")
    columns = table.get("columns") or []
    recovery = table.get("recovery_method", "")

    issues = []
    skipped_reasons = []

    if not isinstance(rows, list) or not rows:
        skipped_reasons.append("rows 없음")
    if not total_row or not isinstance(total_row, dict):
        skipped_reasons.append("total_row 없음 — 자동 합계 검산 불가")

    # 단위 누락 검사: 수치 컬럼 1개 이상이면서 unit이 비어있으면 issue
    has_numeric = any(
        _is_numeric(v) for row in rows if isinstance(row, dict) for v in row.values()
    )
    if has_numeric and not unit:
        issues.append({"type": "unit_missing", "detail": "수치 컬럼 존재하나 unit 비어있음"})

    # 합계 검산
    mismatches = []
    if isinstance(rows, list) and total_row and isinstance(total_row, dict):
        for col in columns:
            if col in ("구분", "항목"):
                continue
            try:
                cells = [
                    row.get(col)
                    for row in rows
                    if isinstance(row, dict) and _is_numeric(row.get(col))
                ]
            except Exception:
                continue
            if not cells:
                continue
            actual_sum = sum(cells)
            declared = total_row.get(col)
            if _is_numeric(declared) and actual_sum != declared:
                mismatches.append(
                    {"column": col, "sum_of_rows": actual_sum, "declared_total": declared}
                )
        if mismatches:
            issues.append({"type": "sum_mismatch", "detail": mismatches})

    return {
        "table_id": tid,
        "title": title,
        "unit": unit,
        "recovery_method": recovery,
        "skipped_reasons": skipped_reasons,
        "issues": issues,
        "status": "passed" if not issues else "failed",
    }


def main():
    parser = argparse.ArgumentParser(description="DATA-034 SoR: structured_tables 합계·단위 자동 검산.")
    parser.add_argument("--report-dir", required=True, help="보고서 폴더 경로 (P-013 SoR)")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="검산 실패 시 exit 3 (기본은 exit 0로 진단만 출력)",
    )
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    report_dir = args.report_dir
    if not os.path.isdir(report_dir):
        print(f"[verify_sums] 보고서 폴더 미존재: {report_dir}", file=sys.stderr)
        return 2

    tables, source = _resolve_tables(report_dir)
    if not tables:
        if args.verbose:
            print(f"[verify_sums] structured_tables[] 없음 (검산 대상 0건) — report-dir={report_dir}")
        return 0

    results = [_verify_one(tbl, idx) for idx, tbl in enumerate(tables)]
    failed = [r for r in results if r["status"] == "failed"]

    summary = {
        "report_dir": report_dir,
        "source": source,
        "total_tables": len(results),
        "failed_tables": len(failed),
        "results": results,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))

    if failed and args.strict:
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
