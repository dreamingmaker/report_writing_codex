#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""1회 마이그레이션 헬퍼 — kind=provenance 잔존 agent_notes를 paragraph.provenance[]로 이동.

SHARED-016 + P-009 + P-023:
  라운드 1 SHARED-004로 신규 입력은 자동 라우팅(append_agent_note.py가 kind=provenance를
  agent_notes[]에서 차단)되지만, 기존 산출물의 잔존 데이터는 미정리. 본 헬퍼는 1회 실행으로
  03_chapter_drafts/draft_*.json, revised_*.json, 05_final/final_report.json 등의
  agent_notes[]에서 kind=provenance를 찾아 paragraph.provenance[]로 이동시킨다.

사용:
  python migrate_notes_to_provenance.py --report-dir <보고서폴더>
  python migrate_notes_to_provenance.py --report-dir <보고서폴더> --dry-run

동작:
  1. <폴더>/03_chapter_drafts/draft_*.json + revised_*.json + 05_final/final_report.json 스캔
  2. paragraph.agent_notes[]에서 kind=provenance 항목 추출
  3. 필수 필드(source_id, trust_level, evidence_excerpt) 검증 — 누락 시 warning + skip
  4. paragraph.provenance[]로 이동 (중복 source_id 방지)
  5. 이동된 항목은 agent_notes[]에서 제거
  6. revision_log.md에 마이그레이션 기록 자동 추가
  7. atomic write (tempfile + os.replace)
"""
import argparse
import json
import os
import sys
import tempfile
import datetime
import glob

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass  # 드문 환경 안전


VALID_TRUST_LEVELS = ("verified", "official", "primary", "secondary", "tertiary")


def _atomic_write_json(path, obj):
    """tempfile + os.replace 패턴 (SHARED-033 SoR + P-018)."""
    parent = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(parent, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp_", suffix=".json", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _collect_paragraphs(node, acc):
    """재귀적으로 모든 dict를 paragraph 후보로 수집 (agent_notes 또는 provenance 보유)."""
    if isinstance(node, dict):
        if "agent_notes" in node or "provenance" in node:
            acc.append(node)
        for v in node.values():
            _collect_paragraphs(v, acc)
    elif isinstance(node, list):
        for v in node:
            _collect_paragraphs(v, acc)


def _is_valid_provenance_note(note):
    """필수 필드(source_id, trust_level, evidence_excerpt) 검증.

    반환: (ok: bool, reason: str)
    """
    if not isinstance(note, dict):
        return False, "not a dict"
    refs = note.get("refs") or {}
    sid = note.get("source_id") or refs.get("source_id") or ""
    trust = note.get("trust_level") or refs.get("trust_level") or ""
    excerpt = note.get("evidence_excerpt") or refs.get("evidence_excerpt") or ""
    if not sid:
        return False, "missing source_id"
    if trust not in VALID_TRUST_LEVELS:
        return False, f"invalid trust_level={trust!r} (allowed: {VALID_TRUST_LEVELS})"
    if not excerpt:
        return False, "missing evidence_excerpt"
    return True, ""


def _agent_note_to_provenance_entry(note):
    """agent_notes 내 kind=provenance 메모를 provenance dict로 변환."""
    refs = note.get("refs") or {}
    return {
        "source_id": note.get("source_id") or refs.get("source_id") or "",
        "trust_level": note.get("trust_level") or refs.get("trust_level") or "",
        "evidence_excerpt": note.get("evidence_excerpt") or refs.get("evidence_excerpt") or "",
        "publisher": note.get("publisher") or refs.get("publisher") or "",
        "reference_date": note.get("reference_date") or refs.get("reference_date") or "",
        "local_path": note.get("local_path") or refs.get("local_path") or "",
        "external_url": note.get("external_url") or refs.get("external_url") or "",
        "ssot_key": note.get("ssot_key") or refs.get("ssot_key") or "",
        "migrated_from_agent_notes": True,
        "migrated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "original_author": note.get("author") or "",
    }


def migrate_paragraph(paragraph):
    """단일 paragraph dict의 agent_notes에서 kind=provenance를 provenance[]로 이동.

    반환: (moved_count, skipped_with_reasons)
    """
    notes = paragraph.get("agent_notes") or []
    if not isinstance(notes, list):
        return 0, []
    new_notes = []
    moved = 0
    skipped = []
    prov_list = paragraph.setdefault("provenance", [])
    if not isinstance(prov_list, list):
        prov_list = []
        paragraph["provenance"] = prov_list
    existing_sids = {(p.get("source_id") or "") for p in prov_list if isinstance(p, dict)}
    for note in notes:
        if isinstance(note, dict) and note.get("kind") == "provenance":
            ok, reason = _is_valid_provenance_note(note)
            if not ok:
                skipped.append({"reason": reason, "note": note})
                new_notes.append(note)
                continue
            entry = _agent_note_to_provenance_entry(note)
            if entry["source_id"] in existing_sids:
                # 중복 — note만 제거
                moved += 1
                continue
            prov_list.append(entry)
            existing_sids.add(entry["source_id"])
            moved += 1
        else:
            new_notes.append(note)
    paragraph["agent_notes"] = new_notes
    return moved, skipped


def migrate_file(path, dry_run=False):
    """단일 JSON 파일 마이그레이션. 반환: dict 통계."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError) as e:
        return {"path": path, "error": str(e), "moved": 0, "skipped": 0}
    paragraphs = []
    _collect_paragraphs(doc, paragraphs)
    total_moved = 0
    total_skipped = []
    for p in paragraphs:
        moved, skipped = migrate_paragraph(p)
        total_moved += moved
        total_skipped.extend(skipped)
    if total_moved > 0 and not dry_run:
        _atomic_write_json(path, doc)
    return {
        "path": path,
        "moved": total_moved,
        "skipped": len(total_skipped),
        "skipped_reasons": [s["reason"] for s in total_skipped],
        "paragraphs_scanned": len(paragraphs),
    }


def _append_revision_log(report_dir, stats_list, dry_run):
    log_path = os.path.join(report_dir, "06_logs", "revision_log.md")
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    total_moved = sum(s.get("moved", 0) for s in stats_list)
    total_files = sum(1 for s in stats_list if s.get("moved", 0) > 0)
    ts = datetime.datetime.now().isoformat(timespec="seconds")
    mode = "DRY-RUN" if dry_run else "APPLIED"
    entry = (
        f"\n## {ts} — migrate_notes_to_provenance.py [{mode}]\n"
        f"- SHARED-016 + P-009: kind=provenance 마이그레이션\n"
        f"- 처리 파일: {total_files}건 / 이동된 항목: {total_moved}건\n"
        f"- 상세:\n"
    )
    for s in stats_list:
        if s.get("moved", 0) > 0 or s.get("skipped", 0) > 0:
            entry += f"  - `{s['path']}` — moved={s.get('moved', 0)} skipped={s.get('skipped', 0)}\n"
    if dry_run:
        return entry
    try:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(entry)
    except OSError:
        pass
    return entry


def main():
    parser = argparse.ArgumentParser(
        description="SHARED-016 + P-009: kind=provenance 잔존 agent_notes를 provenance[]로 1회 마이그레이션",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--report-dir", required=True, help="보고서 폴더 (예: 04_reviews/)")
    parser.add_argument("--dry-run", action="store_true", help="변경 없이 시뮬레이션만")
    parser.add_argument("--verbose", "-v", action="store_true", help="파일별 상세 출력")
    args = parser.parse_args()

    report_dir = os.path.abspath(args.report_dir)
    if not os.path.isdir(report_dir):
        sys.stderr.write(f"⚠ report-dir 없음: {report_dir}\n")
        sys.exit(2)

    targets = []
    targets.extend(sorted(glob.glob(os.path.join(report_dir, "03_chapter_drafts", "draft_*.json"))))
    targets.extend(sorted(glob.glob(os.path.join(report_dir, "03_chapter_drafts", "revised_*.json"))))
    final_path = os.path.join(report_dir, "05_final", "final_report.json")
    if os.path.exists(final_path):
        targets.append(final_path)

    if not targets:
        sys.stderr.write(f"⚠ 대상 파일 없음: {report_dir}\n")
        sys.exit(1)

    stats_list = []
    for path in targets:
        stats = migrate_file(path, dry_run=args.dry_run)
        stats_list.append(stats)
        if args.verbose:
            print(
                f"  {stats['path']} — moved={stats['moved']} skipped={stats['skipped']} "
                f"paragraphs={stats.get('paragraphs_scanned', 0)}"
            )

    total_moved = sum(s.get("moved", 0) for s in stats_list)
    total_skipped = sum(s.get("skipped", 0) for s in stats_list)
    files_changed = sum(1 for s in stats_list if s.get("moved", 0) > 0)

    mode = "DRY-RUN" if args.dry_run else "APPLIED"
    print(f"\n[{mode}] 마이그레이션 완료")
    print(f"  스캔 파일: {len(targets)}")
    print(f"  변경 파일: {files_changed}")
    print(f"  이동된 항목: {total_moved}")
    print(f"  skip 항목 (필수 필드 누락): {total_skipped}")

    log_entry = _append_revision_log(report_dir, stats_list, args.dry_run)
    if args.dry_run:
        print("\n[dry-run] revision_log.md 추가 예정:")
        print(log_entry)
    return 0


if __name__ == "__main__":
    sys.exit(main())
