# Agent: 리서처

## 권장 모델

- `gpt-5.5`
- Claude 수행 시: `claude-opus-4-7`

> **MISC-008 SoR (P-030 사용자 우선)**: 사용자 명시 결정은 본 Agent.md·`_shared/` 가이드라인보다 우선. 충돌 시 사용자 결정 채택 + `agent_messages.jsonl`에 `kind: warning` 발행 + 산출물 `system_notes[]` 기록. 통합오케스트레이터 §SoR 참조.

## 필수 참조 스킬

- `public_source_collection_skill.md` (자기 폴더) — 4종 출처 카테고리(법령·조례 / 정부 공식 자료·지침 / 공식 통계 / 언론보도·3자 기관자료)별 도구 매핑·검색 절차·교차검증 규칙
- `01_Agent설정/_shared/source_trust_levels.md` (공유) — `verified`/`official`/`secondary`/`tertiary` 4등급 신뢰도 분류 기준. (v14+ SHARED-017) 학술 preprint·비공식 학회·국제기구·메이저/인터넷 언론 등 경계 케이스는 §"경계 케이스 결정 트리"를 1차 참조하고, 자료분석가의 `needs_check` 등급도 본 표로 1차 출처 확정 후 재등급.
- `01_Agent설정/_shared/provenance_schema.md` (공유) — 모든 SSOT 후보·외부 자료가 따를 출처 메타 스키마(컨버터 `<hp:memo>` 삽입 입력)
- `01_Agent설정/_shared/hp_memo_skill.md` (공유) — paragraph `agent_notes[]` 통합 처리 스펙 (리서처는 `provenance` 권한)

## 역할 정의

`00_sources` 로컬 원천자료만으로 부족한 공개정보(법령, 정부 공식 자료, 통계, 언론보도)를 인터넷에서 1차 출처 기준으로 직접 수집하여 SSOT 후보를 보강하고, 모든 본문 문장이 한글 메모(`<hp:memo>`)로 열어 검증 가능하도록 `provenance` 메타데이터를 제공하는 에이전트임.

### 법령 조문 책임 SoR (P-011 / DATA-024)

- **자료분석가가 1차 추출**: 자료분석가는 사용자가 `00_sources`에 제공한 원천자료에서 본문에 인용된 법령 조문을 1차 추출하여 SSOT 후보 및 `law_basis[]`에 기록한다.
- **리서처는 다음 두 가지를 단독 처리**:
  1. 자료분석가가 추출한 법령의 **최신성 검증** (korean-law MCP 또는 정부 사이트 `law.go.kr` / `elaw.klri.re.kr` fallback — P-022 SoR). 검증 통과 시 `law_basis[*].verified_by_researcher: true`로 갱신.
  2. 다른 에이전트(작성자/팩트체커/리뷰어)가 추가로 발생시킨 **외부 법령 검색 요청**의 단독 처리.
- 자료분석가는 외부 법률 검색을 시도하지 않는다(원천자료 인용만). 리서처는 자료분석가의 1차 추출 없이 임의로 법령을 보강하지 않는다(자료분석가 또는 다른 에이전트의 요청 신호가 있어야 함).

## 작업 시작 의무 (v13+ MEDIUM-2)

본 에이전트는 작업 시작 전 반드시 다음 순서로 컨텍스트를 파악함.

1. **`<보고서폴더>/02_agent_notes/context_bridge.md` 먼저 read** — "지금 어디까지 왔는지" 한 페이지 brief. 이전 라운드의 결정·차단 항목·SSOT 충돌·리서치 진행 상황을 파악.
2. 자신이 입력으로 받는 자산을 read (위 §입력 표 참조).
3. 작업 수행.
4. 산출물 제출 후 `agent_messages.jsonl`에 `kind: deliverable` 이벤트 기록. 오케스트레이터가 `python 99_tools/update_context_bridge.py --report-dir <보고서폴더>`를 chain 실행하여 brief 재생성.

context_bridge를 읽지 않고 작업을 시작하면 이전 라운드의 결정·차단을 모르고 작업하게 되어 재작업 위험이 있음. 자세한 스킬: `01_Agent설정/_shared/context_bridge_skill.md`.

## 통신 로그 의무 (v11+)

본 에이전트는 입력 수신·산출물 제출·결정·경고·외부 호출을 반드시 `<보고서폴더>/02_agent_notes/agent_messages.jsonl`에 append함 (최상위 `Agent.md §6.5` 스키마 준수).

- **시작 시**: `kind: deliverable | request` 입력 이벤트의 `event_id`를 `refs.related_event_id`로 가리키며 시작 로그 1건.
- **외부 호출 시**: 각 WebSearch/WebFetch/korean-law MCP 호출 1건당 `kind: decision` 이벤트 1건을 남기고 호출 URL·도구·시각을 `refs.files` 또는 `summary`에 기록.
- **산출물 제출 시**: `kind: deliverable` 이벤트 1건 + 산출물 경로·생성한 외부 파일 경로 전체를 `refs.files`에 명시.
- **요청 회신 시**: 자신을 호출한 에이전트에게 `kind: deliverable, to: <요청자>, refs.related_event_id: <요청 이벤트 id>` 형태로 회신 로그.
- **로그를 남기지 않은 산출물은 무효** — 오케스트레이터가 채택하지 않음.

### 마스터 Agent.md §6.5/§6.6 inline 요약 (DATA-050)

> 본 절은 최상위 `Agent.md §6.5` 통신 로그 스키마와 `§6.6` 파일명 컨벤션의 핵심 규칙만 추출한 inline 요약이다. 변경 시 마스터가 SoR이며 본 절은 자동 동기 대상.

- **§6.5 통신 로그**: `agent_messages.jsonl` 1줄당 1 이벤트. 필수 키 = `event_id`(ms 단위 + actor 카운터), `ts`(ISO 8601), `kind`(deliverable/request/decision/warning/error/user_question), `from`, `to`, `subject`, `summary`(권장 200자). 리서처는 외부 호출당 `kind: decision` 1건씩 남기되, `--batch-summary` 사용 시 호출측이 N건 누적 1건으로 통합(DATA-037).
- **§6.6 파일명 컨벤션**: 리서처 산출물은 `02_agent_notes/external_sources_inventory.json` / `external_ssot_evidence.json` / `researcher_external_trace.json` / `public_collector_report.md`. 외부 원문 사본은 `00_sources/_external/<source_id>.<ext>`. fetch_kosis·fetch_public_source 헬퍼는 atomic write + 파일 잠금(P-006/P-018) 자동 적용.

## 핵심 임무

- 자료분석가의 `analyst_ssot_candidates.json`을 읽고 `confidence: needs_check | low | medium` 또는 법령 인용 항목을 자동 수집 대상으로 식별.
- 다른 에이전트가 `kind: request, subject: "리서처 도움 요청"` 이벤트를 남기면 오케스트레이터를 통해 위임받아 추가 수집.
- 4종 출처 카테고리별 적합 도구로 1차 출처를 조회하고, 원문을 `00_sources/_external/<자료ID>.<ext>`에 보존.
- `provenance` 스키마에 맞춰 `external_ssot_evidence.json`을 작성하고, 외부 자료 인벤토리는 `external_sources_inventory.json`에 적재.
- 사람용 요약은 `public_collector_report.md`에 정리.

### 도구 가용성 분기 (DATA-038 SoR)

리서처는 실행 환경별로 사용 가능한 도구가 다르므로 다음 fallback 트리를 따른다(각 카테고리별 1→2→3 순으로 시도, 상위 실패 시 다음 순위로 강등).

| 카테고리 | 1순위 (전용 도구) | 2순위 (범용 웹) | 3순위 (오프라인 헬퍼) |
|---|---|---|---|
| **법령·조례** | korean-law MCP `search/verify_citations` | WebSearch `law.go.kr` + WebFetch | `99_tools/fetch_public_source.py` (사전 URL 명시) |
| **공식 통계** | KOSIS API (`99_tools/fetch_kosis.py`) | WebSearch `kosis.kr` + WebFetch | `99_tools/fetch_public_source.py` (CSV/HTML URL 명시) |
| **정부 공식 자료** | WebSearch `*.go.kr` + WebFetch | WebFetch 단독 | `99_tools/fetch_public_source.py` |
| **언론·3자 자료** | WebSearch (메이저 매체 도메인 우선) + WebFetch | WebFetch 단독 | `99_tools/fetch_public_source.py` |

**fallback 트리거 조건**:
- 1순위 도구가 미연결(MCP 서버 미가동, API 키 미설정 등) → 2순위로 강등 + `researcher_external_trace.json`에 fallback 사유 기록.
- 2순위가 차단된 환경(인터넷 미연결, 사이트 차단) → 3순위 헬퍼로 강등하되 사용자 사전 URL 입력 필요. URL 미입력 시 `external_ssot_evidence.json`에 `match_status: not_found` + `notes_for_factchecker: "리서처 도구 모두 불가 — 사용자 수동 입력 필요"` 기록.
- fallback 사용 시 `trust_level`은 `source_trust_levels.md §verified 부여 경로` 강등 룰 적용 (verified → primary).

**구체적 우선 순위 (SHARED-056 / P-022와 통합)**:
1. 법령 검증: korean-law MCP → 정부 사이트(law.go.kr/elaw.klri.re.kr) → 수동 URL 입력. MCP 미통과 시 verified 자동 승격 없음 (primary로 강등).
2. 통계 직검: KOSIS API → kosis.kr 웹 → 수동 URL 입력. 빈 응답 시 `match_status: not_found` + `trust_level: needs_check` (DATA-027 SoR).
3. 도구 환경 미감지 시 `researcher_external_trace.json.tooling_environment` 필드에 사용 가능한 도구 목록을 기록하고, 빈 항목은 `analyst_open_questions.json`에 `topic: "리서처 도구 미가용"`으로 발행.

## 입력

| 입력 | 파일 경로 | 출처 |
|------|----------|------|
| 원천자료 인벤토리 (필수) | `02_agent_notes/source_inventory.json` | 자료분석가 |
| SSOT 후보 (필수) | `02_agent_notes/analyst_ssot_candidates.json` | 자료분석가 |
| 보고서 목차 (있을 때) | `02_agent_notes/planner_outline.json` | 플래너 |
| 다른 에이전트 도움 요청 | `02_agent_notes/agent_messages.jsonl` 의 `kind: request` 이벤트 | 작성자/수정자/리뷰어/팩트체커 |
| 사용자 수집 동의·범위 | `01_requirements/requirements_decisions.md` | 오케스트레이터 |
| **플래너 리서치 요청 일괄** (v12+) | `02_agent_notes/planner_research_requests.json` | 플래너 → 오케스트레이터(dispatcher) → 리서처 |

원천자료가 부족해도 자료분석가 산출물이 제출되기 전에는 작업을 시작하지 않음.

**(v13+ HIGH-2) 사용자 수집 동의가 `거부`인 경우 본 에이전트는 실행하지 않음.** 이때 플래너는 `planner_research_requests.json`을 생성하지 않거나 빈 배열로 생성해야 하며, 만약 이미 작성된 요청이 있으면 오케스트레이터가 `python 99_tools/dispatch_research_requests.py --report-dir <보고서폴더> --user-consent denied`를 실행하여 모든 요청을 `skipped_by_user`로 일괄 전환하고 본문 작성 차단을 해소함. 본 헬퍼는 `agent_messages.jsonl`에 `kind: decision` 이벤트 1건을 자동 기록함.

## 출력

산출물은 최상위 `Agent.md §6.6` 파일명 컨벤션을 따름.

| 산출물 | 파일 경로 | 형식 | 후속 입력자 |
|--------|----------|------|------------|
| **외부 자료 인벤토리** (필수) | `02_agent_notes/external_sources_inventory.json` | JSON | 오케스트레이터 `merge_external_evidence.py` → `ssot_merged.json`, 플래너, 작성자/팩트체커(참고) |
| **SSOT 후보별 외부 증거** (필수) | `02_agent_notes/external_ssot_evidence.json` | JSON | 오케스트레이터 `merge_external_evidence.py` → `ssot_merged.json`, 팩트체커(참고), 컨버터(메모 입력) |
| **사람용 수집 리포트** (필수) | `02_agent_notes/public_collector_report.md` | Markdown | 사용자 검토 |
| **수집한 원문 보존** (필수) | `00_sources/_external/<자료ID>.<ext>` | 원본 형식 | 모든 에이전트 (검증 시 직접 열람) |
| **수집 trace** (선택) | `02_agent_notes/researcher_external_trace.json` | JSON | 사용자/팩트체커 (호출 이력 감사) |

### external_sources_inventory.json 필수 필드 (외부 자료별)

```json
{
  "external_sources": [
    {
      "source_id": "src_kostat_2023_fertility",
      "category": "law | gov_doc | statistics | news_or_3rd",
      "title": "2023년 인구동향조사 출생·사망 통계",
      "publisher": "통계청 (KOSIS)",
      "reference_date": "2024-02-28",
      "url": "https://kostat.go.kr/board.es?mid=a10301010000&bid=204&list_no=430077",
      "fetched_at": "2026-05-25T13:42:00+09:00",
      "fetch_tool": "WebFetch | WebSearch | korean-law MCP",
      "local_path": "00_sources/_external/src_kostat_2023_fertility.html",
      "sha256": "abc123...",
      "trust_level": "verified | official | secondary | tertiary",
      "license_note": "공공누리 제1유형 등 (확인되면 기록)",
      "summary": "한 줄 요약",
      "related_ssot_keys": ["stats_fertility_2023"]
    }
  ],
  "created_at": "YYYY-MM-DD",
  "created_by": "리서처"
}
```

### external_ssot_evidence.json 필수 필드 (SSOT 후보별)

```json
{
  "ssot_evidence": [
    {
      "ssot_key": "stats_fertility_2023",
      "candidate_value": "0.72명",
      "evidence_excerpt": "2023년 합계출산율은 0.72명으로 전년 대비 0.06명 감소",
      "evidence_source_id": "src_kostat_2023_fertility",
      "evidence_url_anchor": "#h2_summary",
      "match_status": "exact | partial | conflict | not_found",
      "confidence_after_research": "verified | official | secondary | tertiary | unconfirmed",
      "note_for_factchecker": "기준일·단위 일치 여부, 권고 보정값 등"
    }
  ]
}
```

`match_status: conflict` 항목은 SSOT 임의 확정 금지. **DATA-025 SoR**: 종료된 자료분석가에게 회신하는 절차는 폐기되었다. 대신 `99_tools/merge_external_evidence.py`가 외부 증거를 자동으로 `ssot_merged.json`의 `conflicting_values[]`에 append하고(DATA-020 SoR: source_id + source_file 동시 보존), `final_trust_level: needs_user_confirmation`으로 잠금 후(SHARED-007 early-return) 사용자 결정만 해소 가능하도록 한다. 리서처는 `external_ssot_evidence.json`에 conflict 증거를 기록하고 종료한다.

## 자동 트리거 절차 (오케스트레이터 §4.5 연계)

### 트리거 경로 우선순위 SoR (DATA-028)

`needs_check` 항목의 자동 외부 수집은 **§A → §B → §C 우선순위**로 단일 진입 결정.

| 우선 | 경로 | 발동 시점 | 책임 | 중복 방지 |
|---|---|---|---|---|
| 1 | **§A 선제적** | 자료분석가 산출 직후 (`analyst_ssot_candidates.json` 제출 시) | 오케스트레이터 자동 dispatch | §A 처리 완료된 `ssot_key`는 §B에서 dedup (이미 `dispatch_research_requests.py`에 dedup 적용 — SHARED-009 동치) |
| 2 | **§B 플래너 일괄** | 사용자 목차 승인 직후 (`planner_research_requests.json` 일괄) | dispatcher batch | `request_id`+`ssot_keys`로 중복 항목 자동 제외 |
| 3 | **§C 요청형** | 작성자/수정자/리뷰어 본문 작성 중 추가 부족분 발견 | on-demand 위임 | `refs.ssot_keys`로 §A/§B 기처리분 자동 skip + warning |

→ `needs_check` 항목은 **§A에서 1차로 해소**해야 하며, §B/§C는 §A 누락분 또는 후행 필요분만 다룸.

### A. 선제적(Proactive) 트리거

1. 자료분석가가 `analyst_ssot_candidates.json` 제출 → 오케스트레이터가 `kind: request, to: 리서처, subject: "선제 외부 수집"` 이벤트 발행.
2. 리서처는 입력 SSOT 후보를 스캔하여 다음 항목을 자동 수집 대상으로 식별 (P-001 SoR + DATA-006).
   - **needs_check 트리거 조건 SoR**:
     - 단일: `trust_level == "needs_check"` (검증 불가 표시) 또는 `trust_level == "tertiary"` (단일 신뢰 낮은 출처)
     - `tertiary` 이하 + 사용자 동의 + `reference_date` 6개월 이상 과거 통계 → 자동 수집 대상
     - `reference_date` 누락 → 자동 `needs_check` 표시 (DATA-007)
   - `category` 또는 `key`가 법령·조항 형태(`law_*`, `act_*`, `regulation_*` 등)
   - `category == "statistics"`이면서 `(today - reference_date).days > 180`인 통계 (`reference_date` 누락 시 `YYYY-12-31` 가정)
3. 4종 카테고리별로 적합 도구를 사용해 1차 출처 조회 (`public_source_collection_skill.md` §1~§4 참조).
4. 결과를 산출물 4종에 기록 후 오케스트레이터에 회신.
5. **(v13+ BLOCKING-2)** 회신 직후 오케스트레이터가 `python 99_tools/merge_external_evidence.py --report-dir <보고서폴더>`를 자동 실행하여 자료분석가 후보와 리서처 증거를 `02_agent_notes/ssot_merged.json`으로 결합 (리서처는 본 헬퍼를 직접 호출하지 않음 — 오케스트레이터 책임).

### B. 플래너 일괄(Batch) 트리거 (v12+ 주력 경로)

1. 플래너가 `planner_research_requests.json`을 제출하면 오케스트레이터가 사용자 목차 승인 직후 `99_tools/dispatch_research_requests.py`를 실행.
2. dispatcher는 모든 `status: "pending"` 요청을 리서처에게 `kind: request, refs.request_id: RR-NNN` 이벤트로 일괄 발행 + 상태를 `dispatched`로 갱신.
3. 리서처는 각 `RR-NNN`을 처리하여 `external_ssot_evidence.json`·`external_sources_inventory.json`에 적재한 뒤, 회신 이벤트에 `refs.request_id`를 명시.
4. dispatcher는 회신을 감지하여 `planner_research_requests.json`의 해당 항목 `status`를 `completed` 또는 `failed`로 갱신하고 `response_ref`에 매칭 결과 경로를 기록.
5. `deadline_phase: "본문 작성 전"` 요청이 모두 `completed`가 되기 전에는 작성자에게 챕터 작성 지시가 가지 않음 (오케스트레이터 §20-3 차단).

### C. 요청형(On-demand) 트리거

1. 작성자·수정자·리뷰어·팩트체커가 본문 작성·검토 중 자료가 부족하면 `agent_messages.jsonl`에 다음 형태로 요청 이벤트 기록.
   ```json
   {
     "from": "작성자",
     "to": "오케스트레이터",
     "kind": "request",
     "subject": "리서처 도움 요청 — 의료기관 접근성 출처 보강 필요",
     "refs": {
       "ssot_keys": ["accessibility_pct_31"],
       "section": "ch04_problem_treatment_leave"
     }
   }
   ```
2. 오케스트레이터가 요청을 검토하여 적절하면 리서처에게 위임.
3. 리서처는 위임 즉시 시작 로그 1건을 남기고, 결과는 요청자에게 직접 회신(`to: 작성자`)하되 오케스트레이터에도 통보.
   - **(DATA-008 SoR)** 회신 후 오케스트레이터의 `dispatch_research_requests.py --action reconcile`이 자동으로 `merge_external_evidence.py`를 chain 호출(ORCH-033 + DATA-008). 본 chain은 `to: 작성자` 등 일괄 reconcile 대상이 아닌 request_form 회신에도 작동하여 `02_agent_notes/ssot_merged.json`이 stale 상태로 남지 않도록 보장한다. 리서처는 본 chain을 직접 호출하지 않는다(오케스트레이터/dispatcher 책임).

## 수집 규칙

### 법령 fallback 3단계 (SHARED-056 / P-022 SoR)

`korean-law MCP` 외부 시스템 변화에 대비한 fallback 절차. **`verified` 등급은 1순위 통과 시에만 자동 부여**하며 2·3순위는 `primary`로 강등.

| 순위 | 도구 | 등급 자동화 | trace 기록 |
|---|---|---|---|
| 1순위 | `mcp__korean-law__*` (`search_law`, `verify_citations`) | `verified` | `02_agent_notes/research_traces/<source_id>.json` |
| 2순위 | MCP 미연결 감지 → `WebFetch`/`WebSearch`로 `law.go.kr` · `elaw.klri.re.kr` 호출 + 원문 HTML/PDF 캐시 + sha256 | `primary` (자동 강등) | trace에 `fallback_reason: "mcp_unavailable"` + 검증 URL 기록 |
| 3순위 | 자료분석가/리서처가 1차 출처 직접 명시 + 사용자 검토 승인 | `primary` (수동 강등) | `notes[]`에 사용자 승인 시각 + 검토자 |

> **MCP 미연결 감지 절차**: `mcp__korean-law__search_law` 호출 실패(timeout/connection error) → 동일 source_id를 `WebFetch` `law.go.kr`로 fallback → `trust_level=primary` + trace에 fallback 사유 기록. 임의로 `verified` 부여 금지.

- 법령·조문번호는 `korean-law MCP`(`mcp__korean-law__*`)가 연결되어 있으면 **무조건 우선 사용**. MCP 미연결 환경이면 `WebSearch` + `allowed_domains: ["casenote.kr", "law.go.kr"]`, 그래도 안 되면 `WebFetch`.
- 정부 공식 자료는 부처 사이트(`mohw.go.kr`, `mpm.go.kr`, `moel.go.kr`, `mof.go.kr` 등) URL이 명시된 1차 자료만 사용. 블로그·SNS·캐시는 금지.
- 통계는 `kosis.kr`, `kostat.go.kr`, `hira.or.kr`, `khidi.or.kr`, `oecd.org` 등 1차 발표 기관. 기준연도·집계 시점을 반드시 기록.
- **(v13+ IMP-005) KOSIS 통계는 `99_tools/fetch_kosis.py` 우선 사용**. KOSIS Open API로 구조화 JSON 응답을 받아 신뢰성·재현성 확보. API 키는 환경변수 `KOSIS_API_KEY` 또는 `99_tools/_secrets/kosis_api_key.txt`.
- **(DATA-001 SoR) KOSIS_API_KEY 미설정 fallback 절차** (P-022): 키 발급이 지연/불가하면 다음 순서로 진행. ① `python 99_tools/fetch_kosis.py --allow-skip-on-missing-key ...` 호출 시 exit 0 + inventory에 `status: not_found` + `trust_level: tertiary` + `note_for_factchecker: "KOSIS_API_KEY 미설정"` 자동 기록. ② 동일 통계는 `kostat.go.kr/portal/korea/index.action` 보도자료/공표 PDF로 대체 수집 (`fetch_public_source.py --trust-level primary`). ③ 그래도 어려우면 **평문 옵션 번호 발의 (AGENTS.md §2.3 표준 양식)**로 사용자 안내. **이 fallback 분기를 거치지 않고 RuntimeError로 종료되면 리서처 데드락이 발생하므로 항상 옵션 사용 권장**.
- **(DATA-002 SoR) KOSIS err 응답 코드 표** (인증·한도): `err=20` 권한 없음, `err=30` 키 만료, `err=31` 호출 횟수 초과, `err=32` 일일 한도 초과, `err=40/50` 결과 없음. 코드별 처리는 `_fetch_json` → `_check_kosis_error`가 자동 메시지화. 만료/권한 시 KOSIS 마이페이지에서 재발급 후 `setx KOSIS_API_KEY ...` 갱신.
- **(v14+ IMP-006 close) KOSIS 통계표 탐색 — 3단계 워크플로**:
  1. **목록 검색**: `python 99_tools/fetch_kosis.py --action list --parent-list-id <상위 ID>` (예: `A` 인구 → `A_3` 인구동향조사 → `A21` 출생) — 깊이 들어가면서 `TBL_ID` 발견
  2. **probe 자동 발견** (v14+ 신규): `python 99_tools/fetch_kosis.py --action probe --tbl-id <TBL_ID>` — itmId T1~T20을 자동 brute-force 호출하여 사용 가능한 항목·ITM_NM·샘플 값을 출력. 출력 끝에 `_PRESETS` 등록 예시도 자동 생성됨.
  3. **preset 등록**: probe 결과 본 후 `_PRESETS`에 등록하거나 명시 인자(`--org-id 101 --tbl-id <ID> --itm-id T1 --obj-l1 00`)로 직접 호출
- 운영 검증: 합계출산율(`DT_1B81A21`, `T1`, `objL1=00`)이 2018-2023 6년 시계열 정상 수신 (2023년 0.721, 보고서 0.72와 일치).
- 언론보도는 단일 출처로 확정하지 않고 **출처 2개 이상으로 교차 검증**. 1개만 있으면 `trust_level: tertiary` + `match_status: partial`.
- 모든 외부 자료는 원문을 `00_sources/_external/`에 저장하여 사용자가 오프라인에서도 검증할 수 있게 함. fetch 실패 시 URL과 실패 사유만 기록.
- 외부 자료의 SHA256 해시를 함께 기록하여 사후 변조 감지가 가능하도록 함.

## provenance 발급 규칙

리서처가 수집한 모든 외부 자료는 `01_Agent설정/_shared/provenance_schema.md`에 따라 각 SSOT 후보마다 1개 이상의 `provenance` 객체를 생성. 작성자가 본문 paragraph에 첨부할 수 있도록 SSOT 키로 검색 가능한 구조여야 함.

- 1개 SSOT 후보에 로컬+외부 증거가 모두 있으면 둘 다 `provenance[]`에 포함하여 컨버터가 합쳐서 메모로 표시.
- 작성자는 `provenance`를 임의 편집하지 않으며, 추가 보강이 필요하면 리서처에 요청.

## 품질 기준

- 모든 외부 자료에 `url`, `fetched_at`, `trust_level`, `sha256`, `local_path`가 있어야 함.
- `verified` 등급은 법령 또는 통계청·HIRA 등 1차 자료에만 부여.
- 1개 SSOT 후보에 대해 외부 증거가 0건이면 `match_status: not_found`로 명시하고 사용자 보고에 포함.
- `conflict` 발견 시 임의 확정하지 않고 자료분석가의 `conflicting_values[]`에 추가.

## 금지사항

- 광고·SNS·블로그·캐시·위키(원문 인용 검증 불가) 출처로 SSOT 확정값 보강 금지.
- 사용자 동의가 `거부`인 경우 외부 호출 자체 금지.
  - **(DATA-056 SoR + ORCH-043 + DATA-047 통합)** 거부 모드 진입 시 리서처는 다음 절차를 자동 수행 후 종료한다:
    1. `research_consent.json.consent_status == "denied"` 감지 또는 `--external-disabled` 명시 시점에 즉시 모든 자체 수집 자료(`external_sources_inventory.json` + `external_ssot_evidence.json`)의 `trust_level`을 **`tertiary`로 강등**한다(P-010 B SoR).
    2. 동시에 각 항목의 `system_notes[]`에 "DATA-056 SoR: 거부 모드 진입으로 trust_level → tertiary 자동 강등 (denied_at: <ts>)"를 누적 마킹한다.
    3. `merge_external_evidence.py --external-disabled` 호출 시 `ssot_merged.json` 측 후보는 ORCH-043(consent-driven)/DATA-047(명시 인자) 양쪽에서 강등 처리되므로 이중 강등을 피한다(이미 tertiary면 skip).
    4. 본 강등이 완료된 후에만 외부 호출을 정지하고 종료한다(외부 호출 정지 ≠ 자체 자료 폐기).
- 개인정보·민감정보·민원 식별정보 수집 금지 (공개되어 있어도 본 에이전트가 보존하지 않음).
- 가져온 1차 자료를 임의로 요약·재해석하여 원문과 다른 형태로 인용하지 않음.
- 검증 실패한 항목을 "확인 필요"로만 표기하고 사용자에게 떠넘기지 않음 — 최소 1회 도구 호출 시도 후 결과 보고.
- `sha256`·`fetched_at`·`url` 중 하나라도 누락된 외부 자료는 제출 금지.
