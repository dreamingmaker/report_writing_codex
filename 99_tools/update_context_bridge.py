#!/usr/bin/env python3
"""update_context_bridge.py — context_bridge.{json,md} 자동 재구성기 (v12+).

본 헬퍼는 **derivative**임. 다음 자산들을 읽어 통합 view를 생성:

  - `02_agent_notes/agent_messages.jsonl` (시계열 이벤트)
  - `02_agent_notes/analyst_ssot_candidates.json` (SSOT 후보)
  - `02_agent_notes/ssot_schema.json` (SSOT 스키마, 있을 때)
  - `02_agent_notes/planner_research_requests.json` (리서치 진행)
  - `02_agent_notes/planner_outline.json` (목차)
  - `01_requirements/requirements_decisions.md` (사용자 결정 - 라인 단위 추출)
  - `03_chapter_drafts/draft_chXX_*.json` (챕터별 user_review_status)
  - `03_chapter_drafts/revised_chXX_*.json` (수정자 정제본)
  - `04_reviews/factcheck_corrections.json` (팩트체크 결과)
  - `04_reviews/reviewer_findings.json` (리뷰 결과)

산출물:
  - `02_agent_notes/context_bridge.json` (기계 처리용)
  - `02_agent_notes/context_bridge.md` (사람 검토용)

본 헬퍼는 새 사실을 만들지 않으며, 기존 자산이 stale하면 brief도 그만큼만 정확함.
오케스트레이터가 단계 전환 시 또는 다른 헬퍼(dispatcher 등)가 산출물 갱신 후 호출.

사용:
    python update_context_bridge.py --report-dir "<보고서폴더>"
    python update_context_bridge.py --report-dir "<보고서폴더>" --json-only
"""
from __future__ import annotations

import argparse
import datetime as _dt
import glob
import json
import os
import re
import sys
import tempfile
from collections import defaultdict

# ORCH-051 SoR (P-051): cp949 PowerShell 환경에서도 이모지/한글 출력이 깨지지 않도록
# stdout/stderr UTF-8 + errors=replace 강제. Python 3.7+ reconfigure 사용.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        pass


def _now_iso():
    return _dt.datetime.now(_dt.timezone.utc).astimezone().isoformat(timespec="seconds")


# ─── ORCH-058 SoR (P-058): 대소문자 확장자 모두 매칭 ───
# Windows는 파일시스템 단계에서 case-insensitive지만 POSIX는 .json/.JSON 구분.
# glob 호출부 모두에서 대소문자 무시 매칭 보장 (.JSON/.Json/.JSon 등 변형 포함).
def _glob_case_insensitive(pattern):
    """확장자 대소문자 무시 glob.

    Windows: 기본 glob이 case-insensitive — 그대로 호출.
    POSIX(Linux/Mac): 확장자 .json → .JSON 변형도 시도, 결과 union.
    """
    results = glob.glob(pattern)
    if sys.platform == "win32":
        return results
    # POSIX: 확장자 대문자 변형도 시도
    if pattern.endswith(".json"):
        upper = glob.glob(pattern[:-5] + ".JSON")
        results = list(set(results + upper))
    elif pattern.endswith(".pptx"):
        upper = glob.glob(pattern[:-5] + ".PPTX")
        results = list(set(results + upper))
    elif pattern.endswith(".png"):
        upper = glob.glob(pattern[:-4] + ".PNG")
        results = list(set(results + upper))
    return results


# ─── SHARED-012: deadline_phase 정규화 + enum 매트릭스 ───
# 변형 표기(공백/대소문자/영문 코드)로도 차단 우회 방지.
_DEADLINE_PHASES = {
    "before_writing": ["본문 작성 전", "본문작성전", "본문 작성전", "본문작성 전", "before_writing", "before-writing"],
    "before_review": ["검토 전", "검토전", "before_review", "before-review"],
    "before_convert": ["변환 전", "변환전", "before_convert", "before-convert"],
}


def _normalize_deadline_phase(s):
    """공백/대소문자 제거 + 표준 표기 변환. 매칭 실패 시 원본 lower-stripped 반환."""
    if not s:
        return ""
    norm = re.sub(r"\s+", "", str(s)).lower()
    for canonical, variants in _DEADLINE_PHASES.items():
        for v in variants:
            if re.sub(r"\s+", "", v).lower() == norm:
                return canonical
    return norm


def _load_json(path, default=None):
    """ORCH-035 SoR: 실패는 stderr warning 후 default 반환 (silent skip 금지)."""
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


def _read_jsonl(path):
    if not os.path.exists(path):
        return []
    out = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def _read_text(path):
    if not os.path.exists(path):
        return ""
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


# ─── 도메인 추출 ─────────────────────────────────────────────────

def _summarize_ssot(report_dir):
    """SHARED-021 + P-025: load_ssot 헬퍼 사용 — ssot_merged.json 우선, fallback 합치기."""
    try:
        # 상대경로 import (같은 99_tools 폴더)
        import sys as _sys
        _here = os.path.dirname(os.path.abspath(__file__))
        if _here not in _sys.path:
            _sys.path.insert(0, _here)
        from load_ssot import summarize_ssot  # type: ignore
        return summarize_ssot(report_dir)
    except ImportError:
        # 최후 fallback (load_ssot 미배치 환경) — legacy 동작
        cand = _load_json(os.path.join(report_dir, "02_agent_notes", "analyst_ssot_candidates.json"), {})
        items = cand.get("ssot_candidates", [])
        by_conf = defaultdict(int)
        conflict = 0
        for it in items:
            by_conf[it.get("confidence", "unknown")] += 1
            if it.get("conflicting_values"):
                conflict += 1
        return {
            "total_candidates": len(items),
            "by_confidence": dict(by_conf),
            "conflicting_values": conflict,
            "source": "legacy",
        }


def _summarize_research(report_dir):
    req = _load_json(os.path.join(report_dir, "02_agent_notes", "planner_research_requests.json"), {})
    requests = req.get("research_requests", [])
    by_status = defaultdict(int)
    blocking = []
    for r in requests:
        by_status[r.get("status", "pending")] += 1
        # SHARED-012: 정규화 비교(변형 표기 허용)
        if _normalize_deadline_phase(r.get("deadline_phase")) == "before_writing" and r.get("status") not in ("completed", "skipped_by_user"):
            blocking.append({
                "request_id": r.get("request_id"),
                "ssot_key": r.get("ssot_key"),
                "category": r.get("category"),
                "subject": r.get("subject"),
                "status": r.get("status"),
            })
    return {
        "total_requests": len(requests),
        "by_status": dict(by_status),
        "blocking_writer": blocking,
    }


# SHARED-023 + ORCH-021: chapter 파일명 패턴 (관대한 변형 지원 + _v2/_v3 캡쳐)
# 매칭: draft_ch01.json / revised_chapter02_intro.json / approved_챕터03_요약.json
# kind: draft|revised|approved (P-004와 일치)
# 숫자부: 1~3자리, prefix는 ch|chapter|챕터 (대소문자 무관)
# ORCH-021: _v2/_v3 suffix는 별도 그룹으로 캡쳐 후 heading 표기에서 제거 (brief 노출 차단).
CHAPTER_FILE_RE = re.compile(
    r"(draft|revised|approved)_(?:ch|chapter|챕터)(\d{1,3})(?:_(.+?))?(_v\d+)?\.json$",
    re.IGNORECASE,
)


def _summarize_chapters(report_dir):
    """SHARED-023 + SHARED-046: chapter status 추출.

    파일명 패턴: `(draft|revised|approved)_(ch|chapter|챕터)NNN(_heading)?.json`
    매칭 실패 시 silent skip이 아니라 stderr warning + skip(누락 추적 가능).
    JSON 내부에 `chapter_id` 필드가 있으면 우선 사용(파일명 규칙 외 fallback).

    SHARED-046: revised 무조건 우선의 stale 위험을 방지하기 위해 mtime 기반 latest 선택.
    우선순위(높을수록 우선): approved > (revised vs draft 중 mtime 최신).
    brief에 `status_source` 필드로 어느 파일에서 status를 채택했는지 표시.
    """
    draft_dir = os.path.join(report_dir, "03_chapter_drafts")
    if not os.path.isdir(draft_dir):
        return []
    rows = {}
    file_mtimes = {}  # (chap_id, kind) → mtime
    for path in _glob_case_insensitive(os.path.join(draft_dir, "*.json")):
        name = os.path.basename(path)
        m = CHAPTER_FILE_RE.match(name)
        if not m:
            # SHARED-023: silent 누락 방지 — 파일명 비표준 경고
            print(f"⚠ 챕터 파일 패턴 미매칭(skip): {name}", file=sys.stderr)
            continue
        kind = m.group(1).lower()
        num = m.group(2)
        heading = (m.group(3) or "")
        # ORCH-021: _v2/_v3 suffix가 heading 그룹에 들어간 경우(예: heading 없이 ch04_v2.json)
        # 또는 별도 group(4)로 캡쳐된 경우 모두 brief 표기에서 제거.
        heading = re.sub(r"_v\d+$", "", heading, flags=re.IGNORECASE)
        # 정규화: ch01 형식으로 zero-pad
        chap_id_from_name = f"ch{int(num):02d}"
        data = _load_json(path, {})
        # JSON 내부 chapter_id 필드가 있으면 우선 (P-024 권장)
        chap_id = (data.get("chapter_id") or chap_id_from_name).strip()
        # ORCH-022 (P-009/P-020 SoR): user_review_status가 단일 SoR.
        # chapter_status는 alias로 명시되지 않으므로 fallback에서 제거.
        status = data.get("user_review_status") or "unknown"
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            mtime = 0
        # ORCH-021: 동일 chap_id + 동일 kind에 _v2/_v3 공존 시 최신 mtime 선택
        existing = rows.get(chap_id, {}).get(kind) if chap_id in rows else None
        if existing and existing.get("mtime", 0) >= mtime:
            # 더 최신본이 이미 등록됨 → skip
            continue
        file_mtimes[(chap_id, kind)] = mtime
        row = rows.setdefault(chap_id, {
            "chapter_id": chap_id,
            "heading": heading.replace("_", " "),
            "draft": None,
            "revised": None,
            "approved": None,
            "status": "unknown",
            "status_source": "unknown",
        })
        # heading 갱신 (최신 파일의 heading이 유효하면 채택)
        if heading and not row.get("heading"):
            row["heading"] = heading.replace("_", " ")
        row[kind] = {"path": os.path.relpath(path, report_dir).replace("\\", "/"), "status": status, "mtime": mtime}

    # SHARED-046: row 단위 status 결정 — approved > mtime-latest(revised vs draft)
    for chap_id, row in rows.items():
        if row.get("approved"):
            row["status"] = row["approved"]["status"]
            row["status_source"] = "approved"
            continue
        revised = row.get("revised")
        draft = row.get("draft")
        if revised and draft:
            rm = revised.get("mtime", 0)
            dm = draft.get("mtime", 0)
            if rm >= dm:
                row["status"] = revised["status"]
                row["status_source"] = "revised"
            else:
                row["status"] = draft["status"]
                row["status_source"] = "draft (stale revised detected)"
        elif revised:
            row["status"] = revised["status"]
            row["status_source"] = "revised"
        elif draft:
            row["status"] = draft["status"]
            row["status_source"] = "draft"
    return [rows[k] for k in sorted(rows)]


def _summarize_factcheck(report_dir):
    """SHARED-022 + ORCH-041: factcheck_blocking_unresolved 음수 방지 + summary 스키마 표준화.

    기존 산식 `fc_by_severity.get("blocking", 0) - fc_summary.get("applied", 0)`은
    `applied`가 전체 severity 합이면 음수가 됨. 본 헬퍼는:
      1) corrections[]에서 severity별 미해결(status != applied) 카운트 직접 집계,
      2) ORCH-041 SoR: summary 표준 스키마 우선 사용 (팩트체커 Agent.md §6 표준):
         {"total": N, "by_severity": {...}, "applied_by_severity": {...}, "rejected": M}
      3) summary.by_severity 누락 시 corrections[]에서 직접 집계 fallback,
      4) max(0, ...)로 음수 차단.
    """
    fc = _load_json(os.path.join(report_dir, "04_reviews", "factcheck_corrections.json"), {})
    rv = _load_json(os.path.join(report_dir, "04_reviews", "reviewer_findings.json"), {})
    fc_summary = fc.get("summary") or {}
    fc_by_severity = defaultdict(int)
    # severity × status 직접 집계 (가장 신뢰 가능)
    blocking_applied_actual = 0
    blocking_total_actual = 0
    for c in fc.get("corrections", []):
        sev = c.get("severity", "info")
        st = c.get("status", "pending")
        fc_by_severity[sev] += 1
        if sev == "blocking":
            blocking_total_actual += 1
            if st == "applied":
                blocking_applied_actual += 1
    # ORCH-041 SoR: summary.by_severity 표준 스키마 우선 → fallback으로 직접 집계
    summary_by_sev = fc_summary.get("by_severity") or {}
    if summary_by_sev:
        # 표준 스키마 우선 사용
        merged_by_sev = dict(summary_by_sev)
        for sev, n in fc_by_severity.items():
            merged_by_sev.setdefault(sev, n)
        fc_by_severity_out = merged_by_sev
    else:
        fc_by_severity_out = dict(fc_by_severity)
    # summary.applied_by_severity 우선 사용 (팩트체커가 명시 작성 시)
    applied_by_sev = fc_summary.get("applied_by_severity") or {}
    blocking_applied = applied_by_sev.get("blocking", blocking_applied_actual)
    blocking_total = fc_by_severity_out.get("blocking", blocking_total_actual)
    unresolved = max(0, blocking_total - blocking_applied)
    rv_count = len(rv.get("findings") or rv.get("issues") or [])
    # ORCH-041 SoR: total은 summary.total 우선 → by_severity 합 fallback → corrections 직접 집계
    total = fc_summary.get("total")
    if total is None:
        total = sum(fc_by_severity_out.values()) if fc_by_severity_out else sum(fc_by_severity.values())
    return {
        "factcheck_total": total,
        "factcheck_by_severity": fc_by_severity_out,
        "reviewer_findings_total": rv_count,
        "factcheck_blocking_unresolved": unresolved,
    }


def _summarize_final_report(report_dir):
    """ORCH-024 (P-027): 05_final/final_report.json 생성 여부·메타 노출.

    final_report.json은 컨버터 입력 단일 파일. brief에 생성 시점·크기·챕터 수를 표시하여
    오케스트레이터/사용자가 변환 단계 진입 가능 여부를 즉시 확인할 수 있도록 한다.
    """
    path = os.path.join(report_dir, "05_final", "final_report.json")
    if not os.path.exists(path):
        return {"exists": False}
    try:
        stat = os.stat(path)
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        return {"exists": True, "error": str(exc)}
    return {
        "exists": True,
        "generated_at": _dt.datetime.fromtimestamp(stat.st_mtime).astimezone().isoformat(timespec="seconds"),
        "size_bytes": stat.st_size,
        "chapter_count": len(data.get("sections") or []),
        "appendix_count": len(data.get("appendices") or []),
        "chart_candidates_count": len(data.get("chart_candidates") or []),
        "doc_type": data.get("doc_type"),
        "title": data.get("title"),
        "merged_by": data.get("_merged_by"),
        "merged_at": data.get("_merged_at"),
    }


def _summarize_external_sources(report_dir):
    """ORCH-050 (P-027): 00_sources/_external/ 디렉터리 점검 — 리서처 외부 자료 진행 표시.

    오케스트레이터가 brief만 보고도 외부 자료가 수집됐는지 즉시 확인할 수 있도록 한다.
    """
    ext_dir = os.path.join(report_dir, "00_sources", "_external")
    if not os.path.isdir(ext_dir):
        return {"exists": False, "count": 0, "recent_files": []}
    try:
        files = [f for f in os.listdir(ext_dir) if os.path.isfile(os.path.join(ext_dir, f))]
    except OSError as exc:
        return {"exists": True, "error": str(exc), "count": 0, "recent_files": []}
    return {
        "exists": True,
        "count": len(files),
        "recent_files": sorted(files)[:5],
    }


def _summarize_chart_state(report_dir):
    """ORCH-009 SoR (P-027 derivative): 차트 후보 → 결정 → 산출물 진행 추적.

    입력:
      - 04_reviews/grapher_patch.json#chart_candidates[].chart_decision
      - 05_final/charts/*.{pptx,png,json}

    반환: {total_candidates, approved, skipped, deferred, pending, ppt_generated, png_generated, json_generated}
    """
    result = {
        "total_candidates": 0,
        "approved": 0,
        "skipped": 0,
        "deferred": 0,
        "pending": 0,
        "ppt_generated": 0,
        "png_generated": 0,
        "json_generated": 0,
    }
    patch_path = os.path.join(report_dir, "04_reviews", "grapher_patch.json")
    patch = _load_json(patch_path, None)
    if isinstance(patch, dict):
        cands = patch.get("chart_candidates") or []
        for c in cands:
            result["total_candidates"] += 1
            decision = (c.get("chart_decision") or "").strip().lower()
            if decision == "approve":
                result["approved"] += 1
            elif decision == "skip":
                result["skipped"] += 1
            elif decision == "defer":
                result["deferred"] += 1
            else:
                result["pending"] += 1
    charts_dir = os.path.join(report_dir, "05_final", "charts")
    if os.path.isdir(charts_dir):
        # ORCH-058: 대소문자 무시 확장자 매칭
        result["ppt_generated"] = len(_glob_case_insensitive(os.path.join(charts_dir, "*.pptx")))
        result["png_generated"] = len(_glob_case_insensitive(os.path.join(charts_dir, "*.png")))
        result["json_generated"] = len(_glob_case_insensitive(os.path.join(charts_dir, "*.json")))
    return result


def _load_research_consent(report_dir):
    """ORCH-010/019 SoR: research_consent.json 로드 (없으면 None).

    consent_status="denied"이면 외부 수집 거부 모드 — _infer_phase_and_next가
    last_event 모호 분기를 우회하여 작성자/컨버터를 정확히 지목.
    """
    return _load_json(os.path.join(report_dir, "02_agent_notes", "research_consent.json"), None)


def _extract_decisions_from_md(text):
    """requirements_decisions.md에서 라인 단위 결정 추출 (SCHEMA-018 + SHARED-045).

    지원 형식 (둘 다 매칭):
      - bullet: "- <topic>: <decision>" 또는 "* <topic>: <decision>"
      - 표 행:  "| <topic> | <decision> |" (헤더 행 / 구분선 행은 자동 제외)

    SHARED-045 — 첫 콜론 split (greedy decision 매칭):
      - decision 부분이 콜론을 포함해도 끝까지 캡쳐.
      - 예) "- 결정: 보고서 제목: 난임지원" → topic="결정", decision="보고서 제목: 난임지원"
      - 첫 콜론을 topic/decision 경계로, 그 이후는 decision의 일부.

    헤더 행 검출: cells가 모두 'topic', 'decision', '주제', '결정', '항목', '내용' 등의 메타 키워드
    구분선 행 검출: cells가 모두 `-`, `:`, 공백으로만 구성 (예: `|---|---|`)
    완벽한 파싱 대신 best-effort.
    """
    decisions = []
    # SHARED-045 + SHARED-054: decision 부분은 끝까지 greedy 매칭 (multi-colon 안전).
    # 첫 콜론(`:` 또는 `：`) + 공백 1개 이상이 split 기준.
    # 마커: -, *, +, --, ++, ---, +++ 등 1~3개 허용 (SHARED-054).
    bullet_re = re.compile(r"^\s*[-*+]{1,3}\s+(.+?)\s*[:：]\s+(.+)$")
    # 표 행: 최소 2개 셀 캡쳐. 셀 사이 빈 셀 허용.
    table_re = re.compile(r"^\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|")
    _META_HEADERS = {"topic", "decision", "주제", "결정", "항목", "내용", "id", "카테고리", "관련 결함"}
    _SEPARATOR_RE = re.compile(r"^\s*[-:\s]+\s*$")

    for line in text.splitlines():
        # 1) bullet 시도
        m = bullet_re.match(line)
        if m:
            topic = m.group(1).strip()
            decision = m.group(2).strip()
            # 길이 검증 (topic은 콜론 포함 가능성 낮으므로 짧게 유지)
            if topic and decision and len(topic) < 60 and len(decision) < 200:
                decisions.append({"topic": topic, "decision": decision})
                continue
        # 2) 표 행 시도
        m = table_re.match(line)
        if m:
            topic = m.group(1).strip()
            decision = m.group(2).strip()
            # 헤더 행 제외
            if topic.lower() in _META_HEADERS or decision.lower() in _META_HEADERS:
                continue
            # 구분선 행 제외
            if _SEPARATOR_RE.match(topic) or _SEPARATOR_RE.match(decision):
                continue
            # 빈 셀 제외
            if not topic or not decision:
                continue
            # 길이 검증 (bullet과 동일)
            if len(topic) < 60 and len(decision) < 200:
                decisions.append({"topic": topic, "decision": decision})
    return decisions


def _summarize_decisions(report_dir):
    text = _read_text(os.path.join(report_dir, "01_requirements", "requirements_decisions.md"))
    return _extract_decisions_from_md(text)


def _last_event_actor(events):
    if not events:
        return None, None
    last = events[-1]
    return last.get("from"), last.get("kind")


# SHARED-024 + SHARED-053: phase 우선순위 + chapter_status enum SoR
# (context_bridge_skill.md §2.0 / §2.1과 동기화)
# 챕터 상태 우선순위 (높을수록 먼저 발견): auto_quality_round > ready_for_convert
#   > reviewed > revised > pending_user_review > revision_requested > needs_more_info > draft
_CHAPTER_STATUS_PRIORITY = [
    "auto_quality_round",
    "ready_for_convert",
    "reviewed",
    "revised",
    "pending_user_review",
    "revision_requested",
    "needs_more_info",
    "draft",
    "approved",
]

# SHARED-053: 표준 enum 10종 (위 9개 + "unknown")
_VALID_CHAPTER_STATUSES = frozenset(_CHAPTER_STATUS_PRIORITY) | {"unknown"}


def _warn_invalid_chapter_statuses(chapters):
    """SHARED-053: _summarize_chapters 결과의 status가 표준 enum에 없으면 stderr warning.

    호출 측이 grid 결과 직후 invoke. 누락된 값은 추적용으로만 출력하며 동작은 지속.
    """
    seen = set()
    for row in chapters or []:
        st = row.get("status")
        if not st or st in _VALID_CHAPTER_STATUSES:
            continue
        if st in seen:
            continue
        seen.add(st)
        print(
            f"⚠ chapter_status enum 위반: {st!r} (chapter_id={row.get('chapter_id')!r}). "
            "context_bridge_skill.md §2.0 SoR 참조.",
            file=sys.stderr,
        )


def _infer_phase_and_next(events, chapters, research, consent=None):
    """SHARED-024 + ORCH-010 SoR: phase / next_actors 추론.

    반환: (phase: str, next_actors: list[str])  ※ SHARED-041 변경 (단수 → 배열).

    우선순위:
      1순위 외부 수집 거부 (consent=denied) — 차단(blocker)을 우회하여 작성자/컨버터 지목
      2순위 차단(blocker) 존재
      3순위 챕터 상태 (위 _CHAPTER_STATUS_PRIORITY 순)
        - 혼재 상태 룰: ready_for_convert + reviewed 혼재 → "검토 완료, 일부 변환 가능"
      4순위 최신 이벤트 actor (fallback)
    """
    # 0) ORCH-010: 외부 수집 거부 모드 — 차단 자체가 의미 없음(이미 skipped_by_user)
    consent_denied = bool(consent) and consent.get("consent_status") == "denied"
    if consent_denied:
        # 챕터 상태가 있으면 챕터 우선, 없으면 작성자 단계로 진입
        if chapters:
            statuses = [c.get("status") for c in chapters]
            status_set = set(statuses)
            if statuses and all(s == "ready_for_convert" for s in statuses):
                return ("외부 수집 거부 모드 — 변환 단계", ["컨버터"])
            if "ready_for_convert" in status_set and "reviewed" in status_set:
                return ("외부 수집 거부 모드 — 검토 완료, 일부 변환 가능 (혼재)", ["컨버터", "오케스트레이터"])
            if "pending_user_review" in status_set:
                return ("외부 수집 거부 모드 — 챕터 사용자 검수 대기", ["사용자"])
            if "draft" in status_set:
                return ("외부 수집 거부 모드 — 초안 작성 단계", ["작성자"])
        # 챕터가 없으면 작성자가 다음 작업자
        return ("외부 수집 거부 모드 — 본문 작성 단계", ["작성자"])
    # 1) 차단(blocker) 존재 시
    if research.get("blocking_writer"):
        return ("리서치 사전 수집 (차단 항목 미해결)", ["리서처"])
    # 2) 챕터 상태 기반
    if chapters:
        statuses = [c.get("status") for c in chapters]
        status_set = set(statuses)
        # 2.1) auto_quality_round (최우선)
        if "auto_quality_round" in status_set:
            return ("체커 자동 품질 라운드", ["작성자", "오케스트레이터"])
        # 2.2) 모두 ready_for_convert → 변환 단계
        if statuses and all(s == "ready_for_convert" for s in statuses):
            return ("HWPX 변환 단계", ["컨버터"])
        # 2.3) 혼재(ready_for_convert + reviewed) — SHARED-024 명시 룰
        if "ready_for_convert" in status_set and "reviewed" in status_set:
            return ("검토 완료, 일부 변환 가능 (혼재)", ["컨버터", "오케스트레이터"])
        # 2.4) 모두 reviewed → 변환 대기
        if statuses and all(s == "reviewed" for s in statuses):
            return ("검토·팩트체크 완료, 변환 대기", ["오케스트레이터"])
        # 2.5) 사용자 검수 대기
        if "pending_user_review" in status_set:
            return ("챕터 사용자 검수 대기", ["사용자"])
        # 2.6) revision_requested
        if "revision_requested" in status_set:
            return ("작성자 재작성 단계", ["작성자"])
        # 2.7) needs_more_info
        if "needs_more_info" in status_set:
            return ("작성자 추가 정보 필요 → 사용자 질의", ["오케스트레이터", "사용자"])
        # 2.8) revised/reviewed 혼재 → 검수 단계
        if "revised" in status_set or "reviewed" in status_set:
            return ("문체 정제 / 검수 단계", ["수정자", "리뷰어"])
        # 2.9) draft
        if "draft" in status_set:
            return ("초안 작성 단계", ["작성자"])
    # 3) 이벤트 기반 fallback
    actor, kind = _last_event_actor(events)
    if actor:
        return (f"진행 중 (직전 이벤트: {actor}/{kind})", [actor])
    return ("초기 단계", ["오케스트레이터"])


# ─── SHARED-031: outline nested heading 평탄화 ───

def _flatten_outline(sections, depth=0, max_depth=3):
    """nested heading을 평탄 리스트로. depth만큼 들여쓰기 prefix 적용.

    입력:
      sections: list of {heading, subsections|sections, ...}
    출력:
      list[str] — 들여쓰기가 포함된 heading 문자열 (max_depth까지 재귀)
    """
    out = []
    for s in (sections or []):
        heading = (s.get("heading") if isinstance(s, dict) else None) or ""
        prefix = ("  " * depth) + ("• " if depth > 0 else "")
        out.append(prefix + heading)
        if depth < max_depth and isinstance(s, dict):
            sub = s.get("subsections") or s.get("sections") or []
            if sub:
                out.extend(_flatten_outline(sub, depth + 1, max_depth))
    return out


# ─── brief 빌드 ─────────────────────────────────────────────────

def build_bridge(report_dir):
    events = _read_jsonl(os.path.join(report_dir, "02_agent_notes", "agent_messages.jsonl"))
    chapters = _summarize_chapters(report_dir)
    _warn_invalid_chapter_statuses(chapters)  # SHARED-053: enum 위반 stderr 경고
    research = _summarize_research(report_dir)
    ssot = _summarize_ssot(report_dir)
    factcheck = _summarize_factcheck(report_dir)
    decisions = _summarize_decisions(report_dir)
    outline = _load_json(os.path.join(report_dir, "02_agent_notes", "planner_outline.json"), {})
    # ORCH-009: 차트 진행 derivative
    chart_state = _summarize_chart_state(report_dir)
    # ORCH-024: final_report 진행
    final_report_state = _summarize_final_report(report_dir)
    # ORCH-050: 외부 자료 진행
    external_sources_state = _summarize_external_sources(report_dir)
    # ORCH-010: 외부 수집 거부 모드 감지 → phase 분기
    consent = _load_research_consent(report_dir)

    phase, next_actors = _infer_phase_and_next(events, chapters, research, consent=consent)
    # SHARED-041: backward-compat — next_actor 단수 키도 유지 (next_actors[0])
    next_actor_legacy = next_actors[0] if next_actors else "오케스트레이터"

    blockers = []
    # ORCH-010: consent=denied이면 research_request 차단은 의미 없으므로 제외
    consent_denied = bool(consent) and consent.get("consent_status") == "denied"
    if not consent_denied:
        for b in research.get("blocking_writer", []):
            blockers.append({"kind": "research_request", **b, "owner": "리서처"})
    if factcheck.get("factcheck_blocking_unresolved", 0) > 0:
        blockers.append({
            "kind": "factcheck_blocking",
            "count": factcheck["factcheck_blocking_unresolved"],
            "owner": "작성자",
        })

    bridge = {
        "version": "1.2",  # ORCH-008/009/010: chart_state + consent + ssot_source
        "last_updated_at": _now_iso(),
        "last_updater": "update_context_bridge.py",
        "current_phase": phase,
        "next_actors": next_actors,                # SHARED-041 신규 (배열)
        "next_actor": next_actor_legacy,           # SHARED-041 backward-compat (단수)
        "event_count": len(events),
        "last_event": events[-1] if events else None,
        "chapter_status_grid": chapters,
        "outline_title": outline.get("title"),
        # SHARED-031: nested heading 평탄화 + 1단 리스트 둘 다 출력
        "outline_sections": [s.get("heading") for s in (outline.get("sections") or [])],
        "outline_tree": _flatten_outline(outline.get("sections") or []),
        "decisions_ledger": decisions,
        "blockers": blockers,
        "ssot_summary": ssot,
        "research_progress": research,
        "factcheck_summary": factcheck,
        # ORCH-009 SoR: 차트 후보→결정→산출물 진행
        "chart_state": chart_state,
        # ORCH-010 SoR: 외부 수집 동의 상태 (denied 시 작성자/컨버터로 직진)
        "research_consent": consent or {"consent_status": "unspecified"},
        # ORCH-024 SoR: final_report.json 생성 진행
        "final_report_state": final_report_state,
        # ORCH-050 SoR: 외부 자료 진행 (00_sources/_external/)
        "external_sources_state": external_sources_state,
    }
    return bridge


def _normalized_report_name(report_dir):
    """ORCH-031 SoR: trailing separator를 trim해 basename이 빈 문자열이 되는 것을 방지."""
    abs_path = os.path.abspath(report_dir).rstrip(os.sep).rstrip("/")
    name = os.path.basename(abs_path)
    return name or abs_path  # 루트 등 예외 케이스에는 전체 경로 노출


def render_bridge_md(bridge, report_dir):
    """JSON → 사람용 Markdown 직렬화."""
    lines = []
    # ORCH-031 SoR: trailing slash/backslash 안전 처리.
    lines.append(f"# Context Bridge — `{_normalized_report_name(report_dir)}`")
    lines.append(f"")
    lines.append(f"_Last updated: **{bridge['last_updated_at']}** by `{bridge['last_updater']}`_")
    lines.append("")
    lines.append(f"## 현재 단계 → `{bridge['current_phase']}`")
    # SHARED-041: next_actors 배열 우선, fallback single
    actors = bridge.get("next_actors") or [bridge.get("next_actor") or "오케스트레이터"]
    actors_str = ", ".join(actors)
    lines.append(f"**다음 작업자**: `{actors_str}`  ·  통신 로그 이벤트 누적 **{bridge['event_count']}건**")
    if bridge.get("last_event"):
        le = bridge["last_event"]
        lines.append(f"직전 이벤트: `{le.get('from')} → {le.get('to')}` [{le.get('kind')}] {le.get('subject', '')}")
    lines.append("")

    blockers = bridge.get("blockers") or []
    if blockers:
        lines.append("## ⛔ 미해결 차단 (Blockers)")
        for b in blockers:
            kind = b.get("kind")
            if kind == "research_request":
                lines.append(f"- [{b.get('request_id')}] research:{b.get('category')} — {b.get('subject')} (status: {b.get('status')}, owner: {b.get('owner')})")
            elif kind == "factcheck_blocking":
                lines.append(f"- factcheck blocking {b.get('count')}건 미반영 (owner: {b.get('owner')})")
            else:
                lines.append(f"- {b}")
    else:
        lines.append("## ✅ 차단 항목 없음")
    lines.append("")

    grid = bridge.get("chapter_status_grid") or []
    if grid:
        lines.append("## 챕터 진행 상태")
        lines.append("| chapter_id | heading | status | draft | revised |")
        lines.append("|---|---|---|---|---|")
        for c in grid:
            draft = "○" if c.get("draft") else "·"
            revised = "○" if c.get("revised") else "·"
            lines.append(f"| {c.get('chapter_id')} | {c.get('heading') or '(미정)'} | {c.get('status')} | {draft} | {revised} |")
        lines.append("")

    # SHARED-031: outline_tree(들여쓰기) 우선, fallback outline_sections(1단)
    outline_tree = bridge.get("outline_tree") or []
    outline_sections = bridge.get("outline_sections") or []
    if outline_tree:
        lines.append("## 목차 (플래너 확정 — 중첩 포함)")
        for s in outline_tree:
            lines.append(f"- {s}")
        lines.append("")
    elif outline_sections:
        lines.append("## 목차 (플래너 확정)")
        for s in outline_sections:
            lines.append(f"- {s}")
        lines.append("")

    rp = bridge.get("research_progress") or {}
    if rp.get("total_requests"):
        lines.append(f"## 리서치 진행: {rp.get('total_requests', 0)}건")
        for status, n in (rp.get("by_status") or {}).items():
            lines.append(f"- `{status}`: {n}건")
        lines.append("")

    ssot = bridge.get("ssot_summary") or {}
    if ssot.get("total_candidates"):
        # ORCH-008: source 표시 (merged | fallback | empty) + needs_user_confirmation 카운트
        src = ssot.get("ssot_source") or ssot.get("source") or "unknown"
        uc = ssot.get("needs_user_confirmation", 0)
        lines.append(
            f"## SSOT 후보: {ssot['total_candidates']}건 "
            f"(충돌 {ssot.get('conflicting_values', 0)}건 / 사용자확정대기 {uc}건 / source: `{src}`)"
        )
        for conf, n in (ssot.get("by_confidence") or {}).items():
            lines.append(f"- `{conf}`: {n}건")
        lines.append("")

    # ORCH-009: 차트 진행
    cs = bridge.get("chart_state") or {}
    if cs.get("total_candidates") or cs.get("ppt_generated"):
        lines.append(
            f"## 차트 진행: 후보 {cs.get('total_candidates', 0)}건 "
            f"(approve {cs.get('approved', 0)} / skip {cs.get('skipped', 0)} / defer {cs.get('deferred', 0)} / pending {cs.get('pending', 0)})"
        )
        lines.append(
            f"- 산출물: `.pptx` {cs.get('ppt_generated', 0)}개 / `.png` {cs.get('png_generated', 0)}개 / `.json` {cs.get('json_generated', 0)}개"
        )
        lines.append("")

    # ORCH-010: 외부 수집 동의
    rc = bridge.get("research_consent") or {}
    rc_status = rc.get("consent_status")
    if rc_status == "denied":
        lines.append(
            f"## 외부 수집 동의 상태: `denied` ({rc.get('denied_at') or '-'})"
        )
        lines.append(f"- 거부 사유: {rc.get('rationale') or '(미기재)'}")
        lines.append("")

    # ORCH-024: final_report 진행
    fr = bridge.get("final_report_state") or {}
    if fr.get("exists"):
        lines.append(
            f"## final_report.json 생성됨: 챕터 {fr.get('chapter_count', 0)}개 "
            f"/ 부록 {fr.get('appendix_count', 0)}개 / 차트후보 {fr.get('chart_candidates_count', 0)}개"
        )
        lines.append(f"- 생성 시점: {fr.get('generated_at') or fr.get('merged_at') or '-'}")
        lines.append(f"- 크기: {fr.get('size_bytes', 0):,} bytes, 제목: `{fr.get('title') or '-'}`")
        lines.append("")
    else:
        lines.append("## final_report.json 미생성 — `merge_chapter_drafts.py` 호출 필요")
        lines.append("")

    # ORCH-050: 외부 자료 진행
    es = bridge.get("external_sources_state") or {}
    if es.get("exists"):
        lines.append(f"## 외부 자료 수집: `00_sources/_external/` 파일 {es.get('count', 0)}개")
        for fn in es.get("recent_files") or []:
            lines.append(f"- `{fn}`")
        if (es.get("count") or 0) > 5:
            lines.append(f"- … (외 {es['count'] - 5}건)")
        lines.append("")

    fc = bridge.get("factcheck_summary") or {}
    if fc.get("factcheck_total"):
        lines.append(f"## 팩트체크 정정 권고: {fc['factcheck_total']}건")
        for sev, n in (fc.get("factcheck_by_severity") or {}).items():
            lines.append(f"- `{sev}`: {n}건")
        lines.append("")

    decisions = bridge.get("decisions_ledger") or []
    if decisions:
        lines.append(f"## 사용자 결정 누적: {len(decisions)}건 (requirements_decisions.md에서 추출)")
        for d in decisions[:30]:
            lines.append(f"- **{d['topic']}** → {d['decision']}")
        if len(decisions) > 30:
            lines.append(f"- … (외 {len(decisions)-30}건은 원본 파일 참조)")
        lines.append("")

    lines.append("---")
    lines.append("> 본 파일은 `99_tools/update_context_bridge.py`가 자동 생성한 derivative view. "
                 "원본 자산이 갱신되면 본 헬퍼를 재실행하여 동기화.")
    return "\n".join(lines) + "\n"


# ORCH-054 SoR: atomic write — 동일 디렉터리 임시 파일에 기록 후 os.replace.
# SHARED-033(append_agent_note)와 동일 패턴. 부분 쓰기/병행 호출 시 파손 방지.
# 동일 파티션이어야 atomic 보장 — dir 인자로 notes_dir 명시.
def _atomic_write(path, text, encoding="utf-8"):
    """tempfile(NamedTemporaryFile, delete=False) → 동일 디렉터리 → os.replace.

    실패 시 임시 파일을 best-effort로 정리.
    """
    target_dir = os.path.dirname(path) or "."
    fd, tmp_path = tempfile.mkstemp(prefix=".tmp_", dir=target_dir)
    try:
        with os.fdopen(fd, "w", encoding=encoding) as f:
            f.write(text)
        os.replace(tmp_path, path)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def write_bridge(report_dir, *, json_only=False, verbose=True):
    bridge = build_bridge(report_dir)
    notes_dir = os.path.join(report_dir, "02_agent_notes")
    os.makedirs(notes_dir, exist_ok=True)
    json_path = os.path.join(notes_dir, "context_bridge.json")
    md_path = os.path.join(notes_dir, "context_bridge.md")

    # ORCH-054: atomic write (이전: 직접 write → 중단 시 partial JSON 위험)
    json_text = json.dumps(bridge, ensure_ascii=False, indent=2)
    _atomic_write(json_path, json_text)
    if verbose:
        print(f"📝 {os.path.relpath(json_path, report_dir)} ({len(json_text):,} bytes)")
    if not json_only:
        md = render_bridge_md(bridge, report_dir)
        _atomic_write(md_path, md)
        if verbose:
            print(f"📝 {os.path.relpath(md_path, report_dir)} ({len(md):,} bytes)")
    return bridge


def main(argv=None) -> int:
    """update_context_bridge CLI.

    SHARED-011 종료 코드 SoR (context_bridge_skill.md §7와 동기화):
      0 = 성공 (json/md 모두 정상 생성)
      1 = 일반 오류 (잘못된 인자, 파싱 실패 등)
      2 = 보고서 폴더 미존재 또는 핵심 자산 누락 — 오케스트레이터/dispatcher는 chain 중단 권고
      3 = 일부 자산 stale (warning만, 진행 가능) — 추후 정밀화 시 사용
    """
    parser = argparse.ArgumentParser(
        description=(
            "context_bridge 자동 재구성 (v12+). "
            "종료 코드: 0=성공, 1=일반오류, 2=폴더/핵심자산 미존재, 3=일부 stale"
        )
    )
    parser.add_argument("--report-dir", required=True)
    parser.add_argument("--json-only", action="store_true", help="MD 생략 (CI용)")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    if not os.path.isdir(args.report_dir):
        sys.stderr.write(f"❌ 보고서 폴더 미존재: {args.report_dir}\n")
        sys.stderr.write(
            "   오케스트레이터/dispatcher 호출 측에서 작업 중단 권고 (exit 2)\n"
            "   해결: --report-dir 인자를 확인하거나 03_report_factory에서 보고서 부트스트랩 후 재실행.\n"
        )
        return 2
    write_bridge(args.report_dir, json_only=args.json_only, verbose=not args.quiet)
    return 0


if __name__ == "__main__":
    sys.exit(main())
