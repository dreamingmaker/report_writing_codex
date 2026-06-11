#!/usr/bin/env python3
"""dispatch_research_requests.py — 플래너 리서치 요청 일괄 dispatcher.

플래너가 만든 `02_agent_notes/planner_research_requests.json`을 읽어 모든
`pending` 요청을 리서처에게 `kind: request, refs.request_id: RR-NNN` 이벤트로
일괄 발행하고, 상태를 `pending → dispatched`로 갱신. 또한 리서처가 회신한
`external_ssot_evidence.json` 항목을 보고 매칭하여 `completed`로 갱신.

오케스트레이터가 `반복 폴링 + 차단 조건 검사`에 활용. CLI와 import 모두 가능.

사용법
------
디스패치(요청 발행):
    python dispatch_research_requests.py \\
        --report-dir "<보고서폴더>" --action dispatch

회신 매칭(폴링):
    python dispatch_research_requests.py \\
        --report-dir "<보고서폴더>" --action reconcile

상태 점검(블로킹 항목 식별):
    python dispatch_research_requests.py \\
        --report-dir "<보고서폴더>" --action status

전체 사이클(dispatch + reconcile + status):
    python dispatch_research_requests.py \\
        --report-dir "<보고서폴더>" --action all
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import sys

# ORCH-051 SoR (P-051): cp949 PowerShell 환경에서도 이모지/한글 출력이 깨지지 않도록
# stdout/stderr UTF-8 + errors=replace 강제. Python 3.7+ reconfigure 사용.
# PYTHONIOENCODING 환경변수를 별도로 지정하지 않아도 동일 효과.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        pass

_DEADLINE_BLOCKING = "본문 작성 전"

# ORCH-005 / ORCH-044 / P-005 SoR: dispatcher 6값 enum 통일.
_VALID_STATUSES = {"pending", "dispatched", "skipped_by_user", "completed", "failed", "reconciled"}


def _normalize_status(r, *, default="pending", rid=None):
    """ORCH-044 SoR (P-005): status 빈 문자열/None을 default로 정규화하고
    enum 외 값에 대해서는 stderr warning 후 default 부여.

    빈 status가 blocking에 잘못 포함되는 결함 차단.
    """
    raw = r.get("status")
    status_value = (raw if isinstance(raw, str) else "").strip().lower()
    if not status_value:
        sys.stderr.write(
            f"⚠ status 누락/빈값 (request_id={rid or r.get('request_id')}) → '{default}' 자동 부여\n"
        )
        r["status"] = default
        return default
    if status_value not in _VALID_STATUSES:
        sys.stderr.write(
            f"⚠ status 비표준값 '{status_value}' (request_id={rid or r.get('request_id')}) "
            f"→ '{default}'로 정규화 (허용 enum: {sorted(_VALID_STATUSES)})\n"
        )
        r["status"] = default
        return default
    # 정규화된 lower 값으로 통일 저장 (대소문자 혼재 차단)
    r["status"] = status_value
    return status_value


def _now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).astimezone().isoformat(timespec="seconds")


# P-018 SoR: ms 단위 + actor 카운터로 통일. append_agent_message._build_event_id에 위임.
# ORCH-005 SoR: jsonl append도 append_agent_message.append_message로 단일 라우팅하여
# portalocker → OS-native lock fallback(P-006) 동작을 dispatcher와 헬퍼가 동일하게 사용.
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from append_agent_message import (
        _build_event_id as _append_msg_event_id,
        append_message as _append_message,
        _os_lock as _append_msg_os_lock,
        _os_unlock as _append_msg_os_unlock,
    )  # type: ignore

    _HAS_APPEND_MESSAGE = True

    def _event_id(actor: str) -> str:
        return _append_msg_event_id(actor)
except ImportError:
    _HAS_APPEND_MESSAGE = False
    _append_message = None
    _append_msg_os_lock = None
    _append_msg_os_unlock = None
    # 최종 fallback — ms 카운터는 없지만 ms 정밀도는 유지
    _DISPATCH_COUNTER: dict = {}

    def _event_id(actor: str) -> str:
        ts = _dt.datetime.now(_dt.timezone.utc).astimezone().isoformat(timespec="milliseconds")
        ts = ts.replace(":", "").replace(".", "")
        key = f"{ts}_{actor}"
        _DISPATCH_COUNTER[key] = _DISPATCH_COUNTER.get(key, 0) + 1
        c = _DISPATCH_COUNTER[key]
        suffix = f"_{c}" if c > 1 else ""
        return f"evt_{ts}_{actor}{suffix}"


def _os_lock_fallback(file_handle):
    """ORCH-005: append_agent_message 미가용 시 동일 OS-native lock 동작 복제."""
    if _append_msg_os_lock is not None:
        return _append_msg_os_lock(file_handle)
    if sys.platform == "win32":
        import msvcrt
        try:
            msvcrt.locking(file_handle.fileno(), msvcrt.LK_LOCK, 1)
        except OSError:
            pass
    else:
        import fcntl
        fcntl.flock(file_handle.fileno(), fcntl.LOCK_EX)


def _os_unlock_fallback(file_handle):
    if _append_msg_os_unlock is not None:
        return _append_msg_os_unlock(file_handle)
    if sys.platform == "win32":
        import msvcrt
        try:
            msvcrt.locking(file_handle.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
    else:
        import fcntl
        fcntl.flock(file_handle.fileno(), fcntl.LOCK_UN)


def _load_json(path, default=None):
    """ORCH-035 SoR: 미존재는 default, OSError/JSONDecodeError는 stderr warning + default 반환."""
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
    """ORCH-006 SoR (P-018): atomic write — tempfile + os.replace.

    동일 폴더에 .tmp_*.json 임시 파일을 만든 뒤 os.replace로 교체.
    크래시/동시쓰기에서도 부분쓰기 파일이 남지 않으며, 독자(_load_json)는
    항상 일관 상태만 봄. 동일 폴더에 mkstemp를 두는 이유는 os.replace가
    cross-device를 보장하지 않기 때문.
    """
    import tempfile
    dir_ = os.path.dirname(path) or "."
    os.makedirs(dir_, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=dir_, prefix=".tmp_", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        os.replace(tmp_path, path)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _append_jsonl(path, obj):
    """ORCH-005 SoR: agent_messages.jsonl append는 append_agent_message에 위임.

    dispatcher 내 직접 append 잔존 차단 — portalocker(P-006) → OS-native lock
    fallback 단일 라우팅. append_message는 보고서폴더 + 키를 분해해서 받으므로
    호환 모드(legacy)에서는 OS-native lock으로 직접 한 줄 append.
    """
    # 1순위: append_agent_message.append_message 위임 (스키마 검증·event_id 자동 부여 포함)
    if _HAS_APPEND_MESSAGE and isinstance(obj, dict) and obj.get("from") and obj.get("to") and obj.get("kind"):
        # path가 02_agent_notes/agent_messages.jsonl 패턴이면 report_dir 역산 가능
        norm_path = os.path.abspath(path).replace("\\", "/")
        if norm_path.endswith("/02_agent_notes/agent_messages.jsonl"):
            report_dir = os.path.dirname(os.path.dirname(norm_path))
            try:
                _append_message(
                    report_dir,
                    from_=obj.get("from"),
                    to=obj.get("to"),
                    kind=obj.get("kind"),
                    subject=obj.get("subject", ""),
                    refs=obj.get("refs"),
                    summary=obj.get("summary"),
                    decision_basis=obj.get("decision_basis"),
                    event_id=obj.get("event_id"),
                    ts=obj.get("ts"),
                )
                return
            except (ValueError, OSError):
                # 헬퍼 거부 시 fallback path로 진행
                pass
    # 2순위: OS-native lock으로 직접 append (헬퍼 미가용 또는 비정형 객체)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        _os_lock_fallback(f)
        try:
            f.write(json.dumps(obj, ensure_ascii=False) + "\n")
            f.flush()
        finally:
            _os_unlock_fallback(f)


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


def _request_summary(requests, existing_summary=None):
    """summary 6키 표준 (v14+ SCHEMA-009, P-021).

    requests 배열에서 status별 카운트 재집계. existing_summary가 주어지면
    표준 6키 외의 사용자 추가 필드는 merge하여 보존 (덮어쓰기 금지).
    """
    s = {
        "total": len(requests),
        "pending": 0,
        "dispatched": 0,
        "completed": 0,
        "failed": 0,
        "skipped_by_user": 0,
    }
    for r in requests:
        st = r.get("status", "pending")
        s[st] = s.get(st, 0) + 1
    # P-021 merge: 사용자 추가 키 보존
    if isinstance(existing_summary, dict):
        for k, v in existing_summary.items():
            if k not in s:
                s[k] = v
    return s


def _save_research_consent(report_dir, *, reason, denied_by="user"):
    """ORCH-019 SoR: 거부 동의 기록을 02_agent_notes/research_consent.json에 저장.

    status 액션이 이 파일을 확인하여 planner_research_requests.json이 없어도
    ready_to_write=True를 보장한다.
    """
    consent_path = os.path.join(report_dir, "02_agent_notes", "research_consent.json")
    payload = {
        "consent_status": "denied",
        "denied_at": _now_iso(),
        "denied_by": denied_by,
        "rationale": reason,
    }
    _save_json(consent_path, payload)
    return consent_path


def _load_research_consent(report_dir):
    consent_path = os.path.join(report_dir, "02_agent_notes", "research_consent.json")
    return _load_json(consent_path)


def skip_all(report_dir, *, reason="외부 자료 수집 동의 거부", verbose=True):
    """모든 pending/dispatched 요청을 skipped_by_user로 전환 (v13+ HIGH-2 차단 해소).

    사용자가 외부 자료 수집 동의를 거부한 경우, 리서처가 실행되지 않으므로
    `planner_research_requests.json`의 모든 미완료 요청이 영구히 pending으로 남아
    오케스트레이터 §20-3 차단 조건을 풀 수 없는 데드락이 발생함. 본 함수가
    이를 해소.

    ORCH-019 SoR: planner_research_requests.json이 없어도 정상 처리.
    research_consent.json에 거부 사실을 기록하여 status가 ready_to_write=True를 보장.
    """
    req_path = os.path.join(report_dir, "02_agent_notes", "planner_research_requests.json")
    msg_path = os.path.join(report_dir, "02_agent_notes", "agent_messages.jsonl")
    # ORCH-019: 거부 동의 기록 (파일 존재 여부와 무관)
    _save_research_consent(report_dir, reason=reason)

    data = _load_json(req_path)
    if not data:
        print(f"⚠ planner_research_requests.json 없음 → research_consent.json만 기록 후 진행: {req_path}")
        return {"skipped": 0, "consent": "denied"}

    requests = data.get("research_requests", [])
    # ORCH-044 SoR: skip_all 진입 시점에 status 일괄 정규화 (빈 값/대소문자 혼재 차단)
    for r in requests:
        _normalize_status(r)
    skipped = 0
    for r in requests:
        if r.get("status") in ("completed", "failed", "skipped_by_user"):
            continue
        r["status"] = "skipped_by_user"
        r["skipped_at"] = _now_iso()
        r["skip_reason"] = reason
        skipped += 1
        if verbose:
            print(f"  ⊘ {r.get('request_id')} skipped — {reason}")

    if skipped:
        evt = {
            "ts": _now_iso(),
            "from": "오케스트레이터",
            "to": "리서처",
            "kind": "decision",
            "subject": f"리서치 요청 일괄 skip ({skipped}건) — {reason}",
            # ORCH-030 SoR: Windows backslash → forward slash 정규화.
            "refs": {"files": [os.path.relpath(req_path, report_dir).replace("\\", "/")]},
            "summary": f"사용자가 외부 자료 수집을 거부하여 dispatcher가 모든 pending 요청을 skipped_by_user로 전환. §20-3 차단 해소.",
            "event_id": _event_id("오케스트레이터"),
            # ORCH-038 SoR: decision kind에 decision_basis 필수 명시.
            "decision_basis": f"research_consent.json consent_status=denied → P-010 SoR. reason={reason}",
        }
        _append_jsonl(msg_path, evt)

    data["summary"] = _request_summary(requests, data.get("summary"))
    data["updated_at"] = _now_iso()
    _save_json(req_path, data)
    print(f"✅ skip_all 완료: {skipped}건 skipped_by_user 전환")
    return {"skipped": skipped, "summary": data["summary"]}


def dispatch(report_dir, *, dry_run=False, verbose=True):
    """모든 pending 요청을 리서처에게 일괄 발행.

    ORCH-016 SoR: 선제 호출(§17-2)과 일괄 dispatch(§20-2)가 중첩될 수 있으므로
    ssot_key 기준 dedup을 수행한다.
      - 이미 dispatched/completed 상태인 동일 ssot_key가 있으면 신규 pending 요청 skip
        (단, ssot_key가 비어있으면 dedup 불가 → request_id 기반)
      - skip된 요청은 status=skipped_by_user로 전환하지 않고 pending 유지 (사용자 의도 보존)
      - skip 결과는 stderr warning + 반환 dict에 dedup_skipped 카운트로 노출
    """
    req_path = os.path.join(report_dir, "02_agent_notes", "planner_research_requests.json")
    msg_path = os.path.join(report_dir, "02_agent_notes", "agent_messages.jsonl")
    data = _load_json(req_path)
    if not data:
        print(f"⚠ planner_research_requests.json 없음: {req_path}")
        return {"dispatched": 0, "skipped": 0, "dedup_skipped": 0}

    requests = data.get("research_requests", [])
    # ORCH-044 SoR: dispatch 진입 시점에 status 일괄 정규화 (이후 pending 매칭의 전제 조건)
    for r in requests:
        _normalize_status(r)
    # ORCH-016: 이미 dispatched/completed 상태인 ssot_key 인덱싱 (dedup용)
    active_ssot_keys = {
        r.get("ssot_key") for r in requests
        if r.get("status") in ("dispatched", "completed") and r.get("ssot_key")
    }
    active_request_ids = {
        r.get("request_id") for r in requests
        if r.get("status") in ("dispatched", "completed") and r.get("request_id")
    }
    # ORCH-026: enumerate 1-base index 매핑 (requests.index(r) O(N²) 폐기 + 동일 dict reference 중복 ID 방지)
    _rid_by_pos = {id(r): i for i, r in enumerate(requests, start=1)}
    dispatched, skipped, dedup_skipped = 0, 0, 0
    for r in requests:
        if r.get("status") != "pending":
            skipped += 1
            continue
        # ORCH-026: enumerate 기반 안정적인 RR ID 부여 (동일 dict 중복 reference 방지)
        rid = r.get("request_id") or f"RR-{_rid_by_pos[id(r)]:03d}"
        # ORCH-016 dedup: 동일 ssot_key가 이미 dispatched/completed면 skip
        ssot_key = r.get("ssot_key")
        if ssot_key and ssot_key in active_ssot_keys:
            dedup_skipped += 1
            if verbose:
                print(f"  ⚠ {rid} dedup-skipped (ssot_key={ssot_key} 이미 처리됨)", file=sys.stderr)
            continue
        # ORCH-016 dedup: 동일 request_id가 이미 활성이면 skip (이중 발행 차단)
        if rid in active_request_ids:
            dedup_skipped += 1
            if verbose:
                print(f"  ⚠ {rid} dedup-skipped (request_id 이미 처리됨)", file=sys.stderr)
            continue
        # ORCH-042 SoR: subject/ssot_key 둘 다 비어있으면 명시 에러 (플래너 산출물 검증 필요)
        subject_text = r.get("subject") or r.get("ssot_key")
        if not subject_text:
            print(
                f"⚠ planner_research_requests.json 요청에 subject/ssot_key 모두 누락 "
                f"(request_id={rid}). 플래너 산출물 검증 필요.",
                file=sys.stderr,
            )
            subject_text = f"(미지정 - request_id={rid})"
        evt = {
            "ts": _now_iso(),
            "from": "오케스트레이터",
            "to": "리서처",
            "kind": "request",
            "subject": f"리서치 요청 {rid} — {subject_text}",
            "refs": {
                "request_id": rid,
                "chapter_id": r.get("chapter_id"),
                "ssot_key": r.get("ssot_key"),
                "category": r.get("category"),
                "min_trust_level": r.get("min_trust_level"),
                "deadline_phase": r.get("deadline_phase"),
            },
            # SoR: Agent.md §6.5.2 summary 200자 권장 (SCHEMA-020)
            "summary": (r.get("rationale") or "")[:200],
            "decision_basis": "planner_research_requests.json 일괄 dispatch (v12+)",
            "event_id": _event_id("오케스트레이터"),
        }
        if not dry_run:
            _append_jsonl(msg_path, evt)
            r["status"] = "dispatched"
            r["dispatched_at"] = evt["ts"]
            r["dispatch_event_id"] = evt["event_id"]
            # ORCH-016: 이번 발행한 ssot_key/request_id를 active set에 추가하여
            # 같은 dispatch 호출 내에서도 중복 발행 차단 (advisory mutex)
            if ssot_key:
                active_ssot_keys.add(ssot_key)
            active_request_ids.add(rid)
        dispatched += 1
        if verbose:
            print(f"  → {rid} ({r.get('category')}) dispatched")

    if not dry_run:
        data["summary"] = _request_summary(requests, data.get("summary"))
        data["updated_at"] = _now_iso()
        _save_json(req_path, data)
    print(f"✅ dispatch 완료: 신규 발행 {dispatched}건 / 건너뜀(이미 처리됨) {skipped}건 / dedup-skip(ORCH-016) {dedup_skipped}건")
    return {
        "dispatched": dispatched,
        "skipped": skipped,
        "dedup_skipped": dedup_skipped,
        "summary": data.get("summary"),
    }


def reconcile(report_dir, *, verbose=True, reset_failed=False, reset_skipped=False):
    """리서처 회신을 매칭하여 status 갱신.

    ORCH-025 (P-024): reset_failed=True이면 status=failed 요청을 dispatched로 reset하여
    리서처 재시도 회신을 매칭 가능하게 함. 기본은 failed/completed skip(기존 동작).

    ORCH-065 (P-065): reset_skipped=True이면 status=skipped_by_user 요청을 pending으로 reset하여
    사용자 동의 번복 시 dispatch 사이클 재진입 가능. research_consent.json도 동시 갱신
    (consent_status=granted). 기본은 skip 유지(사용자 의도 보존).
    """
    req_path = os.path.join(report_dir, "02_agent_notes", "planner_research_requests.json")
    msg_path = os.path.join(report_dir, "02_agent_notes", "agent_messages.jsonl")
    evid_path = os.path.join(report_dir, "02_agent_notes", "external_ssot_evidence.json")
    inv_path = os.path.join(report_dir, "02_agent_notes", "external_sources_inventory.json")

    data = _load_json(req_path)
    if not data:
        print(f"⚠ planner_research_requests.json 없음: {req_path}")
        return {"reconciled": 0}

    msgs = _read_jsonl(msg_path)
    evid = _load_json(evid_path, {"ssot_evidence": []}).get("ssot_evidence", [])
    inv = _load_json(inv_path, {"external_sources": []}).get("external_sources", [])

    # ORCH-048 SoR: to 필드 기반 일괄/요청형 회신 분기.
    # - 회신 to="오케스트레이터"(또는 영문 "orchestrator")  → batch (일괄 status 갱신 대상)
    # - 회신 to="플래너"/"작성자"/기타  → request_form (일괄 status 변경 금지, 직접 전달용)
    # 회신 인덱싱: kind=deliverable + from=리서처 + refs.request_id 기준
    deliverables_by_rid = {}
    request_form_replies = {}  # rid → [msg,...] (참조용; status는 변경하지 않음)
    for m in msgs:
        if m.get("from") != "리서처" or m.get("kind") not in ("deliverable", "error"):
            continue
        rid = (m.get("refs") or {}).get("request_id")
        if not rid:
            continue
        to_actor = (m.get("to") or "").strip().lower()
        # 한국어 + 영문 별칭 모두 batch 처리 대상
        is_batch = to_actor in ("오케스트레이터", "orchestrator", "")
        if is_batch:
            deliverables_by_rid.setdefault(rid, []).append({**m, "_response_type": "batch"})
        else:
            request_form_replies.setdefault(rid, []).append({**m, "_response_type": "request_form"})
            if verbose:
                print(
                    f"  ↩ {rid} request_form 회신 감지 (to={m.get('to')}) — 일괄 reconcile 대상에서 제외",
                    file=sys.stderr,
                )

    requests = data.get("research_requests", [])
    # ORCH-044 SoR: reconcile 진입 시점에 status 일괄 정규화 (이후 status 비교의 전제 조건)
    for r in requests:
        _normalize_status(r)

    # ORCH-025: reset_failed=True 시 failed → dispatched reset (재시도 매칭 활성화)
    reset_count = 0
    if reset_failed:
        for r in requests:
            if r.get("status") == "failed":
                # 재시도 사유 보존
                r["status"] = "dispatched"
                r["_reset_at"] = _now_iso()
                r["_reset_reason"] = r.get("failure_reason", "") or "리서처 재시도"
                # failure_reason은 history로 보존
                r.setdefault("status_history", []).append({
                    "ts": r.get("_reset_at"),
                    "from": "failed",
                    "to": "dispatched",
                    "reason": "ORCH-025: --reset-failed 재시도 매칭 활성화",
                })
                reset_count += 1
        if verbose and reset_count:
            print(f"  ↺ ORCH-025: failed → dispatched reset {reset_count}건")

    # ORCH-065: reset_skipped=True 시 skipped_by_user → pending reset (사용자 동의 번복 시)
    reset_skipped_count = 0
    if reset_skipped:
        for r in requests:
            if r.get("status") == "skipped_by_user":
                r["status"] = "pending"
                r["_reset_at"] = _now_iso()
                r.setdefault("status_history", []).append({
                    "ts": r.get("_reset_at"),
                    "from": "skipped_by_user",
                    "to": "pending",
                    "reason": "ORCH-065: --reset-skipped 사용자 동의 번복",
                })
                reset_skipped_count += 1
        if verbose and reset_skipped_count:
            print(f"  ↺ ORCH-065: skipped_by_user → pending reset {reset_skipped_count}건")
        # research_consent.json도 granted로 갱신
        if reset_skipped_count:
            try:
                consent_path = os.path.join(report_dir, "02_agent_notes", "research_consent.json")
                os.makedirs(os.path.dirname(consent_path), exist_ok=True)
                consent_payload = {
                    "consent_status": "granted",
                    "granted_at": _now_iso(),
                    "reason": f"ORCH-065 reset_skipped: 사용자 동의 번복 ({reset_skipped_count}건 pending 복원)",
                    "previous_status": "denied",
                }
                with open(consent_path, "w", encoding="utf-8") as f:
                    json.dump(consent_payload, f, ensure_ascii=False, indent=2)
                if verbose:
                    print(f"  ↺ research_consent.json → granted 갱신: {consent_path}")
            except OSError as exc:
                print(f"⚠ research_consent.json 갱신 실패: {exc}", file=sys.stderr)

    reconciled = 0
    for r in requests:
        if r.get("status") in ("completed", "failed"):
            continue
        rid = r.get("request_id")
        if not rid:
            continue
        msgs_for_rid = deliverables_by_rid.get(rid, [])
        if not msgs_for_rid:
            # 직접 회신 이벤트는 없지만 ssot_key 기준 evidence가 있으면 completed로 간주
            ssot_key = r.get("ssot_key")
            if ssot_key:
                ev = next((e for e in evid if e.get("ssot_key") == ssot_key), None)
                if ev:
                    r["status"] = "completed"
                    r["response_ref"] = f"external_ssot_evidence.json#ssot_key={ssot_key}"
                    r["completed_at"] = _now_iso()
                    reconciled += 1
                    if verbose:
                        print(f"  ✓ {rid} completed (evidence 매칭, ssot_key={ssot_key})")
            continue
        latest = msgs_for_rid[-1]
        if latest.get("kind") == "error":
            r["status"] = "failed"
            r["failure_reason"] = latest.get("summary", "")
            r["failed_at"] = latest.get("ts")
            reconciled += 1
            if verbose:
                print(f"  ✗ {rid} failed: {r['failure_reason'][:80]}")
        else:
            r["status"] = "completed"
            files = (latest.get("refs") or {}).get("files") or []
            r["response_ref"] = files[0] if files else "agent_messages.jsonl"
            r["completed_at"] = latest.get("ts")
            reconciled += 1
            if verbose:
                print(f"  ✓ {rid} completed → {r['response_ref']}")

    data["summary"] = _request_summary(requests, data.get("summary"))
    data["updated_at"] = _now_iso()
    _save_json(req_path, data)
    request_form_count = sum(len(v) for v in request_form_replies.values())
    print(
        f"✅ reconcile 완료: 신규 매칭 {reconciled}건 / request_form 회신(직접 전달) {request_form_count}건"
    )

    # ORCH-033 / DATA-008 SoR (P-025 / P-027): reconcile 후 derivative 자동 chain.
    # ssot_merged.json + context_bridge가 stale로 남지 않도록 dispatcher가 책임 chain.
    # 실패해도 reconcile 자체는 성공이므로 stderr warning만 출력.
    # DATA-008: request_form 회신(작성 중 추가 자료 요청)에서도 외부 증거가 새로 들어오므로
    # request_form_count > 0 시에도 ssot_merged.json 자동 갱신 chain 호출 보장.
    if reconciled or request_form_count or os.path.exists(evid_path):
        _autochain_after_reconcile(report_dir, verbose=verbose)

    return {
        "reconciled": reconciled,
        "request_form_replies": request_form_count,
        "summary": data["summary"],
    }


def _autochain_update_bridge(report_dir, *, verbose=True):
    """ORCH-032 SoR: 모든 dispatcher 액션(dispatch/reconcile/status/skip-all/all) 종료 시
    context_bridge.{json,md}를 자동 재구성한다.

    - reconcile 액션은 _autochain_after_reconcile이 이미 merge_external+bridge 2단계를 chain하므로
      별도 호출 시 중복되지 않도록 main()에서 분기 조정.
    - bridge 실행 실패는 dispatcher 종료 코드에 영향 없음 — stderr warning만 출력.
    """
    import subprocess as _sp
    here = os.path.dirname(os.path.abspath(__file__))
    script_path = os.path.join(here, "update_context_bridge.py")
    if not os.path.exists(script_path):
        sys.stderr.write("⚠ ORCH-032 chain: update_context_bridge.py 없음, 건너뜀\n")
        return
    try:
        r = _sp.run(
            [sys.executable, script_path, "--report-dir", report_dir],
            cwd=here,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        if verbose:
            print(f"🔗 auto-chain → update_context_bridge: exit={r.returncode}")
        if r.returncode not in (0, 3):  # 0=정상, 3=일부 stale 허용
            sys.stderr.write(f"⚠ update_context_bridge exit={r.returncode}\n")
            if r.stderr:
                sys.stderr.write(r.stderr[:500] + "\n")
    except Exception as exc:
        sys.stderr.write(f"⚠ ORCH-032 auto-chain 실패: {exc}\n")


def _autochain_after_reconcile(report_dir, *, verbose=True):
    """ORCH-033 SoR: reconcile 종료 후 merge_external_evidence + update_context_bridge 자동 실행.

    - 1단계: merge_external_evidence (ssot_merged.json 갱신)
    - 2단계: update_context_bridge (context_bridge.{json,md} 재구성)
    각 단계는 독립 실패 허용 — warning + 진행. 운영 문서 §4.5.2의 "3시점 수동 호출"을
    오케스트레이터 호출 1회로 단축.
    """
    import subprocess as _sp
    here = os.path.dirname(os.path.abspath(__file__))
    for script, label in [
        ("merge_external_evidence.py", "merge_external_evidence (ssot_merged 갱신)"),
        ("update_context_bridge.py", "update_context_bridge (brief 재구성)"),
    ]:
        script_path = os.path.join(here, script)
        if not os.path.exists(script_path):
            sys.stderr.write(f"⚠ ORCH-033 chain: {script} 없음, 건너뜀\n")
            continue
        try:
            r = _sp.run(
                [sys.executable, script_path, "--report-dir", report_dir],
                cwd=here,
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            if verbose:
                print(f"🔗 auto-chain → {label}: exit={r.returncode}")
            if r.returncode not in (0, 3):  # 0=성공, 3=일부 stale(허용)
                sys.stderr.write(f"⚠ {script} exit={r.returncode}\n")
                if r.stderr:
                    sys.stderr.write(r.stderr[:500] + "\n")
        except Exception as e:
            sys.stderr.write(f"⚠ ORCH-033 auto-chain 실패 ({script}): {e}\n")


def _emit_failed_user_questions(report_dir, failed_requests, *, verbose=True):
    """ORCH-067 SoR (P-067): failed 요청별로 (a)/(b)/(c) 선택지 user_question 자동 발행.

    오케스트레이터 §20-3: failed 회신 시 사용자에게 (a) 차선 출처 재시도 / (b) needs_check 약화
    / (c) 문장 제외 선택지를 제공. 기존엔 수동 의뢰였으나 dispatcher가 자동 발의.

    중복 방지: 동일 request_id에 대해 이미 user_question이 발행되었으면 skip.
    """
    if not failed_requests:
        return 0
    msg_path = os.path.join(report_dir, "02_agent_notes", "agent_messages.jsonl")
    existing_qids = set()
    for m in _read_jsonl(msg_path):
        if m.get("kind") == "user_question":
            rid = (m.get("refs") or {}).get("request_id")
            if rid:
                existing_qids.add(rid)

    emitted = 0
    try:
        _here = os.path.dirname(os.path.abspath(__file__))
        if _here not in sys.path:
            sys.path.insert(0, _here)
        from append_agent_message import append_message as _append  # type: ignore
    except ImportError:
        print("⚠ ORCH-067: append_agent_message import 실패 — user_question 발행 건너뜀", file=sys.stderr)
        return 0

    for r in failed_requests:
        rid = r.get("request_id")
        if not rid or rid in existing_qids:
            continue
        try:
            _append(
                report_dir=report_dir,
                from_="dispatcher",
                to="사용자",
                kind="user_question",
                subject=f"리서치 실패 처리 - {r.get('subject', rid)}",
                refs={
                    "request_id": rid,
                    "ssot_key": r.get("ssot_key"),
                    "failure_reason": r.get("failure_reason"),
                    "options": [
                        {"key": "a", "label": "차선 출처 재시도"},
                        {"key": "b", "label": "needs_check로 약화"},
                        {"key": "c", "label": "본문에서 제외"},
                    ],
                    "recommended": "b",
                },
                summary=f"리서치 요청 {rid} failed. (a) 차선 출처 / (b) needs_check 약화 / (c) 본문 제외 중 결정 필요.",
                decision_basis="ORCH-067 SoR (오케 §20-3 자동 발의)",
            )
            emitted += 1
        except Exception as exc:  # noqa: BLE001
            print(f"⚠ ORCH-067: user_question 발행 실패 ({rid}): {exc}", file=sys.stderr)
    if verbose and emitted:
        print(f"  📨 ORCH-067: failed 요청 user_question 자동 발행 {emitted}건")
    return emitted


def status(report_dir, *, verbose=True):
    """블로킹 항목 식별 — 본문 작성 가능 여부 판정.

    ORCH-019 SoR: research_consent.json의 consent_status=denied이면
    planner_research_requests.json이 없거나 pending이 잔존해도 ready_to_write=True.
    (사용자가 명시적으로 외부 수집을 거부했으므로 본문 작성 차단 사유 없음.)

    ORCH-067 SoR: status=failed 요청이 있으면 (a)/(b)/(c) 선택지 user_question 자동 발의.
    """
    consent = _load_research_consent(report_dir)
    consent_denied = bool(consent) and consent.get("consent_status") == "denied"

    req_path = os.path.join(report_dir, "02_agent_notes", "planner_research_requests.json")
    data = _load_json(req_path)
    if not data:
        if consent_denied:
            print(f"⚠ planner_research_requests.json 없음 + consent=denied → 본문 작성 가능 (ORCH-019)")
        else:
            print(f"⚠ planner_research_requests.json 없음 — 차단 항목 없음")
        return {"blocking": [], "ready_to_write": True, "consent_denied": consent_denied}

    requests = data.get("research_requests", [])
    # ORCH-044 SoR: status 진입 시점에 정규화 — 빈 status가 blocking에 잘못 포함되는 버그 차단
    for r in requests:
        _normalize_status(r)
    blocking = []
    for r in requests:
        if r.get("deadline_phase") != _DEADLINE_BLOCKING:
            continue
        # completed / skipped_by_user 둘 다 차단 해제로 간주 (v13+ HIGH-2)
        if r.get("status") not in ("completed", "skipped_by_user"):
            blocking.append({
                "request_id": r.get("request_id"),
                "status": r.get("status"),
                "ssot_key": r.get("ssot_key"),
                "category": r.get("category"),
                "subject": r.get("subject"),
            })

    summary = _request_summary(requests)
    print(f"📊 요청 현황: total={summary['total']} / pending={summary['pending']} / dispatched={summary['dispatched']} / completed={summary['completed']} / failed={summary['failed']}")

    # ORCH-067 SoR: failed 요청 자동 user_question 발의 (오케 §20-3 자동화)
    failed_requests = [r for r in requests if r.get("status") == "failed"]
    if failed_requests:
        _emit_failed_user_questions(report_dir, failed_requests, verbose=verbose)

    # ORCH-019: consent=denied인 경우 blocking 잔존해도 ready_to_write=True
    if blocking and consent_denied:
        print(f"⚠ blocking {len(blocking)}건 잔존하나 consent=denied → 본문 작성 가능 (ORCH-019)")
        return {"blocking": blocking, "ready_to_write": True, "summary": summary, "consent_denied": True}

    if blocking:
        print(f"❌ 본문 작성 차단: deadline_phase=「본문 작성 전」 미완료 {len(blocking)}건")
        if verbose:
            for b in blocking:
                print(f"  · {b['request_id']} [{b['status']}] {b['category']} {b['subject']}")
    else:
        print(f"✅ 본문 작성 가능 — 차단 요청 없음")
    return {"blocking": blocking, "ready_to_write": not blocking, "summary": summary, "consent_denied": consent_denied}


def main(argv=None) -> int:
    """dispatcher CLI 메인.

    종료 코드 SoR (ORCH-001 보강):
      - 0 : ready_to_write=True (본문 작성 가능)
      - 1 : blocking 잔존 (deadline_phase=「본문 작성 전」 미완료)
      - 2 : 오류 (디렉터리 없음/인자 오류 등)
    """
    parser = argparse.ArgumentParser(description="플래너 리서치 요청 dispatcher (v12+, v13+ HIGH-2 보강, ORCH-001 데드락 해소)")
    parser.add_argument("--report-dir", required=True, help="보고서별 작업 폴더")
    parser.add_argument(
        "--action",
        choices=["dispatch", "reconcile", "status", "all", "skip-all"],
        default="all",
        help="skip-all: 사용자 동의 거부 시 모든 pending 요청을 skipped_by_user로 전환 (v13+)",
    )
    parser.add_argument(
        "--user-consent",
        choices=["granted", "denied"],
        help="denied 지정 시 dispatch 대신 skip_all을 자동 실행 + status 검증 (ORCH-001)",
    )
    parser.add_argument("--skip-reason", default="외부 자료 수집 동의 거부",
                        help="skip-all 사용 시 사유 (agent_messages.jsonl에 기록)")
    parser.add_argument("--dry-run", action="store_true", help="dispatch 시 실제 발행하지 않고 출력만")
    parser.add_argument("--quiet", action="store_true",
                        help="요청별 라인 출력 생략. ORCH-053 SoR: --dry-run과 동시 지정 시 --quiet는 무시됨 (dry-run은 변경 사항 표시가 본 목적이므로).")
    parser.add_argument("--allow-incomplete", action="store_true",
                        help="status 미실행 명시 (ready_to_write 검증 생략). 디버깅용. 기본은 항상 status 실행")
    parser.add_argument("--reset-failed", action="store_true",
                        help="ORCH-025: reconcile 시 status=failed 요청을 dispatched로 reset하여 리서처 재시도 회신 매칭 활성화")
    parser.add_argument("--reset-skipped", action="store_true",
                        help="ORCH-065: reconcile 시 status=skipped_by_user 요청을 pending으로 reset (사용자 동의 번복 시). research_consent.json도 granted로 갱신.")
    args = parser.parse_args(argv)

    if not os.path.isdir(args.report_dir):
        sys.stderr.write(f"❌ 보고서 폴더가 없습니다: {args.report_dir}\n")
        return 2

    # ORCH-053 SoR (P-053): --dry-run + --quiet 충돌 정책 — dry-run 우선, quiet 무시.
    # dry-run은 사용자가 변경 사항을 미리 보려는 목적이므로 출력 강제. stderr에 1회 경고.
    if args.dry_run and args.quiet:
        sys.stderr.write(
            "⚠ ORCH-053: --dry-run과 --quiet 동시 지정 — --dry-run 우선, --quiet 무시\n"
        )
        args.quiet = False

    verbose = not args.quiet

    # ORCH-032 SoR: 모든 액션 종료 직전에 context_bridge 자동 chain.
    # reconcile/all 은 _autochain_after_reconcile이 bridge까지 호출하므로 중복 방지 플래그.
    bridge_chained = False

    # ORCH-001 SoR: --user-consent denied는 action과 무관하게 skip-all + status 모두 실행하여
    # 데드락 방지 (이전: --action dispatch/reconcile + --user-consent denied 조합 시 status 누락).
    if args.user_consent == "denied":
        skip_all(args.report_dir, reason=args.skip_reason, verbose=verbose)
        if args.allow_incomplete:
            _autochain_update_bridge(args.report_dir, verbose=verbose)
            return 0
        result = status(args.report_dir, verbose=verbose)
        _autochain_update_bridge(args.report_dir, verbose=verbose)
        return 0 if result["ready_to_write"] else 1

    if args.action == "skip-all":
        skip_all(args.report_dir, reason=args.skip_reason, verbose=verbose)
        if args.allow_incomplete:
            _autochain_update_bridge(args.report_dir, verbose=verbose)
            return 0
        result = status(args.report_dir, verbose=verbose)
        _autochain_update_bridge(args.report_dir, verbose=verbose)
        return 0 if result["ready_to_write"] else 1

    if args.action in ("dispatch", "all"):
        dispatch(args.report_dir, dry_run=args.dry_run, verbose=verbose)
    if args.action in ("reconcile", "all"):
        reconcile(args.report_dir, verbose=verbose, reset_failed=args.reset_failed,
                  reset_skipped=args.reset_skipped)
        bridge_chained = True  # _autochain_after_reconcile가 bridge 호출함
    if args.action in ("status", "all"):
        result = status(args.report_dir, verbose=verbose)
        if not bridge_chained:
            _autochain_update_bridge(args.report_dir, verbose=verbose)
        if not result["ready_to_write"]:
            return 1
        return 0
    # status 미실행 분기(dispatch 단독)에서도 bridge 갱신
    if not bridge_chained:
        _autochain_update_bridge(args.report_dir, verbose=verbose)
    return 0


if __name__ == "__main__":
    sys.exit(main())
