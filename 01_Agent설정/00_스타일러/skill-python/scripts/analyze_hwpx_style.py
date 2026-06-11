"""
HWPX 스타일 패턴 분석기
=======================
기존 HWPX 보고서 파일을 분석하여 스타일 패턴을 추출하고
govern_style_patter_skill.md 형식의 마크다운 파일로 출력.

사용법:
  python analyze_hwpx_style.py <hwpx_file> [출력.md]

분석 항목:
  - header.xml: charPr, paraPr, borderFill, 폰트 정의
  - section0.xml: 문단 스타일(pp/cp 페어)별 그룹핑, 표 패턴, 텍스트 샘플
  - 문서 유형 자동 분류 (서면보고/보도자료)
  - 스타일 ID 매핑 관계

SoR 참조:
  - P-031: 본 스크립트는 `보고서서식/`에 배치된 HWPX 파일만 분석 대상으로 한다.
    `00_sources/`의 HWPX는 자료분석가 원천 자료 전용이며 본 스크립트로
    호출하지 않는다. 입력 경로 분리(자료분석가 ← 00_sources/, 스타일러 ← 보고서서식/).
  - HWPX-001/002/003/006: 입력·skip·로고 후보 0개·ParseError 처리 SoR.
  - P-007: 본 스크립트를 호출하는 에이전트(스타일러)는 단순/형식 작업군
    (claude-sonnet-4-6 / gpt-5.4) 모델 매핑.
"""

import sys
import os
import re
import zipfile
import json
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass  # 드문 환경 안전

HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"
HS = "http://www.hancom.co.kr/hwpml/2011/section"
HH = "http://www.hancom.co.kr/hwpml/2011/head"
HC = "http://www.hancom.co.kr/hwpml/2011/core"

for prefix, uri in [("hp", HP), ("hs", HS), ("hh", HH), ("hc", HC)]:
    ET.register_namespace(prefix, uri)


def analyze_hwpx(hwpx_path):
    """HWPX 파일을 분석하여 스타일 정보를 dict로 반환"""
    result = {
        "file": os.path.basename(hwpx_path),
        "doc_type": "알 수 없음",
        "fonts": [],
        "char_prs": [],      # charPr 목록
        "para_prs": [],      # paraPr 목록
        "border_fills": [],  # borderFill 목록
        "para_blocks": [],   # 문단별 pp/cp/text 정보
        "style_groups": [],  # pp_cp 조합별 그룹
        "table_patterns": [], # 표별 row/col/셀 너비/텍스트 패턴
        "table_count": 0,
        "total_paras": 0,
        "summary": {},
    }

    with zipfile.ZipFile(hwpx_path, "r") as zf:
        files = zf.namelist()

        # header.xml 파싱
        if "Contents/header.xml" in files:
            header_xml = zf.read("Contents/header.xml").decode("utf-8")
            _parse_header(header_xml, result)

        # section0.xml 파싱
        if "Contents/section0.xml" in files:
            section_xml = zf.read("Contents/section0.xml").decode("utf-8")
            _parse_section(section_xml, result)

    # 문서 유형 자동 분류
    result["doc_type"] = _classify_doc_type(result)

    return result


def _build_font_map(fonts):
    """font id → face name 맵 생성 (HANGUL 우선)"""
    id_to_name = {}
    for f in fonts:
        fid = f["id"]
        if fid not in id_to_name or f["lang"] == "HANGUL":
            id_to_name[fid] = f["face"]
    return id_to_name


def _parse_header(header_xml, result):
    """header.xml에서 폰트, charPr, paraPr, borderFill 추출"""
    root = ET.fromstring(header_xml)

    # 폰트 추출
    for ff in root.findall(f".//{{{HH}}}fontface"):
        lang = ff.get("lang", "")
        for f in ff.findall(f"{{{HH}}}font"):
            result["fonts"].append({
                "id": f.get("id"),
                "face": f.get("face"),
                "type": f.get("type"),
                "lang": lang,
            })

    font_map = _build_font_map(result["fonts"])

    # charPr 추출
    for cp in root.findall(f".//{{{HH}}}charPr"):
        fr = cp.find(f"{{{HH}}}fontRef")
        font_ref = {}
        if fr is not None:
            font_ref = dict(fr.attrib)
        bold = cp.find(f"{{{HH}}}bold")
        # 폰트 ID → 폰트명 변환
        resolved = {}
        for k, v in font_ref.items():
            resolved[k] = font_map.get(v, v)
        item = {
            "id": cp.get("id"),
            "height": cp.get("height"),
            "textColor": cp.get("textColor"),
            "fontRef": font_ref,
            "fontNames": resolved,
            "bold": bold is not None,
        }
        result["char_prs"].append(item)

    # paraPr 추출
    for pp in root.findall(f".//{{{HH}}}paraPr"):
        margin_info = {}
        # margin이 hp:switch > hp:case/default 안에 중첩될 수 있음
        for m in pp.iter(f"{{{HH}}}margin"):
            for child in m:
                local = child.tag.split("}")[-1] if "}" in child.tag else child.tag
                if local in ("left", "right", "prev", "next", "intent") and child.get("value"):
                    margin_info[local] = child.get("value")

        align = pp.find(f"{{{HH}}}align")
        align_h = align.get("horizontal") if align is not None else ""

        # lineSpacing도 중첩 구조일 수 있음
        ls_el = pp.find(f"{{{HH}}}lineSpacing")
        if ls_el is None:
            for candidate in pp.iter(f"{{{HH}}}lineSpacing"):
                ls_el = candidate
                break
        ls_val = ls_el.get("value") if ls_el is not None else ""

        item = {
            "id": pp.get("id"),
            "align": align_h,
            "margin": margin_info,
            "lineSpacing": ls_val,
        }
        result["para_prs"].append(item)

    # borderFill 추출
    for bf in root.findall(f".//{{{HH}}}borderFill"):
        borders = {}
        for side in ["leftBorder", "rightBorder", "topBorder", "bottomBorder"]:
            el = bf.find(f"{{{HH}}}{side}")
            if el is not None:
                borders[side] = {"type": el.get("type"), "width": el.get("width"), "color": el.get("color")}

        fill = bf.find(f".//{{{HC}}}winBrush")
        fill_color = fill.get("faceColor") if fill is not None else None
        if fill_color and fill_color.lower() == "none":
            fill_color = None

        result["border_fills"].append({
            "id": bf.get("id"),
            "borders": borders,
            "fillColor": fill_color,
        })

    # charPr/paraPr 정보에서 ID 범위 추론
    cp_ids = sorted([int(c["id"]) for c in result["char_prs"] if c["id"].isdigit()])
    pp_ids = sorted([int(p["id"]) for p in result["para_prs"] if p["id"].isdigit()])
    result["summary"]["charPr_range"] = f"{cp_ids[0]}~{cp_ids[-1]}" if cp_ids else "없음"
    result["summary"]["paraPr_range"] = f"{pp_ids[0]}~{pp_ids[-1]}" if pp_ids else "없음"
    result["summary"]["font_count"] = len(set(f["face"] for f in result["fonts"]))
    result["summary"]["borderFill_count"] = len(result["border_fills"])


def _parse_section(section_xml, result):
    """section0.xml에서 문단/표 스타일 패턴 추출"""
    root = ET.fromstring(section_xml)
    para_blocks = []
    table_count = 0

    # 모든 p 요소 (직계 + 중첩 포함)
    for p in root.iter(f"{{{HP}}}p"):
        pp = p.get("paraPrIDRef", "0")
        sid = p.get("styleIDRef", "0")

        # 첫 번째 run의 charPrIDRef
        first_run = p.find(f"{{{HP}}}run")
        cp = "0"
        if first_run is not None:
            cp = first_run.get("charPrIDRef", "0")

        # 텍스트 추출
        texts = []
        for t in p.findall(f".//{{{HP}}}t"):
            if t.text:
                texts.append(t.text)
        raw_text = "".join(texts)
        text = raw_text.strip()
        # 본문 prefix 공백 칸수 (탭이나 NBSP는 일반 스페이스로 환산하지 않음)
        leading_match = re.match(r"^( *)", raw_text)
        leading_spaces = len(leading_match.group(1)) if leading_match else 0

        # 표 포함 여부
        has_table = p.find(f".//{{{HP}}}tbl") is not None
        if has_table:
            table_count += 1

        para_blocks.append({
            "pp": pp,
            "cp": cp,
            "sid": sid,
            "text": text,
            "rawText": raw_text,
            "leadingSpaces": leading_spaces,
            "hasTable": has_table,
            "len": len(text),
        })

    result["para_blocks"] = para_blocks
    result["table_count"] = table_count
    result["total_paras"] = len(para_blocks)

    # pp_cp 조합별 그룹핑
    groups = defaultdict(lambda: {"pp": "", "cp": "", "count": 0, "totalLen": 0, "samples": [], "hasTable": False})
    for pb in para_blocks:
        key = f"pp{pb['pp']}_cp{pb['cp']}"
        g = groups[key]
        g["pp"] = pb["pp"]
        g["cp"] = pb["cp"]
        g["count"] += 1
        g["totalLen"] += pb["len"]
        if pb["text"] and len(g["samples"]) < 3:
            g["samples"].append(pb["text"][:80])
        if pb["hasTable"]:
            g["hasTable"] = True

    style_groups = sorted(groups.values(), key=lambda x: -x["count"])
    result["style_groups"] = style_groups
    result["table_patterns"] = _extract_table_patterns(root)


def _extract_table_patterns(root):
    """section0.xml의 표 구조와 셀 너비를 추출."""
    patterns = []
    roman_re = re.compile(r"^[ⅠⅡⅢⅣⅤⅥⅦⅧ]")

    for idx, tbl in enumerate(root.findall(f".//{{{HP}}}tbl"), 1):
        rows = tbl.findall(f"{{{HP}}}tr")
        first_row = rows[0] if rows else None
        cells = first_row.findall(f"{{{HP}}}tc") if first_row is not None else []
        cell_widths = []
        cell_borders = []
        cell_texts = []

        for tc in cells:
            sz = tc.find(f"{{{HP}}}cellSz")
            width = sz.get("width") if sz is not None else ""
            try:
                cell_widths.append(int(width))
            except (TypeError, ValueError):
                cell_widths.append(0)

            cell_borders.append(tc.get("borderFillIDRef", ""))
            texts = []
            for t in tc.findall(f".//{{{HP}}}t"):
                if t.text:
                    texts.append(t.text)
            cell_texts.append("".join(texts).strip())

        first_text = cell_texts[0] if cell_texts else ""
        row_cnt = int(tbl.get("rowCnt", len(rows)) or 0)
        col_cnt = int(tbl.get("colCnt", len(cells)) or 0)

        role = "data_table"
        if row_cnt == 1 and col_cnt == 1:
            role = "title_table"
        elif row_cnt == 1 and col_cnt == 3 and roman_re.match(first_text):
            role = "section_heading_table"

        sz = tbl.find(f"{{{HP}}}sz")
        table_width = sz.get("width") if sz is not None else ""
        table_height = sz.get("height") if sz is not None else ""

        patterns.append({
            "index": idx,
            "role": role,
            "rowCnt": row_cnt,
            "colCnt": col_cnt,
            "tableWidth": table_width,
            "tableHeight": table_height,
            "cellWidths": cell_widths,
            "cellBorderFillIDs": cell_borders,
            "firstRowTexts": cell_texts,
        })

    return patterns


def extract_table_decoration_summary(hwpx_path):
    """샘플 HWPX의 표 시각 양식을 집계.

    콘텐츠 표(2행 이상 + 2열 이상)들로부터:
      - 첫 행 셀의 borderFillIDRef → 헤더 borderFill 최빈 ID
      - 데이터 셀의 borderFillIDRef → 본문 borderFill 최빈 ID
      - 첫 행 셀의 paraPrIDRef align → 헤더 정렬 최빈
      - 데이터 셀의 paraPrIDRef align → 데이터 정렬 최빈
      - 첫 행 셀의 charPrIDRef → 헤더 charPr 최빈
      - 데이터 셀의 charPrIDRef → 본문 charPr 최빈
    를 추출하고, borderFill ID → 채움색·테두리 종류 매핑을 함께 반환한다.
    """
    with zipfile.ZipFile(hwpx_path, "r") as zf:
        hdr = ET.fromstring(zf.read("Contents/header.xml").decode("utf-8"))
        sec = ET.fromstring(zf.read("Contents/section0.xml").decode("utf-8"))

    # borderFill ID → 상세 dict
    bf_map = {}
    for bf in hdr.findall(f".//{{{HH}}}borderFill"):
        sides = {}
        for s in ["leftBorder", "rightBorder", "topBorder", "bottomBorder"]:
            el = bf.find(f"{{{HH}}}{s}")
            if el is not None:
                sides[s] = {
                    "type": el.get("type"),
                    "width": el.get("width"),
                    "color": el.get("color"),
                }
        fill = bf.find(f".//{{{HC}}}winBrush")
        fc = fill.get("faceColor") if fill is not None else None
        bf_map[bf.get("id")] = {"sides": sides, "fill": fc}

    # paraPr ID → align 맵
    pp_align = {}
    for pp in hdr.findall(f".//{{{HH}}}paraPr"):
        al = pp.find(f"{{{HH}}}align")
        pp_align[pp.get("id")] = al.get("horizontal") if al is not None else ""

    # charPr ID → height/bold/fontRef 맵
    cp_map = {}
    for cp in hdr.findall(f".//{{{HH}}}charPr"):
        bold = cp.find(f"{{{HH}}}bold") is not None
        fr = cp.find(f"{{{HH}}}fontRef")
        cp_map[cp.get("id")] = {
            "height": cp.get("height"),
            "bold": bold,
            "fontRef": fr.get("hangul") if fr is not None else "",
            "color": cp.get("textColor"),
        }

    # 콘텐츠 표 순회
    header_bf = Counter()
    body_bf = Counter()
    header_pp = Counter()
    body_pp = Counter()
    header_cp = Counter()
    body_cp = Counter()
    col_width_samples = []
    content_tbl_count = 0

    def _cell_has_text(tc):
        """셀에 1글자 이상 텍스트가 있는지 확인 (빈 셀은 통계에서 제외)."""
        for t in tc.findall(f".//{{{HP}}}t"):
            if t.text and t.text.strip():
                return True
        return False

    for tbl in sec.iter(f"{{{HP}}}tbl"):
        rows = tbl.findall(f"{{{HP}}}tr")
        if len(rows) < 2:
            continue
        first_row_cells = rows[0].findall(f"{{{HP}}}tc")
        if len(first_row_cells) < 2:
            continue
        content_tbl_count += 1

        # 헤더 행 (1행) — 빈 셀은 borderFill/pp/cp 통계에서 제외 (v7: 빈 셀 필터)
        widths = []
        for tc in first_row_cells:
            has_text = _cell_has_text(tc)
            bf_id = tc.get("borderFillIDRef", "")
            if bf_id and has_text:
                header_bf[bf_id] += 1
            if has_text:
                p = tc.find(f".//{{{HP}}}p")
                if p is not None:
                    pp_id = p.get("paraPrIDRef", "")
                    if pp_id:
                        header_pp[pp_id] += 1
                run = tc.find(f".//{{{HP}}}run")
                if run is not None:
                    cp_id = run.get("charPrIDRef", "")
                    if cp_id:
                        header_cp[cp_id] += 1
            # 너비는 빈 셀이든 아니든 모두 집계 (너비 비율은 모든 셀이 의미 있음)
            sz = tc.find(f"{{{HP}}}cellSz")
            if sz is not None:
                try:
                    widths.append(int(sz.get("width")))
                except (TypeError, ValueError):
                    pass
        if widths and len(widths) >= 2:
            total = sum(widths)
            if total > 0:
                pct = [round(w / total * 100, 1) for w in widths]
                col_width_samples.append(pct)

        # 데이터 행 (2행~) — 빈 셀은 통계에서 제외 (v7: 빈 셀 필터)
        for tr in rows[1:]:
            for tc in tr.findall(f"{{{HP}}}tc"):
                if not _cell_has_text(tc):
                    continue
                bf_id = tc.get("borderFillIDRef", "")
                if bf_id:
                    body_bf[bf_id] += 1
                p = tc.find(f".//{{{HP}}}p")
                if p is not None:
                    pp_id = p.get("paraPrIDRef", "")
                    if pp_id:
                        body_pp[pp_id] += 1
                run = tc.find(f".//{{{HP}}}run")
                if run is not None:
                    cp_id = run.get("charPrIDRef", "")
                    if cp_id:
                        body_cp[cp_id] += 1

    def top_with_detail(counter, lookup, n=3):
        items = []
        for k, v in counter.most_common(n):
            items.append({"id": k, "count": v, "detail": lookup.get(k)})
        return items

    return {
        "content_table_count": content_tbl_count,
        "header_borderFill_top": top_with_detail(header_bf, bf_map),
        "body_borderFill_top": top_with_detail(body_bf, bf_map),
        "header_paraPr_align_top": top_with_detail(header_pp, pp_align),
        "body_paraPr_align_top": top_with_detail(body_pp, pp_align),
        "header_charPr_top": top_with_detail(header_cp, cp_map),
        "body_charPr_top": top_with_detail(body_cp, cp_map),
        "column_width_samples_pct": col_width_samples[:5],
    }


def _build_grapher_table_catalog_block(sample_name, summary, font_id_to_name):
    """그래퍼 table_SKILL.md에 추가할 카탈로그 블록(Markdown) 생성."""
    lines = []
    lines.append(f"### 6.X `{sample_name}`")
    lines.append("")
    lines.append(f"- **총 콘텐츠 표 수**: {summary['content_table_count']}개")

    def fmt_bf(items, label):
        if not items:
            return f"- **{label}**: 감지 안 됨"
        top = items[0]
        detail = top.get("detail") or {}
        sides = detail.get("sides", {})
        fill = detail.get("fill") or "None(흰색)"
        side_str_list = []
        for s, info in sides.items():
            if info.get("type") and info["type"] != "NONE":
                side_str_list.append(f"{s.replace('Border','')}={info['type']} {info['width']}")
        return f"- **{label}**: ID={top['id']} | fill=`{fill}` | " + ", ".join(side_str_list)

    lines.append(fmt_bf(summary["header_borderFill_top"], "헤더 borderFill 최빈"))
    lines.append(fmt_bf(summary["body_borderFill_top"], "본문 borderFill 최빈"))

    def fmt_align(items, label):
        if not items:
            return f"- **{label}**: 감지 안 됨"
        top = items[0]
        return f"- **{label}**: pp={top['id']} | align=`{top.get('detail') or ''}`"

    lines.append(fmt_align(summary["header_paraPr_align_top"], "헤더 정렬 최빈"))
    lines.append(fmt_align(summary["body_paraPr_align_top"], "데이터 정렬 최빈"))

    def fmt_cp(items, label):
        if not items:
            return f"- **{label}**: 감지 안 됨"
        top = items[0]
        d = top.get("detail") or {}
        h = d.get("height")
        h_pt = f"{int(h)//100}pt" if h and h.isdigit() else h
        font = font_id_to_name.get(d.get("fontRef") or "", d.get("fontRef") or "")
        bold = "Bold" if d.get("bold") else "Regular"
        return f"- **{label}**: cp={top['id']} | {h_pt} | {font} | {bold}"

    lines.append(fmt_cp(summary["header_charPr_top"], "헤더 폰트 최빈"))
    lines.append(fmt_cp(summary["body_charPr_top"], "본문 폰트 최빈"))

    if summary["column_width_samples_pct"]:
        lines.append("- **샘플 표의 열 너비 비율(%)**:")
        for s in summary["column_width_samples_pct"]:
            lines.append(f"  - `{s}`")
    lines.append("")
    return "\n".join(lines)


def update_grapher_table_skill(sample_name, summary, font_id_to_name, skill_path):
    """그래퍼 table_SKILL.md에 본 샘플 카탈로그 블록을 추가/갱신."""
    block = _build_grapher_table_catalog_block(sample_name, summary, font_id_to_name)

    if not os.path.exists(skill_path):
        # 골격 생성
        skeleton = (
            "# Skill: table_SKILL.md (표 양식 규칙)\n\n"
            "*(스타일러가 자동 생성한 골격 — 운영 규칙은 수동 보강 필요)*\n\n"
            "## 6. 샘플별 표 양식 카탈로그\n\n"
            f"{block}\n"
            "### (다음 샘플이 들어오면 여기에 추가)\n"
        )
        os.makedirs(os.path.dirname(skill_path), exist_ok=True)
        with open(skill_path, "w", encoding="utf-8") as f:
            f.write(skeleton)
        return f"📝 table_SKILL.md 신규 생성: {skill_path}"

    with open(skill_path, "r", encoding="utf-8") as f:
        content = f.read()

    # 동일 샘플명 블록이 이미 있으면 교체, 없으면 placeholder 앞에 삽입
    sample_header_pat = re.compile(r"^### 6\.\d+\s+`" + re.escape(sample_name) + r"`.*?(?=^### |\Z)", re.M | re.S)
    if sample_header_pat.search(content):
        content = sample_header_pat.sub(block + "\n", content, count=1)
        action = "갱신"
    else:
        placeholder_pat = re.compile(r"(### .*?다음 샘플이 들어오면 여기에 추가.*?$)", re.M)
        if placeholder_pat.search(content):
            content = placeholder_pat.sub(block + "\n\\1", content, count=1)
        else:
            content = content.rstrip() + "\n\n" + block + "\n"
        action = "추가"

    with open(skill_path, "w", encoding="utf-8") as f:
        f.write(content)
    return f"📝 table_SKILL.md {action} 완료: {skill_path}"


def _build_grapher_chart_catalog_block(sample_name, chart_count):
    lines = []
    lines.append(f"### 7.X `{sample_name}`")
    lines.append("")
    lines.append(f"- **삽입된 차트 수**: {chart_count}개")
    if chart_count == 0:
        lines.append("- **차트 패턴 유추 근거 없음** — 본 샘플은 표 중심 보고서")
        lines.append("- **시사점**: 오케스트레이터는 보수적 `chart_decision` 운영 권장 (기본 `\"skip\"`, 강한 비교 근거 시만 `\"approve\"`)")
    else:
        lines.append("- *(차트 이미지의 내부 색·축 추출은 시각 분석 도구 필요 — 사용자 보완)*")
    lines.append("")
    return "\n".join(lines)


def update_grapher_chart_skill(sample_name, chart_count, skill_path):
    block = _build_grapher_chart_catalog_block(sample_name, chart_count)

    if not os.path.exists(skill_path):
        skeleton = (
            "# Skill: chart_SKILL.md (그래프 양식 규칙)\n\n"
            "*(스타일러가 자동 생성한 골격 — 운영 규칙은 수동 보강 필요)*\n\n"
            "## 7. 샘플별 차트 양식 카탈로그\n\n"
            f"{block}\n"
            "### (다음 샘플이 들어오면 여기에 추가)\n"
        )
        os.makedirs(os.path.dirname(skill_path), exist_ok=True)
        with open(skill_path, "w", encoding="utf-8") as f:
            f.write(skeleton)
        return f"📝 chart_SKILL.md 신규 생성: {skill_path}"

    with open(skill_path, "r", encoding="utf-8") as f:
        content = f.read()

    sample_header_pat = re.compile(r"^### 7\.\d+\s+`" + re.escape(sample_name) + r"`.*?(?=^### |\Z)", re.M | re.S)
    if sample_header_pat.search(content):
        content = sample_header_pat.sub(block + "\n", content, count=1)
        action = "갱신"
    else:
        placeholder_pat = re.compile(r"(### .*?다음 샘플이 들어오면 여기에 추가.*?$)", re.M)
        if placeholder_pat.search(content):
            content = placeholder_pat.sub(block + "\n\\1", content, count=1)
        else:
            content = content.rstrip() + "\n\n" + block + "\n"
        action = "추가"

    with open(skill_path, "w", encoding="utf-8") as f:
        f.write(content)
    return f"📝 chart_SKILL.md {action} 완료: {skill_path}"


def _count_charts_in_sample(hwpx_path):
    """샘플 HWPX 안의 차트(또는 차트 이미지) 개수를 추정."""
    cnt = 0
    with zipfile.ZipFile(hwpx_path, "r") as zf:
        for name in zf.namelist():
            if name.startswith("Contents/Chart") or name.endswith(".chart"):
                cnt += 1
    return cnt


# ─── 로고 후보 검출·추출 ───
LOGO_IMAGE_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".svg", ".wmf")


def detect_logo_candidates(hwpx_path):
    """샘플 HWPX의 BinData 폴더에서 로고 후보 이미지 식별.

    선정 기준:
    1) BinData/ 하위 이미지 파일 중 png/jpg/bmp 우선 (wmf/gif는 후순위)
    2) section0.xml에서 가장 먼저 등장하는 <hp:pic>이 사용하는 이미지를 "표지 로고 1순위"로 추정
    3) content.hpf의 manifest에서 image1/image2 등 일련번호 첫 항목을 함께 기록

    반환:
        {
            "all_images": [{"name":..., "size":..., "ext":..., "media_type":...}],
            "first_pic_used_image": "BinData/imageX.png" or None,
            "logo_top_candidate": "BinData/imageX.png" or None,
            "binItem_manifest": [...]
        }
    """
    result = {
        "all_images": [],
        "first_pic_used_image": None,
        "logo_top_candidate": None,
        "binItem_manifest": [],
    }
    with zipfile.ZipFile(hwpx_path, "r") as zf:
        names = zf.namelist()

        # 1) BinData 이미지 목록
        for name in names:
            if not name.startswith("BinData/"):
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext not in LOGO_IMAGE_EXT:
                continue
            info = zf.getinfo(name)
            result["all_images"].append({
                "name": name,
                "size": info.file_size,
                "ext": ext,
            })

        # 2) content.hpf manifest에서 binItem 식별자 추출
        if "Contents/content.hpf" in names:
            hpf = zf.read("Contents/content.hpf").decode("utf-8")
            # opf:item id="image1" href="BinData/image1.png" media-type="image/png" isEmbeded="1"
            for m in re.finditer(
                r'<opf:item\s+id="([^"]+)"\s+href="(BinData/[^"]+)"\s+media-type="([^"]+)"',
                hpf,
            ):
                result["binItem_manifest"].append({
                    "id": m.group(1),
                    "href": m.group(2),
                    "media_type": m.group(3),
                })

        # 3) section0.xml의 첫 pic이 사용하는 이미지 찾기
        if "Contents/section0.xml" in names:
            sec = zf.read("Contents/section0.xml").decode("utf-8")
            # 첫 hp:pic 위치
            pic_idx = sec.find("<hp:pic")
            if pic_idx >= 0:
                pic_ctx = sec[pic_idx:pic_idx + 5000]
                # 다음 hp:img 또는 binDataRefName 등 참조 검색
                m = re.search(r'binDataRef(?:Name|ID)?="([^"]+)"', pic_ctx)
                bin_ref = m.group(1) if m else None
                # 참조 못 찾으면 hp:img 안의 binData id 시도
                if not bin_ref:
                    m2 = re.search(r'<hp:img[^>]*binData[^=]*="([^"]+)"', pic_ctx)
                    bin_ref = m2.group(1) if m2 else None
                if bin_ref:
                    # binItem id로 manifest 매핑
                    for item in result["binItem_manifest"]:
                        if item["id"] == bin_ref:
                            result["first_pic_used_image"] = item["href"]
                            break

        # 4) 로고 1순위 결정
        #    공공기관 로고는 보통 단순 벡터/아이콘 이미지라 크기가 작음(< 100KB).
        #    표지에 사용된 첫 pic이 명확히 식별되지 않을 경우, 작은 이미지를 우선.
        if result["first_pic_used_image"]:
            result["logo_top_candidate"] = result["first_pic_used_image"]
        else:
            png_like = [
                i for i in result["all_images"]
                if i["ext"] in (".png", ".jpg", ".jpeg", ".gif")
            ]
            # < 100KB 후보 중 작은 순으로 우선
            small = sorted([i for i in png_like if i["size"] < 100_000], key=lambda x: x["size"])
            if small:
                # 너무 작은(< 1KB) 것은 제외 (장식 dot 등)
                viable = [i for i in small if i["size"] >= 1024]
                result["logo_top_candidate"] = (viable[0]["name"] if viable else small[-1]["name"])
            elif png_like:
                # 작은 게 하나도 없으면 manifest 첫 png
                for item in result["binItem_manifest"]:
                    if item["href"].startswith("BinData/") and any(
                        item["href"].lower().endswith(e) for e in (".png", ".jpg", ".jpeg")
                    ):
                        result["logo_top_candidate"] = item["href"]
                        break

    return result


def extract_logo(hwpx_path, target_image_path, output_path):
    """HWPX의 특정 BinData 이미지를 파일로 추출.

    target_image_path 예: "BinData/image1.png"
    output_path 예: "<보고서폴더>/02_agent_notes/logo/sample_cover_logo.png"
    """
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    with zipfile.ZipFile(hwpx_path, "r") as zf:
        with zf.open(target_image_path) as src, open(output_path, "wb") as dst:
            dst.write(src.read())
    return output_path


def format_logo_candidates_report(candidates):
    """detect_logo_candidates 결과를 사람이 읽기 좋은 문자열로 변환."""
    lines = []
    lines.append(f"이미지 리소스: {len(candidates['all_images'])}개")
    for img in candidates["all_images"]:
        size_kb = img["size"] / 1024
        marker = " ← 로고 1순위" if img["name"] == candidates["logo_top_candidate"] else ""
        first_pic_marker = " (표지 첫 그림)" if img["name"] == candidates["first_pic_used_image"] else ""
        lines.append(f"  - {img['name']} ({size_kb:,.1f} KB){first_pic_marker}{marker}")
    if not candidates["logo_top_candidate"]:
        lines.append("  ⚠ 로고 후보 자동 식별 실패")
    return "\n".join(lines)


def _resolve_grapher_skill_dir(script_path):
    """스크립트 위치에서 위로 올라가며 01_Agent설정/08_그래퍼 폴더를 찾는다."""
    cur = os.path.dirname(os.path.abspath(script_path))
    for _ in range(6):
        candidate = os.path.join(cur, "01_Agent설정", "08_그래퍼")
        if os.path.isdir(candidate):
            return candidate
        cur = os.path.dirname(cur)
    return None


def _classify_doc_type(result):
    """분석 결과로 문서 유형 판별"""
    all_text = " ".join(pb["text"] for pb in result["para_blocks"])

    if "보도자료" in all_text and "보도시점" in all_text:
        return "보도자료"
    if "서면보고" in all_text:
        return "서면보고"

    # charPr 범위로 판별
    cp_range = result["summary"].get("charPr_range", "")
    if cp_range:
        try:
            start = int(cp_range.split("~")[0])
            if 42 <= start <= 66:
                return "보도자료"
        except (ValueError, IndexError):
            pass
    return "일반문서"


def _char_pr_to_table(char_prs):
    """charPr 목록을 표 형식 문자열로 변환"""
    lines = []
    lines.append("| ID | 높이(pt) | 폰트 | 굵게 | 색상 |")
    lines.append("|----|---------|------|------|------|")
    for cp in char_prs:
        cid = cp["id"]
        h = str(int(cp["height"]) // 100) + "pt" if cp["height"] and cp["height"].isdigit() else cp.get("height", "")
        fn = cp.get("fontNames", {})
        face = fn.get("hangul", fn.get("latin", ""))
        if not face:
            fr = cp.get("fontRef", {})
            face = fr.get("hangul", fr.get("latin", ""))
        bold = "Bold" if cp["bold"] else "보통"
        color = cp.get("textColor", "")
        lines.append(f"| {cid} | {h} | {face} | {bold} | {color} |")
    return "\n".join(lines)


def _para_pr_to_table(para_prs):
    """paraPr 목록을 표 형식 문자열로 변환"""
    lines = []
    lines.append("| ID | 정렬 | 왼쪽여백 | 들여쓰기 | 문단앞 | 문단뒤 | 줄간격 |")
    lines.append("|----|------|---------|---------|-------|-------|--------|")
    for pp in para_prs:
        pid = pp["id"]
        align = pp.get("align", "")
        m = pp.get("margin", {})
        left = m.get("left", "")
        intent = m.get("intent", "")
        prev = m.get("prev", "")
        nxt = m.get("next", "")
        ls = pp.get("lineSpacing", "")
        lines.append(f"| {pid} | {align} | {left} | {intent} | {prev} | {nxt} | {ls}% |")
    return "\n".join(lines)


def _border_fill_to_table(bfs):
    """borderFill 목록을 표 형식 문자열로 변환"""
    lines = []
    lines.append("| ID | 좌 | 우 | 상 | 하 | 채움색 |")
    lines.append("|----|----|----|----|----|--------|")
    for bf in bfs:
        bid = bf["id"]
        b = bf.get("borders", {})
        def fmt_side(s):
            info = b.get(s, {})
            t = info.get("type", "")
            w = info.get("width", "")
            c = info.get("color", "")
            return f"{t} {w} {c}" if t != "NONE" else "NONE"
        left = fmt_side("leftBorder")
        right = fmt_side("rightBorder")
        top = fmt_side("topBorder")
        bottom = fmt_side("bottomBorder")
        fill = bf.get("fillColor", "")
        lines.append(f"| {bid} | {left} | {right} | {top} | {bottom} | {fill or '-'} |")
    return "\n".join(lines)


def _color_usage_section(char_prs, border_fills):
    """글자색/채움색/선색을 용도별로 요약."""
    text_colors = Counter(cp.get("textColor") for cp in char_prs if cp.get("textColor"))
    fill_colors = Counter(bf.get("fillColor") for bf in border_fills if bf.get("fillColor"))
    border_colors = Counter()
    for bf in border_fills:
        for side in bf.get("borders", {}).values():
            color = side.get("color")
            btype = side.get("type")
            if color and color.lower() != "none" and btype and btype != "NONE":
                border_colors[color] += 1

    lines = []
    lines.append("| 구분 | 색상 | 사용 수 |")
    lines.append("|------|------|--------|")
    if not (text_colors or fill_colors or border_colors):
        lines.append("| 색상 정보 | 감지 안 됨 | 0 |")
        return "\n".join(lines)

    for color, count in sorted(text_colors.items()):
        lines.append(f"| 글자색 | {color} | {count} |")
    for color, count in sorted(fill_colors.items()):
        lines.append(f"| 채움색 | {color} | {count} |")
    for color, count in sorted(border_colors.items()):
        lines.append(f"| 선색 | {color} | {count} |")
    return "\n".join(lines)


def _table_patterns_to_table(table_patterns):
    lines = []
    lines.append("| 번호 | 역할 | 행×열 | 표 너비 | 1행 셀 너비 | 1행 텍스트 | 셀 borderFill |")
    lines.append("|------|------|------|---------|-------------|------------|---------------|")
    if not table_patterns:
        lines.append("| - | 감지 안 됨 | - | - | - | - | - |")
        return "\n".join(lines)

    for p in table_patterns:
        dims = f"{p['rowCnt']}×{p['colCnt']}"
        widths = " / ".join(str(w) for w in p.get("cellWidths", []))
        texts = " / ".join(p.get("firstRowTexts", []))
        borders = " / ".join(p.get("cellBorderFillIDs", []))
        lines.append(f"| {p['index']} | {p['role']} | {dims} | {p.get('tableWidth', '')} | {widths} | {texts} | {borders} |")
    return "\n".join(lines)


def _converter_style_json(table_patterns):
    style = {}
    sec_tables = [p for p in table_patterns if p.get("role") == "section_heading_table" and len(p.get("cellWidths", [])) == 3]
    if sec_tables:
        first = sec_tables[0]
        style["section_heading_table"] = {
            "cell_widths": first["cellWidths"],
            "table_width": int(first["tableWidth"]) if str(first.get("tableWidth", "")).isdigit() else sum(first["cellWidths"]),
            "source_table_index": first["index"],
        }
    return style


def _first_style_for_text(para_blocks, predicate):
    """역할 매칭. 첫 매치된 paraPr/charPr를 잡고,
    같은 pp/cp 쌍 안에서 가장 흔한 leading_spaces 값을 함께 반환한다."""
    matched = None
    for pb in para_blocks:
        text = pb.get("text", "")
        if text and predicate(text):
            matched = pb
            break
    if matched is None:
        return None

    pp_id, cp_id = matched["pp"], matched["cp"]
    same_style_spaces = Counter()
    for pb in para_blocks:
        if pb["pp"] != pp_id or pb["cp"] != cp_id:
            continue
        if not pb.get("text"):
            continue
        if not predicate(pb["text"]):
            continue
        same_style_spaces[pb.get("leadingSpaces", 0)] += 1

    leading = matched.get("leadingSpaces", 0)
    if same_style_spaces:
        leading = same_style_spaces.most_common(1)[0][0]

    return {
        "pp": pp_id,
        "cp": cp_id,
        "sample": matched["text"][:80],
        "leading_spaces": leading,
    }


def _role_style_json(result):
    """Extract role-oriented style IDs for converter ingestion."""
    para_blocks = result.get("para_blocks", [])
    roles = {}

    matchers = {
        "front_cover": lambda t: t.replace(" ", "") == "의결",
        "agency": lambda t: "국 민 권 익 위 원 회" in t,
        "decision_word": lambda t: t.strip() == "의   결",
        "front_label": lambda t: t.startswith("의안번호"),
        "front_target": lambda t: t.startswith("대상기관"),
        "front_heading": lambda t: t.strip() in {"주   문", "이   유"},
        "front_body": lambda t: "부패방지 및 국민권익위원회의 설치와 운영에 관한 법률" in t,
        "front_reason": lambda t: t.startswith("별지와 같다"),
        "front_close": lambda t: t.startswith("이에 주문과 같이 의결한다"),
        "member_chair": lambda t: "위 원 장" in t or "위원장" in t,
        "member": lambda t: t.strip().startswith("위   원") or t.strip().startswith("위  원"),
        "toc": lambda t: "Ⅰ." in t and "Ⅱ." in t and len(t) > 20,
        "section_heading": lambda t: bool(re.match(r"^[ⅠⅡⅢⅣⅤⅥⅦⅧ][.\s]", t)) and len(t) <= 40,
        "h2": lambda t: t.startswith("□"),
        "body": lambda t: t.startswith("○"),
        "body_sub": lambda t: t.startswith("- "),
        "note": lambda t: t.startswith("※"),
        "attach": lambda t: t.startswith("붙임"),
    }
    def _to_entry(item):
        return {
            "pp": item["pp"],
            "cp": item["cp"],
            "sample": item["sample"],
            "leading_spaces": item.get("leading_spaces", 0),
        }

    for role, matcher in matchers.items():
        item = _first_style_for_text(para_blocks, matcher)
        if item:
            roles[role] = _to_entry(item)

    if "section_heading" not in roles:
        item = _first_style_for_text(para_blocks, lambda t: t.startswith("Ⅰ") and len(t) <= 40)
        if item:
            roles["section_heading"] = _to_entry(item)
    if "l3_heading" not in roles:
        item = _first_style_for_text(para_blocks, lambda t: bool(re.match(r"^[가나다라마바사아]\.", t)))
        if item:
            roles["l3_heading"] = _to_entry(item)
    elif "h2" in roles:
        roles["l3_heading"] = dict(roles["h2"])

    # Conservative fallbacks for roles that are often absent in a sample.
    if "front_date" not in roles:
        item = _first_style_for_text(para_blocks, lambda t: bool(re.match(r"^\d{4}년", t)))
        if item:
            roles["front_date"] = _to_entry(item)
    for alias, source in [("spacer", "body"), ("table_title", "note")]:
        if alias not in roles and source in roles:
            roles[alias] = {
                "pp": roles[source]["pp"],
                "cp": roles[source]["cp"],
                "sample": f"fallback:{source}",
                "leading_spaces": 0,
            }

    converter_style = _converter_style_json(result.get("table_patterns", []))
    converter_style["role_styles"] = roles
    converter_style["preset"] = "reference_decision"
    return {"style": converter_style}


def _style_groups_to_section(style_groups, para_prs, char_prs):
    """스타일 그룹 → 패턴 정의 섹션 생성"""
    if not style_groups:
        return "(분석할 문단이 없습니다)"

    cp_map = {cp["id"]: cp for cp in char_prs}
    pp_map = {pp["id"]: pp for pp in para_prs}

    lines = []
    for i, g in enumerate(style_groups):
        lines.append(f"### 스타일 #{i+1}: pp={g['pp']}, cp={g['cp']} (문단 {g['count']}개)")
        lines.append(f"```패턴")

        # 문단 수/비율
        lines.append(f"사용 빈도: {g['count']}개 문단")

        # pp 정보
        pp = pp_map.get(g["pp"])
        if pp:
            align = pp.get("align", "")
            m = pp.get("margin", {})
            ls = pp.get("lineSpacing", "")
            lines.append(f"문단 스타일(paraPr {g['pp']}):")
            lines.append(f"  └─ 정렬: {align}")
            if m.get("left"): lines.append(f"  └─ 왼쪽여백: {m['left']} HWPUNIT")
            if m.get("intent"): lines.append(f"  └─ 들여쓰기: {m['intent']} HWPUNIT")
            if m.get("prev"): lines.append(f"  └─ 문단 앞: {m['prev']} HWPUNIT")
            if m.get("next"): lines.append(f"  └─ 문단 뒤: {m['next']} HWPUNIT")
            if ls: lines.append(f"  └─ 줄 간격: {ls}%")

        # cp 정보
        cp = cp_map.get(g["cp"])
        if cp:
            fn = cp.get("fontNames", {})
            face = fn.get("hangul", fn.get("latin", "알 수 없음"))
            h = str(int(cp["height"]) // 100) + "pt" if cp["height"] and cp["height"].isdigit() else cp.get("height", "")
            bold = "굵게" if cp["bold"] else "보통"
            color = cp.get("textColor", "")
            lines.append(f"글자 스타일(charPr {g['cp']}):")
            lines.append(f"  └─ 폰트: {face}")
            lines.append(f"  └─ 크기: {h}")
            lines.append(f"  └─ 굵기: {bold}")
            if color: lines.append(f"  └─ 색상: {color}")

        # 샘플 텍스트
        if g["samples"]:
            lines.append(f"텍스트 샘플:")
            for s in g["samples"]:
                lines.append(f"  → {s}")

        # 표 포함 여부
        if g["hasTable"]:
            lines.append(f"  ⚠ 표 포함 문단")

        lines.append("```\n")

    return "\n".join(lines)


def _font_table(fonts):
    """폰트 목록 표"""
    lines = ["| ID | 폰트명 | 언어 |", "|----|--------|------|"]
    for f in fonts:
        lines.append(f"| {f['id']} | {f['face']} | {f['lang']} |")
    return "\n".join(lines)


def _detect_section_patterns(style_groups, para_blocks):
    """문단 텍스트 패턴으로 섹션 구조 추론"""
    patterns = {
        "has_meta": False,
        "has_title_table": False,
        "has_sec_tables": False,
        "has_bullet_h2": False,
        "has_bullet_l1": False,
        "has_bullet_l2": False,
        "has_note": False,
        "has_conclusion": False,
        "has_attachment": False,
    }

    for pb in para_blocks:
        t = pb["text"]
        if "|" in t and ("서면보고" in t or "기안" in t):
            patterns["has_meta"] = True
        if pb["hasTable"] and pb["len"] > 0:
            patterns["has_title_table"] = True
        if t.startswith("□"):
            patterns["has_bullet_h2"] = True
        if t.startswith("○"):
            patterns["has_bullet_l1"] = True
        if t.startswith("- "):
            patterns["has_bullet_l2"] = True
        if t.startswith("※"):
            patterns["has_note"] = True
        if t.startswith("⇒"):
            patterns["has_conclusion"] = True
        if t.startswith("붙임"):
            patterns["has_attachment"] = True

    return patterns


def _identify_font_usage_patterns(style_groups, char_prs):
    """폰트 사용 패턴 식별"""
    usage = {}
    for g in style_groups:
        for cp in char_prs:
            if cp["id"] == g["cp"]:
                fn = cp.get("fontNames", {})
                face = fn.get("hangul", fn.get("latin", ""))
                if not face:
                    fr = cp.get("fontRef", {})
                    face = fr.get("hangul", fr.get("latin", ""))
                h_raw = cp.get("height", "")
                h = str(int(h_raw) // 100) + "pt" if h_raw and h_raw.isdigit() else h_raw
                sample_text = g["samples"][0] if g["samples"] else ""
                if face not in usage:
                    usage[face] = {"samples": [], "sizes": set(), "count": 0}
                usage[face]["count"] += g["count"]
                if sample_text:
                    usage[face]["samples"].append(sample_text[:40])
                if h:
                    usage[face]["sizes"].add(h)
    return usage


def _guess_style_names(style_groups, para_blocks, patterns):
    """스타일 그룹에 의미 있는 이름 추정"""
    name_map = {}

    # para_blocks를 pp/cp별로 분류하고 텍스트 패턴으로 이름 추정
    for g in style_groups:
        key = f"pp{g['pp']}_cp{g['cp']}"
        # 해당 스타일을 사용하는 문단들
        matching = [pb for pb in para_blocks if pb["pp"] == g["pp"] and pb["cp"] == g["cp"]]
        texts = [pb["text"] for pb in matching if pb["text"]]

        if not texts:
            name_map[key] = "spacer"
            continue

        # 첫 텍스트로 판별
        first = texts[0]

        if any("|" in t and ("서면보고" in t or "기안" in t) for t in texts):
            name_map[key] = "meta"
        elif any(t.startswith("□") for t in texts):
            name_map[key] = "h2"
        elif any(t.startswith("⇒") for t in texts):
            name_map[key] = "conclusion"
        elif any(t.startswith("※") for t in texts):
            name_map[key] = "note"
        elif any(t.startswith("붙임") for t in texts):
            name_map[key] = "attach"
        elif any(t.startswith("○") for t in texts):
            name_map[key] = "body"
        elif any(t.startswith("- ") for t in texts):
            name_map[key] = "body_sub"
        elif re.match(r'^[가나다라마바사아]\.', first) or re.match(r'^[가-힇]\.', first):
            name_map[key] = "l3_heading"
        elif g["hasTable"] and matching and any(pb["hasTable"] for pb in matching):
            if g["count"] == 1:
                name_map[key] = "table_wrapper"
            else:
                name_map[key] = "table_data"
        elif g["count"] == 1 and not texts[0]:
            name_map[key] = "spacer"
        else:
            name_map[key] = "body_general"

    return name_map


def generate_style_md(result, output_path=None):
    """분석 결과를 govern_style_patter_skill.md 형식의 마크다운으로 생성"""
    doc_type = result["doc_type"]
    file_name = result["file"]
    char_prs = result["char_prs"]
    para_prs = result["para_prs"]
    border_fills = result["border_fills"]
    fonts = result["fonts"]
    style_groups = result["style_groups"]
    para_blocks = result["para_blocks"]
    table_patterns = result.get("table_patterns", [])
    total_paras = result["total_paras"]
    table_count = result["table_count"]

    patterns = _detect_section_patterns(style_groups, para_blocks)
    style_names = _guess_style_names(style_groups, para_blocks, patterns)
    font_usage = _identify_font_usage_patterns(style_groups, char_prs)

    md = []

    # ── 헤더 ──
    md.append(f"# HWPX 문서 스타일 패턴 분석 보고서")
    md.append(f"")
    md.append(f"**분석 대상**: `{file_name}`")
    md.append(f"**문서 유형**: {doc_type}")
    md.append(f"**총 문단 수**: {total_paras}개")
    md.append(f"**표 개수**: {table_count}개")
    md.append(f"**스타일 패턴 종류**: {len(style_groups)}종")
    md.append(f"")

    # ── 1. 문서 구조 개요 ──
    md.append(f"## 1. 문서 구조 개요")
    md.append(f"")
    md.append(f"```")
    md.append(f"파일: {file_name}")
    md.append(f"문서 종류: {doc_type}")
    md.append(f"총 문단: {total_paras}개 (표 제외)")
    md.append(f"총 표: {table_count}개")
    md.append(f"charPr 범위: {result['summary'].get('charPr_range', '')}")
    md.append(f"paraPr 범위: {result['summary'].get('paraPr_range', '')}")
    md.append(f"등록 폰트: {result['summary'].get('font_count', 0)}개")
    md.append(f"borderFill: {result['summary'].get('borderFill_count', 0)}개")
    md.append(f"```")
    md.append(f"")

    # ── 2. 감지된 문서 패턴 ──
    md.append(f"## 2. 감지된 문서 패턴")
    md.append(f"")
    md.append(f"| 패턴 | 감지 여부 |")
    md.append(f"|------|----------|")
    md.append(f"| 메타 정보 줄 | {'✅' if patterns['has_meta'] else '❌'} |")
    md.append(f"| 제목 표 | {'✅' if patterns['has_title_table'] else '❌'} |")
    md.append(f"| □ 중제목 | {'✅' if patterns['has_bullet_h2'] else '❌'} |")
    md.append(f"| ○ 본문 | {'✅' if patterns['has_bullet_l1'] else '❌'} |")
    md.append(f"| - 세부본문 | {'✅' if patterns['has_bullet_l2'] else '❌'} |")
    md.append(f"| ※ 주석 | {'✅' if patterns['has_note'] else '❌'} |")
    md.append(f"| ⇒ 결론 | {'✅' if patterns['has_conclusion'] else '❌'} |")
    md.append(f"| 붙임 | {'✅' if patterns['has_attachment'] else '❌'} |")
    md.append(f"")

    # ── 3. 폰트 사용 패턴 ──
    md.append(f"## 3. 폰트 사용 패턴")
    md.append(f"")
    md.append(f"### 등록된 폰트 목록")
    md.append(f"")
    md.append(_font_table(fonts))
    md.append(f"")
    md.append(f"    ### 폰트 사용 빈도")
    md.append(f"")
    md.append(f"| 폰트명 | 사용 문단 수 | 스타일 패턴 | 샘플 텍스트 |")
    md.append(f"|--------|-------------|-------------|-------------|")
    for face, info in sorted(font_usage.items(), key=lambda x: -x[1]["count"]):
        samples = " / ".join(info["samples"][:2])
        sizes = ", ".join(sorted(info["sizes"])) if info["sizes"] else ""
        md.append(f"| {face} | {info['count']}개 | {sizes} | {samples} |")
    md.append(f"")

    # ── 4. charPr (글자 스타일) 정의 ──
    md.append(f"## 4. 글자 스타일 (charPr)")
    md.append(f"")
    md.append(_char_pr_to_table(char_prs))
    md.append(f"")

    # ── 5. paraPr (문단 스타일) 정의 ──
    md.append(f"## 5. 문단 스타일 (paraPr)")
    md.append(f"")
    md.append(_para_pr_to_table(para_prs))
    md.append(f"")

    # ── 6. borderFill (테두리/채움) 정의 ──
    if border_fills:
        md.append(f"## 6. 테두리/채움 (borderFill)")
        md.append(f"")
        md.append(_border_fill_to_table(border_fills))
        md.append(f"")

    # ── 6-1. 색상 패턴 요약 ──
    md.append(f"## 6-1. 색상 패턴 요약")
    md.append(f"")
    md.append(_color_usage_section(char_prs, border_fills))
    md.append(f"")

    # ── 6-2. 표 구조 패턴 ──
    md.append(f"## 6-2. 표 구조 패턴")
    md.append(f"")
    md.append(_table_patterns_to_table(table_patterns))
    md.append(f"")

    converter_style = _role_style_json(result)
    if converter_style.get("style"):
        md.append(f"### 컨버터 전달용 스타일 JSON")
        md.append(f"")
        md.append("```json")
        md.append(json.dumps(converter_style, ensure_ascii=False, indent=2))
        md.append("```")
        md.append(f"")

    # ── 7. 스타일 패턴별 상세 분석 ──
    md.append(f"## 7. 스타일 패턴별 상세 분석")
    md.append(f"")
    md.append(f"문단 {total_paras}개를 pp(paraPr ID) + cp(charPr ID) 조합으로 그룹핑했습니다.")
    md.append(f"")
    md.append(_style_groups_to_section(style_groups, para_prs, char_prs))

    # ── 8. 추정된 스타일 이름 매핑 ──
    md.append(f"## 8. 추정된 스타일 이름 매핑")
    md.append(f"")
    md.append(f"텍스트 패턴 기반으로 각 pp_cp 조합에 의미 있는 이름을 추정했습니다.")
    md.append(f"")
    md.append(f"| pp_cp 키 | 추정 이름 | 문단 수 |")
    md.append(f"|----------|----------|---------|")
    for g in style_groups:
        key = f"pp{g['pp']}_cp{g['cp']}"
        name = style_names.get(key, "unknown")
        md.append(f"| {key} | {name} | {g['count']}개 |")
    md.append(f"")

    # ── 9. 문서 구조 패턴 요약 ──
    md.append(f"## 9. 문서 구조 패턴 요약")
    md.append(f"")
    md.append("```")
    if doc_type == "서면보고":
        md.append(f"문서 유형: 서면보고")
        md.append(f"메타 정보: {'있음' if patterns['has_meta'] else '없음'} | 형식: 문서종류 | 날짜 | 부서 작성자")
        md.append(f"제목: {'1×1 표' if patterns['has_title_table'] else '일반 문단'}")
        md.append(f"대제목: {'1×3 표 (번호|간격|제목)' if table_count >= 2 else '일반 문단'}")
        md.append(f"중제목: {'□ (BULLET_H2)' if patterns['has_bullet_h2'] else '감지 안 됨'}")
        md.append(f"본문: {'○ (BULLET_L1)' if patterns['has_bullet_l1'] else '감지 안 됨'}")
        md.append(f"세부본문: {'- (BULLET_L2)' if patterns['has_bullet_l2'] else '감지 안 됨'}")
        md.append(f"주석: {'※' if patterns['has_note'] else '없음'}")
        md.append(f"결론: {'⇒' if patterns['has_conclusion'] else '없음'}")
        md.append(f"붙임: {'있음' if patterns['has_attachment'] else '없음'}")
    elif doc_type == "보도자료":
        md.append(f"문서 유형: 보도자료")
        md.append(f"헤더 표: 2×2 (보도자료 + 보도시점)")
        md.append(f"대제목: 별도 문단")
        md.append(f"리드문: {'있음' if patterns['has_bullet_l1'] else '분석 필요'}")
        md.append(f"본문: □ → ○ → - 계층")
    else:
        md.append(f"문서 유형: {doc_type} (표준 패턴과 일치하지 않음)")
        md.append(f"패턴 분석 필요")
    md.append("```")
    md.append(f"")

    # ── 10. charPr/paraPr ID 매핑 관계 ──
    style_ids = {}
    for g in style_groups:
        key = f"pp{g['pp']}_cp{g['cp']}"
        name = style_names.get(key, "unknown")
        if name not in style_ids:
            style_ids[name] = []
        if {"pp": g["pp"], "cp": g["cp"]} not in style_ids[name]:
            style_ids[name].append({"pp": g["pp"], "cp": g["cp"]})

    md.append(f"## 10. charPr · paraPr ID 매핑 관계")
    md.append(f"")
    md.append(f"| 추정 이름 | paraPr ID | charPr ID |")
    md.append(f"|-----------|-----------|-----------|")
    for name, ids in sorted(style_ids.items()):
        pp_ids_list = sorted(set(x["pp"] for x in ids))
        cp_ids_list = sorted(set(x["cp"] for x in ids))
        md.append(f"| {name} | {', '.join(pp_ids_list)} | {', '.join(cp_ids_list)} |")
    md.append(f"")

    # ── 11. 문서 스타일 일관성 검증 ──
    md.append(f"## 11. 문서 스타일 일관성 검증")
    md.append(f"")
    md.append(f"| 검증 항목 | 결과 |")
    md.append(f"|-----------|------|")

    # 폰트 일관성
    font_names = set(f["face"] for f in fonts if f["face"])
    if len(font_names) <= 4:
        md.append(f"| 사용 폰트 수: {len(font_names)}개 | ✅ 적정 |")
    else:
        md.append(f"| 사용 폰트 수: {len(font_names)}개 | ⚠ 과다 ({len(font_names)}개) |")

    # 들여쓰기 일관성
    left_margins = set()
    for pp in para_prs:
        m = pp.get("margin", {})
        if m.get("left"):
            left_margins.add(int(m["left"]))
    indent_steps = [1400, 2800, 4200]
    unexpected = [str(x) for x in left_margins if x not in indent_steps and x != 0]
    if unexpected:
        md.append(f"| 들여쓰기 값: {', '.join(unexpected)} | ⚠ 비표준 간격 |")
    else:
        md.append(f"| 들여쓰기 값: {', '.join(str(x) for x in sorted(left_margins) if x)} | ✅ 표준 간격 준수 |")

    # 빈도 분석
    if style_groups:
        dominant = style_groups[0]
        ratio = dominant["count"] / total_paras * 100 if total_paras > 0 else 0
        md.append(f"| 주 스타일(pp={dominant['pp']},cp={dominant['cp']}): {dominant['count']}개 ({ratio:.0f}%) | {'✅' if ratio < 70 else '⚠ 편중'} |")

    md.append(f"")

    # ── 12. 원본 header.xml raw charPr/paraPr 정보 ──
    md.append(f"## 12. 분석 메타 정보")
    md.append(f"")
    md.append(f"- 분석 도구: `analyze_hwpx_style.py`")
    md.append(f"- 분석 대상: `{file_name}`")
    md.append(f"- 총 바이트: {os.path.getsize(output_path) if output_path and os.path.exists(output_path) else 'N/A'}")

    md_content = "\n".join(md)

    if output_path:
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(md_content)
        json_output = os.path.splitext(output_path)[0] + ".json"
        with open(json_output, "w", encoding="utf-8") as f:
            json.dump(_role_style_json(result), f, ensure_ascii=False, indent=2)
        print(f"✅ 스타일 분석 완료: {output_path}")
    return md_content


def main():
    import argparse
    ap = argparse.ArgumentParser(description="HWPX 스타일 패턴 분석기")
    ap.add_argument("hwpx", help="분석할 HWPX 파일")
    ap.add_argument("output", nargs="?", default="", help="출력 _style.md 경로 (기본: <hwpx>_style.md)")
    ap.add_argument("--extract-logo", default="",
                    help="로고 PNG 추출 경로. 비워두면 후보만 보고하고 추출은 생략 (사용자 승인 후 별도 실행 권장)")
    ap.add_argument("--logo-source", default="",
                    help="추출할 BinData 이미지 경로 명시 (예: BinData/image1.png). 비워두면 자동 1순위 후보 사용")
    ap.add_argument("--report-logo-only", action="store_true",
                    help="로고 후보만 출력하고 즉시 종료 (사용자 질문 단계용)")
    args = ap.parse_args()

    hwpx_path = args.hwpx
    if not os.path.exists(hwpx_path):
        print(f"오류: 파일을 찾을 수 없습니다: {hwpx_path}", file=sys.stderr)
        sys.exit(1)

    # ─── 로고 후보 보고 (사용자 질문 전 단계) ───
    if args.report_logo_only:
        candidates = detect_logo_candidates(hwpx_path)
        print(f"🖼  샘플 HWPX 로고 후보 ({os.path.basename(hwpx_path)})")
        print(format_logo_candidates_report(candidates))
        sys.exit(0)

    # ─── 로고 추출 (사용자 승인 후 호출) ───
    if args.extract_logo:
        candidates = detect_logo_candidates(hwpx_path)
        target = args.logo_source or candidates.get("logo_top_candidate")
        if not target:
            print("⚠ 로고 후보를 식별하지 못함 — BinData에 추출 가능한 이미지가 없음", file=sys.stderr)
            sys.exit(1)
        out = extract_logo(hwpx_path, target, args.extract_logo)
        print(f"🖼  로고 추출 완료: {target} → {out}")
        sys.exit(0)

    output_path = args.output
    if not output_path:
        base = os.path.splitext(os.path.basename(hwpx_path))[0]
        output_path = os.path.join(os.path.dirname(hwpx_path), f"{base}_style.md")

    print(f"🔍 HWPX 스타일 분석 중: {hwpx_path}")
    result = analyze_hwpx(hwpx_path)
    generate_style_md(result, output_path)
    print(f"   문서 유형: {result['doc_type']}")
    print(f"   문단: {result['total_paras']}개, 표: {result['table_count']}개, 스타일 패턴: {len(result['style_groups'])}종")

    # 그래퍼 SKILL 파일 갱신
    grapher_dir = _resolve_grapher_skill_dir(__file__)
    if grapher_dir:
        sample_name = os.path.basename(hwpx_path)
        font_id_to_name = _build_font_map(result["fonts"])
        try:
            table_summary = extract_table_decoration_summary(hwpx_path)
            msg = update_grapher_table_skill(
                sample_name, table_summary, font_id_to_name,
                os.path.join(grapher_dir, "table_SKILL.md"),
            )
            print(f"   {msg}")
        except Exception as e:
            print(f"   ⚠ table_SKILL.md 갱신 실패: {e}")

        try:
            chart_count = _count_charts_in_sample(hwpx_path)
            msg = update_grapher_chart_skill(
                sample_name, chart_count,
                os.path.join(grapher_dir, "chart_SKILL.md"),
            )
            print(f"   {msg} (차트 {chart_count}개)")
        except Exception as e:
            print(f"   ⚠ chart_SKILL.md 갱신 실패: {e}")
    else:
        print("   ℹ 그래퍼 폴더 미발견 — table/chart SKILL 갱신 생략")


if __name__ == "__main__":
    main()
