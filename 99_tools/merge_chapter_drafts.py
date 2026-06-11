#!/usr/bin/env python3
"""merge_chapter_drafts.py — 챕터별 JSON → final_report.json 통합기 (v13+).

수정자가 정제한 `03_chapter_drafts/revised_chXX_*.json` 여러 개를 받아 컨버터가
입력으로 사용할 단일 `05_final/final_report.json`을 만든다. 추가로 그래퍼 1차
pass의 `04_reviews/grapher_patch.json`을 자동 merge한다.

본 헬퍼가 해결하는 v12 공백 (v13 BLOCKING-1):
  - 작성자/수정자는 챕터당 1개 JSON 파일을 만들지만, 컨버터는 단일 JSON 1개를
    입력으로 받는다. 누가 어떻게 챕터별 파일들을 합치는지가 v12 지침에서
    "오케스트레이터가 merge한다"로만 명시되어 있어 절차·도구 누락 상태.
  - 본 헬퍼는 결정론적이고 재현 가능한 통합 방식을 제공한다.

통합 규칙
---------
1. **챕터 ID 정렬**: `revised_chXX_*.json`의 `XX` 숫자 기준 오름차순.
2. **최상위 메타** (`doc_type`, `title`, `decision`, `appendices` 등) 추출
   - 첫 챕터 파일에서 추출. 다른 챕터 파일에 같은 키가 있으면 첫 값이 우선.
   - 단, `appendices[]`는 모든 챕터 파일에서 합산 (id 기준 dedup).
3. **`sections[]` 누적**: 챕터별 `sections[]`를 순서대로 이어붙임.
   - 각 챕터의 `sections[]`가 비어 있으면 챕터 dict 자체를 `sections[]`의
     1개 원소로 취급 (작성자가 챕터 = section 1:1로 작성한 경우 호환).
4. **그래퍼 patch merge** (선택):
   - `04_reviews/grapher_patch.json`이 있으면 `table_decoration_patches[]`를
     `json_path` 기준으로 in-place 적용.
   - `chart_candidates[]`는 `final_report.json` 최상위에 `chart_candidates`
     필드로 보존 (컨버터가 사용).
5. **`user_review_status` 검증**: 모든 챕터의 상태가 `revised` 또는 `reviewed`
   이상이어야 통합. 미만이면 `--force` 없이는 실패.
6. **출력**: `05_final/final_report.json`. 기존 파일이 있으면 `_v2`, `_v3`
   접미사 부여.

사용법
------
기본 통합:
    python merge_chapter_drafts.py --report-dir "<보고서폴더>"

force 모드 (검증 우회):
    python merge_chapter_drafts.py --report-dir "<보고서폴더>" --force

출력 경로 지정:
    python merge_chapter_drafts.py --report-dir "<보고서폴더>" \\
        --output "<보고서폴더>/05_final/final_report.json"

dry-run (통합 결과 미리보기만 표시):
    python merge_chapter_drafts.py --report-dir "<보고서폴더>" --dry-run
"""
from __future__ import annotations

import argparse
import datetime as _dt
import glob
import hashlib
import json
import os
import re
import sys

# ORCH-051 SoR (P-051): cp949 PowerShell 환경에서도 이모지/한글 출력이 깨지지 않도록
# stdout/stderr UTF-8 + errors=replace 강제. Python 3.7+ reconfigure 사용.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        pass


# ORCH-004 SoR (P-004 결합):
# - 기본 허용: revised/reviewed/ready_for_convert/auto_quality_round
# - --allow-approved 사용 시: approved 챕터를 promote_chapter_status.py로 자동 전이 후 머지
_VALID_STATUS = {"revised", "reviewed", "ready_for_convert", "auto_quality_round"}
_APPROVED_STATUS = {"approved"}

# ORCH-003 SoR: section_like 화이트리스트.
# 챕터 dict에서 section 으로 흡수 가능한 키 집합. 이 외의 키(chart_candidates,
# appendices, decision 등)는 메타로 분리되어 final 최상위 또는 별도 경로에서 처리된다.
_SECTION_KEYS = {
    "heading",
    "paragraphs",
    "subsections",
    "tables",
    "additional_tables",
    "lists",
    "decoration",
    "system_notes",
    "notes",
    "table",
}

# ORCH-049 SoR (P-026 결합): 챕터 최상위 시간/스키마 메타 화이트리스트.
# section_like으로 흡수 금지 - section heading 위치 메타에 created_at/generated_at이
# 끼면 컨버터/렌더러가 chapter 메타로 오인하거나 챕터간 충돌이 발생함.
# final 최상위 metadata 블록으로 통합(최초 등장 우선)되고 챕터 dict 안에서는 제거된다.
_TIME_META_KEYS = {
    "created_at",
    "generated_at",
    "updated_at",
    "last_edited_by",
    "last_edited_at",
    "schema_version",
}


def _now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def _load_json(path, default=None):
    """ORCH-035 SoR: OSError/JSONDecodeError 시 stderr warning + default 반환 (silent skip 금지)."""
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        sys.stderr.write(
            f"⚠ JSON 로드 실패: {path} ({type(exc).__name__}: {exc}) — default 반환\n"
        )
        return default


def _save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def _auto_suffix(path):
    """기존 파일이 있으면 _v2, _v3... 접미사 부여."""
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(f"{base}_v{n}{ext}"):
        n += 1
    return f"{base}_v{n}{ext}"


def _find_chapter_files(report_dir):
    """챕터별 best-of(revised > draft, 동일 kind면 mtime 최신).

    ORCH-011 SoR: revised가 1개라도 있으면 draft 라인을 통째 무시하던 기존
    동작 폐기. 챕터별로 독립 선택하여 부분 재실행을 지원한다.
      - ch04만 새 draft, ch01-3은 revised인 시나리오에서 ch04가 사라지던 문제 해소.
      - 동일 chapter_num에 _v2/_v3 파일이 있으면 최신 mtime 선택.

    반환: (선택된 파일 경로 리스트, "mixed"|"revised"|"draft")
    """
    drafts_dir = os.path.join(report_dir, "03_chapter_drafts")
    all_files = (
        glob.glob(os.path.join(drafts_dir, "draft_ch*.json"))
        + glob.glob(os.path.join(drafts_dir, "revised_ch*.json"))
    )
    # ORCH-013 SoR: 동일 chapter_num + _v2/_v3 공존 시 mtime 최신만 선택.
    # 파일명에서 `_v\d+` suffix를 정규화 후 (chapter_num, kind, base) 키로 그룹화.
    by_chapter: dict = {}
    for p in all_files:
        num = _chapter_num(p)
        kind = "revised" if os.path.basename(p).startswith("revised_") else "draft"
        try:
            mtime = os.path.getmtime(p)
        except OSError:
            mtime = 0.0
        by_chapter.setdefault(num, []).append((kind, p, mtime))

    result = []
    kinds_used = set()
    for num in sorted(by_chapter.keys()):
        candidates = by_chapter[num]
        revised_cands = [c for c in candidates if c[0] == "revised"]
        if revised_cands:
            # ORCH-013: _v2/_v3 공존 시 mtime 최신 선택
            best = max(revised_cands, key=lambda c: c[2])
        else:
            draft_cands = [c for c in candidates if c[0] == "draft"]
            if not draft_cands:
                continue
            # ORCH-013: draft도 동일 처리 (mtime 최신)
            best = max(draft_cands, key=lambda c: c[2])
        result.append(best[1])
        kinds_used.add(best[0])

    if not result:
        return [], "draft"
    if kinds_used == {"revised"}:
        kind_label = "revised"
    elif kinds_used == {"draft"}:
        kind_label = "draft"
    else:
        kind_label = "mixed"
    return result, kind_label


def _chapter_num(path):
    """파일명에서 챕터 번호 추출. revised_ch04_xxx.json → 4.

    ORCH-012 SoR: 정규식 완화 — heading 없는 파일(`draft_ch04.json`)도 정상 정렬.
    허용 패턴:
      - ch04_xxx.json, ch04.json, chapter04_xxx.json, 챕터04_xxx.json
      - 대소문자 무시. _v2/_v3 접미사도 정상 추출 (ORCH-013에서 별도 처리).
    """
    m = re.search(r"ch(?:apter|챕터)?(\d+)(?:_|\.json|$)", os.path.basename(path), re.IGNORECASE)
    return int(m.group(1)) if m else 999


def _strip_version_suffix(name):
    """파일명에서 `_v\\d+` suffix 제거 (ORCH-013).

    revised_ch04_full_v2.json → revised_ch04_full.json
    동일 chapter_num + 다른 v2/v3가 있으면 mtime 최신 선택용 정규화.
    """
    base, ext = os.path.splitext(name)
    base = re.sub(r"_v\d+$", "", base)
    return base + ext


def _chapter_num_from_id(chapter_id):
    """chapter_id에서 숫자 추출. 'ch04' → 4, 미식별 → '?'."""
    if not chapter_id:
        return "?"
    m = re.search(r"\d+", str(chapter_id))
    return m.group(0) if m else "?"


def _validate_status(chapters, force, *, allow_approved=False, include_quality_round=False):
    """모든 챕터의 user_review_status가 통합 가능한 상태인지 검사.

    ORCH-004 SoR (P-004):
      - allow_approved=True: approved 상태도 통과시키되 promote_chapter_status.py로
        자동 전이 후 머지 (호출부에서 처리).
      - force=True: deprecated 경로. 검증 우회. 신규 코드는 --allow-approved 또는
        --incremental 권장.

    ORCH-018 SoR (P-008):
      - 기본 동작: auto_quality_round 상태 챕터가 1개라도 있으면 머지 차단 (라운드 진행 중
        final_report 생성 금지). --include-quality-round 명시 또는 --force 시만 통과.
      - 사용자/오케스트레이터는 라운드 종료(quality_rounds.md 종료 사유 기록) 후
        ready_for_convert로 전이한 뒤 컨버터를 호출해야 함.
    """
    invalid = []
    approved = []
    quality_round = []
    for path, ch in chapters:
        st = ch.get("user_review_status")
        if st == "auto_quality_round":
            quality_round.append((os.path.basename(path), st))
            if st in _VALID_STATUS:
                continue
        if st in _VALID_STATUS:
            continue
        if allow_approved and st in _APPROVED_STATUS:
            approved.append((path, st))
            continue
        invalid.append((os.path.basename(path), st or "<없음>"))

    # ORCH-018: auto_quality_round 진행 중에는 머지 차단 (force/include-quality-round 명시 시만 허용)
    if quality_round and not (force or include_quality_round):
        print("⛔ auto_quality_round 챕터 발견 — 라운드 진행 중 final_report 생성 금지 (ORCH-018):")
        for fn, st in quality_round:
            print(f"   - {fn}: {st}")
        print("   라운드 종료 후 promote_chapter_status.py --from auto_quality_round --to ready_for_convert 실행 권장")
        print("   --include-quality-round: 라운드 진행 중에도 강제 머지 (예외적 사용)")
        print("   --force: deprecated 우회 (가능하면 사용하지 말 것)")
        sys.exit(2)

    if invalid and not force:
        print("⛔ user_review_status 검증 실패:")
        for fn, st in invalid:
            print(f"   - {fn}: {st} (revised 이상 필요)")
        print("   --allow-approved: approved 챕터를 ready_for_convert로 자동 전이 (P-004 권장)")
        print("   --incremental: 기존 final_report.json + 변경 챕터만 머지")
        print("   --force: deprecated 우회 (가능하면 사용하지 말 것)")
        sys.exit(2)
    return invalid, approved


def _promote_approved_chapters(approved_pairs, report_dir, *, verbose=True):
    """approved 챕터를 promote_chapter_status.py로 ready_for_convert 전이 (P-004).

    ORCH-004: SCHEMA-002에서 신설된 promote_chapter_status.py를 자동 호출.
    스크립트가 없으면 in-process로 user_review_status만 변경하고 경고.
    """
    if not approved_pairs:
        return
    tool_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "promote_chapter_status.py")
    if not os.path.exists(tool_path):
        # fallback: in-process 전이 (파일은 수정하지 않음 - chapters 리스트만 갱신)
        for path, _ in approved_pairs:
            print(f"   ⚠ promote_chapter_status.py 없음 → in-memory 전이: {os.path.basename(path)}", file=sys.stderr)
        return
    import subprocess
    for path, _ in approved_pairs:
        # chapter id prefix 추출 (파일명 ch01_xxx → ch01)
        ch_prefix = f"ch{_chapter_num(path):02d}"
        try:
            subprocess.run(
                [sys.executable, tool_path, "--report-dir", report_dir,
                 "--from", "approved", "--to", "ready_for_convert",
                 "--chapter", ch_prefix,
                 "--reason", "merge_chapter_drafts.py --allow-approved 자동 전이 (P-004)"],
                check=True, capture_output=True, text=True, encoding="utf-8",
            )
            if verbose:
                print(f"   ✓ approved → ready_for_convert: {os.path.basename(path)}")
        except subprocess.CalledProcessError as e:
            print(f"   ⚠ promote 실패: {os.path.basename(path)}: {e.stderr}", file=sys.stderr)


def _merge_sections(chapters):
    """각 챕터의 sections[]를 super-section으로 묶어 final.sections에 추가 (v15+ IMP-012).

    규약:
    - 챕터에 sections가 1개이고 그 heading이 chapter_heading과 같으면 그대로 (이중 nesting 방지)
    - 챕터에 sections가 여러 개이거나 heading이 다르면 chapter_heading의 super-section으로
      묶어서 sections를 subsections로 변환. → final.sections.length == 챕터 수 (Ⅰ~Ⅴ).
    - 각 결과 section에 _chapter_id 메타 주입 (컨버터·체커 추적용)

    v14 이전: 모든 챕터의 sections를 평탄화하여 final.sections에 누적. 결과적으로
    챕터 번호가 Ⅰ~Ⅶ 등 sections 개수만큼 증가하는 IMP-012 발생.
    """
    merged = []
    for path, ch in chapters:
        # ORCH-046 SoR: chapter_id 누락 시 파일명에서 자동 부여 + stderr warning
        ch_id = ch.get("chapter_id")
        if not ch_id:
            ch_id = f"ch{_chapter_num(path):02d}"
            print(
                f"⚠ chapter_id 누락 - 파일명에서 자동 부여: {ch_id} ({os.path.basename(path)})",
                file=sys.stderr,
            )
        ch_heading = ch.get("chapter_heading") or ch.get("heading") or "?"
        sects = ch.get("sections")
        # SCHEMA-019 (P-020): 챕터 최상위 system_notes는 시스템 자동 기록 필드.
        # 작성자/수정자는 직접 작성 금지(P-020). 본 헬퍼는 super-section/section_like 변환 시
        # 손실되지 않도록 보존. system_notes는 시스템 자동 기록만 허용 (작성자/수정자가
        # 직접 만들지 않으므로 보존 대상은 오케스트레이터·헬퍼가 기록한 항목임).
        ch_system_notes = ch.get("system_notes")

        # ORCH-003 SoR: 화이트리스트 추출. chart_candidates/appendices/decision 등 메타는
        # section으로 흡수 금지. P-012(그래퍼 단독) 위반 방지를 위해 챕터 최상위 chart_candidates는
        # 무시 + warning.
        if "chart_candidates" in ch:
            print(
                f"   ⚠ ch{_chapter_num_from_id(ch_id)}: 챕터 최상위 chart_candidates 무시 "
                f"(P-012: 그래퍼 단독 권한, grapher_patch.json에서만 처리)",
                file=sys.stderr,
            )

        if not isinstance(sects, list) or not sects:
            # paragraphs만 있고 sections 없는 케이스: super-section heading=chapter_heading 부여
            # ORCH-049 SoR: _TIME_META_KEYS는 명시적으로 section_like에서 제외 (이중 안전)
            section_like = {
                k: v for k, v in ch.items()
                if k in _SECTION_KEYS and k not in _TIME_META_KEYS
            }
            if section_like or ch.get("paragraphs"):
                section_like["_chapter_id"] = ch_id
                if not section_like.get("heading"):
                    section_like["heading"] = ch_heading
                # P-020: 챕터 최상위 system_notes를 section_like에 이관 (손실 방지)
                if ch_system_notes:
                    existing = section_like.get("system_notes") or []
                    section_like["system_notes"] = list(existing) + list(ch_system_notes)
                merged.append(section_like)
            else:
                # 챕터당 최소 1개 section 보장 (heading만 있는 빈 section)
                merged.append({"_chapter_id": ch_id, "heading": ch_heading, "paragraphs": []})
            continue

        if len(sects) == 1 and sects[0].get("heading") == ch_heading:
            s = dict(sects[0])
            s["_chapter_id"] = ch_id
            # P-020: 챕터 최상위 system_notes를 section에 이관 (기존 section의 system_notes와 병합)
            if ch_system_notes:
                existing = s.get("system_notes") or []
                s["system_notes"] = list(existing) + list(ch_system_notes)
            merged.append(s)
        else:
            super_sec = {
                "heading": ch_heading,
                "_chapter_id": ch_id,
                "subsections": list(sects),
            }
            # P-020: super-section 변환 시 챕터 최상위 system_notes를 super-section에 보존
            if ch_system_notes:
                super_sec["system_notes"] = list(ch_system_notes)
            merged.append(super_sec)
    return merged


def _merge_appendices(chapters):
    """모든 챕터의 appendices[]를 합산. id 기준 중복 제거 (P-026: 최초 등장 우선)."""
    seen = set()
    merged = []
    for _, ch in chapters:
        for ap in ch.get("appendices", []) or []:
            ap_id = ap.get("id") or ap.get("path") or json.dumps(ap, ensure_ascii=False)
            if ap_id in seen:
                continue
            seen.add(ap_id)
            merged.append(ap)
    return merged


def _merge_incremental(final, prev_final, changed_chapter_ids):
    """ORCH-004 incremental 모드: 기존 final_report.json을 base로 변경된 챕터만 덮어쓴다.

    각 section의 _chapter_id로 변경 대상 식별. prev_final.sections 중 changed_chapter_ids에
    포함되지 않는 항목은 그대로 유지, 포함되는 항목은 final.sections에서 가져온 신규로 교체.
    """
    if not prev_final or not isinstance(prev_final.get("sections"), list):
        return final
    new_secs_by_id = {}
    new_secs_other = []
    for sec in final.get("sections", []) or []:
        sid = sec.get("_chapter_id")
        if sid:
            new_secs_by_id[sid] = sec
        else:
            new_secs_other.append(sec)

    merged_secs = []
    used_ids = set()
    for sec in prev_final.get("sections", []) or []:
        sid = sec.get("_chapter_id")
        if sid in changed_chapter_ids and sid in new_secs_by_id:
            merged_secs.append(new_secs_by_id[sid])
            used_ids.add(sid)
        else:
            merged_secs.append(sec)
    # prev에 없던 신규 챕터 추가
    for sid, sec in new_secs_by_id.items():
        if sid not in used_ids:
            merged_secs.append(sec)
    merged_secs.extend(new_secs_other)
    final["sections"] = merged_secs
    # appendices도 P-026 최초 등장 우선으로 prev+new 합산
    seen = set()
    new_apps = []
    for ap in (prev_final.get("appendices") or []) + (final.get("appendices") or []):
        ap_id = ap.get("id") or ap.get("path") or json.dumps(ap, ensure_ascii=False)
        if ap_id in seen:
            continue
        seen.add(ap_id)
        new_apps.append(ap)
    if new_apps:
        final["appendices"] = new_apps
    return final


def _extract_top_meta(chapters):
    """ORCH-047 / ORCH-049 / P-026 SoR — 최초 등장 우선 (None이 아닌 최초 값 채택).

    정책:
      - doc_type/title/decision/agency/approver/submitter 등 top-level meta는
        첫 챕터(ch01)에서 작성 권장. 누락 시 후속 챕터의 값이 채택됨.
      - 한 번 채택된 키는 이후 챕터에서 재채택하지 않음 (최초 등장 보존).
      - appendices는 _merge_appendices 별도 함수에서 모든 챕터에서 수집 + dedup.
      - ORCH-049: 시간/스키마 메타(_TIME_META_KEYS)는 별도 metadata 블록에 통합
        (최초 등장 우선) — section 흡수 금지로 챕터간 created_at/generated_at 충돌 차단.
    """
    meta = {
        "doc_type": None,
        "title": None,
        "decision": None,
        "agency": None,
        "approver": None,
        "submitter": None,
    }
    time_meta: dict = {}
    for _, ch in chapters:
        for key in meta:
            if meta[key] is None and ch.get(key) is not None:
                meta[key] = ch[key]
        # ORCH-049: 시간 메타는 최초 등장 우선
        for key in _TIME_META_KEYS:
            if key not in time_meta and ch.get(key) is not None:
                time_meta[key] = ch[key]
    if time_meta:
        meta["metadata"] = time_meta
    return meta


def _normalize_table_identity(t):
    """표 객체의 id/table_id 식별자를 정규화 (P-003·HWPX-123·DATA 필드명갭 SoR).

    챕터 JSON 표는 식별자를 'table_id'로 보유하나 walker·컨버터는 'id'를 읽던 갭을 해소.
      - id 만 존재     → table_id = id (역방향 미러)
      - table_id 만 존재 → id = table_id
      - 둘 다 부재      → auto_<sha8(rows JSON)> 를 id·table_id 양쪽에 부여.
        공식은 그래퍼 _grapher_patch_gen.py 와 byte 동일:
        "auto_" + sha256(json.dumps(rows, ensure_ascii=False))[:8] (HWPX-123 SoR).
    반환: canonical id(str). t가 dict가 아니면 None.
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


def _walk_tables(root, max_depth=10):
    """final_report 전체에서 (id, table_dict) 쌍을 모두 yield (ORCH-060 v15+ 재귀).

    ORCH-060 SoR (P-060): sections > subsections > sub-subsections 3단 이상의 super-section
    구조까지 재귀 순회. v14까지 2단(sections/subsections)만 처리하던 한계 해소.
    sections[*].tables[*], sections[*].subsections[*].tables[*], sections[*].subsections[*].subsections[*].tables[*]
    및 단수형 sec["table"]/sec["additional_tables"][*] 모두 탐색.

    DATA 필드명갭 fix: 각 표는 _normalize_table_identity로 id/table_id 미러(+auto_<sha8>)
      정규화 후 yield → 'table_id'만 보유한 표도 매칭 가능(둘 다 없어도 auto_ 부여).
    ORCH fix: paragraphs[].table·subparagraphs[].table(본문 단락 부착 표)까지 재귀.
    max_depth: 무한 재귀 방어용 한도(기본 10단).
    """
    if not isinstance(root, dict) or max_depth < 0:
        return
    # 단수형 table
    if "table" in root and isinstance(root["table"], dict):
        yield _normalize_table_identity(root["table"]), root["table"]
    # 복수형 tables / additional_tables(작성자 호환)
    for key in ("tables", "additional_tables"):
        for tbl in (root.get(key) or []):
            if isinstance(tbl, dict):
                yield _normalize_table_identity(tbl), tbl
    # 재귀: sections / subsections (어느 이름이든)
    for sub in (root.get("sections") or root.get("subsections") or []):
        yield from _walk_tables(sub, max_depth - 1)
    # ORCH-fix: paragraph / subparagraph 부착 표 재귀. _walk_tables가 sections/subsections만
    # 순회하던 한계로 본문 단락·하위단락 부착 표(paragraphs[].table, subparagraphs[].table)가
    # 누락되던 문제 해소(ORCH-060 super-section 재귀 정신과 동일, max_depth 방어 유지).
    for para in (root.get("paragraphs") or []):
        if isinstance(para, dict):
            yield from _walk_tables(para, max_depth - 1)
    for sub in (root.get("subparagraphs") or root.get("children") or []):
        if isinstance(sub, dict):
            yield from _walk_tables(sub, max_depth - 1)


def _walk_paragraphs(root, max_depth=10):
    """final_report 전체에서 paragraph dict 순회 (ORCH-060 재귀화).

    ORCH-007, P-003 기존 SoR 유지. ORCH-060: 3단 이상 super-section 지원.
    """
    if not isinstance(root, dict) or max_depth < 0:
        return
    for para in (root.get("paragraphs") or []):
        if isinstance(para, dict):
            yield para
    for sub in (root.get("sections") or root.get("subsections") or []):
        yield from _walk_paragraphs(sub, max_depth - 1)


def _resolve_by_id(final_data, id_type, target_id):
    """id_type ∈ {chart_id, table_id, paragraph_id}. final_data 전체에서 매칭 (P-003 SoR).

    ORCH-007 SoR: id 기반 매칭으로 표준화. json_path 폐기.
    """
    if not target_id:
        return None
    if id_type == "chart_id":
        for c in (final_data.get("chart_candidates") or []):
            if isinstance(c, dict) and c.get("chart_id") == target_id:
                return c
    elif id_type == "table_id":
        for tid, tbl in _walk_tables(final_data):
            if tid == target_id:
                return tbl
    elif id_type == "paragraph_id":
        for p in _walk_paragraphs(final_data):
            if p.get("paragraph_id") == target_id:
                return p
    return None


def _apply_grapher_patch(final, patch, *, strict=False, dry_run=False):
    """grapher_patch.json의 table_decoration_patches[]를 in-place 적용 (P-003 SoR).

    ORCH-007 SoR: id 기반 매칭만 사용 (chart_id/table_id/paragraph_id).
    json_path 필드는 deprecation warning + 무시.

    ORCH-034 SoR: 매칭 실패 fail-fast 옵션 추가.
      - strict=False (기본): 매칭 실패는 warning만 출력하고 계속 진행. 종료 후 missed 카운트 노출.
      - strict=True: 매칭 실패 시 즉시 ValueError 발생 → 컨버터 단계 전에 머지 중단.

    HWPX-119 SoR: dry-run 모드 추가. dry_run=True이면 final을 변경하지 않고
      매칭 가능/불가 카운트만 보고. 그래퍼가 patch 적용 전 충돌·매칭 누락
      여부를 사전 검증 가능. _resolve_by_id() 호출은 그대로 실행되지만,
      target["decoration"] = decoration 같은 in-place 변경과 chart_candidates,
      restored_tables 적용은 건너뜀.

    반환: 0이상의 int(legacy, applied 카운트만) 또는 dict {applied, missed, dry_run}.
    """
    applied = 0
    missed = 0
    for p in patch.get("table_decoration_patches", []) or []:
        decoration = p.get("decoration")
        if not decoration:
            continue
        target = None
        # P-003: id 기반 매칭 (인덱스 변동/구조 변경에 강함)
        tid = p.get("table_id") or p.get("_table_id")
        if tid:
            target = _resolve_by_id(final, "table_id", tid)
        cid = p.get("chart_id")
        if target is None and cid:
            target = _resolve_by_id(final, "chart_id", cid)
        pid = p.get("paragraph_id")
        if target is None and pid:
            target = _resolve_by_id(final, "paragraph_id", pid)
        # json_path: deprecated. warning 후 무시 (P-003)
        if target is None and p.get("json_path"):
            print(
                f"   ⚠ deprecation: json_path 사용 무시 ({p.get('json_path')}). "
                f"P-003 SoR: chart_id/table_id/paragraph_id 사용 필수",
                file=sys.stderr,
            )
        if target is None:
            ref = p.get("table_id") or p.get("chart_id") or p.get("paragraph_id") or "?"
            if strict:
                raise ValueError(
                    f"grapher_patch 매칭 실패 (strict 모드): {ref} — "
                    f"chart_id/table_id/paragraph_id가 final_report에 존재하지 않음"
                )
            print(f"   ⚠ patch 매칭 실패: {ref} (id 기반 매칭 해결 불가)", file=sys.stderr)
            missed += 1
            continue
        # HWPX-119: dry-run 모드 시 실제 적용 skip
        if not dry_run:
            target["decoration"] = decoration
        applied += 1
    if patch.get("chart_candidates") and not dry_run:
        # HWPX-057 SoR — chart_id 유니크 강제. 중복 발견 시 자동 suffix 부여 + warning.
        # HWPX-119: dry-run 시 chart_candidates 적용 skip
        raw_candidates = list(patch["chart_candidates"])
        seen_ids = {}
        deduped = []
        for cand in raw_candidates:
            cid = (cand.get("chart_id") or "").strip()
            if not cid:
                cid = f"auto_chart_{len(deduped) + 1}"
                cand = {**cand, "chart_id": cid, "_chart_id_assigned": True}
            if cid in seen_ids:
                seen_ids[cid] += 1
                new_cid = f"{cid}_dup{seen_ids[cid]}"
                while new_cid in seen_ids:
                    seen_ids[cid] += 1
                    new_cid = f"{cid}_dup{seen_ids[cid]}"
                seen_ids[new_cid] = 1
                cand = {**cand, "chart_id": new_cid, "_chart_id_original": cid,
                        "_chart_id_dedup_reason": "HWPX-057: chart_id 중복"}
                print(
                    f"   ⚠ HWPX-057: chart_id 중복 '{cid}' → '{new_cid}'로 자동 suffix 부여",
                    file=sys.stderr,
                )
            else:
                seen_ids[cid] = 1
            deduped.append(cand)
        final["chart_candidates"] = deduped
    if patch.get("restored_tables") and not dry_run:
        # HWPX-099: restored_tables를 (a) final["restored_tables"] 보존 + (b) 가능하면
        # sections[i].tables에 inline merge하여 컨버터가 별도 키 처리 없이 본문 표로 출력하게 함.
        # HWPX-119: dry-run 시 restored_tables 적용 skip
        restored = patch["restored_tables"]
        final["restored_tables"] = restored
        if isinstance(restored, list):
            for rt in restored:
                if not isinstance(rt, dict):
                    continue
                target_section = rt.get("section_index")
                target_chapter = rt.get("chapter_id")
                table_payload = rt.get("table") or rt.get("table_data") or rt
                # 대상 section 찾기
                target = None
                for s in final.get("sections", []) or []:
                    if not isinstance(s, dict):
                        continue
                    if target_chapter and (s.get("_chapter_id") == target_chapter or s.get("chapter_id") == target_chapter):
                        target = s
                        break
                if target is None and isinstance(target_section, int):
                    secs = final.get("sections", []) or []
                    if 0 <= target_section < len(secs):
                        target = secs[target_section]
                if isinstance(target, dict):
                    tables = target.setdefault("tables", [])
                    if isinstance(tables, list):
                        # 중복 방지 — 동일 table_id 존재 시 skip
                        new_tid = (table_payload.get("table_id") if isinstance(table_payload, dict) else None)
                        existing_tids = {t.get("table_id") for t in tables if isinstance(t, dict)}
                        if not new_tid or new_tid not in existing_tids:
                            tables.append(table_payload)
    if missed > 0 and not strict:
        print(
            f"⚠ ORCH-034: grapher_patch 매칭 실패 {missed}건 — --grapher-strict 옵션 권고 "
            f"(plain table로 렌더링되어 차트 누락 위험)",
            file=sys.stderr,
        )
    # HWPX-119: dry-run 결과 보고
    if dry_run:
        print(
            f"   [dry-run] grapher_patch: applied={applied} missed={missed} "
            f"chart_candidates_skipped restored_tables_skipped",
            file=sys.stderr,
        )
        return {"applied": applied, "missed": missed, "dry_run": True}
    return {"applied": applied, "missed": missed}


def merge_drafts(report_dir, output_path=None, *, force=False, dry_run=False,
                 allow_approved=False, incremental=False, include_quality_round=False,
                 grapher_strict=False, allow_empty=False, grapher_dry_run=False):
    """챕터 머지 메인 (ORCH-004 보강).

    Args:
      force: deprecated. 가능하면 사용 금지. 검증 우회.
      allow_approved: approved 챕터를 ready_for_convert로 자동 전이 (P-004).
      incremental: 기존 final_report.json + 변경 챕터만 머지.
      include_quality_round: ORCH-018 — auto_quality_round 챕터도 강제 머지 (예외적 사용).
      grapher_strict: ORCH-034 — grapher_patch 매칭 실패 시 즉시 ValueError 발생.
      allow_empty: ORCH-066 — chapter_files 0건이어도 빈 final_report 생성 + warning 발의.
                   기본은 sys.exit(1)이나 context_bridge에는 실패 상태 알림(agent_messages.jsonl).
    """
    if force:
        print("⚠ deprecation: --force는 deprecated. --allow-approved 또는 --incremental 사용 권장.", file=sys.stderr)

    chapter_files, kind = _find_chapter_files(report_dir)
    if not chapter_files:
        # ORCH-066 SoR (P-066): 0건 시 context_bridge에 실패 정보 반영.
        # 기본은 sys.exit(1) 유지하되 agent_messages.jsonl warning 이벤트 발행.
        _draft_dir = os.path.join(report_dir, "03_chapter_drafts")
        print(f"⛔ 챕터 파일 없음: {_draft_dir}", file=sys.stderr)
        print(
            "   원인 후보: (1) 작성자 미실행, (2) revised_/draft_ 파일명 패턴 불일치, "
            "(3) 03_chapter_drafts/ 폴더 미생성",
            file=sys.stderr,
        )
        print(
            "   해결: 작성자에게 draft 산출 의뢰 → revised로 promote → "
            "merge_chapter_drafts.py 재실행. --allow-empty 옵션은 검증/CI용에만 사용.",
            file=sys.stderr,
        )
        # context_bridge에 실패 알림 (agent_messages.jsonl warning event)
        try:
            _here = os.path.dirname(os.path.abspath(__file__))
            if _here not in sys.path:
                sys.path.insert(0, _here)
            from append_agent_message import append_message as _append  # type: ignore
            _append(
                report_dir=report_dir,
                from_="통합기",
                to="오케스트레이터",
                kind="warning",
                subject="통합 시도 실패 - 챕터 파일 0건",
                refs={"chapter_dir": _draft_dir, "kind_attempted": kind or "<unknown>"},
                summary="merge_chapter_drafts.py: 챕터 파일 0건 발견. 작성자 산출 또는 파일명 패턴 확인 필요.",
                decision_basis="ORCH-066 SoR",
            )
        except Exception as _exc:  # noqa: BLE001 - 알림 실패는 치명적이지 않음
            print(f"   ⚠ agent_messages.jsonl warning 발행 실패: {_exc}", file=sys.stderr)

        if allow_empty:
            # 빈 final_report.json 생성 (CI/검증용)
            out = output_path or os.path.join(report_dir, "05_final", "final_report.json")
            os.makedirs(os.path.dirname(out), exist_ok=True)
            empty = {
                "_generated_by": "merge_chapter_drafts.py --allow-empty (ORCH-066)",
                "_generated_at": _now_iso() if "_now_iso" in globals() else "",
                "_warning": "챕터 파일 0건 - 빈 final_report",
                "title": "",
                "sections": [],
            }
            with open(out, "w", encoding="utf-8") as f:
                json.dump(empty, f, ensure_ascii=False, indent=2)
            print(f"⚠ ORCH-066: --allow-empty 빈 final_report 생성: {out}", file=sys.stderr)
            return out
        sys.exit(1)

    print(f"📂 챕터 파일 {len(chapter_files)}개 발견 ({kind})")
    chapters = []
    for path in chapter_files:
        data = _load_json(path)
        if not isinstance(data, dict):
            print(f"   ⚠ 잘못된 JSON 무시: {path}")
            continue
        chapters.append((path, data))
        st = data.get("user_review_status", "<없음>")
        print(f"   - ch{_chapter_num(path):02d}: {os.path.basename(path)} ({st})")

    _, approved_pairs = _validate_status(chapters, force, allow_approved=allow_approved,
                                          include_quality_round=include_quality_round)
    if approved_pairs:
        _promote_approved_chapters(approved_pairs, report_dir)
        # promote 후 파일이 갱신되었으므로 chapters를 다시 로드
        new_chapters = []
        for path, _ch in chapters:
            data = _load_json(path) or _ch
            new_chapters.append((path, data))
        chapters = new_chapters

    meta = _extract_top_meta(chapters)
    sections = _merge_sections(chapters)
    appendices = _merge_appendices(chapters)

    final = {
        "doc_type": meta["doc_type"],
        "title": meta["title"],
    }
    if meta["decision"] is not None:
        final["decision"] = meta["decision"]
    final["sections"] = sections
    if appendices:
        final["appendices"] = appendices

    # ORCH-004 incremental: 기존 final_report.json + 이번 챕터들만 덮어쓰기
    if incremental:
        prev_path = output_path or os.path.join(report_dir, "05_final", "final_report.json")
        prev_final = _load_json(prev_path) if os.path.exists(prev_path) else None
        if prev_final:
            changed_ids = {ch.get("chapter_id") for _, ch in chapters if ch.get("chapter_id")}
            final = _merge_incremental(final, prev_final, changed_ids)
            print(f"🔄 incremental: 변경 챕터 {len(changed_ids)}건 덮어쓰기")
        else:
            print("⚠ incremental 모드 지정되었으나 기존 final_report.json 없음 → 신규 머지")

    final["_merged_by"] = "merge_chapter_drafts.py"
    final["_merged_at"] = _now_iso()
    # ORCH-030 SoR: Windows backslash → forward slash 정규화 (cross-platform 일관성).
    final["_source_files"] = [
        os.path.relpath(p, report_dir).replace("\\", "/") for p, _ in chapters
    ]

    patch_path = os.path.join(report_dir, "04_reviews", "grapher_patch.json")
    patch = _load_json(patch_path)
    if patch:
        # ORCH-034 SoR: 매칭 실패 fail-fast 옵션 전달.
        # HWPX-119: dry-run 옵션 전달
        result = _apply_grapher_patch(final, patch, strict=grapher_strict, dry_run=grapher_dry_run)
        applied = result["applied"]
        missed = result["missed"]
        if grapher_dry_run:
            print(f"🎨 [dry-run] 그래퍼 patch 검증: {applied}건 매칭 가능 / {missed}건 매칭 실패 — 적용 안 함")
        else:
            print(f"🎨 그래퍼 patch merge: {applied}건 적용 / {missed}건 매칭 실패")
        final["_grapher_patch_applied_at"] = _now_iso()
        final["_grapher_patch_stats"] = {"applied": applied, "missed": missed}
    else:
        # ORCH-036 SoR: grapher_patch.json 미존재는 그래퍼 단계 미실행을 의미.
        # 차트가 final_report에 포함되지 않으므로 silent skip 금지.
        if not os.path.exists(patch_path):
            print(
                f"⚠ ORCH-036: grapher_patch.json 미존재 — 그래퍼 단계 미실행으로 가정. "
                f"차트가 final_report에 포함되지 않음 (plain table만 렌더링됨). "
                f"경로: {patch_path}",
                file=sys.stderr,
            )
            final["_grapher_patch_status"] = "missing"
        else:
            print(
                f"⚠ ORCH-036: grapher_patch.json 로드 실패 또는 빈 객체 — 그래퍼 단계 미적용. "
                f"경로: {patch_path}",
                file=sys.stderr,
            )
            final["_grapher_patch_status"] = "empty_or_invalid"

    out = output_path or os.path.join(report_dir, "05_final", "final_report.json")
    if not output_path and not incremental:
        out = _auto_suffix(out)

    if dry_run:
        print(f"\n🔍 dry-run — 출력 미리보기:")
        print(f"   doc_type: {final.get('doc_type')}")
        print(f"   title: {final.get('title')}")
        print(f"   sections: {len(final.get('sections', []))}개")
        print(f"   appendices: {len(final.get('appendices', []))}개")
        print(f"   chart_candidates: {len(final.get('chart_candidates', []))}개")
        print(f"   출력 예정 경로: {out}")
        return final

    _save_json(out, final)
    print(f"\n✅ 통합 완료: {out}")
    print(f"   sections: {len(final.get('sections', []))}개, appendices: {len(final.get('appendices', []))}개")
    return final


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report-dir", required=True, help="보고서별 작업 폴더")
    ap.add_argument("--output", help="출력 경로 (기본: <report-dir>/05_final/final_report.json)")
    ap.add_argument("--force", action="store_true",
                    help="[deprecated] user_review_status 검증 우회. --allow-approved 또는 --incremental 권장")
    ap.add_argument("--allow-approved", action="store_true",
                    help="approved 챕터를 ready_for_convert로 자동 promote 후 머지 (P-004)")
    ap.add_argument("--incremental", action="store_true",
                    help="기존 final_report.json 유지 + 변경 챕터만 덮어쓰기 (ORCH-004)")
    ap.add_argument("--include-quality-round", action="store_true",
                    help="auto_quality_round 챕터도 강제 머지 (ORCH-018 — 라운드 종료 전 컨버터 호출 예외 허용)")
    ap.add_argument("--grapher-strict", action="store_true",
                    help="ORCH-034: grapher_patch 매칭 실패 시 즉시 머지 중단 (기본은 warning만)")
    ap.add_argument("--grapher-dry-run", action="store_true",
                    help="HWPX-119: grapher_patch 적용 전 dry-run 검증만 — applied/missed 카운트만 stderr 출력하고 final_report에 적용 안 함")
    ap.add_argument("--require-chapter-id", action="store_true",
                    help="ORCH-046: chapter_id 누락 챕터가 있으면 머지 차단 (기본은 파일명에서 자동 부여 + warning)")
    ap.add_argument("--allow-empty", action="store_true",
                    help="ORCH-066: 챕터 파일 0건일 때 sys.exit(1) 대신 빈 final_report.json 생성 (CI/검증용. 항상 warning 발행)")
    ap.add_argument("--dry-run", action="store_true", help="저장 없이 미리보기만")
    args = ap.parse_args()

    # ORCH-046 SoR strict 모드: chapter_id 누락 사전 차단
    if args.require_chapter_id:
        drafts_dir = os.path.join(args.report_dir, "03_chapter_drafts")
        if os.path.isdir(drafts_dir):
            missing = []
            for fname in os.listdir(drafts_dir):
                if not fname.endswith(".json"):
                    continue
                if not (fname.startswith("draft_") or fname.startswith("revised_") or fname.startswith("approved_")):
                    continue
                fpath = os.path.join(drafts_dir, fname)
                data = _load_json(fpath)
                if isinstance(data, dict) and not data.get("chapter_id"):
                    missing.append(fname)
            if missing:
                print(f"⛔ ORCH-046: chapter_id 누락 챕터 {len(missing)}건 (--require-chapter-id 차단):",
                      file=sys.stderr)
                for f in missing:
                    print(f"   - {f}", file=sys.stderr)
                sys.exit(1)

    merge_drafts(
        args.report_dir,
        output_path=args.output,
        force=args.force,
        dry_run=args.dry_run,
        allow_approved=args.allow_approved,
        incremental=args.incremental,
        include_quality_round=args.include_quality_round,
        grapher_strict=args.grapher_strict,
        allow_empty=args.allow_empty,
        grapher_dry_run=args.grapher_dry_run,
    )


if __name__ == "__main__":
    main()
