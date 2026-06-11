"""
HWPX 공공행정문서 자동생성기 (Zero-Dependency)
==============================================
외부 라이브러리 없이 Python 표준 라이브러리만으로 HWPX 생성.
JS 브라우저 버전과 동일한 검증된 base64 템플릿을 내장하여
어떤 환경(Timely, Claude Code, 로컬)에서든 손상 없는 파일을 보장.

설치: 없음 (Python 3.7+ 표준 라이브러리만 사용)
실행: python generate_hwpx.py

----------------------------------------------------------------------
v18+ 정책 준수 (2026-05-26 갱신)
----------------------------------------------------------------------
본 파일은 다음 정책을 준수하도록 단계적 리팩토링 중임:

1. **charPr/paraPr 하드코딩 금지** (v18+)
   - 모든 ID는 doc["style"]["role_styles"][<role>] 또는 REFERENCE_DECISION_STYLE 에서 조회
   - 코드 내 set("charPrIDRef", "<숫자>") 패턴은 v18+ 위반
   - 위반 grep:
     grep -nE 'set\\("(char|para)PrIDRef",\\s*"\\d+"\\)' generate_hwpx.py

2. **양식에 없는 charPr 신규 등록은 header_patch[]로만**
   - 컨버터가 임의로 charPr/paraPr 생성 금지
   - 스타일러 *_style.json 의 header_patch[] 명세에 따라 _apply_header_patch() 가 inject

3. **호환 헬퍼** (모두 구현 완료, 사용 의무):
   - _role_leading_spaces(doc, role) — 본문 prefix 공백
   - _role_prefix(doc, role) — leading_spaces+bullet prefix
   - _role_charpr(doc_or_style, role, fallback) — v18+ charPrIDRef 조회
   - _role_parapr(doc_or_style, role, fallback) — v18+ paraPrIDRef 조회
   - _apply_header_patch(header_root, patches) — style.json header_patch[] 자동 주입
   - _apply_style_header_patch(template_files, doc) — 본문 변환 직전 wrapper

리팩토링 이력 (v18+ 완료) — 라인 번호 대신 함수명/심볼로 참조:
- _add_section_heading_table 의 표 outer run charPr → _role_charpr(doc, "front_cover", "0")
- _add_section_heading_table 의 표 셀 paraPr        → _role_parapr(doc, "table_cell", "0")
- _inject_hp_memo_to_paragraph 의 메모 본문 paraPr   → _role_parapr(doc, "memo_body", "4")
- _inject_hp_memo_to_paragraph 의 메모 본문 charPr   → _role_charpr(doc, "memo_body", "4")

장래 추가 하드코딩 발견 시 본 헬퍼로만 교체하고 체커 F1~F4를 재실행해 통과 확인.
하드코딩 정적 점검 명령:
   grep -nE 'set\\("(char|para)PrIDRef",\\s*"\\d+"\\)' generate_hwpx.py

자세한 정책: 01_Agent설정/07_컨버터/hwpx_write_jb_skill.md §0
"""

import base64
import copy
import hashlib
import io
import json
import os
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET

# 박스(법령/사례) 렌더러 — 같은 폴더 모듈
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import box_render  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass  # 드문 환경 안전

# ── 네임스페이스 ──────────────────────────────────────────────
HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"
HS = "http://www.hancom.co.kr/hwpml/2011/section"
HH = "http://www.hancom.co.kr/hwpml/2011/head"
HC = "http://www.hancom.co.kr/hwpml/2011/core"

# ElementTree에 네임스페이스 등록
for prefix, uri in [("hp", HP), ("hs", HS), ("hh", HH), ("hc", HC)]:
    ET.register_namespace(prefix, uri)

# ── 번호 체계 ──────────────────────────────────────────────────
NUM_L1 = ["Ⅰ", "Ⅱ", "Ⅲ", "Ⅳ", "Ⅴ", "Ⅵ", "Ⅶ", "Ⅷ"]
NUM_L3 = ["가", "나", "다", "라", "마", "바", "사", "아"]
BULLET_H2 = "□"
BULLET_L1 = "○"
BULLET_L2 = "-"

DOC_TEXT_WIDTH = 42520
DEFAULT_SECTION_HEADING_WIDTHS = [2800, 900, DOC_TEXT_WIDTH - 3700]
REPORT_STYLE_IDS = {
    "sec_num_cp": "20",
    "sec_title_cp": "21",
    "sec_num_bf": "20",
    "sec_gap_bf": "21",
    "sec_title_bf": "22",
    "title_bf": "23",
}

REFERENCE_DECISION_STYLE = {
    "front_cover": {"pp": "52", "cp": "92"},
    "agency": {"pp": "57", "cp": "100"},
    "decision_word": {"pp": "57", "cp": "101"},
    "front_label": {"pp": "59", "cp": "103"},
    "front_target": {"pp": "60", "cp": "105"},
    "front_heading": {"pp": "62", "cp": "103"},
    "front_body": {"pp": "59", "cp": "106"},
    "front_reason": {"pp": "58", "cp": "103"},
    "front_close": {"pp": "63", "cp": "108"},
    "front_date": {"pp": "65", "cp": "108"},
    "member_chair": {"pp": "129", "cp": "112"},
    "member": {"pp": "130", "cp": "110"},
    "toc": {"pp": "73", "cp": "125"},
    "section_heading": {"pp": "131", "cp": "126", "leading_spaces": 2},
    "h2": {"pp": "26", "cp": "23", "leading_spaces": 0},
    "l3_heading": {"pp": "82", "cp": "23"},
    "body": {"pp": "135", "cp": "6", "leading_spaces": 1},
    "body_sub": {"pp": "149", "cp": "37", "leading_spaces": 3},
    "note": {"pp": "80", "cp": "146", "leading_spaces": 4},
    "table_title": {"pp": "80", "cp": "146", "leading_spaces": 0},
    "attach": {"pp": "59", "cp": "106", "leading_spaces": 0},
    "spacer": {"pp": "0", "cp": "0"},
    # HWPX-012 (SHARED-009/P-029 SoR): style.json 누락 시 컨버터 fallback 보장
    "memo_body": {"pp": "4", "cp": "4", "leading_spaces": 4},
    "memo_field": {"pp": "4", "cp": "4", "leading_spaces": 0},
    "table_cell": {"pp": "0", "cp": "0", "leading_spaces": 0},
    "chart_caption": {"pp": "80", "cp": "146", "leading_spaces": 0},
    "note_footnote": {"pp": "80", "cp": "146", "leading_spaces": 4},
    "note_sidebar": {"pp": "80", "cp": "146", "leading_spaces": 4},
    "note_warning": {"pp": "80", "cp": "146", "leading_spaces": 4},
    "note_reference": {"pp": "80", "cp": "146", "leading_spaces": 4},
}


def _today():
    d = datetime.now()
    wd = ["월", "화", "수", "목", "금", "토", "일"][d.weekday()]
    return d.strftime(f"%Y. %m. %d.({wd})")


def _strip(text):
    """불릿/번호 접두사 제거"""
    text = re.sub(r"^[\s]*(○|□|⇒|※|[-])\s*", "", text or "")
    text = re.sub(r"^[\s]*(Ⅰ|Ⅱ|Ⅲ|Ⅳ|Ⅴ|Ⅵ|Ⅶ|Ⅷ)[.\s]*", "", text)
    return text.strip()


def _rand_id():
    import random
    return str(random.randint(100000000, 4294967295))


# ═══════════════════════════════════════════════════════════════
# XML 빌더 헬퍼
# ═══════════════════════════════════════════════════════════════

def _add_para(parent, text, pp="0", cp="0", doc=None, role=None):
    """<hp:p> 단락 추가.

    HWPX-121: styleIDRef 동적 조회 — doc + role 인자가 주어지면 style.json의
    role_styles[role].style_id를 우선 사용. 없으면 "0" fallback (한컴 기본 스타일).
    role 미지정 시 기존 "0" 유지(하위 호환).
    """
    p = ET.SubElement(parent, f"{{{HP}}}p")
    p.set("id", _rand_id())
    p.set("paraPrIDRef", str(pp))
    # HWPX-121: role 기반 styleIDRef 동적 조회
    if doc is not None and role:
        p.set("styleIDRef", _role_styleid(doc, role, "0"))
    else:
        p.set("styleIDRef", "0")
    p.set("pageBreak", "0")
    p.set("columnBreak", "0")
    p.set("merged", "0")

    run = ET.SubElement(p, f"{{{HP}}}run")
    run.set("charPrIDRef", str(cp))
    t = ET.SubElement(run, f"{{{HP}}}t")
    t.text = text
    return p


def _style_map(doc):
    """SHARED-027 4단계 우선순위 SoR (P-029):
      1순위: doc["style"]["role_styles"][role]  ← 스타일러 *_style.json
      2순위: REFERENCE_DECISION_STYLE[role]      ← preset 무관 모두 머지(SHARED-027 변경)
      3순위: 호출부 fallback (skill 명세 govern_style_patter_skill.md §3, §9)
      4순위: doc.get("style_strict_mode")==True 면 blocking error (_role_style에서)

    SHARED-027 이전: REFERENCE_DECISION_STYLE은 preset=="reference_decision" 시만 머지.
    SHARED-027 이후: preset 조건 제거 → 모든 변환 호출에서 통합 적용. role_styles가 우선이므로
    기존 reference_decision 경로는 변경 없음, 그 외 경로도 2순위 fallback 확보.
    """
    style = doc.get("style") or doc.get("_style") or {}
    role_styles = style.get("role_styles") or style.get("roleStyles") or {}
    # 2순위: REFERENCE_DECISION_STYLE을 항상 머지(P-029 SoR)
    merged = dict(REFERENCE_DECISION_STYLE)
    merged.update(role_styles)
    return merged


# SHARED-026: ※ 주석(note) role 기본 charPr/paraPr fallback SoR.
# skill 측 명세: 맑은고딕 12pt, 들여쓰기 2800 HWPUNIT, 줄간격 150%.
# REFERENCE_DECISION_STYLE["note"]({"pp": "80", "cp": "146"})에 매핑.
# 양식 미보유 + style.json 미존재 시 _ensure_role_style_dynamic가 신규 ID 주입.
_NOTE_ROLE_FALLBACK_PP = "80"
_NOTE_ROLE_FALLBACK_CP = "146"


def _role_style(doc, role, fallback_pp="0", fallback_cp="0"):
    """SHARED-027 4단계 우선순위 적용.
      1) style.json role_styles[role] → 2) REFERENCE_DECISION_STYLE[role]
      → 3) 호출부 fallback (skill 명세) → 4) strict 모드면 ValueError
    note role은 _NOTE_ROLE_FALLBACK_PP/CP를 기본 fallback으로 사용(SHARED-026).
    """
    styles = _style_map(doc)
    item = styles.get(role) or {}
    # SHARED-026: note role 호출 시 기본 fallback이 0이면 skill 명세값으로 격상
    if role == "note":
        if fallback_pp == "0":
            fallback_pp = _NOTE_ROLE_FALLBACK_PP
        if fallback_cp == "0":
            fallback_cp = _NOTE_ROLE_FALLBACK_CP
    pp = str(item.get("pp", fallback_pp))
    cp = str(item.get("cp", fallback_cp))
    # 4순위: strict 모드 + 매핑 미정의 시 blocking error (SHARED-027 P-029)
    if not item and pp == "0" and cp == "0":
        if isinstance(doc, dict) and doc.get("style_strict_mode"):
            raise ValueError(
                f"role={role!r} 스타일 미정의 + style_strict_mode=True. "
                f"스타일러 가동 또는 REFERENCE_DECISION_STYLE/skill SoR 갱신 필요."
            )
    return pp, cp


# ── v18+ 헬퍼: charPr/paraPr ID를 style.json에서 조회 ──────────
# (하드코딩 금지 원칙. doc 전체 또는 style sub-dict 모두 허용.)

def _is_strict_style_mode(doc_or_style):
    """HWPX-010 (v18+): style_strict_mode = True 면 누락 발견 시 raise.
    doc 또는 style sub-dict 어디서든 조회 가능.
    """
    if not isinstance(doc_or_style, dict):
        return False
    if doc_or_style.get("style_strict_mode") is True:
        return True
    style_root = doc_or_style.get("style") or {}
    if isinstance(style_root, dict) and style_root.get("strict_mode") is True:
        return True
    return False


def _report_style_patch_missing(doc_or_style, role_name, attr):
    """HWPX-010: 스타일러 patch 누락 발견 시 stderr warning + agent_messages.jsonl 이벤트 시도.
    strict 모드에서는 RuntimeError raise.
    """
    import sys as _sys
    msg = f"[converter] 스타일러 patch 누락 — role={role_name} attr={attr} (fallback 적용)"
    print(msg, file=_sys.stderr)
    # 가능한 경우 agent_messages.jsonl에 error 이벤트 발행
    report_dir = ""
    if isinstance(doc_or_style, dict):
        report_dir = doc_or_style.get("_report_dir") or doc_or_style.get("report_dir") or ""
    if report_dir:
        try:
            import os as _os, json as _json, datetime as _dt
            log_path = _os.path.join(report_dir, "02_agent_notes", "agent_messages.jsonl")
            if _os.path.exists(_os.path.dirname(log_path)):
                ev = {
                    "timestamp": _dt.datetime.utcnow().isoformat() + "Z",
                    "agent": "converter",
                    "kind": "error" if _is_strict_style_mode(doc_or_style) else "warning",
                    "subject": "스타일러 patch 누락",
                    "detail": f"role={role_name} attr={attr}",
                }
                with open(log_path, "a", encoding="utf-8") as fp:
                    fp.write(_json.dumps(ev, ensure_ascii=False) + "\n")
        except Exception:
            pass
    if _is_strict_style_mode(doc_or_style):
        raise RuntimeError(msg)


def _role_charpr(doc_or_style, role_name, fallback="0"):
    """style.json의 role_styles[role_name].cp 반환. 없으면 fallback.
    하드코딩 금지(v18+): 컨버터의 모든 charPrIDRef 설정은 본 함수로 조회.
    doc_or_style 인자: 전체 doc dict 또는 style sub-dict 모두 허용.
    HWPX-010: style_strict_mode=True 면 누락 시 RuntimeError raise.
    """
    if not doc_or_style:
        return str(fallback)
    # doc 형태 우선 시도 → 없으면 style 형태로 fallback
    styles = _style_map(doc_or_style) if isinstance(doc_or_style, dict) else {}
    if not styles and isinstance(doc_or_style, dict):
        # 이미 style dict이 직접 들어온 경우
        styles = doc_or_style.get("role_styles") or doc_or_style.get("roleStyles") or {}
    item = styles.get(role_name) or {}
    if "cp" not in item:
        _report_style_patch_missing(doc_or_style, role_name, "cp")
    return str(item.get("cp", fallback))


def _role_parapr(doc_or_style, role_name, fallback="0"):
    """style.json의 role_styles[role_name].pp 반환. 없으면 fallback.
    하드코딩 금지(v18+): 컨버터의 모든 paraPrIDRef 설정은 본 함수로 조회.
    HWPX-010: style_strict_mode=True 면 누락 시 RuntimeError raise.
    """
    if not doc_or_style:
        return str(fallback)
    styles = _style_map(doc_or_style) if isinstance(doc_or_style, dict) else {}
    if not styles and isinstance(doc_or_style, dict):
        styles = doc_or_style.get("role_styles") or doc_or_style.get("roleStyles") or {}
    item = styles.get(role_name) or {}
    if "pp" not in item:
        _report_style_patch_missing(doc_or_style, role_name, "pp")
    return str(item.get("pp", fallback))


def _role_styleid(doc_or_style, role_name, fallback="0"):
    """HWPX-121 SoR: style.json의 role_styles[role_name].style_id 반환.
    없으면 fallback("0"). _add_para 등의 styleIDRef 하드코딩 제거에 사용.
    양식 헤더가 별도 style_id를 정의한 경우(예: 메모 본문 style=13) 우선 반영.
    """
    if not doc_or_style:
        return str(fallback)
    styles = _style_map(doc_or_style) if isinstance(doc_or_style, dict) else {}
    if not styles and isinstance(doc_or_style, dict):
        styles = doc_or_style.get("role_styles") or doc_or_style.get("roleStyles") or {}
    item = styles.get(role_name) or {}
    return str(item.get("style_id", fallback))


# ─────────────────────────────────────────────────────────────────
# SHARED-001 + P-023 + P-029: style_hint → role 매핑 SoR
# SoR: 01_Agent설정/_shared/hp_memo_skill.md §3.4 + 작성자/스킬 SoR(SCHEMA-022)
# 본 매핑 변경 시 hp_memo_skill.md / 작성자 Agent.md / 컨버터 Agent.md 모두 동기화
# ─────────────────────────────────────────────────────────────────
_STYLE_HINT_TO_ROLE = {
    "memo": "note",                       # 일반 메모(기본값)
    "memo_field": "memo_field",           # 한컴 정식 메모창 (<hp:fieldBegin type="MEMO">) — 별도 처리
    "footnote": "note_footnote",
    "sidebar": "note_sidebar",
    "warning": "note_warning",
    "reference": "note_reference",
    "law_box": "note",                    # 법령박스 degrade fallback (정상 경로는 sections[].boxes[])
    "case_box": "note",                   # 사례박스 degrade fallback
}


def _style_hint_to_role(style_hint):
    """style_hint(작성자 산출물의 6종)를 컨버터의 role 키로 매핑.
    style.json의 role_styles[role] 미존재 시 _ensure_role_style_dynamic가 자동 주입한다.
    """
    return _STYLE_HINT_TO_ROLE.get((style_hint or "memo").strip().lower(), "note")


def _ensure_role_style_dynamic(doc, role_name):
    """style.json에 role이 누락된 경우 dynamic header_patch 주입.
    SHARED-009 통합: default LEFT 정렬 charPr/paraPr를 신규 ID로 주입하고 doc에 등록.

    동작:
      1. _role_charpr/_role_parapr가 이미 값을 갖고 있으면 no-op
      2. 없으면 doc.setdefault("_dynamic_role_patches", []).append(patch)로 누적
      3. 호출부에서 _apply_header_patch로 header.xml에 반영
      4. doc["styles"]["role_styles"][role_name]에 cp/pp 등록 → 다음 _role_charpr 조회 시 hit

    반환: (cp, pp) 튜플 — 신규 또는 기존 ID
    """
    if not isinstance(doc, dict):
        return ("0", "0")
    styles = _style_map(doc) or {}
    role = styles.get(role_name) or {}
    if role.get("cp") and role.get("pp"):
        return (str(role["cp"]), str(role["pp"]))
    # 새 ID 할당 (기존 최대 + 1)
    existing_cps = []
    existing_pps = []
    for r in styles.values():
        if isinstance(r, dict):
            try:
                existing_cps.append(int(r.get("cp", 0)))
            except (TypeError, ValueError):
                pass
            try:
                existing_pps.append(int(r.get("pp", 0)))
            except (TypeError, ValueError):
                pass
    new_cp = str(max(existing_cps + [99]) + 1)
    new_pp = str(max(existing_pps + [99]) + 1)
    # default LEFT 정렬 charPr/paraPr 단편
    cp_xml = (
        f'<hh:charPr id="{new_cp}" height="1000" textColor="#000000" '
        f'shadeColor="none" useFontSpace="0" useKerning="0" symMark="NONE" borderFillIDRef="2">'
        f'<hh:fontRef hangul="0" latin="1" hanja="0" japanese="0" other="1" symbol="2" user="0"/>'
        f'<hh:ratio hangul="100" latin="100" hanja="100" japanese="100" other="100" symbol="100" user="100"/>'
        f'<hh:spacing hangul="0" latin="0" hanja="0" japanese="0" other="0" symbol="0" user="0"/>'
        f'<hh:relSz hangul="100" latin="100" hanja="100" japanese="100" other="100" symbol="100" user="100"/>'
        f'<hh:offset hangul="0" latin="0" hanja="0" japanese="0" other="0" symbol="0" user="0"/>'
        f'</hh:charPr>'
    )
    pp_xml = (
        f'<hh:paraPr id="{new_pp}" tabPrIDRef="0" condense="0" fontLineHeight="0" snapToGrid="1" '
        f'suppressLineNumbers="0" checked="0">'
        f'<hh:align horizontal="LEFT" vertical="BASELINE"/>'
        f'<hh:heading type="NONE" idRef="0" level="0"/>'
        f'<hh:breakSetting breakLatinWord="KEEP_WORD" breakNonLatinWord="KEEP_WORD" widowOrphan="0" '
        f'keepWithNext="0" keepLines="0" pageBreakBefore="0" lineWrap="BREAK"/>'
        f'<hh:margin><hc:intent value="0"/><hc:left value="0"/><hc:right value="0"/>'
        f'<hc:prev value="0"/><hc:next value="0"/></hh:margin>'
        f'<hh:lineSpacing type="PERCENT" value="160" unit="HWPUNIT"/>'
        f'<hh:border borderFillIDRef="2" offsetLeft="0" offsetRight="0" offsetTop="0" offsetBottom="0" connect="0" ignoreMargin="0"/>'
        f'</hh:paraPr>'
    )
    patches = doc.setdefault("_dynamic_role_patches", [])
    patches.append({"kind": "charPr", "new_id": new_cp, "definition_xml": cp_xml, "role": role_name})
    patches.append({"kind": "paraPr", "new_id": new_pp, "definition_xml": pp_xml, "role": role_name})
    # styles 사전에 등록 → 동일 라운드 내 조회 시 hit
    role_styles = styles
    if "styles" in doc and isinstance(doc["styles"], dict):
        rs = doc["styles"].setdefault("role_styles", {})
        rs[role_name] = {"cp": new_cp, "pp": new_pp, "_dynamic": True}
    else:
        # _style_map이 doc 최상위에서 찾지 못한 경우 — 안전망
        doc.setdefault("styles", {}).setdefault("role_styles", {})[role_name] = {
            "cp": new_cp, "pp": new_pp, "_dynamic": True,
        }
    return (new_cp, new_pp)


def _apply_header_patch(header_root, patches):
    """style.json header_patch[] 명세를 양식 header.xml에 주입.

    각 patch dict 구조:
      {
        "kind": "charPr" | "paraPr" | "borderFill",
        "new_id": "200",
        "definition_xml": "<hh:charPr id=\"200\" .../>"  (완성된 XML 단편)
      }

    동작:
      1. kind에 맞는 컨테이너 노드(<hh:charProperties> 등) 찾기
      2. 컨테이너에 같은 id 가 이미 있으면 skip (idempotent)
      3. definition_xml을 파싱해 컨테이너에 append
      4. itemCnt 속성 +1

    반환: 실제로 주입된 patch 개수.
    """
    if not patches or header_root is None:
        return 0

    container_map = {
        "charPr": (f"{{{HH}}}charProperties", f"{{{HH}}}charPr"),
        "paraPr": (f"{{{HH}}}paraProperties", f"{{{HH}}}paraPr"),
        "borderFill": (f"{{{HH}}}borderFills", f"{{{HH}}}borderFill"),
    }
    injected = 0
    for patch in patches:
        if not isinstance(patch, dict):
            continue
        kind = patch.get("kind")
        new_id = str(patch.get("new_id", ""))
        # P-002 SoR: definition_xml 표준 키 + 1회 fallback (deprecated 'xml')
        definition_xml = patch.get("definition_xml") or patch.get("xml")
        if patch.get("xml") and not patch.get("definition_xml"):
            print(f"[deprecated] header_patch.xml → definition_xml로 마이그레이션 필요 (kind={kind}, id={new_id})", file=sys.stderr)
        if kind not in container_map or not new_id or not definition_xml:
            continue
        container_tag, child_tag = container_map[kind]
        container = header_root.find(f".//{container_tag}")
        if container is None:
            continue
        # idempotent: 같은 id가 있으면 skip
        existing = container.find(f"{child_tag}[@id='{new_id}']")
        if existing is not None:
            continue
        try:
            # 네임스페이스 prefix가 포함된 단편 파싱
            wrapped = (
                f'<root xmlns:hh="{HH}" xmlns:hp="{HP}" '
                f'xmlns:hs="{HS}" xmlns:hc="{HC}">'
                f'{definition_xml}</root>'
            )
            wrapper = ET.fromstring(wrapped)
            for child in wrapper:
                container.append(child)
                injected += 1
        except ET.ParseError:
            # 부정형 patch는 skip (오케스트레이터에 보고 책임은 호출자)
            continue
        # itemCnt 갱신
        try:
            container.set("itemCnt", str(len(container)))
        except (TypeError, ValueError):
            pass
        # HWPX-018: 부모 노드(<hh:head> 등) itemCnt도 일관성 갱신
        try:
            # header_root에서 container의 부모 찾기 — 직접 부모 추적
            for parent in header_root.iter():
                if container in list(parent):
                    if parent.get("itemCnt") is not None:
                        # 부모는 모든 자식 컨테이너의 총합이 아닌 자기 자식 수로 갱신
                        parent.set("itemCnt", str(len(list(parent))))
                    break
        except (TypeError, ValueError):
            pass
    # HWPX-017: 주입 누락 검사 — patch 수와 실제 injected 수 불일치 시 경고
    valid_patches = [p for p in (patches or []) if isinstance(p, dict)
                     and p.get("kind") in container_map
                     and (p.get("definition_xml") or p.get("xml"))]
    if injected != len(valid_patches):
        print(
            f"[converter][warn] header_patch 주입 불일치: 요청={len(valid_patches)} 실제주입={injected} "
            f"(idempotent skip 포함). 동일 id 중복 또는 컨테이너 미존재 가능.",
            file=sys.stderr,
        )
    return injected


def _role_leading_spaces(doc, role, default=0):
    """역할별 본문 prefix 공백 칸수를 style JSON에서 조회."""
    styles = _style_map(doc)
    item = styles.get(role) or {}
    value = item.get("leading_spaces", item.get("leadingSpaces", default))
    try:
        value = int(value)
    except (TypeError, ValueError):
        return default
    return max(value, 0)


def _role_prefix(doc, role, default=0):
    return " " * _role_leading_spaces(doc, role, default)


def _add_role_para(parent, doc, role, text, fallback_pp="0", fallback_cp="0"):
    pp, cp = _role_style(doc, role, fallback_pp, fallback_cp)
    return _add_para(parent, text, pp=pp, cp=cp)


def _resolve_writable_output_path(path, auto_suffix=False):
    """출력 파일에 쓰기 가능한지 검사. 락 상태이고 auto_suffix=True면 _v2, _v3 접미사 자동 부여.

    auto_suffix=False(기본)면 원본 경로 그대로 반환 (open 시점에 OSError 발생 가능).

    HWPX-042 SoR: ``PermissionError`` 뿐 아니라 ``FileNotFoundError``,
    ``IsADirectoryError`` 등 다양한 ``OSError`` 도 친절 메시지의 대상.
    부모 디렉토리 부재(FileNotFoundError)·디렉토리와 동일 이름(IsADirectoryError)·
    파일시스템 readonly 등 모든 쓰기 불가 케이스에서 동일 분기를 사용한다.
    """
    # HWPX-042: 부모 디렉토리 부재 사전 감지 (write 시점 친절 메시지)
    parent_dir = os.path.dirname(os.path.abspath(path)) or "."
    if path and not os.path.exists(path) and not os.path.isdir(parent_dir):
        sys.stderr.write(
            f"[HWPX-042][warning] 출력 경로의 부모 디렉토리가 없습니다: {parent_dir}\n"
            f"  → mkdir -p '{parent_dir}' 후 재실행하거나 --output 으로 다른 경로를 지정하세요.\n"
        )
        return path  # 호출자가 OSError 처리

    if not os.path.exists(path):
        return path
    # 락 검사: 짧게 append 모드로 열어보기
    try:
        with open(path, "ab"):
            pass
        return path  # 쓰기 가능
    except (PermissionError, IsADirectoryError, FileNotFoundError, OSError) as exc:
        # HWPX-042: broad OSError — PermissionError / IsADirectoryError / etc.
        if not auto_suffix:
            sys.stderr.write(
                f"[HWPX-042][warning] 출력 파일 쓰기 불가 ({exc.__class__.__name__}): {path}\n"
                f"  → 파일이 열려 있다면 닫고 재시도, 또는 --auto-suffix 옵션 사용.\n"
            )
            return path  # 호출자가 OSError 친절 메시지로 안내
        # auto_suffix: _v2, _v3, ... 시도
        base, ext = os.path.splitext(path)
        for n in range(2, 100):
            candidate = f"{base}_v{n}{ext}"
            if not os.path.exists(candidate):
                print(f"ℹ 원본 경로 락 — 자동 접미사 적용: {candidate}")
                return candidate
            try:
                with open(candidate, "ab"):
                    pass
                print(f"ℹ 원본 경로 락 — 자동 접미사 적용: {candidate}")
                return candidate
            except (PermissionError, IsADirectoryError, OSError):
                continue
        # HWPX-125 SoR: 99개까지 모두 락이면 timestamp 기반 unique suffix로 fallback
        # (`_20260527_153012` 형태 — 충돌 가능성 사실상 0).
        # 그래도 실패 시 친절 메시지 + sys.exit(2)로 사용자 인지 강제.
        from datetime import datetime
        ts_suffix = datetime.now().strftime("%Y%m%d_%H%M%S")
        ts_candidate = f"{base}_{ts_suffix}{ext}"
        try:
            with open(ts_candidate, "ab"):
                pass
            sys.stderr.write(
                f"[HWPX-125][warning] _v2~_v99 모두 락 — timestamp suffix 적용: {ts_candidate}\n"
                f"  → 동일 출력 경로에 100개 이상의 락된 파일이 누적되었습니다. "
                f"05_final/ 폴더의 오래된 파일을 정리하거나 별도 폴더로 출력하세요.\n"
            )
            return ts_candidate
        except (PermissionError, IsADirectoryError, OSError):
            sys.stderr.write(
                f"[HWPX-125][error] _v2~_v99 + timestamp suffix 모두 실패. 출력 불가.\n"
                f"  → 원인: {path} 부모 폴더에 100건 이상 락된 파일 또는 권한 문제.\n"
                f"  → 해결: 출력 폴더 정리 또는 --output 으로 다른 폴더 지정.\n"
            )
            sys.exit(2)


LARGE_TABLE_ROW_THRESHOLD = 8  # 기본값 — 이 행 수 이상이면 '글자처럼 취급' 해제 + '쪽 경계에서 나눔' 적용

# HWPX-035 SoR: 페이지 텍스트 높이 기반 동적 임계값 계산.
# (의결서) 657호 양식 기준: 페이지 텍스트 영역 약 47,400 HWPUNIT,
# 셀 행 높이 약 1,400 HWPUNIT → 한 페이지에 약 33행 들어감.
# 안전 마진 25% → 임계값 약 8행 (기본값과 일치). 양식별 페이지 높이가 다르면
# _compute_large_table_threshold(doc)로 동적 계산.
_DEFAULT_PAGE_TEXT_HEIGHT = 47400  # HWPUNIT (의결서 657호 기준)
_DEFAULT_ROW_HEIGHT = 1400         # HWPUNIT (cell padding 포함 평균)
_LARGE_TABLE_SAFETY_RATIO = 0.25   # 안전 마진 25%


def _compute_large_table_threshold(doc):
    """HWPX-035: 양식 페이지 텍스트 영역 / 평균 행 높이 * (1 - 안전마진)로 임계값 계산.

    doc["_page_text_height"] 또는 style.json `style.page_text_height_hwpunit`가
    있으면 그것을 사용. 없으면 _DEFAULT_PAGE_TEXT_HEIGHT 폴백.
    """
    if not isinstance(doc, dict):
        return LARGE_TABLE_ROW_THRESHOLD
    page_h = doc.get("_page_text_height")
    if not page_h:
        style = doc.get("style") or {}
        page_h = style.get("page_text_height_hwpunit") or _DEFAULT_PAGE_TEXT_HEIGHT
    row_h = doc.get("_table_row_height") or _DEFAULT_ROW_HEIGHT
    try:
        page_h = float(page_h)
        row_h = float(row_h)
        if row_h <= 0:
            return LARGE_TABLE_ROW_THRESHOLD
        rows_per_page = page_h / row_h
        threshold = int(rows_per_page * (1.0 - _LARGE_TABLE_SAFETY_RATIO))
        return max(threshold, 4)  # 최소 4행 보장
    except (TypeError, ValueError):
        return LARGE_TABLE_ROW_THRESHOLD

# 기본 표 장식 — 그래퍼의 table_SKILL.md 규칙을 컨버터가 기본값으로 사용
# (제2024-657호.hwpx 템플릿의 borderFill/charPr/paraPr ID와 1:1 매핑)
DEFAULT_TABLE_DECORATION = {
    "header_row": True,                     # 첫 행을 헤더로 처리
    "header_borderfill": "21",              # 음영 #E7F4F6 + 하단 DOUBLE_SLIM
    "first_body_borderfill": "14",          # 상단 DOUBLE_SLIM (헤더 경계 매칭)
    "body_borderfill": "2",                 # 모든 면 SOLID 0.12mm
    "last_body_borderfill": "2",            # 마지막 행도 일반 본문 처리
    "table_borderfill": "2",                # 표 전체 외곽
    "header_pp": "43",                      # CENTER 정렬
    "header_cp": "15",                      # SHARED-028: 표 헤더 charPr=15 (skill SoR=맑은고딕 12pt)
    "body_pp": "6",                         # CENTER 정렬
    # SHARED-025: skill SoR=맑은고딕 12pt, 코드 fallback="75"=11pt 맑은고딕(잔존 불일치).
    # 양식별 *_style.json 우선 — 스타일러가 12pt charPr ID를 role_styles["table_body"].cp 로 주입.
    # 양식 미보유 시 본 fallback("75"=11pt) 사용. 12pt 적용 책임은 스타일러 측.
    "body_cp": "75",                        # 11pt 맑은 고딕 (skill SoR=12pt; SHARED-025)
    "column_widths_pct": None,              # None이면 균등 분할
    "minimal": False,                       # True면 장식 없음(레거시 동작)
}


def _resolve_table_decoration(decoration, doc=None):
    """decoration 인자를 기본값과 병합하여 반환.

    HWPX-061 SoR: style.json `borderfill_map` 이 doc 에 있으면 양식별 borderfill
    ID 를 DEFAULT_TABLE_DECORATION 위에 덮어쓰기 우선 적용. 양식 미보유 시 기존
    DEFAULT_TABLE_DECORATION (의결서 657호 1:1 매핑) fallback.

    style.json 스키마 예시:
      "borderfill_map": {
        "header": "21",
        "first_body": "14",
        "body": "2",
        "last_body": "2",
        "table": "2"
      }
    """
    merged = dict(DEFAULT_TABLE_DECORATION)
    # HWPX-061: style.json borderfill_map 조회 (양식별 ID fallback)
    if doc is not None:
        style = (doc.get("_style") or doc.get("style") or {}) if isinstance(doc, dict) else {}
        bf_map = style.get("borderfill_map") or {}
        if isinstance(bf_map, dict):
            _BF_KEY_MAP = {
                "header": "header_borderfill",
                "first_body": "first_body_borderfill",
                "body": "body_borderfill",
                "last_body": "last_body_borderfill",
                "table": "table_borderfill",
            }
            for src, dst in _BF_KEY_MAP.items():
                v = bf_map.get(src)
                if v is not None:
                    merged[dst] = str(v)
    if isinstance(decoration, dict):
        merged.update(decoration)
    return merged


def _resolve_align_pp(deco, role):
    """v16+ IMP-016 — 셀 정렬에 따라 적절한 paraPr ID 반환.

    role: "header" 또는 "body" (data)
    decoration.header_align/data_align == "left"면 본문 LEFT 정렬 pp 사용.
    explicit header_pp/body_pp가 명시되면 그것을 우선 (그래퍼 직접 override).

    HWPX-034 SoR: 양식별 LEFT/CENTER/RIGHT paraPr ID는 양식마다 다르므로
    `deco.get("align_pp_map")` (호출 측이 style.json에서 주입) 우선 사용.
    누락 시에만 (의결서) 657호 샘플에서 검증된 기본값(LEFT=8, CENTER=43/6) 폴백.
    style.json 스키마 예시:
      "align_pp_map": {
        "header": {"left": "8", "center": "43", "right": "44"},
        "body":   {"left": "8", "center": "6",  "right": "7"}
      }
    """
    align_key = "header_align" if role == "header" else "data_align"
    align = (deco.get(align_key) or "").lower()
    # HWPX-034: style.json의 align_pp_map 우선 조회
    align_map = (deco.get("align_pp_map") or {}).get(role) or {}
    # 명시 override (그래퍼 직접 지정) 최우선
    explicit = deco.get("header_pp" if role == "header" else "body_pp")
    if role == "header":
        default_center = "43"
        default_left = align_map.get("left", "8")
        default_right = align_map.get("right", "43")
        if align == "left":
            return align_map.get("left", default_left)
        if align == "right":
            return explicit or align_map.get("right", default_right)
        return explicit or align_map.get("center", default_center)
    else:
        default_center = "6"
        default_left = align_map.get("left", "8")
        default_right = align_map.get("right", "6")
        if align == "left":
            return align_map.get("left", default_left)
        if align == "right":
            return explicit or align_map.get("right", default_right)
        return explicit or align_map.get("center", default_center)


def _cell_style_for_row(deco, ri, row_cnt):
    """행 인덱스에 따라 borderFillIDRef, pp, cp를 반환.

    v15+ IMP-014: pp는 decoration의 align 옵션에 따라 동적 선택.

    HWPX-033 SoR: 표 행 수에 따른 분기.
      - row_cnt == 1 (헤더만 또는 데이터만 1행): header 또는 body 그대로 적용
      - row_cnt == 2 (헤더 1행 + 데이터 1행): 헤더+last_body_borderfill로 표 하단선 명확화
        → 데이터 행을 `first_body`로 두면 표 하단 테두리가 inner-only로 보여 어색함
      - row_cnt >= 3: 기존 분기 유지 (첫 데이터=first_body, 마지막=last_body)
    """
    if deco.get("minimal"):
        return "3", "0", "0"
    body_pp = _resolve_align_pp(deco, "body")
    header_pp = _resolve_align_pp(deco, "header")
    if not deco.get("header_row"):
        return deco["body_borderfill"], body_pp, deco["body_cp"]
    if ri == 0:
        return deco["header_borderfill"], header_pp, deco["header_cp"]
    # HWPX-033: 헤더+데이터 1행만 있는 표 (row_cnt==2) → 데이터 행은 last_body로 처리
    if row_cnt == 2 and ri == 1:
        return deco["last_body_borderfill"], body_pp, deco["body_cp"]
    if ri == 1:
        return deco["first_body_borderfill"], body_pp, deco["body_cp"]
    if ri == row_cnt - 1 and row_cnt >= 3:
        return deco["last_body_borderfill"], body_pp, deco["body_cp"]
    return deco["body_borderfill"], body_pp, deco["body_cp"]


def _compute_col_widths(col_cnt, column_widths_pct):
    """열 너비 비율(%) 리스트를 DOC_TEXT_WIDTH 기반 절대값 리스트로 변환.

    column_widths_pct가 None 또는 길이 불일치면 균등 분할.

    HWPX-032 SoR: 균등 분할 분기에서도 정수 나눗셈 잔여분을 마지막 열에 보정하여
    표 전체 너비가 정확히 DOC_TEXT_WIDTH가 되도록 함 (예: col_cnt=3, DOC_TEXT_WIDTH=41040
    → 41040//3=13680, 13680*3=41040은 일치하지만 col_cnt=7이면 5862*7=41034로 6 부족).
    """
    if not column_widths_pct or len(column_widths_pct) != col_cnt:
        col_w = DOC_TEXT_WIDTH // col_cnt
        widths = [col_w] * col_cnt
        # HWPX-032: 균등 분할 잔여분 마지막 열에 누적
        widths[-1] += DOC_TEXT_WIDTH - sum(widths)
        return widths
    total = float(sum(column_widths_pct))
    if total <= 0:
        col_w = DOC_TEXT_WIDTH // col_cnt
        widths = [col_w] * col_cnt
        # HWPX-032: 폴백 분기에서도 잔여분 보정
        widths[-1] += DOC_TEXT_WIDTH - sum(widths)
        return widths
    widths = [int(DOC_TEXT_WIDTH * (w / total)) for w in column_widths_pct]
    # 반올림 오차 보정 — 마지막 셀에 차이 누적
    diff = DOC_TEXT_WIDTH - sum(widths)
    widths[-1] += diff
    return widths


def _add_table(parent, rows_data, col_count=None, doc=None, decoration=None):
    """<hp:tbl> 표 추가 (셀 병합 없음)

    행 수가 LARGE_TABLE_ROW_THRESHOLD 이상인 표는 자동으로:
    - treatAsChar="0"  (글자처럼 취급 해제)
    - pageBreak="CELL" (쪽 경계에서 나눔 — 행 단위로 쪽 분리)
    을 적용하여 표가 한 쪽을 넘을 때 자연스럽게 이어지도록 한다.
    소규모 표(행 수 < threshold)는 inline(treatAsChar="1")으로 유지한다.

    표 시각 양식(decoration):
    - 기본값: 헤더 음영 #E7F4F6 + 헤더-본문 이중선 + 모든 셀 가운데 정렬
      (그래퍼 table_SKILL.md "2. 공통 표 시각 규칙" 반영)
    - decoration={"minimal": True}을 명시하면 단순 격자 (레거시 동작)
    - decoration={"column_widths_pct": [25, 18, 18, 18, 21]}로 열 너비 비율 지정
    """
    if not rows_data:
        return
    row_cnt = len(rows_data)
    col_cnt = col_count or max(len(r) for r in rows_data)
    deco = _resolve_table_decoration(decoration)
    col_widths = _compute_col_widths(col_cnt, deco.get("column_widths_pct"))
    row_h = 3600

    # HWPX-035: 행 수 기반 인라인/비인라인 판단 — 동적 임계값 우선.
    # style.json에 page_text_height_hwpunit이 있으면 양식별로 임계값 다르게 적용.
    threshold = _compute_large_table_threshold(doc) if doc else LARGE_TABLE_ROW_THRESHOLD
    large = row_cnt >= threshold
    treat_as_char = "0" if large else "1"

    # 표를 감싸는 단락
    p = ET.SubElement(parent, f"{{{HP}}}p")
    p.set("id", _rand_id())
    wrap_pp, wrap_cp = _role_style(doc or {}, "body", "0", "0")
    p.set("paraPrIDRef", wrap_pp)
    p.set("styleIDRef", "0")
    p.set("pageBreak", "0")
    p.set("columnBreak", "0")
    p.set("merged", "0")

    run = ET.SubElement(p, f"{{{HP}}}run")
    run.set("charPrIDRef", wrap_cp)

    tbl = ET.SubElement(run, f"{{{HP}}}tbl")
    tbl.set("id", _rand_id())
    table_bf = "3" if deco.get("minimal") else deco["table_borderfill"]
    # HWPX-115 SoR: repeatHeader는 deco.header_row가 명시적 True일 때만 "1".
    # None/missing/False/0/빈문자열 모두 "0" (헤더 행이 명시적으로 없으면 페이지마다
    # 첫 행이 잘못 반복되는 결함 방지). bool/int 1만 진짜 헤더로 인정.
    hdr_flag = deco.get("header_row")
    repeat_header = (
        "0" if deco.get("minimal")
        else ("1" if hdr_flag is True or hdr_flag == 1 else "0")
    )
    for k, v in {
        "zOrder": "0", "numberingType": "TABLE", "textWrap": "TOP_AND_BOTTOM",
        "textFlow": "BOTH_SIDES", "lock": "0", "dropcapstyle": "None",
        "pageBreak": "CELL", "repeatHeader": repeat_header, "rowCnt": str(row_cnt),
        "colCnt": str(col_cnt), "cellSpacing": "0", "borderFillIDRef": table_bf,
        "noAdjust": "0",
    }.items():
        tbl.set(k, v)

    sz = ET.SubElement(tbl, f"{{{HP}}}sz")
    sz.set("width", str(DOC_TEXT_WIDTH))
    sz.set("widthRelTo", "ABSOLUTE")
    sz.set("height", str(row_h * row_cnt))
    sz.set("heightRelTo", "ABSOLUTE")
    sz.set("protect", "0")

    pos = ET.SubElement(tbl, f"{{{HP}}}pos")
    for k, v in {
        "treatAsChar": treat_as_char, "affectLSpacing": "0", "flowWithText": "1",
        "allowOverlap": "0", "holdAnchorAndSO": "0", "vertRelTo": "PARA",
        "horzRelTo": "COLUMN", "vertAlign": "TOP", "horzAlign": "LEFT",
        "vertOffset": "0", "horzOffset": "0",
    }.items():
        pos.set(k, v)

    for margin_name in ["outMargin", "inMargin"]:
        m = ET.SubElement(tbl, f"{{{HP}}}{margin_name}")
        for d in ["left", "right", "top", "bottom"]:
            m.set(d, "0")

    # HWPX-036 SoR: 비대칭 행 감지 — 어떤 행이 col_cnt보다 짧으면 빈 셀 자동 채움.
    # 작성자/그래퍼가 row 길이를 다르게 작성하면 표가 시각적으로 어색해지므로
    # 부족한 셀은 default placeholder ("-")로 자동 채우고 stderr warning 발행.
    _asymmetric_warnings = []
    for _ri, _row in enumerate(rows_data):
        if isinstance(_row, list) and len(_row) < col_cnt:
            _asymmetric_warnings.append({
                "row_index": _ri,
                "row_len": len(_row),
                "expected": col_cnt,
            })
    if _asymmetric_warnings:
        sys.stderr.write(
            f"[converter][table][warn] 비대칭 표 감지 — row_cnt={row_cnt} col_cnt={col_cnt} "
            f"부족 행={_asymmetric_warnings} → 빈 셀에 '-' 자동 채움 (HWPX-036 SoR)\n"
        )

    for ri in range(row_cnt):
        tr = ET.SubElement(tbl, f"{{{HP}}}tr")
        cell_bf, cell_pp, cell_cp = _cell_style_for_row(deco, ri, row_cnt)
        is_header = (ri == 0 and deco.get("header_row") and not deco.get("minimal"))

        for ci in range(col_cnt):
            # HWPX-036: 빈 셀 자동 채움 — 비대칭 행의 누락 셀은 "-" placeholder
            if ri < len(rows_data) and ci < len(rows_data[ri]):
                text = str(rows_data[ri][ci])
            else:
                text = "-"

            tc = ET.SubElement(tr, f"{{{HP}}}tc")
            for k, v in {
                "name": "", "header": "1" if is_header else "0", "hasMargin": "0",
                "protect": "0", "editable": "0", "dirty": "1",
                "borderFillIDRef": cell_bf,
            }.items():
                tc.set(k, v)

            sub_list = ET.SubElement(tc, f"{{{HP}}}subList")
            for k, v in {
                "id": "", "textDirection": "HORIZONTAL", "lineWrap": "LETTER",
                "vertAlign": "CENTER", "linkListIDRef": "0",
                "linkListNextIDRef": "0", "textWidth": "0",
                "textHeight": "0", "hasTextRef": "0", "hasNumRef": "0",
            }.items():
                sub_list.set(k, v)

            cell_p = ET.SubElement(sub_list, f"{{{HP}}}p")
            cell_p.set("paraPrIDRef", cell_pp)
            cell_p.set("styleIDRef", "0")
            cell_p.set("pageBreak", "0")
            cell_p.set("columnBreak", "0")
            cell_p.set("merged", "0")
            cell_p.set("id", _rand_id())

            cell_run = ET.SubElement(cell_p, f"{{{HP}}}run")
            cell_run.set("charPrIDRef", cell_cp)
            cell_t = ET.SubElement(cell_run, f"{{{HP}}}t")
            cell_t.text = text

            # v16+ IMP-019 정식: 셀 paragraph에 linesegarray 추가 (샘플 표 구조 일치).
            # 한컴이 자동 줄바꿈 시 lineseg 정보를 참조하므로 누락 시 렌더링 결함 발생.
            cell_lsa = ET.SubElement(cell_p, f"{{{HP}}}linesegarray")
            ET.SubElement(cell_lsa, f"{{{HP}}}lineseg",
                textpos="0", vertpos="0", vertsize="2400", textheight="2400",
                baseline="2040", spacing="600",
                horzpos="0", horzsize=str(col_widths[ci] - 282),  # cellMargin 141*2 제외
                flags="393216")

            addr = ET.SubElement(tc, f"{{{HP}}}cellAddr")
            addr.set("colAddr", str(ci))
            addr.set("rowAddr", str(ri))

            span = ET.SubElement(tc, f"{{{HP}}}cellSpan")
            span.set("colSpan", "1")
            span.set("rowSpan", "1")

            cell_sz = ET.SubElement(tc, f"{{{HP}}}cellSz")
            cell_sz.set("width", str(col_widths[ci]))
            cell_sz.set("height", str(row_h))

            # v16+ IMP-019 정식: cellMargin 141 HWPUNIT (≈ 0.5mm) — 샘플 표와 일치.
            # 셀 내부 여백 확보로 자동 줄바꿈 활성화 + 글자 간격 정상화.
            cell_margin = ET.SubElement(tc, f"{{{HP}}}cellMargin")
            for d in ["left", "right", "top", "bottom"]:
                cell_margin.set(d, "141")


def _table_identity(t):
    """표 객체의 canonical id 반환 + id/table_id 미러 정규화 (P-003·HWPX-123 SoR).

    merge_chapter_drafts._normalize_table_identity 와 동일 공식(byte 일치):
      "auto_" + sha256(json.dumps(rows, ensure_ascii=False))[:8].
    그래퍼 patch가 적용된 final이 아니더라도(머지 누락·직접 변환) 컨버터가 자체 정규화하여
    _try_insert_chart_caption 의 source_table_id 매칭이 'table_id'만 보유한 표에서도 동작.
    """
    if not isinstance(t, dict):
        return None
    tid = t.get("id") or t.get("table_id")
    if not tid:
        tid = "auto_" + hashlib.sha256(
            json.dumps(t.get("rows", []), ensure_ascii=False).encode("utf-8")
        ).hexdigest()[:8]
    t.setdefault("id", tid)
    t.setdefault("table_id", tid)
    return tid


def _render_table_object(root, table_obj, doc=None):
    """표 객체를 HWPX section root에 렌더링.

    입력 형식 (HWPX-028 SoR — 의도된 동작):
      - dict 형식: {"title": "...", "rows": [...], "decoration": {...}}  — 권장
      - 단축 list 형식: [[...], [...]] — title/decoration 없음.
        이 경우 title=None, decoration=None이 명시적으로 설정되며 _add_table가
        DEFAULT_TABLE_DECORATION을 적용함. 이는 의도된 fallback 동작이며,
        decoration None이 결함이 아님을 명시.

    HWPX-037: 셀 dict 형식에 ``colspan``/``rowspan`` 키가 포함되어 있어도
    현재 ``_add_table``은 단일 셀로만 렌더링한다. 병합 정보가 감지되면 stderr
    경고를 출력하여 사용자가 의도와 다른 렌더링을 인지하도록 한다.
    """
    if not table_obj:
        return
    if isinstance(table_obj, dict):
        title = table_obj.get("title")
        rows = table_obj.get("rows", [])
        # JSON의 table.decoration이 있으면 우선 사용. 없으면 자동 결정:
        #   - title에 "비교" / "개정 전후" 포함되면 2열 비교표로 본문 가운데 + 헤더 음영 유지
        #   - 그 외 모든 data table은 DEFAULT_TABLE_DECORATION 적용
        decoration = table_obj.get("decoration")
    else:
        # HWPX-028: 단축 list 형식 → decoration=None은 의도된 동작.
        # _add_table 내부에서 DEFAULT_TABLE_DECORATION fallback이 적용됨.
        title = None
        rows = table_obj
        decoration = None
    # v15+ HWPX-088 SoR: rows가 list/tuple이 아니면 silent crash 방지.
    # 작성자/그래퍼가 실수로 rows=dict 또는 rows=str로 보낸 경우 빈 표로 렌더.
    if not isinstance(rows, (list, tuple)):
        sys.stderr.write(
            f"⚠ _render_table_object: rows 타입이 list/tuple이 아님 "
            f"(received: {type(rows).__name__}). 빈 표로 처리. "
            f"title={title!r}. 작성자/그래퍼 산출물 점검 필요.\n"
        )
        rows = []
    # HWPX-037: colspan/rowspan 감지 — 현재 단일 셀로만 렌더링됨을 경고.
    if rows:
        _span_hits = 0
        for _row in rows:
            if not isinstance(_row, (list, tuple)):
                continue
            for _cell in _row:
                if isinstance(_cell, dict) and (
                    int(_cell.get("colspan", 1) or 1) > 1
                    or int(_cell.get("rowspan", 1) or 1) > 1
                ):
                    _span_hits += 1
        if _span_hits:
            _tbl_title = title or "(untitled)"
            sys.stderr.write(
                f"[HWPX-037][warning] table '{_tbl_title}' contains {_span_hits} "
                f"cell(s) with colspan/rowspan; merged cells are NOT rendered "
                f"(rendered as individual cells).\n"
            )
    if title:
        _add_role_para(root, doc or {}, "table_title", f"< {title} >")
    if rows:
        _add_table(root, rows, doc=doc, decoration=decoration)
        _add_role_para(root, doc or {}, "spacer", "")


def _detect_page_text_width(doc):
    """HWPX-029: 양식 template의 secPr에서 페이지 본문 폭 추출.
    추출 실패 시 모듈 상수 DOC_TEXT_WIDTH 사용.

    HWPX 단위: 1/7200 inch (HWPUNIT). 본문 폭 = pageWidth - leftMargin - rightMargin - gutter.
    """
    fallback = DOC_TEXT_WIDTH
    if not isinstance(doc, dict):
        return fallback
    tmpl_files = doc.get("_template_files") or doc.get("template_files") or {}
    sect_b64 = tmpl_files.get("Contents/section0.xml") if isinstance(tmpl_files, dict) else None
    if not sect_b64:
        return fallback
    try:
        section_xml = base64.b64decode(sect_b64).decode("utf-8")
        # 정규식으로 첫 secPr 추출 — XML 파싱 비용 절감
        m_pw = re.search(r'pageWidth="(\d+)"', section_xml) or re.search(r'\bwidth="(\d+)"', section_xml)
        m_lm = re.search(r'\bleft="(\d+)"', section_xml)
        m_rm = re.search(r'\bright="(\d+)"', section_xml)
        m_gt = re.search(r'\bgutter="(\d+)"', section_xml)
        if m_pw:
            pw = int(m_pw.group(1))
            lm = int(m_lm.group(1)) if m_lm else 0
            rm = int(m_rm.group(1)) if m_rm else 0
            gt = int(m_gt.group(1)) if m_gt else 0
            text_width = pw - lm - rm - gt
            if text_width > 1000:  # 합리적 하한
                return text_width
    except (ValueError, AttributeError):
        pass
    return fallback


def _get_section_heading_widths(doc):
    style = doc.get("style") or doc.get("_style") or {}
    table_style = style.get("section_heading_table") or {}
    widths = (
        table_style.get("cell_widths")
        or table_style.get("cellWidths")
        or style.get("section_heading_col_widths")
        or style.get("sectionHeadingColWidths")
    )
    # HWPX-029: 페이지 폭 동적 추출 → widths 합계 조정
    page_text_width = _detect_page_text_width(doc)
    if not widths:
        # 기본 비율 [2800, 900, 나머지]를 페이지 폭에 맞춰 동적 계산
        num_w, gap_w = 2800, 900
        title_w = max(page_text_width - num_w - gap_w, 1000)
        return [num_w, gap_w, title_w]

    try:
        parsed = [int(w) for w in widths]
    except (TypeError, ValueError):
        return [2800, 900, max(page_text_width - 3700, 1000)]

    if len(parsed) != 3 or any(w <= 0 for w in parsed):
        return [2800, 900, max(page_text_width - 3700, 1000)]
    # 합계가 page_text_width를 초과하면 마지막(title) 셀에서 차감하여 자동 조정
    total = sum(parsed)
    if total > page_text_width:
        overflow = total - page_text_width
        if parsed[2] - overflow > 1000:
            parsed[2] -= overflow
        else:
            # 비례 축소
            scale = page_text_width / total
            parsed = [max(int(w * scale), 100) for w in parsed]
    return parsed


def _add_section_heading_table(parent, number, heading, widths=None, doc=None):
    """Level 1 대제목 전용 1×3 표: 남색 번호 셀 + 하단 제목선.

    v18+ 정상화: outer run charPr / inner cell paraPr 는
    style.json role_styles의 front_cover / table_cell 항목에서 조회 (하드코딩 금지).
    style.json이 없으면 기존 "0" 폴백 유지.
    """
    widths = widths or list(DEFAULT_SECTION_HEADING_WIDTHS)
    table_width = sum(widths)
    row_h = 2466

    outer_cp = _role_charpr(doc or {}, "front_cover", "0")

    p = ET.SubElement(parent, f"{{{HP}}}p")
    p.set("id", _rand_id())
    for attr in ["paraPrIDRef", "styleIDRef", "pageBreak", "columnBreak", "merged"]:
        p.set(attr, "0")

    run = ET.SubElement(p, f"{{{HP}}}run")
    run.set("charPrIDRef", outer_cp)

    tbl = ET.SubElement(run, f"{{{HP}}}tbl")
    tbl.set("id", _rand_id())
    for k, v in {
        "zOrder": "0", "numberingType": "TABLE", "textWrap": "TOP_AND_BOTTOM",
        "textFlow": "BOTH_SIDES", "lock": "0", "dropcapstyle": "None",
        "pageBreak": "CELL", "repeatHeader": "0", "rowCnt": "1",
        "colCnt": "3", "cellSpacing": "0", "borderFillIDRef": REPORT_STYLE_IDS["sec_gap_bf"],
        "noAdjust": "0",
    }.items():
        tbl.set(k, v)

    sz = ET.SubElement(tbl, f"{{{HP}}}sz")
    sz.set("width", str(table_width))
    sz.set("widthRelTo", "ABSOLUTE")
    sz.set("height", str(row_h))
    sz.set("heightRelTo", "ABSOLUTE")
    sz.set("protect", "0")

    pos = ET.SubElement(tbl, f"{{{HP}}}pos")
    for k, v in {
        "treatAsChar": "1", "affectLSpacing": "0", "flowWithText": "1",
        "allowOverlap": "0", "holdAnchorAndSO": "0", "vertRelTo": "PARA",
        "horzRelTo": "COLUMN", "vertAlign": "TOP", "horzAlign": "LEFT",
        "vertOffset": "0", "horzOffset": "0",
    }.items():
        pos.set(k, v)

    for margin_name in ["outMargin", "inMargin"]:
        m = ET.SubElement(tbl, f"{{{HP}}}{margin_name}")
        for d in ["left", "right", "top", "bottom"]:
            m.set(d, "0")

    tr = ET.SubElement(tbl, f"{{{HP}}}tr")
    cells = [
        (number, widths[0], REPORT_STYLE_IDS["sec_num_bf"], REPORT_STYLE_IDS["sec_num_cp"]),
        ("", widths[1], REPORT_STYLE_IDS["sec_gap_bf"], "0"),
        (heading, widths[2], REPORT_STYLE_IDS["sec_title_bf"], REPORT_STYLE_IDS["sec_title_cp"]),
    ]
    for ci, (text, width, bf, cp) in enumerate(cells):
        tc = ET.SubElement(tr, f"{{{HP}}}tc")
        for k, v in {
            "name": "", "header": "0", "hasMargin": "0",
            "protect": "0", "editable": "0", "dirty": "1",
            "borderFillIDRef": bf,
        }.items():
            tc.set(k, v)

        sub_list = ET.SubElement(tc, f"{{{HP}}}subList")
        for k, v in {
            "id": "", "textDirection": "HORIZONTAL", "lineWrap": "LETTER",
            "vertAlign": "CENTER", "linkListIDRef": "0",
            "linkListNextIDRef": "0", "textWidth": "0",
            "textHeight": "0", "hasTextRef": "0", "hasNumRef": "0",
        }.items():
            sub_list.set(k, v)

        cell_pp = _role_parapr(doc or {}, "table_cell", "0")
        cell_p = ET.SubElement(sub_list, f"{{{HP}}}p")
        cell_p.set("paraPrIDRef", cell_pp)
        cell_p.set("styleIDRef", "0")
        cell_p.set("pageBreak", "0")
        cell_p.set("columnBreak", "0")
        cell_p.set("merged", "0")
        cell_p.set("id", _rand_id())

        cell_run = ET.SubElement(cell_p, f"{{{HP}}}run")
        cell_run.set("charPrIDRef", cp)
        cell_t = ET.SubElement(cell_run, f"{{{HP}}}t")
        cell_t.text = text

        addr = ET.SubElement(tc, f"{{{HP}}}cellAddr")
        addr.set("colAddr", str(ci))
        addr.set("rowAddr", "0")

        span = ET.SubElement(tc, f"{{{HP}}}cellSpan")
        span.set("colSpan", "1")
        span.set("rowSpan", "1")

        cell_sz = ET.SubElement(tc, f"{{{HP}}}cellSz")
        cell_sz.set("width", str(width))
        cell_sz.set("height", str(row_h))

        cell_margin = ET.SubElement(tc, f"{{{HP}}}cellMargin")
        for d in ["left", "right", "top", "bottom"]:
            cell_margin.set(d, "0")


def _add_border_fill(parent, bid, fill_color=None, bottom_color=None):
    bf = ET.SubElement(parent, f"{{{HH}}}borderFill")
    bf.set("id", str(bid))
    bf.set("threeD", "0")
    bf.set("shadow", "0")
    bf.set("centerLine", "NONE")
    bf.set("breakCellSeparateLine", "0")
    ET.SubElement(bf, f"{{{HH}}}slash", {"type": "NONE", "Crooked": "0", "isCounter": "0"})
    ET.SubElement(bf, f"{{{HH}}}backSlash", {"type": "NONE", "Crooked": "0", "isCounter": "0"})
    for side in ["leftBorder", "rightBorder", "topBorder"]:
        ET.SubElement(bf, f"{{{HH}}}{side}", {"type": "NONE", "width": "0.1 mm", "color": "#000000"})
    bottom_type = "SOLID" if bottom_color else "NONE"
    ET.SubElement(bf, f"{{{HH}}}bottomBorder", {
        "type": bottom_type,
        "width": "0.5 mm" if bottom_color else "0.1 mm",
        "color": bottom_color or "#000000",
    })
    ET.SubElement(bf, f"{{{HH}}}diagonal", {"type": "SOLID", "width": "0.1 mm", "color": "#000000"})
    if fill_color:
        fill = ET.SubElement(bf, f"{{{HC}}}fillBrush")
        ET.SubElement(fill, f"{{{HC}}}winBrush", {"faceColor": fill_color, "hatchColor": "#000000", "alpha": "0"})


def _patch_report_header(template_files):
    """보고서 템플릿 header.xml에 대제목 색상/문자 스타일을 보강."""
    header_xml = base64.b64decode(template_files["Contents/header.xml"]).decode("utf-8")
    root = ET.fromstring(header_xml)

    cps = root.find(f".//{{{HH}}}charProperties")
    base_cp = root.find(f".//{{{HH}}}charPr[@id='0']")
    if cps is not None and base_cp is not None and root.find(f".//{{{HH}}}charPr[@id='{REPORT_STYLE_IDS['sec_num_cp']}']") is None:
        sec_num = copy.deepcopy(base_cp)
        sec_num.set("id", REPORT_STYLE_IDS["sec_num_cp"])
        sec_num.set("height", "1500")
        sec_num.set("textColor", "#FFFFFF")
        sec_num.append(ET.Element(f"{{{HH}}}bold"))
        cps.append(sec_num)

        sec_title = copy.deepcopy(base_cp)
        sec_title.set("id", REPORT_STYLE_IDS["sec_title_cp"])
        sec_title.set("height", "1600")
        sec_title.set("textColor", "#000000")
        cps.append(sec_title)
        cps.set("itemCnt", str(len(cps)))

    bfs = root.find(f".//{{{HH}}}borderFills")
    if bfs is not None and root.find(f".//{{{HH}}}borderFill[@id='{REPORT_STYLE_IDS['sec_num_bf']}']") is None:
        _add_border_fill(bfs, REPORT_STYLE_IDS["sec_num_bf"], fill_color="#003366")
        _add_border_fill(bfs, REPORT_STYLE_IDS["sec_gap_bf"], bottom_color="#000000")
        _add_border_fill(bfs, REPORT_STYLE_IDS["sec_title_bf"], bottom_color="#000000")
        _add_border_fill(bfs, REPORT_STYLE_IDS["title_bf"], fill_color="#DFEAF5", bottom_color="#000000")
        bfs.set("itemCnt", str(len(bfs)))

    patched = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    template_files = dict(template_files)
    template_files["Contents/header.xml"] = base64.b64encode(patched).decode("ascii")
    return template_files


def _apply_style_header_patch(template_files, doc):
    """style.json header_patch[] 명세를 양식 header.xml에 주입 (v18+).

    스타일러가 양식 header.xml에 없는 charPr/paraPr/borderFill 신규 등록을 요구할 때
    본 함수가 template_files dict 내 base64 header.xml을 풀어 적용 후 재인코딩.

    style_doc:
      doc["style"]["header_patch"] = [
        {"kind": "charPr", "new_id": "200", "definition_xml": "<hh:charPr id=\"200\" .../>"},
        ...
      ]
    """
    if not template_files or not isinstance(doc, dict):
        return template_files
    style = doc.get("style") or doc.get("_style") or {}
    patches = list(style.get("header_patch") or style.get("headerPatch") or [])
    # SHARED-001 + SHARED-009: style_hint 누락 role의 dynamic patch 통합
    dyn_patches = doc.get("_dynamic_role_patches") or []
    if dyn_patches:
        patches.extend(dyn_patches)
    if not patches:
        return template_files
    header_b64 = template_files.get("Contents/header.xml")
    if not header_b64:
        return template_files
    try:
        header_xml = base64.b64decode(header_b64).decode("utf-8")
        root = ET.fromstring(header_xml)
    except (ValueError, ET.ParseError):
        return template_files
    injected = _apply_header_patch(root, patches)
    if injected == 0:
        return template_files
    patched = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    template_files = dict(template_files)
    template_files["Contents/header.xml"] = base64.b64encode(patched).decode("ascii")
    print(f"   ℹ header_patch 주입: {injected}건")
    return template_files


# ═══════════════════════════════════════════════════════════════
# 템플릿 로딩
# ═══════════════════════════════════════════════════════════════

def _load_template_from_hwpx(path):
    template = {}
    # HWPX-093: Preview/PrvImage.png 등 양식의 미리보기 이미지는 다음 이유로 제외함.
    #   1) 양식의 미리보기 이미지가 새 본문에 부적합 (사용자 혼동)
    #   2) 한컴 한글이 .hwpx 열 때 Preview 파일이 없으면 첫 페이지를 자동 생성함
    #   3) 결과 파일 크기 감소
    # 운영자가 Preview 보존이 필요하면 RENDER_PRESERVE_PREVIEW=1 환경변수 지정.
    _PREVIEW_SKIP_PATTERNS = ("Preview/", "PrvImage")
    _preserve_preview = os.environ.get("RENDER_PRESERVE_PREVIEW", "").strip() in ("1", "true", "yes")
    # HWPX-106: 큰 BinData(>1MB)는 base64 인코딩으로 메모리 폭주 위험.
    # streaming 처리 — 1MB 초과 파일은 tempfile에 binary 그대로 저장하고
    # template[name]에는 메타 marker(__streaming_path__:<temp_path>)만 저장.
    # 출력 시 _write_template_entry(name, value)가 marker를 감지해 직접 zip에 stream copy.
    _STREAMING_THRESHOLD = int(os.environ.get("TEMPLATE_STREAMING_THRESHOLD_BYTES", "1048576"))  # 1MB
    _streaming_temp_paths = []  # 정리용
    with zipfile.ZipFile(path, "r") as zf:
        for info in zf.infolist():
            name = info.filename
            if name.endswith("/"):
                continue
            # HWPX-093: 양식 Preview/PrvImage.png 제외 (보존 옵션이 명시되지 않은 경우)
            if not _preserve_preview and any(p in name for p in _PREVIEW_SKIP_PATTERNS):
                continue
            # HWPX-106: 파일 크기가 임계값을 초과하면 streaming 모드로 처리
            if info.file_size > _STREAMING_THRESHOLD:
                try:
                    import tempfile as _tempfile
                    fd, tmp_path = _tempfile.mkstemp(prefix="hwpx_stream_", suffix=".bin")
                    with os.fdopen(fd, "wb") as out_f, zf.open(name) as in_f:
                        # 64KB chunked copy — 메모리에 한 번에 로드하지 않음
                        while True:
                            chunk = in_f.read(65536)
                            if not chunk:
                                break
                            out_f.write(chunk)
                    template[name] = f"__streaming_path__:{tmp_path}"
                    _streaming_temp_paths.append(tmp_path)
                except Exception as _exc:
                    sys.stderr.write(
                        f"⚠ HWPX-106 streaming 처리 실패({name}, {info.file_size} bytes): {_exc}. "
                        f"base64 fallback으로 전체 메모리 로드.\n"
                    )
                    template[name] = base64.b64encode(zf.read(name)).decode("ascii")
            else:
                template[name] = base64.b64encode(zf.read(name)).decode("ascii")
    if _streaming_temp_paths:
        template["__streaming_temp_paths__"] = _streaming_temp_paths
    required = {"mimetype", "Contents/header.xml", "Contents/section0.xml", "Contents/content.hpf"}
    missing = required - set(template)
    if missing:
        raise RuntimeError(f"template HWPX is missing required files: {', '.join(sorted(missing))}")
    # HWPX-016 (+HWPX-019/020 통합): 양식의 BinData 스캔 → 차트가 사용할 다음 image-id 결정
    used_ids = set()
    try:
        header_b64 = template.get("Contents/header.xml")
        if header_b64:
            header_xml = base64.b64decode(header_b64).decode("utf-8")
            hroot = ET.fromstring(header_xml)
            # binItem id 수집 (hh:binDataList / hh:binItem)
            for bin_item in hroot.iter():
                if bin_item.tag.endswith("}binItem") or bin_item.tag == "binItem":
                    bid = bin_item.get("id") or bin_item.get("ID")
                    if bid and bid.isdigit():
                        used_ids.add(int(bid))
        # content.hpf의 manifest item id도 수집 (image-N 형태)
        hpf_b64 = template.get("Contents/content.hpf")
        if hpf_b64:
            hpf_xml = base64.b64decode(hpf_b64).decode("utf-8")
            for m in re.finditer(r'\bid="image[-_]?(\d+)"', hpf_xml):
                used_ids.add(int(m.group(1)))
    except (ValueError, ET.ParseError):
        pass
    next_image_id = (max(used_ids) + 1) if used_ids else 1
    template["__next_image_id__"] = next_image_id
    template["__used_bin_ids__"] = sorted(used_ids)

    # HWPX-097: 양식 header.xml에 charPr id=0 / paraPr id=0 존재 검증.
    # 양식 컨버터 코드의 fallback("0")이 안전하게 동작하려면 양식이 id=0 슬롯을 정의해야 함.
    # 미존재 시 stderr warning + template["__needs_default_charpr__"]/__needs_default_parapr__ 플래그
    # 를 세워 _apply_style_header_patch에서 자동 신규 생성하도록 알림.
    try:
        header_b64 = template.get("Contents/header.xml")
        if header_b64:
            header_xml = base64.b64decode(header_b64).decode("utf-8")
            hroot = ET.fromstring(header_xml)
            charpr_ids = set()
            parapr_ids = set()
            for el in hroot.iter():
                tag = el.tag.split("}", 1)[-1] if "}" in el.tag else el.tag
                if tag == "charPr":
                    cid = el.get("id")
                    if cid is not None:
                        charpr_ids.add(str(cid))
                elif tag == "paraPr":
                    pid = el.get("id")
                    if pid is not None:
                        parapr_ids.add(str(pid))
            if "0" not in charpr_ids:
                sys.stderr.write(
                    f"⚠ HWPX-097: 양식 header.xml에 charPr id=0 미정의. "
                    f"존재 IDs={sorted(charpr_ids)[:10]}. fallback charPr 자동 생성 필요.\n"
                )
                template["__needs_default_charpr__"] = True
            if "0" not in parapr_ids:
                sys.stderr.write(
                    f"⚠ HWPX-097: 양식 header.xml에 paraPr id=0 미정의. "
                    f"존재 IDs={sorted(parapr_ids)[:10]}. fallback paraPr 자동 생성 필요.\n"
                )
                template["__needs_default_parapr__"] = True
    except (ValueError, ET.ParseError) as exc:
        sys.stderr.write(f"⚠ HWPX-097 cp/pp=0 검증 실패 (header.xml 파싱 오류): {exc}\n")

    return template


def _load_template(doc_type="서면보고", template_hwpx=""):
    """검증된 base64 템플릿 로드"""
    if template_hwpx:
        return _load_template_from_hwpx(template_hwpx)

    if doc_type == "보도자료":
        from press_template import PRESS_TEMPLATE
        return PRESS_TEMPLATE
    else:
        from report_template import REPORT_TEMPLATE
        return _patch_report_header(REPORT_TEMPLATE)


def _para_text_and_children(item):
    if isinstance(item, dict):
        text = item.get("text") or item.get("content") or item.get("paragraph") or ""
        children = item.get("subparagraphs") or item.get("children") or []
        return text, children
    return item, []


def _resolve_memo_author(provenance_list, agent_notes_list):
    """SHARED-050: provenance + agent_notes에서 메모 author를 동적 결정.

    우선순위: collector (provenance) > author (agent_notes). dedup 후 순서 보존.
    다중 author이면 콤마 구분(최대 3개). 빈 입력은 'system' 반환.
    하드코딩 'Researcher' default 차단.
    """
    authors = []
    for p in (provenance_list or []):
        if isinstance(p, dict):
            v = p.get("collector") or p.get("_author")
            if v:
                authors.append(str(v))
    for n in (agent_notes_list or []):
        if isinstance(n, dict):
            v = n.get("author")
            if v:
                authors.append(str(v))
    if not authors:
        return "system"
    # dedup 유지 순서
    seen = set()
    unique = []
    for a in authors:
        if a not in seen:
            seen.add(a)
            unique.append(a)
    return ", ".join(unique[:3]) if len(unique) > 1 else unique[0]


def _maybe_inject_memo(p_elem, item, doc):
    """item이 dict이고 _memo_id가 있으면 paragraph에 hp:memo 삽입 (v12+ provenance).

    SHARED-003: trace_notes[i].provenance에서 _worst_trust_color()로 메모 색상 산출 후 전달.
    SHARED-050: author는 _resolve_memo_author()로 trace+agent_notes 기반 동적 결정.
    """
    if p_elem is None or not isinstance(item, dict):
        return
    memo_id = item.get("_memo_id")
    if not memo_id:
        return
    trace = (doc or {}).get("_provenance_trace_notes") or []
    if 1 <= memo_id <= len(trace):
        entry = trace[memo_id - 1]
        prov_list = entry.get("provenance") or []
        color = _worst_trust_color(prov_list)
        # SHARED-050: author 동적 결정 (item의 agent_notes 우선 + trace의 provenance collector)
        agent_notes_list = item.get("agent_notes") or []
        resolved_author = _resolve_memo_author(prov_list, agent_notes_list)
        _inject_hp_memo_to_paragraph(
            p_elem,
            memo_id,
            entry.get("memo_text", ""),
            author=resolved_author,
            doc=doc,
            color=color,
        )


def _render_attached_table(root, item, doc):
    """단락(paragraph/subparagraph)에 부착된 단일 table 렌더 (ORCH 단락부착표 fix).

    _render_paragraphs가 text/children만 출력하고 item['table']을 무시하던 한계 해소
    → ch02 성과지표·T-01 사업개요처럼 sections[].paragraphs[].table 에 붙은 표가
    HWPX 본문에 아예 누락되던 문제(=그래퍼 decoration도 무용) 해결.
    표 decoration(그래퍼 patch 적용분)은 _render_table_object가 그대로 반영하며,
    캡션 매칭은 _table_identity(id 또는 table_id, 없으면 auto_<sha8>)로 수행.
    """
    if not isinstance(item, dict):
        return
    tbl = item.get("table")
    if isinstance(tbl, dict):
        _add_role_para(root, doc, "spacer", "")
        _render_table_object(root, tbl, doc=doc)
        _try_insert_chart_caption(root, doc, _table_identity(tbl))


def _render_paragraphs(root, paragraphs, primary_bullet=BULLET_L1, child_bullet=BULLET_L2, doc=None):
    doc = doc or {}
    for item in paragraphs:
        text, children = _para_text_and_children(item)
        if text:
            role = "body_sub" if primary_bullet == BULLET_L2 else "body"
            prefix = _role_prefix(doc, role)
            p_elem = _add_role_para(root, doc, role, f"{prefix}{primary_bullet} {_strip(text)}")
            _maybe_inject_memo(p_elem, item, doc)
        _render_attached_table(root, item, doc)  # ORCH-fix: paragraphs[].table
        for child in children:
            child_text, grand_children = _para_text_and_children(child)
            if child_text:
                prefix = _role_prefix(doc, "body_sub")
                p_elem = _add_role_para(root, doc, "body_sub", f"{prefix}{child_bullet} {_strip(child_text)}")
                _maybe_inject_memo(p_elem, child, doc)
            _render_attached_table(root, child, doc)  # ORCH-fix: subparagraphs[].table
            for grand_child in grand_children:
                grand_text, _ = _para_text_and_children(grand_child)
                if grand_text:
                    prefix = _role_prefix(doc, "body_sub")
                    p_elem = _add_role_para(root, doc, "body_sub", f"{prefix}{child_bullet} {_strip(grand_text)}")
                    _maybe_inject_memo(p_elem, grand_child, doc)
                _render_attached_table(root, grand_child, doc)  # ORCH-fix: 3단 부착 표


def _render_subparagraphs(root, section, doc=None):
    _render_paragraphs(root, section.get("subparagraphs", []), primary_bullet=BULLET_L2, child_bullet=BULLET_L2, doc=doc)


# ─── 메모성 주석(SSOT 출처 등) 식별 정규식 ───
# 본문 출력 대상이 아닌 "시스템 출처 메모" 패턴
SSOT_NOTE_PATTERNS = [
    re.compile(r"^\s*※?\s*SSOT\s*출처\s*[:：]"),
    re.compile(r"^\s*※?\s*출처\s*[:：][\sA-Za-z_][\w_,\s()]+$"),  # ※ 출처: 영문 식별자만 나열
]

# 본문 단락 끝에 붙어 있는 "(출처: ssot_key)" 형태를 제거하기 위한 정규식
# 예: "...시행 시점: 2024년 1월(출처: income_criteria_repeal_overview)."
# SHARED-014 + P-028 + HWPX-031: 한글 ssot_key 매칭 지원 — 예: (출처: 통계_2024_출산율)
# 첫 글자도 한글/영문 모두 허용, 후속 글자는 `[\w가-힣]` 패턴 + 콤마 다중 키 지원.
# HWPX-031 SoR (검증 완료): 본 정규식이 한글 키를 정확히 매칭함을 확인 — `\w`가
# Python re의 기본 (UNICODE 플래그가 default ON) 상태에서 한글을 포함하므로
# `[\w가-힣]`는 한글·영문·숫자·_ 모두 매칭. 추가 변경 없음.
INLINE_SSOT_TRAIL_RE = re.compile(
    r"\s*\(출처\s*[:：]\s*((?:[a-zA-Z가-힣][\w가-힣]*)(?:\s*,\s*[a-zA-Z가-힣][\w가-힣]*)*)\s*\)\s*\.?\s*$"
)


def _is_ssot_trace_note(text):
    """본문에 출력하지 않고 메모(메타)로 분리할 출처 주석인지 판정."""
    if not text:
        return False
    for pat in SSOT_NOTE_PATTERNS:
        if pat.match(text):
            return True
    # ※ 출처: ... ssot_xxx 형태 (영문 식별자 다수 포함)
    stripped = text.lstrip()
    if stripped.startswith("※ 출처:") or stripped.startswith("※출처:"):
        body = stripped.split(":", 1)[1] if ":" in stripped else ""
        if body and not re.search(r"[가-힣]", body):
            return True
    return False


def _strip_inline_ssot_trail(text):
    """본문 끝의 (출처: ssot_key) 부분만 제거하고 본문은 유지.

    반환: (cleaned_text, extracted_ssot_keys_or_None)
    """
    if not text:
        return text, None
    m = INLINE_SSOT_TRAIL_RE.search(text)
    if not m:
        return text, None
    cleaned = text[:m.start()].rstrip()
    # 본문이 마침표로 끝나도록 보정
    if cleaned and not cleaned.endswith((".", "·", "음", "함", "임", "임.", "음.", "함.")):
        cleaned = cleaned + "."
    return cleaned, m.group(1)


def _collect_ssot_trace_notes(doc):
    """전체 doc에서 SSOT 출처 메모를 수집해 별도 메타 리스트로 반환.

    1) notes 중 SSOT 출처만 담은 항목은 통째로 분리
    2) notes·paragraphs·subparagraphs 본문 끝의 "(출처: ssot_key)" 부분만 제거하고 ssot_key는 trace로 분리

    HWPX-126 SoR: idempotent 보장. doc dict in-place mutate를 두 번 수행하면
    이미 분리된 system_notes를 재처리하거나 trail이 제거된 본문에서 빈 ssot_key를
    재추출하는 결함이 발생할 수 있다. ``doc["_ssot_trace_collected"]`` 플래그로
    재호출 시 캐시된 결과를 반환하여 in-place 부수효과를 단 1회로 제한한다.
    """
    # HWPX-126: idempotent skip — 이미 수집됐으면 캐시 반환
    if isinstance(doc, dict) and doc.get("_ssot_trace_collected"):
        return doc.get("_ssot_trace_cache", [])

    trace = []

    def _process_text(text, path, kind):
        """본문 텍스트에서 (출처: ssot_key) trailing 부분만 제거하고 trace 적립."""
        if not text:
            return text
        cleaned, keys = _strip_inline_ssot_trail(text)
        if keys:
            trace.append({
                "section": " > ".join(path) if path else "",
                "kind": f"{kind}_inline_trail",
                "ssot_keys": [k.strip() for k in keys.split(",")],
                "original_text": text.strip(),
                "cleaned_text": cleaned.strip(),
            })
        return cleaned

    def _walk_paragraph(p, path):
        """paragraph(dict 또는 str)의 본문·하위 항목에서 trailing 출처 제거."""
        if isinstance(p, str):
            return _process_text(p, path, "paragraph")
        if isinstance(p, dict):
            for key in ("text", "content", "paragraph"):
                if key in p and isinstance(p[key], str):
                    p[key] = _process_text(p[key], path, "paragraph")
            for child_key in ("subparagraphs", "children"):
                if child_key in p and isinstance(p[child_key], list):
                    p[child_key] = [_walk_paragraph(c, path) for c in p[child_key]]
        return p

    def _walk(section, path):
        # 1) system_notes는 무조건 trace로 분리하고 본문에서 제거 (v7~)
        # HWPX-030 SoR: 한글 키 alias 지원. 작성자/수정자가 "시스템주석"으로
        # 표기한 경우도 동일 분리. 우선순위: system_notes > systemNotes > 시스템주석.
        sys_notes = (
            section.get("system_notes")
            or section.get("systemNotes")
            or section.get("시스템주석")
            or []
        )
        for sn in sys_notes:
            sn_text = sn if isinstance(sn, str) else (sn.get("text", "") if isinstance(sn, dict) else "")
            if sn_text:
                trace.append({
                    "section": " > ".join(path) if path else "",
                    "kind": "system_note",
                    "text": sn_text.strip(),
                })
        # 본문에 노출되지 않도록 키 제거 (3개 alias 모두 pop)
        for k in ("system_notes", "systemNotes", "시스템주석"):
            if k in section:
                section.pop(k, None)

        # 2) notes 분리 (기존 동작 유지 — backward compatibility)
        notes = section.get("notes", [])
        kept = []
        for note in notes:
            text = note if isinstance(note, str) else (note.get("text", "") if isinstance(note, dict) else "")
            if _is_ssot_trace_note(text):
                trace.append({
                    "section": " > ".join(path) if path else "",
                    "kind": "note_full",
                    "text": text.strip(),
                })
            else:
                # note 본문에 trailing (출처: xxx)가 있으면 분리
                cleaned = _process_text(text, path, "note")
                if isinstance(note, str):
                    kept.append(cleaned if cleaned else note)
                else:
                    note["text"] = cleaned if cleaned else text
                    kept.append(note)
        if isinstance(notes, list):
            section["notes"] = kept

        # 2) paragraphs / subparagraphs 본문 trailing 분리
        for key in ("paragraphs", "subparagraphs"):
            arr = section.get(key)
            if isinstance(arr, list):
                section[key] = [_walk_paragraph(p, path) for p in arr]

        for sub in section.get("subsections", []) or []:
            _walk(sub, path + [sub.get("heading", "")])

    for s in doc.get("sections", []):
        _walk(s, [s.get("heading", "")])
    # HWPX-126: idempotent cache — 다음 호출 시 _walk 재실행 skip
    if isinstance(doc, dict):
        doc["_ssot_trace_collected"] = True
        doc["_ssot_trace_cache"] = trace
    return trace


# ─── provenance 메모 처리 (v12+ 리서처 연계) ───────────────────────
#
# 각 본문 단위(dict 형태의 paragraph/subparagraph/note/conclusion 등)에 첨부된
# `provenance[]` 배열을 수집하여:
#   1) 본문 텍스트 끝에 `※(출처 #N)` 인라인 마커를 추가 (한글 본문에 즉시 표시)
#   2) `_provenance_trace_notes` 메타에 #N별 전체 출처 정보 적재
#   3) 출력 시 `<output>_provenance_trace.json` 메타 파일로 보존
#
# HWPX 정식 `<hp:memo>` 삽입은 한컴 OWPML 스펙 추가 검증이 필요하므로 단계적 도입.
# 현재 구현은 메모 마커 + 메타 파일로 사용자 검증이 100% 가능하도록 보장.

_TRUST_RANK = {"verified": 0, "official": 1, "secondary": 2, "tertiary": 3}


def _trust_priority(level):
    return _TRUST_RANK.get((level or "").lower(), 9)


# ─── SHARED-003: trust_level → 메모 색상 SoR (P-001 4등급 + legacy/needs_*) ───
# source_trust_levels.md §"등급과 컨버터 메모 색상"과 동기화.
_TRUST_LEVEL_COLORS = {
    "verified": "0,128,0",                  # 녹색 — 안전
    "primary": "0,102,204",                 # 파랑 — 공식
    "official": "0,102,204",                # legacy 별칭(primary와 동일)
    "secondary": "255,153,0",               # 주황 — 주의
    "tertiary": "204,0,0",                  # 빨강 — 인용 재검토
    "needs_check": "128,128,128",           # 회색 — 확인 필요
    "needs_user_confirmation": "128,0,128", # 보라 — 사용자 결정 대기
}

# 메모 색상 산출 우선순위(낮을수록 안전, 큰 값일수록 위험/보라)
_TRUST_COLOR_ORDER = {
    "verified": 4,
    "primary": 3,
    "official": 3,
    "secondary": 2,
    "tertiary": 1,
    "needs_check": 0,
    "needs_user_confirmation": -1,
}


def _worst_trust_color(provenance_list):
    """provenance[] 중 최저 trust_level의 메모 색 RGB 문자열을 반환.

    SHARED-003: 컨버터가 hp:memo 삽입 시 사용. trust_level 기준 가장 위험한
    수준(=order 값이 가장 작거나 needs_user_confirmation)을 채택.
    빈 리스트면 검정(0,0,0) 폴백.
    """
    if not provenance_list:
        return "0,0,0"
    worst_key = "verified"
    for p in provenance_list:
        tl = (p.get("trust_level") if isinstance(p, dict) else None) or "tertiary"
        tl_norm = str(tl).lower()
        if _TRUST_COLOR_ORDER.get(tl_norm, 99) < _TRUST_COLOR_ORDER.get(worst_key, 99):
            worst_key = tl_norm
    return _TRUST_LEVEL_COLORS.get(worst_key, "0,0,0")


def _normalize_provenance_entry(p, doc=None):
    """provenance 1건을 표준 키로 정규화.

    P-017 SoR: evidence_excerpt 최대 400자. 초과 시 …로 truncate, 원본은
    doc["_provenance_full"][source_id] = {evidence_excerpt, ...}에 메모리 누적되어
    변환 종료 시 `*_provenance_full.json`으로 저장됨.
    """
    if not isinstance(p, dict):
        return None
    original_excerpt = p.get("evidence_excerpt") or ""
    if len(original_excerpt) > 400:
        truncated = original_excerpt[:400] + "…"
        if doc is not None:
            full_store = doc.setdefault("_provenance_full", {})
            sid = p.get("source_id") or ""
            ssot = p.get("ssot_key") or ""
            key = f"{sid}::{ssot}" if ssot else sid
            full_store[key] = {
                "source_id": sid,
                "ssot_key": ssot,
                "evidence_excerpt_full": original_excerpt,
                "evidence_excerpt_truncated": truncated,
                "original_length": len(original_excerpt),
            }
    else:
        truncated = original_excerpt
    return {
        "type": p.get("type") or ("external" if p.get("external_url") else "local"),
        "source_id": p.get("source_id") or "",
        "local_path": p.get("local_path") or "",
        "local_anchor": p.get("local_anchor") or "",
        "external_url": p.get("external_url") or "",
        "external_fetched_at": p.get("external_fetched_at") or "",
        "external_sha256": p.get("external_sha256") or "",
        "trust_level": p.get("trust_level") or "tertiary",
        "publisher": p.get("publisher") or "",
        "reference_date": p.get("reference_date") or "",
        "evidence_excerpt": truncated,
        "ssot_key": p.get("ssot_key") or "",
        "note": p.get("note") or "",
    }


# ──────────────────────────────────────────────────────────────────
# SoR: 01_Agent설정/_shared/hp_memo_skill.md §1.2 Kind SoR Table
# 본 사전 변경 시 SoR 표 + _shared/append_agent_note.py의 _KIND_AUTHORS/_KIND_DEFAULT_SEVERITY 동기화 필수
# P-023 + SHARED-013: 단일 SoR 위반 시 fixer 재라운드 트리거
# ──────────────────────────────────────────────────────────────────
_KIND_LABELS = {
    "provenance": "출처",
    "agent_note": "메모",
    "review": "리뷰",
    "factcheck": "팩트체크",
    "quality": "품질검수",
    "revision": "정제",
    "chart": "차트",
    "writer_question": "확인 필요",
}


def _kind_label(kind):
    """한국어 라벨 fallback default='기타'."""
    return _KIND_LABELS.get(kind, "기타")

_SEVERITY_RANK = {"info": 0, "warning": 1, "blocking": 2}


def _format_provenance_memo_text(prov_list, memo_no, agent_notes=None):
    """provenance + agent_notes를 한글에서 메모 열었을 때 보일 텍스트로 직렬화.

    한 paragraph에 출처와 다른 에이전트 메모가 함께 있으면 단일 메모로 통합.

    HWPX-116 SoR: agent_notes 직렬화 순서는 결정적(deterministic)이어야 함.
    라운드별 누적 시 작성 순서(JSON 배열 순서)가 보존되지 않으면 동일 입력에
    대해 매번 다른 출력이 나와 검수가 어려움. 정렬 키:
      (kind 우선순위, round_id, ts, author).
    """
    prov_list = prov_list or []
    agent_notes = list(agent_notes or [])
    # HWPX-116: agent_notes를 결정적 순서로 정렬
    _KIND_ORDER = {
        "factcheck": 0, "review": 1, "revision": 2, "quality": 3,
        "chart": 4, "writer_question": 5, "provenance": 6, "agent_note": 7,
    }
    def _sort_key(n):
        return (
            _KIND_ORDER.get(n.get("kind") or "agent_note", 99),
            n.get("round_id") or "",
            n.get("ts") or "",
            n.get("author") or "",
        )
    agent_notes.sort(key=_sort_key)
    n_prov = len(prov_list)
    n_notes = len(agent_notes)
    if n_prov == 0 and n_notes == 0:
        return ""

    header_parts = []
    if n_prov:
        header_parts.append(f"출처 {n_prov}건")
    if n_notes:
        header_parts.append(f"코멘트 {n_notes}건")
    lines = [f"[메모 #{memo_no}] " + " · ".join(header_parts)]

    if n_prov:
        lines.append("")
        lines.append("▣ 출처")
        for i, p in enumerate(prov_list, 1):
            publisher = p.get("publisher") or "(발행기관 미확인)"
            ref = p.get("reference_date") or "(기준일 미확인)"
            lines.append(f"  ── {i}/{n_prov} · trust={p.get('trust_level')} · {publisher}({ref})")
            # SHARED-049: 빈 local_path를 "로컬: " 빈 출력하지 않고 type 기반 명시 메시지로 대체
            _ptype = (p.get("type") or "").lower()
            _lp = p.get("local_path") or ""
            if _lp:
                anchor = f":{p['local_anchor']}" if p.get("local_anchor") else ""
                lines.append(f"  로컬: {_lp}{anchor}")
            elif _ptype in ("local",) and not p.get("external_url"):
                # type=local인데 local_path 누락 — self-violation 경고
                lines.append("  로컬 경로 누락 — 외부 확인 필요(provenance_schema.md SHARED-049)")
            elif _ptype == "unknown":
                lines.append("  출처 미확정(type=unknown) — 리서처 호출 권고")
            if p.get("external_url"):
                ts = p.get("external_fetched_at") or ""
                # SHARED-038: sha256 prefix 24자 + `…` 명시(prefix24 라벨로 전체 vs prefix 구분).
                # 전체 sha256은 *_provenance_full.json 또는 external_sources_inventory.json 참조.
                sha_full = p.get("external_sha256") or ""
                sha_display = f"{sha_full[:24]}…" if len(sha_full) > 24 else sha_full
                extras = []
                if ts:
                    extras.append(f"fetched={ts}")
                if sha_display:
                    extras.append(f"sha256(prefix24)={sha_display}")
                tail = f" ({', '.join(extras)})" if extras else ""
                lines.append(f"  외부: {p['external_url']}{tail}")
            if p.get("evidence_excerpt"):
                lines.append(f"  발췌: \"{p['evidence_excerpt']}\"")
            if p.get("ssot_key"):
                lines.append(f"  SSOT: {p['ssot_key']}")
            if p.get("note"):
                lines.append(f"  주: {p['note']}")

    for an in agent_notes:
        kind = an.get("kind") or "agent_note"
        label = _kind_label(kind)
        author = an.get("author") or "(미상)"
        ts = an.get("ts") or ""
        sev = an.get("severity") or "info"
        lines.append("")
        head = f"▣ {label} ({author}"
        if ts:
            head += f", {ts}"
        head += ")"
        lines.append(head)
        for body_line in (an.get("text") or "").split("\n"):
            lines.append(f"  {body_line}")
        lines.append(f"  severity: {sev}")
        refs = an.get("refs") or {}
        if refs:
            ref_parts = []
            for k, v in refs.items():
                if isinstance(v, list):
                    ref_parts.append(f"{k}=[{','.join(map(str, v))}]")
                else:
                    ref_parts.append(f"{k}={v}")
            lines.append(f"  refs: {' '.join(ref_parts)}")
    return "\n".join(lines)


def _severity_priority(sev):
    return _SEVERITY_RANK.get((sev or "info").lower(), 0)


def _normalize_agent_note(n):
    if not isinstance(n, dict):
        return None
    if not (n.get("text") or "").strip():
        return None
    result = {
        "kind": n.get("kind") or "agent_note",
        "author": n.get("author") or "",
        "ts": n.get("ts") or "",
        "text": (n.get("text") or "").strip(),
        "severity": n.get("severity") or "info",
        "refs": n.get("refs") or {},
    }
    # SHARED-040: style_hint 보존 (P-023 SoR). _STYLE_HINT_TO_ROLE 사전에 정의된 값만 의미를 가짐;
    # 보존 후 _collect_provenance_for_memos가 item.style_hint 우선 → normalized_notes의 style_hint를 fallback으로 사용.
    if "style_hint" in n and n["style_hint"]:
        result["style_hint"] = n["style_hint"]
    return result


def _load_ssot_merged_for_validation(doc):
    """SHARED-008 + P-025: ssot_merged.json 1회 로드 (cross-validate 용).

    우선순위:
      1. doc["_ssot_merged"] (테스트/사전 주입)
      2. doc["_report_dir"]/02_agent_notes/ssot_merged.json
      3. 환경변수 SSOT_MERGED_PATH
      4. 없으면 None (검증 skip)

    반환: dict 또는 None
    """
    cached = doc.get("_ssot_merged_cache")
    if cached is not None:
        return cached if cached != "_none_" else None
    pre = doc.get("_ssot_merged")
    if isinstance(pre, dict):
        doc["_ssot_merged_cache"] = pre
        return pre
    report_dir = doc.get("_report_dir")
    candidate_paths = []
    if report_dir:
        candidate_paths.append(os.path.join(report_dir, "02_agent_notes", "ssot_merged.json"))
    env_path = os.environ.get("SSOT_MERGED_PATH")
    if env_path:
        candidate_paths.append(env_path)
    for path in candidate_paths:
        if path and os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                doc["_ssot_merged_cache"] = data
                return data
            except (OSError, ValueError):
                continue
    doc["_ssot_merged_cache"] = "_none_"
    return None


def _validate_provenance_against_ssot(provenance, ssot_merged, source_id):
    """SHARED-008 + P-009 + P-025: provenance[]의 evidence_url/source_id를 ssot_merged.json과 대조.

    반환:
      - None: 검증 통과 또는 검증 불가(ssot_merged 없음)
      - dict (agent_note): kind=factcheck severity=warning — 호출부가 agent_notes[]에 추가
    """
    if not ssot_merged or not source_id:
        return None
    sid_lower = str(source_id).strip().lower()
    candidates = []
    if isinstance(ssot_merged, dict):
        candidates = (
            list(ssot_merged.get("ssot_candidates") or [])
            + list(ssot_merged.get("external_only_candidates") or [])
            + list(ssot_merged.get("external_evidence") or [])
        )
    matched = None
    for cand in candidates:
        if not isinstance(cand, dict):
            continue
        ck = (cand.get("ssot_key") or cand.get("source_id") or "").strip().lower()
        if ck and ck == sid_lower:
            matched = cand
            break
    if matched is None:
        return {
            "kind": "factcheck",
            "author": "컨버터(자동)",
            "ts": "",
            "text": f"source_id={source_id}가 ssot_merged.json에 없음 (cross-validate 실패)",
            "severity": "warning",
        }
    prov_url = (provenance.get("evidence_url") or provenance.get("external_url") or "").strip()
    ssot_url = (matched.get("evidence_url") or matched.get("source_url") or matched.get("external_url") or "").strip()
    if prov_url and ssot_url and prov_url != ssot_url:
        return {
            "kind": "factcheck",
            "author": "컨버터(자동)",
            "ts": "",
            "text": f"URL 불일치: provenance={prov_url} vs ssot_merged={ssot_url}",
            "severity": "warning",
        }
    return None


def _collect_provenance_for_memos(doc, force_reset=False):
    """전체 doc를 순회하며 각 본문 단위의 provenance를 수집.

    - paragraph/subparagraph/note/conclusion이 dict이고 `provenance` 또는
      `_provenance`를 가지면 일련번호 #N을 부여하고 본문 텍스트 끝에
      `  ※(출처 #N)` 마커를 in-place 추가.
    - 수집된 메모는 `doc["_provenance_trace_notes"]`에 누적.
    - 동일 doc를 두 번 처리하지 않도록 doc["_provenance_collected"] 플래그 사용.

    HWPX-026 (v18+): 라운드 단위 reset 지원.
      - force_reset=True 시 명시적으로 플래그/누적 메모/카운터 초기화.
      - doc["_provenance_round_id"]가 변경되었으면 자동 reset (예: 라운드 2 → 라운드 3).
        오케스트레이터가 라운드 시작 시 doc["_provenance_round_id"]를 갱신하면 자동 재수집.

    Returns: 처리한 메모 개수
    """
    # HWPX-026: round_id 기반 자동 reset
    current_round = doc.get("_provenance_round_id")
    last_round = doc.get("_provenance_collected_round_id")
    if current_round is not None and last_round is not None and current_round != last_round:
        force_reset = True
    if force_reset:
        doc.pop("_provenance_collected", None)
        doc["_provenance_trace_notes"] = []
        doc.pop("_provenance_full", None)
    if doc.get("_provenance_collected"):
        return len(doc.get("_provenance_trace_notes") or [])
    trace_notes = []
    counter = {"n": 0}

    def _process_item(item, section_path, kind):
        """dict 형태일 때만 provenance + agent_notes 처리. 처리 후 텍스트 끝에 마커 추가.

        한 paragraph에 출처(provenance)와 다른 에이전트 메모(agent_notes)가 함께 있으면
        단일 메모(<hp:fieldBegin type=MEMO>)로 통합하여 한컴 호환 구조를 만든다.
        """
        if not isinstance(item, dict):
            return
        prov = item.get("provenance") or item.get("_provenance") or []
        notes = item.get("agent_notes") or item.get("_agent_notes") or []
        # SHARED-048 + P-009: paragraph.notes[]에 kind=provenance가 잔존하면 런타임 자동 이동
        # (작성자가 `migrate_notes_to_provenance.py` 사전 실행을 누락한 경우 안전망).
        # P-009 SoR: 출처는 paragraph.provenance[]에만 작성. notes는 자유 메모.
        legacy_notes = item.get("notes") or []
        if isinstance(legacy_notes, list) and isinstance(prov, list):
            survived_notes = []
            migrated_count = 0
            for ln in legacy_notes:
                if isinstance(ln, dict) and ln.get("kind") == "provenance":
                    if not isinstance(prov, list):
                        prov = []
                    moved = _normalize_provenance_entry(ln, doc)
                    if moved:
                        prov.append(moved)
                        migrated_count += 1
                else:
                    survived_notes.append(ln)
            if migrated_count > 0:
                item["notes"] = survived_notes
                item["provenance"] = prov
                if not isinstance(notes, list):
                    notes = []
                # 마이그레이션 누락 경고 agent_note 추가 (중복 방지)
                already = any(
                    isinstance(n, dict)
                    and n.get("kind") == "factcheck"
                    and (n.get("text") or "").startswith("paragraph.notes에 kind=provenance 잔존")
                    for n in notes
                )
                if not already:
                    notes.append({
                        "kind": "factcheck",
                        "author": "컨버터(자동)",
                        "ts": "",
                        "text": f"paragraph.notes에 kind=provenance 잔존 {migrated_count}건 자동 이동 — 사전 `migrate_notes_to_provenance.py` 실행 권장 (P-009 SoR)",
                        "severity": "warning",
                    })
                    item["agent_notes"] = notes
        normalized_prov = [n for n in (_normalize_provenance_entry(p, doc) for p in prov) if n] if isinstance(prov, list) else []
        # SHARED-008 + P-025: ssot_merged.json cross-validate (URL · source_id)
        ssot_merged_data = _load_ssot_merged_for_validation(doc)
        if ssot_merged_data:
            if not isinstance(notes, list):
                notes = []
            for _np in normalized_prov:
                sid_chk = (_np.get("source_id") or "").strip()
                if not sid_chk or sid_chk.lower() in ("unknown",):
                    continue
                warn_note = _validate_provenance_against_ssot(_np, ssot_merged_data, sid_chk)
                if warn_note:
                    already = any(
                        isinstance(n, dict)
                        and n.get("kind") == "factcheck"
                        and (n.get("text") or "").startswith(("source_id=", "URL 불일치"))
                        and sid_chk in (n.get("text") or "")
                        for n in notes
                    )
                    if not already:
                        notes.append(warn_note)
            item["agent_notes"] = notes
        # SHARED-006 SoR: source_id가 unknown/빈문자열 + local_path 빈문자열이면 자동 blocking
        for _np in normalized_prov:
            sid_l = (_np.get("source_id") or "").lower()
            lp_l = (_np.get("local_path") or "").strip()
            if sid_l in ("unknown", "") and lp_l == "":
                # 메모창에 "⚠ 출처 미확인" 표시
                _np["display_warning"] = "⚠ 출처 미확인"
                # agent_notes[]에 자동 blocking 메모 추가 (중복 방지)
                if not isinstance(notes, list):
                    notes = []
                already = any(
                    isinstance(n, dict)
                    and n.get("kind") == "factcheck"
                    and (n.get("text") or "").startswith("출처 확인 필요")
                    for n in notes
                )
                if not already:
                    notes.append({
                        "kind": "factcheck",
                        "author": "컨버터(자동)",
                        "ts": "",
                        "text": "출처 확인 필요 — source_id=unknown",
                        "severity": "blocking",
                    })
                    item["agent_notes"] = notes
        normalized_notes = [n for n in (_normalize_agent_note(n) for n in notes) if n] if isinstance(notes, list) else []
        if not normalized_prov and not normalized_notes:
            # 자식만 재귀하고 종료
            for child_key in ("subparagraphs", "children"):
                for c in item.get(child_key, []) or []:
                    _process_item(c, section_path, kind="subparagraph")
            return
        counter["n"] += 1
        memo_no = counter["n"]
        # 색상·경고 등급 산출
        worst_trust = None
        if normalized_prov:
            worst = max(normalized_prov, key=lambda p: _trust_priority(p.get("trust_level")))
            worst_trust = worst.get("trust_level")
        worst_severity = "info"
        if normalized_notes:
            worst_severity = max(
                (n.get("severity") or "info" for n in normalized_notes),
                key=_severity_priority,
            )
        # SHARED-001 + P-023: style_hint → role 분기
        # item.style_hint(작성자 산출물) 우선, 없으면 normalized_notes/normalized_prov에서 추출
        style_hint = (item.get("style_hint") or "").strip().lower() or None
        if style_hint is None:
            for _n in normalized_notes:
                sh = (_n.get("style_hint") or "").strip().lower()
                if sh:
                    style_hint = sh
                    break
        role_key = _style_hint_to_role(style_hint)
        # style.json에 role이 없으면 dynamic patch 주입 (header_patch[]에 누적, 검증부에서 반영)
        if role_key not in ("memo_field",):
            _ensure_role_style_dynamic(doc, role_key)
        memo_text = _format_provenance_memo_text(normalized_prov, memo_no, normalized_notes)
        trace_notes.append({
            "memo_no": memo_no,
            "section": " > ".join(section_path) if section_path else "",
            "kind": kind,
            "style_hint": style_hint or "memo",
            "role": role_key,
            "worst_trust_level": worst_trust,
            "worst_severity": worst_severity,
            "provenance": normalized_prov,
            "agent_notes": normalized_notes,
            "memo_text": memo_text,
        })
        item["_memo_id"] = memo_no
        # 본문 텍스트 끝에 인라인 마커 추가 (한글에서 즉시 보임)
        if normalized_prov and normalized_notes:
            marker = f"  ※(출처+메모 #{memo_no})"
        elif normalized_prov:
            marker = f"  ※(출처 #{memo_no})"
        else:
            marker = f"  ※(메모 #{memo_no})"
        for key in ("text", "content", "paragraph"):
            if key in item and isinstance(item[key], str) and item[key].strip():
                if "※(출처" not in item[key] and "※(메모" not in item[key]:
                    item[key] = item[key].rstrip() + marker
                break
        # 자식 항목도 재귀
        for child_key in ("subparagraphs", "children"):
            for c in item.get(child_key, []) or []:
                _process_item(c, section_path, kind="subparagraph")

    def _process_array(arr, section_path, kind):
        if not isinstance(arr, list):
            return
        for it in arr:
            _process_item(it, section_path, kind)

    def _walk_section(sec, path):
        _process_array(sec.get("paragraphs"), path, "paragraph")
        _process_array(sec.get("subparagraphs"), path, "subparagraph")
        _process_array(sec.get("notes"), path, "note")
        _process_array(sec.get("conclusions"), path, "conclusion")
        # 표 셀 단위 provenance도 지원 (선택)
        # HWPX-112 SoR: cell_provenance는 반드시 list[list[list[dict]]] 형태.
        # 형태 오류(예: list[dict] 한 차원 부족, str 등) 발견 시 silent skip이 아닌
        # stderr warning 출력 → 작성자가 데이터 누락을 즉시 인지할 수 있도록.
        table = sec.get("table")
        if isinstance(table, dict):
            cell_prov = table.get("cell_provenance")
            if cell_prov is None:
                pass  # 정상 — 본 표는 셀 단위 출처 미사용
            elif not isinstance(cell_prov, list):
                print(
                    f"   ⚠ HWPX-112: cell_provenance가 list가 아님 "
                    f"(path={'/'.join(path)}, type={type(cell_prov).__name__}) — skip",
                    file=sys.stderr,
                )
            else:
                for ri, row in enumerate(cell_prov):
                    if not isinstance(row, list):
                        print(
                            f"   ⚠ HWPX-112: cell_provenance[{ri}] 행이 list가 아님 "
                            f"(path={'/'.join(path)}, type={type(row).__name__}) — 행 skip",
                            file=sys.stderr,
                        )
                        continue
                    for ci, cell in enumerate(row):
                        if cell is None or cell == []:
                            continue
                        if not isinstance(cell, list):
                            print(
                                f"   ⚠ HWPX-112: cell_provenance[{ri},{ci}] 셀이 list가 아님 "
                                f"(path={'/'.join(path)}, type={type(cell).__name__}) — 셀 skip",
                                file=sys.stderr,
                            )
                            continue
                        # 정상: list[dict] 셀
                        wrapper = {"text": f"[표 {ri},{ci}]", "provenance": cell}
                        _process_item(wrapper, path + [f"table[{ri},{ci}]"], "table_cell")
        for sub in sec.get("subsections", []) or []:
            _walk_section(sub, path + [sub.get("heading", "")])

    for s in doc.get("sections", []):
        _walk_section(s, [s.get("heading", "")])

    doc["_provenance_trace_notes"] = trace_notes
    doc["_provenance_collected"] = True
    # HWPX-026: 현재 round_id 보존하여 다음 호출에서 변경 감지
    if doc.get("_provenance_round_id") is not None:
        doc["_provenance_collected_round_id"] = doc.get("_provenance_round_id")
    return len(trace_notes)


def _inject_hp_memo_to_paragraph(p_elem, memo_no, memo_text, author="system", doc=None, color="0,0,0"):
    # SHARED-050: default "Researcher" 하드코딩 제거 → "system" 보수적 기본값.
    # 호출 측(_maybe_inject_memo)이 _resolve_memo_author()로 trace+agent_notes 기반 동적 결정.
    # HWPX-027: paragraph 단위 1회 부착 보장 — 이미 메모가 부착된 paragraph면 재부착 skip.
    if p_elem is None:
        return False
    # idempotent: 같은 paragraph에 동일 memo_no가 이미 부착되어 있으면 skip
    for ctrl in p_elem.iter(f"{{{HP}}}fieldBegin"):
        if ctrl.get("type") == "MEMO":
            existing_num = None
            for ip in ctrl.iter(f"{{{HP}}}integerParam"):
                if ip.get("name") == "Number":
                    existing_num = (ip.text or "").strip()
                    break
            if existing_num == str(memo_no):
                return False  # 동일 메모 중복 부착 회피
    """paragraph <hp:p> 요소의 첫 hp:run에 한컴 호환 hp:memo (fieldBegin/fieldEnd 페어) 삽입.

    HWPX-027 (v18+): 메모는 paragraph 단위로 1회 부착됨 (첫 hp:run에 부착되더라도
    paragraph 전체의 메모로 해석되도록 idempotent 가드 유지). 동일 paragraph에 동일
    memo_no가 이미 있으면 재부착하지 않음.

    color (SHARED-003): trust_level 기반 RGB 문자열 ("R,G,B"). _worst_trust_color()로 산출.
    한컴 HWPX 표준 hp:fieldBegin은 textColor/borderColor 직접 속성이 없으므로
    parameters에 stringParam name="MemoColor" 형태로 보조 메타로 적재한다(렌더러 무시 가능, 검수용).

    한컴이 .hwpx에 저장하는 메모 구조와 동일한 형태로 작성:

        <hp:run>
          <hp:ctrl><hp:fieldBegin type="MEMO" ...>
            <hp:parameters cnt="7"> Prop/Command/ID/Number/Author/MemoShapeIDRef=65535/CreateDateTime
            </hp:parameters>
            <hp:subList ...>
              <hp:p styleIDRef="13"> ... 메모 본문 한 줄당 1개 ...
            </hp:subList>
          </hp:fieldBegin></hp:ctrl>
          <hp:t>본문 텍스트</hp:t>
          <hp:ctrl><hp:fieldEnd beginIDRef=... fieldid=.../></hp:ctrl>
          <hp:t/>
        </hp:run>

    MemoShapeIDRef=65535는 한컴 기본 메모 모양(header.xml에 별도 정의 불필요).

    스타일 ID 관계 (SHARED-057 SoR — 한컴 메모 스타일 ID 일관화):
      - styleIDRef="13": 한컴 호환 메모 본문 paragraph의 style 이름 참조 (한컴 컨벤션, 한글이 헤더 없으면 fallback)
      - paraPrIDRef / charPrIDRef fallback "4": style.json `role_styles["memo_body"]` 미정의 시
        사용하는 paraPr/charPr ID 기본값(한컴 메모 본문 paragraph property 기본 슬롯).
      - 둘은 다른 슬롯이므로 충돌하지 않음. 양식별 override는 style.json `role_styles["memo_body"].style_id` /
        `.parapr_id` / `.charpr_id`로 명시 (P-029 SoR — govern_style_patter_skill.md 참조).
    """
    import random
    from datetime import datetime, timezone

    # 첫 hp:run 찾기
    target_run = None
    for child in p_elem:
        if child.tag == f"{{{HP}}}run":
            target_run = child
            break
    if target_run is None:
        return False

    # 첫 hp:t (본문 텍스트) 추출
    target_t = None
    for c in target_run:
        if c.tag == f"{{{HP}}}t":
            target_t = c
            break
    if target_t is None:
        return False
    body_text = target_t.text or ""

    # 기존 run 자식 중 hp:t는 우리가 재구성, 그 외(예: linesegarray)는 보존
    other_children = [c for c in list(target_run) if c.tag != f"{{{HP}}}t"]
    for c in list(target_run):
        target_run.remove(c)

    begin_id = random.randint(1000000000, 2147483647)
    field_id = random.randint(100000000, 999999999)

    # 1. <hp:ctrl><hp:fieldBegin type="MEMO" ...></hp:ctrl>
    ctrl_begin = ET.SubElement(target_run, f"{{{HP}}}ctrl")
    fb = ET.SubElement(ctrl_begin, f"{{{HP}}}fieldBegin")
    fb.set("id", str(begin_id))
    fb.set("type", "MEMO")
    fb.set("name", "")
    fb.set("editable", "1")
    fb.set("dirty", "0")
    fb.set("zorder", "1")
    fb.set("fieldid", str(field_id))
    fb.set("metaTag", "")

    params = ET.SubElement(fb, f"{{{HP}}}parameters")
    # SHARED-003: MemoColor 보조 메타 추가 → cnt 7→8
    params.set("cnt", "8")
    params.set("name", "")
    _p_prop = ET.SubElement(params, f"{{{HP}}}integerParam")
    _p_prop.set("name", "Prop"); _p_prop.text = "0"
    _p_cmd = ET.SubElement(params, f"{{{HP}}}stringParam")
    _p_cmd.set("name", "Command"); _p_cmd.text = f"MEMO/65535/{memo_no}/0/0/{author}/\\;;"
    _p_id = ET.SubElement(params, f"{{{HP}}}stringParam")
    _p_id.set("name", "ID"); _p_id.text = f"memo{memo_no}"
    _p_num = ET.SubElement(params, f"{{{HP}}}integerParam")
    _p_num.set("name", "Number"); _p_num.text = str(memo_no)
    _p_au = ET.SubElement(params, f"{{{HP}}}stringParam")
    _p_au.set("name", "Author"); _p_au.text = author
    # HWPX-092: MemoShapeIDRef를 style.json role_styles["memo_body"].memoShape_id에서 동적 조회.
    # 양식이 별도 메모 모양을 정의했으면 그 ID 사용; 미정의 시 65535(한컴 기본) fallback.
    _styles = _style_map(doc) if isinstance(doc, dict) else {}
    _memo_body_style = (_styles.get("memo_body") or {}) if isinstance(_styles, dict) else {}
    _memo_shape_id = str(_memo_body_style.get("memoShape_id") or _memo_body_style.get("memo_shape_id") or "65535")
    _p_ms = ET.SubElement(params, f"{{{HP}}}stringParam")
    _p_ms.set("name", "MemoShapeIDRef"); _p_ms.text = _memo_shape_id
    _p_ct = ET.SubElement(params, f"{{{HP}}}stringParam")
    _p_ct.set("name", "CreateDateTime")
    _p_ct.text = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # SHARED-003: trust_level → RGB 색상 메타 (검수/사용자 식별용)
    _p_color = ET.SubElement(params, f"{{{HP}}}stringParam")
    _p_color.set("name", "MemoColor"); _p_color.text = color or "0,0,0"

    # subList — 메모 본문 paragraphs (줄바꿈마다 1개 paragraph)
    sl = ET.SubElement(fb, f"{{{HP}}}subList")
    sl.set("id", "")
    sl.set("textDirection", "HORIZONTAL")
    sl.set("lineWrap", "LETTER")  # v16+ IMP-019: 한국어 셀 자동 줄바꿈
    sl.set("vertAlign", "TOP")
    sl.set("linkListIDRef", "0")
    sl.set("linkListNextIDRef", "0")
    sl.set("textWidth", "0")
    sl.set("textHeight", "0")
    sl.set("hasTextRef", "0")
    sl.set("hasNumRef", "0")

    # SHARED-057 + P-029: 메모 본문 단락 paraPr/charPr는 style.json role_styles["memo_body"]에서 조회.
    # fallback "4" = 한컴 메모 본문 paraPr/charPr 기본 슬롯 (양식 미정의 시).
    memo_pp = _role_parapr(doc or {}, "memo_body", "4")
    memo_cp = _role_charpr(doc or {}, "memo_body", "4")
    # HWPX-044 SoR: styleIDRef "13" 하드코딩 제거.
    # role_styles["memo_body"].style_id (없으면 .styleId/.styleID) 동적 조회.
    # 양식별 메모 paragraph style 슬롯이 다를 수 있으므로 style.json 으로 override 가능.
    _memo_styles = _style_map(doc or {})
    _memo_def = (_memo_styles or {}).get("memo_body") or {}
    memo_style_id = str(
        _memo_def.get("style_id")
        or _memo_def.get("styleId")
        or _memo_def.get("styleID")
        or _memo_def.get("styleIDRef")
        or "13"
    )

    for line in (memo_text or "").split("\n"):
        mp = ET.SubElement(sl, f"{{{HP}}}p")
        mp.set("id", "0")
        mp.set("paraPrIDRef", memo_pp)
        # HWPX-044: 동적 styleIDRef (style.json role_styles["memo_body"].style_id)
        mp.set("styleIDRef", memo_style_id)
        mp.set("pageBreak", "0")
        mp.set("columnBreak", "0")
        mp.set("merged", "0")
        mr = ET.SubElement(mp, f"{{{HP}}}run")
        mr.set("charPrIDRef", memo_cp)
        mt = ET.SubElement(mr, f"{{{HP}}}t")
        mt.text = line if line else " "

    # 2. 본문 텍스트 (fieldBegin과 fieldEnd 사이)
    body_t = ET.SubElement(target_run, f"{{{HP}}}t")
    body_t.text = body_text

    # 3. <hp:ctrl><hp:fieldEnd .../></hp:ctrl>
    ctrl_end = ET.SubElement(target_run, f"{{{HP}}}ctrl")
    fe = ET.SubElement(ctrl_end, f"{{{HP}}}fieldEnd")
    fe.set("beginIDRef", str(begin_id))
    fe.set("fieldid", str(field_id))

    # 4. 빈 <hp:t/>
    ET.SubElement(target_run, f"{{{HP}}}t")

    # 보존했던 다른 자식들 복원
    for c in other_children:
        target_run.append(c)

    return True


def _add_h2_spacer(root, doc):
    """□(h2) 단락 직전에 h2와 동일한 폰트/줄간격을 가진 빈 단락을 삽입.

    h2 paraPr/charPr를 그대로 사용하므로 빈 줄도 □의 줄높이만큼 공간을 확보한다.
    """
    h2_pp, h2_cp = _role_style(doc or {}, "h2", "0", "0")
    return _add_para(root, "", pp=h2_pp, cp=h2_cp)


def _add_toc(root, doc):
    toc = doc.get("toc") or [s.get("heading", "") for s in doc.get("sections", [])]
    if not toc:
        return
    _add_role_para(root, doc, "toc", "목  차")
    for item in toc:
        if isinstance(item, dict):
            _add_role_para(root, doc, "toc", item.get("text", ""))
            for child in item.get("children", []):
                _add_role_para(root, doc, "toc", f"  {child}")
        else:
            _add_role_para(root, doc, "toc", str(item))
    _add_role_para(root, doc, "spacer", "")


def _force_page_break(parent, doc, role="spacer", next_role=None):
    """다음 단락이 새 페이지에서 시작하도록 pageBreak=1 부여.

    HWPX-014: parent의 마지막 단락이 이미 pageBreak=1 또는 직전 콘텐츠가
              자연 페이지 분리되었다고 표시되었으면 skip.
    HWPX-015: 빈 단락의 폰트를 spacer cp=0/pp=0로 강제하지 않고 next_role
              (다음에 올 콘텐츠 role)의 paraPr/charPr로 생성. role 인자는
              하위 호환을 위해 유지하되, next_role이 주어지면 우선.
    HWPX-110: 매 섹션마다 호출되어도 마지막 단락이 이미 pageBreak=1이면
              spacer 추가 없이 즉시 return. 긴 본문에서 spacer 폭주 방지.
              자연 페이지 분리 가능 여부는 호출 측이 결정(컨버터가 HWPX-021
              chart force_pb 등 의도된 분리만 호출). 본 함수 자체는
              호출당 1개 spacer 이상 추가하지 않음을 보장.
    """
    # HWPX-014 / HWPX-110: 직전 단락이 이미 pageBreak를 가졌으면 중복 skip
    last_p = None
    for child in reversed(list(parent)):
        if child.tag.endswith("}p") or child.tag == "p":
            last_p = child
            break
    if last_p is not None and last_p.get("pageBreak") == "1":
        return last_p  # 이미 페이지 분리됨 → 빈 페이지 방지
    # HWPX-015: spacer 강제 폰트 해제 — next_role 우선, 없으면 role
    effective_role = next_role or role or "spacer"
    p = _add_role_para(parent, doc, effective_role, "")
    if p is not None:
        p.set("pageBreak", "1")
    return p


_DATE_PATTERNS = [
    # 'YYYY-MM-DD', 'YYYY.MM.DD', 'YYYY/MM/DD', 'YYYY년 MM월 DD일' 모두 매칭
    re.compile(r"^\s*(\d{4})[\-./년]\s*(\d{1,2})[\-./월]\s*(\d{1,2})\s*일?\s*\.?\s*$"),
]


def _format_korean_date(raw):
    """HWPX-043 SoR: 의결일을 'YYYY년 MM월 DD일' 한국어 포맷으로 정규화.

    지원 입력:
      - '2026-05-27', '2026.05.27', '2026/05/27', '2026년 5월 27일'
      - '2026.5.27', '2026-5-7' 등 zero-padding 없는 형태도 허용
      - 매칭 실패 시 원본 그대로 반환 (변환 실패 안전)
    """
    if not raw:
        return raw
    text = str(raw).strip()
    for pat in _DATE_PATTERNS:
        m = pat.match(text)
        if m:
            y, mo, d = m.group(1), m.group(2), m.group(3)
            return f"{y}년 {int(mo)}월 {int(d)}일"
    return text


def _add_decision_front_matter(root, doc):
    decision = doc.get("decision", {})
    title = doc.get("title", "의결서")

    # v13+ IMP-009: 한글 키 fallback + HWPX-046: nested key 지원
    # 'a.b.c' 같은 dot-path 형식이면 decision 딕셔너리를 dive 한다.
    # 예: _g("decision.agenda.no")  →  decision["agenda"]["no"]
    #     _g("agenda_no", "의안번호") (기존 평탄 key 도 동일하게 지원)
    def _g(*keys, default=""):
        for k in keys:
            if not isinstance(k, str):
                continue
            # HWPX-046: dot-path 지원 — decision 부터 시작
            if "." in k:
                parts = k.split(".")
                # 'decision.x' 와 같이 root 명시 시 doc 부터 lookup
                if parts[0] == "decision":
                    parts = parts[1:]
                cur = decision
                ok = True
                for part in parts:
                    if isinstance(cur, dict) and part in cur:
                        cur = cur[part]
                    else:
                        ok = False
                        break
                if ok and cur not in (None, ""):
                    return cur
                continue
            v = decision.get(k)
            if v not in (None, ""):
                return v
        return default

    agency = _g("agency", "기관", default="국 민 권 익 위 원 회")
    resolution_date = _g("resolution_date", "의결일") or doc.get("date", _today())

    # 위원 처리: 영어 'members'(dict list) 우선, 없으면 한글 '위원장' + '위원' 결합
    members = decision.get("members")
    if not members:
        chair = decision.get("위원장")
        member_names = decision.get("위원") or []
        members = []
        if chair:
            members.append({"role": "위 원 장", "name": chair})
        for m in member_names:
            if isinstance(m, dict):
                members.append(m)
            else:
                members.append({"role": "위   원", "name": m})

    # v16+ cover_logo 종결 — 해결 불가 과제 (표지 레이아웃 결함 IMP-015 미해결).
    # decision.cover_logo_path 입력은 받되 본문 자동 삽입은 무력화. 사용자가 한글에서
    # 수동 삽입할 수 있도록 PNG 경로만 notice로 안내. BinData 인프라(차트)는 계속 활용.
    cover_logo_path = decision.get("cover_logo_path")
    notices = doc.setdefault("_notices", [])
    if cover_logo_path:
        notice_msg = (
            f"표지 로고: 해결 불가 과제로 종결 (v16+) — 입력 경로 '{cover_logo_path}'. "
            f"표지 페이지에 hp:pic 자동 삽입은 sample template의 secPr 단락과 충돌하여 "
            f"레이아웃 결함이 발생함(IMP-015). 사용자가 한글에서 직접 표지에 PNG를 수동 삽입 권장."
        )
        print(f"📌 {notice_msg}")
        notices.append({"kind": "cover_logo", "status": "discontinued",
                        "input_path": cover_logo_path, "message": notice_msg})
    else:
        notices.append({"kind": "cover_logo", "status": "not_provided",
                        "message": "표지 로고: 입력 없음. 텍스트만 표지 구성."})

    # ─── 표지 페이지 (1쪽): "의 결" 큰 글자 + 권익위 로고 텍스트만 ───
    # 샘플(제2024-657호)과 동일하게 1쪽은 표지로만 사용
    #
    # HWPX-045 SoR: agency 단락은 의도적으로 두 번 출력된다.
    #   (a) 표지 페이지 — 권익위 로고 텍스트 (큰 "의 결" 아래)
    #   (b) 의결 본문 페이지 — 동일 기관명 + 그 아래 'decision_word' "의   결"
    # 두 페이지의 시각적 일관성을 위한 의도된 중복이며 단일 출력은 결함.
    _add_role_para(root, doc, "front_cover", "의     결")
    # HWPX-013 + HWPX-102: spacer는 1개만 유지하여 표지 마지막 빈 페이지 발생 위험 최소화.
    # 표지 가운데 정렬은 단락 paraPr (vertical alignment) 또는 secPr로 처리해야 하지만
    # 현 단계에서는 최소 spacer만 유지하고 pageBreak에 의존.
    # HWPX-102 SoR: doc["_merge_front_agency"]=True 또는 환경변수 MERGE_FRONT_AGENCY=1 명시 시
    # 표지·본문 agency 통합(중복 출력 제거) → 빈 페이지 결함 회피. 기본은 기존 동작 유지(의도된 중복).
    _add_role_para(root, doc, "spacer", "")
    _merge_front_agency = bool(doc.get("_merge_front_agency")) or os.environ.get("MERGE_FRONT_AGENCY", "").strip() in ("1", "true", "yes")
    if not _merge_front_agency:
        _add_role_para(root, doc, "agency", agency)   # (a) 표지 페이지의 agency (의도된 중복)
        # 표지 → 의결 본문 페이지 분리 (다음 콘텐츠 role=agency)
        _force_page_break(root, doc, role="spacer", next_role="agency")
    else:
        # HWPX-102: 표지·본문 agency 통합 모드 — 표지 끝에 명시적 pageBreak만 유지
        _force_page_break(root, doc, role="spacer", next_role="agency")

    _add_role_para(root, doc, "agency", agency)   # (b) 본문 페이지의 agency (의도된 재출력 또는 통합 후 단독 출력)
    _add_role_para(root, doc, "decision_word", "의   결")
    _add_role_para(root, doc, "front_label", f"의안번호  {_g('agenda_no', '의안번호', default='제0000 - 00호')}")
    _add_role_para(root, doc, "front_label", f"의 안 명  {_g('agenda_title', '의안명', default=title)}")
    target_person = _g("target_person", "대상자")
    if target_person:
        _add_role_para(root, doc, "front_label", f"대 상 자  {target_person}")
    target_agencies = _g("target_agencies", "대상기관", default="")
    if isinstance(target_agencies, list):
        target_agencies = ", ".join(str(x) for x in target_agencies)
    _add_role_para(root, doc, "front_target", f"대상기관  {target_agencies}")
    _add_role_para(root, doc, "front_label", f"의 결 일  {resolution_date}")
    _add_role_para(root, doc, "spacer", "")
    _add_role_para(root, doc, "front_heading", "주   문")
    _add_role_para(root, doc, "front_body", _g("order", "주문", default=f"｢{title}｣을 별지와 같이 권고한다."))
    _add_role_para(root, doc, "spacer", "")
    _add_role_para(root, doc, "front_heading", "이   유")
    _add_role_para(root, doc, "front_reason", _g("reason", "이유", default="별지와 같다."))
    _add_role_para(root, doc, "spacer", "")
    _add_role_para(root, doc, "front_close", "이에 주문과 같이 의결한다.")
    # HWPX-043 SoR: 다양한 입력 포맷을 'YYYY년 MM월 DD일'로 정규화
    _add_role_para(root, doc, "front_date", _format_korean_date(resolution_date))
    _add_role_para(root, doc, "spacer", "")
    # 위원이 8명 이상인 경우에만 7번째 위원부터 다음 페이지로 분리
    long_member_list = len(members) >= 8
    for i, member in enumerate(members):
        role = member.get("role", "위   원") if isinstance(member, dict) else "위   원"
        name = member.get("name", member) if isinstance(member, dict) else member
        role_name = "member_chair" if "장" in role else "member"
        p_mem = _add_role_para(root, doc, role_name, f"{role}   {name}")
        if long_member_list and i == 7 and p_mem is not None:
            p_mem.set("pageBreak", "1")

    # ─── 별지 + 목차 페이지 (강제 페이지 분리) ───
    p_byeolji = _add_role_para(root, doc, "front_heading", "별 지")
    if p_byeolji is not None:
        p_byeolji.set("pageBreak", "1")
    _add_role_para(root, doc, "front_close", title)
    if doc.get("date"):
        _add_role_para(root, doc, "front_date", doc["date"][:8] if len(doc["date"]) >= 8 else doc["date"])
    _add_role_para(root, doc, "spacer", "")
    _add_toc(root, doc)


# ═══════════════════════════════════════════════════════════════
# 서면보고 section0.xml 빌드
# ═══════════════════════════════════════════════════════════════

def _create_chart_pic_element(image_id, png_w_px, png_h_px,
                              display_width_hwpunit=None, display_height_hwpunit=None):
    """v14+ IMP-010 + v16+ 본문 폭 자동 조정 — 차트 PNG 본문 삽입용 <hp:pic> element 생성.

    v16+ 자동 크기:
    - display_width_hwpunit 미지정 시 DOC_TEXT_WIDTH * 0.9 (본문 폭 90%) 자동 적용
    - display_height_hwpunit 미지정 시 PNG 원본 비율 유지하여 자동 계산
    - 기존 width 1920px PNG라면 display는 약 13.5cm × (비율 유지)
    """
    # v16+ 본문 폭 자동 조정 (DOC_TEXT_WIDTH = 42520 HWPUNIT = 약 15cm)
    if display_width_hwpunit is None:
        display_width_hwpunit = int(DOC_TEXT_WIDTH * 0.9)  # 약 38268 HWPUNIT ≈ 13.5cm
    if display_height_hwpunit is None:
        if png_w_px > 0 and png_h_px > 0:
            ratio = png_h_px / png_w_px
            display_height_hwpunit = int(display_width_hwpunit * ratio)
        else:
            display_height_hwpunit = int(display_width_hwpunit * 9 / 16)  # 기본 16:9
    # 너무 큰 높이 방지 (한 페이지 최대 약 60% 권장)
    max_h = 35000  # 약 12.4cm
    if display_height_hwpunit > max_h:
        # 높이 제한 → 너비도 비율 맞춰 축소
        scale = max_h / display_height_hwpunit
        display_height_hwpunit = max_h
        display_width_hwpunit = int(display_width_hwpunit * scale)
    import random as _r
    pic_id = str(_r.randint(1000000000, 9999999999))
    instid = str(_r.randint(100000000, 999999999))
    # v16+ IMP-018 한컴 호환: 샘플 (의결서) 657호의 hp:pic 구조 그대로 반영
    # - orgSz는 PNG 비율 유지하는 큰 임의값 (50000 기준)
    # - curSz는 display (본문 폭 90% 기준)
    # - scaMatrix는 curSz/orgSz 비율 (샘플 패턴)
    # - imgClip = orgSz 전체 (잘림 없음)
    org_w = 50000
    if png_w_px > 0 and png_h_px > 0:
        org_h = int(org_w * (png_h_px / png_w_px))
    else:
        org_h = int(org_w * 9 / 16)
    scale_x = display_width_hwpunit / max(1, org_w)
    scale_y = display_height_hwpunit / max(1, org_h)
    pic = ET.SubElement(ET.Element("dummy"), f"{{{HP}}}pic",
        id=pic_id, zOrder="0", numberingType="PICTURE",
        textWrap="TOP_AND_BOTTOM", textFlow="BOTH_SIDES",
        lock="0", dropcapstyle="None", href="", groupLevel="0",
        instid=instid, reverse="0")
    ET.SubElement(pic, f"{{{HP}}}offset", x="0", y="0")
    ET.SubElement(pic, f"{{{HP}}}orgSz", width=str(org_w), height=str(org_h))
    ET.SubElement(pic, f"{{{HP}}}curSz", width=str(display_width_hwpunit), height=str(display_height_hwpunit))
    ET.SubElement(pic, f"{{{HP}}}flip", horizontal="0", vertical="0")
    rot = ET.SubElement(pic, f"{{{HP}}}rotationInfo", angle="0",
                        centerX=str(display_width_hwpunit // 2),
                        centerY=str(display_height_hwpunit // 2),
                        rotateimage="1")
    rend = ET.SubElement(pic, f"{{{HP}}}renderingInfo")
    ET.SubElement(rend, f"{{{HC}}}transMatrix", e1="1", e2="0", e3="0", e4="0", e5="1", e6="0")
    ET.SubElement(rend, f"{{{HC}}}scaMatrix",
                  e1=f"{scale_x:.6f}", e2="0", e3="0",
                  e4="0", e5=f"{scale_y:.6f}", e6="0")
    ET.SubElement(rend, f"{{{HC}}}rotMatrix", e1="1", e2="0", e3="0", e4="0", e5="1", e6="0")
    ir = ET.SubElement(pic, f"{{{HP}}}imgRect")
    ET.SubElement(ir, f"{{{HC}}}pt0", x="0", y="0")
    ET.SubElement(ir, f"{{{HC}}}pt1", x=str(org_w), y="0")
    ET.SubElement(ir, f"{{{HC}}}pt2", x=str(org_w), y=str(org_h))
    ET.SubElement(ir, f"{{{HC}}}pt3", x="0", y=str(org_h))
    ET.SubElement(pic, f"{{{HP}}}imgClip", left="0", right=str(org_w), top="0", bottom=str(org_h))
    ET.SubElement(pic, f"{{{HP}}}inMargin", left="0", right="0", top="0", bottom="0")
    ET.SubElement(pic, f"{{{HP}}}imgDim", dimwidth=str(org_w), dimheight=str(org_h))
    ET.SubElement(pic, f"{{{HC}}}img", binaryItemIDRef=image_id, bright="0", contrast="0", effect="REAL_PIC", alpha="0")
    ET.SubElement(pic, f"{{{HP}}}effects")
    ET.SubElement(pic, f"{{{HP}}}sz",
        width=str(display_width_hwpunit), widthRelTo="ABSOLUTE",
        height=str(display_height_hwpunit), heightRelTo="ABSOLUTE", protect="0")
    ET.SubElement(pic, f"{{{HP}}}pos",
        treatAsChar="1", affectLSpacing="0", flowWithText="1",
        allowOverlap="0", holdAnchorAndSO="0",
        vertRelTo="PARA", horzRelTo="PARA",
        vertAlign="TOP", horzAlign="LEFT",
        vertOffset="0", horzOffset="0")
    ET.SubElement(pic, f"{{{HP}}}outMargin", left="0", right="0", top="0", bottom="0")
    return pic


def _add_chart_pic_paragraph(root, doc, image_id, png_w_px, png_h_px):
    """v14+ IMP-010 + v16+ 표 겹침 해결 — 차트 PNG를 담은 paragraph 추가.

    v16+ IMP-017: linesegarray의 vertsize/textheight를 차트 실제 높이로 설정하여
    다음 단락이 차트 영역 위로 올라오지 않도록 함. 차트는 자기 높이만큼 페이지를
    점유하고, 표·본문은 차트 아래로 자연스럽게 흐름.

    HWPX-021 SoR (keep-with-next): doc['_chart_force_page_break']=True 시 차트
    paragraph에 pageBreak="1"을 부여하여 다음 페이지로 강제 이동 (대형 차트가
    페이지 끝 부근에 잘리는 것을 방지). 또한 caption paragraph가 chart 바로
    앞에 있을 때 caption.keepWithNext=1 효과를 위해 doc['_pending_keep_with_next_caption']
    플래그를 시그널로 사용 (호출 측 _try_inject_chart_below_table에서 처리).
    """
    force_pb = "1" if doc.get("_chart_force_page_break") else "0"
    p = ET.SubElement(root, f"{{{HP}}}p",
        id=str(__import__("random").randint(1000000000, 9999999999)),
        paraPrIDRef="0", styleIDRef="0", pageBreak=force_pb, columnBreak="0", merged="0")
    run = ET.SubElement(p, f"{{{HP}}}run", charPrIDRef="0")
    pic = _create_chart_pic_element(image_id, png_w_px, png_h_px)
    run.append(pic)
    # v16+: 차트 실제 높이를 PNG 비율로 계산 (DOC_TEXT_WIDTH*0.9 기준)
    display_w = int(DOC_TEXT_WIDTH * 0.9)
    if png_w_px > 0 and png_h_px > 0:
        chart_h = int(display_w * (png_h_px / png_w_px))
    else:
        chart_h = int(display_w * 9 / 16)
    if chart_h > 35000:
        chart_h = 35000  # _create_chart_pic_element의 max_h와 일치
    lsa = ET.SubElement(p, f"{{{HP}}}linesegarray")
    ET.SubElement(lsa, f"{{{HP}}}lineseg", textpos="0",
        vertpos="0", vertsize=str(chart_h), textheight=str(chart_h),
        baseline=str(int(chart_h * 0.85)), spacing="600",
        horzpos="0", horzsize=str(DOC_TEXT_WIDTH),
        flags="393216")
    return p


# HWPX-022 SoR — chart_decision enum (P-016)
# approve 동의어: {approve, approved, yes, True}
# skip 동의어:    {skip, no, False}
# defer 동의어:   {defer, deferred, later, pending}
# 그 외 값:       enum 외 → stderr warning + skip 처리
_CHART_DECISION_APPROVE = {"approve", "approved", "yes", "true", "1"}
_CHART_DECISION_SKIP = {"skip", "no", "false", "0"}
_CHART_DECISION_DEFER = {"defer", "deferred", "later", "pending"}


def _normalize_chart_decision(raw, *, chart_id=None):
    """HWPX-022 SoR — chart_decision을 enum 3값({approve, skip, defer}) 중 하나로 정규화.

    True/False 같은 bool 값도 수락. 그 외 값은 stderr warning + 'skip'으로 자동 강등.
    반환: ('approve' | 'skip' | 'defer', warning_msg | None)
    """
    if raw is True:
        return "approve", None
    if raw is False:
        return "skip", None
    if raw is None:
        return "skip", None
    s = str(raw).strip().lower()
    if not s:
        return "skip", None
    if s in _CHART_DECISION_APPROVE:
        return "approve", None
    if s in _CHART_DECISION_SKIP:
        return "skip", None
    if s in _CHART_DECISION_DEFER:
        return "defer", None
    cid = f" (chart_id={chart_id})" if chart_id else ""
    warning = (
        f"⚠ HWPX-022: chart_decision 값 '{raw}'{cid}이(가) enum 외부 — 'skip'으로 강등 처리. "
        f"허용 값: approve/skip/defer (또는 동의어 set)."
    )
    sys.stderr.write(warning + "\n")
    return "skip", warning


def _try_insert_chart_caption(root, doc, table_id):
    """v13+ IMP-010 — 표 직후 chart_candidates 매칭 시 캡션 paragraph + PNG 자동 삽입.

    v14+ 보강: BinData PNG 자동 삽입 (이전 caption_only → image_embedded).
    - PNG 파일이 실제 존재하면 doc["_pending_chart_images"]에 등록 (create_gov_hwpx가 zip 조립 시 처리)
    - 동시에 section0.xml에 <hp:pic> element를 가진 새 paragraph 삽입
    - PNG가 없으면 기존 caption_only fallback 유지

    HWPX-022 SoR (P-016): chart_decision은 _normalize_chart_decision으로 enum 강제 정규화.
    HWPX-103 SoR: chart_decision='defer'는 caption만 삽입(PNG 없이)하고 doc['_deferred_charts']에 누적.
    """
    if not table_id:
        return
    candidates = doc.get("chart_candidates") or []
    for c in candidates:
        # HWPX-023 SoR: source_table_id 단일 키 의존 해제. 별칭 허용.
        #   1) c.source_table_id   (canonical)
        #   2) c.table_id          (작성자 단축 표기)
        #   3) c.source_tables[0]  (복수 출처 표 중 첫 항목)
        src_table = c.get("source_table_id") or c.get("table_id")
        if not src_table:
            srcs = c.get("source_tables") or []
            if isinstance(srcs, list) and srcs:
                src_table = srcs[0]
        if src_table != table_id:
            continue
        decision_norm, _ = _normalize_chart_decision(
            c.get("chart_decision"), chart_id=c.get("chart_id")
        )
        if decision_norm == "skip":
            continue
        if decision_norm == "defer":
            # HWPX-103 SoR — defer는 caption 1줄만 삽입, PNG 생략, 다음 라운드로 보류
            deferred = doc.setdefault("_deferred_charts", [])
            deferred.append({
                "chart_id": c.get("chart_id"),
                "source_table_id": table_id,
                "title": c.get("title", ""),
                "reason": "chart_decision=defer (HWPX-103 SoR)",
            })
            title_defer = c.get("title") or c.get("chart_id") or ""
            cap_text = f"[차트 보류: {title_defer}] (다음 라운드에 PNG 첨부 예정)"
            cap_p = ET.SubElement(root, f"{{{HP}}}p",
                id=str(__import__("random").randint(1000000000, 9999999999)),
                paraPrIDRef="0", styleIDRef="0", pageBreak="0", columnBreak="0", merged="0")
            cap_run = ET.SubElement(cap_p, f"{{{HP}}}run", charPrIDRef="0")
            cap_t = ET.SubElement(cap_run, f"{{{HP}}}t")
            cap_t.text = cap_text
            continue
        png_path = c.get("png_path") or (c.get("files") or {}).get("png", "")
        title = c.get("title") or c.get("chart_id", "")
        chart_id = c.get("chart_id", "?")
        notices = doc.setdefault("_notices", [])

        # PNG 파일 존재 확인 (v14+: 여러 base 폴더 시도)
        # png_path가 보고서 폴더 기준 상대 경로일 수 있음.
        png_abspath = None
        if png_path:
            candidates = [png_path, os.path.join(os.getcwd(), png_path)]
            if doc.get("_report_dir"):
                candidates.append(os.path.join(doc["_report_dir"], png_path))
            if doc.get("output"):
                out_dir = os.path.dirname(doc["output"]) or "."  # 보통 05_final
                parent_dir = os.path.dirname(out_dir) or "."  # 보고서 폴더
                candidates.append(os.path.join(parent_dir, png_path))
                candidates.append(os.path.join(out_dir, os.path.basename(png_path)))
            for cand in candidates:
                if cand and os.path.exists(cand):
                    png_abspath = os.path.abspath(cand)
                    break
        png_exists = png_abspath is not None
        png_w_px, png_h_px = 1920, 1080  # 기본값
        if png_exists:
            try:
                from PIL import Image  # type: ignore
                with Image.open(png_abspath) as im:
                    png_w_px, png_h_px = im.size
            except Exception:
                pass  # PIL 없으면 기본값

        # HWPX-058 SoR — PPT 존재 검사 (3종 의무: PPT/PNG/JSON)
        # 차트 산출물은 PPT(편집 가능 마스터) + PNG(삽입용) + JSON(메타) 3종이 그래퍼 출력 SoR.
        # PNG만 있고 PPT가 없으면 사용자가 차트를 수정할 수 없음 → warning + 본문 삽입은 진행.
        pptx_path = (c.get("files") or {}).get("pptx", "") or c.get("pptx_path", "")
        pptx_exists = False
        if pptx_path:
            pptx_candidates = [pptx_path]
            if doc.get("_report_dir"):
                pptx_candidates.append(os.path.join(doc["_report_dir"], pptx_path))
            if doc.get("output"):
                _out_dir = os.path.dirname(doc["output"]) or "."
                _parent_dir = os.path.dirname(_out_dir) or "."
                pptx_candidates.append(os.path.join(_parent_dir, pptx_path))
                pptx_candidates.append(os.path.join(_out_dir, os.path.basename(pptx_path)))
            for _cand in pptx_candidates:
                if _cand and os.path.exists(_cand):
                    pptx_exists = True
                    break
        if png_exists and not pptx_exists:
            # PPT 부재는 차트 수정 불가를 의미하지만 PNG가 있으므로 본문 삽입은 진행
            ppt_notice_msg = (
                f"⚠ HWPX-058: chart_id={chart_id} PPT(.pptx) 파일 없음 "
                f"(PNG는 존재). 사용자가 차트 수정 불가 — 그래퍼 build_chart_pptx.py 호출 권고."
            )
            sys.stderr.write(ppt_notice_msg + "\n")
            notices.append({
                "kind": "chart_pptx_missing",
                "status": "warning",
                "chart_id": chart_id,
                "pptx_path": pptx_path or "(미지정)",
                "source_table_id": table_id,
                "message": ppt_notice_msg,
            })

        # PNG가 없을 때만 캡션 단독으로. 있으면 위 신규 분기에서 caption + chart pic 묶음 처리.
        if not png_exists:
            # HWPX-058 SoR: PNG와 PPT 둘 다 없으면 caption_only 모드 명시
            _add_role_para(root, doc, "spacer", "")
            caption_text = f"※ [그림] {title} (PNG 미발견 — 캡션만)"
            if not pptx_exists:
                caption_text += " | PPT도 부재 — 그래퍼 build_chart_pptx.py 호출 필요"
            _add_role_para(root, doc, "note", caption_text)

        if png_exists:
            # v14+ IMP-010 정식: BinData 차트 PNG 본문 삽입
            pending = doc.setdefault("_pending_chart_images", [])
            # HWPX-020 SoR: binItem id는 정수. opf:item id(문자열)와 분리.
            # opf:item id="image10" (manifest 식별), binItem id=10 (header.xml + binaryItemIDRef)
            existing_ids_numeric = doc.get("_existing_binitem_ids") or []
            base_int = 10  # 샘플 image1~9 회피
            if existing_ids_numeric:
                base_int = max(int(x) for x in existing_ids_numeric) + 1
            numeric_id = base_int + len(pending)
            image_id = f"image{numeric_id}"
            pending.append({
                "image_id": image_id,
                "binitem_id_numeric": str(numeric_id),  # header.xml binItem id + binaryItemIDRef
                "src_png_path": png_abspath,  # 절대 경로로 저장 (zip 조립 시 안전)
                "media_type": "image/png",
                "filename_in_zip": f"BinData/{image_id}.png",
                "chart_id": chart_id,
            })
            # v16+ 표와 분리 spacer 1개 추가 (caption 위)
            _add_role_para(root, doc, "spacer", "")
            _add_role_para(root, doc, "spacer", "")  # caption 위에 표와 더 명확한 분리
            _add_role_para(
                root, doc, "note",
                f"※ [그림] {title}"
            )
            # HWPX-020 SoR: binaryItemIDRef는 정수
            _add_chart_pic_paragraph(root, doc, str(numeric_id), png_w_px, png_h_px)
            # v16+ IMP-017 (차트-표 겹침 정식 해결): 차트 다음 본문은 새 페이지로 강제 분리.
            # chart pic이 inline 모드(treatAsChar=1)라 paragraph 높이를 확보 못 해
            # 다음 단락(표/본문)이 차트 위로 올라오는 결함을 페이지 분리로 회피.
            _force_page_break(root, doc, "spacer")
            notices.append({
                "kind": "chart_image_embedded",
                "status": "embedded",
                "chart_id": chart_id,
                "image_id": image_id,
                "png_path": png_path,
                "source_table_id": table_id,
                "message": f"차트 '{chart_id}' PNG를 BinData/{image_id}.png로 본문 자동 삽입 (v14+ IMP-010 정식).",
                "placement_hint": c.get("placement") or c.get("placement_in_doc", ""),
            })
        else:
            notices.append({
                "kind": "chart_image_pending",
                "status": "caption_only",
                "chart_id": chart_id,
                "png_path": png_path,
                "source_table_id": table_id,
                "message": (
                    f"차트 '{chart_id}' PNG 파일 없음 ({png_path}). "
                    f"본문에 캡션 텍스트만 추가됨. PNG 생성 후 재변환 권장."
                ),
                "placement_hint": c.get("placement") or c.get("placement_in_doc", ""),
            })


def _build_report_section(doc, template_files):
    """서면보고용 section0.xml 생성"""
    # SSOT 출처 메모는 본문 출력에서 제외 (별도 메타로 분리)
    ssot_trace = _collect_ssot_trace_notes(doc)
    if ssot_trace:
        doc.setdefault("_ssot_trace_notes", []).extend(ssot_trace)

    # 템플릿의 section0.xml 파싱
    base_xml = base64.b64decode(template_files["Contents/section0.xml"]).decode("utf-8")
    root = ET.fromstring(base_xml)

    # 기존 단락 제거 (첫 번째 제외 - secPr 포함)
    paras = root.findall(f"{{{HP}}}p")
    for p in paras[1:]:
        root.remove(p)

    if doc.get("doc_type") == "의결서":
        _add_decision_front_matter(root, doc)
    else:
        # 메타 줄
        dt = doc.get("doc_type", "서면보고")
        date = doc.get("date", _today())
        dept = doc.get("dept", "")
        author = doc.get("author", "")
        meta_parts = [p for p in [dt, date, f"{dept} {author}".strip()] if p]
        _add_role_para(root, doc, "front_label", " | ".join(meta_parts))
        _add_role_para(root, doc, "spacer", "")

        # 제목 표 (1x1 — 장식 없이 단순 외곽 박스)
        _add_table(root, [[doc.get("title", "보고서")]], col_count=1, doc=doc,
                   decoration={"minimal": True})
        _add_role_para(root, doc, "spacer", "")

    # 섹션 렌더링
    cnt = [0, 0, 0, 0, 0, 0]
    section_heading_widths = _get_section_heading_widths(doc)

    def render(section, level):
        if level > len(cnt):
            level = len(cnt)
        cnt[level - 1] += 1
        for i in range(level, len(cnt)):
            cnt[i] = 0

        heading = _strip(section.get("heading", ""))

        if level == 1:
            num = NUM_L1[min(cnt[0] - 1, len(NUM_L1) - 1)]
            if cnt[0] > 1:
                _add_role_para(root, doc, "spacer", "")
            if _style_map(doc):
                prefix = _role_prefix(doc, "section_heading")
                _add_role_para(root, doc, "section_heading", f"{prefix}{num}. {heading}")
            else:
                _add_section_heading_table(root, num, heading, section_heading_widths, doc=doc)
            for sub in section.get("subsections", []):
                render(sub, level + 1)
            _render_paragraphs(root, section.get("paragraphs", []), primary_bullet=BULLET_L1, doc=doc)
            _render_subparagraphs(root, section, doc=doc)
        elif level == 2:
            # □ 위에 동일 폰트/줄간격의 빈 공간 자동 삽입
            _add_h2_spacer(root, doc)
            prefix = _role_prefix(doc, "h2")
            _add_role_para(root, doc, "h2", f"{prefix}{BULLET_H2} {heading}")
            _render_paragraphs(root, section.get("paragraphs", []), primary_bullet=BULLET_L1, doc=doc)
            _render_subparagraphs(root, section, doc=doc)
            for sub in section.get("subsections", []):
                render(sub, level + 1)
        elif level == 3:
            num = NUM_L3[min(cnt[2] - 1, len(NUM_L3) - 1)]
            prefix = _role_prefix(doc, "l3_heading")
            _add_role_para(root, doc, "l3_heading", f"{prefix}{num}. {heading}")
            _render_paragraphs(root, section.get("paragraphs", []), primary_bullet=BULLET_L1, doc=doc)
            _render_subparagraphs(root, section, doc=doc)
            for sub in section.get("subsections", []):
                render(sub, level + 1)
        else:
            _add_h2_spacer(root, doc)
            prefix = _role_prefix(doc, "h2")
            _add_role_para(root, doc, "h2", f"{prefix}{BULLET_H2} {heading}")
            _render_paragraphs(root, section.get("paragraphs", []), primary_bullet=BULLET_L1, doc=doc)
            _render_subparagraphs(root, section, doc=doc)
            for sub in section.get("subsections", []):
                render(sub, level + 1)

        for note in section.get("notes", []):
            prefix = _role_prefix(doc, "note")
            _add_role_para(root, doc, "note", f"{prefix}※ {_strip(note)}")
        for conc in section.get("conclusions", []):
            prefix = _role_prefix(doc, "body")
            _add_role_para(root, doc, "body", f"{prefix}⇒ {_strip(conc)}")

        # 법령박스/사례박스: 단수 "box" + 복수 "boxes" 모두 처리 (작성자 자동 구조화)
        for box_obj in section.get("boxes", []) or []:
            box_render.render_box(root, box_obj, doc, role_charpr=_role_charpr,
                                  role_parapr=_role_parapr, report_dir=doc.get("_report_dir"))
        if isinstance(section.get("box"), dict):
            box_render.render_box(root, section["box"], doc, role_charpr=_role_charpr,
                                  role_parapr=_role_parapr, report_dir=doc.get("_report_dir"))

        # v13+ IMP-011: section의 표는 단수 "table" + 복수 "tables" + "additional_tables" 모두 처리
        # 작성자 JSON은 보통 "tables: [...]" 복수형 사용
        if "table" in section:
            _add_role_para(root, doc, "spacer", "")
            _render_table_object(root, section["table"], doc=doc)
            # DATA 필드명갭 fix: id 없고 table_id만 있는 표도 캡션 매칭되도록 _table_identity 사용
            _try_insert_chart_caption(root, doc, _table_identity(section["table"]))
        for table_obj in section.get("tables", []) or []:
            _add_role_para(root, doc, "spacer", "")
            _render_table_object(root, table_obj, doc=doc)
            _try_insert_chart_caption(root, doc, _table_identity(table_obj))
        for table_obj in section.get("additional_tables", []) or []:
            _add_role_para(root, doc, "spacer", "")
            _render_table_object(root, table_obj, doc=doc)
            _try_insert_chart_caption(root, doc, _table_identity(table_obj))

    # 첫 섹션 시작 직전에 페이지 분리 (의결서: 별 지/목차 → 본문 페이지 분리)
    sections_list = doc.get("sections", [])
    if sections_list and doc.get("doc_type") == "의결서":
        _force_page_break(root, doc, "spacer")
    for s in sections_list:
        render(s, 1)

    # 붙임
    for i, att in enumerate(doc.get("attachments", []), 1):
        _add_role_para(root, doc, "attach", f"붙임{i}  {att}")

    # 담당자 표
    contacts = doc.get("contacts", [])
    if contacts:
        _add_role_para(root, doc, "spacer", "")
        rows = [["담당 부서", "담당자", "연락처"]]
        for c in contacts:
            rows.append([c.get("dept", ""), c.get("name", ""), c.get("tel", "")])
        _add_table(root, rows, col_count=3, doc=doc)

    # HWPX-111: encoding='unicode'는 xml_declaration=True를 무시하므로 수동 prefix
    return _tostring_with_declaration(root)


def _tostring_with_declaration(root):
    """HWPX-111 SoR: ET.tostring(encoding='unicode')는 xml_declaration 인자를
    무시하고 <?xml ?> 선언을 출력하지 않음. 한컴 HWPX 사양은 모든 XML 파트가
    UTF-8 선언을 포함해야 하므로 수동으로 prefix.
    """
    body = ET.tostring(root, encoding="unicode")
    if body.startswith("<?xml"):
        return body
    return '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + body


# ═══════════════════════════════════════════════════════════════
# 보도자료 section0.xml 빌드
# ═══════════════════════════════════════════════════════════════

# HWPX-038 SoR (v18+ 정책 준수): 보도자료 스타일 ID 외부화.
# REFERENCE_PRESS_STYLE을 기본값으로 사용하고, style.json의 role_styles["press_*"]로 양식별 override.
REFERENCE_PRESS_STYLE = {
    "title":      {"pp": "39", "cp": "48"},
    "subtitle":   {"pp": "39", "cp": "49"},
    "lead_first": {"pp": "40", "cp": "50"},
    "lead_rest":  {"pp": "41", "cp": "50"},
    "policy":     {"pp": "42", "cp": "53"},
    "body_h1":    {"pp": "47", "cp": "54"},
    "body_h2":    {"pp": "48", "cp": "54"},
    "body_p":     {"pp": "49", "cp": "54"},
    "contact":    {"pp": "55", "cp": "64"},
    "attach":     {"pp": "56", "cp": "66"},
    "blank":      {"pp": "43", "cp": "50"},
}


def _build_press_section(doc, template_files):
    """보도자료용 section0.xml 생성"""
    base_xml = base64.b64decode(template_files["Contents/section0.xml"]).decode("utf-8")
    root = ET.fromstring(base_xml)

    # 기존 단락 제거 (첫 번째 제외)
    paras = root.findall(f"{{{HP}}}p")
    for p in paras[1:]:
        root.remove(p)

    date = doc.get("date", _today())

    # HWPX-038 SoR: REFERENCE_PRESS_STYLE을 기본값으로 + style.json role_styles로 override
    S = {k: dict(v) for k, v in REFERENCE_PRESS_STYLE.items()}
    role_styles = (doc.get("_style_definition") or {}).get("role_styles") or {}
    for role_name, override in role_styles.items():
        if not isinstance(role_name, str) or not role_name.startswith("press_"):
            continue
        short = role_name[len("press_"):]  # e.g. press_title → title
        if short in S and isinstance(override, dict):
            if override.get("pp"):
                S[short]["pp"] = str(override["pp"])
            if override.get("cp"):
                S[short]["cp"] = str(override["cp"])
            # HWPX-039: press_* role 의 leading_spaces 도 함께 흡수
            if "leading_spaces" in override or "leadingSpaces" in override:
                S[short]["leading_spaces"] = override.get(
                    "leading_spaces", override.get("leadingSpaces")
                )

    # HWPX-039: press 본문 prefix 공백을 leading_spaces 로 통일.
    # REFERENCE_PRESS_STYLE 기본값: body_h1=0, body_h2=1, body_p=2 (□/○/- 들여쓰기 단계)
    _press_default_leading = {
        "title": 0, "subtitle": 0, "lead_first": 0, "lead_rest": 0,
        "policy": 1, "body_h1": 0, "body_h2": 1, "body_p": 2,
        "contact": 0, "attach": 0, "blank": 0,
    }
    for _r, _ls in _press_default_leading.items():
        S[_r].setdefault("leading_spaces", _ls)

    def _press_lead(style_key):
        try:
            return " " * max(int(S[style_key].get("leading_spaces", 0)), 0)
        except (TypeError, ValueError):
            return ""

    def ap(text, style):
        _add_para(root, text, pp=style["pp"], cp=style["cp"])

    # 보도자료 헤더 표
    online = doc.get("press_time_online", f"{date} 12:00 이후")
    print_t = doc.get("press_time_print", f"{date} 조간부터")
    _add_table(root, [
        ["보도자료", ""],
        ["보도시점", f"(온라인) {online}\n(지  면) {print_t}"],
    ], col_count=2)
    ap("", S["blank"])

    # 대제목 + 부제목
    ap(doc.get("title", "보도자료 제목"), S["title"])
    if doc.get("subtitle"):
        ap(doc["subtitle"], S["subtitle"])
    ap("", S["blank"])

    # 리드문 — HWPX-039: lead_first / lead_rest 각각의 leading_spaces 적용
    for i, line in enumerate(doc.get("lead_lines", [])):
        style_key = "lead_first" if i == 0 else "lead_rest"
        style = S[style_key]
        ap(f"{_press_lead(style_key)}- {_strip(line)}", style)
    if doc.get("lead_lines"):
        ap("", S["blank"])

    # 관련 국정과제 — HWPX-039: policy.leading_spaces 적용
    if doc.get("policy_ref"):
        ap(f"{_press_lead('policy')}【관련 국정과제】 {doc['policy_ref']}", S["policy"])
        ap("", S["blank"])

    # 본문
    cnt = [0, 0, 0]

    def render(s, level):
        cnt[level - 1] += 1
        for i in range(level, 3):
            cnt[i] = 0
        heading = _strip(s.get("heading", ""))

        # HWPX-039: body_h1/h2/p 각각의 leading_spaces 로 prefix 통일
        if level == 1:
            ap(f"{_press_lead('body_h1')}□ {heading}", S["body_h1"])
            for sub in s.get("subsections", []):
                render(sub, level + 1)
            for para in s.get("paragraphs", []):
                ap(f"{_press_lead('body_h2')}○ {_strip(para)}", S["body_p"])
        elif level == 2:
            ap(f"{_press_lead('body_h2')}○ {heading}", S["body_h2"])
            for para in s.get("paragraphs", []):
                ap(f"{_press_lead('body_p')}- {_strip(para)}", S["body_p"])
            for sub in s.get("subsections", []):
                render(sub, level + 1)
        else:
            num = NUM_L3[min(cnt[2] - 1, len(NUM_L3) - 1)]
            ap(f"{_press_lead('body_p')}{num}. {heading}", S["body_p"])
            for para in s.get("paragraphs", []):
                ap(f"{_press_lead('body_p')} - {_strip(para)}", S["body_p"])

        for note in s.get("notes", []):
            ap(f"{_press_lead('body_p')}※ {_strip(note)}", S["body_p"])
        for conc in s.get("conclusions", []):
            ap(f"{_press_lead('body_p')}⇒ {_strip(conc)}", S["body_p"])

        if "table" in s:
            rows = s["table"].get("rows", [])
            if rows:
                ap("", S["blank"])
                _add_table(root, rows)
                ap("", S["blank"])

    for s in doc.get("sections", []):
        render(s, 1)

    # 담당자
    contacts = doc.get("contacts", [])
    if contacts:
        ap("", S["blank"])
        rows = [["담당 부서", "담당자", "연락처"]]
        for c in contacts:
            rows.append([c.get("dept", ""), c.get("name", ""), c.get("tel", "")])
        _add_table(root, rows, col_count=3)

    # 붙임
    for i, att in enumerate(doc.get("attachments", []), 1):
        ap(f"붙임{i}  {att}", S["attach"])

    # HWPX-111: encoding='unicode'는 xml_declaration=True를 무시하므로 수동 prefix
    return _tostring_with_declaration(root)


# ═══════════════════════════════════════════════════════════════
# 메인 생성 함수
# ═══════════════════════════════════════════════════════════════

def create_gov_hwpx(doc: dict) -> str:
    """
    JSON dict → HWPX 파일 생성 (의존성 없음)

    Parameters:
        doc: 문서 데이터 딕셔너리
            - title: 제목
            - doc_type: "서면보고" | "보도자료"
            - date, dept, author: 메타 정보
            - sections: [{heading, paragraphs, subsections, table, notes, conclusions}]
            - contacts: [{dept, name, tel}]
            - attachments: [str]
            - output: 출력 파일 경로
            # 보도자료 전용:
            - subtitle, press_time_online, press_time_print
            - lead_lines, policy_ref

    Returns:
        저장된 파일 경로
    """
    import json  # 모듈 상단 import 누락에 대비 (CLI 외 경로에서 호출 시 안전)

    doc_type = doc.get("doc_type", doc.get("_templateType", "서면보고"))
    if doc_type in ("press", "보도자료"):
        doc_type = "보도자료"

    template = _load_template(doc_type, doc.get("_template_hwpx", ""))

    # v18+ 정상화: style.json header_patch[] 명세를 양식 header.xml에 주입.
    # 본문 변환 전에 신규 charPr/paraPr/borderFill을 등록해 두어야 본문에서 참조 가능.
    # HWPX-025 SoR: _apply_style_header_patch는 idempotent — `_apply_header_patch`가
    # 동일 id 중복 시 skip 처리하므로 create_gov_hwpx와 create_gov_hwpx_bytes 두 함수에서
    # 각각 호출되어도 이중 주입 없음. doc 객체에 _header_patch_applied 플래그를 set하여
    # 동일 doc에 대한 재호출 방지(테스트 환경에서 두 함수를 같은 doc으로 연속 호출 시).
    if not doc.get("_header_patch_applied"):
        template = _apply_style_header_patch(template, doc)
        doc["_header_patch_applied"] = True
    else:
        template = _apply_style_header_patch(template, doc)  # idempotent — 이미 주입된 patch는 skip
    # 박스(법령/사례) 프레임 정의를 header.xml 끝에 추가 + 순번 기록 (헤더 패치 직후, 본문 빌드 전).
    template = box_render.inject_box_frames(template, doc)

    # v12+ provenance 메모 수집: 본문 텍스트에 ※(출처 #N) 마커 in-place 삽입 +
    # doc["_provenance_trace_notes"]에 적재. _build_*_section()이 이를 본문에 반영.
    _collect_provenance_for_memos(doc)

    # section0.xml 생성
    if doc_type == "보도자료":
        new_section = _build_press_section(doc, template)
    else:
        new_section = _build_report_section(doc, template)

    # HWPX ZIP 조립
    output_path = doc.get("output", "보고서.hwpx")
    buf = io.BytesIO()

    # v14+ IMP-010: 차트 PNG BinData 추가 + content.hpf manifest 갱신
    pending_images = doc.get("_pending_chart_images") or []

    def _maybe_inject_to_manifest(filename: str, raw: bytes) -> bytes:
        """content.hpf의 <opf:manifest>에 신규 BinData opf:item 추가."""
        if filename != "Contents/content.hpf" or not pending_images:
            return raw
        text = raw.decode("utf-8")
        new_items = []
        for img in pending_images:
            new_items.append(
                f'<opf:item id="{img["image_id"]}" href="{img["filename_in_zip"]}" '
                f'media-type="{img["media_type"]}" isEmbeded="1"/>'
            )
        # </opf:manifest> 앞에 신규 item 삽입
        injection = "\n".join(new_items)
        if "</opf:manifest>" in text:
            text = text.replace("</opf:manifest>", f"{injection}</opf:manifest>")
        return text.encode("utf-8")

    def _inject_binitem_to_header(filename: str, raw: bytes) -> bytes:
        """HWPX-019 SoR: header.xml의 <hh:binDataList>에 신규 <hh:binItem> 등록.

        차트 PNG 삽입 4단계 중 누락되었던 binItem 등록을 추가:
          1) BinData/<id>.png (zip)  2) content.hpf opf:manifest  3) header.xml binItem  4) section0.xml hp:pic
        binItem id는 정수 (HWPX-020 SoR). binaryItemIDRef와 일치시킨다.
        """
        if filename != "Contents/header.xml" or not pending_images:
            return raw
        text = raw.decode("utf-8")
        new_items = []
        for img in pending_images:
            # numeric id 우선, 없으면 image_id 문자열 그대로
            iid = img.get("binitem_id_numeric") or img["image_id"]
            new_items.append(
                f'<hh:binItem type="embedding" id="{iid}" format="png"/>'
            )
        injection = "\n".join(new_items)
        if "</hh:binDataList>" in text:
            text = text.replace("</hh:binDataList>", f"{injection}</hh:binDataList>")
        elif "<hh:binDataList" in text:
            # 빈 컨테이너 <hh:binDataList/> 처리
            text = text.replace(
                "<hh:binDataList/>",
                f"<hh:binDataList>{injection}</hh:binDataList>"
            )
        else:
            # binDataList 컨테이너 없음 - <hh:refList> 안에 삽입 시도
            text = text.replace(
                "</hh:refList>",
                f"<hh:binDataList>{injection}</hh:binDataList></hh:refList>",
                1,
            )
        return text.encode("utf-8")

    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for filename, b64_data in template.items():
            # HWPX-106: 메타 키 skip (__streaming_temp_paths__ 등)
            if filename.startswith("__") and filename.endswith("__"):
                continue
            # HWPX-106: streaming 모드 marker 감지 → 임시 파일에서 chunked write (메모리 절약)
            if isinstance(b64_data, str) and b64_data.startswith("__streaming_path__:"):
                _tmp_path = b64_data[len("__streaming_path__:"):]
                if os.path.exists(_tmp_path):
                    with open(_tmp_path, "rb") as src, zf.open(filename, "w") as dst:
                        while True:
                            chunk = src.read(65536)
                            if not chunk:
                                break
                            dst.write(chunk)
                    continue
                else:
                    sys.stderr.write(f"⚠ HWPX-106 streaming temp 파일 없음: {_tmp_path}\n")
                    continue
            raw = base64.b64decode(b64_data)

            if filename == "mimetype":
                # mimetype은 압축하지 않음 (HWPX 규격)
                zf.writestr(filename, raw, compress_type=zipfile.ZIP_STORED)
            elif filename == "Contents/section0.xml":
                # 새로 생성한 section 사용
                zf.writestr(filename, new_section.encode("utf-8"))
            elif filename == "Contents/content.hpf":
                # manifest에 신규 BinData opf:item 삽입
                zf.writestr(filename, _maybe_inject_to_manifest(filename, raw))
            elif filename == "Contents/header.xml":
                # HWPX-019 SoR: header.xml의 <hh:binDataList>에 binItem 등록
                # 단, _apply_header_patch 적용된 header가 doc["_header_xml_bytes"]에 있으면 우선
                base = doc.get("_header_xml_bytes") or raw
                zf.writestr(filename, _inject_binitem_to_header(filename, base))
            else:
                # 나머지는 템플릿 그대로
                zf.writestr(filename, raw)

        # v14+ IMP-010: 차트 PNG 파일 BinData/에 추가
        for img in pending_images:
            try:
                with open(img["src_png_path"], "rb") as pf:
                    png_bytes = pf.read()
                zf.writestr(img["filename_in_zip"], png_bytes)
            except OSError as e:
                print(f"   ⚠ 차트 PNG 추가 실패: {img['src_png_path']}: {e}")

    # 파일로 저장 — 락 충돌 시 친절한 안내 + 옵션에 따라 자동 접미사 부여
    output_path = _resolve_writable_output_path(output_path, doc.get("_auto_suffix", False))
    try:
        with open(output_path, "wb") as f:
            f.write(buf.getvalue())
    except PermissionError as e:
        raise PermissionError(
            f"\n⚠ 출력 파일에 쓸 수 없습니다: {output_path}\n"
            f"   원인: 한글(HWP) 또는 다른 뷰어가 해당 파일을 열고 있을 가능성이 큽니다.\n"
            f"   해결 방법 (택1):\n"
            f"     1) 한글·미리보기 창을 닫고 다시 실행\n"
            f"     2) 다른 출력 경로를 --output 인자로 지정\n"
            f"     3) --auto-suffix 옵션 사용 — 락 발견 시 자동으로 _v2, _v3 접미사를 붙여 저장\n"
            f"   원본 에러: {e}"
        ) from e

    print(f"✅ HWPX 생성 완료: {output_path} ({os.path.getsize(output_path):,} bytes)")

    # SSOT 출처 메모를 별도 메타 파일로 추출 (본문에는 포함되지 않음)
    trace_notes = doc.get("_ssot_trace_notes") or []
    if trace_notes:
        trace_path = os.path.splitext(output_path)[0] + "_ssot_trace.json"
        with open(trace_path, "w", encoding="utf-8") as tf:
            json.dump({
                "source_hwpx": os.path.basename(output_path),
                "trace_count": len(trace_notes),
                "notes": trace_notes,
                "comment": "본문에서 분리된 SSOT 출처 메모. v12+부터는 provenance 스키마와 _provenance_trace.json을 우선 사용 권장.",
            }, tf, ensure_ascii=False, indent=2)
        print(f"📝 SSOT 출처 메모 추출: {trace_path} ({len(trace_notes)}개)")

    # v12+ provenance 메모 trace를 별도 메타 파일로 저장 (본문은 ※(출처 #N) 마커로 표시됨)
    prov_notes = doc.get("_provenance_trace_notes") or []
    if prov_notes:
        prov_path = os.path.splitext(output_path)[0] + "_provenance_trace.json"
        with open(prov_path, "w", encoding="utf-8") as pf:
            json.dump({
                "source_hwpx": os.path.basename(output_path),
                "memo_count": len(prov_notes),
                "memos": prov_notes,
                "comment": (
                    "본문 ※(출처 #N) 마커와 1:1 대응되는 출처 메타데이터. "
                    "각 memo는 1개 이상의 provenance(로컬 파일 경로/외부 URL/발췌/SHA256/SSOT 키)를 포함. "
                    "한글 hp:memo 정식 삽입은 후속 보완 예정 — 현재는 본문 마커 + 본 메타 파일로 사용자 검증 100% 가능."
                ),
            }, pf, ensure_ascii=False, indent=2)
        print(f"🔖 provenance 메모 추출: {prov_path} ({len(prov_notes)}개)")

    # P-017 SoR: evidence_excerpt 400자 초과분 원본 보존
    prov_full = doc.get("_provenance_full") or {}
    if prov_full:
        full_path = os.path.splitext(output_path)[0] + "_provenance_full.json"
        with open(full_path, "w", encoding="utf-8") as ff:
            json.dump({
                "source_hwpx": os.path.basename(output_path),
                "truncated_count": len(prov_full),
                "entries": prov_full,
                "comment": (
                    "evidence_excerpt가 400자(P-017 SoR) 초과한 항목의 원문 전문 보존. "
                    "본문/메모/trace에는 …로 truncate된 텍스트가 들어가고, 본 파일에는 원문 그대로 저장됨. "
                    "키 포맷: '<source_id>::<ssot_key>' 또는 '<source_id>'."
                ),
            }, ff, ensure_ascii=False, indent=2)
        print(f"📚 provenance 원본 보존: {full_path} ({len(prov_full)}건)")

    # 변환 notice (표지 로고 처리 상태 등) — 별도 파일로 추출
    notices = doc.get("_notices") or []
    # HWPX-103 SoR — chart_decision='defer'된 차트 목록을 별도 메타로 보존
    deferred_charts = doc.get("_deferred_charts") or []
    if notices or deferred_charts:
        notices_path = os.path.splitext(output_path)[0] + "_notices.json"
        notice_payload = {
            "source_hwpx": os.path.basename(output_path),
            "notice_count": len(notices),
            "notices": notices,
            "comment": "컨버터가 변환 중 결정한 사항 (표지 로고 처리·차후 보완 항목 등). 사용자 검수 시 참고.",
        }
        if deferred_charts:
            # HWPX-103: 다음 라운드까지 보류된 차트 명세
            notice_payload["deferred_charts"] = deferred_charts
            notice_payload["deferred_charts_count"] = len(deferred_charts)
        with open(notices_path, "w", encoding="utf-8") as nf:
            json.dump(notice_payload, nf, ensure_ascii=False, indent=2)
        if deferred_charts:
            print(
                f"📋 변환 notice 추출: {notices_path} "
                f"(notice {len(notices)}건 + HWPX-103 defer {len(deferred_charts)}건)"
            )
        else:
            print(f"📋 변환 notice 추출: {notices_path} ({len(notices)}건)")

    # v13+ IMP-008: 페이지별 변경 보고 자동 생성 (오케 §29-2 + 컨버터 Agent.md 의무)
    # v14+ P-013 (SCHEMA-001): doc["_report_dir"]이 주어지면 보고서 폴더의 05_final/에 저장.
    _write_page_change_report(output_path, doc, report_dir=doc.get("_report_dir", ""))

    # HWPX-095 (SCHEMA-017): style_mapping_report.md 자동 생성
    try:
        _write_style_mapping_report(output_path, doc, report_dir=doc.get("_report_dir", ""))
    except Exception as exc:
        sys.stderr.write(f"⚠ style_mapping_report 생성 실패: {exc}\n")

    return output_path


def _write_page_change_report(output_path: str, doc: dict, report_dir: str = "") -> None:
    """v13+ IMP-008 — 변환 직후 conversion_page_change_report.{json,md} 자동 생성.

    렌더링 전에는 실제 페이지 번호 확정 불가하므로 `page_count_known: false` +
    모든 sections·chart_candidates를 `unresolved_items`로 등록. 체커가 렌더링 후
    페이지 번호 확정.

    v14+ P-013 (SCHEMA-001): report_dir이 주어지면 `<report_dir>/05_final/`에
    저장. 보고서 폴더 컨벤션을 보장. report_dir이 비어있으면 HWPX 출력 폴더에
    저장 (기존 동작).
    """
    import json as _json
    base = os.path.basename(output_path)

    # P-013: report_dir 우선, 없으면 HWPX 출력 폴더 fallback.
    if report_dir:
        out_dir = os.path.join(report_dir, "05_final")
        os.makedirs(out_dir, exist_ok=True)
    else:
        out_dir = os.path.dirname(output_path) or "."

    sections = doc.get("sections") or []
    appendices = doc.get("appendices") or []
    chart_candidates = doc.get("chart_candidates") or []

    unresolved = []
    for i, s in enumerate(sections):
        # SCHEMA-023: merge_chapter_drafts.py가 주입한 `_chapter_id` 메타를
        # 체커가 violation별로 추적할 수 있도록 `chapter_id`로 복사.
        sec_chapter_id = s.get("_chapter_id") or s.get("chapter_id")
        unresolved.append({
            "json_path": f"$.sections[{i}]",
            "chapter_id": sec_chapter_id,
            "heading": s.get("heading", "?"),
            "reason": "렌더링 전에는 실제 페이지 번호 확정 불가",
            "required_next_agent": "checker",
            "needs_checker": True,
        })
        for j, sub in enumerate(s.get("subsections", []) or []):
            for k, tbl in enumerate(sub.get("tables", []) or []):
                unresolved.append({
                    "json_path": f"$.sections[{i}].subsections[{j}].tables[{k}]",
                    "chapter_id": sec_chapter_id,
                    "heading": f"{s.get('heading')} > {sub.get('heading')} > {tbl.get('title', tbl.get('id', '?'))}",
                    "reason": "표 레이아웃·넘침 검수 필요",
                    "required_next_agent": "checker",
                    "needs_checker": True,
                })
        for k, tbl in enumerate(s.get("tables", []) or []):
            unresolved.append({
                "json_path": f"$.sections[{i}].tables[{k}]",
                "chapter_id": sec_chapter_id,
                "heading": f"{s.get('heading')} > {tbl.get('title', tbl.get('id', '?'))}",
                "reason": "표 레이아웃·넘침 검수 필요",
                "required_next_agent": "checker",
                "needs_checker": True,
            })
    for ap in appendices:
        unresolved.append({
            "json_path": f"appendices#{ap.get('id', '?')}",
            "heading": ap.get("title", "?"),
            "reason": f"별지 병합 검수 ({ap.get('merge_mode', '?')})",
            "required_next_agent": "checker",
            "needs_checker": True,
        })
    # HWPX-041 SoR: chart_decision 사후 게이트
    # - approve / skip: 이미 처리됨 → unresolved 제외
    # - defer (또는 pending/미정): 사용자 결정 대기 → unresolved 포함
    for c in chart_candidates:
        decision_norm, _ = _normalize_chart_decision(
            c.get("chart_decision"), chart_id=c.get("chart_id")
        )
        if decision_norm in ("approve", "skip"):
            # 결정 완료된 차트는 unresolved 에서 제외
            continue
        unresolved.append({
            "json_path": f"chart_candidates#{c.get('chart_id', '?')}",
            "heading": c.get("title", "?"),
            "reason": f"차트 배치 검수 (chart_decision={decision_norm})",
            "required_next_agent": "grapher",
            "needs_checker": True,
            "needs_grapher": True,
        })

    report = {
        "source_json": doc.get("_source_files", ["?"])[0] if isinstance(doc.get("_source_files"), list) else "?",
        "output_hwpx": base,
        "reference_hwpx": doc.get("_template_hwpx", "") or None,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "page_count_known": False,
        "total_pages": 0,
        "changed_pages": [],
        "unresolved_items": unresolved,
        "comment": (
            "v13+ IMP-008: 렌더링 전에는 페이지 번호 확정 불가. 체커가 render_hwpx.py 실행 후 "
            "본 보고서의 changed_pages를 page_count_known=true로 갱신해야 함."
        ),
    }

    json_path = os.path.join(out_dir, "conversion_page_change_report.json")
    with open(json_path, "w", encoding="utf-8") as jf:
        _json.dump(report, jf, ensure_ascii=False, indent=2)

    md_lines = [
        f"# 페이지별 변경 보고서 (컨버터, v13+ IMP-008)",
        f"",
        f"- **source HWPX**: `{base}`",
        f"- **reference template**: `{report['reference_hwpx']}`",
        f"- **created**: {report['created_at']}",
        f"- **page_count_known**: {report['page_count_known']} (렌더링 후 체커가 확정)",
        f"- **unresolved items**: {len(unresolved)}건",
        f"",
        f"## Unresolved Items",
        f"",
    ]
    for u in unresolved:
        md_lines.append(f"- `{u['json_path']}` — {u.get('heading', '?')[:80]} → next: **{u['required_next_agent']}**")
    md_lines.append("")
    md_lines.append("> 체커가 본 보고서를 입력으로 받아 페이지 번호 확정·표 넘침·차트 배치를 검수.")
    md_path = os.path.join(out_dir, "conversion_page_change_report.md")
    with open(md_path, "w", encoding="utf-8") as mf:
        mf.write("\n".join(md_lines))

    print(f"📄 페이지 변경 보고: {json_path} ({len(unresolved)} unresolved items)")


def _write_style_mapping_report(output_path: str, doc: dict, report_dir: str = "") -> None:
    """HWPX-095 (SCHEMA-017) — 변환 직후 style_mapping_report.md 자동 생성.

    내용:
      - style.json `role_styles[]`에서 role별 charPr/paraPr ID 매핑
      - 컨버터 적용 시점에 fallback이 발동된 role
      - dynamic patch로 주입된 role (SHARED-001)
      - 본문 단락 role별 분포 (작성자 chapter_id 추적용)

    체커 F1~F4 검증의 추적 가능성 근거 자료.
    """
    if report_dir:
        out_dir = os.path.join(report_dir, "05_final")
        os.makedirs(out_dir, exist_ok=True)
    else:
        out_dir = os.path.dirname(output_path) or "."

    styles = _style_map(doc) if isinstance(doc, dict) else {}
    role_styles = styles.get("role_styles", {}) if isinstance(styles, dict) else {}
    if not isinstance(role_styles, dict):
        role_styles = {}

    dynamic_patches = (doc or {}).get("_dynamic_role_patches", {}) or {}
    header_patch_applied = bool((doc or {}).get("_header_patch_applied", False))

    md_path = os.path.join(out_dir, "style_mapping_report.md")
    lines = [
        "# style_mapping_report.md",
        "",
        f"- **생성 시각**: {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}",
        f"- **출력 HWPX**: `{output_path}`",
        f"- **style.json role 수**: {len(role_styles)}",
        f"- **dynamic patch role 수**: {len(dynamic_patches) if isinstance(dynamic_patches, dict) else 0}",
        f"- **header_patch_applied**: {header_patch_applied}",
        "",
        "## Role → charPr/paraPr 매핑",
        "",
        "| role | cp | pp | style_id | 출처 |",
        "|---|---|---|---|---|",
    ]
    for role_name, mapping in sorted(role_styles.items()):
        if not isinstance(mapping, dict):
            continue
        cp = mapping.get("cp", "-")
        pp = mapping.get("pp", "-")
        sid = mapping.get("style_id", "-")
        src = "dynamic" if role_name in dynamic_patches else "style.json"
        lines.append(f"| {role_name} | {cp} | {pp} | {sid} | {src} |")
    if not role_styles:
        lines.append("| (no roles defined) | - | - | - | - |")

    lines += [
        "",
        "## Dynamic Patches (SHARED-001 — style.json 미정의 role 동적 주입)",
        "",
    ]
    if dynamic_patches:
        for role_name, patch in sorted(dynamic_patches.items()):
            if not isinstance(patch, dict):
                continue
            lines.append(f"- **{role_name}** → cp={patch.get('cp', '-')}, pp={patch.get('pp', '-')}")
    else:
        lines.append("- (없음)")
    lines += [
        "",
        "## 체커 F1~F4 검증 참조",
        "",
        "- F1 (style.json 1:1 대조): 본 표의 role과 본문 paragraph의 charPrIDRef/paraPrIDRef 비교",
        "- F2 (header_patch 적용): `header_patch_applied=True` 확인 + dynamic patch 주입 확인",
        "- F3 (위계 검증): note ≤ body ≤ section_heading height 위계",
        "- F4 (하드코딩 탐지): 본 컨버터 코드에 `charPrIDRef.set('숫자')` 리터럴 잔존 여부 grep",
        "",
    ]
    with open(md_path, "w", encoding="utf-8") as mf:
        mf.write("\n".join(lines))
    print(f"📄 style mapping 보고: {md_path}")


def create_gov_hwpx_bytes(doc: dict) -> bytes:
    """
    HWPX를 bytes로 반환 (파일 저장 없이)
    Timely 등 래퍼 플랫폼에서 직접 바이트를 다룰 때 사용.
    """
    doc_type = doc.get("doc_type", doc.get("_templateType", "서면보고"))
    if doc_type in ("press", "보도자료"):
        doc_type = "보도자료"

    template = _load_template(doc_type, doc.get("_template_hwpx", ""))

    # v18+ 정상화: style.json header_patch[] 적용 (create_gov_hwpx와 동일 처리).
    # HWPX-025 SoR: idempotent — 동일 doc에 대해 create_gov_hwpx가 먼저 호출되었더라도
    # _apply_header_patch가 같은 id의 중복 주입을 skip하므로 안전.
    template = _apply_style_header_patch(template, doc)
    doc["_header_patch_applied"] = True
    template = box_render.inject_box_frames(template, doc)  # 박스 프레임 헤더 주입 + 순번 기록

    if doc_type == "보도자료":
        new_section = _build_press_section(doc, template)
    else:
        new_section = _build_report_section(doc, template)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for filename, b64_data in template.items():
            # HWPX-106: 메타 키 + streaming marker 처리
            if filename.startswith("__") and filename.endswith("__"):
                continue
            if isinstance(b64_data, str) and b64_data.startswith("__streaming_path__:"):
                _tmp_path = b64_data[len("__streaming_path__:"):]
                if os.path.exists(_tmp_path):
                    with open(_tmp_path, "rb") as src, zf.open(filename, "w") as dst:
                        while True:
                            chunk = src.read(65536)
                            if not chunk:
                                break
                            dst.write(chunk)
                    continue
                else:
                    continue
            raw = base64.b64decode(b64_data)
            if filename == "mimetype":
                zf.writestr(filename, raw, compress_type=zipfile.ZIP_STORED)
            elif filename == "Contents/section0.xml":
                zf.writestr(filename, new_section.encode("utf-8"))
            else:
                zf.writestr(filename, raw)

    # HWPX-106: streaming temp 파일 정리 (출력 완료 후)
    for _tmp_path in template.get("__streaming_temp_paths__", []) or []:
        try:
            os.unlink(_tmp_path)
        except OSError:
            pass

    return buf.getvalue()


if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="HWPX 공공행정문서 생성기 (Zero-Dependency)")
    parser.add_argument("--type", "-t", choices=["report", "press"], default="report")
    parser.add_argument("--output", "-o", default="")
    parser.add_argument("--json", "-j", required=True, help="JSON 파일 경로")
    parser.add_argument("--template-hwpx", default="", help="외부 HWPX 서식을 베이스로 사용")
    parser.add_argument("--style-json", default="", help="스타일러가 생성한 컨버터용 스타일 JSON")
    # HWPX-047 SoR: case-insensitive 수용 — type=lower 로 정규화 후 choices 검사
    parser.add_argument(
        "--style-preset", default="",
        type=lambda s: (s or "").strip().lower(),
        choices=["", "reference_decision"],
        help="역할별 스타일 ID 프리셋 (대소문자 무관: 'Reference_Decision' 등 허용)",
    )
    parser.add_argument("--auto-suffix", action="store_true",
                        help="출력 파일이 다른 프로세스(한글·뷰어 등)에 락된 경우 자동으로 _v2, _v3 접미사를 붙여 저장")
    parser.add_argument("--report-dir", default="",
                        help="P-013 (SCHEMA-001): 보고서별 작업 폴더. 지정 시 conversion_page_change_report.{json,md}를 <report-dir>/05_final/에 저장. 미지정 시 HWPX 출력 폴더에 저장(기존 동작).")
    args = parser.parse_args()

    import json
    try:
        with open(args.json, "r", encoding="utf-8-sig") as f:
            doc = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        parser.error(f"JSON 파일을 읽을 수 없습니다: {exc}")
        sys.exit(2)

    if args.output:
        doc["output"] = args.output
    if args.template_hwpx:
        doc["_template_hwpx"] = args.template_hwpx
    if args.style_json:
        # HWPX-122 SoR: 인코딩 fallback chain — utf-8-sig (BOM) → utf-8 → cp949 (Windows 한글).
        # 디코딩 실패 시 사용자에 어떤 인코딩으로 저장된 파일인지 친절히 안내.
        style_doc = None
        style_load_errors = []
        for enc in ("utf-8-sig", "utf-8", "cp949"):
            try:
                with open(args.style_json, "r", encoding=enc) as f:
                    style_doc = json.load(f)
                if enc != "utf-8-sig":
                    print(
                        f"   ℹ HWPX-122: style.json을 '{enc}' 인코딩으로 로드 — "
                        f"표준은 UTF-8(권장: BOM 포함). 다음 라운드에서 UTF-8로 재저장 권고.",
                        file=sys.stderr,
                    )
                break
            except UnicodeDecodeError as exc:
                style_load_errors.append(f"{enc}: {exc.reason}")
                continue
            except (OSError, json.JSONDecodeError) as exc:
                parser.error(
                    f"스타일 JSON 파일을 읽을 수 없습니다: {exc}\n"
                    f"   파일 경로: {args.style_json}\n"
                    f"   해결: 메모장(또는 VSCode)으로 열어 'UTF-8'로 다시 저장 후 재시도."
                )
        if style_doc is None:
            parser.error(
                f"스타일 JSON 인코딩 자동 판별 실패. 시도 인코딩: utf-8-sig/utf-8/cp949\n"
                f"   파일 경로: {args.style_json}\n"
                f"   오류: {'; '.join(style_load_errors)}\n"
                f"   해결: 다음 중 하나로 인코딩 통일 후 재시도.\n"
                f"     - VSCode: 우하단 'Save with Encoding' → 'UTF-8 with BOM'\n"
                f"     - 메모장: 다른 이름으로 저장 → 인코딩: UTF-8\n"
                f"     - PowerShell: Get-Content <파일> | Set-Content -Encoding UTF8 <파일>"
            )
        style_payload = style_doc.get("style", style_doc)
        if isinstance(style_payload, dict):
            doc_style = doc.setdefault("style", {})
            doc_style.update(style_payload)
    if args.style_preset:
        style = doc.setdefault("style", {})
        # HWPX-047 SoR: preset 비교는 case-insensitive 로 정규화.
        # 입력 'Reference_Decision', 'REFERENCE_DECISION' 모두 'reference_decision' 으로 저장.
        style["preset"] = str(args.style_preset).strip().lower()
    # HWPX-047: 사용자가 doc.json 에 style.preset 을 직접 넣었을 때도 정규화
    if isinstance(doc.get("style"), dict) and isinstance(doc["style"].get("preset"), str):
        doc["style"]["preset"] = doc["style"]["preset"].strip().lower()
    if args.auto_suffix:
        doc["_auto_suffix"] = True
    if args.report_dir:
        doc["_report_dir"] = args.report_dir

    create_gov_hwpx(doc)

    # v15+ HWPX-083 SoR: agent_messages.jsonl 자동 deliverable 발행
    if args.report_dir:
        try:
            import datetime as _dt
            import uuid as _uuid
            import os as _os
            notes_dir = _os.path.join(args.report_dir, "02_agent_notes")
            _os.makedirs(notes_dir, exist_ok=True)
            log_path = _os.path.join(notes_dir, "agent_messages.jsonl")
            out_path = doc.get("output_path") or doc.get("_output_path") or ""
            event = {
                "id": str(_uuid.uuid4()),
                "ts": _dt.datetime.now().isoformat(timespec="seconds"),
                "actor": "컨버터",
                "kind": "deliverable",
                "summary": "HWPX 생성 완료",
                "refs": {"files": [out_path] if out_path else []},
                "payload": {"section_count": len(doc.get("sections", []))},
            }
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(event, ensure_ascii=False) + "\n")
        except Exception as exc:
            sys.stderr.write(f"⚠ agent_messages.jsonl 자동 기록 실패: {exc}\n")
