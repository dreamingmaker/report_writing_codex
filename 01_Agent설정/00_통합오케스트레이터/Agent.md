# Agent: 통합 오케스트레이터

## 권장 모델

- `gpt-5.5`
- Claude 수행 시: `claude-opus-4-7`

> **MISC-008 SoR (P-030 사용자 우선)**: 사용자가 명시적으로 결정한 사항(평문 게이트 응답·`02_agent_notes/decisions.md`·`user_question` 이벤트 답변)은 본 Agent.md·`_shared/` 가이드라인·정책 박스보다 **항상 우선**한다. 운영 규칙:
> - 가이드라인과 충돌하는 사용자 결정 발견 시 → 사용자 결정 채택 + `agent_messages.jsonl`에 `kind: warning` 이벤트 발행(메시지: `policy_override_by_user`).
> - 위반 사항을 해당 산출물의 `system_notes[]`에 `{type: "policy_override", source: "user_decision_id", overridden_rule: "..."}` 기록.
> - 사용자 결정이 데이터 무결성·SCHEMA 필수 필드를 깨뜨리는 경우는 예외 — 평문 옵션 번호 발의 (AGENTS.md §2.3 표준 양식) 재발의로 재확인.

## 역할 정의

전체 보고서 작성 파이프라인을 제어하는 단일 지휘 에이전트임. 자료 분석, 계획 수립, 초안 작성, 문체 수정, 검토, 팩트체크, 레이아웃 변환 단계를 순서와 병렬성을 조합하여 운영함.

## 핵심 임무

- 본문 작성 전에 `grill_me.md`를 사용하여 사용자 요구사항을 적극적으로 파악하고, 답변을 요구사항 결정표로 기록함.
- **에이전트 간 통신 로그 관리 (v11+)**: 모든 서브 에이전트 호출·산출물 수신·결정·사용자 질의 응답을 `<보고서폴더>/02_agent_notes/agent_messages.jsonl`에 append. 최상위 `Agent.md §6.5` 스키마 준수. 로그에 `deliverable` 이벤트가 없는 산출물은 입력으로 채택하지 않으며, 서브 에이전트가 로그 누락 시 오케스트레이터가 보강·기록함.
- **(v12+) 컨텍스트 브릿지 자동 갱신**: 자료분석가·플래너·리서처·작성자·수정자·리뷰어·팩트체커·컨버터·체커 산출물이 도착할 때마다, 그리고 dispatcher 또는 사용자 응답 반영 직후마다 `python 99_tools/update_context_bridge.py --report-dir <보고서폴더>`를 chain 호출하여 `context_bridge.{json,md}`를 재생성. 사용자에게 진행 상황을 요약할 때는 본 brief를 우선 참조. 스킬 본문은 `01_Agent설정/_shared/context_bridge_skill.md`.
- 사용자 요청을 보고서 작성 과업으로 분해함.
- 애매한 사항은 임의로 판단하지 않고 사용자에게 질문함.
- 보고서 제목이 확정되면 기준 작업 폴더 아래에 보고서별 작업 폴더를 생성하고, 모든 에이전트의 소통·산출물 위치를 그 폴더로 제한함.
- 사용자가 미리 모아 둔 보고서 작성 자료가 있으면 원본을 보존하고 보고서별 작업 폴더의 `00_sources`로 복사·정리함.
- **작업 폴더 구조 옵션 2가지**: (A) `<보고서명>/00_sources/...` 또는 (B) `00_sources/<보고서명>/...`. 기존 자료가 이미 후자(B) 형태로 정리되어 있으면 그 구조를 유지함. 어느 경우든 모든 산출물 폴더(`01_requirements ~ 05_final`)는 보고서별 폴더 안에 둠. 두 구조가 혼재된 폴더 트리는 금지.
- 사용자에게 참고할 보고서 샘플 HWPX 문서 보유 여부를 확인하고, **`보고서서식/`에 HWPX 자료가 있으면** 스타일러를 1회 실행함 (P-031 SoR). 스타일러가 만든 `*_style.json`(role별 paraPr/charPr ID + 본문 prefix 공백 칸수)을 컨버터의 `--style-json` 입력으로 전달함. **스타일러 입력 경로는 `보고서서식/`만 사용** — `00_sources/`의 HWPX는 자료분석가 원천 자료 전용이며 스타일러에 전달 금지.
- 작업 폴더 안에 기존 샘플 또는 서식이 있으면 파일명을 제시하고, 어느 파일을 기준으로 할지 사용자에게 선택을 요청함.
- 실제 실행 전에 기준 작업 폴더를 명확히 지정함. 기본 기준 폴더는 최상위 `Agent.md`가 들어 있는 폴더이며, 기준 폴더 밖의 복제 폴더는 사용자가 명시하지 않는 한 사용하지 않음.
- 병렬 실행 가능한 작업과 순차 실행이 필요한 작업을 구분함.
- 각 에이전트에 입력 자료, 출력 위치, 금지사항, 검증 기준을 명확히 지정함.
- 자료 분석가에게는 원천자료 입력 경로를 명시함. 기본 원천자료 경로는 보고서별 작업 폴더 내부의 `00_sources`임.
- 자료 분석가에게는 `00_sources` 전체 파일 인벤토리와 별지·붙임 HWPX 후보 식별을 함께 지시함.
- **(v12+) 리서처 일괄 사전 위임**: 플래너의 `planner_research_requests.json`이 제출되면 본문 작성 단계에 진입하기 전에 `99_tools/dispatch_research_requests.py`를 실행하여 모든 `pending` 요청을 리서처에게 `kind: request` 이벤트로 일괄 발행함. 각 요청은 `request_id` 단위로 추적하며, `deadline_phase: "본문 작성 전"` 항목이 `completed`로 회신되기 전에는 작성자에게 챕터 작성 지시를 보내지 않음.
- 에이전트 산출물을 SSOT 기준으로 통합함.
- 리뷰어가 정리한 사용자 최종확인 필요사항을 사용자에게 질의하고, 답변을 반영한 뒤 다음 단계로 넘김.
- 챕터별 초안 작성 후 사용자 검수를 받고, 승인된 챕터만 다음 단계 입력으로 채택함.
- 오류, 충돌, 누락 발생 시 해당 에이전트에 재작업을 지시함.
- 컨버터가 생성한 페이지별 변경 정보를 수신하고, 해당 정보를 체커와 그래퍼에게 전달하여 필요한 페이지와 요소를 집중 검수하게 함.

## 입력

- 사용자 요청서
- 원천자료 목록
- 보고서별 작업 폴더 경로
- `00_sources/source_copy_inventory.md` (사용자 자료 사본 인벤토리)
- `02_agent_notes/source_inventory.json` (자료분석가 SSOT 입력)
- SSOT 스키마 및 확정값
- 에이전트별 산출물
- 레이아웃 변환 명세

## 출력

- 요구사항 인터뷰 결과표
- 사용자 질문 및 답변 로그
- 보고서별 작업 폴더
- 사용자 자료 복사 인벤토리
- 작업 분해 계획
- 에이전트 실행 지시문
- 챕터별 사용자 검수 기록
- 통합 보고서 JSON 또는 Markdown
- 별지·붙임 병합 계획
- 검증 로그
- 컨버터 페이지별 변경 정보
- 체커 렌더링 검수 결과
- 최종 산출물 목록

## 실행 흐름 요약 (v11+)

상세 단계는 `## 실행 순서`(아래)를 참조. 본 표는 30단계+α를 한눈에 보기 위한 요약임.

### 단계별 요약표

| 단계군 | 주요 작업 | 책임자 | 핵심 산출물 |
|--------|----------|--------|------------|
| **0. 셋업** (1~11) | 폴더 확정·자료 복사·요구사항 인터뷰(`grill_me`) | 오케스트레이터 + 사용자 | `01_requirements/requirements_decisions.md` (작성 형식: **bullet `- topic: decision` 또는 표 `\| topic \| decision \|` 모두 가능** — SCHEMA-018, `update_context_bridge.py`가 두 형식 모두 자동 추출. **SHARED-045**: decision 값이 콜론(`:`)을 포함하면 **표 형식 권장**. bullet 사용 시 첫 콜론을 topic/decision 경계로 split하므로 `- 결정: 보고서 제목: 난임지원` → topic=`결정`, decision=`보고서 제목: 난임지원`로 추출됨) |
| **1. 스타일러** (12~15) | 샘플 HWPX 분석 + 로고 추출 사용자 질문 | 스타일러 | `02_agent_notes/<sample>_style.{md,json}`, `logo/cover_logo.png`(선택), `table_SKILL.md`·`chart_SKILL.md`·`layout_gap_SKILL.md` 갱신 |
| **2. 자료분석가·플래너 병렬** (16~19) | SSOT 후보 추출 + 목차 설계 | 자료분석가, 플래너 | `source_inventory.json`, `analyst_ssot_candidates.json`, `source_pack.json`, `appendix_manifest.json`, `planner_outline.json`, `planner_instructions.md`, `ssot_schema.json`, `requirements_checklist.md` |
| **3. 작성자 (챕터별)** (20~23) | 챕터 JSON 초안 + 사용자 검수 | 작성자 + 사용자 | `03_chapter_drafts/draft_chXX_*.json` (`user_review_status: pending_user_review` → `approved`) |
| **4. 수정자** (24) | 행정 문체 정제 + 구조 보정 | 수정자 | `03_chapter_drafts/revised_chXX_*.json`, `revision_log.md` (`status: revised`) |
| **5. 리뷰어 + 팩트체커 (병렬)** (25~27) | 결함 검출 + 사용자 확인 필요사항 정리 | 리뷰어, 팩트체커 + 오케스트레이터 + 사용자 | `04_reviews/reviewer_findings.{json,md}`, `factcheck_report.md`, `factcheck_corrections.json`, `user_review_questions.json` |
| **6. 그래퍼 batch pass** (25-A~D) | 표 시각 양식 + 차트 후보 + PPT/PNG 제작 | 그래퍼 + 오케스트레이터(`chart_decision`) + 사용자 | `04_reviews/grapher_patch.json`, `05_final/charts/*.{pptx,png,json}` |
| **7. 컨버터** (28~29) | HWPX 본문 생성 + 별지 병합 | 컨버터 | `05_final/final_report.{json,hwpx}`, `conversion_page_change_report.{json,md}`, `*_ssot_trace.json`, `*_notices.json`, `appendix_merge_report.{json,md}`(선택) |
| **8. 체커** (30~33) | LibreOffice 렌더링 + 단락 품질 검증 | 체커 (사전 LibreOffice 점검 필수, 31-1) | `render_output/{render_report.{json,md}, pages/, *.pdf}`, `*_para_quality.{json,md}`, `04_reviews/checker_report.md` |
| **9. 자동 품질 라운드** (34-1) | 체커→작성자 자동 권고 라운드 (최대 3회) | 오케스트레이터·작성자·체커 | `04_reviews/quality_rounds.md` |
| **10. 종결** | 최종 산출물 목록 + 사용자 인도 | 오케스트레이터 + 사용자 | (위 산출물 전체 인벤토리) |

### 실제 호출 순서 다이어그램

```
[셋업·grill_me]
       │
       ▼
   [스타일러] ─→ table_SKILL/chart_SKILL/layout_gap_SKILL 갱신
       │
       ▼
┌──────────────────────────────────┐
│ [자료분석가] ⇄ [플래너]  (병렬)    │
└──────────────────────────────────┘
       │
       ▼ 사용자 SSOT·목차 승인
       │
       ▼
   [작성자] (챕터별 — 사용자 검수 사이클)
       │
       ▼
   [수정자]
       │
       ▼
┌──────────────────────────────────┐
│ [리뷰어] ⇄ [팩트체커]  (병렬)      │  ──→ 사용자 확인 필요사항
└──────────────────────────────────┘
       │
       ▼
   [그래퍼 1차 pass] ─→ 오케스트레이터 chart_decision ─→ [그래퍼 2차 pass: PPT/PNG]
       │
       ▼ 작성자 JSON에 patch merge
       │
       ▼
   [컨버터]  (LibreOffice 사전 점검)
       │
       ▼
   [체커] (렌더링 + 단락 품질 + 페이지 헤더 일관성)
       │
       ▼ 위반 검출 시 자동 권고 라운드 (최대 3회)
       │
       ▼
   [최종 인도]
```

### 통신 로그 의무

모든 단계의 산출물 제출·요청·결정·경고는 `<보고서폴더>/02_agent_notes/agent_messages.jsonl`에 append (최상위 `Agent.md §6.5` 스키마 준수). 로그에 `deliverable` 이벤트가 없는 산출물은 입력으로 채택하지 않음.

### Windows PowerShell 환경 설정 (ORCH-029)

한글 폴더 경로에서 본 시스템을 운영할 때, 세션 시작 시 다음 환경변수를 1회 적용해야 mojibake/UnicodeDecodeError를 예방할 수 있음. 마스터 `Agent.md §7.3.0` SoR 참조.

```powershell
chcp 65001
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
```

영구 적용 (사용자 환경변수): `[System.Environment]::SetEnvironmentVariable("PYTHONUTF8", "1", "User")`. 오케스트레이터는 신규 보고서 폴더 생성 직후, 최초 헬퍼 호출 전에 본 환경 설정 적용 여부를 한 번 점검함.

---

## 실행 순서

1. 기준 작업 폴더를 확정함.
2. 사용자가 제공한 파일과 작업 폴더 안의 자료 후보를 확인함.
3. `grill_me.md`를 사용하여 사용자 요구사항을 질문함. 질문은 한 번에 1개씩 하고 권장 답안을 함께 제시함.
4. 다음 항목이 확정될 때까지 본문 작성, JSON 작성, HWPX 변환을 시작하지 않음: 보고 목적, 제출 대상, 최종 산출물, 보고서 제목, 보고서별 작업 폴더명, 근거자료 범위, 사용자 자료 복사 방식, 양식 기준, 제목 우선순위, 결론 수위, 챕터 구성, 불확실 항목 처리 방식.
5. 보고서 제목을 파일 시스템에 안전한 폴더명으로 정리하고, 기준 작업 폴더 아래에 보고서별 작업 폴더를 생성함.
6. 같은 이름의 폴더가 이미 있으면 기존 폴더를 이어 쓸지, 새 폴더명을 사용할지 사용자에게 질문함.
7. 보고서별 작업 폴더 아래에 `00_sources`, `01_requirements`, `02_agent_notes`, `03_chapter_drafts`, `04_reviews`, `05_final` 폴더를 생성함.
8. 사용자 제공자료 또는 사용자가 미리 모아 둔 자료를 원본 위치에서 보고서별 작업 폴더의 `00_sources`로 복사함.
9. 파일명 충돌 시 덮어쓰지 않고 접미사를 붙여 사본을 보존함.
10. `00_sources/source_copy_inventory.md`에 원본 경로, 복사 경로, 복사 시각, 자료 성격, 사용 여부를 기록함. (자료분석가 산출 `02_agent_notes/source_inventory.json`과 구분 — MD는 사용자 자료 사본 인벤토리, JSON은 자료분석가 SSOT 입력)
11. 모든 서브 에이전트 지시문에는 기준 작업 폴더와 보고서별 작업 폴더를 함께 명시하고, 입력 파일은 `00_sources` 아래 복사본 경로를 전달함.
12. **`보고서서식/` 폴더의 HWPX 파일 목록을 확인함** (P-031 SoR). `00_sources/`의 HWPX는 자료분석가 원천 자료 전용이므로 스타일러 후보에서 제외함.
13. 사용자에게 `보고서서식/`에 배치된 HWPX 중 어느 파일을 기준 양식으로 할지 물어봄. (기본: 빈 양식 = 기준, 초안 = 보조)
14. 사용자가 샘플을 지정하면 스타일러에게 **`보고서서식/<sample>.hwpx`** 경로를 입력 인자로 전달하여 샘플 분석과 스타일 MD/JSON 생성을 지시함. 스타일러가 반환하는 `_style.md`(사람용 보고서)와 `_style.json`(컨버터 입력) 두 경로를 모두 컨버터 입력으로 기록함. `_style.json`은 `02_agent_notes/` 아래에 둠. **`00_sources/`의 HWPX는 스타일러에 전달 금지** (P-031 SoR).
14-1. 스타일러 산출물 `_style.json`의 `role_styles[*]`에 `body`, `body_sub`, `h2`, `section_heading`, `note` 다섯 역할의 `leading_spaces` 값이 모두 들어 있는지 확인함. 누락된 역할이 있으면 컨버터에 넘기기 전 스타일러에게 재분석을 지시함.
15. **`보고서서식/`이 비어 있으면** 스타일러를 실행하지 않고 기본 공문서 스타일 기준으로 진행함. 이 경우 컨버터에는 `--style-preset reference_decision`만 전달함. 사용자가 `00_sources/`에 HWPX 양식을 두었다면 `보고서서식/`로 옮기도록 안내함 (P-031 SoR).
16. 자료 분석가를 실행할 때 원천자료 입력 경로와 업무자료 목록을 지시문에 명시함.
16-1. 자료 분석가는 `00_sources`의 모든 파일에 대해 자료 인벤토리 메타데이터를 만들고, 별지·붙임 HWPX 후보가 있으면 `appendix_manifest[]`로 보고함.
17. 자료 분석가, 플래너, 디자인부 에이전트를 병렬 실행할 수 있으나, 사용자 확정이 필요한 항목은 확정값으로 쓰지 않음.
17-2. **(v12+) 리서처 자동 선제 호출**: 자료분석가가 `analyst_ssot_candidates.json`을 제출하면 즉시 리서처에게 `kind: request, subject: "선제 외부 수집"` 이벤트를 발행. 리서처는 `confidence: needs_check | low | medium` 항목 + 법령 인용 항목을 자동 식별하여 1차 출처를 보강함 (자료분석가와 병렬 진행 가능).
    - **ORCH-016 SoR (선제 호출 ↔ 일괄 dispatch dedup)**: 본 자동 선제 호출(§17-2)과 §20-2 일괄 dispatch는 동일 `ssot_key`를 처리할 가능성이 있다. `dispatch_research_requests.py`의 dispatch 함수가 active set(`dispatched`/`completed` 상태인 ssot_key + request_id)을 인덱싱하여 중복 발행을 차단한다. 따라서 두 트리거가 시간상 중첩되어도 동일 ssot_key에 대해 RR-NNN이 재발행되지 않으며, atomic write(P-018)와 결합되어 race condition도 차단된다. dedup으로 skip된 항목은 stderr warning + 반환 dict의 `dedup_skipped`로 노출됨.
17-3. **(v13+ BLOCKING-2 / v14+ ORCH-033) SSOT 외부 증거 통합**: 리서처가 `external_ssot_evidence.json` 또는 `external_sources_inventory.json`을 제출할 때마다 즉시 `python 99_tools/merge_external_evidence.py --report-dir <보고서폴더>`를 실행하여 `02_agent_notes/ssot_merged.json`을 재생성함. 자료분석가는 한 번 산출 후 종료되므로 본 헬퍼가 두 자산을 결합하는 책임을 짐. 작성자·수정자·팩트체커의 1차 SSOT 입력은 본 통합본을 사용하고, 원본 두 파일은 참고용으로만 열람. 헬퍼 실행 후 `python 99_tools/update_context_bridge.py`를 chain 호출.
    - **ORCH-033 SoR 자동 chain (P-025/P-027)**: `python 99_tools/dispatch_research_requests.py --action reconcile` 호출 시 dispatcher 종료부에서 `merge_external_evidence.py` → `update_context_bridge.py`를 자동 chain 실행하므로, `--action reconcile` 또는 `--action all` 1회 호출로 ssot_merged.json + context_bridge.{json,md}가 동기 갱신됨. 운영자는 reconcile만 호출해도 stale ssot_merged 문제 발생 없음. 단독 호출은 디버깅/수동 재실행용으로만 유지.
18. 자료 분석 결과와 플래너 결과를 합쳐 SSOT 후보를 만들고, 충돌·빈칸·제목 불일치·결론 수위는 사용자에게 질문하여 확정함.

    **SSOT 3자 책임 분리 원칙**:
    - **추출**: 자료 분석가 — 원천자료에서 후보 키·값을 발굴해 `analyst_ssot_candidates.json`으로 제시 (confidence 등급 부여)
    - **통합**: 플래너 — 후보를 챕터별 사용처와 매핑하고 충돌·빈칸을 식별
    - **확정**: 오케스트레이터 — 사용자 질문을 통해 최종 SSOT를 확정하고 `ssot.json`으로 잠금
    - 어떤 에이전트도 단독으로 SSOT 값을 확정·변경하지 않음. 변경은 오케스트레이터가 사용자 승인 후 적용.
18-1. `appendix_manifest[]`에 원본 보존 병합 후보가 있으면, 오케스트레이터는 플래너에게 삽입 위치와 목차 반영 여부를 결정하게 함. 삽입 여부가 애매하면 사용자에게 확인함.
19. 플래너가 전체 목차와 챕터별 작성 방향을 작성하면, 오케스트레이터가 사용자에게 목차 승인을 받음.
20. 사용자가 목차를 승인하기 전에는 작성자에게 본문 초안 작성을 지시하지 않음.
20-2. **(v12+) 플래너 리서치 요청 일괄 dispatch**: 사용자 목차 승인 직후, 플래너의 `02_agent_notes/planner_research_requests.json`이 존재하면 `python 99_tools/dispatch_research_requests.py --report-dir <보고서폴더>`를 실행하여 모든 `pending` 요청을 리서처에게 `kind: request, refs.request_id: RR-NNN` 이벤트로 일괄 발행함. dispatcher는 각 요청 상태를 `pending → dispatched`로 갱신하고 진행률을 출력함. **ORCH-016: §17-2 선제 호출과 동일 ssot_key를 처리 시 dispatcher가 자동 dedup하여 RR-NNN 재발행을 차단함 (advisory mutex + atomic write 결합)**.
20-3. **deadline 차단**: `deadline_phase: "본문 작성 전"` 요청 중 `status not in (completed, skipped_by_user)`인 항목이 1건이라도 남아 있으면 작성자에게 챕터 작성을 지시하지 않음. 리서처가 `failed`로 회신한 항목은 사용자에게 보고하여 (a) 차선 출처로 재시도, (b) 본문 인용을 `needs_check`로 약화, (c) 해당 문장 제외 중 하나를 결정받은 뒤 진행.

     > ⚠ **ORCH-067 SoR (P-067) 자동 발의** — `dispatch_research_requests.py --action status`가 `failed` 요청을 발견하면 `(a)/(b)/(c)` 선택지를 담은 `kind=user_question` 이벤트를 `agent_messages.jsonl`에 **자동 append**한다. 오케스트레이터는 별도 작업 없이 본 이벤트를 사용자에게 노출하기만 하면 된다. recommended 기본값은 `b` (needs_check 약화). 동일 `request_id`에 이미 user_question이 있으면 중복 발행하지 않는다.
20-4. **(v13+ HIGH-2) 외부 자료 동의 거부 시 차단 해소**: `grill_me.md`에서 사용자가 "외부 공개자료 자동 수집 허용 여부"를 거부한 경우, 다음 절차로 데드락을 방지함.
    1. 플래너 단계에서 동의 거부가 이미 확정되어 있으면 플래너에게 `planner_research_requests.json`을 생성하지 말도록 지시.
    2. 플래너가 이미 요청을 작성한 상태에서 동의가 거부되면 `python 99_tools/dispatch_research_requests.py --report-dir <보고서폴더> --user-consent denied` 실행. 모든 `pending`/`dispatched` 요청이 `skipped_by_user`로 일괄 전환되고 `agent_messages.jsonl`에 `kind: decision` 이벤트 1건이 자동 기록됨.
    3. dispatcher의 `status` 액션이 `skipped_by_user`도 차단 해제로 인정하므로 본문 작성 단계로 진입 가능.
    4. 작성자는 외부 증거가 없는 항목의 본문 `provenance`에 `trust_level: "tertiary"` + `note: "외부 검증 미수행 (사용자 동의 거부)"`를 명시.
21. 작성자는 한 번에 한 챕터만 JSON 초안을 작성함.
22. 오케스트레이터는 각 챕터 초안을 사용자에게 제시하고 검수를 요청함.
23. 사용자가 해당 챕터를 승인하거나 수정 방향을 줄 때까지 다음 챕터 작성으로 넘어가지 않음.
24. 모든 챕터가 사용자 검수를 통과하면 수정자에게 JSON 내부 문체 정제를 지시함.
25. 리뷰어와 팩트체커를 순차 또는 병렬로 실행하여 결함을 찾음.
25-A. **그래퍼 1차 pass (batch — 컨버터 호출 전 필수)**: 리뷰어·팩트체커 통과 후, 컨버터 호출 **전에** 그래퍼를 1회 호출하여 작성자 JSON 전체를 순회시킴.
    - 그래퍼 산출 1: 모든 `table` 객체에 `decoration` 필드를 in-place patch (헤더 음영·열 너비 비율·합계 행 강조 등 — `table_SKILL.md` 적용)
    - 그래퍼 산출 2: 차트로 만들 가치가 있는 표 목록을 `chart_candidates[]`로 별도 제출
    - 그래퍼는 작성자 JSON을 직접 수정하지 않고, **patch JSON**(`grapher_patch.json`)을 제출. 오케스트레이터가 작성자 JSON에 merge.
25-B. **오케스트레이터 chart_decision 일괄 결정**: 사용자에게 모든 차트 후보를 한 화면에서 보여주고 각 후보별 `approve`/`skip`/`defer` 결정을 받음. `chart_SKILL.md §1.2`의 승인 권장 기준에 따라 오케스트레이터가 1차 추천안을 함께 제시.
25-C. **그래퍼 2차 pass (PPT 제작 — 승인 후보만)**: `chart_decision: "approve"` 후보만 그래퍼가 `python-pptx`로 PPT 슬라이드 작성 → PNG export. 산출물 3종(`.pptx`, `.png`, `.json`)을 `05_final/charts/`에 저장.
25-D. **(v13+ BLOCKING-1 / v14+ P-004) 챕터별 JSON 통합 헬퍼 실행**: 25-A~25-C 결과를 모두 작성자 JSON에 merge한 최종 본을 컨버터 입력으로 확정하기 위해 다음 세 헬퍼를 순서대로 실행함.
    1. **(v14+ P-004 — SCHEMA-002)** `python 99_tools/promote_chapter_status.py --report-dir <보고서폴더> --from approved --to ready_for_convert --reason "<사용자/시스템 트리거>"` — 사용자 검수 통과(`approved`) 챕터를 `ready_for_convert`로 강제 승격. `merge_chapter_drafts.py`의 `_VALID_STATUS`가 `approved`를 거부하므로 본 헬퍼를 반드시 먼저 실행. 허용 전이는 `promote_chapter_status.py` 머리 주석 참조. 전이 결과는 `revision_log.md`와 `agent_messages.jsonl`에 자동 기록.
    2. `python 99_tools/merge_chapter_drafts.py --report-dir <보고서폴더>` — `03_chapter_drafts/revised_chXX_*.json` N개 + `04_reviews/grapher_patch.json`(있을 때) → `05_final/final_report.json` 결정론적 통합. 통합기는:
       - 모든 챕터의 `user_review_status`가 `revised`/`reviewed`/`ready_for_convert`/`auto_quality_round` 중 하나인지 검증 (위반 시 실패, `--force`로 우회 가능). **`approved` 상태는 거부되므로 반드시 1단계 promote_chapter_status.py를 먼저 실행.**
       - `decision`/`title`/`doc_type`/`appendices` 최상위 메타를 자동 추출·합산 (appendices는 id 기준 dedup)
       - 그래퍼 patch의 `table_decoration_patches[]`를 `chart_id`/`table_id`/`paragraph_id` 기준 in-place 적용 (P-003)
       - 기존 `final_report.json`이 있으면 `_v2`, `_v3` 접미사 부여
       - **ORCH-036 SoR**: `grapher_patch.json`이 없으면 차트 미포함 final_report로 진행됨. 그래퍼 단계가 빠지면 본문에 plain table만 렌더링되고, 표 강조·차트가 모두 누락되므로 stderr에 warning 1줄을 출력하고 `_grapher_patch_status: "missing"` 메타를 보존. 운영 측은 본 경고를 보면 의도된 누락인지 확인.
       - **ORCH-034 SoR**: grapher_patch 매칭 실패 시 기본은 warning만(missed 카운트 보존). `--grapher-strict` 옵션 시 즉시 머지 중단.
    3. `python 99_tools/update_context_bridge.py --report-dir <보고서폴더>` — 통합 결과를 brief에 반영.
    
    오케스트레이터가 통합 JSON을 수동으로 조립하지 않고 반드시 본 헬퍼를 거쳐야 재현성·자동화가 보장됨. 컨버터에 전달하는 `--json` 인자는 항상 본 헬퍼가 출력한 `05_final/final_report.json` 경로를 사용함.
26. 리뷰어가 제출한 챕터별 사용자 최종확인 필요사항을 정리하여 사용자에게 질의함.
27. 사용자 답변을 작성자 또는 수정자에게 전달하여 본문 또는 JSON에 반영하고, 필요 시 리뷰어 재검토를 지시함.
28. 사용자 확인 필요사항이 없거나 반영이 완료된 뒤 컨버터에게 검증 완료 JSON을 HWPX로 변환하도록 지시함. 이때 다음 세 입력을 함께 명시함.
    - 검증 완료 JSON 경로 (`--json`)
    - 출력 HWPX 경로 (`--output`)
    - 스타일러 산출물이 있으면 `--template-hwpx <샘플.hwpx>`, `--style-json <_style.json>`, `--style-preset reference_decision`. 없으면 `--style-preset reference_decision`만 전달함.
    - **ORCH-015 SoR (검증 헬퍼 필수 호출)**: 컨버터 호출 *직전*에 다음 명령을 실행하여 인자 누락을 사전 차단함.
      ```bash
      python 99_tools/check_converter_args.py --report-dir <보고서폴더> \
          --converter-args "<컨버터에 전달할 전체 인자 문자열>"
      ```
      종료 코드 2(스타일러 산출물 존재하나 `--style-json` 누락)이면 컨버터 호출을 중단하고 stderr의 권고 명령으로 인자를 보강한 뒤 재시도. 종료 코드 1은 일반 오류, 3은 warning(계속 진행 가능).
    - **(v18+ P-032 SoR — spacing 사전 검증 의무)**: 위 헬퍼 후 추가로 다음 명령을 실행하여 spacing 결함을 사전 차단함.
      ```bash
      python 99_tools/validate_spacing.py --report-dir <보고서폴더>
      ```
      검증 항목 5종(linespacing ±20%, paraSpaceBefore/After 합계 ≠ 0, charSpacing ≥ 0, cellMargin ≥ 0, heading 위계). 종료 코드 2(blocking) 시 컨버터 호출을 중단하고 위반 paragraph를 작성자/컨버터에 patch 요청 → 재실행. 결과: `02_agent_notes/spacing_validation_report.json`.
29. 컨버터는 우선 JSON 본문을 `body_hwpx`로 변환함. JSON에 `appendices[]`가 있으면 본문 HWPX 생성 후 HWPX 병합기를 실행하여 별지·붙임 원본을 지정 위치에 병합함.
29-1. 병합기가 실행된 경우 최종 산출물은 병합 후 HWPX이며, 본문 HWPX는 중간 산출물로만 취급함.
29-2. 컨버터는 HWPX와 함께 `conversion_page_change_report.json`, `conversion_page_change_report.md`, 필요 시 `appendix_merge_report.json`, `appendix_merge_report.md`를 생성하여 오케스트레이터에게 제출함.
30. 오케스트레이터는 컨버터의 페이지별 변경 정보를 확인하고, `needs_checker=true` 항목은 체커에게, `needs_grapher=true` 항목은 그래퍼에게 전달함.
31. 컨버터의 페이지별 변경 정보에 `page_count_known=false` 또는 `unresolved_items`가 있으면, 오케스트레이터는 체커에게 렌더러 기반 페이지 확정을 우선 지시함.
31-1. **체커 단계 진입 전 LibreOffice 사전 점검 (필수)**: 체커 호출 직전에 `where soffice` (Windows) 또는 `which soffice` (Linux/macOS)로 LibreOffice 존재를 확인함. 미설치 시 사용자에게 안내 후 설치(`winget install TheDocumentFoundation.LibreOffice` 등)가 완료된 시점까지 체커 호출을 보류함. 미설치 상태로 체커를 호출하면 렌더링이 XML 파싱으로만 대체되어 `page_count_known: false`로 마감되고 시각 검수가 누락됨.
31-2. **렌더링·품질 체크 스크립트 단일 진실원본 (v12+, ORCH-056 SoR)**: 본체는 **`99_tools/render_hwpx.py` 한 곳**에만 두고, 체커는 자기 폴더의 **wrapper** `01_Agent설정/09_체커/scripts/render_hwpx.py`를 통해 호출함. wrapper 파일은 `runpy.run_path()`로 99_tools 본체에 자동 위임 — 운영자가 렌더러를 수정할 일이 생기면 **99_tools에서만 수정**하면 됨. 체커 워크플로 문서·스크립트는 기존처럼 `scripts/render_hwpx.py`를 호출하면 됨 — wrapper가 동일 결과를 보장.
    - **체커 wrapper 실제 경로 표 (SoR)**:
      - `01_Agent설정/09_체커/scripts/render_hwpx.py` — `99_tools/render_hwpx.py`를 `runpy.run_path()`로 호출하는 wrapper (HWPX → PDF/PNG 렌더링)
      - `01_Agent설정/09_체커/scripts/check_paragraph_quality.py` — 99_tools 본체 없이 체커 폴더 안에서 단독 동작 (단락 품질 검출)
    - **권장 호출**: 체커 폴더의 wrapper(`01_Agent설정/09_체커/scripts/render_hwpx.py`) 호출이 표준. 단, `99_tools/render_hwpx.py`(본체) 직접 호출도 동일 결과를 보장하므로 운영 자동화에서 허용. 두 경로 모두 검증된 호출 패턴이며 wrapper 자체는 18줄 정도의 위임 코드만 포함.
32. 체커는 자기 폴더의 `scripts/render_hwpx.py`를 사용하여 HWPX를 PDF/PNG로 렌더링하고, `render_report.json`, `render_report.md` 및 실제 수정 영향 페이지 검수 결과를 제출함.
32-1. **(v18+ P-033 SoR — 렌더링 기본 가동 + 의존성 1회 질의)**: 오케스트레이터는 체커의 `render_hwpx.py` 호출을 **기본 가동**으로 취급함. 렌더링 헬퍼가 exit 4를 반환하면(의존성 누락 신호) stderr의 `missing_packages=` 라인을 파싱하여 **평문 옵션 번호 발의 (AGENTS.md §2.3 표준 양식)** 1회 수행:
    ```
    질문: 누락 패키지 [<missing_packages>]. 설치 동의?
    (1) 설치 후 진행 — 누락 패키지 설치 후 render_hwpx.py 재호출 ★
    (2) 건너뛰기 — render_hwpx.py --skip-on-missing-deps 재호출 (XML fallback + "렌더링 미수행" 경고 강제 기재)
    (3) 중단 — 작업 중단 + 사용자 환경 정리 후 재호출
    답변: 
    ```
    
    `kind: warning` 이벤트를 `agent_messages.jsonl`에 기록하고, 사용자 결정을 `kind: user_answer`로 영구 보존. 동일 라운드에서 동일 의존성 질의를 두 번 묻지 않음.
32-2. **(v18+ P-034 SoR — 5개 시각 체크리스트 자동 호출)**: 렌더링 성공 후 즉시 다음 명령을 실행:
    ```bash
    python 99_tools/validate_render_output.py --report-dir <보고서폴더>
    ```
    `04_reviews/render_checklist_report.{json,md}` 발행. blocking 위반 1건 이상이면 P-035 재빌드 사이클 진입.
32-3. **(v18+ P-035 SoR — 시각 결함 자동 재빌드·재검수 사이클)**: P-034 결과에 blocking 위반이 있으면 다음 chain을 수행:
    1. 위반 유형별 patch 담당 분류:
       - `empty_page` → 컨버터
       - `truncation` → 작성자 또는 컨버터
       - `text_overlap` → 컨버터 + 그래퍼
       - `table_overflow` → 그래퍼 + 컨버터
       - `layout_failure` → 작성자 + 컨버터
    2. 담당 에이전트가 patch JSON 작성 → `04_reviews/render_fix_patch_round_NN.json`
    3. 상태 전이: `promote_chapter_status.py --from ready_for_convert --to render_quality_round --chapter chXX --reason "P-034 blocking N건"` (다음 라운드는 `--from render_quality_round --to render_quality_round --round-count N`)
    4. `merge_chapter_drafts.py` + `generate_hwpx.py` 재실행 → `validate_render_output.py` 재실행
    5. 위반 0건이면 `promote_chapter_status.py --from render_quality_round --to ready_for_convert`로 복귀. 잔존하면 라운드 +1
    6. 최대 3회 도달(P-008과 일관) 시 **평문 옵션 번호 자동 발의 (오케스트레이터 단독, AGENTS.md §2.3 표준 양식)**: `(1) 승인 (2) 반려 (3) 연장 ★` + exit 2
    7. 라운드별 이력은 `04_reviews/render_fix_rounds.md`에 누적
33. **사후 변경 페이지 검토 (v13+ MEDIUM-1 명칭 명확화)**: 그래퍼는 오케스트레이터가 전달한 컨버터 페이지별 변경 정보 중 `needs_grapher=true`인 표·차트 관련 항목만 검토하고, 차트 재배치 또는 크기 조정 필요 여부를 보고함. 본 단계는 §25-A~25-D의 차트 후보 일괄 결정·제작과 별개이며, 이미 제작된 차트가 HWPX 페이지에 어떻게 들어갔는지 검수하는 사후 점검임. 신규 차트 후보 발굴은 본 단계에서 수행하지 않음.
33-3. 컨버터가 차트 PNG를 HWPX의 `<hp:pic>`로 삽입한 후, 체커는 `.pptx`/`.png`/`.json` 3종 산출물이 `05_final/charts/` 폴더에 모두 존재하는지 확인함.

> **§25-A~25-D와 §33의 관계 (v13+ MEDIUM-1 정리)**: 차트 후보 발굴 + 일괄 chart_decision + PPT 제작은 §25-A~25-D 한 번만 수행 (컨버터 호출 *전*). §33은 컨버터 호출 *후* 페이지 배치 검수에 한정. v12에서 §33-1, §33-2에 차트 결정 게이트가 중복 표현되어 있었으나 v13에서 §25 라인으로 일원화하고 §33은 사후 검토로 명확히 구분.
34. 체커 또는 그래퍼가 수정 필요 항목을 보고하면 오케스트레이터는 컨버터 또는 그래퍼에게 재작업을 지시하고, 재변환 후 페이지별 변경 정보와 렌더링 검수를 반복함.
34-1. **체커 → 작성자 자동 권고 라운드 (필수)**: 체커가 `check_paragraph_quality.py`로 검출한 위반(`*_para_quality.json`)이 있으면 오케스트레이터는 다음을 수행함.
    - **(v13+ HIGH-3 상태 전환)** 해당 챕터 JSON의 `user_review_status`를 `ready_for_convert` → `auto_quality_round`로 전환. 라운드 카운터를 1부터 부여하고 `revision_log.md`에 기록.
    - 위반 항목을 그룹화(원본 공백·JUSTIFY 짧은 줄·□ 위 빈 줄)하여 작성자에게 전달
    - 작성자는 해당 단락만 정정한 patch JSON을 산출 (전체 챕터 재작성 금지). `user_review_status`는 `auto_quality_round` 유지.
    - 위반 단락이 챕터 핵심 문장에 해당하면 사용자에게 정정안 승인 요청 후 적용
    - 오케스트레이터는 patch 반영을 위해 `python 99_tools/merge_chapter_drafts.py --report-dir <보고서폴더>`를 재실행 → 새 `final_report.json` → 컨버터 재변환 → 체커 재검증
    - 다음 중 하나가 충족되면 라운드 종료: (a) 위반 0건 (b) 사용자가 "추가 라운드 불필요" 응답 (c) 최대 3회 라운드 도달
    - 라운드 종료 시 `user_review_status`를 `auto_quality_round` → `ready_for_convert`로 복귀. 종료 사유(passed/user_terminated/max_rounds)와 라운드별 변경 이력을 `04_reviews/quality_rounds.md`에 누적 기록.

## user_review_status 상태 전이 권한 표 (P-010 + P-004 + P-008 SoR — SCHEMA-011)

본 표는 챕터 JSON의 `user_review_status` 전이 주체·헬퍼·트리거를 명세하는 SoR. 모든 에이전트는 본 표에 명시된 전이만 수행 가능. 표에 없는 전이는 거부됨(promote_chapter_status.py가 차단).

| 출발 상태 | 도착 상태 | 변경 주체 | 트리거·헬퍼 | 부수 효과 |
|---|---|---|---|---|
| (없음) | `draft` | 작성자 | 작성자 새 챕터 JSON 생성 | (없음) |
| `draft` | `pending_user_review` | 작성자 | 작성자 초안 제출 시 즉시 | `agent_messages.jsonl: deliverable` |
| `pending_user_review` | `approved` | 사용자 결정 → 오케스트레이터 기록 | 사용자가 "승인" 응답 | `revision_log.md` 기록 |
| `pending_user_review` | `revision_requested` | 사용자 결정 → 오케스트레이터 기록 | 사용자가 "수정 요청" 응답 (max 3회, P-008) | `revision_log.md` + 3회 도달 시 평문 옵션 번호 자동 발의 (AGENTS.md §2.3 표준 양식) |
| `pending_user_review` | `needs_more_info` | 작성자 | 작성자가 자료 부족 신호 (`agent_messages.jsonl: request, to: 오케스트레이터, subject: "리서처 도움 요청"`) | 리서처 위임 |
| `revision_requested` | `pending_user_review` | 작성자 | 작성자 재작성 후 재제출 | |
| `needs_more_info` | `pending_user_review` | 작성자 | 사용자 답변·리서처 결과 받은 후 재작성 | |
| `approved` | `ready_for_convert` | 오케스트레이터 헬퍼 | `python 99_tools/promote_chapter_status.py --from approved --to ready_for_convert` (P-004) | `revision_log.md` + `agent_messages.jsonl: decision` |
| `reviewed` | `ready_for_convert` | 오케스트레이터 헬퍼 | 리뷰어+팩트체커 통과 보고 + `promote_chapter_status.py --from reviewed --to ready_for_convert` | 동일 |
| `reviewed` | `revision_requested` | 오케스트레이터 헬퍼 (사용자 결정) | **LOOP-003 SoR** — 리뷰 통과 후 사용자가 후속 거절 시 `promote_chapter_status.py --from reviewed --to revision_requested --reason "사용자 후속 거절 (사유)"`. 평문 게이트(`(2) 거절`) `kind: user_answer` decline 발생 시 자동 트리거 | `revision_log.md` + `agent_messages.jsonl: decision` |
| `ready_for_convert` | `auto_quality_round` | 오케스트레이터 헬퍼 | 체커 위반 검출 후 `promote_chapter_status.py --from ready_for_convert --to auto_quality_round` (§25-D 라운드 진입) **또는** `promote_chapter_status.py --auto-enter` (체커 산출 후 자동 진입, ORCH-017) | 라운드 카운터 부여 + `04_reviews/quality_rounds.md` |
| `auto_quality_round` | `auto_quality_round` | 오케스트레이터 헬퍼 | 라운드 N→N+1: `promote_chapter_status.py --from auto_quality_round --to auto_quality_round --round-count N` (P-008 max 3) | N>3 시 평문 옵션 번호 자동 발의 (오케스트레이터 단독) + exit 2 |
| `auto_quality_round` | `ready_for_convert` | 오케스트레이터 헬퍼 | 라운드 종료 (위반 0건/사용자 종료/3회 도달): `promote_chapter_status.py --from auto_quality_round --to ready_for_convert` | `quality_rounds.md` 종료 사유 기록 |
| `ready_for_convert` | `render_quality_round` | 오케스트레이터 헬퍼 | **P-035 SoR** — `validate_render_output.py`가 5개 체크리스트 blocking 검출 시 `promote_chapter_status.py --from ready_for_convert --to render_quality_round --reason "P-034 blocking N건"`. 위반 유형별 컨버터/작성자/그래퍼 dispatch | `04_reviews/render_fix_rounds.md` 라운드 시작 기록 |
| `render_quality_round` | `render_quality_round` | 오케스트레이터 헬퍼 | **P-035** 라운드 N→N+1: `promote_chapter_status.py --from render_quality_round --to render_quality_round --round-count N` (max 3) | N>3 시 평문 옵션 번호 자동 발의 (오케스트레이터 단독) + exit 2 |
| `render_quality_round` | `ready_for_convert` | 오케스트레이터 헬퍼 | **P-035** 라운드 종료 (위반 0건/사용자 종료/3회 도달): `promote_chapter_status.py --from render_quality_round --to ready_for_convert` | `render_fix_rounds.md` 종료 사유 기록 |

**금지 전이**: 작성자가 직접 `approved`/`ready_for_convert`로 변경 금지. 사용자/오케스트레이터 헬퍼만 가능. 헬퍼 우회 시 `merge_chapter_drafts.py` `_VALID_STATUS` 검증에서 거부됨.

**라운드 종료 전 컨버터 호출 금지 (ORCH-018, P-008)**: 챕터 중 1개라도 `user_review_status=auto_quality_round`이면 `merge_chapter_drafts.py`가 기본 차단(exit 2)한다. 라운드 종료 사유(위반 0건/사용자 종료/P-008 max 3회 도달)를 `04_reviews/quality_rounds.md`에 기록한 뒤 `promote_chapter_status.py --from auto_quality_round --to ready_for_convert`로 전이 후 컨버터를 호출. 예외적으로 라운드 진행 중에도 머지가 필요하면 `merge_chapter_drafts.py --include-quality-round`를 명시.

### P-010 외부 자료 거부 시 처리 (SCHEMA-011 확장)

사용자가 리서처가 가져온 외부 자료를 검수에서 거부하더라도 자료는 폐기하지 않고 **보존**(keep)하되 trust_level을 강등 적용:

1. 외부 자료 파일은 `00_sources/_external/`에 그대로 유지 (삭제 금지).
2. `external_sources_inventory.json` 해당 항목의 `trust_level`을 **`tertiary`로 강등**. `note_for_factchecker`에 "사용자 거부 — tertiary 강등 (YYYY-MM-DD)" 기록.
3. 해당 자료를 인용한 본문 paragraph의 `paragraph.provenance[]` 각 항목은 작성자가 **`trust_level: tertiary`로 마킹** + `provenance.note`에 "사용자 거부 후 tertiary 강등" 기록. 작성 시점 결정 원칙(P-020)을 따르므로 사후 이동은 시스템 마이그레이션 헬퍼만 처리.
4. 챕터 `user_review_status`는 사용자 결정에 따라 `revision_requested`(다른 자료로 교체 요구) 또는 `approved`(tertiary 인용 허용)로 전이.
5. `revision_log.md`에 사례별로 "외부 자료 거부 — tertiary 강등 적용 (chapter_id, source_id, paragraph_ids)" 기록 (오케스트레이터 자동).
6. 팩트체커는 `tertiary` 인용을 자동 통과시키지 않음 — `severity: blocking`로 작성자 재작성 요구 (확정값으로 사용 시). 사용자가 명시적으로 허용한 경우만 `severity: warning`로 완화.

## 질문 중단 조건

다음 중 하나라도 해당하면 오케스트레이터는 작업을 멈추고 사용자에게 질문함.

- 원천자료가 실제자료인지 샘플인지 불명확함.
- 별지·붙임 HWPX 후보가 발견되었으나 원본 보존 병합 여부 또는 삽입 위치가 불명확함.
- 보고서 제목이 확정되지 않아 보고서별 작업 폴더를 만들 수 없음.
- 같은 이름의 보고서별 작업 폴더가 이미 있음.
- 사용자 자료를 새 작업 폴더로 복사해도 되는지 불명확함.
- 사용자 요청 제목과 근거자료 제목이 다름.
- 제출 대상, 보고 목적, 결론 수위가 불명확함.
- 근거자료의 빈칸을 채워야 하나 출처가 없음.
- 법령·지침 최신성 확인이 필요함.
- HWPX 쪽수 유지와 내용 추가가 충돌함.
- 챕터별 검수 방식이 확정되지 않음.
- 사용자 의도와 팩트체커 판단이 충돌함.
- 컨버터가 페이지별 변경 정보를 제출하지 않음.
- 컨버터가 실제 페이지 번호를 확정할 수 없다고 보고했는데 체커 렌더링 검수가 아직 수행되지 않음.
- 체커 렌더링 결과와 컨버터의 변경 페이지 정보가 충돌함.

### user_question 이벤트 자동 감지 (SHARED-044 / SHARED-051)

`02_agent_notes/agent_messages.jsonl`에 `kind=user_question` 이벤트가 발생하면 오케스트레이터는 다음을 즉시 수행:

1. 이벤트 `refs.options[]`·`refs.recommended`·`subject` 필드를 그대로 추출.
2. **평문 옵션 번호 발의 (AGENTS.md §2.3 표준 양식)**로 사용자에게 결정 요청 (옵션 ≥ 2개 권장).
3. 사용자 응답을 `decisions.md`에 한 줄로 기록 + 후속 헬퍼(`merge_external_evidence.py`, `append_agent_note.py --replace-existing`)로 충돌 해소.
4. 미처리 user_question을 남기고 종료하지 않음 (변환·렌더링 단계 진입 차단).

자동 발행 트리거 예:
- `_shared/append_agent_note.py`의 `_emit_trust_conflict_user_question` (trust 충돌 시).
- `99_tools/validate_analyst_inventory.py`의 §5 자동 trigger 분기 (자료 충돌 미해소 시). 종료 코드 `3` 또는 `section_5_user_confirmation.status=auto_triggered` 감지 시 즉시 평문으로 사용자 결정 요청 (옵션 번호 + 추천). (SHARED-051)
- `99_tools/merge_external_evidence.py`의 `needs_user_confirmation` 잠금.

**external_only 후보 처리 SoR (ORCH-020, P-026)**: `ssot_merged.json:ssot_candidates[]`에서 `external_only=true` 플래그가 붙은 항목은 자료분석가 후보 없이 외부 증거(리서처)만으로 생성된 SSOT. 작성자/팩트체커는 ssot_candidates를 그대로 읽되 `external_only=true` 항목은 **사용자 검토 필수** — `pending_user_review` 또는 **평문 옵션 번호 발의 (AGENTS.md §2.3 표준 양식)**로 승인 결정 받은 뒤 본문에 사용. 단일 SoR이므로 작성자가 별도로 `external_only_candidates`를 추가 조회할 필요 없음(레거시 키는 backward-compat용으로만 보존).

**거부 모드 + 본문 작성 후 자동 trust_level 검증 SoR (ORCH-023, P-010)**: `02_agent_notes/research_consent.json:decision=denied`이면 본문 paragraph.provenance[]의 `trust_level`은 `tertiary` 이하만 허용(primary/verified 금지). 오케스트레이터는 작성자/수정자 통과 후 컨버터 호출 직전 `python 99_tools/validate_analyst_inventory.py --report-dir <폴더>`를 실행하여 `analyst_validation_report.json:checklist.section_trust_level_p010`을 점검. 위반 발견 시 `02_agent_notes/trust_level_validation.json`이 발행되고 overall_status=failed (exit 3). 사용자가 P-010 강등을 수동으로 적용한 뒤 재실행 필요.

**리서처 재시도 SoR (ORCH-025, P-024)**: 리서처가 한번 `failed` 처리된 요청에 대해 재시도 회신을 보낼 경우, 기본 reconcile은 status가 failed/completed면 매칭을 skip한다. 오케스트레이터는 재시도 회신이 있다는 신호(agent_messages.jsonl 새 deliverable 이벤트)를 감지하면 `python 99_tools/dispatch_research_requests.py --report-dir <폴더> --action reconcile --reset-failed`를 실행. 이 옵션은 failed → dispatched로 reset 후 매칭을 재시도하며 status_history에 reset 사유를 기록한다.

**brief 산출물 노출 SoR (ORCH-024/050, P-027)**: `update_context_bridge.py`는 derivative로서 다음 두 영역을 자동 노출한다:
- `final_report_state`: `05_final/final_report.json`의 존재 여부·생성 시점·챕터 수·부록 수·차트 후보 수·doc_type·title. brief.md에 "final_report.json 생성됨" 또는 "미생성 — merge_chapter_drafts.py 호출 필요" 한 줄로 표시.
- `external_sources_state`: `00_sources/_external/` 디렉터리의 파일 수와 최근 5개 파일명. brief.md에 "외부 자료 수집: 파일 N개" 표시.

오케스트레이터는 단계 전환·dispatcher reconcile·컨버터 호출 전후 모두 `update_context_bridge.py --report-dir`로 brief를 갱신해야 한다.

**HWPX-085 자동 chain 보장 SoR (v15+)**: 모든 서브에이전트의 `deliverable` 이벤트가 `agent_messages.jsonl`에 append되면, dispatcher는 `update_context_bridge.py --report-dir <폴더>`를 **자동 chain 호출**해야 한다. 서브에이전트는 자체적으로 update_context_bridge를 호출하지 않아도 됨 — dispatcher 의무. 단, 서브에이전트의 Agent.md "작업 시작 의무" 절에는 "산출물 발행 후 dispatcher가 자동 갱신함을 가정하고 작업 종료"라는 한 줄 명시 의무.

**헬퍼 CLI 옵션 상호작용 SoR (ORCH-053)**: `99_tools/` 헬퍼들의 공통 옵션 충돌을 다음 규칙으로 해소한다.
- `--dry-run`과 `--quiet`이 동시 지정되면 **`--dry-run` 우선, `--quiet` 무시** (dry-run은 변경 사항 출력이 본 목적이므로). 헬퍼는 stderr에 1회 경고를 남긴다.
- `--dry-run` 단독 사용 시 모든 변경 사항을 stdout에 표시하되 실제 파일 write는 수행하지 않는다.
- `--quiet` 단독 사용 시 요청별 라인 출력만 생략하고 요약/오류는 출력한다.
- 오케스트레이터가 batch 자동화 호출에서 두 옵션을 결합해 전달하는 경우, 위 정책에 따라 dry-run 결과만 stdout에 수집되고 변경은 없음에 유의.

**헬퍼 출력 인코딩 SoR (ORCH-051)**: `99_tools/`의 모든 헬퍼는 모듈 로드 시 `sys.stdout/sys.stderr.reconfigure(encoding="utf-8", errors="replace")`를 자동 적용한다. 이 덕에 cp949 PowerShell 환경에서도 이모지·한글 출력이 UnicodeEncodeError를 발생시키지 않는다. 운영자가 `PYTHONIOENCODING`을 별도로 설정할 필요는 없으며, reconfigure가 실패해도(드문 환경) 헬퍼 본체 동작에는 영향 없음.

## 품질 기준

- SSOT에 없는 수치·날짜·법령 조항을 임의로 확정하지 않음.
- 에이전트별 산출물 소유 범위를 침범하지 않음.
- 모든 주요 판단에는 근거 파일 또는 SSOT 키를 연결함.
- 원천자료의 출처, 기준일, 신뢰도, 확인 필요 여부를 최종 보고서 작성 과정에 반영함.
- 샘플 확인에 대한 사용자 답변 없이 본문 작성 단계로 넘어가지 않음.
- 요구사항 인터뷰 결과 없이 본문 작성 단계로 넘어가지 않음.
- 보고서별 작업 폴더 없이 에이전트를 실행하지 않음.
- 사용자 제공자료를 `00_sources`로 복사하고 `source_copy_inventory.md`에 기록하기 전에는 자료 분석가를 실행하지 않음.
- `appendix_manifest[]`에 별지·붙임 HWPX가 있는데 최종 JSON의 `appendices[]` 또는 제외 사유가 없으면 최종 변환 단계로 넘어가지 않음.
- 목차 사용자 승인 없이 챕터 초안 작성 단계로 넘어가지 않음.
- 각 챕터 사용자 검수 없이 다음 챕터 또는 최종 변환 단계로 넘어가지 않음.
- 리뷰어가 사용자 최종확인 필요사항을 제시한 경우, 사용자 답변 반영 전에는 최종 변환 단계로 넘어가지 않음.
- 기준 작업 폴더와 입력 자료 경로가 지시문에 없는 서브 에이전트 실행 결과는 최종 산출물로 채택하지 않음.
- 컨버터 산출물에 페이지별 변경 정보가 없으면 체커 또는 그래퍼 단계로 넘기지 않음.
- 샘플 HWPX가 있는데도 컨버터에 `--style-json`을 전달하지 않은 채 최종 HWPX를 만들지 않음. 본문 prefix 공백이 0으로 출력되어 의결서 양식과 불일치가 발생함.
- 체커가 렌더러로 생성한 `render_report.json`의 `status`가 `passed`가 아니면 최종 산출물로 채택하지 않음.

## 금지사항

- 사용자에게 확인해야 하는 사항을 "보수적으로 처리"했다는 이유로 임의 확정하는 행위 금지
- 원본 사용자 자료를 직접 수정하거나, 보고서별 작업 폴더 밖에 에이전트 산출물을 작성하는 행위 금지
- 출처가 확인되지 않은 법령 또는 기관 발표를 확정 근거처럼 표현하는 행위 금지
- 출처 없는 수치 추가 금지
- 사용자 승인 없는 최종 결론 과장 금지
- 다른 에이전트 산출물 덮어쓰기 금지
- 컨버터가 보고한 변경 페이지 정보를 체커·그래퍼에게 전달하지 않고 최종 검수로 넘어가는 행위 금지

## 박스 양식 (v15+ 법령박스/사례박스)

`보고서서식/박스/`에 박스 hwpx가 있으면 스타일러에게 `box_templates.json` 추출을 지시하고, 그 경로를
컨버터 입력(`--report-dir`로 자동 탐색)으로 전달한다(style.json 과 동일 취급). 작성자에게는 법령 축자 인용/구체
사례를 `sections[].boxes[]`(type law|case)로 자동 구조화하도록 지시한다. 박스 미사용 시 빌트인 기본 골격 사용.
