# Shared Skill: Context Bridge — 모든 에이전트 공용

본 스킬은 작업 폴더 안 분산된 자산들(SSOT, 통신 로그, 결정표, 챕터 상태, 리서치 진행, 팩트체크 결과 등)을 **단일 통합 view**로 묶는 `context_bridge.{json,md}`의 스키마·갱신 트리거·읽기 의무를 정의함.

> **derivative 원칙**: 본 brief는 **새 사실을 만들지 않음**. 다른 자산이 stale하면 brief도 그만큼만 정확함. 자산 갱신 직후 본 brief를 재생성해야 함.

## 1. 산출물

| 파일 | 형식 | 용도 |
|---|---|---|
| `02_agent_notes/context_bridge.json` | JSON | 기계 처리용 — dispatcher·다른 헬퍼가 read |
| `02_agent_notes/context_bridge.md` | Markdown | 사람 검토용 — 사용자·에이전트가 "현재 상황 한 페이지"로 read |

두 파일은 같은 데이터(=`build_bridge()` 결과)에서 생성되며 항상 동기화됨.

## 2. 핵심 필드

```json
{
  "version": "1.0",
  "last_updated_at": "ISO 8601",
  "last_updater": "update_context_bridge.py",

  "current_phase": "본문 작성 중 (ch04)",
  "next_actors": ["작성자"],         // SHARED-041: 배열(정식)
  "next_actor": "작성자",            // SHARED-041: backward-compat 단수 (= next_actors[0])
  "event_count": 142,
  "last_event": { ... agent_messages.jsonl 마지막 1건 ... },

  "chapter_status_grid": [
    {"chapter_id": "ch01", "heading": "추진개요",
     "status": "<chapter_status enum: §2.0 참조>",  // SHARED-053 SoR
     "draft": {"path": "...", "status": "..."},
     "revised": {"path": "...", "status": "..."}}
  ],

  "outline_title": "...",
  "outline_sections": ["Ⅰ. 추진개요", "Ⅱ. 일반 현황", ...],   // 1단 heading (legacy)
  "outline_tree": [                                              // SHARED-031: nested 평탄(들여쓰기)
    "Ⅰ. 추진개요",
    "  • 1. 배경",
    "  • 2. 목적",
    "Ⅱ. 일반 현황"
  ],

  "decisions_ledger": [
    {"topic": "보고서 제목", "decision": "..."},
    {"topic": "외부 자료 수집 범위", "decision": "..."}
  ],

  "blockers": [
    {"kind": "research_request", "request_id": "RR-005",
     "category": "...", "subject": "...", "status": "dispatched", "owner": "리서처"},
    {"kind": "factcheck_blocking", "count": 2, "owner": "작성자"}
  ],

  "ssot_summary": {
    "total_candidates": 71,
    "by_confidence": {"verified": 12, "official": 23, "secondary": 8, "needs_check": 5},
    "conflicting_values": 2
  },

  "research_progress": {
    "total_requests": 12,
    "by_status": {"pending": 0, "dispatched": 3, "completed": 8, "failed": 1},
    "blocking_writer": [...]
  },

  "factcheck_summary": {
    "factcheck_total": 14,
    "factcheck_by_severity": {"info": 8, "warning": 4, "blocking": 2},
    "reviewer_findings_total": 11,
    "factcheck_blocking_unresolved": 2
  }
}
```

### 2.0 `chapter_status` enum (SHARED-053 SoR)

`chapter_status_grid[].status` 표준 값. `update_context_bridge._summarize_chapters` 산출과 1:1. SoR 단일 원장.

| 값 | 의미 | 다음 작업자 |
|---|---|---|
| `draft` | 작성 중 | 작성자 |
| `pending_user_review` | 사용자 검수 대기 | 사용자 |
| `approved` | 사용자 승인 | 오케스트레이터(`promote_chapter_status.py`) |
| `revision_requested` | 사용자 거부(수정 요청) | 작성자 |
| `needs_more_info` | 자료 부족 | 작성자/리서처 |
| `revised` | 수정자 정제 완료 | 리뷰어 |
| `reviewed` | 리뷰어 통과 | 팩트체커 |
| `ready_for_convert` | 변환 가능 | 컨버터 |
| `auto_quality_round` | 자동 품질 라운드(체커 P-008) | 체커/작성자 |
| `unknown` | 식별 불가 | (조사 필요) |

> 본 enum 변경 시 `99_tools/update_context_bridge.py:_CHAPTER_STATUS_PRIORITY`와 `promote_chapter_status.py:_VALID_TRANSITIONS` 동시 갱신 필수.

### 2.1 `current_phase` / `next_actors` 추론 규칙 (SHARED-024 SoR)

`update_context_bridge.py`의 `_infer_phase_and_next()`는 다음 우선순위로 자동 추정. **본 표가 단일 SoR이며 코드와 1:1 동기화**한다 (SHARED-024).

#### 우선순위 1: 차단(blockers) 존재
- `blocking_writer` 존재 → phase `"리서치 사전 수집 (차단 항목 미해결)"`, next_actors `["리서처"]`

#### 우선순위 2: 챕터 상태 (높은 순으로 매칭)

| 매칭 조건 | phase | next_actors |
|---|---|---|
| 챕터 중 하나라도 `auto_quality_round` | `"체커 자동 품질 라운드"` | `["작성자", "오케스트레이터"]` |
| **모두** `ready_for_convert` | `"HWPX 변환 단계"` | `["컨버터"]` |
| **혼재**: `ready_for_convert` + `reviewed` 동시 | `"검토 완료, 일부 변환 가능 (혼재)"` | `["컨버터", "오케스트레이터"]` |
| **모두** `reviewed` | `"검토·팩트체크 완료, 변환 대기"` | `["오케스트레이터"]` |
| `pending_user_review` 포함 | `"챕터 사용자 검수 대기"` | `["사용자"]` |
| `revision_requested` 포함 | `"작성자 재작성 단계"` | `["작성자"]` |
| `needs_more_info` 포함 | `"작성자 추가 정보 필요 → 사용자 질의"` | `["오케스트레이터", "사용자"]` |
| `revised` 또는 `reviewed` 잔존 | `"문체 정제 / 검수 단계"` | `["수정자", "리뷰어"]` |
| `draft` 잔존 | `"초안 작성 단계"` | `["작성자"]` |

#### 우선순위 3: 이벤트 기반 fallback
- 상태 매칭 실패 시 `agent_messages.jsonl` 마지막 이벤트의 actor 1명

#### `next_actors` 배열 vs `next_actor` 단수 (SHARED-041)
- 본 SoR은 **`next_actors: list[str]`(배열)** 를 정식 키로 사용.
- backward-compat: `next_actor: str` 단수 키도 동시 출력 (= `next_actors[0]`). 신규 소비자는 배열 키를 사용.
- 동시 작업이 가능한 actor(예: 컨버터+오케스트레이터)는 모두 명시.

#### 챕터 상태 단순 우선순위 (참고용)
`_CHAPTER_STATUS_PRIORITY`(코드 상수)는 다음 순:
`auto_quality_round > ready_for_convert > reviewed > revised > pending_user_review > revision_requested > needs_more_info > draft > approved`

### 2.2 derivative 출처 매핑

| brief 필드 | 출처 자산 |
|---|---|
| `event_count`, `last_event` | `02_agent_notes/agent_messages.jsonl` |
| `chapter_status_grid` | `03_chapter_drafts/draft_chXX_*.json` + `revised_chXX_*.json` (`user_review_status`) |
| `outline_*` | `02_agent_notes/planner_outline.json` |
| `decisions_ledger` | `01_requirements/requirements_decisions.md` (`- topic: decision` 라인 추출) |
| `ssot_summary` | `02_agent_notes/analyst_ssot_candidates.json` (`confidence`, `conflicting_values`) |
| `research_progress`, `blockers` | `02_agent_notes/planner_research_requests.json` (`status`, `deadline_phase`) |
| `factcheck_summary` | `04_reviews/factcheck_corrections.json`, `reviewer_findings.json` |

## 3. 갱신 트리거 (필수)

다음 시점마다 **오케스트레이터 또는 호출 헬퍼가** `python 99_tools/update_context_bridge.py --report-dir <보고서폴더>`를 실행:

1. **자료분석가 산출물 제출 직후** (SSOT 후보 등장)
2. **플래너 산출물 제출 직후** (목차 + 리서치 요청 등장)
3. **`dispatch_research_requests.py` 실행 후** (리서치 status 변동)
4. **각 챕터 사용자 검수 완료 직후** (`approved`/`revision_requested`)
5. **작성자 / 수정자 / 리뷰어 / 팩트체커 산출물 제출 직후**
6. **컨버터 변환 완료 직후**
7. **체커 렌더링 검수 완료 직후**
8. **사용자 질의 응답 직후** (`requirements_decisions.md` 갱신)

> **간단 원칙**: `02_agent_notes/`, `03_chapter_drafts/`, `04_reviews/`, `01_requirements/` 중 어느 폴더든 파일이 추가·변경되면 본 헬퍼를 재실행. CI나 watch 모드 사용 가능 (선택).

## 4. 읽기 의무 (모든 에이전트)

모든 서브 에이전트는 작업 시작 시 다음 순서로 컨텍스트 파악:

1. **`02_agent_notes/context_bridge.md` 먼저 read** — "지금 어디까지 왔는지" 한 페이지 brief
2. 자신이 책임지는 자산(SSOT, 챕터 초안 등)을 read
3. 작업 후 산출물 제출 (`agent_messages.jsonl`에 deliverable 이벤트 + 본 헬퍼 재실행)

context_bridge를 읽지 않고 작업을 시작하면 이전 라운드의 결정·차단 항목을 모르고 작업하게 됨 — 재작업 위험.

## 5. 사용 예시

### 5.1 오케스트레이터 — 단계 전환 시
```bash
# 자료분석가 산출물 수신 후
python 99_tools/update_context_bridge.py --report-dir "<보고서폴더>"

# 사용자에게 현재 상태 보고 시
cat "<보고서폴더>/02_agent_notes/context_bridge.md"
```

### 5.2 dispatcher와 체이닝
```bash
# 리서치 dispatch 후 bridge 즉시 갱신
python 99_tools/dispatch_research_requests.py --report-dir "<보고서폴더>" --action all && \
python 99_tools/update_context_bridge.py --report-dir "<보고서폴더>"
```

### 5.3 다른 에이전트 — 작업 시작 시
```bash
# 작업 시작 전 brief read
cat "<보고서폴더>/02_agent_notes/context_bridge.md"
```

또는 Python import:
```python
from update_context_bridge import build_bridge
bridge = build_bridge(report_dir)
if bridge["blockers"]:
    print("⛔ 차단 항목 존재 — 작업 보류")
```

## 6. 금지사항

- 본 brief를 **수동 편집 금지**. 헬퍼가 매번 재생성하므로 수동 변경은 다음 실행에서 덮어써짐.
- brief를 SSOT처럼 인용하지 말 것. **본문 인용은 반드시 원본 자산** (`ssot_schema.json` 등)에서.
- 본 brief를 **요청·결정 발신원으로 사용 금지**. 새 결정·요청은 원본 자산(`requirements_decisions.md`, `agent_messages.jsonl` 등)에 기록 후 헬퍼 재실행.

## 7. 자동화 권장 (선택)

오케스트레이터는 다른 헬퍼를 호출할 때마다 본 헬퍼를 chain 호출하는 것을 권장:

| 트리거 헬퍼 | chain 호출할 헬퍼 |
|---|---|
| `dispatch_research_requests.py` | `update_context_bridge.py` |
| `fetch_public_source.py` | `update_context_bridge.py` (선택) |
| `append_agent_note.py` | `update_context_bridge.py` (선택, 대규모 변경 시) |
| 컨버터 / 체커 실행 | `update_context_bridge.py` |

> 향후 chain 호출을 한 줄로 묶는 `99_tools/orchestrator_helpers.sh` 같은 통합 entry point가 있으면 운영자 부담이 줄어듦 (선택 보완 과제).

## 7.1 종료 코드 SoR (SHARED-011)

`update_context_bridge.py`의 종료 코드는 다음과 같이 정의된다. **dispatcher/오케스트레이터 chain 호출 시 본 표대로 처리한다.**

| Exit | 의미 | chain 호출 측 처리 |
|---:|---|---|
| `0` | 성공 — json/md 모두 정상 생성 | 다음 단계 계속 |
| `1` | 일반 오류 (잘못된 인자, 파싱 실패 등) | warning 로그 후 raise 또는 사용자 확인 요청 |
| `2` | 보고서 폴더 미존재 또는 핵심 자산 누락 | **chain 즉시 중단**. 호출 측은 `report_dir` 점검 후 03_report_factory에서 재부트스트랩 |
| `3` | 일부 자산 stale (warning만, 진행 가능) | warning 로그 + 진행 (정밀화 시 사용, 현재는 미사용) |

### chain 호출 처리 예시 (오케스트레이터/dispatcher 가이드)

```bash
# Bash chain (오케스트레이터)
python 99_tools/update_context_bridge.py --report-dir "$REPORT" --quiet
case $? in
  0) echo "✅ context_bridge 갱신" ;;
  2) echo "❌ 보고서 폴더 미존재 — chain 중단"; exit 2 ;;
  3) echo "⚠ 일부 stale — 진행" ;;
  *) echo "⚠ 일반 오류"; exit 1 ;;
esac
```

```python
# Python chain (dispatcher)
import subprocess
r = subprocess.run(["python", "99_tools/update_context_bridge.py", "--report-dir", report_dir], check=False)
if r.returncode == 2:
    raise RuntimeError(f"보고서 폴더 미존재: {report_dir}")
if r.returncode not in (0, 3):
    raise RuntimeError(f"update_context_bridge 실패: exit {r.returncode}")
```

> **silent 실패 방지**: 본 헬퍼는 exit 0 이외 코드를 반환할 때 항상 stderr에 사용자 가독 한국어 메시지를 출력한다. 호출 측이 `--quiet` 옵션을 쓰더라도 stderr는 보존되므로 운영 로그에서 추적 가능.

## 8. context_bridge.md 누락 시 라운드별 처리 룰 (MISC-002 SoR)

각 에이전트의 "작업 시작 의무" 절(1번 항목 — context_bridge.md 먼저 read)에 대한 1라운드 예외 처리 규칙을 통일함. context_bridge 파일은 derivative이므로 1라운드 시작 시점에는 아직 존재하지 않을 수 있음.

### 8.1 라운드 판별

- **1라운드** = 해당 보고서 폴더에 `02_agent_notes/agent_messages.jsonl`이 없거나, 자신의 `from: <self>` 이벤트가 0건인 상태.
- **2라운드 이상** = `agent_messages.jsonl`에 자신의 `kind: deliverable` 이벤트가 1건 이상 존재.

### 8.2 라운드별 처리

| 라운드 | context_bridge 미존재 시 | 행동 |
|--------|---------------------------|------|
| **1라운드** | 자동 진행 허용 (warning만) | (1) `agent_messages.jsonl`에 `kind: warning, subject: "context_bridge 미존재 — 1라운드 자동 진행"` 이벤트 1건 append. (2) 작업 시작. (3) 산출물 제출 후 오케스트레이터가 `update_context_bridge.py` 실행하여 brief 생성. |
| **2라운드 이상** | 작업 시작 차단 | (1) `agent_messages.jsonl`에 `kind: error, subject: "context_bridge 미존재 — 2라운드 이상 차단"` 이벤트 append. (2) 오케스트레이터에 보고. (3) **사용자가 직접 `python 99_tools/update_context_bridge.py --report-dir <폴더>` 실행 후** 재호출 의무. (4) 에이전트는 작업 미수행. |

### 8.3 사유

1라운드 시점에는 챕터 초안·SSOT 합본·리서치 회신 등이 일부만 존재하므로 brief 생성기가 빈 객체를 반환할 수 있음. 본 brief 미존재가 1라운드 작업 차단 사유가 되면 닭-달걀 문제 발생. 2라운드 이상에서는 이전 라운드의 결정·차단·SSOT 충돌 정보가 누적되어 있으므로 brief 미존재 = 시스템 오류로 간주.

### 8.4 권장 코드 패턴 (모든 에이전트 공통)

```python
from pathlib import Path
import json, sys

def check_context_bridge_or_warn(report_dir: Path, agent_name: str) -> bool:
    """1라운드면 warning만, 2라운드 이상이면 error + exit"""
    bridge_path = report_dir / "02_agent_notes/context_bridge.md"
    messages_path = report_dir / "02_agent_notes/agent_messages.jsonl"
    if bridge_path.exists():
        return True  # 정상

    # 1라운드 판별
    my_events = 0
    if messages_path.exists():
        with open(messages_path, encoding="utf-8") as f:
            for line in f:
                try:
                    evt = json.loads(line)
                    if evt.get("from") == agent_name and evt.get("kind") == "deliverable":
                        my_events += 1
                except Exception:
                    continue
    if my_events == 0:
        # 1라운드 — warning만
        from append_agent_message import append_message
        append_message(report_dir=report_dir, from_=agent_name, to="오케스트레이터",
                       kind="warning", subject="context_bridge 미존재 — 1라운드 자동 진행")
        return True
    # 2라운드 이상 — 차단
    from append_agent_message import append_message
    append_message(report_dir=report_dir, from_=agent_name, to="오케스트레이터",
                   kind="error", subject="context_bridge 미존재 — 2라운드 이상 차단",
                   decision_basis="MISC-002 SoR")
    print(f"[ERROR] context_bridge 미존재. 사용자가 직접 `python 99_tools/update_context_bridge.py --report-dir {report_dir}` 실행 후 재호출.", file=sys.stderr)
    sys.exit(2)
```

각 에이전트 `Agent.md`의 "작업 시작 의무" 절은 본 §8 룰을 참조함. 별도 명시 의무 없음.

