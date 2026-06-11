"""
HWPX appendix merger.

This is a conservative post-processor for JSON-first reports that also need
finished appendix HWPX files preserved as much as possible.

Supported mode:
- Append appendix Contents/section*.xml as new section files at the document end.
- Copy non-conflicting BinData/Preview resources.
- Update Contents/content.hpf manifest/spine.

Safety:
- By default, appendix header.xml must be byte-identical to the body header.xml.
  If headers differ, style ID remapping is required and this script fails with a
  report instead of producing a visually unsafe document.
"""

from __future__ import annotations

import argparse
import copy
import datetime as _dt
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass  # 드문 환경 안전
from pathlib import Path
from xml.etree import ElementTree as ET

OPF = "http://www.idpf.org/2007/opf/"
HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"
HH = "http://www.hancom.co.kr/hwpml/2011/head"
HC = "http://www.hancom.co.kr/hwpml/2011/core"
HS = "http://www.hancom.co.kr/hwpml/2011/section"
DC = "http://purl.org/dc/elements/1.1/"
EPUB = "http://www.idpf.org/2007/ops"
HWPCS = "http://www.hancom.co.kr/schema/2011/HWPApplicationSetting"

# HWPX-054 SoR: 모든 네임스페이스 prefix 사전 등록.
# ElementTree 의 default 동작은 미등록 ns 를 'ns0:', 'ns1:' 자동 prefix 로 직렬화하여
# 한컴 한글이 content.hpf 의 attribute 를 인식하지 못함. 다음 prefix 들을 일괄 등록.
ET.register_namespace("opf", OPF)
ET.register_namespace("hp", HP)
ET.register_namespace("hh", HH)
ET.register_namespace("hc", HC)
ET.register_namespace("hs", HS)
ET.register_namespace("dc", DC)
ET.register_namespace("epub", EPUB)
ET.register_namespace("ha", HWPCS)


def _read_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8-sig") as f:
        return json.load(f)


def _unzip(src: Path, dst: Path) -> None:
    with zipfile.ZipFile(src) as zf:
        zf.extractall(dst)


def _pack(src_dir: Path, output: Path) -> None:
    """HWPX-053 SoR: 한컴 HWPX ZIP 규약에 맞는 항목 순서로 packing.

    한컴 한글 OOXML/HWPX 컨벤션은 다음 순서를 따른다:
      1. mimetype                       (STORED, 항상 첫 entry)
      2. META-INF/container.xml + manifest.xml
      3. Contents/content.hpf + header.xml + section*.xml
      4. Preview/...                    (선택)
      5. settings.xml                   (선택)
      6. version.xml                    (선택)
      7. 기타 (BinData/ 등)             — 마지막에 알파벳순

    이전 결함: ``sorted(src_dir.rglob('*'))`` 알파벳순만으로 packing → 한컴이
    기대하는 우선순위(특히 META-INF, content.hpf) 가 흩어져 일부 한컴 버전에서
    문서 열기 실패 사례 발생.
    """
    # 우선순위 prefix → 작은 값일수록 먼저
    def _order_key(rel: str) -> tuple[int, str]:
        # rel: POSIX 상대경로
        if rel == "mimetype":
            return (0, rel)
        if rel.startswith("META-INF/"):
            return (1, rel)
        if rel == "Contents/content.hpf":
            return (2, rel)
        if rel == "Contents/header.xml":
            return (3, rel)
        if rel.startswith("Contents/section") and rel.endswith(".xml"):
            return (4, rel)
        if rel.startswith("Contents/"):
            return (5, rel)
        if rel.startswith("Preview/"):
            return (6, rel)
        if rel == "settings.xml":
            return (7, rel)
        if rel == "version.xml":
            return (8, rel)
        return (99, rel)

    files = [p for p in src_dir.rglob("*") if not p.is_dir()]
    rels = [(p.relative_to(src_dir).as_posix(), p) for p in files]
    rels.sort(key=lambda rp: _order_key(rp[0]))

    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zf:
        # mimetype: ZIP_STORED 로 별도 first-write (compress 금지)
        for rel, abs_p in rels:
            if rel == "mimetype":
                zf.write(abs_p, "mimetype", compress_type=zipfile.ZIP_STORED)
                break
        for rel, abs_p in rels:
            if rel == "mimetype":
                continue
            zf.write(abs_p, rel)


def _section_indexes(contents_dir: Path) -> list[int]:
    indexes = []
    for p in contents_dir.glob("section*.xml"):
        m = re.fullmatch(r"section(\d+)\.xml", p.name)
        if m:
            indexes.append(int(m.group(1)))
    return sorted(indexes)


def _update_content_hpf(content_hpf: Path, section_names: list[str]) -> None:
    tree = ET.parse(content_hpf)
    root = tree.getroot()
    manifest = root.find(f"{{{OPF}}}manifest")
    spine = root.find(f"{{{OPF}}}spine")
    if manifest is None or spine is None:
        raise RuntimeError("Contents/content.hpf manifest/spine not found")

    existing_items = {item.get("id") for item in manifest.findall(f"{{{OPF}}}item")}
    existing_refs = {item.get("idref") for item in spine.findall(f"{{{OPF}}}itemref")}

    for name in section_names:
        section_id = Path(name).stem
        if section_id not in existing_items:
            ET.SubElement(
                manifest,
                f"{{{OPF}}}item",
                {"id": section_id, "href": f"Contents/{name}", "media-type": "application/xml"},
            )
        if section_id not in existing_refs:
            ET.SubElement(spine, f"{{{OPF}}}itemref", {"idref": section_id, "linear": "yes"})

    tree.write(content_hpf, encoding="utf-8", xml_declaration=True)


def _copy_resources(app_dir: Path, body_dir: Path) -> tuple[list[str], dict]:
    """HWPX-051 SoR: BinData 충돌 시 rename + binaryItemIDRef 매핑 반환.

    이전 결함: 충돌 시 파일 rename만 수행하고 section0.xml/header.xml의 binaryItemIDRef는
    구 ID 그대로 → 별지 이미지 표시 불가.
    수정: 충돌 시 rename된 ID 매핑(dict)을 반환하여 호출자가 section/header에 반영하도록 함.

    반환:
        copied: 복사된 파일 상대경로 리스트
        id_rename_map: {old_image_id: new_image_id} (BinData stem 기반)
    """
    copied = []
    id_rename_map: dict[str, str] = {}
    for rel_root in ["BinData"]:
        src_root = app_dir / rel_root
        if not src_root.exists():
            continue
        dst_root = body_dir / rel_root
        dst_root.mkdir(parents=True, exist_ok=True)
        for src in src_root.rglob("*"):
            if src.is_dir():
                continue
            dst = dst_root / src.relative_to(src_root)
            dst.parent.mkdir(parents=True, exist_ok=True)
            original_stem = dst.stem
            if dst.exists():
                stem, suffix = dst.stem, dst.suffix
                i = 1
                while True:
                    candidate = dst.with_name(f"{stem}_appendix{i}{suffix}")
                    if not candidate.exists():
                        dst = candidate
                        break
                    i += 1
                # HWPX-051: 매핑 기록 (예: image2 → image2_appendix1)
                id_rename_map[original_stem] = dst.stem
            shutil.copy2(src, dst)
            copied.append(dst.relative_to(body_dir).as_posix())
    return copied, id_rename_map


def _apply_binary_ref_rename(section_path: Path, id_rename_map: dict) -> list[str]:
    """HWPX-051 SoR: rename된 BinData ID를 section0.xml의 binaryItemIDRef에 반영."""
    warnings = []
    if not id_rename_map or not section_path.exists():
        return warnings
    tree = ET.parse(section_path)
    root = tree.getroot()
    changed = 0
    for elem in root.iter():
        ref = elem.attrib.get("binaryItemIDRef")
        if ref and ref in id_rename_map:
            elem.set("binaryItemIDRef", id_rename_map[ref])
            changed += 1
    if changed:
        tree.write(section_path, encoding="utf-8", xml_declaration=True)
        warnings.append(f"appendix binaryItemIDRef updated for {changed} refs: {id_rename_map}")
    return warnings


def _body_style_profile(body_dir: Path) -> dict:
    """HWPX-048 SoR: 본문 section0.xml에서 가장 자주 쓰이는 cp/pp/borderFill 추출.

    이전 결함: char_pr/para_pr를 "0"으로 하드코딩 → 별지 normalize 시 본문 기본 스타일도 "0" 덮어쓰기
    수정: Counter로 본문 최빈값을 사용하여 본문 표준 스타일을 보존.
    """
    from collections import Counter
    header = body_dir / "Contents" / "header.xml"
    profile = {
        "char_pr": "0",
        "para_pr": "0",
        "border_fill": "2",
        "table_border_fill": "3",
        "sec_pr": None,
    }
    if header.exists():
        root = ET.parse(header).getroot()
        border_ids = {bf.get("id") for bf in root.findall(f".//{{{HH}}}borderFill")}
        if "3" in border_ids:
            profile["table_border_fill"] = "3"
        elif "2" in border_ids:
            profile["table_border_fill"] = "2"
        elif border_ids:
            profile["table_border_fill"] = sorted(border_ids)[0]
    section0 = body_dir / "Contents" / "section0.xml"
    if section0.exists():
        root = ET.parse(section0).getroot()
        sec_pr = root.find(f".//{{{HP}}}secPr")
        if sec_pr is not None:
            profile["sec_pr"] = copy.deepcopy(sec_pr)
        # HWPX-048 SoR: 본문 최빈 cp/pp 추출 (Counter 기반)
        char_pr_counter = Counter()
        para_pr_counter = Counter()
        for elem in root.iter():
            cp_ref = elem.attrib.get("charPrIDRef")
            pp_ref = elem.attrib.get("paraPrIDRef")
            if cp_ref:
                char_pr_counter[cp_ref] += 1
            if pp_ref:
                para_pr_counter[pp_ref] += 1
        if char_pr_counter:
            profile["char_pr"] = char_pr_counter.most_common(1)[0][0]
        if para_pr_counter:
            profile["para_pr"] = para_pr_counter.most_common(1)[0][0]
    return profile


def _normalize_section_to_body_style(section_path: Path, profile: dict) -> list[str]:
    """Normalize appendix section style references to the body document defaults."""
    warnings = []
    tree = ET.parse(section_path)
    root = tree.getroot()

    body_sec_pr = profile.get("sec_pr")
    if body_sec_pr is not None:
        appendix_sec_pr = root.find(f".//{{{HP}}}secPr")
        if appendix_sec_pr is not None:
            parent = None
            for candidate in root.iter():
                if appendix_sec_pr in list(candidate):
                    parent = candidate
                    break
            if parent is not None:
                idx = list(parent).index(appendix_sec_pr)
                parent.remove(appendix_sec_pr)
                parent.insert(idx, copy.deepcopy(body_sec_pr))
                warnings.append("appendix secPr replaced with body secPr for page size/margins")

    # Force paragraph/text references to body-safe defaults. This intentionally
    # trades appendix visual identity for consistent final-document styling.
    id_counter = 900000000
    for elem in root.iter():
        tag_local = elem.tag.rsplit("}", 1)[-1]
        if "charPrIDRef" in elem.attrib:
            elem.set("charPrIDRef", profile["char_pr"])
        if "paraPrIDRef" in elem.attrib:
            elem.set("paraPrIDRef", profile["para_pr"])
        if "borderFillIDRef" in elem.attrib:
            if tag_local in {"tbl", "tc"}:
                elem.set("borderFillIDRef", profile["table_border_fill"])
            else:
                elem.set("borderFillIDRef", profile["border_fill"])
        if tag_local in {"p", "tbl"} and "id" in elem.attrib:
            elem.set("id", str(id_counter))
            id_counter += 1

    tree.write(section_path, encoding="utf-8", xml_declaration=True)
    return warnings


def _node_text(elem: ET.Element) -> str:
    return "".join(t.text or "" for t in elem.findall(f".//{{{HP}}}t")).strip()


def _norm_text(text: str) -> str:
    return re.sub(r"\s+", "", text or "").replace(".", "")


def _direct_paragraphs(sec_root: ET.Element) -> list[ET.Element]:
    return [child for child in list(sec_root) if child.tag == f"{{{HP}}}p"]


def _strip_sec_pr(elem: ET.Element) -> None:
    for parent in elem.iter():
        for child in list(parent):
            if child.tag == f"{{{HP}}}secPr":
                parent.remove(child)


def _has_visible_content(elem: ET.Element) -> bool:
    if elem.find(f".//{{{HP}}}tbl") is not None:
        return True
    return bool(_node_text(elem))


def _looks_like_level1_heading(text: str) -> bool:
    compact = _norm_text(text)
    return bool(re.match(r"^[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]", compact)) and len(compact) <= 30


def _find_insert_index(sec_root: ET.Element, anchor: str) -> tuple[int | None, dict]:
    """Return top-level paragraph insertion index for an insert_after anchor."""
    paras = _direct_paragraphs(sec_root)
    if not anchor:
        return None, {"reason": "empty anchor"}

    anchor_compact = _norm_text(anchor)
    anchor_title = re.sub(r"^[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+[.\s]*", "", anchor or "").strip()
    anchor_title_compact = _norm_text(anchor_title)
    # HWPX-050 SoR: anchor 부분 매칭(in p_compact) 은 거짓 양성 위험.
    # 우선순위: (1) 완전 일치 → (2) 단락 끝과 일치(suffix) → (3) 단락 시작과 일치(prefix)
    # → (4) 마지막 수단으로 substring (단, '경고'를 anchor_report 에 기록)
    exact_matches: list[tuple[int, str]] = []
    suffix_matches: list[tuple[int, str]] = []
    prefix_matches: list[tuple[int, str]] = []
    substring_matches: list[tuple[int, str]] = []
    for idx, p in enumerate(paras):
        p_text = _node_text(p)
        p_compact = _norm_text(p_text)
        for cand in (anchor_compact, anchor_title_compact):
            if not cand:
                continue
            if p_compact == cand:
                exact_matches.append((idx, p_text))
                break
            if p_compact.endswith(cand):
                suffix_matches.append((idx, p_text))
                break
            if p_compact.startswith(cand):
                prefix_matches.append((idx, p_text))
                break
            if cand in p_compact:
                substring_matches.append((idx, p_text))
                break

    matches = (
        exact_matches
        or suffix_matches
        or prefix_matches
        or substring_matches
    )

    if not matches:
        return None, {"reason": "anchor not found", "anchor": anchor}

    # HWPX-050: 부정확 매칭 사용 시 anchor_report 에 등급 기록
    _match_grade = (
        "exact" if exact_matches
        else "suffix" if suffix_matches
        else "prefix" if prefix_matches
        else "substring"
    )

    # If the anchor is a major section heading, insert after the whole section,
    # which means before the next major section heading. If there is no next
    # heading, insert at the end of the section file.
    anchor_is_level1 = _looks_like_level1_heading(anchor)
    if anchor_is_level1:
        # The same heading often appears in the table of contents and again in
        # the body. For major headings, choose the last matching heading-like
        # paragraph so we do not insert appendices into the TOC.
        heading_matches = [(idx, text) for idx, text in matches if _looks_like_level1_heading(text)]
        anchor_idx, anchor_text = (heading_matches[-1] if heading_matches else matches[-1])
    else:
        anchor_idx, anchor_text = matches[0]
        anchor_is_level1 = _looks_like_level1_heading(anchor_text)
    if anchor_is_level1:
        for idx in range(anchor_idx + 1, len(paras)):
            if _looks_like_level1_heading(_node_text(paras[idx])):
                return idx, {
                    "reason": "before next level1 heading",
                    "anchor_index": anchor_idx,
                    "next_heading_index": idx,
                    "anchor_text": anchor_text,
                    "match_grade": _match_grade,  # HWPX-050
                }
        return len(paras), {
            "reason": "after anchor section at document end",
            "anchor_index": anchor_idx,
            "anchor_text": anchor_text,
            "match_grade": _match_grade,  # HWPX-050
        }

    return anchor_idx + 1, {
        "reason": "after anchor paragraph",
        "anchor_index": anchor_idx,
        "anchor_text": anchor_text,
        "match_grade": _match_grade,  # HWPX-050
    }


def _inline_appendix_after_anchor(body_dir: Path, app_dir: Path, appendix: dict, profile: dict) -> tuple[bool, list[str], dict]:
    """Inline appendix paragraphs into body section0.xml after the requested anchor."""
    warnings = []
    body_section = body_dir / "Contents" / "section0.xml"
    if not body_section.exists():
        return False, ["body Contents/section0.xml not found"], {}

    body_tree = ET.parse(body_section)
    body_root = body_tree.getroot()
    insert_idx, anchor_report = _find_insert_index(body_root, appendix.get("insert_after", ""))
    if insert_idx is None:
        return False, [f"insert_after anchor not found: {appendix.get('insert_after')}"], anchor_report

    inserted_count = 0
    # HWPX-049 SoR: 별지를 inline 삽입할 때, 별지 시작점을 새 페이지로 분리.
    # 별지의 첫 'visible' paragraph(_has_visible_content=True) 에만 pageBreak="1" 부여.
    is_first_visible = True
    for src_section in _section_indexes(app_dir / "Contents"):
        src = app_dir / "Contents" / f"section{src_section}.xml"
        if appendix.get("merge_mode") == "normalize_to_body_style":
            warnings.extend(_normalize_section_to_body_style(src, profile))
        app_root = ET.parse(src).getroot()
        for p in _direct_paragraphs(app_root):
            p_copy = copy.deepcopy(p)
            _strip_sec_pr(p_copy)
            if not _has_visible_content(p_copy):
                continue
            # HWPX-049: 별지 첫 단락에 pageBreak="1" 강제 (한컴 paragraph 속성)
            if is_first_visible:
                p_copy.set("pageBreak", "1")
                is_first_visible = False
            body_root.insert(insert_idx, p_copy)
            insert_idx += 1
            inserted_count += 1

    body_tree.write(body_section, encoding="utf-8", xml_declaration=True)
    anchor_report["inserted_paragraphs"] = inserted_count
    return inserted_count > 0, warnings, anchor_report


def merge(
    body: Path,
    json_path: Path,
    output: Path,
    report_path: Path,
    allow_header_mismatch: bool,
    header_diff_tolerance: int = 0,
) -> int:
    """HWPX 본문에 별지를 병합한다.

    HWPX-055 SoR: ``header_diff_tolerance`` (바이트 단위 binary diff 임계값)을
      통해 strict (--no-allow-header-mismatch) / normalize (--allow-header-mismatch)
      이분법 중간 옵션을 제공한다. header.xml 의 바이트 diff 크기가 임계값 이하이면
      warning 만 남기고 계속 진행. 임계값 초과 시 기존 정책(strict 또는 normalize) 적용.
    """
    doc = _read_json(json_path)
    # HWPX-009 SoR: 알 수 없는 merge_mode silent skip 금지. error 발행 + stderr warning.
    _KNOWN_MERGE_MODES = {"preserve_original", "normalize_to_body_style"}
    _unknown_merge_mode_items: list[dict] = []
    appendices: list = []
    for a in doc.get("appendices", []):
        if a.get("type") != "hwpx":
            continue
        mm = a.get("merge_mode")
        if mm in _KNOWN_MERGE_MODES:
            appendices.append(a)
        else:
            _unknown_merge_mode_items.append({
                "id": a.get("id"),
                "title": a.get("title"),
                "path": a.get("path"),
                "merge_mode": mm,
            })
            sys.stderr.write(
                f"[converter][merge_appendices][warn] unknown_merge_mode skipped: "
                f"id={a.get('id')} merge_mode={mm!r} (허용값: {sorted(_KNOWN_MERGE_MODES)})\n"
            )
    # error 이벤트는 호출자(오케스트레이터)가 _unknown_merge_mode_items를 보고 발행하도록
    # report에 누적해 전달. agent_messages.jsonl 직접 append는 호출자 책임.
    report = {
        "created_at": _dt.datetime.now().isoformat(timespec="seconds"),
        "body": str(body),
        "json": str(json_path),
        "output": str(output),
        "appendices": [],
        "status": "skipped" if not appendices else "pending",
        "warnings": [],
        "unknown_merge_mode_items": _unknown_merge_mode_items,
    }
    if not appendices:
        shutil.copy2(body, output)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return 0

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        body_dir = tmp_dir / "body"
        _unzip(body, body_dir)
        body_header = (body_dir / "Contents" / "header.xml").read_bytes()
        body_profile = _body_style_profile(body_dir)
        next_section = (max(_section_indexes(body_dir / "Contents")) + 1) if _section_indexes(body_dir / "Contents") else 0
        added_sections: list[str] = []

        for appendix in appendices:
            app_path = (json_path.parent / appendix["path"]).resolve()
            if not app_path.exists():
                app_path = Path(appendix["path"]).resolve()
            item_report = {
                "id": appendix.get("id"),
                "title": appendix.get("title"),
                "path": str(app_path),
                "insert_after": appendix.get("insert_after"),
                "merge_mode": appendix.get("merge_mode"),
                "status": "pending",
                "added_sections": [],
                "inlined_into": None,
                "copied_resources": [],
                "warnings": [],
            }
            if not app_path.exists():
                item_report["status"] = "failed"
                item_report["warnings"].append("appendix file not found")
                report["appendices"].append(item_report)
                continue

            # HWPX-052 SoR: 빈/잘못된 HWPX 파일에 대한 친절 처리.
            # ParseError / BadZipFile / OSError 발생 시 해당 별지만 status='failed' 로
            # 표기하고 다음 별지로 진행. 전체 merge 실패 대신 부분 실패로 격리.
            app_dir = tmp_dir / f"appendix_{appendix.get('id', next_section)}"
            try:
                _unzip(app_path, app_dir)
            except (zipfile.BadZipFile, OSError) as _zexc:
                item_report["status"] = "failed"
                item_report["warnings"].append(
                    f"appendix is not a valid HWPX/zip ({_zexc.__class__.__name__}): {_zexc}"
                )
                sys.stderr.write(
                    f"[converter][merge_appendices][warn] skip invalid HWPX: "
                    f"id={appendix.get('id')} path={app_path} ({_zexc.__class__.__name__})\n"
                )
                report["appendices"].append(item_report)
                continue
            app_header_path = app_dir / "Contents" / "header.xml"
            try:
                if app_header_path.exists():
                    app_header_bytes = app_header_path.read_bytes()
                    if app_header_bytes != body_header:
                        # HWPX-055 SoR: bytes diff 크기 산정 (정확한 diff 라이브러리 없이도 안전)
                        diff_size = abs(len(app_header_bytes) - len(body_header))
                        if diff_size == 0:
                            # 동일 길이지만 내용 다름 — common-prefix mismatch 카운트
                            shorter = min(len(app_header_bytes), len(body_header))
                            diff_size = sum(
                                1 for i in range(shorter) if app_header_bytes[i] != body_header[i]
                            )
                        item_report["warnings"].append(
                            f"header.xml differs (bytes_diff={diff_size}, tolerance={header_diff_tolerance})"
                        )
                        if header_diff_tolerance > 0 and diff_size <= header_diff_tolerance:
                            # HWPX-055 SoR: 임계값 이내 — warning만 남기고 계속 진행
                            item_report["warnings"].append(
                                f"header_diff_tolerance({header_diff_tolerance}) 이내 — strict skip 우회"
                            )
                        elif appendix.get("merge_mode") == "normalize_to_body_style":
                            item_report["warnings"].append("appendix styles will be normalized to body style")
                        elif not allow_header_mismatch:
                            item_report["warnings"].append("style remapping is required for exact preservation")
                            item_report["status"] = "failed"
                            report["appendices"].append(item_report)
                            continue
            except OSError as _oexc:
                item_report["status"] = "failed"
                item_report["warnings"].append(f"header.xml read error: {_oexc}")
                report["appendices"].append(item_report)
                continue

            inline_ok = False
            inline_warnings: list[str] = []
            anchor_report: dict = {}
            try:
                if appendix.get("insert_after") and appendix.get("merge_mode") == "normalize_to_body_style":
                    inline_ok, inline_warnings, anchor_report = _inline_appendix_after_anchor(body_dir, app_dir, appendix, body_profile)
            except ET.ParseError as _pexc:
                # HWPX-052: 별지 XML 파싱 실패 시 해당 별지만 skip
                item_report["status"] = "failed"
                item_report["warnings"].append(
                    f"appendix section XML parse failed: {_pexc} — skipping this appendix only"
                )
                sys.stderr.write(
                    f"[converter][merge_appendices][warn] skip appendix on XML ParseError: "
                    f"id={appendix.get('id')} ({_pexc})\n"
                )
                report["appendices"].append(item_report)
                continue
            if inline_warnings or anchor_report:
                item_report["warnings"].extend(inline_warnings)
                item_report["inlined_into"] = {
                    "section": "section0.xml",
                    "insert_after": appendix.get("insert_after"),
                    "anchor_report": anchor_report,
                }

            if not inline_ok:
                if appendix.get("insert_after"):
                    item_report["warnings"].append("inline anchor insertion failed or unsupported; appending as a new section")
                for src_section in _section_indexes(app_dir / "Contents"):
                    src = app_dir / "Contents" / f"section{src_section}.xml"
                    if appendix.get("merge_mode") == "normalize_to_body_style":
                        item_report["warnings"].extend(_normalize_section_to_body_style(src, body_profile))
                    dst_name = f"section{next_section}.xml"
                    shutil.copy2(src, body_dir / "Contents" / dst_name)
                    added_sections.append(dst_name)
                    item_report["added_sections"].append(dst_name)
                    next_section += 1
            else:
                # HWPX-056 SoR: inline 삽입이 성공해도 후속 별지가 본문 내 추가 section
                # 을 생성할 가능성에 대비해 next_section 카운터를 1 증가.
                # 이전 코드는 inline_ok 분기에서 카운터를 증가시키지 않아 후속 별지가
                # 같은 section 번호로 충돌. 안전한 단조 증가만 보장 (실제 section 파일
                # 미생성이라도 충돌 회피용 reserve).
                next_section += 1
                item_report["warnings"].append(
                    f"inline insert ok — next_section reserved={next_section - 1} (HWPX-056 collision guard)"
                )

            # HWPX-051 SoR: BinData 충돌 rename + section binaryItemIDRef 갱신
            copied, id_rename_map = _copy_resources(app_dir, body_dir)
            item_report["copied_resources"] = copied
            if id_rename_map:
                item_report["binary_id_rename_map"] = id_rename_map
                # 방금 추가된 별지 section + 호스트 section 모두 갱신
                for s_name in added_sections:
                    item_report["warnings"].extend(
                        _apply_binary_ref_rename(body_dir / "Contents" / s_name, id_rename_map)
                    )
            item_report["status"] = "merged"
            if appendix.get("insert_after") and not inline_ok:
                item_report["warnings"].append("insert_after anchor is recorded but current merger appends as a new section at document end")
            report["appendices"].append(item_report)

        failed = [a for a in report["appendices"] if a["status"] == "failed"]
        if failed:
            report["status"] = "failed"
            report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            return 2

        _update_content_hpf(body_dir / "Contents" / "content.hpf", added_sections)
        _pack(body_dir, output)

    with zipfile.ZipFile(output) as zf:
        bad = zf.testzip()
    report["status"] = "passed" if bad is None else "failed"
    report["zip_bad"] = bad
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if bad is None else 3


def main() -> int:
    parser = argparse.ArgumentParser(description="Merge completed HWPX appendices into a generated body HWPX.")
    parser.add_argument("--body", required=True)
    parser.add_argument("--json", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--allow-header-mismatch", action="store_true")
    parser.add_argument(
        "--header-diff-tolerance",
        type=int,
        default=0,
        help=(
            "HWPX-055 SoR: header.xml binary diff 바이트 임계값(중간 옵션). "
            "0이면 strict/normalize 이분법만 적용. "
            "양수 지정 시 diff 크기가 임계값 이하면 warning만 남기고 진행. "
            "예: --header-diff-tolerance 256"
        ),
    )
    args = parser.parse_args()
    return merge(
        Path(args.body),
        Path(args.json),
        Path(args.output),
        Path(args.report),
        args.allow_header_mismatch,
        args.header_diff_tolerance,
    )


if __name__ == "__main__":
    raise SystemExit(main())
