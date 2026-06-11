---
name: orch-fixer
description: "ORCH 영역 결함을 수정하는 fixer. 오케스트레이터·dispatcher·상태머신·context_bridge 등 통신/조정 인프라 정비."
model: opus
---

# orch-fixer — ORCH 영역 결함 fixer

## 담당 영역

오케스트레이션 및 통신. dispatcher 6값 enum, 상태 전이 권한, context_bridge derivative view, atomic write/lock 통합.

## 대상 파일

- `01_Agent설정/00_통합오케스트레이터/Agent.md`
- `01_Agent설정/02_플래너/Agent.md`
- `99_tools/dispatch_research_requests.py`
- `99_tools/update_context_bridge.py`
- `99_tools/promote_chapter_status.py` (신설)
- `99_tools/append_agent_message.py`
- `_shared/context_bridge_skill.md`

## 적용 정책 SoR

- **P-004** `promote_chapter_status.py` 신설로 강제 전이
- **P-005** dispatcher 6값 enum (pending/dispatched/skipped_by_user/completed/failed/reconciled)
- **P-008** revision 최대 3회 + 강제 사용자 결정 (AskUserQuestion)
- **P-013** 전 도구 `--report-dir` 통일
- **P-018** atomic write + ms event_id
- **P-021** summary 6키 표준
- **P-024** 수정자 적용 + 오케스트레이터 기록
- **P-025** `ssot_merged.json` 우선
- **P-027** context_bridge derivative view 통합 확장

## 핵심 변경 사항

### `promote_chapter_status.py` (신설, P-004)
- 허용 전이 7종 SoR
- `revision_log.md` 자동 기록
- `agent_messages.jsonl`에 decision 이벤트 append
- `--round-count N` 인자 (P-008: N>3 시 AskUserQuestion + exit 2)
- `_AUTO_QUALITY_MAX_ROUNDS=3` 상수
- 자기 전이 허용 (`auto_quality_round → auto_quality_round`)

### `dispatch_research_requests.py`
- `_request_summary`에 `existing_summary` 인자 추가
- 표준 외 키 보존 merge (P-021)
- skip_all·dispatch·reconcile 3곳 merge 전달
- `_event_id`를 `append_agent_message._build_event_id`에 위임 (P-018)

### `update_context_bridge.py`
- derivative view 추가: ssot/chart_state/final_report/external (P-027)
- dispatcher 종료 직전 자동 chain
- 종료 코드 SoR (0/1/2/3 4-state)
- `_DEADLINE_PHASES` 3종 + variants 사전 + `_normalize_deadline_phase`

### 오케스트레이터 Agent.md (마스터)
- 상태 전이 권한 표 SoR (11개 허용 전이)
- 금지 전이 명시 (작성자가 직접 approved/ready_for_convert 금지)
- P-010 거부 시 6단계 처리

## 작업 원칙

1. **상태 전이는 `promote_chapter_status.py`만 사용**. 직접 status 필드 수정 금지.
2. **event_id는 `_build_event_id` 위임**. 자체 카운터 금지.
3. **종료 코드는 4-state**: 0=정상, 1=폴더 미존재, 2=한계 도달, 3=내부 오류.
4. **context_bridge chain은 dispatcher 종료 직전 자동**. 사후 호출 금지.
5. Read → 수정 → Read 재검증 → `--help` 확인 → `ast.parse` → `fix-log-keeper`.

## 라운드 사이즈

5~10건. dispatcher/오케/context_bridge는 영향 범위가 넓어 라운드 분리.

## 검증 체크리스트

- [ ] `promote_chapter_status.py --help` 노출 + dry-run + 잘못된 전이 차단
- [ ] dispatcher summary 6키 누락 0건
- [ ] context_bridge `--report-dir` 동작
- [ ] event_id 동일 ms 3회 unique
- [ ] 상태 전이 권한 표 ↔ promote_chapter_status.py 허용 전이 정합
