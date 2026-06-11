"""
스타일 오버라이드 반영기 (HTML proof 편집 → style.json round-trip)
================================================================
HTML proof 에서 사용자가 편집/추가한 결과(`style_overrides.json`)를 받아
스타일러의 `*_style.json` 에 반영한다. 각 변경/추가 역할은 양식에 없던 새 스타일이므로
**header_patch[]** 항목(신규 charPr/paraPr)으로 등록하고, `role_styles[role]` 을
그 새 ID 로 repoint 한다. 이는 컨버터가 이미 지원하는 메커니즘(_apply_header_patch)이라
변환 결과에 그대로 반영된다.

흐름:
  HTML proof (편집/내보내기) → style_overrides.json
     → apply_style_overrides.py → 갱신된 *_style.json
     → render_style_proof.py --style-json (재확인) → 사용자 승인

사용법:
  python apply_style_overrides.py --template-hwpx <양식.hwpx> \
      --overrides <style_overrides.json> [--style-json <기존 _style.json>] \
      --out <갱신 _style.json>

  --style-json 생략 시 양식에서 자동 도출한 기준에 오버라이드를 얹는다.

단위: HTML proof 는 pt 로 편집 → 본 스크립트가 HWP 1/100pt(=HWPUNIT) 로 환산.
SoR: header_patch 형식은 make_styleMD_skill.md §0.4 와 동일.
"""

import argparse
import json
import os
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_hwpx_style as az  # noqa: E402

HH = az.HH

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass


def pt_to_hwp(pt):
    """pt → HWP 1/100pt(=HWPUNIT) 정수."""
    try:
        return int(round(float(pt) * 100))
    except (TypeError, ValueError):
        return 0


def _font_name_to_id(result):
    """폰트명 → font id 맵 (HANGUL 우선)."""
    name_to_id = {}
    for f in result["fonts"]:
        face, fid = f.get("face"), f.get("id")
        if not face or fid is None:
            continue
        if face not in name_to_id or f.get("lang") == "HANGUL":
            name_to_id[face] = fid
    return name_to_id


def _max_id(result, style):
    """충돌 없는 신규 ID 시작점 = (양식 cp/pp + 기존 header_patch) 최댓값 + 1."""
    ids = [0]
    for c in result["char_prs"]:
        if str(c.get("id", "")).isdigit():
            ids.append(int(c["id"]))
    for p in result["para_prs"]:
        if str(p.get("id", "")).isdigit():
            ids.append(int(p["id"]))
    for patch in style.get("header_patch") or []:
        nid = patch.get("new_id")
        if str(nid).isdigit():
            ids.append(int(nid))
    return max(ids) + 1


def build_charpr_xml(new_id, ov, font_id):
    """편집값 → charPr XML (proof 파서·컨버터 호환). 자식: fontRef, ratio, (bold)."""
    height = pt_to_hwp(ov.get("height", 13))
    color = ov.get("color") or "#000000"
    fid = font_id if font_id is not None else "0"
    bold_el = "<hh:bold/>" if ov.get("bold") else ""
    return (
        f'<hh:charPr id="{new_id}" height="{height}" textColor="{color}" shadeColor="none" '
        f'useFontSpace="0" useKerning="0" symMark="NONE" borderFillIDRef="2">'
        f'<hh:fontRef hangul="{fid}" latin="{fid}" hanja="{fid}" japanese="{fid}" '
        f'other="{fid}" symbol="{fid}" user="{fid}"/>'
        f'<hh:ratio hangul="100" latin="100" hanja="100" japanese="100" other="100" symbol="100" user="100"/>'
        f'{bold_el}</hh:charPr>'
    )


def build_parapr_xml(new_id, ov):
    """편집값 → paraPr XML. margin 은 자식요소 형식(실제 HWPX 양식과 동일)."""
    align = (ov.get("align") or "JUSTIFY").upper()
    intent = pt_to_hwp(ov.get("intent", 0))
    left = pt_to_hwp(ov.get("left", 0))
    ls = int(round(float(ov.get("linespacing", 160) or 160)))
    return (
        f'<hh:paraPr id="{new_id}" tabPrIDRef="0" condense="0" fontLineHeight="0" '
        f'snapToGrid="1" suppressLineNumbers="0" checked="0">'
        f'<hh:align horizontal="{align}" vertical="BASELINE"/>'
        f'<hh:margin><hh:intent value="{intent}" unit="HWPUNIT"/>'
        f'<hh:left value="{left}" unit="HWPUNIT"/><hh:right value="0" unit="HWPUNIT"/>'
        f'<hh:prev value="0" unit="HWPUNIT"/><hh:next value="0" unit="HWPUNIT"/></hh:margin>'
        f'<hh:lineSpacing type="PERCENT" value="{ls}" unit="HWPUNIT"/></hh:paraPr>'
    )


def main():
    ap = argparse.ArgumentParser(description="HTML proof 편집분 → style.json 반영기")
    ap.add_argument("--template-hwpx", required=True, help="폰트 ID 조회용 양식 HWPX")
    ap.add_argument("--overrides", required=True, help="HTML proof 내보내기 JSON")
    ap.add_argument("--style-json", default="", help="기존 _style.json (생략 시 양식에서 자동 도출)")
    ap.add_argument("--out", required=True, help="갱신된 _style.json 출력 경로")
    args = ap.parse_args()

    for path in (args.template_hwpx, args.overrides):
        if not os.path.exists(path):
            print(f"오류: 파일 없음: {path}", file=sys.stderr)
            sys.exit(1)

    result = az.analyze_hwpx(args.template_hwpx)
    name_to_id = _font_name_to_id(result)

    with open(args.overrides, encoding="utf-8") as f:
        overrides = json.load(f)

    if args.style_json and os.path.exists(args.style_json):
        with open(args.style_json, encoding="utf-8") as f:
            style_doc = json.load(f)
    else:
        style_doc = az._role_style_json(result)

    style = style_doc.setdefault("style", style_doc.get("style", {}))
    role_styles = style.setdefault("role_styles", {})
    header_patch = style.setdefault("header_patch", [])

    next_id = _max_id(result, style)
    applied, unregistered_fonts = [], set()

    for role, ov in (overrides.get("roles") or {}).items():
        font_name = (ov.get("font") or "").strip()
        font_id = name_to_id.get(font_name)
        if font_name and font_id is None:
            unregistered_fonts.add(font_name)  # 양식 미등록 폰트 — fontRef 매핑 불가

        cp_id, pp_id = str(next_id), str(next_id + 1)
        next_id += 2

        header_patch.append({
            "kind": "charPr", "new_id": cp_id,
            "definition_xml": build_charpr_xml(cp_id, ov, font_id),
            "purpose": f"{role} — HTML proof 사용자 편집({ov.get('height')}pt/{font_name or '기본폰트'})",
            "used_by_role": [role], "source": "user_html_proof",
        })
        header_patch.append({
            "kind": "paraPr", "new_id": pp_id,
            "definition_xml": build_parapr_xml(pp_id, ov),
            "purpose": f"{role} — 정렬 {ov.get('align')} / 들여쓰기 {ov.get('intent')}pt",
            "used_by_role": [role], "source": "user_html_proof",
        })
        role_styles[role] = {
            "cp": cp_id, "pp": pp_id,
            "leading_spaces": int(ov.get("leading", 0) or 0),
            "source": "user", "sample": f"user-edited:{role}",
        }
        applied.append(role)

    if unregistered_fonts:
        style.setdefault("_warnings", []).append(
            "양식 미등록 폰트(설치/등록 필요, fontRef 미매핑): " + ", ".join(sorted(unregistered_fonts)))
        for fn in sorted(unregistered_fonts):
            print(f"[apply][warn] 양식에 없는 폰트 '{fn}' — fontRef 매핑 생략(기본폰트). "
                  f"실제 HWPX 적용엔 폰트 등록 필요.", file=sys.stderr)

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(style_doc, f, ensure_ascii=False, indent=2)

    print(f"✅ 오버라이드 반영: {args.out}")
    print(f"   적용 역할 {len(applied)}개: {', '.join(applied) or '없음'}")
    print(f"   header_patch 추가 {len(applied) * 2}건 (charPr+paraPr), 신규 ID {next_id - 2 * len(applied)}~{next_id - 1}")


if __name__ == "__main__":
    main()
