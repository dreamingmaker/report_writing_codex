#!/usr/bin/env python3
"""diff_chapters.py — draft vs revised 챕터 JSON 비교 헬퍼 (REVISE-001/002/006 SoR).

배경
----
수정자(`01_Agent설정/04_수정자/Agent.md`)는 의미 보존 + 문체 정제를 수행하며
수치/날짜/법령 보존 의무를 지지만 자동 검출 메커니즘이 없었음.
또한 수정자가 JSON 스키마(필수 필드)를 깨뜨려도 자동 검증 부재.
또한 수정자가 본문에 `Ⅰ|□|○|-|⇒|※` 렌더링 prefix를 새로 추가하면
스키마 위반(WRITE의 금지사항)인데 자동 검증 없음.

본 헬퍼의 역할 (REVISE-001/002/006 통합):
  - draft_chXX_*.json ↔ revised_chXX_*.json 결정론적 비교
  - 수치/날짜 변경 검출 (REVISE-001) — stderr warning + diff_report.json 발행
  - 필수 필드 스키마 보존 검증 (REVISE-002) — provenance[]/subparagraphs/chapter_id 등
  - 렌더링 prefix(`Ⅰ|□|○|-|⇒|※`) 신규 추가 검출 (REVISE-006)

사용법
------
CLI:
    python diff_chapters.py \
        --report-dir "<보고서폴더>" \
        --chapter ch01

CLI(일괄, --chapter 미지정 시 draft_/revised_ 쌍 모두 비교):
    python diff_chapters.py --report-dir "<보고서폴더>"

종료 코드:
    0 — 정상 (변경 모두 정상 범위)
    1 — 인자 오류 또는 파일 미존재
    2 — 수치/날짜/prefix 변경 감지 (warning, 팩트체커 검토 필요)
    3 — 필수 필드 스키마 깨짐 (blocking, 수정자 재작업 필요)

산출물
------
  - `<보고서폴더>/04_reviews/diff_report.json` — draft vs revised 변경 요약
    + numeric_changes[] / date_changes[] / schema_violations[] / prefix_violations[]
"""
from __future__ import annotations

import argparse
import datetime as _dt
import glob
import json
import os
import re
import sys
from typing import Any

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass  # 드문 환경 안전

# 수치 매칭 패턴: 정수/소수/쉼표/단위 포함 ("12,345", "12.3%", "32.2억", "230건" 등)
_NUMERIC_RE = re.compile(r"\d[\d,\.]*\s*(?:%|건|명|개|원|억|만|천|조|회|차|호|항|조)?")
# 날짜 매칭 패턴: 2024-01-01, 2024.1.1, 2024년 1월 1일, 2024-01, 2024년 등
_DATE_RE = re.compile(
    r"\d{4}[-./년\s]\s*\d{1,2}(?:[-./월\s]\s*\d{1,2}일?)?"
    r"|\d{4}\s*년"
    r"|\d{4}[-./]\d{1,2}"
)
# 렌더링 prefix 패턴: 본문 텍스트가 ※/Ⅰ/□/○/-/⇒로 시작하면 위반 (WRITE 금지사항)
_PREFIX_RE = re.compile(r"^[\s]*[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ□○\-⇒※♦◆▶‣❶❷❸❹❺]")

# 필수 보존 필드 (REVISE-002)
_REQUIRED_TOP_FIELDS = ["chapter_id", "chapter_heading", "user_review_status"]
_PARA_REQUIRED_FIELDS = ["text", "provenance"]


def _load_json(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _flatten_paragraphs(node: Any, out: list, parent_path: str = "") -> None:
    """JSON 트리를 재귀 순회하여 paragraphs/subparagraphs/notes/conclusions 본문 단위 추출.

    각 단락은 {"path": <json_path>, "text": <str>, "paragraph_id": <id|None>, "provenance": <list|None>}.
    """
    if isinstance(node, dict):
        for key in ("paragraphs", "subparagraphs", "notes", "conclusions"):
            items = node.get(key)
            if isinstance(items, list):
                for idx, item in enumerate(items):
                    if isinstance(item, dict):
                        path = f"{parent_path}.{key}[{idx}]"
                        text = item.get("text", "") if isinstance(item.get("text"), str) else ""
                        out.append({
                            "path": path,
                            "text": text,
                            "paragraph_id": item.get("paragraph_id"),
                            "provenance": item.get("provenance"),
                            "subparagraphs": item.get("subparagraphs"),
                        })
                        # subparagraphs 재귀
                        _flatten_paragraphs(item, out, path)
                    elif isinstance(item, str):
                        out.append({
                            "path": f"{parent_path}.{key}[{idx}]",
                            "text": item,
                            "paragraph_id": None,
                            "provenance": None,
                            "subparagraphs": None,
                        })
        # sections[] 재귀
        sections = node.get("sections")
        if isinstance(sections, list):
            for idx, sec in enumerate(sections):
                _flatten_paragraphs(sec, out, f"{parent_path}.sections[{idx}]")


def _extract_numerics(text: str) -> set:
    if not text:
        return set()
    return set(m.group(0).strip() for m in _NUMERIC_RE.finditer(text))


def _extract_dates(text: str) -> set:
    if not text:
        return set()
    return set(m.group(0).strip() for m in _DATE_RE.finditer(text))


def _check_prefix_violation(text: str) -> bool:
    if not text:
        return False
    return bool(_PREFIX_RE.match(text))


def _diff_paragraph(draft_para: dict, revised_para: dict) -> dict | None:
    """단락 1쌍 비교. 변경이 있으면 diff dict 반환, 없으면 None."""
    draft_text = draft_para.get("text", "") or ""
    revised_text = revised_para.get("text", "") or ""

    d_nums = _extract_numerics(draft_text)
    r_nums = _extract_numerics(revised_text)
    d_dates = _extract_dates(draft_text)
    r_dates = _extract_dates(revised_text)

    numeric_added = sorted(r_nums - d_nums)
    numeric_removed = sorted(d_nums - r_nums)
    date_added = sorted(r_dates - d_dates)
    date_removed = sorted(d_dates - r_dates)

    # prefix 위반: draft에는 없었는데 revised에 새로 등장
    prefix_violation = (
        not _check_prefix_violation(draft_text)
        and _check_prefix_violation(revised_text)
    )

    if not (numeric_added or numeric_removed or date_added or date_removed or prefix_violation):
        return None

    return {
        "path": draft_para.get("path"),
        "paragraph_id": draft_para.get("paragraph_id"),
        "draft_text": draft_text[:200],
        "revised_text": revised_text[:200],
        "numeric_added": numeric_added,
        "numeric_removed": numeric_removed,
        "date_added": date_added,
        "date_removed": date_removed,
        "prefix_violation": prefix_violation,
    }


def _check_schema_preservation(draft: dict, revised: dict) -> list:
    """필수 필드 보존 검증 (REVISE-002). 위반 항목 list 반환."""
    violations = []
    for field in _REQUIRED_TOP_FIELDS:
        if field in draft and field not in revised:
            violations.append({
                "kind": "top_field_missing",
                "field": field,
                "detail": f"draft.{field} present but revised.{field} missing",
            })
    # 단락별 필수 필드 검증
    draft_paras = []
    revised_paras = []
    _flatten_paragraphs(draft, draft_paras)
    _flatten_paragraphs(revised, revised_paras)
    # paragraph_id 기반 매칭 (없으면 path)
    revised_by_id = {p.get("paragraph_id"): p for p in revised_paras if p.get("paragraph_id")}
    revised_by_path = {p["path"]: p for p in revised_paras}

    for dp in draft_paras:
        pid = dp.get("paragraph_id")
        rp = revised_by_id.get(pid) if pid else revised_by_path.get(dp["path"])
        if rp is None:
            # 단락 삭제는 권한 외(수정자는 챕터 추가·삭제 금지). 단, 빈 단락이거나 30자 미만 통합은 허용
            if (dp.get("text") or "").strip() and len((dp.get("text") or "").strip()) >= 30:
                violations.append({
                    "kind": "paragraph_removed",
                    "path": dp["path"],
                    "paragraph_id": pid,
                    "draft_text": (dp.get("text") or "")[:100],
                })
            continue
        # provenance 보존
        if dp.get("provenance") is not None and rp.get("provenance") is None:
            violations.append({
                "kind": "provenance_dropped",
                "path": dp["path"],
                "paragraph_id": pid,
            })
        # subparagraphs 보존 (draft에 있고 revised에 없으면 위반)
        if dp.get("subparagraphs") and not rp.get("subparagraphs"):
            violations.append({
                "kind": "subparagraphs_dropped",
                "path": dp["path"],
                "paragraph_id": pid,
            })
    return violations


def _diff_chapter_pair(draft_path: str, revised_path: str) -> dict:
    """draft/revised 1쌍 비교. diff_report.json 1챕터 분량 반환."""
    draft = _load_json(draft_path)
    revised = _load_json(revised_path)

    draft_paras: list = []
    revised_paras: list = []
    _flatten_paragraphs(draft, draft_paras)
    _flatten_paragraphs(revised, revised_paras)

    revised_by_id = {p.get("paragraph_id"): p for p in revised_paras if p.get("paragraph_id")}
    revised_by_path = {p["path"]: p for p in revised_paras}

    numeric_changes = []
    date_changes = []
    prefix_violations = []
    for dp in draft_paras:
        pid = dp.get("paragraph_id")
        rp = revised_by_id.get(pid) if pid else revised_by_path.get(dp["path"])
        if rp is None:
            continue
        diff = _diff_paragraph(dp, rp)
        if diff is None:
            continue
        if diff["numeric_added"] or diff["numeric_removed"]:
            numeric_changes.append({k: v for k, v in diff.items()
                                     if k not in ("date_added", "date_removed", "prefix_violation")})
        if diff["date_added"] or diff["date_removed"]:
            date_changes.append({k: v for k, v in diff.items()
                                  if k not in ("numeric_added", "numeric_removed", "prefix_violation")})
        if diff["prefix_violation"]:
            prefix_violations.append({
                "path": diff["path"],
                "paragraph_id": diff["paragraph_id"],
                "revised_text": diff["revised_text"],
            })

    schema_violations = _check_schema_preservation(draft, revised)

    return {
        "draft_file": os.path.basename(draft_path),
        "revised_file": os.path.basename(revised_path),
        "chapter_id": draft.get("chapter_id"),
        "numeric_changes": numeric_changes,
        "date_changes": date_changes,
        "prefix_violations": prefix_violations,
        "schema_violations": schema_violations,
        "summary": {
            "numeric_change_count": len(numeric_changes),
            "date_change_count": len(date_changes),
            "prefix_violation_count": len(prefix_violations),
            "schema_violation_count": len(schema_violations),
        },
    }


def _find_pairs(report_dir: str, chapter: str | None) -> list:
    """draft/revised 파일 쌍 탐색."""
    draft_dir = os.path.join(report_dir, "03_chapter_drafts")
    if not os.path.isdir(draft_dir):
        print(f"[diff_chapters] draft_dir 미존재: {draft_dir}", file=sys.stderr)
        return []
    pattern_draft = os.path.join(draft_dir, "draft_*.json")
    pairs = []
    for draft_path in sorted(glob.glob(pattern_draft)):
        base = os.path.basename(draft_path).replace("draft_", "revised_", 1)
        revised_path = os.path.join(draft_dir, base)
        if not os.path.exists(revised_path):
            continue
        # chapter 필터
        if chapter:
            if chapter not in os.path.basename(draft_path):
                continue
        pairs.append((draft_path, revised_path))
    return pairs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--report-dir", required=True, help="보고서 폴더 경로 (P-013 SoR)")
    parser.add_argument("--chapter", default=None, help="비교 챕터 (예: ch01). 미지정 시 전체.")
    parser.add_argument("--strict", action="store_true", help="schema 위반 시 즉시 exit 3")
    args = parser.parse_args()

    if not os.path.isdir(args.report_dir):
        print(f"[diff_chapters] report-dir 미존재: {args.report_dir}", file=sys.stderr)
        return 1

    pairs = _find_pairs(args.report_dir, args.chapter)
    if not pairs:
        print(f"[diff_chapters] draft/revised 쌍 미발견 (chapter={args.chapter})", file=sys.stderr)
        return 1

    chapters_report = []
    total_numeric = 0
    total_date = 0
    total_prefix = 0
    total_schema = 0
    for draft_path, revised_path in pairs:
        try:
            rep = _diff_chapter_pair(draft_path, revised_path)
        except Exception as exc:
            print(f"[diff_chapters] 비교 실패 ({draft_path}): {exc}", file=sys.stderr)
            return 1
        chapters_report.append(rep)
        total_numeric += rep["summary"]["numeric_change_count"]
        total_date += rep["summary"]["date_change_count"]
        total_prefix += rep["summary"]["prefix_violation_count"]
        total_schema += rep["summary"]["schema_violation_count"]
        # stderr warning
        if rep["summary"]["numeric_change_count"] > 0:
            print(f"[diff_chapters][WARN] {rep['chapter_id']}: 수치 변경 "
                  f"{rep['summary']['numeric_change_count']}건 (REVISE-001)", file=sys.stderr)
        if rep["summary"]["date_change_count"] > 0:
            print(f"[diff_chapters][WARN] {rep['chapter_id']}: 날짜 변경 "
                  f"{rep['summary']['date_change_count']}건 (REVISE-001)", file=sys.stderr)
        if rep["summary"]["prefix_violation_count"] > 0:
            print(f"[diff_chapters][WARN] {rep['chapter_id']}: 렌더링 prefix 신규 추가 "
                  f"{rep['summary']['prefix_violation_count']}건 (REVISE-006)", file=sys.stderr)
        if rep["summary"]["schema_violation_count"] > 0:
            print(f"[diff_chapters][ERROR] {rep['chapter_id']}: 스키마 위반 "
                  f"{rep['summary']['schema_violation_count']}건 (REVISE-002)", file=sys.stderr)

    # diff_report.json 발행
    reviews_dir = os.path.join(args.report_dir, "04_reviews")
    os.makedirs(reviews_dir, exist_ok=True)
    out_path = os.path.join(reviews_dir, "diff_report.json")
    payload = {
        "generated_at": _dt.datetime.now().isoformat(timespec="seconds"),
        "report_dir": os.path.abspath(args.report_dir),
        "chapter_filter": args.chapter,
        "totals": {
            "numeric_changes": total_numeric,
            "date_changes": total_date,
            "prefix_violations": total_prefix,
            "schema_violations": total_schema,
        },
        "chapters": chapters_report,
    }
    tmp = out_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp, out_path)
    print(f"[diff_chapters] 산출: {out_path}")

    # exit 코드 결정
    if total_schema > 0:
        return 3
    if total_numeric > 0 or total_date > 0 or total_prefix > 0:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
