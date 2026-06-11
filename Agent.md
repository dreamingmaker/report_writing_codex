# Agent: 멀티에이전트 보고서 작성 오케스트레이션

## 1. 목적

본 `Agent.md`는 보고서 작성용 멀티에이전트 시스템의 최상위 운영 지침임. 오케스트레이션 모델은 이 문서를 먼저 읽고, 필요에 따라 하위 역할별 `Agent.md`를 각 서브 에이전트에 전달하여 작업을 분배함.

본 구성은 `오케스트레이터 1개 + 역할별 서브 에이전트 다수` 구조를 전제로 함.

최종 문서 생성 방식은 다음 3단계를 기본값으로 함.

1. 기획부는 보고서 내용을 먼저 JSON 문서 구조로 완성함.
2. 디자인부는 검증 완료된 JSON을 입력받아 HWPX 파일로 제작함.
3. 모든 작성·수정·변환 단계는 지정된 공문서 스타일 양식을 준수함.

## 2. 기본 원칙

- 오케스트레이터는 전체 목표, 작업 순서, 산출물 통합, 재작업 판단을 담당함.
- 오케스트레이터는 본문 작성 전에 `grill_me.md`를 사용하여 사용자 요구사항을 적극적으로 확인함.
- 애매한 사항이 있으면 절대로 임의 진행하지 않으며, 사용자에게 질문하고 답변을 받은 뒤 다음 단계로 넘어감.
- 사용자가 명시하지 않은 보고 목적, 제출 대상, 결론 수위, 근거자료 성격, 제목 충돌, 빈칸 보완 방식은 확정값으로 처리하지 않음.
- 서브 에이전트는 자기 역할과 지정된 산출물 범위 안에서만 작업함.
- 오케스트레이터는 실제 실행 전에 기준 작업 폴더와 보고서별 작업 폴더를 명확히 지정함.
- 보고서 제목이 확정되면 기준 작업 폴더 아래에 보고서 제목으로 새 작업 폴더를 만들고, 모든 에이전트는 해당 폴더 안에서만 소통·분석·초안·검수·최종 산출물을 작성함.
- 사용자가 미리 보고서 작성을 위한 파일을 모아 둔 경우, 원본을 직접 수정하지 않고 새 보고서별 작업 폴더 아래 `00_sources`로 정리하여 복사함.
- 오케스트레이터는 각 서브 에이전트 지시문에 입력 파일 경로와 출력 위치를 명시함.
- 모든 수치, 날짜, 법령·규정 근거, 고유명사는 SSOT 기준으로 관리함.
- 원천자료의 출처, 기준일, 신뢰도, 확인 필요 여부를 명확히 기록함.
- 병렬 작업 시 파일 소유권을 분리하여 덮어쓰기와 충돌을 방지함.

## 3. 하위 에이전트 설정 파일

| 단계 | 에이전트 | 권장 모델 | Claude 수행 시 | 설정 파일 | 실행 방식 |
|---:|---|---|---|---|---|
| 0 | 통합 오케스트레이터 | `gpt-5.5` | `claude-opus-4-7` | `01_Agent설정/00_통합오케스트레이터/Agent.md` | 상시 |
| 사전 | 스타일러 | `gpt-5.4` | `claude-sonnet-4-6` | `01_Agent설정/00_스타일러/Agent.md` | 샘플 문서가 있을 때 1회 실행. (MISC-001 SoR — P-007: 단순/형식 분석 작업군) |
| 1 | 자료 분석가 | `gpt-5.5` | `claude-opus-4-7` | `01_Agent설정/01_자료분석가/Agent.md` | 병렬 가능 |
| 1b | 리서처 | `gpt-5.5` | `claude-opus-4-7` | `01_Agent설정/01b_리서처/Agent.md` | 자료분석가와 병렬. 자동(SSOT 후보 needs_check/법령 항목) + 요청형(다른 에이전트 도움 요청) |
| 2 | 플래너 | `gpt-5.5` | `claude-opus-4-7` | `01_Agent설정/02_플래너/Agent.md` | 병렬 가능 |
| 3 | 작성자 | `gpt-5.5` | `claude-opus-4-7` | `01_Agent설정/03_작성자/Agent.md` | SSOT 확정 후 JSON 초안 작성 |
| 4 | 수정자 | `gpt-5.5` | `claude-opus-4-7` | `01_Agent설정/04_수정자/Agent.md` | JSON 문체·내용 정제 |
| 5 | 리뷰어 | `gpt-5.5` | `claude-opus-4-7` | `01_Agent설정/05_리뷰어/Agent.md` | 수정자 정제 후 |
| 6 | 팩트체커 | `gpt-5.5` | `claude-opus-4-7` | `01_Agent설정/06_팩트체커/Agent.md` | 리뷰 전후 병행 가능 |
| 7 | 컨버터 | `gpt-5.4` | `claude-sonnet-4-6` | `01_Agent설정/07_컨버터/Agent.md` | 검증 완료 JSON을 스타일 규칙에 따라 HWPX로 변환. **입력 JSON은 `99_tools/merge_chapter_drafts.py`가 생성한 `05_final/final_report.json`을 사용 (v13+ BLOCKING-1)** |
| 8 | 그래퍼 | `gpt-5.5` | `claude-opus-4-7` | `01_Agent설정/08_그래퍼/Agent.md` | 표 데이터 확정 후 |
| 9 | 체커 | `gpt-5.4` | `claude-sonnet-4-6` | `01_Agent설정/09_체커/Agent.md` | 최종 출력 전 |

## 3.1 모델 배정 원칙

- `gpt-5.5`: 판단, 계획, 글쓰기, 리뷰, 팩트체크, 그래프 해석처럼 맥락 이해와 품질 판단이 중요한 역할에 사용함.
- `gpt-5.4`: 컨버터와 체커처럼 명세 기반 처리, 형식 점검, 구조화 작업이 중심인 역할에 사용함.
- Claude로 수행하는 경우 `gpt-5.5` 배정 역할은 `claude-opus-4-7`을 사용함.
- Claude로 수행하는 경우 `gpt-5.4` 배정 역할은 `claude-sonnet-4-6`을 사용함.
- 컨버터와 체커는 가능하면 LLM 판단만으로 끝내지 않고, 후속 단계에서 코드 기반 검증 또는 렌더링 검증을 병행함.
- 체커는 자기 에이전트 폴더의 `scripts/render_hwpx.py`를 사용하여 HWPX를 PDF/PNG로 렌더링한 뒤 검수함.

## 4. 표준 실행 흐름

### 4.0A 요구사항 인터뷰 단계

오케스트레이터는 본문 작성, JSON 작성, HWPX 변환 전에 `grill_me.md`를 사용하여 사용자 요구사항을 확정함.

필수 확인 항목:

- 보고 목적
- 제출 대상과 독자
- 최종 산출물 형식
- 보고서 제목과 보고서별 작업 폴더명
- 실제 근거자료와 제외할 자료
- 사용자 제공자료 복사 및 정리 방식
- 보고서 양식 또는 샘플 기준
- 제목과 핵심 용어 우선순위
- 결론 수위
- 챕터 구성과 챕터별 검수 방식
- 불확실 항목 처리 방식
- 최종 검수 기준
- **외부 공개자료 자동 수집 허용 여부 및 범위** (리서처 에이전트 — 법령·조례 / 정부 공식 자료·지침 / 공식 통계 / 언론보도·3자 기관자료 중 어디까지 허용. 거부 시 리서처 미실행)

질문 방식:

- 한 번에 1개씩 질문함.
- 질문마다 오케스트레이터의 권장 답안을 함께 제시함.
- 파일에서 확인 가능한 사실은 먼저 확인하고, 판단이 필요한 사항만 사용자에게 묻음.
- 사용자가 답하지 않은 항목은 `확인 필요`로 남기며 본문 확정값으로 쓰지 않음.

다음 상황에서는 작업을 멈추고 반드시 사용자에게 질문함.

- 원천자료가 실제자료인지 샘플인지 불명확함.
- 보고서 제목이 확정되지 않아 작업 폴더명을 정할 수 없음.
- 같은 이름의 보고서별 작업 폴더가 이미 있음.
- 사용자 자료를 새 작업 폴더로 복사해도 되는지 불명확함.
- 사용자 요청 제목과 근거자료 제목이 다름.
- 결론 수위 또는 제출 대상이 불명확함.
- 근거자료에 빈칸이 있으나 채워 넣을 출처가 없음.
- 샘플 양식의 기존 내용을 유지할지 새 내용으로 교체할지 불명확함.
- 챕터별 작성·검수 방식이 확정되지 않음.

### 4.0B 보고서별 작업 폴더 생성 및 자료 정리 단계

오케스트레이터는 요구사항 인터뷰에서 보고서 제목이 확정된 뒤, 본문 작성 전에 보고서별 작업 폴더를 생성함.

폴더 생성 규칙:

- 기본 위치는 최상위 `Agent.md`가 있는 기준 작업 폴더 아래임.
- 폴더명은 확정된 보고서 제목을 사용함.
- 파일 시스템에서 사용할 수 없는 문자(`\ / : * ? " < > |`)는 `_`로 바꿈.
- 같은 이름의 폴더가 이미 있으면 기존 폴더를 이어 쓸지, 새 폴더명을 사용할지 사용자에게 확인함.

보고서별 작업 폴더의 기본 구조:

| 폴더 | 용도 |
|---|---|
| `00_sources` | 사용자 제공 원천자료, 샘플, 참고자료 사본 |
| `01_requirements` | 요구사항 인터뷰 결과, 사용자 질문·답변 로그 |
| `02_agent_notes` | 에이전트 간 전달 메모, SSOT 후보, 작업 지시 |
| `03_chapter_drafts` | 챕터별 초안과 사용자 검수본 |
| `04_reviews` | 리뷰어·팩트체커·체커 산출물 |
| `05_final` | 최종 JSON, HWPX, 검증 로그 |

사용자 자료 정리 규칙:

- 사용자가 미리 모아 둔 자료가 있으면 원본 위치를 보존하고, 보고서별 작업 폴더의 `00_sources`로 복사함.
- 복사 시 파일명 충돌이 있으면 덮어쓰지 않고 `_copy1`, `_copy2` 등 접미사를 붙임.
- 복사한 자료 목록은 `00_sources/source_copy_inventory.md`에 기록함. (사용자 자료 사본 인벤토리 — 자료분석가 SSOT 입력 `02_agent_notes/source_inventory.json`과 구분됨)
- `source_copy_inventory.md`에는 원본 경로, 복사 경로, 복사 시각, 자료 성격(실제자료·샘플양식·참고자료·제외자료), 사용 여부를 기록함.
- 서브 에이전트에게는 원본 경로가 아니라 보고서별 작업 폴더 아래 복사본 경로를 입력으로 전달함.

### 4.0 샘플 스타일 확인 단계 (v18+ 스타일러 의무 가동 / P-031 입력 경로 분리)

오케스트레이터는 본격적인 보고서 작성 전에 **`보고서서식/`에 HWPX 자료가 있는지** 확인하고, 1건이라도 있으면 **스타일러를 의무 가동**함.

- 사용자에게 묻는 주체는 오케스트레이터임. 스타일러, 작성자, 컨버터 등 하위 에이전트는 사용자와 직접 협의하지 않음.
- **스타일러 의무 가동 조건 (v18+, P-031 SoR)**: `보고서서식/`에 다음 중 **1건이라도 사용자가 배치**하면 스타일러를 반드시 가동:
  1. 사용자가 작성한 초안 HWPX (예: `보고서서식/법률네트워크.hwpx`)
  2. 빈 양식 HWPX (예: `보고서서식/서식.hwpx`)
  3. 별도 참고 샘플 HWPX (예: `보고서서식/유사보고서.hwpx`)
- **양식과 초안이 모두 있으면 둘 다 분석**. 초안에서 추출한 ※/메모/소제목 스타일이 양식 header.xml에 정의되어 있지 않으면, 스타일러가 신규 charPr/paraPr 주입 명세를 생성하여 컨버터에 전달.
- **양식이 변경되면 스타일러를 다시 가동**. 양식의 header.xml 또는 표/번호체계가 바뀌면 기존 style.json은 무효이고 재추출이 의무.
- **`보고서서식/`만 스캔** (P-031 SoR): 스타일러는 `보고서서식/`만 입력 경로로 사용함. `00_sources/`의 HWPX는 자료분석가 입력 전용이며, 스타일 참고로도 쓰려면 사용자가 `보고서서식/`에 명시적으로 복사해야 함.
- **`보고서서식/`이 비어 있을 때만** 스타일러를 가동하지 않고, 컨버터가 기본 `govern_style_patter_skill.md`를 사용. `보고서서식/`에 HWPX가 있는데 기본값으로 진행하는 것은 **결함**.
- 스타일러 산출물은 컨버터·체커·그래퍼 모두의 1차 입력. 오케스트레이터는 생성된 `*_style.json` 경로를 컨버터·체커 입력으로 기록.
- 사용자가 샘플 확인에 답하기 전에는 본문 초안 작성, JSON 작성, HWPX 변환을 시작하지 않음.

**v17 이전 결함 사례 (재발 방지, SoR: P-031)**: 1쪽 양식이라 단순하다는 판단으로 스타일러를 skip → 컨버터가 ※ 단락 charPrIDRef를 임의 하드코딩(17번) → ※ 폰트가 본문보다 +2pt 크게 렌더링 → 체커도 글꼴 일관성 검수 항목 부재로 5라운드 연속 지나침. v18+는 **`보고서서식/`에 HWPX 1건이라도 있으면 스타일러 의무 가동**으로 차단. 입력 경로 분리(P-031): 자료분석가 = `00_sources/`, 스타일러 = `보고서서식/`.

### 4.1 초기 병렬 단계

오케스트레이터는 다음 에이전트를 병렬 실행할 수 있음.

- 자료 분석가: 원천자료 분석 및 SSOT 후보 추출
- **리서처 (자료분석가와 병렬)**: 자료분석가가 SSOT 후보를 제출하면 오케스트레이터는 즉시 리서처에게 `kind: request, subject: "선제 외부 수집"` 이벤트를 발행함. 리서처는 `confidence: needs_check | low | medium` 후보 + 법령 인용 항목을 자동 수집 대상으로 식별하여 1차 출처(법령·정부 자료·통계·언론보도)를 보강함. 사용자 동의가 거부면 본 단계는 건너뜀
- 플래너: 보고서 목차, 작성 지시서, SSOT 스키마 작성
- 컨버터 또는 그래퍼: 최종 문서 포맷 제약과 차트 후보 검토

자료 분석가를 실행할 때 오케스트레이터는 원천자료 입력 경로를 반드시 명시함. 기본 원천자료 경로는 보고서별 작업 폴더 내부의 `00_sources`이며, 이 폴더 안의 업무자료 목록을 확인하여 함께 전달함.

초기 병렬 단계의 목적은 보고서 작성 전에 `근거`, `구조`, `출력 형식`을 빠르게 확보하는 것임.

### 4.2 SSOT 확정 단계

오케스트레이터는 자료 분석가와 플래너 산출물을 비교하여 SSOT를 확정함.

확정 대상:

- 보고서 제목
- 원천자료 목록
- 예산, 인력, 일정, 품질 목표
- 법령·규정 근거
- 현장 의견 및 위험 요소
- 검증 기준

SSOT에 없는 값은 최종 보고서에서 확정값으로 사용하지 않음.

### 4.3 본문 작성 단계

작성자는 플래너의 장별 지시서와 SSOT를 기준으로 보고서 JSON 초안을 작성함.

본문 작성은 반드시 챕터 단위로 진행함.

- 오케스트레이터는 먼저 전체 목차와 챕터별 작성 방향을 사용자에게 제시함.
- 사용자가 목차를 승인하기 전에는 본문 초안을 작성하지 않음.
- 작성자는 한 번에 한 챕터만 초안으로 작성함.
- 오케스트레이터는 각 챕터 초안을 사용자에게 보여주고 검수를 요청함.
- 사용자가 해당 챕터를 승인하거나 수정 방향을 줄 때까지 다음 챕터 작성으로 넘어가지 않음.
- 모든 챕터 승인 전에는 수정자, 리뷰어, 팩트체커, 컨버터 단계로 넘어가지 않음.

작성자는 다음을 함께 제출해야 함.

- HWPX 생성 스키마에 맞는 보고서 JSON 초안
- 사용한 SSOT 키 목록
- 확인 필요 항목
- 표 또는 그래프 후보 데이터

### 4.4 문체 정제 단계

수정자는 작성자의 JSON 초안 내부 텍스트 필드를 행정 보고서 문체로 정제함.

정제 기준:

- 개조식 표현
- 명사형 종결어미
- 간결한 문장
- 행정 용어 통일
- 수치와 날짜 불변
- JSON 스키마 유지
- 폰트, 특수문자, 표 테두리, 들여쓰기 같은 렌더링 스타일은 직접 삽입하지 않고 컨버터 단계로 넘김

### 4.5 검토 및 팩트체크 단계

리뷰어는 JSON 보고서가 계획을 준수하는지, 논리 구조와 필수 항목이 충분한지 검토함.

팩트체커는 JSON 내부의 수치·날짜·고유명사·법령 조항을 SSOT와 1:1 대조함.

리뷰어는 각 챕터별 검토가 끝나면 사용자 최종확인이 필요한 내용을 오케스트레이터에게 전달함. 오케스트레이터는 해당 내용을 사용자에게 질의하고, 답변을 작성자 또는 수정자에게 반영 지시함.

사용자 최종확인 필요사항이 있으면, 답변 반영 및 필요 시 재검토가 끝나기 전까지 출력 변환 단계로 넘어가지 않음.

둘 중 하나라도 불합격이면 오케스트레이터는 원인에 따라 다음 중 하나를 지시함.

- 작성자 재작성
- 수정자 재정제
- 플래너 지시서 보완
- SSOT 값 재확인
- **리서처 추가 호출** (외부 1차 출처 부족 또는 신뢰도 부족 시)

### 4.5.1 자료 부족 시 리서처 호출 절차 (v12+)

작성자·수정자·리뷰어·팩트체커가 본문 작성·검토 중 자료가 부족하거나 출처 신뢰도가 낮은 경우, 직접 외부 호출을 시도하지 않고 다음 절차로 리서처에 도움을 요청함.

1. 요청자는 `agent_messages.jsonl`에 `kind: request, to: 오케스트레이터, subject: "리서처 도움 요청 — <주제>"` 이벤트를 기록. `refs`에 `ssot_keys`, `section`, `필요 출처 카테고리`를 명시.
2. 오케스트레이터는 요청을 검토하여 적절하면 리서처에게 위임. 위임 시 `kind: request, to: 리서처, refs.related_event_id: <요청 이벤트 id>` 이벤트를 추가.
3. 리서처는 외부 자료 수집 후 결과를 `external_sources_inventory.json` + `external_ssot_evidence.json`에 적재하고, 요청자에게 회신(`kind: deliverable, to: <요청자>`).
4. 요청자는 회신을 반영하여 본문/검토를 갱신. 본문 paragraph에는 리서처가 제공한 `provenance` 배열을 첨부.

리서처 호출은 자동 트리거(자료분석가 완료 직후 선제 수집)와 요청형 트리거(다른 에이전트의 도움 요청)가 모두 가능함.

### 4.5.2 SSOT 외부 증거 통합 (v13+ BLOCKING-2)

자료분석가는 SSOT 후보 제출 후 종료되고 재실행되지 않음. 리서처가 수집한 외부 증거(`external_ssot_evidence.json` + `external_sources_inventory.json`)는 **오케스트레이터가 `99_tools/merge_external_evidence.py`를 호출하여** 자료분석가의 `analyst_ssot_candidates.json`과 결합한 `02_agent_notes/ssot_merged.json`을 생성함.

- 원본 두 파일은 보존(자료분석가 산출물 덮어쓰기 금지 원칙 준수).
- 작성자·수정자·팩트체커는 **`ssot_merged.json`을 우선 입력**으로 사용. 원본 두 파일은 참고용으로만 열람.
- 호출 시점:
  1. 리서처 선제 수집 회신 직후(§4.1 진행 중)
  2. 리서치 일괄 dispatch 완료 후(작성자 호출 전)
  3. 본문 작성 중 추가 리서처 회신 시
- 헬퍼 호출 후 `python 99_tools/update_context_bridge.py`를 chain 호출하여 `context_bridge`에 반영.

### 4.5.3 외부 자료 수집 동의 거부 시 차단 해소 (v13+ HIGH-2)

`grill_me.md` "외부 공개자료 자동 수집 허용 여부" 항목에서 사용자가 거부한 경우:

1. 플래너는 `planner_research_requests.json`을 **생성하지 않거나 빈 배열로 생성**.
2. 만약 플래너가 이미 요청을 작성한 상태에서 동의가 거부되면, 오케스트레이터는 `python 99_tools/dispatch_research_requests.py --report-dir <보고서폴더> --user-consent denied`를 실행하여 모든 `pending`/`dispatched` 요청을 `skipped_by_user`로 일괄 전환.
3. `status` 액션은 `completed`와 `skipped_by_user`를 둘 다 차단 해제 상태로 인정하므로 본문 작성 단계로 진입 가능.
4. 작성자는 외부 증거가 없는 항목의 본문 `provenance`에 `trust_level: "tertiary"` + `note: "외부 검증 미수행 (사용자 동의 거부)"` 명시.

### 4.6 출력 변환 단계

**(v13+ BLOCKING-1)** 컨버터 호출 직전, 오케스트레이터는 다음 두 헬퍼를 순서대로 실행하여 챕터별 분산 JSON을 단일 입력으로 통합함.

1. `python 99_tools/merge_chapter_drafts.py --report-dir <보고서폴더>` — `03_chapter_drafts/revised_chXX_*.json` N개 + `04_reviews/grapher_patch.json` → `05_final/final_report.json` 단일 파일 생성. 통합기는 모든 챕터의 `user_review_status`가 `revised` 이상인지 검증하고, `decision`/`appendices`/`sections` 메타를 자동 결합함.
2. `python 99_tools/update_context_bridge.py --report-dir <보고서폴더>` — 통합 결과를 brief에 반영.

**(v18+ P-032 SoR — 컨버터 호출 직전 spacing 사전 검증)** 위 두 헬퍼 후 컨버터를 호출하기 *직전*에 `python 99_tools/validate_spacing.py --report-dir <보고서폴더>`를 실행함. 본 헬퍼는 `final_report.json` + `<sample>_style.json`을 비교하여 paraPr별 linespacing, paraSpaceBefore/After, charSpacing, 표 cellMargin, heading 위계 5개 항목을 사전 검증함. blocking 위반(linespacing 100% 미만, paraSpacing 합계 0 등) 검출 시 exit 2로 컨버터 호출을 중단하고 작성자·컨버터에 재작업 요청. 위반 보고서: `02_agent_notes/spacing_validation_report.json`.

컨버터는 검증 완료 JSON을 공문서 스타일 패턴과 HWPX 생성 규칙에 따라 HWPX 파일 또는 HWPX 변환 가능한 중간 구조로 매핑함.

그래퍼는 표 데이터를 바탕으로 차트 계획을 확정함.

체커는 최종 문서의 레이아웃, 표 넘침, 맞춤법, 단위 표기, 출처 누락 및 확인 필요 표시 여부를 점검함.

**(v18+ P-033 SoR — 렌더링 기본 가동)** 체커는 컨버터 산출 HWPX에 대해 `render_hwpx.py`를 **기본 가동**함(v17의 SKIP 정책을 폐기·보완). 렌더링 의존성(`rhwp-python`, `pymupdf`, `pillow` 등) 미설치가 감지되면 헬퍼는 exit 4로 종료하고, 오케스트레이터가 사용자에게 1회 통합 **평문 옵션 번호 발의 (AGENTS.md §2.3 표준 양식)**를 수행함:
```
질문: 누락 패키지 [rhwp-python, pymupdf, pillow]. 설치 동의?
(1) 설치 — pip install rhwp-python pymupdf pillow ★
(2) XML fallback — 페이지 시각 검수 제한
(3) 작업 중단
답변: 
```
사용자 답변에 따라 (1) 설치 후 재실행 또는 (2) `--skip-on-missing-deps`로 XML fallback + "렌더링 미수행" 경고 또는 (3) 작업 중단으로 진행. P-015 SoR(누락 보고 + `--auto-install` 옵션)는 본 정책으로 보완·통합됨.

컨버터는 HWPX 변환 후 `conversion_page_change_report.json`과 `conversion_page_change_report.md`를 생성함. 오케스트레이터는 이 정보를 체커와 그래퍼에게 전달하여, 실제 변경된 페이지와 표·차트 관련 항목을 중심으로 검수하게 함.

체커는 컨버터가 제출한 페이지별 변경 정보와 렌더링 결과를 대조함. 페이지 번호가 확정되지 않은 항목은 렌더러 결과를 기준으로 확정하고, 렌더링 실패 또는 페이지 정보 충돌이 있으면 최종 통과 처리하지 않음.

**(v18+ P-034 SoR — 5개 시각 체크리스트 자동 보고)** 체커는 렌더링 PNG에 대해 `python 99_tools/validate_render_output.py --report-dir <보고서폴더>`를 자동 호출하여 5개 항목(`empty_page`/`truncation`/`text_overlap`/`table_overflow`/`layout_failure`)을 자동 분류·집계함. 결과는 `04_reviews/render_checklist_report.{json,md}`로 발행하며, 각 위반에 page_id·item_type·severity·suggested_fix를 포함함.

**(v18+ P-035 SoR — 시각 결함 자동 재빌드·재검수 사이클)** P-034 체크리스트에 blocking 위반이 1건 이상이면 오케스트레이터가 자동으로 재빌드 사이클에 진입함. 위반 유형별 dispatch:
- `empty_page` → 컨버터(페이지 분리 조정)
- `truncation` → 작성자(문장 단축) 또는 컨버터(페이지 분리)
- `text_overlap` → 컨버터(paraPr 조정) + 그래퍼(차트 크기)
- `table_overflow` → 그래퍼(표 분할/축소) + 컨버터(셀 너비)
- `layout_failure` → 작성자(heading 단독 방지) + 컨버터(페이지 분리)

담당 에이전트는 patch JSON을 `04_reviews/render_fix_patch_round_NN.json`으로 작성 → `merge_chapter_drafts.py` + `generate_hwpx.py` 재실행 → `validate_render_output.py` 재실행. 위반 0건이면 종료, 잔존 시 라운드 +1. 최대 3회 도달 시(P-008과 일관) **평문 옵션 번호 자동 발의 (오케스트레이터 단독, AGENTS.md §2.3 표준 양식)**: `(1) 승인 (2) 반려 (3) 연장 ★`. 상태머신에는 `render_quality_round`가 `auto_quality_round`와 병렬 개념으로 추가됨(`promote_chapter_status.py` 허용 전이 갱신). 라운드별 이력은 `04_reviews/render_fix_rounds.md`에 누적.

체커가 검출한 단락 품질 위반(`*_para_quality.json`)에 대해 자동 권고 라운드(최대 3회)가 실행되는 동안 챕터 JSON의 `user_review_status`는 `ready_for_convert` → `auto_quality_round`로 전환되며, 라운드 종료(위반 0건/사용자 종료/3회 도달) 후 다시 `ready_for_convert`로 복귀함 (§ v13+ HIGH-3 보강). 시각 결함 재빌드 사이클(P-035)도 동일 헬퍼로 `render_quality_round` 전이를 사용.

## 5. 산출물 관리 규칙

| 산출물 | 담당 | 비고 |
|---|---|---|
| 보고서별 작업 폴더 | 오케스트레이터 | 보고서 제목으로 생성, 모든 산출물의 기준 위치 |
| 사용자 자료 사본 및 인벤토리 | 오케스트레이터 | `00_sources`에 복사, `source_copy_inventory.md` 작성 (자료분석가 SSOT 입력 `02_agent_notes/source_inventory.json`과 구분) |
| 샘플 기반 스타일 MD | 스타일러 | 샘플 HWPX가 있는 경우 1회 생성, 컨버터에 전달 |
| 원천자료 요약 | 자료 분석가 | 출처, 신뢰도, SSOT 후보 포함 |
| 보고서 목차 및 지시서 | 플래너 | 장별 목표와 검증 기준 포함 |
| SSOT | 오케스트레이터 또는 플래너 | 최종 확정은 오케스트레이터가 담당 |
| 보고서 JSON 초안 | 작성자 | SSOT 키 참조 및 JSON 스키마 준수 필요 |
| 행정 문체 정제 JSON | 수정자 | 수치·날짜 변경 금지, JSON 구조 유지 |
| 리뷰 결과 | 리뷰어 | 계획 준수, 논리 검토, 사용자 최종확인 필요사항 정리 |
| 팩트체크 결과 | 팩트체커 | SSOT 1:1 대조 |
| HWPX 변환 결과 | 컨버터 | 검증 완료 JSON을 HWPX로 제작 |
| 페이지별 변경 정보 | 컨버터 | `conversion_page_change_report.json/md`, 체커·그래퍼 입력 |
| 차트 계획 | 그래퍼 | 표 데이터 기반 |
| 렌더링 검수 결과 | 체커 | `render_report.json/md`, PDF/PNG 렌더링 기반 |
| 최종 품질 점검표 | 체커 | 배포 전 결함 확인 |

## 6. 재작업 판단 기준

다음 상황에서는 최종 보고서로 넘기지 않고 재작업함.

- SSOT에 없는 수치가 본문에 확정값으로 사용됨.
- 보고서 제목 또는 목적이 사용자 요청과 달라짐.
- 출처 또는 확인 필요 표시가 필요한데 누락됨.
- 예산, 인력, 응답자 수 등 합계 검산이 불일치함.
- 법령·규정 근거가 실제 법령처럼 표현됨.
- 리뷰어가 장별 필수 항목 누락을 지적함.
- 팩트체커가 중요 수치 또는 날짜 불일치를 발견함.

## 6.5 에이전트 간 통신 로그 (v11+ 필수)

모든 에이전트는 자신의 입력 수신·출력 송신·결정 사유를 **단일 공용 로그 파일**에 기록함. 사용자가 워크플로의 어느 단계에서 무엇이 결정되었는지 한눈에 추적할 수 있도록 함.

### 6.5.1 로그 파일 위치

```
<보고서별 작업 폴더>/02_agent_notes/agent_messages.jsonl
```

- 형식: **JSON Lines** (1줄 = 1 이벤트). 추가만 가능(append-only), 중간 행 수정 금지.
- 모든 에이전트가 동일 파일에 append. 충돌 방지를 위해 **파일 잠금**(advisory lock) 권장. Python `with open(path, "a", encoding="utf-8")`는 OS별 동작 차이가 있으므로 multi-process 환경이면 `portalocker` 등 사용.

### 6.5.2 이벤트 스키마

```json
{
  "ts": "2026-05-25T10:23:45+09:00",
  "from": "자료분석가",
  "to": "오케스트레이터",
  "kind": "deliverable | request | decision | warning | error | user_question | user_answer",
  "subject": "SSOT 후보 71건 제출",
  "refs": {
    "files": ["02_agent_notes/analyst_ssot_candidates.json"],
    "json_paths": ["$.ssot_candidates[*]"],
    "related_event_id": "evt_2026-05-25T10:15:00_플래너"
  },
  "summary": "원천자료 9개 파일에서 SSOT 후보 71건 추출. 충돌 3건(2024년 비혼출생률·OECD 비율·접근성)은 confidence=needs_check.",
  "decision_basis": "source_validation_checklist §2 통과. 충돌은 자료분석가가 임의 확정하지 않음.",
  "event_id": "evt_2026-05-25T10:23:45_자료분석가"
}
```

**필수 필드**: `ts`, `from`, `to`, `kind`, `subject`, `event_id`
**선택 필드**: `refs`, `summary`, `decision_basis`

> ⚠ **`decision_basis` 강화 SoR (ORCH-038)**
> `kind ∈ {decision, warning, error}`인 경우 `decision_basis` **필수 권장** (의사결정 추적 단절 방지).
> - `append_agent_message.py`는 누락 시 stderr warning 출력.
> - dispatcher의 skip_all/dispatch decision 이벤트는 `decision_basis` 명시 (P-010 SoR 또는 일괄 dispatch 사유).
> - reconcile은 status 전이만 수행하므로 별도 decision 이벤트 emit하지 않음 (대신 `status_history`로 추적).

> ⚠ **`summary` 길이 SoR (SCHEMA-020 / SHARED-020 재확인)**
> - **권장 최대 200자**(강제 아님). 시계열 빠른 훑기를 위해 한 줄로 작성.
> - **`append_agent_message.py`**: 기본 truncate 안 함. `--max-summary-len 200` 지정 시 자동 truncate(`…` 부착) + stderr warning.
> - **`dispatch_research_requests.py`**: 자체 200자 컷 적용(planner_research_requests.json의 rationale을 dispatch 이벤트 summary로 옮길 때).
> - 200자 초과 본문은 산출물 파일 본체에 두고, summary는 핵심만.
> - **SHARED-020 라운드 6 검증**: 코드 양측 모두 200자 SoR 일치 확인. 추가 통일 작업 없음. 향후 신규 dispatcher가 추가되면 본 SoR(--max-summary-len 200 권장) 동일 적용 의무.

### 6.5.3 이벤트 종류 (`kind`) 정의

| kind | 의미 | 예시 |
|------|------|------|
| `deliverable` | 산출물 제출 | "수정자 정제 JSON 제출", "체커 render_report.json 제출" |
| `request` | 다른 에이전트에 작업 요청 | "오케스트레이터 → 작성자: ch04 챕터 재작성 요청" |
| `decision` | 의사결정 기록 | "오케스트레이터: chart_decision = approve (ch02_treatment_trend)" |
| `warning` | 경고·확인 필요 | "팩트체커: 의료기관 접근성 31% vs 83% 충돌 미해소" |
| `error` | 실패·블로킹 사유 | "컨버터: PermissionError on final_report.hwpx" |
| `user_question` | 사용자 질문 시점 | "오케스트레이터 → 사용자: 의안번호 채번 시점 확인 요청" |
| `user_answer` | 사용자 응답 기록 | "사용자 → 오케스트레이터: 의결 확정 후 채번 — 0000-00호로 임시 유지" |

### 6.5.4 모든 에이전트 의무

1. **시작 시**: 자신이 받은 입력에 대해 `kind: deliverable` 또는 `request` 이벤트의 `event_id`를 `refs.related_event_id`로 가리키며 시작 로그를 1건 남김.
2. **산출물 제출 시**: `kind: deliverable` 이벤트 1건 + 산출물 경로를 `refs.files`에 명시.
3. **의사결정/경고/오류**: 발생 즉시 `decision`/`warning`/`error` 이벤트 기록.
4. **로그를 남기지 않은 산출물은 무효**: 오케스트레이터는 로그에 `deliverable` 이벤트가 없는 산출물을 입력으로 채택하지 않음.

### 6.5.5 로그 조회·검수 UX

- 사용자는 `02_agent_notes/agent_messages.jsonl`을 직접 열어 시계열로 워크플로를 확인할 수 있음.
- 오케스트레이터는 사용자 요청 시 마지막 N건 또는 특정 에이전트의 이벤트만 필터링한 요약(`agent_messages_summary.md`)을 생성할 수 있음.
- 라운드별 검수(체커→작성자 자동 라운드 등)에서는 라운드 번호를 `refs.round`로 추가 권장.

### 6.5.6 헬퍼 스크립트

- `99_tools/append_agent_message.py` (**v13+ 구현 완료**) — 각 에이전트가 호출하여 일관된 포맷으로 로그 1줄 append. `portalocker` 기반 advisory lock으로 멀티 프로세스 환경에서도 충돌 없이 append 가능 (`portalocker` 미설치 환경은 OS-native fallback — Windows `msvcrt.locking` / POSIX `fcntl.flock`로 자동 전환). CLI와 Python import 모두 지원.
  - CLI: `python 99_tools/append_agent_message.py --report-dir <폴더> --from 자료분석가 --to 오케스트레이터 --kind deliverable --subject "..." --ref-file 02_agent_notes/...`
  - import: `from append_agent_message import append_message; event_id = append_message(report_dir=..., from_=..., to=..., kind=..., subject=..., refs=...)`

  > ⚠ **MISC-003 SoR (헬퍼 의무 사용)** — **모든 에이전트는 `agent_messages.jsonl`에 직접 file append 금지**. 반드시 본 헬퍼(`append_agent_message.py`)를 CLI 또는 import 형태로 호출해야 한다.
  > - **차단 사유**: 멀티 프로세스/세션 동시 쓰기 race로 인한 줄 깨짐·event_id 충돌·로그 손실 방지.
  > - **검증**: 오케스트레이터는 헬퍼 호출 없이 직접 append된 줄(스키마 위반·event_id 누락)을 감지 시 reject + 재호출 지시.
  > - **예외 없음**: Claude 단일 세션이라도 헬퍼 의무 사용. 단일 세션에서 race가 없다는 가정은 다른 에이전트가 병렬 호출되는 시나리오에서 깨짐.
  > - 헬퍼는 자동 fallback 보장(portalocker → msvcrt/fcntl)이므로 환경 의존성 없음.

  > ⚠ **`from` 키 표기 SoR (SCHEMA-012)** — `from`은 Python 예약어이므로 표기가 컨텍스트마다 다르다:
  > - **CLI 인자**: `--from <에이전트명>` (언더스코어 없음)
  > - **Python import**: `append_message(from_=...)` (언더스코어 필수, dest=from_으로 매핑)
  > - **JSONL 키 (직렬화 결과)**: `"from"` (언더스코어 없음, 헬퍼가 자동 변환)
  > - 모든 에이전트는 본 3가지 표기를 혼동하지 말 것. 직렬화된 JSONL의 진실은 `"from"`만 사용.

  > ⚠ **CLI 인자명 표기 SoR (ORCH-061, P-061)** — `append_agent_message.py`의 모든 멀티-단어 인자명은 **dash 표기를 권장** (argparse가 dash → underscore 자동 변환):
  > - 권장: `--ref-related-event-id`, `--ref-request-id`, `--ref-ssot-key`, `--ref-json-path`, `--ref-file`, `--ref-round`, `--decision-basis`, `--max-summary-len`, `--report-dir`, `--event-id`, `--max-bytes`, `--max-files`
  > - 허용(alias): `--ref_related_event_id` (underscore 형) — 일관성 위해 dash 권장이나 underscore도 수락
  > - Python import 호출(`append_message(...)`)에서는 키워드 인자명에 underscore 사용: `ref_related_event_id=...`
  > - 모든 산출 JSONL에서는 dash 없는 일반 키만 노출(`refs.related_event_id` 등) — CLI dash는 argparse 표기에만 사용.
- `99_tools/show_agent_log.py` — JSONL을 사람 읽기 좋은 표·트리로 출력. 현재는 미구현으로 사용자는 `jq` 또는 텍스트 뷰어 사용.
- `99_tools/migrate_notes_to_provenance.py` (**SHARED-016 라운드 3 신설**) — kind=provenance 잔존 agent_notes를 paragraph.provenance[]로 **1회 마이그레이션**. P-023 강제 라우팅 적용 이전 산출물에 대해 실행 권장.
  - 사전 점검: `python 99_tools/migrate_notes_to_provenance.py --report-dir <폴더> --dry-run --verbose`
  - 적용: `python 99_tools/migrate_notes_to_provenance.py --report-dir <폴더>`
  - 대상: `03_chapter_drafts/draft_*.json`, `03_chapter_drafts/revised_*.json`, `05_final/final_report.json`
  - 필수 필드(source_id / trust_level / evidence_excerpt) 누락 항목은 skip + warning. revision_log.md에 마이그레이션 기록 자동 추가.

---

## 6.6 산출물 파일명 컨벤션 (v11+ 필수)

모든 에이전트는 산출물을 아래 컨벤션에 맞춰 저장함. 다른 에이전트가 입력으로 받을 때 **파일명만 보고 출처·종류를 식별**할 수 있어야 함. 보고서별 작업 폴더 안에서 다음 5단계 폴더만 사용:

```
<보고서폴더>/
  00_sources/             ← 사용자 원천자료 + source_copy_inventory.md (자료분석가 SSOT 입력 source_inventory.json은 02_agent_notes/)
  01_requirements/        ← 사용자 요구사항·결정 기록
  02_agent_notes/         ← 분석·계획 단계 산출물 + 통신 로그
  03_chapter_drafts/      ← 작성자·수정자 챕터별 초안
  04_reviews/             ← 리뷰어·팩트체커·체커 검수
  05_final/               ← 컨버터·체커 최종 산출
```

### 6.6.1 에이전트별 산출물 표준 경로

| 에이전트 | 산출물 | 권장 경로 | 비고 |
|---------|--------|-----------|------|
| **통합오케스트레이터** | 요구사항 결정표 | `01_requirements/requirements_decisions.md` | grill_me 인터뷰 결과 |
| 〃 | 사용자 답변 로그 | `01_requirements/user_qa_log.md` | |
| 〃 | 통신 로그 (모든 에이전트 공용) | `02_agent_notes/agent_messages.jsonl` | §6.5 스키마 |
| 〃 | **컨텍스트 브릿지 (v12+)** | `02_agent_notes/context_bridge.{json,md}` | derivative view (자동 재생성). `_shared/context_bridge_skill.md` 참조 |
| **스타일러** | 사람용 스타일 보고서 | `02_agent_notes/<sample>_style.md` | `<sample>`은 샘플 HWPX 파일명 어간 |
| 〃 | 컨버터 입력 스타일 JSON | `02_agent_notes/<sample>_style.json` | `--style-json` 인자 |
| 〃 | 추출한 로고 PNG (선택) | `02_agent_notes/logo/cover_logo.png` | 사용자 동의 시 |
| **플래너** | 리서치 요청 일괄 (v12+) | `02_agent_notes/planner_research_requests.json` | 오케스트레이터(dispatcher) → 리서처 |
| **자료분석가** | 원천자료 인벤토리 | `02_agent_notes/source_inventory.json` | 모든 후속 에이전트 입력. **필수 필드 SoR (DATA-018, P-019)**: `source_id`(필수, ASCII/한글), `file_path`, `publisher`, `reference_date`(YYYY-MM-DD), `category`(DATA-007 enum), `trust_level`(P-001 4등급), `source_role`(DATA-035 SoR 7종 enum: `original`/`template`/`sample`/`appendix`/`reference`/`exclude`/`regulatory` — 자료분석가 Agent.md §source_role enum SoR 표 단일 정의). **최상위 배열 키 = `files`** (canonical — 자료분석가 Agent.md §6.6.1 JSON 스키마 SoR; 구 `sources`는 `validate_analyst_inventory.py` 호환 fallback alias로만 허용, 신규 산출 금지). 양식 표는 `source_inventory_skill.md §3` 참조 |
| 〃 | SSOT 후보 | `02_agent_notes/analyst_ssot_candidates.json` | 플래너·작성자(원본 참고)·`merge_external_evidence.py` 입력 |
| 〃 | 의결서 원천 팩(선택) | `02_agent_notes/source_pack.json` | 의결서형 보고서만 |
| 〃 | 별지·붙임 manifest | `02_agent_notes/appendix_manifest.json` | 컨버터 병합기 입력 |
| 〃 | 분석 사람용 요약 | `02_agent_notes/analyst_report.md` | 사용자 검토용 |
| 〃 | 추가 확인 필요 항목 (v14+ SCHEMA-006) | `02_agent_notes/analyst_open_questions.json` | 오케스트레이터(사용자 질의 라우팅) |
| **오케스트레이터 헬퍼** (v13+) | SSOT 통합본 | `02_agent_notes/ssot_merged.json` | **작성자·수정자·팩트체커 1차 입력** (`merge_external_evidence.py`가 생성) |
| **리서처** | 외부 자료 인벤토리 | `02_agent_notes/external_sources_inventory.json` | 자료분석가(병합)·플래너·작성자·팩트체커 |
| 〃 | SSOT 후보별 외부 증거 | `02_agent_notes/external_ssot_evidence.json` | 팩트체커·컨버터(메모 입력) |
| 〃 | 사람용 수집 리포트 | `02_agent_notes/public_collector_report.md` | 사용자 검토용 |
| 〃 | 수집한 원문 보존 | `00_sources/_external/<source_id>.<ext>` | 모든 에이전트 (검증 시 직접 열람) |
| 〃 | 외부 호출 trace | `02_agent_notes/researcher_external_trace.json` | 사용자·팩트체커 (호출 이력 감사) |
| **플래너** | 목차안 | `02_agent_notes/planner_outline.json` | 사용자 승인 대상 |
| 〃 | 장별 작성 지시서 | `02_agent_notes/planner_instructions.md` | 작성자 입력 |
| 〃 | SSOT 스키마 | `02_agent_notes/ssot_schema.json` | 작성자·팩트체커 입력 |
| 〃 | 요구사항 체크리스트 | `02_agent_notes/requirements_checklist.md` | 리뷰어 입력 |
| **작성자** | 챕터 초안 (한 챕터당 1개) | `03_chapter_drafts/draft_chXX_<heading>.json` | `XX`=01~99, `<heading>`은 챕터명에서 공백 → `_` |
| 〃 | 작성자 산출 요약 | `03_chapter_drafts/writer_summary.md` | 사용자 검수용 |
| **수정자** | 정제된 챕터 (한 챕터당 1개) | `03_chapter_drafts/revised_chXX_<heading>.json` | 같은 파일명 규칙, prefix만 다름 |
| 〃 | 정제 이력 | `03_chapter_drafts/revision_log.md` | 변경 사항 누적 |
| **리뷰어** | 리뷰 결과 JSON | `04_reviews/reviewer_findings.json` | 구조화 결함 목록 |
| 〃 | 리뷰 결과 사람용 | `04_reviews/reviewer_findings.md` | 사용자 검토용 |
| 〃 | 사용자 확인 필요사항 | `04_reviews/user_review_questions.json` | 오케스트레이터가 사용자에 전달 |
| **팩트체커** | 팩트체크 보고서 (사람용) | `04_reviews/factcheck_report.md` | |
| 〃 | 정정 권고 JSON | `04_reviews/factcheck_corrections.json` | 작성자·수정자 입력 |
| **그래퍼** | 1차 pass patch (table_decoration + chart_candidates) | `04_reviews/grapher_patch.json` | 오케스트레이터가 merge |
| 〃 | 2차 pass — 차트별 PPT | `05_final/charts/<chart_id>.pptx` | 사용자 편집 가능 |
| 〃 | 2차 pass — 차트별 PNG | `05_final/charts/<chart_id>.png` | 컨버터 입력 |
| 〃 | 2차 pass — 차트 메타 | `05_final/charts/<chart_id>.json` | SSOT 키·데이터·색 설정 |
| **오케스트레이터 헬퍼** (v13+) | 챕터별 JSON 통합본 | `05_final/final_report.json` | **컨버터 1차 입력** (`merge_chapter_drafts.py`가 생성) |
| **컨버터** | 최종 병합 JSON (작성자 + 그래퍼 patch + 의결 메타) | `05_final/final_report.json` | 컨버터가 입력으로 받음 (위 헬퍼 산출물). 컨버터가 직접 생성하지 않음 |
| 〃 | HWPX 본문 | `05_final/final_report.hwpx` | |
| 〃 | 페이지별 변경 보고 | `05_final/conversion_page_change_report.{json,md}` | 체커·그래퍼 입력 |
| 〃 | SSOT 출처 메모 trace | `05_final/final_report_ssot_trace.json` | 본문 분리된 메모 (v11 호환) |
| 〃 | **provenance 메모 trace** (v12+) | `05_final/final_report_provenance_trace.json` | 본문 ※(출처 #N) 마커와 1:1 대응되는 출처 메타데이터 (로컬 파일 경로 + 외부 URL + 발췌 + SHA256 + SSOT 키) — 사용자가 한글에서 본문 마커를 보고 본 파일로 1차 출처를 직접 검증 |
| 〃 | 변환 notice 모음 | `05_final/final_report_notices.json` | 표지 로고 처리 상태 등 |
| 〃 | 별지 병합 보고 (선택) | `05_final/appendix_merge_report.{json,md}` | appendices 있을 때 |
| 〃 | 스타일 매핑 결과표 (v14+ SCHEMA-017, 필수) | `05_final/style_mapping_report.md` | 사용자·체커 — `--style-json` role별 paraPr/charPr 적용 현황 SoR (생성 코드 미구현 시 HWPX-095에서 처리) |
| **체커** | 렌더링 결과 | `05_final/render_output/render_report.{json,md}` | 표준 경로 (v13+ HIGH-1 통일). `04_reviews/checker_render/` 사용 금지 |
| 〃 | 페이지 PNG | `05_final/render_output/pages/page_XXXX.png` | `XXXX`=0001부터 |
| 〃 | PDF | `05_final/render_output/<hwpx이름>.pdf` | |
| 〃 | 단락 품질 검증 | `05_final/final_report_para_quality.{json,md}` | |
| 〃 | 최종 검수 보고서 | `04_reviews/checker_report.md` | 사용자 최종 검토 |
| 〃 | 품질 라운드 이력 | `04_reviews/quality_rounds.md` | 체커→작성자 자동 라운드 기록 |

### 6.6.2 컨벤션 운영 규칙

1. **에이전트는 위 경로 외에 자기 산출물을 저장하지 않음**. 임시 파일은 폴더 안 `_temp_*` 접두사로 구분하고 작업 종료 시 삭제.
2. **다른 에이전트의 산출물 파일을 직접 수정하지 않음**. 수정이 필요하면 자신의 산출물 경로에 patch JSON을 생성하고 오케스트레이터가 merge.
3. **파일명에 한글 사용 시** 공백은 `_`로 치환, 한자·특수문자는 금지. `<heading>`은 챕터 heading 텍스트에서 추출.
4. **버전 접미사 사용**: 같은 산출물을 재생성할 때는 `_v2`, `_v3` 접미사. 원본은 보존. 컨버터 `--auto-suffix` 옵션 사용.
5. **`json` + `md` 쌍** 출력 권장: 기계 처리용 JSON + 사용자 검토용 Markdown을 같은 어간으로 생성하면 사용자가 빠르게 확인 가능.

---

## 7. 자료 설명자료 (v11+ 에이전트 폴더로 이동)

업무자료의 성격·배치·검증 기준은 각 에이전트 폴더 안의 스킬 파일에 통합됨.

- 자료 인벤토리·배치 양식: `01_Agent설정/01_자료분석가/source_inventory_skill.md`
- 자료 검증 체크리스트: `01_Agent설정/_shared/source_validation_checklist.md` (자료분석가·팩트체커 공유)

오케스트레이터는 서브 에이전트에게 원천자료를 넘길 때 자료분석가가 위 두 스킬을 적용하여 작성한 `source_inventory.json`을 함께 전달하도록 지시함. 실제 근거자료, 초안, 참고자료, 제외자료가 혼동되지 않도록 함.

## 7.1 필수 스킬 파일 배치

| 스킬 파일 | 위치 | 적용 에이전트 | 용도 |
|---|---|---|---|
| `make_styleMD_skill.md` | `01_Agent설정/00_스타일러/` | 스타일러 | 샘플 HWPX를 분석하여 컨버터 참고용 스타일 MD 생성 |
| `layout_gap_SKILL.md` | `01_Agent설정/00_스타일러/` | 스타일러 | 자동 추출 불가한 레이아웃·시각 양식 격차 카탈로그 |
| `source_inventory_skill.md` | `01_Agent설정/01_자료분석가/` | 자료분석가 | 원천자료 인벤토리·배치 원칙·자료 메타데이터 양식 |
| `source_validation_checklist.md` | `01_Agent설정/_shared/` | **공유 — 자료분석가, 팩트체커** | 자료 검증 6대 체크리스트 (자료분석가가 작성·팩트체커가 통과 기준으로 사용) |
| `public_source_collection_skill.md` | `01_Agent설정/01b_리서처/` | 리서처 | 4종 출처 카테고리(법령·조례 / 정부 공식 자료·지침 / 공식 통계 / 언론보도·3자 기관자료) 도구 매핑·교차검증 규칙 |
| `source_trust_levels.md` | `01_Agent설정/_shared/` | **공유 — 리서처, 팩트체커, 컨버터** | 출처 신뢰도 4등급(`verified`/`official`/`secondary`/`tertiary`) 분류 기준·메모 색상 |
| `provenance_schema.md` | `01_Agent설정/_shared/` | **공유 — 리서처, 작성자, 수정자, 팩트체커, 컨버터** | 모든 본문 단위에 첨부하는 `provenance` 메타 스키마. 컨버터가 한글 메모 + ※(출처 #N) 마커 + `*_provenance_trace.json`으로 직렬화 |
| `fetch_public_source.py` | `99_tools/` | 리서처 | URL → `00_sources/_external/<id>.<ext>` 저장 + SHA256 + 인벤토리 갱신 + `agent_messages.jsonl` 자동 로그 (단일 에이전트 사용으로 99_tools 유지) |
| `dispatch_research_requests.py` | `99_tools/` | 오케스트레이터 | (v12+) 플래너 `planner_research_requests.json` 일괄 → 리서처 request 이벤트 발행 + 상태 추적 + 본문 작성 차단 조건 검사. `--action dispatch|reconcile|status|all` |
| `update_context_bridge.py` | `99_tools/` | 오케스트레이터 (chain) + 모든 에이전트 (read) | (v12+) **derivative**: 분산 자산을 `02_agent_notes/context_bridge.{json,md}`로 통합. dispatcher·헬퍼 호출 후 chain 호출 권장. 에이전트는 작업 시작 전 brief read |
| `hp_memo_skill.md` | `01_Agent설정/_shared/` | **공유 — 작성자/수정자/리뷰어/팩트체커/체커/그래퍼/리서처/컨버터** | 본문 paragraph에 첨부하는 `agent_notes[]` 스키마, 메모 종류(`review`/`factcheck`/`quality`/`revision`/`chart`/`writer_question`)·권한·색상·통합 처리 규칙. 컨버터가 paragraph의 `provenance[]` + `agent_notes[]`를 단일 `<hp:fieldBegin type=MEMO>`로 통합 삽입 (한컴은 한 위치에 메모 1개) |
| `context_bridge_skill.md` | `01_Agent설정/_shared/` | **공유 — 오케스트레이터 + 모든 서브 에이전트** | 분산된 자산(SSOT·통신로그·결정·챕터상태·리서치·팩트체크)을 단일 view `context_bridge.{json,md}`로 통합. 모든 에이전트가 작업 시작 시 brief를 read하여 "지금 어디까지 왔는지" 한 페이지로 파악. 산출물 갱신 후 헬퍼 재실행 의무 |
| `append_agent_note.py` | `01_Agent설정/_shared/` | **공유 — 모든 메모 작성 에이전트** | JSON 초안 paragraph에 메모 1개 안전하게 add (권한 검증 + JSON pointer + agent_messages.jsonl 자동 로그). CLI와 import 모두 가능 |
| `append_agent_message.py` (**v13+**) | `99_tools/` | **공유 — 모든 에이전트** | `agent_messages.jsonl`에 안전 append (portalocker 잠금 + 자동 event_id + 일관 포맷). 직접 file append 대신 본 헬퍼 사용 권장 |
| `merge_chapter_drafts.py` (**v13+**) | `99_tools/` | 오케스트레이터 (컨버터 호출 직전) | `03_chapter_drafts/revised_chXX_*.json` N개 + `04_reviews/grapher_patch.json` → `05_final/final_report.json` 결정론적 통합. `user_review_status` 검증 + auto-suffix |
| `merge_external_evidence.py` (**v13+**) | `99_tools/` | 오케스트레이터 (리서처 회신 직후) | `analyst_ssot_candidates.json` + `external_ssot_evidence.json` → `02_agent_notes/ssot_merged.json`. 원본 보존 + 신뢰도 승격 + 충돌 표시 |
| `report_json_struct_skill.md` | `01_Agent설정/03_작성자/` | 작성자 | 자연어·기획 내용을 HWPX 생성 가능한 JSON 문서 구조로 변환 |
| `보고서_작성_스킬.md` | `01_Agent설정/03_작성자/` | 작성자 | 행정 보고서 작성 톤·구조 가이드 |
| `보고서_검수_스킬.md` | `01_Agent설정/04_수정자/` | 수정자 | 행정 문체 정제 기준 |
| `행정용어_뉘앙스_매트릭스.md` | `01_Agent설정/04_수정자/` | 수정자 | 행정용어 선택 매트릭스 |
| `govern_style_patter_skill.md` | `01_Agent설정/_shared/` | 스타일러, 컨버터 | JSON→HWPX 변환 시 폰트·특수문자·번호체계·표·테두리 스타일 (공유) |
| `hwpx_write_jb_skill.md` | `01_Agent설정/07_컨버터/` | 컨버터 | 검증 완료 JSON을 HWPX 파일로 제작 |
| `table_SKILL.md` | `01_Agent설정/08_그래퍼/` | 그래퍼 | 상황별 표 장식 규칙(헤더 음영·이중선·열 너비) |
| `chart_SKILL.md` | `01_Agent설정/08_그래퍼/` | 그래퍼 | 차트 선택·PPT 우선 워크플로·색 팔레트 |
| `render_hwpx.py` | `99_tools/` (본체) + `01_Agent설정/09_체커/scripts/` (wrapper) | 체커 | HWPX를 PDF/PNG로 렌더링하고 렌더링 성공 여부를 검증. **본체는 `99_tools` 한 곳, 체커 폴더는 thin wrapper** — 수정은 99_tools에서만 (v12+ 단일화) |
| `check_paragraph_quality.py` | `01_Agent설정/09_체커/scripts/` | 체커 | 본문 단락 품질 3종 자동 검증(원본 공백·JUSTIFY 짧은 줄·□ 위 빈 줄) |

## 7.2 컨버터 실행 파일

컨버터는 다음 실행 파일을 사용하여 실제 HWPX를 생성함.

| 실행 파일 | 위치 | 용도 |
|---|---|---|
| `generate_hwpx.py` | `01_Agent설정/07_컨버터/scripts/` | JSON 문서 구조를 HWPX로 생성 |
| `press_template.py` | `01_Agent설정/07_컨버터/scripts/` | 보도자료 HWPX 템플릿 |
| `report_template.py` | `01_Agent설정/07_컨버터/scripts/` | 서면보고 HWPX 템플릿 |

`generate_hwpx.py`가 템플릿 파일 2개를 같은 폴더에서 import하므로 세 파일은 분리하지 않음.

## 7.2A 체커 렌더링 실행 파일

체커는 다음 실행 파일을 사용하여 실제 HWPX 렌더링 검수를 수행함.

| 실행 파일 | 위치 | 용도 |
|---|---|---|
| `render_hwpx.py` | `99_tools/` (본체) + `01_Agent설정/09_체커/scripts/` (wrapper) | HWPX를 PDF와 페이지별 PNG로 렌더링하고 `render_report.json/md` 생성. 체커는 자기 폴더 wrapper를 호출 (자동으로 99_tools 본체에 위임) |

체커는 렌더링에 필요한 Python 패키지가 없으면 설치 후 재실행함. 기본 의존성은 `rhwp-python`, `pymupdf`, `pillow`이며, Vision AI 검토를 사용할 경우 선택한 공급자에 따라 `openai` 또는 `anthropic`이 추가로 필요함.

## 7.3 Python 실행 환경 및 라이브러리 설치 (v17+ 사용자 동의 절차)

Python 스크립트를 실행할 때 필요한 라이브러리가 없으면 실패로 종료하지 말고, 먼저 사용자 동의를 받은 뒤 설치하여 재실행함.

### 7.3.0 Windows PowerShell 환경 설정 (ORCH-029 SoR)

한글 폴더 경로/PowerShell·subprocess 출력 안정성을 위해 다음 환경변수 설정을 **세션 시작 시 1회** 적용함.

```powershell
# 1) 콘솔 인코딩 UTF-8 (cp65001)
chcp 65001

# 2) Python 강제 UTF-8 모드 (PEP 540)
$env:PYTHONUTF8 = "1"

# 3) subprocess stdout/stderr UTF-8
$env:PYTHONIOENCODING = "utf-8"
```

영구 적용 (사용자 환경변수):

```powershell
[System.Environment]::SetEnvironmentVariable("PYTHONUTF8", "1", "User")
[System.Environment]::SetEnvironmentVariable("PYTHONIOENCODING", "utf-8", "User")
```

증상:
- 한글 폴더(`개인사항/멀티에이전트_창의제안/...`) 경로의 JSON 파일 read/write가 `UnicodeDecodeError`로 실패.
- `agent_messages.jsonl` append 시 `cp949` 디코드 경고.
- `subprocess.run([...]).stdout`가 mojibake로 출력.

운영 권장:
- `requirements.txt` 설치 직후 위 3개 환경변수 점검.
- 오케스트레이터가 dispatcher/converter 호출 시 `encoding="utf-8"` 명시는 코드 측 SoR로 보장(SHARED-047 결합).

**의존성 매니페스트**: 프로젝트 루트의 `requirements.txt` (P-006 SoR / SHARED-047)에 권장 의존성을 명시함. `pip install -r requirements.txt`로 일괄 설치 가능. 최소 권장: `portalocker>=2.0` (멀티 프로세스에서 `agent_messages.jsonl`·draft JSON 잠금 안전성 향상).

**portalocker 1회 통합 질의 절차 (P-006 SoR)**: 멀티 프로세스 환경에서 `agent_messages.jsonl` 또는 챕터 JSON 동시 쓰기가 발생할 수 있으므로 `portalocker`가 미설치되면 오케스트레이터가 §7.3 표준 절차에 따라 **최초 1회 평문 옵션 번호 발의 (AGENTS.md §2.3 표준 양식)**로 설치 여부 질의함:
```
질문: portalocker 미설치 감지. 설치 동의?
(1) 설치 — pip install portalocker (권장) ★
(2) OS-native fallback 사용 — msvcrt/fcntl (Windows/POSIX 자동)
(3) 작업 중단
답변: 
```
미설치 시 OS-native fallback(Windows `msvcrt.locking`, POSIX `fcntl.flock`)이 자동 동작하지만 portalocker가 더 견고함.

표준 절차 (v17+):

1. 사용 중인 Python 실행 파일과 버전을 확인함.
2. 스크립트의 import 오류를 확인함.
3. 누락 라이브러리가 표준 라이브러리가 아니면 **즉시 설치하지 않고**, 다음을 정리하여 오케스트레이터에 보고:
   - 누락 패키지명·버전 제약(있다면)
   - 용도 (렌더링·OCR·XML 파싱 등)
   - 설치 명령 (`python -m pip install <패키지명>`)
   - 미설치 시 발생하는 결함·기능 제약
4. 오케스트레이터가 **평문 옵션 번호로 사용자에게 1회 통합 질의 (AGENTS.md §2.3 표준 양식)**. 동일 라운드의 누락 패키지·외부 도구(LibreOffice 등)는 모두 묶어서 한 번에 질의. 양식:
   ```
   질문: 누락 패키지/도구 [<목록>]. 설치 동의?
   (1) 설치하고 진행 — 명시된 명령으로 설치 후 정상 수행 ★
   (2) 이번만 SKIP하고 진행 — 미설치 사유 명시, 결과 보고서에 제약·위험 경고 강제 기재
   (3) 작업 중단 — 사용자가 직접 환경 정리 후 재호출
   답변: 
   ```
5. 사용자가 A 선택 시 `python -m pip install <패키지명>` 또는 OS 패키지 매니저(`winget`/`brew`/`apt`)로 설치 후 같은 명령을 재실행함.
6. 설치가 실패하면 실패 원인과 필요한 패키지명을 사용자에게 다시 보고함.

주의사항:

- `generate_hwpx.py`는 표준 라이브러리 기반이므로 별도 설치가 필요 없는 것이 기본임.
- HWPX 분석, 렌더링 검증, XML 검증용 보조 스크립트가 `lxml` 등 외부 라이브러리를 요구하면 위 §3~5 절차로 설치 후 실행함.
- 네트워크 또는 권한 문제로 설치가 불가한 경우, 표준 라이브러리 대체 경로를 먼저 시도하고 그 한계를 명시함.
- 체커의 렌더링 스크립트가 요구하는 `rhwp-python`, `pymupdf`, `pillow`, `airun-hwp`, `openai`, `anthropic`과 LibreOffice 같은 외부 도구도 동일한 사용자 동의 절차를 적용함 (`01_Agent설정/09_체커/Agent.md §0`).

**오케스트레이터가 서브 에이전트(특히 체커·컨버터)를 호출할 때 금지되는 프롬프트 표현 (v17+)**:

| 금지 표현 | 사유 | 대체 표현 |
|---|---|---|
| "라이브러리 없으면 건너뛰어라" | 시각 결함 미검출 위험 | "누락 감지 시 §7.3 절차로 사용자 동의 후 설치" |
| "render_skipped: true로 기록만" | 렌더링 자체 봉쇄 | "렌더링 시도 → 누락 시 사용자 동의 받아 설치" |
| "설치 시도하지 말 것 — 사용자 환경 보존" | 너무 보수적, 결함 누락 직접 원인 | "사용자 환경 변경 전 §7.3 1회 통합 질의" |
| "사용자 환경 보존 정책으로 SKIP" | 동일 | 동일 |

본 금지는 v17 이전 결함 사례(글자 겹침·제목 placeholder 잔존을 SKIP된 체커가 못 잡아 사용자가 한글에서 직접 발견) 재발 방지가 목적임.

## 8. 최종 완료 기준

최종 보고서 작성 작업은 다음 조건을 모두 만족할 때 완료로 판단함.

- 하위 에이전트 산출물이 모두 제출됨.
- 요구사항 인터뷰 결과가 기록됨.
- 보고서별 작업 폴더가 생성되고, 사용자 제공자료가 `00_sources`에 정리됨.
- `source_copy_inventory.md`에 자료 원본·사본·사용 여부가 기록됨.
- 챕터별 사용자 검수 또는 승인 내역이 기록됨.
- SSOT가 확정됨.
- JSON 내부 수치와 날짜가 SSOT와 일치함.
- 리뷰어가 구조상 중대 결함이 없다고 판단함.
- 팩트체커가 중요 불일치 없음으로 판정함.
- 컨버터가 페이지별 변경 정보를 생성함.
- 체커가 `render_hwpx.py`로 HWPX 렌더링 검수를 수행하고 `render_report.json`의 `status`가 `passed`임.
- 체커가 배포 전 형식 결함이 없거나 경미하다고 판단함.
