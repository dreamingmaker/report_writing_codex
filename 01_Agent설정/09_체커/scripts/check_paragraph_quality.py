"""
체커: 본문 단락 품질 검증
========================

생성된 HWPX의 section0.xml을 분석하여 다음 품질 문제를 검출함:

1. **원본 공백 위반**: 마커 prefix 제거 후 본문 안에 4칸 이상 연속 공백이 있는 단락
2. **JUSTIFY 짧은 줄 spread 위험**: paraPr가 JUSTIFY 정렬인데 텍스트 길이가
   짧아 렌더링 시 단어 간격이 과도하게 벌어질 가능성이 있는 단락
3. **□(h2) 위 빈 줄 부재**: □로 시작하는 단락 직전 단락이 빈 단락이 아닌 경우

검출 시 "문장 줄이기" 권고와 함께 보고서(JSON+MD) 생성.

사용법:
  python check_paragraph_quality.py <hwpx_file> [--out <report.json>]

종료 코드:
  0: 위반 0건
  2: 위반 검출 (사용자 또는 작성자 수정 필요)

----------------------------------------------------------------------
v18+ 글꼴 일관성 검사 (F1~F5) — main 통합 완료
----------------------------------------------------------------------

본 모듈은 v18+ 정책에 따라 다음 5개 신규 검사 함수를 보유함:

- F1 check_note_charpr_role_match(hwpx_path, style_json_path)
    section0.xml ※ 단락의 charPrIDRef 가 스타일러 *_style.json 의
    role_styles["note"].cp 와 일치하는지 검증.

- F2 check_header_patch_applied(hwpx_path, style_json_path)
    style.json header_patch[].new_id 가 양식 header.xml 에 실제로 등록됐는지.

- F3 check_font_hierarchy(hwpx_path, style_json_path=None)
    본문 단락 charPr height 위계 검증: ㅇ(section_heading 또는 body) ≥
    -(body_sub) ≥ ※(note).

- F4 check_converter_script_hardcoding(script_paths)
    컨버터 스크립트(예: 05_final/conversion_script*.py 또는
    07_컨버터/scripts/generate_hwpx.py)에 charPrIDRef/paraPrIDRef 숫자
    리터럴 set 패턴이 있는지 grep.

- F5 PNG 시각 검사 (외부 처리 권고 — hook 만 제공)
    한컴 미설치 환경에선 자동 렌더링이 불가하므로 main()은
    render_hwpx.py 등 외부 PNG 변환 도구 호출 안내만 출력. PNG 가
    이미 생성된 경우 --vision-png 옵션으로 경로를 받아 메타데이터를
    검수 보고서에 첨부.

CLI:
  --style-json: 스타일러 산출 style.json 경로 (F1/F2/F3 에 사용)
  --converter-scripts: 컨버터 스크립트 경로 콤마 구분 (F4 에 사용)
  --vision-png: F5 외부 렌더링 결과 PNG 경로 (메타 첨부용, 선택)
  --font-consistency: F1~F4 검수 실행 (기본 off — 명시 시 on)

자세한 정책: 01_Agent설정/09_체커/Agent.md §"글꼴 일관성 검수 (v18+)"

----------------------------------------------------------------------
v18+ 렌더링 5개 시각 체크리스트 (P-034) — 외부 헬퍼 연결
----------------------------------------------------------------------

본 모듈은 단락 품질·글꼴 일관성 검수에 집중하며, 렌더링 PNG 기반 5개 시각
체크리스트는 별도 헬퍼 `99_tools/validate_render_output.py`가 담당함:

  1) empty_page    — 빈 페이지 (80%+ 공백)
  2) truncation    — 페이지 하단 잘림
  3) text_overlap  — 텍스트 겹침
  4) table_overflow — 표가 페이지 폭/높이 초과
  5) layout_failure — heading 단독 잔존·차트 PNG 누락 자리

체커 운영 절차 (P-034 SoR):
  - 본 모듈로 단락·글꼴 검수 → `final_report_para_quality.json`
  - `validate_render_output.py`로 렌더 PNG 검수 → `04_reviews/render_checklist_report.{json,md}`
  - blocking 위반 1건 이상 → `promote_chapter_status.py --from ready_for_convert --to render_quality_round` (P-035)

자세한 정책: 01_Agent설정/09_체커/Agent.md §"렌더링 5개 체크리스트 (v18+ P-034)"
"""

import sys
import os
import re
import json
import zipfile
import argparse
import xml.etree.ElementTree as ET
from collections import Counter

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass  # 드문 환경 안전

HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"
HH = "http://www.hancom.co.kr/hwpml/2011/head"

# 본문 단락의 마커 prefix를 식별하기 위한 정규식
MARKER_PREFIX_RE = re.compile(
    r"^(\s*"
    r"(?:[Ⅰ-Ⅷ][.]?\s+"          # Ⅰ. Ⅱ.
    r"|[○\-※□⇒♦▶‣]\s+"          # ○ - ※ □ ⇒ ♦ ▶ ‣
    r"|[가-힣][.]\s+"             # 가. 나.
    r"|[\d]+[.]\s+"               # 1. 2.
    r"))"
)

# JUSTIFY 단락이 spread되기 시작하는 임계치 (문자 수 기준)
# 한글 11pt 본문에서 한 행 = 약 40~45자. 30자 이하면 spread 위험.
# v15+ HWPX-073: 영문 페이지는 단어 단위로 spread되므로 70자 기준 사용.
JUSTIFY_SHORT_THRESHOLD_CHARS_KO = 30
JUSTIFY_SHORT_THRESHOLD_CHARS_EN = 70
JUSTIFY_SHORT_THRESHOLD_CHARS = JUSTIFY_SHORT_THRESHOLD_CHARS_KO  # backward-compat


def _detect_lang(text):
    """단락 텍스트 언어 감지. 한글 비율 >= 30%이면 'ko', 아니면 'en'."""
    if not text:
        return "ko"
    hangul = sum(1 for c in text if "가" <= c <= "힣")
    ratio = hangul / max(1, len(text.strip()))
    return "ko" if ratio >= 0.3 else "en"

# 단어간 공백 위반 임계치
WORD_GAP_SPACE_THRESHOLD = 4

# h2 마커 (□ 헤딩 위 빈 줄 검증용)
H2_MARKER = "□"


def _strip_marker(text):
    """본문 단락 앞부분의 마커 prefix를 제거한 본문만 반환."""
    if not text:
        return ""
    m = MARKER_PREFIX_RE.match(text)
    if m:
        return text[m.end():]
    return text.lstrip()


def _alignment_map(header_xml):
    """header.xml의 paraPrIDRef → align horizontal 맵 생성."""
    root = ET.fromstring(header_xml)
    out = {}
    for pp in root.findall(f".//{{{HH}}}paraPr"):
        al = pp.find(f"{{{HH}}}align")
        out[pp.get("id")] = al.get("horizontal") if al is not None else ""
    return out


def check_paragraph_quality(hwpx_path):
    with zipfile.ZipFile(hwpx_path) as zf:
        header_xml = zf.read("Contents/header.xml").decode("utf-8")
        section_xml = zf.read("Contents/section0.xml").decode("utf-8")

    align_map = _alignment_map(header_xml)
    root = ET.fromstring(section_xml)

    paragraphs = []
    for p in root.iter(f"{{{HP}}}p"):
        # 표 셀 안의 단락은 본문 품질 검증에서 제외 (셀은 별도 정렬)
        # 표 셀 안 단락은 부모가 tc 이하의 subList인 경우. ElementTree로 부모 탐색은 어렵지만,
        # tbl 안의 모든 p를 미리 마킹.
        paragraphs.append(p)
    # HWPX-072 SoR: 표 셀 단락 식별을 id 기반 → elem identity 기반으로 변경.
    # 기존: paragraph.get("id")로 set 채움. 본문 단락과 표 셀 단락이 같은 id='0'
    # 또는 id=None 일 때 본문 단락이 잘못 제외되는 버그. id() 함수로 객체 identity 사용.
    in_table_para_identities = set()
    for tbl in root.iter(f"{{{HP}}}tbl"):
        for p in tbl.iter(f"{{{HP}}}p"):
            in_table_para_identities.add(id(p))
    # 호환성 유지: id() 기반과 id 속성 기반 모두 보관 (보고서·로그에 id 속성 출력 위함)
    in_table_para_ids = set()
    for tbl in root.iter(f"{{{HP}}}tbl"):
        for p in tbl.iter(f"{{{HP}}}p"):
            pid_attr = p.get("id")
            if pid_attr:
                in_table_para_ids.add(pid_attr)

    violations = {
        "internal_whitespace": [],   # 원본 공백 4칸+ 위반
        "justify_short_line": [],    # JUSTIFY 정렬 짧은 줄
        "missing_h2_blank": [],      # □ 위 빈 줄 없음
    }

    prev_text = None
    prev_was_blank = True

    for p in paragraphs:
        pid = p.get("id")
        # HWPX-072 SoR: elem identity 기반 표 셀 단락 제외 (id 충돌 무관)
        if id(p) in in_table_para_identities:
            continue
        pp = p.get("paraPrIDRef", "")
        texts = [t.text for t in p.findall(f".//{{{HP}}}t") if t.text]
        text = "".join(texts)
        text_strip = text.strip()

        # 1. 원본 공백 4칸+ 검증
        body = _strip_marker(text)
        gap_matches = list(re.finditer(r"  +", body))
        bad_gaps = [m for m in gap_matches if len(m.group()) >= WORD_GAP_SPACE_THRESHOLD]
        if bad_gaps:
            violations["internal_whitespace"].append({
                "para_id": pid,
                "paraPr": pp,
                "gap_count": len(bad_gaps),
                "max_gap": max(len(m.group()) for m in bad_gaps),
                "text_preview": text[:120],
                "advice": "문장을 짧게 쪼개거나 줄이기. 원본에 4칸 이상 연속 공백이 들어있음.",
            })

        # 2. JUSTIFY 짧은 줄 spread 위험 (v15+ HWPX-073: 언어 기반 동적 임계)
        align = align_map.get(pp, "")
        if align == "JUSTIFY" and text_strip:
            char_count = len(text_strip)
            lang = _detect_lang(text_strip)
            threshold = (JUSTIFY_SHORT_THRESHOLD_CHARS_KO if lang == "ko"
                         else JUSTIFY_SHORT_THRESHOLD_CHARS_EN)
            if char_count <= threshold:
                violations["justify_short_line"].append({
                    "para_id": pid,
                    "paraPr": pp,
                    "char_count": char_count,
                    "lang": lang,
                    "threshold": threshold,
                    "text_preview": text[:120],
                    "advice": (
                        f"[{lang}] JUSTIFY 정렬 단락이 {char_count}자로 짧아 단어 간격이 과도하게 spread될 수 있음 (임계 {threshold}). "
                        "문장을 더 길게 쓰거나, 해당 role의 paraPr를 LEFT 정렬로 변경. "
                        "예: 짧은 ※ 주석은 note role을 LEFT 정렬 paraPr(예: pp=200, intent=-1900)로 매핑."
                    ),
                })

        # 3. □(h2) 위 빈 줄 없음
        # HWPX-074 SoR: leading whitespace 정규화 후 매칭.
        # 본문 단락이 "  □ 제목" 또는 "\t□ 제목" 형태로 들어와도 정확히 검출.
        # whitespace 전체를 strip한 후 첫 문자가 □ 인지 검사.
        text_no_ws = re.sub(r"^\s+", "", text)
        if text_no_ws.startswith(H2_MARKER):
            if not prev_was_blank:
                violations["missing_h2_blank"].append({
                    "para_id": pid,
                    "paraPr": pp,
                    "text_preview": text[:120],
                    "prev_text_preview": (prev_text or "")[:120],
                    "advice": "□ 단락 직전에 동일한 폰트/줄간격의 빈 단락을 삽입할 것 (컨버터 _add_h2_spacer 호출).",
                })

        prev_text = text
        # HWPX-074 SoR: prev_was_blank 판정도 leading whitespace 정규화 후 판단.
        # 단락이 공백만(들여쓰기·탭) 으로 채워진 경우도 빈 단락으로 간주.
        prev_was_blank = (not re.sub(r"\s+", "", text))

    total = sum(len(v) for v in violations.values())
    return {
        "hwpx": os.path.basename(hwpx_path),
        "total_violations": total,
        "violations": violations,
        "checked_paragraphs": len(paragraphs) - len(in_table_para_ids),
        "table_paragraphs_skipped": len(in_table_para_ids),
    }


# ====================================================================
# (v18+) 글꼴 일관성 검사 — F1, F4 (신규 함수, main 통합은 후속 권고)
# ====================================================================

# F4 grep 패턴: charPrIDRef 또는 paraPrIDRef 에 숫자 리터럴 set
# HWPX-069 SoR: ElementTree .set() 외에도 attribute kwargs 형태(`charPrIDRef="2"`)도 검출.
# - Pattern A: `.set("charPrIDRef", "2")` — ElementTree 동적 set
# - Pattern B: `charPrIDRef="2"` 또는 `paraPrIDRef='2'` — XML 문자열 또는 lxml attrib= dict
_HARDCODED_ID_RE = re.compile(
    r'\.set\(\s*["\'](?:char|para)PrIDRef["\']\s*,\s*["\']\d+["\']\s*\)'
)
_HARDCODED_KWARG_RE = re.compile(
    r'(?:char|para)PrIDRef\s*[=:]\s*["\']\d+["\']'
)


def check_note_charpr_role_match(hwpx_path, style_json_path):
    """F1 — section0.xml 의 ※ 단락 charPrIDRef 가 style.json role_styles["note"].cp 와 일치하는지.

    Args:
        hwpx_path: HWPX 파일 경로
        style_json_path: 스타일러 산출 *_style.json 경로 (없으면 검사 skip)

    Returns:
        dict {
            "rule": "F1_note_charpr_role_match",
            "skipped": bool,                # style_json 없으면 True
            "expected_cp": str | None,      # role_styles.note.cp
            "violations": [
                { "para_id": ..., "actual_cp": ..., "text_preview": ... }
            ],
            "total_note_paragraphs": int,
            "match_count": int,
        }
    """
    if not style_json_path or not os.path.exists(style_json_path):
        return {
            "rule": "F1_note_charpr_role_match",
            "skipped": True,
            "reason": "style_json 파일 없음 — 스타일러 *_style.json 가 있어야 검사 가능",
        }

    with open(style_json_path, "r", encoding="utf-8") as f:
        style_doc = json.load(f)

    # v18+ 호환: style.json은 {"style": {"role_styles": ...}} 또는 {"role_styles": ...}
    # 두 가지 wrapper 형태 모두 처리 (F2와 동일 패턴)
    style = style_doc.get("style") or style_doc
    expected_cp = (
        style.get("role_styles", {}).get("note", {}).get("cp")
    )
    if not expected_cp:
        return {
            "rule": "F1_note_charpr_role_match",
            "skipped": True,
            "reason": "style_json 에 role_styles.note.cp 없음 (style 또는 최상위 모두 확인 후)",
        }
    expected_cp = str(expected_cp)

    with zipfile.ZipFile(hwpx_path) as zf:
        section_xml = zf.read("Contents/section0.xml").decode("utf-8")

    root = ET.fromstring(section_xml)

    violations = []
    match_count = 0
    total_note = 0
    for p in root.iter(f"{{{HP}}}p"):
        texts = [t.text for t in p.findall(f".//{{{HP}}}t") if t.text]
        text = "".join(texts).strip()
        if not text.startswith("※"):
            continue
        total_note += 1
        # ※ 단락의 첫 run 의 charPrIDRef 검사
        run = p.find(f"{{{HP}}}run")
        if run is None:
            continue
        actual_cp = run.get("charPrIDRef", "")
        if str(actual_cp) == expected_cp:
            match_count += 1
        else:
            violations.append({
                "para_id": p.get("id"),
                "expected_cp": expected_cp,
                "actual_cp": actual_cp,
                "text_preview": text[:120],
                "advice": (
                    f"※ 단락의 charPrIDRef={actual_cp} 가 "
                    f"style.json role_styles.note.cp={expected_cp} 와 불일치. "
                    "컨버터에서 _role_charpr(doc, 'note') 헬퍼를 통해 ID 조회로 교체 필요. "
                    "하드코딩이 의심되면 F4 grep 검사 실행."
                ),
            })

    return {
        "rule": "F1_note_charpr_role_match",
        "skipped": False,
        "expected_cp": expected_cp,
        "total_note_paragraphs": total_note,
        "match_count": match_count,
        "violations": violations,
    }


# HWPX-104: F1 검사 확장 — note(※) 외에 body, h2(□), section_heading(ㅇ), note_*, table_cell 등
# 모든 role 1:1 매핑 검사. 단락 첫 글자 prefix 기반 role 추정 + style.json `role_styles` 사전.
_ROLE_PREFIX_PATTERNS = [
    # (prefix, role_name) — 가장 구체적인 prefix를 먼저 매칭
    ("※", "note"),
    ("□", "h2"),
    ("ㅇ", "section_heading"),
    ("○", "section_heading"),
    ("-", "body"),
    ("- ", "body"),
]


def check_all_roles_charpr_match(hwpx_path, style_json_path):
    """HWPX-104: F1 확장 — note 외에 body, h2, section_heading, note_* 등 모든 role 검사.

    각 단락의 첫 글자 prefix로 role을 추정한 뒤, style.json role_styles[role].cp 와 비교.
    table_cell role은 표 안 paragraph로 자동 감지 (단, in_table_para_ids 추출 필요 시).

    Returns:
        dict {
            "rule": "F1_all_roles_charpr_match",
            "skipped": bool,
            "role_stats": {role: {"total": int, "match": int}},
            "violations": [
                {"para_id", "role", "expected_cp", "actual_cp", "text_preview"}
            ],
        }
    """
    if not style_json_path or not os.path.exists(style_json_path):
        return {
            "rule": "F1_all_roles_charpr_match",
            "skipped": True,
            "reason": "style_json 파일 없음 — 스타일러 *_style.json 가 있어야 검사 가능",
        }
    with open(style_json_path, "r", encoding="utf-8") as f:
        style_doc = json.load(f)
    style = style_doc.get("style") or style_doc
    role_styles = (style.get("role_styles") or {})
    if not isinstance(role_styles, dict) or not role_styles:
        return {
            "rule": "F1_all_roles_charpr_match",
            "skipped": True,
            "reason": "style_json 에 role_styles 정의 없음",
        }
    with zipfile.ZipFile(hwpx_path) as zf:
        section_xml = zf.read("Contents/section0.xml").decode("utf-8")
    root = ET.fromstring(section_xml)

    role_stats = {}
    violations = []
    for p in root.iter(f"{{{HP}}}p"):
        texts = [t.text for t in p.findall(f".//{{{HP}}}t") if t.text]
        text = "".join(texts).strip()
        if not text:
            continue
        # role 추정
        role = None
        for prefix, role_candidate in _ROLE_PREFIX_PATTERNS:
            if text.startswith(prefix):
                role = role_candidate
                break
        if role is None:
            continue  # 식별 불가 단락은 skip (작성자 자유 단락)
        expected_cp = role_styles.get(role, {}).get("cp")
        if not expected_cp:
            continue  # style.json에 해당 role 미정의 → SHARED-001 dynamic patch 의존
        expected_cp = str(expected_cp)
        run = p.find(f"{{{HP}}}run")
        if run is None:
            continue
        actual_cp = run.get("charPrIDRef", "")
        stats = role_stats.setdefault(role, {"total": 0, "match": 0})
        stats["total"] += 1
        if str(actual_cp) == expected_cp:
            stats["match"] += 1
        else:
            violations.append({
                "para_id": p.get("id"),
                "role": role,
                "expected_cp": expected_cp,
                "actual_cp": actual_cp,
                "text_preview": text[:120],
                "advice": (
                    f"role={role!r} 단락의 charPrIDRef={actual_cp} 가 "
                    f"style.json role_styles.{role}.cp={expected_cp} 와 불일치. "
                    f"컨버터의 _role_charpr(doc, '{role}') 헬퍼 사용 또는 dynamic patch 주입 필요."
                ),
            })
    return {
        "rule": "F1_all_roles_charpr_match",
        "skipped": False,
        "role_stats": role_stats,
        "violations": violations,
        "total_violations": len(violations),
    }


def check_converter_script_hardcoding(script_paths):
    """F4 — 컨버터 스크립트에 charPrIDRef/paraPrIDRef 숫자 리터럴 set 패턴 grep.

    Args:
        script_paths: 검사할 스크립트 경로 리스트 (예: ["05_final/conversion_script.py"])

    Returns:
        dict {
            "rule": "F4_converter_hardcoding",
            "skipped": bool,
            "scanned": [str, ...],
            "violations": [
                { "file": ..., "line": ..., "code": ... }
            ],
            "total_violations": int,
        }
    """
    if not script_paths:
        return {
            "rule": "F4_converter_hardcoding",
            "skipped": True,
            "reason": "검사 대상 스크립트 경로가 비어있음",
        }

    scanned = []
    violations = []
    for path in script_paths:
        if not os.path.exists(path):
            continue
        scanned.append(path)
        try:
            with open(path, "r", encoding="utf-8") as f:
                lines = f.readlines()
        except (UnicodeDecodeError, OSError) as e:
            violations.append({
                "file": path,
                "line": 0,
                "code": f"[파일 읽기 실패] {e}",
            })
            continue
        for i, line in enumerate(lines, 1):
            stripped = line.strip()
            # 주석 처리된 줄은 제외 (#, """ docstring 안 등)
            if stripped.startswith("#"):
                continue
            # HWPX-069 SoR: .set() 패턴 + attribute kwargs 패턴 둘 다 검출
            matched_pattern = None
            if _HARDCODED_ID_RE.search(line):
                matched_pattern = ".set(... id-literal)"
            elif _HARDCODED_KWARG_RE.search(line):
                matched_pattern = "kwarg= literal"
            if matched_pattern:
                violations.append({
                    "file": path,
                    "line": i,
                    "code": line.rstrip(),
                    "pattern": matched_pattern,
                    "advice": (
                        "v18+ 정책 위반: charPrIDRef/paraPrIDRef 숫자 리터럴 직접 set/kwarg 금지. "
                        "_role_charpr(doc, <role>) 또는 _role_parapr(doc, <role>) 헬퍼로 교체. "
                        "정책 문서: 01_Agent설정/07_컨버터/hwpx_write_jb_skill.md §0"
                    ),
                })

    return {
        "rule": "F4_converter_hardcoding",
        "skipped": False,
        "scanned": scanned,
        "total_violations": len(violations),
        "violations": violations,
    }


def check_header_patch_applied(hwpx_path, style_json_path):
    """F2 — style.json header_patch[].new_id 가 양식 header.xml 에 등록됐는지 검증.

    Args:
        hwpx_path: HWPX 파일 경로
        style_json_path: 스타일러 산출 *_style.json 경로

    Returns:
        dict {
            "rule": "F2_header_patch_applied",
            "skipped": bool,
            "expected_ids": [{"kind", "new_id"}, ...],
            "missing": [{"kind", "new_id"}, ...],
            "applied_count": int,
            "status": "pass" | "fail" | "skipped",
        }
    """
    if not style_json_path or not os.path.exists(style_json_path):
        return {
            "rule": "F2_header_patch_applied",
            "skipped": True,
            "reason": "style_json 파일 없음",
            "status": "skipped",
        }
    try:
        with open(style_json_path, "r", encoding="utf-8") as f:
            style_doc = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        return {
            "rule": "F2_header_patch_applied",
            "skipped": True,
            "reason": f"style_json 읽기 실패: {e}",
            "status": "skipped",
        }
    style = style_doc.get("style") or style_doc
    patches = style.get("header_patch") or style.get("headerPatch") or []
    if not patches:
        return {
            "rule": "F2_header_patch_applied",
            "skipped": True,
            "reason": "header_patch 명세 없음 — 양식에 신규 charPr 추가 요청 없음",
            "status": "skipped",
        }

    container_tag = {
        "charPr": f"{{{HH}}}charPr",
        "paraPr": f"{{{HH}}}paraPr",
        "borderFill": f"{{{HH}}}borderFill",
    }

    try:
        with zipfile.ZipFile(hwpx_path) as zf:
            header_xml = zf.read("Contents/header.xml").decode("utf-8")
    except (OSError, KeyError) as e:
        return {
            "rule": "F2_header_patch_applied",
            "skipped": True,
            "reason": f"HWPX header.xml 읽기 실패: {e}",
            "status": "skipped",
        }

    root = ET.fromstring(header_xml)
    expected = []
    missing = []
    applied = 0
    for p in patches:
        if not isinstance(p, dict):
            continue
        kind = p.get("kind")
        new_id = str(p.get("new_id", ""))
        if not kind or not new_id or kind not in container_tag:
            continue
        expected.append({"kind": kind, "new_id": new_id})
        existing = root.find(f".//{container_tag[kind]}[@id='{new_id}']")
        if existing is None:
            missing.append({
                "kind": kind,
                "new_id": new_id,
                "advice": (
                    f"style.json header_patch 의 {kind} id={new_id} 가 "
                    "양식 header.xml 에 주입되지 않음. 컨버터 "
                    "_apply_style_header_patch() 호출이 누락됐거나 "
                    "patch.definition_xml 가 ParseError 로 skip 됐을 수 있음."
                ),
            })
        else:
            applied += 1

    status = "fail" if missing else "pass"
    return {
        "rule": "F2_header_patch_applied",
        "skipped": False,
        "status": status,
        "expected_count": len(expected),
        "applied_count": applied,
        "expected_ids": expected,
        "missing": missing,
    }


def _height_for_para(header_root, paragraph, default=None):
    """단락의 첫 hp:run 의 charPrIDRef 를 통해 header.xml 의 charPr.height 조회."""
    run = paragraph.find(f"{{{HP}}}run")
    if run is None:
        return None, None
    cp = run.get("charPrIDRef", "")
    if not cp:
        return None, cp
    char_pr = header_root.find(f".//{{{HH}}}charPr[@id='{cp}']")
    if char_pr is None:
        return default, cp
    h = char_pr.get("height")
    try:
        return (int(h) if h is not None else default), cp
    except (TypeError, ValueError):
        return default, cp


def check_font_hierarchy(hwpx_path, style_json_path=None):
    """F3 — 본문 단락 charPr height 위계 검증.

    위계 규칙 (HWPUNIT, 1pt = 100):
      ㅇ(section_heading 또는 body 마커 ○) >= -(body_sub 마커 -) >= ※(note 마커 ※)

    동일 페이지에서 ㅇ 보다 - 가 더 크거나, - 보다 ※ 가 더 큰 경우 violation.

    Returns:
        dict {
            "rule": "F3_font_hierarchy",
            "status": "pass" | "warning" | "fail",
            "violations": [...],
            "stats": {"o_avg_height": ..., "dash_avg_height": ..., "note_avg_height": ...},
        }
    """
    try:
        with zipfile.ZipFile(hwpx_path) as zf:
            header_xml = zf.read("Contents/header.xml").decode("utf-8")
            section_xml = zf.read("Contents/section0.xml").decode("utf-8")
    except (OSError, KeyError) as e:
        return {
            "rule": "F3_font_hierarchy",
            "status": "skipped",
            "reason": f"HWPX 읽기 실패: {e}",
        }

    header_root = ET.fromstring(header_xml)
    section_root = ET.fromstring(section_xml)

    # 표 셀 내부 단락은 위계 검사에서 제외 (HWPX-072 SoR: elem identity 기반)
    in_table = set()
    for tbl in section_root.iter(f"{{{HP}}}tbl"):
        for p in tbl.iter(f"{{{HP}}}p"):
            in_table.add(id(p))

    heights = {"o": [], "dash": [], "note": []}
    para_info = []  # [(role, height, cp, text)]
    for p in section_root.iter(f"{{{HP}}}p"):
        if id(p) in in_table:
            continue
        texts = [t.text for t in p.findall(f".//{{{HP}}}t") if t.text]
        text = "".join(texts).strip()
        if not text:
            continue
        role = None
        # leading whitespace 무시 후 마커 판정
        # v18+ 호환: ○(U+25CB 원), ㅇ(U+3147 한글 자모음), ◯(U+25EF) 모두 'o' role로 인식
        # (공공행정 보고서에서 한글 자모음 ㅇ 사용이 일반적)
        stripped = text.lstrip()
        # HWPX-068 SoR: 마커 enum으로 통일. 마커 뒤 공백이 0~N개여도 인식 (이전: dash는 마커 뒤 공백 필수).
        # 마커 enum: o={○, ㅇ, ◯}, dash={-, ‒, –}, note={※}, h2={□}, sub={♦, ▶, ‣}
        if stripped and stripped[0] in ("○", "ㅇ", "◯"):
            role = "o"
        elif stripped and stripped[0] in ("-", "‒", "–"):
            # dash 계열: '-', '‒'(figure dash), '–'(en dash) — 마커 뒤 공백 0개도 허용
            role = "dash"
        elif stripped and stripped[0] == "※":
            role = "note"
        else:
            continue
        h, cp = _height_for_para(header_root, p)
        if h is None:
            continue
        heights[role].append(h)
        para_info.append({
            "role": role,
            "height": h,
            "cp": cp,
            "para_id": p.get("id"),
            "text_preview": text[:80],
        })

    def _avg(xs):
        return round(sum(xs) / len(xs), 1) if xs else None

    stats = {
        "o_avg_height": _avg(heights["o"]),
        "dash_avg_height": _avg(heights["dash"]),
        "note_avg_height": _avg(heights["note"]),
        "o_count": len(heights["o"]),
        "dash_count": len(heights["dash"]),
        "note_count": len(heights["note"]),
    }

    violations = []
    o_avg = stats["o_avg_height"]
    dash_avg = stats["dash_avg_height"]
    note_avg = stats["note_avg_height"]

    if o_avg is not None and dash_avg is not None and dash_avg > o_avg:
        violations.append({
            "kind": "dash_larger_than_o",
            "o_avg_height": o_avg,
            "dash_avg_height": dash_avg,
            "advice": (
                f"- (dash, 평균 height={dash_avg}) 가 ○ (평균 height={o_avg}) 보다 큼. "
                "위계 위반: ○ 소제목이 - 본문보다 작거나 같지 않아야 함. "
                "스타일러 *_style.json 의 role_styles.body / body_sub 의 cp 값을 점검."
            ),
        })
    if dash_avg is not None and note_avg is not None and note_avg > dash_avg:
        violations.append({
            "kind": "note_larger_than_dash",
            "dash_avg_height": dash_avg,
            "note_avg_height": note_avg,
            "advice": (
                f"※ (note, 평균 height={note_avg}) 가 - (dash, 평균 height={dash_avg}) 보다 큼. "
                "위계 위반: 주석이 본문보다 작아야 함. "
                "스타일러 *_style.json 의 role_styles.note.cp 값을 더 작은 charPr ID 로 재할당."
            ),
        })
    # 동일 role 안에서 height 불일치 (한 페이지 내 ※ 가 여러 개인데 height 가 다름).
    # HWPX-105 SoR: false positive 완화 — 의도된 강조 단락은 위반 아님.
    # 1. unique_h > 1 시 자동 violation 대신 'info' 단계로 격하
    # 2. 위반 단락에 agent_notes[].intent=="emphasis" + kind=="revision" 메모가 있으면 예외 처리
    # 3. height 차이가 100 HWPUNIT(1pt) 이하면 시각적 차이 없으므로 skip
    for role, label in [("o", "○"), ("dash", "-"), ("note", "※")]:
        unique_h = set(heights[role])
        if len(unique_h) <= 1:
            continue
        sorted_h = sorted(unique_h)
        # height 최대값 - 최소값이 100 HWPUNIT (1pt) 이하면 시각적으로 무시 가능
        height_range = sorted_h[-1] - sorted_h[0] if sorted_h else 0
        if height_range <= 100:
            continue
        # HWPX-105: 의도된 강조 단락 예외 — 본 검사는 단락 단위 메타가 없으므로
        # 'info' severity로 기록하고, 정밀 메타 검사는 후속 F1 all_roles 검사 + agent_notes 스캔에 위임.
        violations.append({
            "kind": f"inconsistent_height_within_{role}",
            "label": label,
            "heights_observed": sorted_h,
            "severity": "info",  # HWPX-105: warning 아닌 info — 사용자 검토 후 confirm
            "advice": (
                f"{label} 마커 단락에 서로 다른 height 가 {sorted_h} 로 혼재 (범위 {height_range} HWPUNIT). "
                f"의도된 강조라면 본문 paragraph.agent_notes[]에 "
                f'{{"kind": "revision", "intent": "emphasis"}} 메모로 표시해 false positive 방지. '
                f"실수면 컨버터 _role_charpr 헬퍼만 사용하도록 통일."
            ),
        })

    if not violations:
        status = "pass"
    elif any(v["kind"] in ("dash_larger_than_o", "note_larger_than_dash") for v in violations):
        status = "fail"
    else:
        status = "warning"

    return {
        "rule": "F3_font_hierarchy",
        "status": status,
        "stats": stats,
        "violations": violations,
    }


def f5_vision_hook(vision_png_path, render_report_json=None):
    """F5 — PNG 시각 검사 hook.

    체커는 한컴이 설치되지 않은 환경에서도 동작해야 하므로 PNG 변환 자체는
    수행하지 않음. 본 함수는 외부 도구가 생성한 PNG 경로를 받아 메타데이터
    (파일 크기, mtime, 픽셀 크기 best-effort) 만 보고서에 첨부함.

    HWPX-070 SoR: render_hwpx.py 결과 render_report.json 경로를 함께 받으면
    vision 결과(report.vision.text)를 자동 chain 으로 F5 advice 에 첨부.
    체커가 --auto-vision-chain 옵션과 함께 render_report.json 경로를 지정하면
    별도 사용자 개입 없이 vision 결과를 본 보고서에 통합.

    Returns:
        dict {"rule": "F5_vision_hook", "status": "manual" | "skipped" | "chained",
              "png_path": ..., "advice": ..., "vision_chained": dict?}
    """
    # HWPX-070 SoR: render_report.json 자동 chain — png_path 없어도 vision 텍스트만 첨부
    chained_meta = None
    if render_report_json and os.path.exists(render_report_json):
        try:
            with open(render_report_json, "r", encoding="utf-8") as f:
                _rr = json.load(f)
            _vision = _rr.get("vision") or {}
            chained_meta = {
                "vision_skipped": bool(_vision.get("skipped")),
                "vision_reason": _vision.get("reason"),
                "vision_provider": _vision.get("provider"),
                "vision_model": _vision.get("model"),
                "vision_text": _vision.get("text"),
                "render_status": _rr.get("status"),
                "render_report_json": render_report_json,
            }
        except (OSError, json.JSONDecodeError) as _e:
            chained_meta = {"error": f"render_report.json 읽기 실패: {_e}"}

    if not vision_png_path:
        result = {
            "rule": "F5_vision_hook",
            "status": "chained" if chained_meta else "skipped",
            "advice": (
                "PNG 시각 검사는 외부 Vision 호출 또는 한컴 자동 출력 필요. "
                "render_hwpx.py --vision 옵션으로 자동 chain 권장. "
                "render_report.json 경로를 --render-report 로 전달하면 vision 텍스트 자동 첨부."
            ),
        }
        if chained_meta:
            result["vision_chained"] = chained_meta
        return result
    if not os.path.exists(vision_png_path):
        return {
            "rule": "F5_vision_hook",
            "status": "skipped",
            "png_path": vision_png_path,
            "advice": f"--vision-png 경로 파일 없음: {vision_png_path}",
        }
    meta = {
        "size_bytes": os.path.getsize(vision_png_path),
        "mtime": os.path.getmtime(vision_png_path),
    }
    # Pillow가 있으면 픽셀 크기 추출, 없으면 skip (의존성 강요 안 함).
    # HWPX-101: ImportError 시 stderr warning + 설치 명령 안내 (silent pass 금지).
    try:
        from PIL import Image  # type: ignore
        with Image.open(vision_png_path) as im:
            meta["width_px"] = im.width
            meta["height_px"] = im.height
    except ImportError:
        if not getattr(f5_vision_hook, "_pillow_warning_emitted", False):
            sys.stderr.write(
                "⚠ HWPX-101: Pillow(PIL) 미설치 — PNG 픽셀 크기 메타 추출 skip. "
                "글자 겹침·표 깨짐 시각 검수가 제한됨. "
                "설치 명령: python -m pip install pillow (사용자 동의 후, §0 절차).\n"
            )
            f5_vision_hook._pillow_warning_emitted = True
        meta["pillow_missing"] = True
    except OSError as _exc:
        sys.stderr.write(f"⚠ Pillow PNG 읽기 실패: {_exc}\n")
        meta["pillow_error"] = str(_exc)
    result = {
        "rule": "F5_vision_hook",
        "status": "chained" if chained_meta else "manual",
        "png_path": vision_png_path,
        "meta": meta,
        "advice": (
            "PNG 메타데이터만 첨부. 실제 시각 결함 (※ 폰트 크기·줄간격·여백) 검수는 "
            "사용자 또는 외부 Vision LLM 호출로 처리할 것."
        ),
    }
    if chained_meta:
        result["vision_chained"] = chained_meta
    return result


def to_markdown(report):
    lines = []
    lines.append(f"# 단락 품질 검증 보고서\n")
    lines.append(f"- 대상: `{report['hwpx']}`")
    lines.append(f"- 검사 본문 단락 수: {report['checked_paragraphs']}개 (표 셀 안 단락 {report['table_paragraphs_skipped']}개 제외)")
    lines.append(f"- **위반 총합: {report['total_violations']}건**\n")

    sections = [
        ("internal_whitespace", "1. 원본 공백 4칸+ 위반"),
        ("justify_short_line", "2. JUSTIFY 짧은 줄 spread 위험"),
        ("missing_h2_blank", "3. □ 단락 위 빈 줄 부재"),
    ]
    for key, title in sections:
        items = report["violations"][key]
        lines.append(f"## {title} ({len(items)}건)\n")
        if not items:
            lines.append("✅ 위반 없음\n")
            continue
        for i, v in enumerate(items, 1):
            lines.append(f"### {i}. para_id={v.get('para_id')} pp={v.get('paraPr')}")
            for k in ("char_count", "gap_count", "max_gap"):
                if k in v:
                    lines.append(f"- {k}: `{v[k]}`")
            lines.append(f"- 본문 미리보기: `{v.get('text_preview','')}`")
            if "prev_text_preview" in v:
                lines.append(f"- 직전 단락: `{v['prev_text_preview']}`")
            lines.append(f"- **권고**: {v['advice']}\n")

    # v18+ 글꼴 일관성 (F1~F5) — 옵션 결과가 있을 때만 추가
    fc = report.get("font_consistency")
    if fc:
        lines.append("---")
        lines.append("# 글꼴 일관성 검수 (F1~F5)\n")
        for rule_key, rule_title in [
            ("F1", "F1 — ※ charPr role 일치"),
            ("F2", "F2 — header_patch 양식 주입"),
            ("F3", "F3 — 폰트 위계 (○ ≥ - ≥ ※)"),
            ("F4", "F4 — 컨버터 하드코딩 grep"),
            ("F5", "F5 — PNG 시각 검사 hook"),
        ]:
            r = fc.get(rule_key)
            if not r:
                continue
            status = r.get("status") or ("skipped" if r.get("skipped") else "n/a")
            lines.append(f"## {rule_title} — status: `{status}`")
            if r.get("reason"):
                lines.append(f"- 사유: {r['reason']}")
            if "expected_cp" in r:
                lines.append(f"- expected_cp: `{r['expected_cp']}` / match: {r.get('match_count')} / total: {r.get('total_note_paragraphs')}")
            if "applied_count" in r and "expected_count" in r:
                lines.append(f"- header_patch: {r['applied_count']}/{r['expected_count']} 주입")
            if "stats" in r:
                lines.append(f"- height stats: {r['stats']}")
            if r.get("violations"):
                lines.append(f"- **위반 {len(r['violations'])}건**:")
                for v in r["violations"][:10]:  # 처음 10건만
                    lines.append(f"  - {v}")
            elif r.get("missing"):
                lines.append(f"- **누락 {len(r['missing'])}건**: {r['missing']}")
            elif r.get("png_path"):
                lines.append(f"- PNG: `{r['png_path']}` meta: {r.get('meta')}")
            if r.get("advice"):
                lines.append(f"- 권고: {r['advice']}")
            lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="HWPX 본문 단락 품질 검증 (v18+: F1~F5 옵션 통합)")
    ap.add_argument("hwpx", nargs="?", default="", help="대상 HWPX 파일 경로 (--hwpx 와 동등)")
    ap.add_argument("--hwpx", dest="hwpx_opt", default="", help="대상 HWPX 파일 경로 (옵션 형태)")
    ap.add_argument("--out", default="", help="JSON 보고서 출력 경로 (기본: <hwpx 이름>_para_quality.json)")
    ap.add_argument("--md", default="", help="Markdown 보고서 출력 경로 (기본: <hwpx 이름>_para_quality.md)")
    ap.add_argument(
        "--style-json", default="",
        help="스타일러 산출 *_style.json 경로 — F1/F2/F3 검수 활성화 (없으면 skip)",
    )
    ap.add_argument(
        "--converter-scripts", default="",
        help="F4 grep 대상 컨버터 스크립트 경로 콤마 구분. 예: a.py,b.py",
    )
    ap.add_argument(
        "--vision-png", default="",
        help="F5 — 외부 도구가 생성한 페이지 PNG 경로 (메타 첨부)",
    )
    ap.add_argument(
        "--font-consistency", action="store_true",
        help=(
            "HWPX-071 SoR: F1~F4 글꼴 일관성 검수 활성화. "
            "단독 사용 시 --report-dir의 02_agent_notes/*_style.json을 자동 탐색. "
            "--style-json과 동시 지정 시 사용자 명시 경로 우선."
        ),
    )
    ap.add_argument(
        "--report-dir", default="",
        help="P-013 (SCHEMA-004): 보고서별 작업 폴더. 지정 시 출력은 <report-dir>/05_final/final_report_para_quality.{json,md}. --out/--md가 명시되면 그 값이 우선.",
    )
    ap.add_argument(
        "--render-report", default="",
        help=(
            "HWPX-070 SoR: render_hwpx.py 결과 render_report.json 경로. "
            "지정 시 F5 hook에 vision 결과 자동 chain 첨부."
        ),
    )
    args = ap.parse_args()

    # HWPX-071 SoR: --font-consistency 단독 시 --report-dir의 02_agent_notes 자동 탐색
    if args.font_consistency and not args.style_json and args.report_dir:
        import glob as _glob
        _candidates = _glob.glob(
            os.path.join(args.report_dir, "02_agent_notes", "*_style.json")
        )
        if _candidates:
            # 가장 최근 mtime 우선
            _candidates.sort(key=lambda p: os.path.getmtime(p), reverse=True)
            args.style_json = _candidates[0]
            print(
                f"[check_paragraph_quality] auto-discovered style_json: {args.style_json}",
                file=sys.stderr,
            )
        else:
            print(
                "[check_paragraph_quality] warning: --font-consistency 명시되었으나 "
                f"{args.report_dir}/02_agent_notes/*_style.json 미발견. F1/F2/F3 skip.",
                file=sys.stderr,
            )

    hwpx_path = args.hwpx_opt or args.hwpx
    if not hwpx_path:
        ap.error("HWPX 파일 경로 필수 — 위치 인자 또는 --hwpx 로 지정")
    if not os.path.exists(hwpx_path):
        print(f"ERROR: 파일 없음 {hwpx_path}", file=sys.stderr)
        sys.exit(1)

    report = check_paragraph_quality(hwpx_path)

    # v18+ F1~F5 통합
    fc_violation_count = 0
    if args.font_consistency or args.style_json or args.converter_scripts or args.vision_png:
        font_consistency = {}
        # F1 charPr role 일치
        font_consistency["F1"] = check_note_charpr_role_match(hwpx_path, args.style_json)
        # F2 header_patch 주입 확인
        font_consistency["F2"] = check_header_patch_applied(hwpx_path, args.style_json)
        # F3 폰트 위계
        font_consistency["F3"] = check_font_hierarchy(hwpx_path, args.style_json)
        # F4 컨버터 스크립트 grep
        cs_list = [p.strip() for p in args.converter_scripts.split(",") if p.strip()] \
            if args.converter_scripts else []
        font_consistency["F4"] = check_converter_script_hardcoding(cs_list)
        # F5 PNG hook — HWPX-070 SoR: render_report.json 자동 chain
        _render_report_json = args.render_report
        if not _render_report_json and args.report_dir:
            # 보고서 폴더에서 자동 탐색
            _candidate_rr = os.path.join(
                args.report_dir, "05_final", "render_output", "render_report.json"
            )
            if os.path.exists(_candidate_rr):
                _render_report_json = _candidate_rr
        font_consistency["F5"] = f5_vision_hook(args.vision_png, _render_report_json)
        report["font_consistency"] = font_consistency

        # 위반 합산 — F2 status=fail, F3 status=fail, F4 total_violations>0, F1 violations
        for rule_key, r in font_consistency.items():
            if not isinstance(r, dict):
                continue
            if r.get("status") == "fail":
                # F1: violations list, F2: missing list, F3: violations list
                if "violations" in r:
                    fc_violation_count += len(r["violations"])
                if "missing" in r:
                    fc_violation_count += len(r["missing"])
            elif r.get("total_violations"):
                fc_violation_count += r["total_violations"]
            elif r.get("violations") and not r.get("skipped"):
                fc_violation_count += len(r["violations"])

    # P-013 (SCHEMA-004): --out/--md 우선 → --report-dir 다음 → 기존 fallback.
    if args.out:
        json_out = args.out
    elif args.report_dir:
        _final_dir = os.path.join(args.report_dir, "05_final")
        os.makedirs(_final_dir, exist_ok=True)
        json_out = os.path.join(_final_dir, "final_report_para_quality.json")
    else:
        json_out = os.path.splitext(hwpx_path)[0] + "_para_quality.json"

    if args.md:
        md_out = args.md
    elif args.report_dir:
        _final_dir = os.path.join(args.report_dir, "05_final")
        os.makedirs(_final_dir, exist_ok=True)
        md_out = os.path.join(_final_dir, "final_report_para_quality.md")
    else:
        md_out = os.path.splitext(hwpx_path)[0] + "_para_quality.md"

    # HWPX-120 SoR: chart_candidates의 PPT/PNG 산출물 존재 검사
    # 차트가 본문에 마커로 명시되어 있는데 05_final/charts/<chart_id>.pptx가 누락되면 violation
    ppt_violations = _check_chart_artifacts_exist(args.report_dir, hwpx_path)
    if ppt_violations:
        report.setdefault("violations", {})["missing_chart_artifacts"] = ppt_violations
        report["total_violations"] = report.get("total_violations", 0) + len(ppt_violations)

    with open(json_out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    with open(md_out, "w", encoding="utf-8") as f:
        f.write(to_markdown(report))

    total = report["total_violations"] + fc_violation_count
    print(f"✅ 검증 완료: 본문 품질 위반 {report['total_violations']}건 + 글꼴 일관성 위반 {fc_violation_count}건")
    print(f"   JSON: {json_out}")
    print(f"   MD:   {md_out}")
    for k, v in report["violations"].items():
        if v:
            print(f"   - {k}: {len(v)}건")
    if "font_consistency" in report:
        for k, r in report["font_consistency"].items():
            status = r.get("status") or ("skipped" if r.get("skipped") else "n/a")
            print(f"   - {k}: {status}")

    # HWPX-094 SoR: 04_reviews/checker_report.md 종합 검수 보고서 생성
    # render_report.json + para_quality.json 통합 요약 (사용자 최종 검토용)
    if args.report_dir:
        try:
            _write_checker_consolidated_report(args.report_dir, hwpx_path, report, fc_violation_count)
        except Exception as exc:
            print(f"   ⚠ checker_report.md 작성 실패: {exc}")
        # HWPX-040: PDF 가 렌더된 상태라면 page_count_known=True 로 갱신
        try:
            _update_page_change_report(args.report_dir, hwpx_path)
        except Exception as exc:
            print(f"   ⚠ conversion_page_change_report.json 갱신 실패: {exc}")

        # v15+ HWPX-083 SoR: agent_messages.jsonl 자동 deliverable 발행
        try:
            _append_agent_message_deliverable(
                report_dir=args.report_dir,
                actor="체커",
                kind="deliverable",
                summary=f"단락 품질 검증 완료: 위반 {total}건",
                files=[json_out, md_out],
                payload={"total_violations": total, "font_consistency_violations": fc_violation_count},
            )
        except Exception as exc:
            print(f"   ⚠ agent_messages.jsonl 자동 기록 실패: {exc}")

    sys.exit(0 if total == 0 else 2)


def _append_agent_message_deliverable(report_dir, actor, kind, summary, files, payload):
    """v15+ HWPX-083: agent_messages.jsonl 자동 append.

    스크립트 main() 종료 시 deliverable 이벤트를 1건 자동 발행하여
    오케스트레이터의 추적 누락을 방지함. 99_tools/append_agent_message.py 가
    존재하면 그것을 사용하고, 없으면 직접 JSONL append.
    """
    if not report_dir:
        return
    import datetime as _dt
    import uuid as _uuid
    notes_dir = os.path.join(report_dir, "02_agent_notes")
    os.makedirs(notes_dir, exist_ok=True)
    log_path = os.path.join(notes_dir, "agent_messages.jsonl")
    event = {
        "id": str(_uuid.uuid4()),
        "ts": _dt.datetime.now().isoformat(timespec="seconds"),
        "actor": actor,
        "kind": kind,
        "summary": summary,
        "refs": {"files": files or []},
        "payload": payload or {},
    }
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


def _update_page_change_report(report_dir, hwpx_path):
    """HWPX-040 SoR: conversion_page_change_report.json 의 ``page_count_known`` 갱신.

    PDF 렌더링이 완료되어 ``05_final/render_output/render_report.json`` 의
    ``pdf_path`` 가 존재할 때, PDF 페이지 수를 추출하여
    ``05_final/conversion_page_change_report.json`` 의
    ``page_count_known`` 를 ``True`` 로 갱신하고 ``page_count`` 필드를 부여한다.

    체커가 매 라운드 호출되므로 PDF 가 갱신될 때마다 페이지 카운트가 최신화된다.
    PDF 가 없으면 무변경 (현 값 유지).
    """
    if not report_dir:
        return None
    final_dir = os.path.join(report_dir, "05_final")
    page_report_path = os.path.join(final_dir, "conversion_page_change_report.json")
    if not os.path.exists(page_report_path):
        return None

    try:
        with open(page_report_path, encoding="utf-8") as pf:
            page_report = json.load(pf)
    except (OSError, json.JSONDecodeError):
        return None

    # PDF 후보 경로
    pdf_candidates = [
        os.path.join(final_dir, "render_output", "report.pdf"),
        os.path.splitext(hwpx_path)[0] + "_rendered" + os.sep + "report.pdf",
    ]
    render_report_path = os.path.join(final_dir, "render_output", "render_report.json")
    if os.path.exists(render_report_path):
        try:
            with open(render_report_path, encoding="utf-8") as rf:
                rdata = json.load(rf)
                pdf_from_render = rdata.get("pdf_path")
                if pdf_from_render and os.path.exists(pdf_from_render):
                    pdf_candidates.insert(0, pdf_from_render)
        except (OSError, json.JSONDecodeError):
            pass

    pdf_path = next((p for p in pdf_candidates if os.path.exists(p)), None)
    if not pdf_path:
        # 렌더링 전: 갱신 불필요
        return None

    # PDF 페이지 수 추출 (pypdf → PyPDF2 → 폴백 헤더 카운트)
    page_count = None
    try:
        try:
            from pypdf import PdfReader  # type: ignore
        except ImportError:  # pragma: no cover
            from PyPDF2 import PdfReader  # type: ignore
        reader = PdfReader(pdf_path)
        page_count = len(reader.pages)
    except Exception:
        try:
            with open(pdf_path, "rb") as bf:
                data = bf.read()
            page_count = data.count(b"/Type /Page") - data.count(b"/Type /Pages")
            if page_count < 1:
                page_count = None
        except OSError:
            page_count = None

    if not page_count or page_count < 1:
        return None

    page_report["page_count_known"] = True
    page_report["page_count"] = page_count
    # changed_pages 가 빈 리스트이거나 placeholder인 경우, 전체 페이지 범위로 갱신
    if not page_report.get("changed_pages"):
        page_report["changed_pages"] = list(range(1, page_count + 1))
    page_report["page_count_source"] = pdf_path

    try:
        with open(page_report_path, "w", encoding="utf-8") as pf:
            json.dump(page_report, pf, ensure_ascii=False, indent=2)
    except OSError:
        return None
    print(f"   PAGE_COUNT: {page_count} → {page_report_path}")
    return page_count


def _write_checker_consolidated_report(report_dir, hwpx_path, para_report, fc_violation_count):
    """HWPX-094 SoR: 04_reviews/checker_report.md 종합 보고서.

    para_quality.json + (있다면) render_report.json 을 1개의 사용자 검토용 MD로 통합.
    """
    reviews_dir = os.path.join(report_dir, "04_reviews")
    os.makedirs(reviews_dir, exist_ok=True)
    out_md = os.path.join(reviews_dir, "checker_report.md")

    # render_report.json 후보 경로 탐색
    render_paths = [
        os.path.join(report_dir, "05_final", "render_output", "render_report.json"),
        os.path.splitext(hwpx_path)[0] + "_rendered" + os.sep + "render_report.json",
    ]
    render_data = None
    render_used = None
    for rp in render_paths:
        if os.path.exists(rp):
            try:
                with open(rp, encoding="utf-8") as rf:
                    render_data = json.load(rf)
                render_used = rp
                break
            except Exception:
                continue

    lines = ["# 체커 종합 검수 보고서 (checker_report.md)", ""]
    lines.append(f"- 대상 HWPX: `{hwpx_path}`")
    lines.append(f"- 본문 품질 위반: **{para_report.get('total_violations', 0)}건**")
    lines.append(f"- 글꼴 일관성 위반: **{fc_violation_count}건**")
    lines.append("")
    lines.append("## 1) 단락 품질 (para_quality)")
    for k, v in (para_report.get("violations") or {}).items():
        if v:
            lines.append(f"- {k}: {len(v)}건")
    lines.append("")
    lines.append("## 2) 글꼴 일관성 (F1~F5)")
    for k, r in (para_report.get("font_consistency") or {}).items():
        status = r.get("status") or ("skipped" if r.get("skipped") else "n/a")
        lines.append(f"- {k}: {status}")
    lines.append("")
    lines.append("## 3) 렌더링 결과 (render_report)")
    if render_data is not None:
        lines.append(f"- 출처: `{render_used}`")
        lines.append(f"- status: **{render_data.get('status', 'unknown')}**")
        lines.append(f"- pdf: `{render_data.get('pdf_path', '')}`")
        lines.append(f"- image_count: {len(render_data.get('image_paths', []) or [])}")
    else:
        lines.append("- (render_report.json 미발견 — render_hwpx.py 미실행 또는 산출물 없음)")
    lines.append("")
    lines.append("## 4) 사용자 최종 검토 가이드")
    lines.append("- 위반 0건 + render passed 인 경우 그대로 제출 가능.")
    lines.append("- 위반 발생 시 수정자에게 auto_quality_round 라운드 위임 (P-008 SoR, max 3).")

    with open(out_md, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"   CHECKER: {out_md}")

    # HWPX-113: quality_rounds.md도 함께 작성/append (P-008 SoR 라운드 이력)
    _append_quality_rounds_log(
        reviews_dir,
        para_report=para_report,
        fc_violation_count=fc_violation_count,
        render_data=render_data,
    )


def _check_chart_artifacts_exist(report_dir, hwpx_path):
    """HWPX-120 SoR: chart_candidates의 PPT/PNG 산출물 존재 검사.

    final_report.json의 chart_candidates[]에서 chart_id를 추출하고,
    05_final/charts/<chart_id>.pptx와 .png 존재 여부를 확인.
    누락 시 violation 리스트 반환.
    """
    violations = []
    if not report_dir:
        return violations
    # final_report.json 위치 추정
    candidate_jsons = [
        os.path.join(report_dir, "05_final", "final_report.json"),
        os.path.splitext(hwpx_path)[0] + ".json",
    ]
    final_data = None
    for jp in candidate_jsons:
        if os.path.exists(jp):
            try:
                with open(jp, encoding="utf-8") as f:
                    final_data = json.load(f)
                break
            except (OSError, json.JSONDecodeError):
                continue
    if not isinstance(final_data, dict):
        return violations
    charts = final_data.get("chart_candidates") or []
    if not isinstance(charts, list):
        return violations
    charts_dir = os.path.join(report_dir, "05_final", "charts")
    for c in charts:
        if not isinstance(c, dict):
            continue
        cid = c.get("chart_id")
        if not cid:
            continue
        pptx_path = os.path.join(charts_dir, f"{cid}.pptx")
        png_path = os.path.join(charts_dir, f"{cid}.png")
        missing = []
        if not os.path.exists(pptx_path):
            missing.append("pptx")
        if not os.path.exists(png_path):
            missing.append("png")
        if missing:
            violations.append({
                "chart_id": cid,
                "missing": missing,
                "expected_pptx": pptx_path,
                "expected_png": png_path,
                "severity": "warning",
                "advice": f"그래퍼가 차트 {cid} 산출물 미생성. "
                          f"99_tools/run_grapher.py 재실행 또는 본문 마커 정합성 확인",
            })
    return violations


def _append_quality_rounds_log(reviews_dir, para_report, fc_violation_count, render_data):
    """HWPX-113 SoR: 04_reviews/quality_rounds.md 라운드 이력 누적.

    체커 실행마다 1행 append. 작성자/수정자가 라운드별 검출·수정 추이를
    한눈에 확인 가능. 존재하지 않으면 헤더와 함께 생성.
    """
    import datetime as _dt
    log_path = os.path.join(reviews_dir, "quality_rounds.md")
    new_file = not os.path.exists(log_path)
    total_v = para_report.get("total_violations", 0)
    render_status = (render_data or {}).get("status", "n/a")
    overall = "PASS" if (total_v == 0 and fc_violation_count == 0 and render_status in ("passed", "n/a")) else "FAIL"
    ts = _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        with open(log_path, "a", encoding="utf-8") as f:
            if new_file:
                f.write("# 품질 라운드 이력 (quality_rounds.md)\n\n")
                f.write("체커 실행마다 1행 append. P-008 auto_quality_round 라운드 추이.\n\n")
                f.write("| 시각 | para_violations | font_violations | render_status | 종합 |\n")
                f.write("|---|---|---|---|---|\n")
            f.write(f"| {ts} | {total_v} | {fc_violation_count} | {render_status} | {overall} |\n")
        print(f"   CHECKER: {log_path}")
    except OSError as e:
        print(f"   ⚠ quality_rounds.md 작성 실패: {e}", file=sys.stderr)


if __name__ == "__main__":
    main()
