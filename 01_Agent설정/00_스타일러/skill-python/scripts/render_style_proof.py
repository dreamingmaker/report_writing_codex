"""
스타일 검증 proof 렌더러 (스타일러 산출물 시각 확인용)
=====================================================
스타일러가 추출한 `*_style.json`(role_styles + header_patch)을 입력받아,
"컨버터가 실제로 찍을 스타일"을 HTML 한 장으로 미리보기한다.

핵심 설계 원칙 — 컨버터와 동일한 해석 경로:
  role_styles[<role>].cp/pp  →  template header.xml 의 charPr/paraPr 정의
  (+ header_patch[] 주입)     →  HWP 단위를 CSS 로 환산
이렇게 하면 HTML proof 가 "HWPX 변환 결과의 충실한 예고편"이 된다.

사용법:
  python render_style_proof.py --template-hwpx <sample.hwpx> \
      [--style-json <_style.json>] --out <proof.html>

  - --style-json 생략 시: analyze_hwpx_style 의 role 추론으로 자동 도출
    (원본 샘플 1개만으로 즉시 proof 를 뽑아볼 때 사용).
  - --style-json 지정 시: 스타일러가 이미 만든 추출 결과를 그대로 렌더 (실사용 경로).
    role→cp/pp 는 JSON 에서, cp/pp→시각속성은 template header.xml 에서 조회.

단위 메모: HWP 의 charPr height·paraPr margin/intent 는 모두 1/100 pt 기준.
  → 임의 HWP 값 / 100 = pt. lineSpacing 은 PERCENT(%) 값.

SoR 참조:
  - P-031: template-hwpx 는 `보고서서식/` 자산만 대상 (00_sources/ 금지).
  - P-007: 본 스크립트 호출 에이전트(스타일러)는 단순/형식 작업군.
"""

import argparse
import html
import json
import os
import sys
import xml.etree.ElementTree as ET

# 같은 폴더의 analyze_hwpx_style 파서·role 추론을 재사용한다.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_hwpx_style as az  # noqa: E402

HH = az.HH  # head 네임스페이스

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass


# ─────────────────────────────────────────────────────────────
# 단위 환산
# ─────────────────────────────────────────────────────────────
def hwp_to_pt(value, default=None):
    """1/100 pt 단위 HWP 값을 pt 실수로 환산. 빈 값이면 default."""
    try:
        return round(float(value) / 100.0, 1)
    except (TypeError, ValueError):
        return default


# ─────────────────────────────────────────────────────────────
# charPr / paraPr → CSS + 사람이 읽는 스펙
# ─────────────────────────────────────────────────────────────
_BROWSER_FALLBACK = '"Malgun Gothic", "맑은 고딕", "Apple SD Gothic Neo", sans-serif'
_SERIF_HINTS = ("바탕", "명조", "Batang", "Myeongjo", "serif")
_ALIGN_MAP = {
    "LEFT": "left", "RIGHT": "right", "CENTER": "center",
    "JUSTIFY": "justify", "BOTH": "justify", "DISTRIBUTE": "justify",
}


def _font_family(cp):
    names = cp.get("fontNames") or {}
    face = names.get("hangul") or names.get("latin") or ""
    if not face:
        return _BROWSER_FALLBACK
    fallback = _BROWSER_FALLBACK
    if any(h in face for h in _SERIF_HINTS):
        fallback = '"Batang", "바탕", serif'
    return f'"{face}", {fallback}'


def charpr_css_spec(cp):
    """charPr dict → (css 문자열, 사람용 스펙 dict)."""
    if cp is None:
        return "", {"폰트": "(미정의)", "크기": "—", "굵기": "—", "색": "—"}
    css = []
    size_pt = hwp_to_pt(cp.get("height"))
    if size_pt:
        css.append(f"font-size:{size_pt}pt")
    css.append(f"font-family:{_font_family(cp)}")
    is_bold = bool(cp.get("bold"))
    css.append(f"font-weight:{'700' if is_bold else '400'}")
    color = (cp.get("textColor") or "").strip()
    if color and color.lower() != "none":
        css.append(f"color:{color}")
    names = cp.get("fontNames") or {}
    spec = {
        "폰트": names.get("hangul") or names.get("latin") or "(상속)",
        "크기": f"{size_pt}pt" if size_pt else "(상속)",
        "굵기": "굵게" if is_bold else "보통",
        "색": color if (color and color.lower() != "none") else "기본(검정)",
    }
    return ";".join(css), spec


def parapr_css_spec(pp):
    """paraPr dict → (css 문자열, 사람용 스펙 dict)."""
    if pp is None:
        return "", {"정렬": "(미정의)", "줄간격": "—", "들여쓰기": "—", "좌여백": "—"}
    css = []
    align = (pp.get("align") or "").upper()
    css_align = _ALIGN_MAP.get(align, "left")
    css.append(f"text-align:{css_align}")
    if css_align == "justify":
        css.append("text-align-last:left")

    margin = pp.get("margin") or {}
    left_pt = hwp_to_pt(margin.get("left"), 0) or 0
    right_pt = hwp_to_pt(margin.get("right"), 0) or 0
    intent_pt = hwp_to_pt(margin.get("intent"), 0) or 0

    # 내어쓰기(걸어쓰기) / 들여쓰기 처리.
    #  intent<0 → 행잇기(hanging): 마커가 있는 첫 줄은 left 에, 이어지는 줄은 left+|intent| 에 정렬.
    #    CSS 표준 hanging-indent = padding-left:(left+|intent|); text-indent:-|intent|
    #    (margin-left 는 0 으로 두어 첫 줄이 페이지 밖으로 밀려나지 않게 함)
    #  intent>0 → 첫 줄 들여쓰기.  intent=0 → margin-left 만 적용.
    if intent_pt < 0:
        css.append(f"padding-left:{round(left_pt + abs(intent_pt), 1)}pt")
        css.append(f"text-indent:{intent_pt}pt")
        indent_spec = f"내어쓰기 {abs(intent_pt)}pt"
    elif intent_pt > 0:
        if left_pt:
            css.append(f"margin-left:{left_pt}pt")
        css.append(f"text-indent:{intent_pt}pt")
        indent_spec = f"들여쓰기 {intent_pt}pt"
    else:
        if left_pt:
            css.append(f"margin-left:{left_pt}pt")
        indent_spec = "0"
    if right_pt:
        css.append(f"margin-right:{right_pt}pt")

    ls = pp.get("lineSpacing")
    line_spec = "(상속)"
    if ls:
        try:
            ls_num = float(ls)
            if ls_num <= 300:  # PERCENT 로 간주
                css.append(f"line-height:{round(ls_num / 100.0, 2)}")
                line_spec = f"{int(ls_num)}%"
            else:  # FIXED(HWPUNIT) 로 간주
                css.append(f"line-height:{hwp_to_pt(ls)}pt")
                line_spec = f"{hwp_to_pt(ls)}pt"
        except ValueError:
            pass

    spec = {
        "정렬": {"left": "왼쪽", "right": "오른쪽", "center": "가운데", "justify": "양쪽"}.get(css_align, css_align),
        "줄간격": line_spec,
        "들여쓰기": indent_spec,
        "좌여백": f"{left_pt}pt" if left_pt else "0",
    }
    return ";".join(css), spec


# ─────────────────────────────────────────────────────────────
# header_patch 주입 (양식에 없던 charPr/paraPr 신규 등록)
# ─────────────────────────────────────────────────────────────
def _parse_charpr_el(cp, font_map):
    """charPr Element → analyze_hwpx_style 와 동일 형태 dict (fontNames 해석 포함)."""
    fr = cp.find(f"{{{HH}}}fontRef")
    font_ref = dict(fr.attrib) if fr is not None else {}
    resolved = {k: font_map.get(v, v) for k, v in font_ref.items()}
    return {
        "id": cp.get("id"),
        "height": cp.get("height"),
        "textColor": cp.get("textColor"),
        "fontRef": font_ref,
        "fontNames": resolved,
        "bold": cp.find(f"{{{HH}}}bold") is not None,
    }


def _parse_parapr_el(pp):
    """paraPr Element → analyze_hwpx_style 와 동일 형태 dict.
    margin 이 <hp:switch> 안에 case/default 두 벌로 중첩될 때는 첫 블록(<hp:case> —
    현대 한글이 실제 렌더하는 값)만 사용한다. (analyze_hwpx_style 은 마지막 블록을 채택하므로
    proof 는 본 함수로 재파싱하여 시각 충실도를 높인다.)"""
    margin_info = {}
    for m in pp.iter(f"{{{HH}}}margin"):
        for child in m:
            local = child.tag.split("}")[-1]
            if local in ("left", "right", "prev", "next", "intent") and child.get("value"):
                margin_info[local] = child.get("value")
        break  # 첫 margin 블록만
    align = pp.find(f"{{{HH}}}align")
    ls_el = pp.find(f"{{{HH}}}lineSpacing")
    if ls_el is None:
        for cand in pp.iter(f"{{{HH}}}lineSpacing"):
            ls_el = cand
            break
    return {
        "id": pp.get("id"),
        "align": align.get("horizontal") if align is not None else "",
        "margin": margin_info,
        "lineSpacing": ls_el.get("value") if ls_el is not None else "",
    }


def reparse_pp_map(template_hwpx):
    """양식 header.xml 을 재파싱하여 paraPr id → dict 맵 생성 (첫 margin 블록 기준).
    analyze_hwpx_style 의 para_prs(마지막 블록) 대신 본 맵을 써서 내어쓰기 값을 자연스럽게 한다."""
    import zipfile
    pp_map = {}
    try:
        with zipfile.ZipFile(template_hwpx) as z:
            root = ET.fromstring(z.read("Contents/header.xml").decode("utf-8"))
    except (KeyError, ET.ParseError, OSError) as exc:
        print(f"[proof][warn] paraPr 재파싱 실패, analyze 결과로 대체: {exc}", file=sys.stderr)
        return None
    for pp in root.findall(f".//{{{HH}}}paraPr"):
        pp_map[pp.get("id")] = _parse_parapr_el(pp)
    return pp_map


def apply_header_patch(patch_list, cp_map, pp_map, font_map):
    """style.json 의 header_patch[] 를 파싱하여 cp_map/pp_map 에 합류시킨다.
    컨버터의 _apply_header_patch 와 동일하게, 본문 렌더 전에 신규 ID 를 사용 가능하게 함."""
    injected = []
    for patch in patch_list or []:
        raw = patch.get("xml") or patch.get("definition_xml") or ""
        if not raw:
            continue
        wrapped = f'<root xmlns:hh="{HH}">{raw}</root>'
        try:
            root = ET.fromstring(wrapped)
        except ET.ParseError as exc:
            print(f"[proof][warn] header_patch 파싱 실패 (new_id={patch.get('new_id')}): {exc}",
                  file=sys.stderr)
            continue
        cp_el = root.find(f"{{{HH}}}charPr")
        if cp_el is not None:
            cp_map[cp_el.get("id")] = _parse_charpr_el(cp_el, font_map)
            injected.append(("charPr", cp_el.get("id")))
        pp_el = root.find(f"{{{HH}}}paraPr")
        if pp_el is not None:
            pp_map[pp_el.get("id")] = _parse_parapr_el(pp_el)
            injected.append(("paraPr", pp_el.get("id")))
    return injected


# ─────────────────────────────────────────────────────────────
# 역할 뷰 구성
# ─────────────────────────────────────────────────────────────
# 대표 견본 문서를 구성하는 역할 순서 + 중립 플레이스홀더 문구.
# (사용자 보고서 내용이 아닌 스타일 확인용 더미 문구 — 스타일러 금지사항 준수)
SAMPLE_DOC = [
    ("agency", "국 민 권 익 위 원 회", "기관명"),
    ("decision_word", "의   결", "의결 표시"),
    ("section_heading", "Ⅰ. 추진 배경 및 필요성", "대제목"),
    ("h2", "□ 현황 및 문제점", "중제목"),
    ("body", "○ 관련 제도의 운영 실태를 점검한 결과 개선 필요사항이 확인됨", "본문"),
    ("body_sub", "- 신청 절차가 복잡하여 이용자 불편이 지속 제기되고 있음", "본문 하위"),
    ("l3_heading", "가. 세부 추진 과제", "소항목"),
    ("note", "※ 근거: 「○○에 관한 법률」 제00조제0항", "주석"),
    ("attach", "붙임  세부 추진 일정 1부.", "붙임"),
]

# 견본에서 반드시 확인해야 하는 핵심 본문 역할 (누락 시 경고)
CRITICAL_ROLES = ["section_heading", "h2", "body", "body_sub", "note"]


def _num(v, default=0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def ctrl_values(cp, pp, entry):
    """역할의 원시 편집값(JS 컨트롤 초기값 + 내보내기용). HWP 단위는 pt 로 환산."""
    margin = (pp or {}).get("margin") or {}
    color = (cp.get("textColor") if cp else "") or ""
    if not color or color.lower() == "none":
        color = "#000000"
    names = (cp or {}).get("fontNames") or {}
    return {
        "height": hwp_to_pt(cp.get("height"), 13.0) if cp else 13.0,
        "bold": bool(cp.get("bold")) if cp else False,
        "font": names.get("hangul") or names.get("latin") or "",
        "color": color,
        "align": ((pp or {}).get("align") or "JUSTIFY").upper() if pp else "JUSTIFY",
        "linespacing": _num((pp or {}).get("lineSpacing"), 160) if pp else 160,
        "intent": hwp_to_pt(margin.get("intent"), 0) or 0,
        "left": hwp_to_pt(margin.get("left"), 0) or 0,
        "leading": int((entry or {}).get("leading_spaces", 0) or 0),
    }


def build_role_view(role, entry, cp_map, pp_map):
    cp_id = str(entry.get("cp", "")) if entry else ""
    pp_id = str(entry.get("pp", "")) if entry else ""
    cp = cp_map.get(cp_id)
    pp = pp_map.get(pp_id)
    char_css, char_spec = charpr_css_spec(cp)
    para_css, para_spec = parapr_css_spec(pp)
    return {
        "role": role,
        "cp": cp_id, "pp": pp_id,
        "source": (entry or {}).get("source", ""),
        "sample": (entry or {}).get("sample", ""),
        "leading_spaces": int((entry or {}).get("leading_spaces", 0) or 0),
        "css": f"{char_css};{para_css}",
        "spec": {**char_spec, **para_spec},
        "ctrl": ctrl_values(cp, pp, entry),
        "height_pt": hwp_to_pt(cp.get("height")) if cp else None,
        "cp_missing": cp is None,
        "pp_missing": pp is None,
    }


# ─────────────────────────────────────────────────────────────
# 자동 경고 진단 (gap_diagnosis 가 없어도 proof 가 스스로 점검)
# ─────────────────────────────────────────────────────────────
def compute_warnings(views_by_role, role_styles):
    warns = []

    def h(role):
        v = views_by_role.get(role)
        return v["height_pt"] if v and v["height_pt"] else None

    body_h, note_h, h2_h, sec_h = h("body"), h("note"), h("h2"), h("section_heading")
    if body_h and note_h and note_h > body_h:
        warns.append(f"위계 역전: ※주석 {note_h}pt > 본문 {body_h}pt (주석이 본문보다 큼)")
    if body_h and h2_h and h2_h < body_h:
        warns.append(f"위계 역전: □중제목 {h2_h}pt < 본문 {body_h}pt (중제목이 본문보다 작음)")
    if h2_h and sec_h and sec_h < h2_h:
        warns.append(f"위계 역전: 대제목 {sec_h}pt < □중제목 {h2_h}pt")

    missing = [r for r in CRITICAL_ROLES if r not in role_styles]
    if missing:
        warns.append(f"핵심 역할 미추출 → 컨버터 fallback 위험: {', '.join(missing)}")

    # 의결서 본문 계층은 좌여백이 아니라 '앞공백 칸수'(leading_spaces)로 들여쓴다.
    # body_sub(-) 는 body(○) 보다 앞공백이 깊어야 계층이 시각적으로 구분됨.
    bs, bd = views_by_role.get("body_sub"), views_by_role.get("body")
    if bs and bd and bs["leading_spaces"] <= bd["leading_spaces"]:
        warns.append(f"들여쓰기 계층 약함: 본문 하위(-) 앞공백 {bs['leading_spaces']}칸 ≤ 본문(○) {bd['leading_spaces']}칸 — 계층 구분이 약함")

    # 폰트 다양성
    faces = {v["spec"]["폰트"] for v in views_by_role.values()
             if v["spec"]["폰트"] not in ("(상속)", "(미정의)")}
    if len(faces) > 3:
        warns.append(f"폰트 종류 과다({len(faces)}종): {', '.join(sorted(faces))} — 보고서 일관성 저하 우려")

    return warns


# ─────────────────────────────────────────────────────────────
# HTML 렌더
# ─────────────────────────────────────────────────────────────
def esc(s):
    return html.escape(str(s if s is not None else ""))


def lead_html(n):
    """앞공백 칸수를 HTML 에서 보존(공백 병합 방지)하기 위해 &nbsp; 로 환산."""
    return " " * (n or 0)  # NBSP: HTML 공백 병합 방지


_ALIGN_OPTS = [("LEFT", "왼쪽"), ("CENTER", "가운데"), ("JUSTIFY", "양쪽"), ("RIGHT", "오른쪽")]


def _edit_controls(role, c, fonts, is_missing):
    """역할 1개의 편집 컨트롤 묶음 HTML. 모든 입력에 data-role/data-prop 부여 → JS 가 라이브 반영."""
    r = esc(role)

    def inp(prop, typ, val, extra=""):
        return (f"<input type='{typ}' data-role='{r}' data-prop='{prop}' "
                f"value='{esc(val)}' {extra}>")

    height_inp = inp("height", "number", c["height"], "step='0.5' min='1'")
    ls_inp = inp("linespacing", "number", int(c["linespacing"]), "step='5' min='50'")
    intent_inp = inp("intent", "number", c["intent"], "step='0.1'")
    leading_inp = inp("leading", "number", c["leading"], "min='0' max='12'")
    color_inp = inp("color", "color", c["color"])
    bold_chk = f"<input type='checkbox' data-role='{r}' data-prop='bold'{' checked' if c['bold'] else ''}>"

    # 폰트 select (양식 등록 폰트 + 직접 입력)
    cur = c["font"]
    listed = ([cur] + list(fonts)) if (cur and cur not in fonts) else list(fonts)
    opts = "".join(f"<option value='{esc(f)}'{' selected' if f == cur else ''}>{esc(f)}</option>"
                   for f in listed)
    font_select = (f"<select data-role='{r}' data-prop='font'>{opts}"
                   f"<option value='__custom__'>+ 직접 입력</option></select>"
                   f"<input type='text' data-role='{r}' data-prop='fontCustom' "
                   f"placeholder='새 폰트명' class='fontCustom' style='display:none;width:90px'>")
    # 정렬 select
    aopts = "".join(f"<option value='{v}'{' selected' if v == c['align'] else ''}>{lbl}</option>"
                    for v, lbl in _ALIGN_OPTS)
    align_select = f"<select data-role='{r}' data-prop='align'>{aopts}</select>"

    add_toggle = (f"<label class='addtog'><input type='checkbox' data-role='{r}' data-prop='added'> "
                  f"이 역할 추가</label>") if is_missing else ""

    return ("<div class='ctrls'>" + add_toggle
            + f"<label>크기 {height_inp}</label>"
            + f"<label>굵게 {bold_chk}</label>"
            + f"<label>폰트 {font_select}</label>"
            + f"<label>색 {color_inp}</label>"
            + f"<label>정렬 {align_select}</label>"
            + f"<label>줄간격% {ls_inp}</label>"
            + f"<label>들여/내어pt {intent_inp}<span class='hint'>(음수=내어쓰기)</span></label>"
            + f"<label>앞공백 {leading_inp}</label>"
            + "</div>")


# 라이브 편집 JS (f-string 아님 — JS 중괄호 보존). 데이터는 호출부에서 concat 주입.
JS_LOGIC = r"""
const BFALLBACK = '"Malgun Gothic","맑은 고딕","Apple SD Gothic Neo",sans-serif';
const ALIGN = {LEFT:'left', RIGHT:'right', CENTER:'center', JUSTIFY:'justify', BOTH:'justify', DISTRIBUTE:'justify'};
function fontFamily(face){
  if(!face) return BFALLBACK;
  if(['바탕','명조','Batang','Myeongjo'].some(h=>face.includes(h))) return '"'+face+'", "Batang","바탕",serif';
  return '"'+face+'", '+BFALLBACK;
}
function nbsp(n){ return ' '.repeat(Math.max(0, n|0)); }
function escHtml(s){ return (s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }
function cssFromCtrl(c){
  const s=[];
  s.push('font-size:'+c.height+'pt');
  s.push('font-family:'+fontFamily(c.font));
  s.push('font-weight:'+(c.bold?'700':'400'));
  if(c.color && c.color.toLowerCase()!=='none') s.push('color:'+c.color);
  const al=ALIGN[c.align]||'left';
  s.push('text-align:'+al);
  if(al==='justify') s.push('text-align-last:left');
  const intent=parseFloat(c.intent)||0, left=parseFloat(c.left)||0;
  if(intent<0){ s.push('padding-left:'+(left+Math.abs(intent)).toFixed(1)+'pt'); s.push('text-indent:'+intent+'pt'); }
  else if(intent>0){ if(left) s.push('margin-left:'+left+'pt'); s.push('text-indent:'+intent+'pt'); }
  else if(left) s.push('margin-left:'+left+'pt');
  const ls=parseFloat(c.linespacing)||0;
  if(ls){ s.push('line-height:'+(ls<=300 ? (ls/100).toFixed(2) : (ls/100).toFixed(1)+'pt')); }
  return s.join(';');
}
function q(role,prop){ return document.querySelector('[data-role="'+CSS.escape(role)+'"][data-prop="'+prop+'"]'); }
function readCtrl(role){
  const g=(p)=>q(role,p), i=INIT[role]||{};
  let font = g('font') ? g('font').value : (i.font||'');
  if(font==='__custom__'){ const t=g('fontCustom'); font = t ? t.value : ''; }
  const ad=g('added');
  return {
    height: parseFloat(g('height').value)||13,
    bold: g('bold').checked,
    font: font,
    color: g('color').value,
    align: g('align').value,
    linespacing: parseFloat(g('linespacing').value)||0,
    intent: parseFloat(g('intent').value)||0,
    left: i.left||0,
    leading: parseInt(g('leading').value)||0,
    added: ad ? ad.checked : true
  };
}
function applyRole(role){
  const c=readCtrl(role), css=cssFromCtrl(c);
  document.querySelectorAll('.pv[data-role="'+CSS.escape(role)+'"], .line[data-role="'+CSS.escape(role)+'"]').forEach(el=>{
    const text=el.getAttribute('data-text')||'';
    el.style.cssText=css;
    el.innerHTML=nbsp(c.leading)+escHtml(text);
    if(el.classList.contains('line')) el.classList.toggle('fallback', (INIT[role]||{}).missing && !c.added);
  });
}
function changed(role){
  const c=readCtrl(role), i=INIT[role];
  return c.height!=i.height || c.bold!=i.bold || c.font!=i.font ||
         (c.color||'').toLowerCase()!=(i.color||'').toLowerCase() ||
         c.align!=i.align || c.linespacing!=i.linespacing || c.intent!=i.intent || c.leading!=i.leading;
}
function exportJSON(){
  const roles={}; const custom=new Set();
  for(const role in INIT){
    const c=readCtrl(role), i=INIT[role];
    const added = i.missing && c.added;
    if(added || (!i.missing && changed(role))){
      let key=role;
      if(i.custom){ const nm=q(role,'roleName'); key=(nm && nm.value.trim()) || ''; if(!key) continue; }
      roles[key]={height:c.height,bold:c.bold,font:c.font,color:c.color,align:c.align,
                  linespacing:c.linespacing,intent:c.intent,left:c.left,leading:c.leading,added:!!added};
      if(c.font && !FONTS.includes(c.font)) custom.add(c.font);
    }
  }
  const payload={_meta:{template:TEMPLATE,source:SOURCE},roles:roles,custom_fonts:[...custom]};
  const txt=JSON.stringify(payload,null,2);
  const out=document.getElementById('exportOut');
  out.value=txt; out.style.display='block';
  const n=Object.keys(roles).length;
  document.getElementById('exportMsg').textContent =
    n ? (n+'개 역할 변경/추가됨 — 아래 JSON 을 저장(또는 복사)해 스타일러에 전달하세요.') : '변경된 항목이 없습니다.';
  const blob=new Blob([txt],{type:'application/json'});
  const a=document.getElementById('dl'); a.href=URL.createObjectURL(blob); a.style.display = n?'inline-block':'none';
}
function copyOut(){ const t=document.getElementById('exportOut'); t.select(); if(navigator.clipboard) navigator.clipboard.writeText(t.value); }
function resetAll(){
  for(const role in INIT){
    const i=INIT[role], set=(p,v)=>{const el=q(role,p); if(el){ if(el.type==='checkbox') el.checked=!!v; else el.value=v; }};
    set('height',i.height); set('bold',i.bold); set('color',i.color); set('align',i.align);
    set('linespacing',Math.round(i.linespacing)); set('intent',i.intent); set('leading',i.leading);
    const fs=q(role,'font'); if(fs) fs.value=i.font;
    const fc=q(role,'fontCustom'); if(fc) fc.style.display='none';
    const ad=q(role,'added'); if(ad) ad.checked=false;
    applyRole(role);
  }
  const out=document.getElementById('exportOut'); out.style.display='none';
  document.getElementById('exportMsg').textContent='초기값으로 되돌렸습니다.';
}
let CUSTOM_N=0;
function ALIGN_OPTS(sel){ return [['LEFT','왼쪽'],['CENTER','가운데'],['JUSTIFY','양쪽'],['RIGHT','오른쪽']].map(a=>'<option value="'+a[0]+'"'+(a[0]===sel?' selected':'')+'>'+a[1]+'</option>').join(''); }
function fontOptions(sel){ return FONTS.map(f=>'<option value="'+f+'"'+(f===sel?' selected':'')+'>'+f+'</option>').join('')+'<option value="__custom__">+ 직접 입력</option>'; }
function bindEl(el){
  const ev=(el.tagName==='SELECT'||el.type==='checkbox'||el.type==='color')?'change':'input';
  el.addEventListener(ev, ()=>{
    const role=el.dataset.role, prop=el.dataset.prop;
    if(prop==='font'){ const fc=q(role,'fontCustom'); if(fc) fc.style.display=(el.value==='__custom__')?'inline-block':'none'; }
    if(prop==='sampleText'){ document.querySelectorAll('.pv[data-role="'+CSS.escape(role)+'"], .line[data-role="'+CSS.escape(role)+'"]').forEach(x=>x.setAttribute('data-text', el.value)); }
    if(prop==='roleName') return;
    applyRole(role);
  });
}
function bindCard(scope){ scope.querySelectorAll('[data-prop]').forEach(bindEl); }
function removeCard(btn){ const card=btn.closest('.editcard'); const el=card.querySelector('[data-prop]'); if(el) delete INIT[el.dataset.role]; card.remove(); }
function addCustom(){
  CUSTOM_N++; const id='custom'+CUSTOM_N, dt='○ 여기에 예시 문구를 입력';
  INIT[id]={height:14,bold:false,font:'',color:'#000000',align:'JUSTIFY',linespacing:160,intent:0,left:0,leading:0,missing:true,custom:true};
  const wrap=document.createElement('div'); wrap.className='editcard miss';
  wrap.innerHTML =
    "<div class='head'><b>새 스타일</b> "
    +"<input type='text' data-role='"+id+"' data-prop='roleName' placeholder='역할/스타일 이름 (예: 표제목, 강조문)' style='width:230px'> "
    +"<span class='tag miss'>사용자 추가</span> "
    +"<button class='btn ghost' style='padding:2px 8px;font-size:11px' onclick='removeCard(this)'>삭제</button></div>"
    +"<div style='font-size:11.5px;color:#5a6472;margin:2px 0 6px'>미리보기 문구 "
    +"<input type='text' data-role='"+id+"' data-prop='sampleText' value='"+dt+"' style='width:60%'></div>"
    +"<div class='ctrls'>"
    +"<label>크기 <input type='number' data-role='"+id+"' data-prop='height' value='14' step='0.5' min='1'></label>"
    +"<label>굵게 <input type='checkbox' data-role='"+id+"' data-prop='bold'></label>"
    +"<label>폰트 <select data-role='"+id+"' data-prop='font'>"+fontOptions('')+"</select>"
    +"<input type='text' data-role='"+id+"' data-prop='fontCustom' placeholder='새 폰트명' class='fontCustom' style='display:none;width:90px'></label>"
    +"<label>색 <input type='color' data-role='"+id+"' data-prop='color' value='#000000'></label>"
    +"<label>정렬 <select data-role='"+id+"' data-prop='align'>"+ALIGN_OPTS('JUSTIFY')+"</select></label>"
    +"<label>줄간격% <input type='number' data-role='"+id+"' data-prop='linespacing' value='160' step='5' min='50'></label>"
    +"<label>들여/내어pt <input type='number' data-role='"+id+"' data-prop='intent' value='0' step='0.1'><span class='hint'>(음수=내어쓰기)</span></label>"
    +"<label>앞공백 <input type='number' data-role='"+id+"' data-prop='leading' value='0' min='0' max='12'></label>"
    +"</div>"
    +"<div class='pv' data-role='"+id+"' data-text='"+dt+"'>"+dt+"</div>";
  document.getElementById('customWrap').appendChild(wrap);
  bindCard(wrap); applyRole(id);
}
document.addEventListener('DOMContentLoaded', ()=>{
  document.querySelectorAll('[data-prop]').forEach(bindEl);
  for(const role in INIT) applyRole(role);
  const ab=document.getElementById('addCustomBtn'); if(ab) ab.addEventListener('click', addCustom);
});
"""


def render_html(meta, warns, views, gap_warns, fonts, sample_doc):
    css_page = """
    body{font-family:"Malgun Gothic","맑은 고딕",sans-serif;margin:0;background:#f4f5f7;color:#1f2329}
    .wrap{max-width:1100px;margin:0 auto;padding:24px}
    h1{font-size:20px;margin:0 0 4px}
    .sub{color:#5a6472;font-size:13px;margin-bottom:18px}
    .panel{background:#fff;border:1px solid #e2e6ea;border-radius:10px;padding:18px 20px;margin-bottom:18px;box-shadow:0 1px 2px rgba(0,0,0,.04)}
    .panel h2{font-size:15px;margin:0 0 12px;border-left:4px solid #2f6feb;padding-left:8px}
    .warn{border-left-color:#e8590c}
    .warn ul{margin:6px 0 0;padding-left:18px}
    .warn li{color:#b3401a;margin:4px 0;font-size:13.5px}
    .ok{color:#2b8a3e;font-size:13.5px}
    table.meta{border-collapse:collapse;font-size:13px}
    table.meta td{padding:2px 14px 2px 0;color:#5a6472}
    table.meta td b{color:#1f2329}
    .card{display:grid;grid-template-columns:300px 1fr;gap:16px;border:1px solid #eef0f2;border-radius:8px;padding:12px 14px;margin-bottom:10px}
    .tag{display:inline-block;font-size:11px;font-weight:700;color:#2f6feb;background:#eaf1ff;border-radius:4px;padding:1px 7px;margin-right:6px}
    .tag.miss{color:#b3401a;background:#ffece2}
    .tag.src{color:#5a6472;background:#f0f2f4}
    .spec{font-size:12px;color:#5a6472;line-height:1.7}
    .spec b{color:#1f2329;font-weight:600}
    .preview{border-left:1px dashed #d6dbe0;padding-left:16px;display:flex;align-items:center;min-height:38px}
    .doc{background:#fff;border:1px solid #e2e6ea;border-radius:10px;padding:40px 46px;box-shadow:0 1px 2px rgba(0,0,0,.04)}
    .doc .line{margin:2px 0}
    .doc .fallback{outline:1px dashed #e8590c;outline-offset:2px;background:#fff7f2}
    .doc table.sample{border-collapse:collapse;width:100%;margin:10px 0;font-size:11pt}
    .doc table.sample th{background:#d9d9d9;border:1px solid #888;padding:5px 8px;font-weight:700}
    .doc table.sample td{border:1px solid #888;padding:5px 8px}
    .legend{font-size:12px;color:#8a939e;margin-top:8px}
    .toolbar{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
    button.btn{font-size:13px;padding:6px 12px;border:1px solid #2f6feb;background:#2f6feb;color:#fff;border-radius:6px;cursor:pointer}
    button.btn.ghost{background:#fff;color:#2f6feb}
    a.dl{font-size:13px;padding:6px 12px;border:1px solid #2b8a3e;background:#2b8a3e;color:#fff;border-radius:6px;text-decoration:none;display:none}
    .emsg{font-size:12.5px;color:#5a6472;margin:8px 0 0}
    textarea#exportOut{width:100%;height:150px;margin-top:8px;font-family:monospace;font-size:12px;display:none;border:1px solid #d6dbe0;border-radius:6px;padding:8px;box-sizing:border-box}
    .editcard{border:1px solid #eef0f2;border-radius:8px;padding:10px 12px;margin-bottom:10px}
    .editcard.miss{border-color:#ffd8c2;background:#fffaf7}
    .editcard .head{font-size:13px;margin-bottom:4px}
    .ctrls{display:flex;flex-wrap:wrap;gap:7px 14px;align-items:center;margin:6px 0 8px}
    .ctrls label{font-size:11.5px;color:#5a6472;display:inline-flex;align-items:center;gap:4px}
    .ctrls input[type=number]{width:62px}
    .ctrls input[type=color]{width:34px;height:22px;padding:0;border:1px solid #ccc}
    .ctrls select{font-size:12px;max-width:130px}
    .ctrls .hint{color:#aab2bd;font-size:10.5px}
    .ctrls .addtog{font-weight:700;color:#b3401a}
    .pv{border:1px dashed #e2e6ea;border-radius:6px;padding:6px 10px;min-height:22px;background:#fff}
    """

    out = ['<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width,initial-scale=1">',
           f"<title>스타일 검증 proof — {esc(meta['file'])}</title>",
           f"<style>{css_page}</style></head><body><div class='wrap'>"]

    out.append("<h1>🎨 스타일 검증 proof <span style='font-size:12px;color:#5a6472;font-weight:400'>(편집 가능)</span></h1>")
    out.append("<div class='sub'>스타일러가 추출한 스타일을 컨버터와 동일한 매핑으로 렌더링했습니다. "
               "값을 직접 바꾸면 아래 미리보기에 즉시 반영되고, 누락된 역할도 추가할 수 있습니다. "
               "다 맞추면 <b>내보내기</b>로 변경분 JSON 을 받아 스타일러에 전달하세요.</div>")

    # 메타
    out.append("<div class='panel'><h2>분석 요약</h2><table class='meta'>")
    out.append(f"<tr><td><b>대상 양식</b></td><td>{esc(meta['file'])}</td>"
               f"<td><b>문서유형</b></td><td>{esc(meta['doc_type'])}</td></tr>")
    out.append(f"<tr><td><b>스타일 출처</b></td><td>{esc(meta['source_mode'])}</td>"
               f"<td><b>폰트 종류</b></td><td>{esc(meta['font_count'])}종</td></tr>")
    out.append(f"<tr><td><b>charPr 범위</b></td><td>{esc(meta['cp_range'])}</td>"
               f"<td><b>paraPr 범위</b></td><td>{esc(meta['pp_range'])}</td></tr>")
    out.append("</table></div>")

    # 경고
    all_warns = list(gap_warns) + list(warns)
    out.append("<div class='panel warn'><h2>⚠ 격차 · 위계 점검</h2>")
    if all_warns:
        out.append("<ul>" + "".join(f"<li>{esc(w)}</li>" for w in all_warns) + "</ul>")
    else:
        out.append("<div class='ok'>✔ 자동 점검에서 발견된 위계 역전·핵심 역할 누락 없음.</div>")
    out.append("</div>")

    # 내보내기 도구막대
    out.append("<div class='panel'><h2>변경분 내보내기</h2><div class='toolbar'>"
               "<button class='btn' onclick='exportJSON()'>내보내기 (변경분 JSON)</button>"
               "<a id='dl' class='dl'>파일 다운로드</a>"
               "<button class='btn ghost' onclick='copyOut()'>복사</button>"
               "<button class='btn ghost' onclick='resetAll()'>초기값으로 되돌리기</button></div>"
               "<div id='exportMsg' class='emsg'>크기·폰트·정렬·들여쓰기를 바꾸거나 누락 역할을 추가한 뒤 내보내기를 누르세요.</div>"
               "<textarea id='exportOut' readonly></textarea></div>")

    # 편집 가능한 본문 핵심 역할
    view_map = {v["role"]: v for v in views}
    base_ctrl = (view_map.get("body") or {}).get("ctrl") or {
        "height": 13.0, "bold": False, "font": "", "color": "#000000",
        "align": "JUSTIFY", "linespacing": 160, "intent": 0, "left": 0, "leading": 0}

    init_map = {}
    sample_role_set = set()
    out.append("<div class='panel'><h2>본문 핵심 역할 — 값 편집 + 라이브 미리보기</h2>")
    for role, text, desc in sample_doc:
        sample_role_set.add(role)
        v = view_map.get(role)
        is_missing = (v is None) or (v["cp_missing"] and v["pp_missing"])
        c = dict((v or {}).get("ctrl") or dict(base_ctrl, leading=0))
        init_map[role] = {k: c[k] for k in ("height", "bold", "font", "color", "align",
                                            "linespacing", "intent", "left", "leading")}
        init_map[role]["missing"] = is_missing

        if is_missing:
            head = (f"<b>{esc(role)}</b> <span class='tag'>{esc(desc)}</span>"
                    f"<span class='tag miss'>미추출 — 추가 가능</span>")
            pv_style, pv_text = "", text
            card_cls = "editcard miss"
        else:
            tags = (f"<span class='tag'>cp {esc(v['cp'])}</span><span class='tag'>pp {esc(v['pp'])}</span>"
                    + (f"<span class='tag src'>{esc(v['source'])}</span>" if v["source"] else ""))
            head = f"<b>{esc(role)}</b> <span class='tag'>{esc(desc)}</span>{tags}"
            pv_style, pv_text = v["css"], text
            card_cls = "editcard"

        out.append(f"<div class='{card_cls}'><div class='head'>{head}</div>")
        out.append(_edit_controls(role, c, fonts, is_missing))
        out.append(f"<div class='pv' data-role='{esc(role)}' data-text='{esc(text)}' "
                   f"style='{esc(pv_style)}'>{esc(lead_html(c['leading']) + pv_text)}</div>")
        out.append("</div>")
    # 사용자가 시스템이 모르는 새 스타일을 직접 정의·추가하는 영역
    out.append("<div id='customWrap'></div>")
    out.append("<button id='addCustomBtn' class='btn ghost' style='margin-top:8px'>"
               "＋ 새 스타일 추가 (시스템이 못 잡은 스타일을 직접 정의)</button>")
    out.append("</div>")

    # 기타 추출 역할 (참고 — 읽기 전용)
    others = [v for v in views if v["role"] not in sample_role_set]
    if others:
        out.append("<div class='panel'><h2>기타 추출 역할 (참고)</h2>")
        for v in others:
            tags = [f"<span class='tag'>cp {esc(v['cp']) or '—'}</span>",
                    f"<span class='tag'>pp {esc(v['pp']) or '—'}</span>"]
            if v["source"]:
                tags.append(f"<span class='tag src'>{esc(v['source'])}</span>")
            spec = v["spec"]
            spec_html = (f"<b>{esc(v['role'])}</b> {''.join(tags)}<div class='spec'>"
                         f"폰트 <b>{esc(spec['폰트'])}</b> · 크기 <b>{esc(spec['크기'])}</b> · {esc(spec['굵기'])} · "
                         f"정렬 {esc(spec['정렬'])} · 앞공백 {v['leading_spaces']}칸</div>")
            preview_text = lead_html(v["leading_spaces"]) + (v["sample"] or "(샘플 없음)")
            out.append(f"<div class='card'><div>{spec_html}</div>"
                       f"<div class='preview'><div style='{esc(v['css'])}'>{esc(preview_text)}</div></div></div>")
        out.append("</div>")

    # 대표 견본 문서 (라이브 — data-role 로 컨트롤과 연동)
    out.append("<div class='panel'><h2>대표 견본 문서 미리보기 (위 편집이 실시간 반영)</h2><div class='doc'>")
    for role, text, _desc in sample_doc:
        v = view_map.get(role)
        is_missing = (v is None) or (v["cp_missing"] and v["pp_missing"])
        cls = "line fallback" if is_missing else "line"
        style = "" if is_missing else esc(v["css"])
        content = esc(text) if is_missing else esc(lead_html(v["leading_spaces"]) + text)
        out.append(f"<div class='{cls}' data-role='{esc(role)}' data-text='{esc(text)}' "
                   f"style='{style}'>{content}</div>")
        if role == "body_sub":
            out.append("<table class='sample'><tr><th>구분</th><th>현행</th><th>개선</th></tr>"
                       "<tr><td>신청 절차</td><td>방문 접수</td><td>온라인 병행</td></tr>"
                       "<tr><td>처리 기간</td><td>14일</td><td>7일</td></tr></table>")
    out.append("</div><div class='legend'>※ 주황 점선 = 미추출(컨버터 기본값) 역할 — 위에서 '이 역할 추가'로 정의 가능. "
               "표 머리 음영·테두리 정밀 양식은 그래퍼 table_SKILL 단계에서 별도 적용됩니다.</div></div>")

    # 라이브 편집 JS + 데이터 주입
    js = ("<script>\n"
          "const INIT=" + json.dumps(init_map, ensure_ascii=False) + ";\n"
          "const FONTS=" + json.dumps(list(fonts), ensure_ascii=False) + ";\n"
          "const TEMPLATE=" + json.dumps(meta["file"], ensure_ascii=False) + ";\n"
          "const SOURCE=" + json.dumps(meta["source_mode"], ensure_ascii=False) + ";\n"
          + JS_LOGIC + "</script>")
    out.append(js)
    out.append("</div></body></html>")
    return "\n".join(out)


# ─────────────────────────────────────────────────────────────
def main():
    ap = argparse.ArgumentParser(description="스타일러 추출 스타일 → HTML proof 렌더러")
    ap.add_argument("--template-hwpx", required=True, help="charPr/paraPr 정의 조회용 양식 HWPX (보고서서식/)")
    ap.add_argument("--style-json", default="", help="스타일러 _style.json (생략 시 양식에서 자동 도출)")
    ap.add_argument("--out", required=True, help="출력 HTML 경로")
    args = ap.parse_args()

    if not os.path.exists(args.template_hwpx):
        print(f"오류: 양식 HWPX 없음: {args.template_hwpx}", file=sys.stderr)
        sys.exit(1)

    result = az.analyze_hwpx(args.template_hwpx)
    cp_map = {c["id"]: c for c in result["char_prs"]}
    font_map = az._build_font_map(result["fonts"])
    # paraPr 은 첫 margin 블록 기준으로 재파싱 (실패 시 analyze 결과로 대체)
    pp_map = reparse_pp_map(args.template_hwpx) or {p["id"]: p for p in result["para_prs"]}

    if args.style_json:
        with open(args.style_json, encoding="utf-8") as f:
            style_doc = json.load(f)
        source_mode = f"_style.json ({os.path.basename(args.style_json)})"
    else:
        style_doc = az._role_style_json(result)
        source_mode = "양식 자동 추론 (style.json 미지정)"

    style = style_doc.get("style", style_doc)
    role_styles = style.get("role_styles") or {}
    gap = style.get("gap_diagnosis") or {}

    injected = apply_header_patch(style.get("header_patch"), cp_map, pp_map, font_map)
    if injected:
        print(f"[proof] header_patch 주입: {injected}", file=sys.stderr)

    views = [build_role_view(role, entry, cp_map, pp_map) for role, entry in role_styles.items()]
    views_by_role = {v["role"]: v for v in views}
    warns = compute_warnings(views_by_role, role_styles)
    gap_warns = list(gap.get("hierarchy_warnings") or [])

    meta = {
        "file": result["file"],
        "doc_type": result["doc_type"],
        "source_mode": source_mode,
        "font_count": result["summary"].get("font_count", "?"),
        "cp_range": result["summary"].get("charPr_range", "?"),
        "pp_range": result["summary"].get("paraPr_range", "?"),
    }

    fonts = sorted({f["face"] for f in result["fonts"] if f.get("face")})
    html_out = render_html(meta, warns, views, gap_warns, fonts, SAMPLE_DOC)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(html_out)
    print(f"✅ 스타일 proof 생성: {args.out}  (역할 {len(views)}개, 경고 {len(warns) + len(gap_warns)}건)")


if __name__ == "__main__":
    main()
