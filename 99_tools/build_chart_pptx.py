#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""HWPX-114 — 그래퍼 차트 PPT 생성기 (스켈레톤).

그래퍼의 차트 3종 산출물(PPT/PNG/JSON) 중 **PPT(편집 가능 마스터)** 부분 담당.
chart_json 1건을 입력받아 python-pptx로 line/bar/pie 차트를 1슬라이드 PPT로 출력.

P-016 SoR: chart_decision == "approve" 항목만 PPT 생성. defer/skip은 호출자가 사전 필터링.

CLI:
    python build_chart_pptx.py --chart-json <path> --output <pptx>
    python build_chart_pptx.py --chart-json <path> --output <pptx> --title "..."
    python build_chart_pptx.py --batch <chart_candidates_array.json> --output-dir <dir>

chart_json 입력 형식 (그래퍼가 생성):
    {
      "chart_id": "ch02_treatment_trend",
      "chart_type": "line" | "bar" | "pie" | "column",
      "title": "연도별 치료비 추이",
      "data": {
        "categories": ["2021", "2022", "2023", "2024"],
        "series": [
          {"name": "정부지원", "values": [100, 120, 150, 180]},
          {"name": "본인부담", "values": [50, 55, 60, 70]}
        ]
      },
      "x_axis_label": "연도",
      "y_axis_label": "금액(백만원)"
    }

의존성: python-pptx (requirements.txt에 명시, HWPX-114 SoR).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass  # 드문 환경 안전


def _load_pptx_modules():
    """python-pptx 모듈 로드. 미설치 시 안내 메시지 + exit 2."""
    try:
        from pptx import Presentation
        from pptx.chart.data import CategoryChartData
        from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
        from pptx.util import Inches, Pt
        return {
            "Presentation": Presentation,
            "CategoryChartData": CategoryChartData,
            "XL_CHART_TYPE": XL_CHART_TYPE,
            "XL_LEGEND_POSITION": XL_LEGEND_POSITION,
            "Inches": Inches,
            "Pt": Pt,
        }
    except ImportError as e:
        sys.stderr.write(
            f"❌ HWPX-114: python-pptx 미설치 — {e}\n"
            f"   pip install python-pptx>=0.6.21\n"
            f"   또는 pip install -r requirements.txt\n"
        )
        sys.exit(2)


_CHART_TYPE_MAP = {
    "line": "LINE",
    "bar": "BAR_CLUSTERED",  # 가로 막대
    "column": "COLUMN_CLUSTERED",  # 세로 막대 (한국 보고서 기본)
    "pie": "PIE",
    "area": "AREA",
    "scatter": "XY_SCATTER",
}


def _resolve_chart_type(chart_type_str: str, XL_CHART_TYPE):
    """chart_type 문자열 → XL_CHART_TYPE enum. 미지원 시 'column'으로 fallback."""
    key = (chart_type_str or "column").strip().lower()
    enum_name = _CHART_TYPE_MAP.get(key, "COLUMN_CLUSTERED")
    if not hasattr(XL_CHART_TYPE, enum_name):
        sys.stderr.write(
            f"⚠ HWPX-114: 차트 타입 '{chart_type_str}' 지원 불가 — COLUMN_CLUSTERED로 fallback\n"
        )
        enum_name = "COLUMN_CLUSTERED"
    return getattr(XL_CHART_TYPE, enum_name)


def build_chart_pptx(chart_data: Dict[str, Any], output_path: str,
                    title_override: str = "") -> str:
    """단일 chart_json → PPTX 파일 생성. 반환: 생성된 파일 경로."""
    mods = _load_pptx_modules()
    Presentation = mods["Presentation"]
    CategoryChartData = mods["CategoryChartData"]
    XL_CHART_TYPE = mods["XL_CHART_TYPE"]
    XL_LEGEND_POSITION = mods["XL_LEGEND_POSITION"]
    Inches = mods["Inches"]
    Pt = mods["Pt"]

    chart_id = chart_data.get("chart_id", "chart")
    title = title_override or chart_data.get("title", chart_id)
    chart_type_str = chart_data.get("chart_type", "column")
    data = chart_data.get("data", {})
    categories = data.get("categories", [])
    series_list = data.get("series", [])

    if not categories or not series_list:
        raise ValueError(
            f"HWPX-114: chart_id={chart_id} 데이터 부족 "
            f"(categories={len(categories)}, series={len(series_list)})"
        )

    # PPT 빌드
    prs = Presentation()
    prs.slide_width = Inches(10)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[5]  # Title Only
    slide = prs.slides.add_slide(blank_layout)
    if slide.shapes.title:
        slide.shapes.title.text = title

    # 차트 데이터 객체
    cd = CategoryChartData()
    cd.categories = [str(c) for c in categories]
    for series in series_list:
        name = series.get("name", "Series")
        values = series.get("values", [])
        # 값 정규화 (None → 0, 문자열 → float 시도)
        clean_values = []
        for v in values:
            if v is None:
                clean_values.append(0)
            else:
                try:
                    clean_values.append(float(v))
                except (TypeError, ValueError):
                    clean_values.append(0)
        cd.add_series(name, clean_values)

    chart_type_enum = _resolve_chart_type(chart_type_str, XL_CHART_TYPE)

    # 차트 위치/크기 (10x7.5 슬라이드 중 본문 영역)
    cx, cy, cw, ch = Inches(0.5), Inches(1.2), Inches(9), Inches(5.5)
    chart_shape = slide.shapes.add_chart(chart_type_enum, cx, cy, cw, ch, cd)
    chart = chart_shape.chart

    # 범례 노출 (pie 외에는 series 2개 이상일 때만)
    if chart_type_str.lower() == "pie" or len(series_list) >= 2:
        chart.has_legend = True
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False

    # 축 라벨 (pie/doughnut는 축 없음)
    if chart_type_str.lower() not in ("pie", "doughnut"):
        try:
            x_label = chart_data.get("x_axis_label", "")
            y_label = chart_data.get("y_axis_label", "")
            if x_label:
                chart.category_axis.has_title = True
                chart.category_axis.axis_title.text_frame.text = x_label
            if y_label:
                chart.value_axis.has_title = True
                chart.value_axis.axis_title.text_frame.text = y_label
        except Exception:
            # 일부 chart_type은 axis 접근 불가 → silent skip
            pass

    # 출력
    os.makedirs(os.path.dirname(os.path.abspath(output_path)) or ".", exist_ok=True)
    prs.save(output_path)
    return os.path.abspath(output_path)


def main(argv: List[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="HWPX-114 — 그래퍼 차트 PPT 생성기 (스켈레톤). "
                    "chart_json 1건을 1슬라이드 PPT로 출력. "
                    "의존성: python-pptx (requirements.txt 참조)."
    )
    p.add_argument("--chart-json", help="단일 chart_json 입력 경로")
    p.add_argument("--output", help="출력 PPTX 경로 (단일 모드)")
    p.add_argument("--title", default="", help="제목 override (선택)")
    p.add_argument("--batch", help="chart_candidates 배열 JSON 입력 (배치 모드)")
    p.add_argument("--output-dir", default="",
                   help="배치 모드 출력 디렉터리. <output-dir>/<chart_id>.pptx로 저장")
    p.add_argument("--skip-deferred", action="store_true", default=True,
                   help="P-016 SoR: chart_decision != 'approve'는 자동 skip (기본 True)")
    args = p.parse_args(argv)

    if args.batch:
        if not args.output_dir:
            sys.stderr.write("❌ --batch 사용 시 --output-dir 필수\n")
            return 2
        if not os.path.exists(args.batch):
            sys.stderr.write(f"❌ batch 파일 없음: {args.batch}\n")
            return 1
        try:
            with open(args.batch, "r", encoding="utf-8") as f:
                batch_data = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            sys.stderr.write(f"❌ batch JSON 로드 실패: {e}\n")
            return 1
        candidates = batch_data if isinstance(batch_data, list) else batch_data.get("chart_candidates", [])
        os.makedirs(args.output_dir, exist_ok=True)
        ok, skipped, failed = 0, 0, 0
        for c in candidates:
            cid = c.get("chart_id", "unknown")
            decision = (c.get("chart_decision") or "approve").strip().lower()
            if args.skip_deferred and decision not in ("approve", "approved", "yes"):
                sys.stderr.write(f"  · skip chart_id={cid} (chart_decision={decision})\n")
                skipped += 1
                continue
            out_path = os.path.join(args.output_dir, f"{cid}.pptx")
            try:
                generated = build_chart_pptx(c, out_path)
                print(f"  ✓ {cid} → {generated}")
                ok += 1
            except Exception as e:
                sys.stderr.write(f"  ✗ {cid} 실패: {e}\n")
                failed += 1
        print(f"📊 HWPX-114 완료: 성공 {ok}건 / skip {skipped}건 / 실패 {failed}건")
        return 0 if failed == 0 else 1

    # 단일 모드
    if not args.chart_json or not args.output:
        sys.stderr.write("❌ --chart-json + --output 필수 (또는 --batch + --output-dir)\n")
        return 2
    if not os.path.exists(args.chart_json):
        sys.stderr.write(f"❌ chart-json 파일 없음: {args.chart_json}\n")
        return 1
    try:
        with open(args.chart_json, "r", encoding="utf-8") as f:
            chart_data = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        sys.stderr.write(f"❌ chart-json 로드 실패: {e}\n")
        return 1
    try:
        generated = build_chart_pptx(chart_data, args.output, title_override=args.title)
    except ValueError as e:
        sys.stderr.write(f"❌ 차트 생성 실패: {e}\n")
        return 1
    print(f"📊 HWPX-114: {generated}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
