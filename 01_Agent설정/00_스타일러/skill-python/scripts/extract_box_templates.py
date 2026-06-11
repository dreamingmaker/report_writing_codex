"""
박스 양식 추출기 (법령박스/사례박스 → box_templates.json)
=========================================================
`보고서서식/박스/*.hwpx` 의 박스(부유 표)를 읽어 컨버터가 재사용할 골격 템플릿을 만든다.

설계(플랜 승인):
  - 박스의 정체성 = **프레임(borderFill: 외곽 실선 + 내부 점선)** + 제목 `< 라벨 >`.
  - 프레임을 위해 **borderFill + paraPr(정렬/여백)만 예약 ID(9000+)로 주입**한다.
    (paraPr 은 폰트를 참조하지 않으므로 안전하게 주입 가능.)
  - 셀 안 글자(charPr)는 주입하지 않고, 컨버터가 **본문 role(body/h2 등)** 로 채워
    보고서 본문과 글꼴이 일관되게 한다. → 양식 폰트 ID 불일치 문제 원천 차단.
  - 제목/본문 텍스트는 `{{TITLE}}` / `{{BODY}}` 마커로 치환. 본문은 컨버터가 여러 줄로 확장.
  - 박스 타입: 파일명(법령/law, 사례/case) 또는 제목셀 텍스트로 식별.

출력 box_templates.json 스키마:
  {
    "version": 1,
    "boxes": {
      "law":  {"tbl_xml": "...{{TITLE}}...{{BODY}}...", "header_defs": [{kind,new_id,definition_xml}],
               "has_title": true, "source_file": "법령박스.hwpx"},
      "case": {...}
    }
  }

사용법:
  python extract_box_templates.py --box-dir <보고서서식/박스> --out <...box_templates.json>
  python extract_box_templates.py --box-dir <...> --out <...>  # 모든 *.hwpx 처리
"""

import argparse
import copy
import json
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"
HH = "http://www.hancom.co.kr/hwpml/2011/head"
HC = "http://www.hancom.co.kr/hwpml/2011/core"
for _pfx, _uri in [("hp", HP), ("hh", HH), ("hc", HC)]:
    ET.register_namespace(_pfx, _uri)

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

TITLE_MARK = "{{TITLE}}"
BODY_MARK = "{{BODY}}"
_TITLE_RE = re.compile(r"^\s*<.+>\s*$")  # 순수 제목 단락: "< 관련 법령 >"


def _ptext(p):
    return "".join(t.text or "" for t in p.findall(f".//{{{HP}}}t"))


def _classify(fname, tbl):
    low = fname.lower()
    if "법령" in fname or "law" in low:
        return "law"
    if "사례" in fname or "case" in low:
        return "case"
    # fallback: 제목 텍스트로 추정
    for p in tbl.iter(f"{{{HP}}}p"):
        if "법령" in _ptext(p):
            return "law"
    return "case"


def _set_single_run_text(p, text):
    """단락 p 의 첫 run <hp:t> 를 text 로, 나머지 run 의 텍스트는 비움."""
    runs = p.findall(f"{{{HP}}}run")
    first = True
    for run in runs:
        ts = run.findall(f"{{{HP}}}t")
        if first and ts:
            ts[0].text = text
            for extra in ts[1:]:
                extra.text = ""
            first = False
        else:
            for t in ts:
                t.text = ""
    if first:  # run/t 가 없으면 하나 생성
        run = runs[0] if runs else ET.SubElement(p, f"{{{HP}}}run")
        t = run.find(f"{{{HP}}}t")
        if t is None:
            t = ET.SubElement(run, f"{{{HP}}}t")
        t.text = text


def _collapse_body_cell(tc):
    """본문 셀의 텍스트 단락들을 1개 {{BODY}} 단락으로 축약 (컨버터가 여러 줄 확장)."""
    sub = tc.find(f"{{{HP}}}subList")
    if sub is None:
        return
    ps = sub.findall(f"{{{HP}}}p")
    text_ps = [p for p in ps if _ptext(p).strip()]
    if not text_ps:
        return
    keep = text_ps[0]
    _set_single_run_text(keep, BODY_MARK)
    for p in text_ps[1:]:
        sub.remove(p)


def extract_one(hwpx_path):
    with zipfile.ZipFile(hwpx_path) as z:
        hdr = ET.fromstring(z.read("Contents/header.xml").decode("utf-8"))
        sec = ET.fromstring(z.read("Contents/section0.xml").decode("utf-8"))

    header_defs = {"borderFill": {}, "paraPr": {}}
    for kind in header_defs:
        for el in hdr.iter(f"{{{HH}}}{kind}"):
            header_defs[kind][el.get("id")] = el

    src_tbl = sec.find(f".//{{{HP}}}tbl")
    if src_tbl is None:
        raise ValueError(f"<hp:tbl> 없음: {hwpx_path}")
    tbl = copy.deepcopy(src_tbl)
    box_type = _classify(os.path.basename(hwpx_path), tbl)

    # --- 제목/본문 마커화 ---
    cells = tbl.findall(f".//{{{HP}}}tc")
    title_p = None
    for p in tbl.iter(f"{{{HP}}}p"):
        if _TITLE_RE.match(_ptext(p).strip()):
            title_p = p
            break
    has_title = title_p is not None
    if has_title:
        _set_single_run_text(title_p, TITLE_MARK)

    # 본문 셀 = (제목 단락을 제외하고) 텍스트가 가장 긴 셀
    def cell_len(tc):
        txt = "".join(_ptext(p) for p in tc.iter(f"{{{HP}}}p")
                      if not (has_title and p is title_p))
        return len(txt.strip())
    body_cell = max(cells, key=cell_len) if cells else None
    if body_cell is not None:
        _collapse_body_cell(body_cell)

    # --- 참조 ID 수집(first-seen 순서) → 토큰화 ---
    # LibreOffice/한컴은 borderFillIDRef 를 '목록상 순번'으로 해석하므로, 고정 ID 를 박지 않고
    # 토큰(@@BF{i}@@ / @@PP{i}@@)으로 두었다가 컨버터가 헤더 끝에 추가한 실제 순번으로 치환한다.
    def _ordered(seq):
        out = []
        for x in seq:
            if x and x not in out:
                out.append(x)
        return out

    bf_refs, pp_refs = [], []
    if tbl.get("borderFillIDRef"):
        bf_refs.append(tbl.get("borderFillIDRef"))
    for tc in tbl.iter(f"{{{HP}}}tc"):
        if tc.get("borderFillIDRef"):
            bf_refs.append(tc.get("borderFillIDRef"))
    for p in tbl.iter(f"{{{HP}}}p"):
        if p.get("paraPrIDRef"):
            pp_refs.append(p.get("paraPrIDRef"))

    valid_pp = [oid for oid in _ordered(pp_refs) if oid in header_defs["paraPr"]]
    # paraPr 정의 내부가 참조하는 borderFill 도 수집 대상에 포함
    for pid in valid_pp:
        for sub in header_defs["paraPr"][pid].iter():
            if sub.get("borderFillIDRef"):
                bf_refs.append(sub.get("borderFillIDRef"))
    valid_bf = [oid for oid in _ordered(bf_refs) if oid in header_defs["borderFill"]]

    bf_idx = {oid: i for i, oid in enumerate(valid_bf)}
    pp_idx = {oid: i for i, oid in enumerate(valid_pp)}

    border_defs = [ET.tostring(header_defs["borderFill"][oid], encoding="unicode") for oid in valid_bf]
    para_defs = []
    for oid in valid_pp:
        el = copy.deepcopy(header_defs["paraPr"][oid])
        for sub in el.iter():
            bf = sub.get("borderFillIDRef")
            if bf in bf_idx:
                sub.set("borderFillIDRef", f"@@BF{bf_idx[bf]}@@")
        para_defs.append(ET.tostring(el, encoding="unicode"))

    # tbl 의 ref 를 토큰으로 (charPrIDRef 는 컨버터가 role 로 덮어쓰므로 유지)
    if tbl.get("borderFillIDRef") in bf_idx:
        tbl.set("borderFillIDRef", f"@@BF{bf_idx[tbl.get('borderFillIDRef')]}@@")
    for tc in tbl.iter(f"{{{HP}}}tc"):
        bf = tc.get("borderFillIDRef")
        if bf in bf_idx:
            tc.set("borderFillIDRef", f"@@BF{bf_idx[bf]}@@")
    for p in tbl.iter(f"{{{HP}}}p"):
        pp = p.get("paraPrIDRef")
        if pp in pp_idx:
            p.set("paraPrIDRef", f"@@PP{pp_idx[pp]}@@")

    return box_type, {
        "tbl_xml": ET.tostring(tbl, encoding="unicode"),
        "border_defs": border_defs,
        "para_defs": para_defs,
        "has_title": has_title,
        "source_file": os.path.basename(hwpx_path),
    }


def main():
    ap = argparse.ArgumentParser(description="박스 양식 추출기 → box_templates.json")
    ap.add_argument("--box-dir", required=True, help="박스 hwpx 폴더 (보고서서식/박스)")
    ap.add_argument("--out", required=True, help="출력 box_templates.json 경로")
    args = ap.parse_args()

    if not os.path.isdir(args.box_dir):
        print(f"[box] 박스 폴더 없음: {args.box_dir} — 스킵", file=sys.stderr)
        sys.exit(0)
    files = sorted(f for f in os.listdir(args.box_dir) if f.lower().endswith(".hwpx"))
    if not files:
        print(f"[box] {args.box_dir} 에 .hwpx 없음 — 스킵", file=sys.stderr)
        sys.exit(0)

    boxes = {}
    for f in files:
        try:
            bt, spec = extract_one(os.path.join(args.box_dir, f))
        except Exception as exc:  # noqa: BLE001
            print(f"[box][warn] {f} 추출 실패: {exc}", file=sys.stderr)
            continue
        boxes[bt] = spec
        print(f"[box] {f} → type={bt} (borderFill {len(spec['border_defs'])}개, "
              f"paraPr {len(spec['para_defs'])}개, title={'유' if spec['has_title'] else '무'})")

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fp:
        json.dump({"version": 1, "boxes": boxes}, fp, ensure_ascii=False, indent=2)
    print(f"✅ box_templates 생성: {args.out} ({len(boxes)}종: {', '.join(boxes)})")


if __name__ == "__main__":
    main()
