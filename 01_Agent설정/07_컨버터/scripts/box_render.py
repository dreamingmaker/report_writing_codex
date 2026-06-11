"""
법령박스 / 사례박스 렌더러 (컨버터 보조 모듈)
=============================================
작성자 JSON 의 `sections[].boxes[]` 항목을 실제 HWPX 박스(부유 표)로 생성한다.

설계(플랜 승인):
  - 박스 골격은 `box_templates.json`(스타일러 추출본) 우선, 없으면 `box_templates_default.json`(빌트인).
  - 박스 프레임(borderFill: 외곽 실선 + 내부 점선)과 정렬(paraPr)은 예약 ID(9000+)로 1회 주입
    (기존 `_dynamic_role_patches` 누적기 + `_apply_style_header_patch` 플러시 재사용).
  - 셀 글자(charPr)는 주입하지 않고 **본문 role(body/h2)** 로 채워 보고서 글꼴과 일관.
  - `{{TITLE}}` → `< 제목 >`, `{{BODY}}` → 본문 줄별 단락으로 확장.
  - 템플릿이 없으면 ※ 단락으로 degrade(파이프라인 중단 금지).

블록 계약(작성자):
  sections[].boxes[] = [{ "type": "law"|"case", "title": str, "body": str(\n 다중행),
                          "source": str(법령박스 권장: 법령명·조) }]

generate_hwpx.py 에서:
  import box_render
  box_render.render_box(root, box, doc, role_charpr=_role_charpr, role_parapr=_role_parapr,
                        report_dir=doc.get("_report_dir"))
"""

import base64
import copy
import json
import os
import sys
import xml.etree.ElementTree as ET

HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"
HH = "http://www.hancom.co.kr/hwpml/2011/head"
HS = "http://www.hancom.co.kr/hwpml/2011/section"
HC = "http://www.hancom.co.kr/hwpml/2011/core"
for _pfx, _uri in [("hp", HP), ("hh", HH), ("hs", HS), ("hc", HC)]:
    ET.register_namespace(_pfx, _uri)

TITLE_MARK = "{{TITLE}}"
BODY_MARK = "{{BODY}}"

_TYPE_ALIAS = {
    "law": "law", "법령": "law", "law_box": "law", "legal": "law", "법령박스": "law",
    "case": "case", "사례": "case", "case_box": "case", "example": "case", "사례박스": "case",
}
_DEFAULT_TITLE = {"law": "관련 법령", "case": ""}

_TPL_CACHE = {}


def _script_dir():
    return os.path.dirname(os.path.abspath(__file__))


def load_box_templates(report_dir=None):
    """box_templates 로드: report 추출본 우선, 없으면 빌트인 기본값. (캐시)"""
    candidates = []
    if report_dir:
        candidates.append(os.path.join(report_dir, "02_agent_notes", "box_templates.json"))
    candidates.append(os.path.join(_script_dir(), "box_templates_default.json"))
    for path in candidates:
        if path and os.path.exists(path):
            if path in _TPL_CACHE:
                return _TPL_CACHE[path]
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                _TPL_CACHE[path] = data
                return data
            except (OSError, ValueError) as exc:
                print(f"[box][warn] 템플릿 로드 실패 {path}: {exc}", file=sys.stderr)
    return None


def _iter_box_objs(node):
    """doc/section 트리에서 모든 box_obj 를 재귀 수집 (boxes[] + 단수 box)."""
    if not isinstance(node, dict):
        return
    for b in node.get("boxes") or []:
        if isinstance(b, dict):
            yield b
    if isinstance(node.get("box"), dict):
        yield node["box"]
    for key in ("sections", "subsections"):
        for child in node.get(key) or []:
            yield from _iter_box_objs(child)


def _box_type(box_obj):
    return _TYPE_ALIAS.get(str(box_obj.get("type", "case")).strip().lower(), "case")


def inject_box_frames(template_files, doc, report_dir=None):
    """**_apply_style_header_patch 직후에 호출.**
    문서에서 쓰이는 박스 타입의 프레임 정의(borderFill/paraPr)를 header.xml '끝에' 추가하고,
    각 정의가 안착한 **목록 순번**을 doc["_box_ord"]에 기록한다.

    LibreOffice/한컴은 borderFillIDRef·paraPrIDRef 를 id 값이 아니라 **목록상 순번(1-based)** 으로
    해석하므로, 박스 tbl 은 고정 ID 가 아니라 이 순번을 참조해야 테두리가 렌더된다.
    template_files 는 {파일경로: base64} dict (컨버터 내부 표현). 반환: 갱신된 dict."""
    if not template_files or not isinstance(doc, dict):
        return template_files
    used = []
    for b in _iter_box_objs(doc):
        bt = _box_type(b)
        if bt not in used:
            used.append(bt)
    if not used:
        return template_files
    tpl = load_box_templates(report_dir if report_dir is not None else doc.get("_report_dir"))
    if not tpl:
        return template_files
    header_b64 = template_files.get("Contents/header.xml")
    if not header_b64:
        return template_files
    try:
        root = ET.fromstring(base64.b64decode(header_b64).decode("utf-8"))
    except (ValueError, ET.ParseError):
        return template_files
    bf_box = root.find(f".//{{{HH}}}borderFills")
    pp_box = root.find(f".//{{{HH}}}paraProperties")
    if bf_box is None or pp_box is None:
        return template_files

    ord_map = doc.setdefault("_box_ord", {})
    changed = False
    for bt in used:
        if bt in ord_map:
            continue
        spec = (tpl.get("boxes") or {}).get(bt)
        if not spec:
            continue
        bord, pord = {}, {}
        for i, dxml in enumerate(spec.get("border_defs", [])):
            try:
                el = ET.fromstring(dxml)
            except ET.ParseError:
                continue
            bf_box.append(el)
            ordinal = len(list(bf_box))           # 1-based 순번 = 참조값
            el.set("id", str(ordinal))
            bord[i] = ordinal
            changed = True
        for i, dxml in enumerate(spec.get("para_defs", [])):
            for j, o in bord.items():
                dxml = dxml.replace(f"@@BF{j}@@", str(o))
            try:
                el = ET.fromstring(dxml)
            except ET.ParseError:
                continue
            pp_box.append(el)
            ordinal = len(list(pp_box))
            el.set("id", str(ordinal))
            pord[i] = ordinal
            changed = True
        ord_map[bt] = {"bf": bord, "pp": pord}

    if not changed:
        return template_files
    bf_box.set("itemCnt", str(len(list(bf_box))))
    pp_box.set("itemCnt", str(len(list(pp_box))))
    patched = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    out = dict(template_files)
    out["Contents/header.xml"] = base64.b64encode(patched).decode("ascii")
    print(f"[box] 프레임 정의 주입: 타입={used} 순번맵={ord_map}", file=sys.stderr)
    return out


def _runs_text(p):
    return "".join(t.text or "" for t in p.findall(f".//{{{HP}}}t"))


def _set_run(p, text, cp):
    """단락 p 를 단일 텍스트로 설정 (첫 run=text/charPr=cp, 나머지 비움, 레이아웃 캐시 제거)."""
    runs = p.findall(f"{{{HP}}}run")
    if not runs:
        runs = [ET.SubElement(p, f"{{{HP}}}run")]
    runs[0].set("charPrIDRef", str(cp))
    ts = runs[0].findall(f"{{{HP}}}t")
    if ts:
        ts[0].text = text
        for extra in ts[1:]:
            extra.text = ""
    else:
        ET.SubElement(runs[0], f"{{{HP}}}t").text = text
    for run in runs[1:]:
        run.set("charPrIDRef", str(cp))
        for t in run.findall(f"{{{HP}}}t"):
            t.text = ""
    # 레이아웃 캐시(linesegarray)는 유지 — 일부 렌더러(LibreOffice)가 부유 표 셀
    # 높이/테두리 계산에 사용하므로 제거하면 프레임이 사라질 수 있음. 한컴/LO 가 열 때 재계산함.


def _fill_template(tbl, spec, btype, title, body_lines, title_cp, body_cp):
    """파싱된 tbl 의 {{TITLE}}/{{BODY}} 슬롯을 실제 내용으로 채움."""
    has_title_slot = bool(spec.get("has_title"))
    # case 처럼 제목 슬롯이 없는데 title 이 주어지면 본문 맨 앞에 `< 제목 >` 줄 추가
    lines = list(body_lines)
    if (not has_title_slot) and title:
        lines = [f"< {title} >"] + lines
    if not lines:
        lines = [""]

    for sub in tbl.iter(f"{{{HP}}}subList"):
        for p in list(sub.findall(f"{{{HP}}}p")):
            ptxt = _runs_text(p)
            if TITLE_MARK in ptxt:
                label = title if title else _DEFAULT_TITLE.get(btype, "")
                _set_run(p, f"< {label} >", title_cp)
            elif BODY_MARK in ptxt:
                idx = list(sub).index(p)
                new_ps = []
                for ln in lines:
                    np = copy.deepcopy(p)
                    _set_run(np, ln, body_cp)
                    new_ps.append(np)
                sub.remove(p)
                for off, np in enumerate(new_ps):
                    sub.insert(idx + off, np)
            else:
                # 프레임용 빈 단락: dangling charPr 방지 → 기본(0)
                for run in p.findall(f"{{{HP}}}run"):
                    run.set("charPrIDRef", "0")
    return len(lines)


# 본문 1줄당 높이(HWPUNIT). 실제 렌더 줄높이(~15pt·160% 행간)보다 넉넉히 잡아 클리핑(내용 손실) 방지.
_PER_LINE_H = 2600


def _fit_box_height(tbl, n_body_lines, btype):
    """짧은 내용에서 박스가 과도하게 길어지지 않도록 본문 셀·표 높이를 줄 수에 맞춰 보정.
    클리핑이 빈 여백보다 나쁘므로 줄당 높이를 넉넉히 잡는다."""
    body_h = max(2600, int(n_body_lines) * _PER_LINE_H)
    cells = tbl.findall(f".//{{{HP}}}tc")
    if cells:
        body_cell = max(cells, key=lambda tc: sum(
            1 for p in tc.iter(f"{{{HP}}}p") if _runs_text(p).strip()))
        cz = body_cell.find(f"{{{HP}}}cellSz")
        if cz is not None:
            cz.set("height", str(body_h))
    sz = tbl.find(f"{{{HP}}}sz")
    if sz is not None:
        extra = 4000 if btype == "law" else 1200  # 제목행 + 상하 여백
        sz.set("height", str(body_h + extra))


def _degrade(parent_root, box_obj, btype, title, body_lines, body_cp, body_pp):
    """템플릿 부재 시 ※ 단락으로 안전 degrade (파이프라인 중단 금지)."""
    print(f"[box][warn] '{btype}' 박스 템플릿 없음 → ※ 단락으로 degrade", file=sys.stderr)
    label = title or _DEFAULT_TITLE.get(btype, "")
    head = f"※ < {label} >" if label else "※"
    for text in [head] + [f"  {ln}" for ln in body_lines]:
        p = ET.SubElement(parent_root, f"{{{HP}}}p")
        p.set("paraPrIDRef", str(body_pp))
        p.set("styleIDRef", "0")
        run = ET.SubElement(p, f"{{{HP}}}run")
        run.set("charPrIDRef", str(body_cp))
        ET.SubElement(run, f"{{{HP}}}t").text = text


def render_box(parent_root, box_obj, doc, role_charpr=None, role_parapr=None, report_dir=None):
    """box_obj 를 부유 표 박스로 parent_root 에 추가."""
    if not isinstance(box_obj, dict):
        return
    btype = _box_type(box_obj)
    title = str(box_obj.get("title") or "").strip()
    body = box_obj.get("body") or box_obj.get("content") or box_obj.get("text") or ""
    body_lines = [ln.rstrip() for ln in str(body).split("\n")] or [""]

    def _cp(role, fb="0"):
        return role_charpr(doc, role, fb) if role_charpr else fb

    def _pp(role, fb="0"):
        return role_parapr(doc, role, fb) if role_parapr else fb

    title_cp = _cp("h2", "0")
    body_cp = _cp("body", "0")

    tpl = load_box_templates(report_dir)
    spec = (tpl or {}).get("boxes", {}).get(btype) if tpl else None
    ords = (doc.get("_box_ord") or {}).get(btype)
    if not spec or not spec.get("tbl_xml") or not ords:
        # 템플릿 부재 또는 inject_box_frames 미실행(순번 미기록) → ※ 단락 degrade
        _degrade(parent_root, box_obj, btype, title, body_lines, body_cp, _pp("body", "0"))
        return

    # 토큰(@@BF{i}@@ / @@PP{i}@@)을 inject_box_frames 가 기록한 실제 순번으로 치환
    tbl_xml = spec["tbl_xml"]
    for i, o in ords.get("bf", {}).items():
        tbl_xml = tbl_xml.replace(f"@@BF{i}@@", str(o))
    for i, o in ords.get("pp", {}).items():
        tbl_xml = tbl_xml.replace(f"@@PP{i}@@", str(o))
    try:
        tbl = ET.fromstring(tbl_xml)
    except ET.ParseError as exc:
        print(f"[box][warn] tbl_xml 파싱 실패({btype}): {exc} → degrade", file=sys.stderr)
        _degrade(parent_root, box_obj, btype, title, body_lines, body_cp, _pp("body", "0"))
        return

    # 부유(floating) → 인라인(treatAsChar=1, 오프셋 0)로 정규화.
    # 컨버터의 일반 표와 동일 구조여야 LibreOffice/한컴이 박스 테두리를 안정적으로 렌더함
    # (부유 표는 LibreOffice HWPX 필터에서 테두리 누락이 잦음).
    pos = tbl.find(f"{{{HP}}}pos")
    if pos is not None:
        pos.set("treatAsChar", "1")
        pos.set("vertOffset", "0")
        pos.set("horzOffset", "0")
        pos.set("vertRelTo", "PARA")
        pos.set("horzRelTo", "COLUMN")

    n_lines = _fill_template(tbl, spec, btype, title, body_lines, title_cp, body_cp)
    _fit_box_height(tbl, n_lines, btype)

    # 부유 표 앵커 단락
    anchor = ET.SubElement(parent_root, f"{{{HP}}}p")
    anchor.set("paraPrIDRef", "0")
    anchor.set("styleIDRef", "0")
    run = ET.SubElement(anchor, f"{{{HP}}}run")
    run.set("charPrIDRef", "0")
    run.append(tbl)
