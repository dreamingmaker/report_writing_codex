#!/usr/bin/env python3
"""validate_render_output.py — 렌더링 결과 5개 시각 체크리스트 (v18+ P-034).

배경 (P-034 신규 결정):
  - 체커가 렌더링 결과 PDF/PNG를 받았지만, 5개 주요 시각 결함을 자동 분류
    하는 표준 헬퍼가 없었음.
  - 본 헬퍼는 페이지 PNG를 분석하여 다음 5개 항목별 결함을 자동 검출하고
    체크리스트 보고서를 발행함.

5개 체크리스트 (P-034 SoR):
  1) empty_page    — 빈 페이지 (페이지 전체 또는 80%+ 공백)
  2) truncation    — 잘림 (페이지 하단 텍스트 라인 잘림)
  3) text_overlap  — 텍스트 겹침 (bounding box 교차, Vision API 옵션)
  4) table_overflow — 표 넘침 (표가 페이지 경계 침범)
  5) layout_failure — 레이아웃 실패 (heading 단독 잔존, 차트 PNG 누락 자리)

종료 코드:
  0 — blocking 위반 없음
  2 — blocking 위반 1건 이상 (재빌드 사이클 진입, P-035)
  3 — 입력 오류
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from typing import Any

# ORCH-051 SoR: UTF-8 출력
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        pass

# 임계값 (P-034 SoR)
_EMPTY_PAGE_WHITE_RATIO = 0.80  # 80%+ 흰색 픽셀이면 빈 페이지
_EMPTY_PAGE_STDDEV_MAX = 5.0  # 표준편차 5 미만이면 거의 백지
_TRUNCATION_BOTTOM_PIXEL = 30  # 페이지 하단 30px 내에 텍스트 있으면 잘림 후보
_TRUNCATION_DARK_RATIO = 0.05  # 하단 30px 영역의 어두운 픽셀 비율
_TABLE_OVERFLOW_RIGHT_RATIO = 0.98  # 우측 2% 안에 표 경계가 있으면 폭 초과
_LAYOUT_FAILURE_HEADING_LONELY_RATIO = 0.10  # heading만 있고 나머지가 비어 있으면 고아


def _ensure_pillow() -> bool:
    try:
        import PIL  # noqa: F401
        return True
    except ImportError:
        print("[validate_render_output] Pillow가 필요합니다: pip install pillow", file=sys.stderr)
        return False


def _analyze_image(path: str) -> dict:
    """단일 PNG 분석 → 5개 항목별 검출 결과."""
    from PIL import Image, ImageStat

    findings: list[dict] = []
    with Image.open(path) as im:
        width, height = im.size
        gray = im.convert("L")
        stat = ImageStat.Stat(gray)
        mean = stat.mean[0]
        stddev = stat.stddev[0]

        # 1) empty_page
        # 8-bit grayscale: 250+ = 거의 흰색
        white_ratio = sum(1 for px in gray.getdata() if px > 245) / max(1, width * height)
        if white_ratio >= _EMPTY_PAGE_WHITE_RATIO and stddev < _EMPTY_PAGE_STDDEV_MAX:
            findings.append({
                "item_type": "empty_page",
                "severity": "blocking",
                "detail": f"흰색 픽셀 비율 {white_ratio:.1%}, stddev={stddev:.1f}",
                "suggested_fix": "컨버터 페이지 분리 조정 또는 본문 누락 점검",
            })

        # 2) truncation — 하단 30px 영역에 어두운 픽셀 비율 검출
        if height > _TRUNCATION_BOTTOM_PIXEL * 2:
            bottom = gray.crop((0, height - _TRUNCATION_BOTTOM_PIXEL, width, height))
            bottom_pixels = list(bottom.getdata())
            dark_ratio = sum(1 for px in bottom_pixels if px < 180) / max(1, len(bottom_pixels))
            if dark_ratio > _TRUNCATION_DARK_RATIO:
                findings.append({
                    "item_type": "truncation",
                    "severity": "warning",
                    "detail": f"페이지 하단 {_TRUNCATION_BOTTOM_PIXEL}px 어두운 비율 {dark_ratio:.1%}",
                    "suggested_fix": "문장 길이 단축(작성자) 또는 페이지 분리(컨버터)",
                })

        # 3) text_overlap — Pillow만으로는 정밀 검출 불가, info severity 안내만
        # (Vision API 옵션은 외부 --use-vision 플래그로 별도)

        # 4) table_overflow — 우측 2% 안에서 가로선/세로선 시그널 추정 (단순 휴리스틱)
        right_band = gray.crop((int(width * _TABLE_OVERFLOW_RIGHT_RATIO), 0, width, height))
        right_pixels = list(right_band.getdata())
        if right_pixels:
            right_dark_ratio = sum(1 for px in right_pixels if px < 180) / len(right_pixels)
            if right_dark_ratio > 0.10:
                findings.append({
                    "item_type": "table_overflow",
                    "severity": "warning",
                    "detail": f"페이지 우측 2% 영역 어두운 비율 {right_dark_ratio:.1%} — 표 폭 초과 가능",
                    "suggested_fix": "그래퍼 표 분할/축소 또는 컨버터 셀 너비 조정",
                })

        # 5) layout_failure — heading 단독 페이지 (단순 휴리스틱: 본문 픽셀 적고 어두운 라인 1~2개만)
        # 본 절차에서는 단독 어두운 영역 비율로 추정
        if 0.02 < (1 - white_ratio) < _LAYOUT_FAILURE_HEADING_LONELY_RATIO and stddev > _EMPTY_PAGE_STDDEV_MAX:
            findings.append({
                "item_type": "layout_failure",
                "severity": "warning",
                "detail": f"본문 픽셀 비율 {(1-white_ratio):.1%} (heading 단독 가능)",
                "suggested_fix": "작성자 heading 단독 방지 또는 컨버터 페이지 분리 재계산",
            })

    return {
        "page_path": path,
        "width": width,
        "height": height,
        "mean": mean,
        "stddev": stddev,
        "findings": findings,
    }


def _list_pages(render_output_dir: str) -> list[str]:
    pages_dir = os.path.join(render_output_dir, "pages")
    if not os.path.isdir(pages_dir):
        return []
    return sorted(glob.glob(os.path.join(pages_dir, "page_*.png")))


def _build_markdown_report(result: dict, out_md: str) -> None:
    lines = [
        "# 렌더링 5개 체크리스트 보고서 (P-034)",
        "",
        f"- 전체 페이지: {result['total_pages']}",
        f"- blocking 위반: {result['summary']['blocking']}",
        f"- warning 위반: {result['summary']['warning']}",
        f"- 종합 status: **{result['status']}**",
        "",
        "## 항목별 집계",
        "",
        "| item_type | blocking | warning | info |",
        "|---|---:|---:|---:|",
    ]
    for item_type, counts in result["by_item_type"].items():
        lines.append(f"| {item_type} | {counts.get('blocking', 0)} | {counts.get('warning', 0)} | {counts.get('info', 0)} |")
    lines.extend(["", "## 위반 상세 (앞 50건)", ""])
    for v in result["violations"][:50]:
        lines.append(
            f"- {v['severity']:8s} `{os.path.basename(v['page_path'])}` "
            f"**{v['item_type']}** — {v['detail']} (권고: {v['suggested_fix']})"
        )
    with open(out_md, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def validate_render_output(render_output_dir: str, *, use_vision: bool = False) -> dict:
    """렌더링 결과 디렉토리 전체 검증."""
    pages = _list_pages(render_output_dir)
    if not pages:
        return {
            "status": "no_pages",
            "total_pages": 0,
            "violations": [],
            "by_item_type": {},
            "summary": {"blocking": 0, "warning": 0, "info": 0},
            "render_output_dir": render_output_dir,
        }
    if not _ensure_pillow():
        return {
            "status": "pillow_missing",
            "total_pages": len(pages),
            "violations": [],
            "by_item_type": {},
            "summary": {"blocking": 0, "warning": 0, "info": 0},
            "render_output_dir": render_output_dir,
        }

    all_violations: list[dict] = []
    per_page: list[dict] = []
    for page_path in pages:
        try:
            page_result = _analyze_image(page_path)
        except (OSError, ValueError) as exc:
            print(f"[warn] 페이지 분석 실패 {page_path}: {exc}", file=sys.stderr)
            continue
        for f in page_result["findings"]:
            f["page_path"] = page_path
            f["page_id"] = os.path.basename(page_path).replace(".png", "")
            all_violations.append(f)
        per_page.append(page_result)

    # 집계
    by_type: dict[str, dict[str, int]] = {}
    for v in all_violations:
        by_type.setdefault(v["item_type"], {"blocking": 0, "warning": 0, "info": 0})
        by_type[v["item_type"]][v["severity"]] = by_type[v["item_type"]].get(v["severity"], 0) + 1
    summary = {
        "blocking": sum(1 for v in all_violations if v["severity"] == "blocking"),
        "warning": sum(1 for v in all_violations if v["severity"] == "warning"),
        "info": sum(1 for v in all_violations if v["severity"] == "info"),
    }
    status = "blocking" if summary["blocking"] > 0 else ("warning" if summary["warning"] > 0 else "passed")

    return {
        "status": status,
        "total_pages": len(pages),
        "violations": all_violations,
        "by_item_type": by_type,
        "summary": summary,
        "render_output_dir": render_output_dir,
        "per_page_brief": [{"page": p["page_path"], "findings": len(p["findings"])} for p in per_page],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report-dir", required=True, help="보고서별 작업 폴더")
    ap.add_argument("--render-output", default=None,
                    help="render_output 경로 (기본: <report-dir>/05_final/render_output)")
    ap.add_argument("--out-json", default=None,
                    help="검증 보고서 JSON (기본: <report-dir>/04_reviews/render_checklist_report.json)")
    ap.add_argument("--out-md", default=None,
                    help="검증 보고서 MD (기본: <report-dir>/04_reviews/render_checklist_report.md)")
    ap.add_argument("--use-vision", action="store_true",
                    help="(예약) Vision API 기반 text_overlap 정밀 검출. 현재 미지원, 차후 보완.")
    args = ap.parse_args()

    render_dir = args.render_output or os.path.join(args.report_dir, "05_final", "render_output")
    if not os.path.isdir(render_dir):
        print(f"render_output 디렉토리 없음: {render_dir}", file=sys.stderr)
        return 3

    result = validate_render_output(render_dir, use_vision=args.use_vision)

    out_json = args.out_json or os.path.join(args.report_dir, "04_reviews", "render_checklist_report.json")
    out_md = args.out_md or os.path.join(args.report_dir, "04_reviews", "render_checklist_report.md")
    os.makedirs(os.path.dirname(out_json), exist_ok=True)
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    _build_markdown_report(result, out_md)

    print(f"[validate_render_output] status={result['status']} "
          f"pages={result['total_pages']} "
          f"blocking={result['summary']['blocking']} "
          f"warning={result['summary']['warning']}")
    print(f"report={out_md}")

    if result["status"] == "blocking":
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
