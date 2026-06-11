# Shared Skill: 한글 본문 메모(`<hp:memo>`) 작성 — 모든 에이전트 공용

> **이 파일은 정책 v18+에 맞춰 갱신됨 (마지막 갱신: 2026-05-26)**
> - (v18+) §3.4 `style_hint` 필드 추가 — 작성자가 메모 렌더링 방식을 지정
> - (v18+) §4.5 컨버터의 `style_hint == "memo_field"` 분기 처리 명시
> - (v18+) §8 컨버터 의사결정 트리 (정식 한컴 메모 vs 본문 ※ 단락)

본 스킬은 작성자·수정자·리뷰어·팩트체커·체커·그래퍼·리서처가 본문 paragraph에 첨부하는 메모 데이터의 JSON 스키마·작성 규칙·시각화 규칙을 정의함. 모든 메모는 컨버터(`07_컨버터`)가 HWPX 변환 시 한컴 호환 `<hp:fieldBegin type="MEMO">` 구조로 자동 통합 삽입함.

## 1. 메모 종류와 작성 권한

| `kind` | 작성 에이전트 | 용도 | 메모 색상 (한글 표시) |
|---|---|---|---|
| `provenance` | 리서처, 작성자 | 출처·근거 (로컬 파일 + 외부 URL + SHA256 + 발췌 + SSOT 키) | trust_level 따름: verified=초록, official=파랑, secondary=주황, tertiary=빨강 |
| `review` | 리뷰어 | 단락 구조·논리·필수 항목 누락 등 검토 의견 | 주황 |
| `factcheck` | 팩트체커 | SSOT 1:1 대조 결과, 외부 검증 결과, 정정 권고 | severity 따름: blocking=빨강, warning=주황, info=파랑 |
| `quality` | 체커 | 렌더링·맞춤법·페이지 넘침·표 절단 등 형식 결함 | 보라 |
| `revision` | 수정자 | 어휘 교체·문장 분리·정제 사유 | 노랑 |
| `chart` | 그래퍼 | 차트 변환 대상 표시, 차트 ID, 데이터 출처 | 회색 |
| `writer_question` | 작성자 | "확인 필요" 항목 (오케스트레이터를 통해 사용자 질의) | 노랑 |

**권한 규칙**: 각 에이전트는 자기 `kind`만 작성. 다른 `kind` 메모를 임의로 수정·삭제하지 않음 (read-only). 의견이 다르면 같은 paragraph에 자기 `kind` 메모를 추가함.

### 1.1 paragraph 3개 메타 필드 역할 표 (P-009 + P-020 + P-023 SoR)

| 필드 | 작성 주체 | 용도 | 출처 작성 허용? | 본문 출력 여부 |
|---|---|---|---|---|
| **`paragraph.provenance[]`** | 리서처·작성자 (오케스트레이터 경유) | **출처·근거의 단일 SoR**. 로컬 파일/외부 URL/SHA256/발췌/SSOT 키/trust_level/`reference_date` 등 | **유일하게 허용** | 컨버터가 `※(출처 #N)` 인라인 마커 + `<hp:fieldBegin type="MEMO">` + `*_provenance_trace.json`로 변환 |
| **`paragraph.notes[]`** | 작성자·수정자 | **자유 메모**(주석·해설·전제·예외·산식·유의사항 등 사용자가 본문 ※로 읽어야 하는 정보) | **금지** — 출처를 직접 넣지 않음. 마이그레이션 헬퍼가 1회 자동 이동(P-009) | 컨버터가 `※` 단락으로 본문 출력 |
| **`paragraph.system_notes[]`** | **시스템·오케스트레이터·헬퍼 전용** | SSOT 키 trace, 충돌 기록, 자동 라운드 결과, 정책 위반 경고 등 | **금지** (시스템 자동만) | 본문 비공개 — `*_ssot_trace.json` 메타 파일로 추출 |
| **`paragraph.agent_notes[]`** | 리뷰어·팩트체커·체커·수정자·그래퍼·작성자(질문) | 에이전트 간 의사소통 (kind별 권한 다름) | 출처는 `provenance[]`로 라우팅(P-023) | 컨버터가 kind별 색상 메모로 변환 |

**P-023 강제 라우팅**: `kind=provenance`인 메모는 `agent_notes[]`로 들어오면 자동으로 `paragraph.provenance[]`로 라우팅됨. `append_agent_note.py` 헬퍼가 차단·라우팅하며 다음 필수 필드를 검증:
- `--source-id` (필수)
- `--trust-level` ∈ {verified, official, secondary, tertiary} (필수)
- `--evidence-excerpt` (필수, P-017 최대 400자)
- strict 모드(기본)에서 검증 실패 시 `ValueError` 차단. `--lenient` 시 stderr warning + exit 1.

**SHARED-005 trust 충돌 정책**: 동일 `source_id`에 다른 `trust_level`을 push하면:
- strict: `ValueError`로 사용자 결정 요청
- lenient: `conflicting_values[]` 배열에 누적 + worst(최저) trust로 자동 강등 + warning

**P-020 사후 이동 금지**: 작성자/수정자는 작성 시점에만 결정. 사후에 notes ↔ system_notes 간 수동 이동 금지. 시스템이 1회 마이그레이션 헬퍼로만 처리.

> **MISC-009 SoR (notes vs system_notes 자동 분리 deprecated)**: v14 이전 backward compat 자동 분리 로직(`split_notes_by_regex.py`)은 **v15+ deprecated**. 비결정적 분류 위험으로 인해 다음 운영 규칙을 강제:
> - 작성자/수정자는 **작성 시점에 명시적으로** `notes[]`(공개) vs `system_notes[]`(시스템 전용) 중 하나에 직접 기록(WRITE-012 SoR과 동일).
> - 자동 분리 헬퍼는 v14→v15 마이그레이션 **1회만** 사용. 이후 영구 제거(`99_tools/split_notes_by_regex.py` 폐기 예정).
> - v15+ CI 검증: 새 산출물에서 자동 분리 헬퍼 호출 검출 시 build fail.
> - 마이그레이션 헬퍼는 SHARED-016(`migrate_notes_to_provenance.py`)만 허용.

**SHARED-048 컨버터 런타임 안전망**: `paragraph.notes[]`에 `kind=provenance`가 잔존하면(작성자가 `99_tools/migrate_notes_to_provenance.py` 사전 실행을 누락한 경우), 컨버터 `_collect_provenance_for_memos._process_item`이 자동으로 `paragraph.provenance[]`로 이동시키고 `agent_notes[]`에 `factcheck/warning` "paragraph.notes에 kind=provenance 잔존 N건 자동 이동" 메모를 추가함. 사전 정리가 원칙(`migrate_notes_to_provenance.py` 1회 실행 권장).

### 1.2 Kind SoR Table (단일 출처 — P-023 + SHARED-013)

본 표가 모든 코드/문서의 단일 SoR. 새 kind 추가 시 본 표를 먼저 갱신한 뒤 코드(`_KIND_AUTHORS` / `_VALID_KINDS` / `_KIND_DEFAULT_SEVERITY` / `_KIND_LABELS`) 동기화 필수.

> **MISC-010 SoR (P-023 SoR — 5종 메모 권한 매핑 단일화)**: `provenance`/`review`/`factcheck`/`quality`/`revision` 등 5종 메모 권한(author/severity/라우팅)은 **본 §1.2 Kind SoR Table이 유일 SoR**. 각 Agent.md(자료분석가·리서처·작성자·수정자·리뷰어·팩트체커·체커·그래퍼·컨버터·플래너·스타일러·오케스트레이터)의 권한 표는 **본 표에 대한 참조 사본**이며, 충돌 시 본 표 우선. 변경 절차:
> 1. 본 §1.2 표를 먼저 수정.
> 2. SHARED-029 동기화 헬퍼(`99_tools/sync_agent_kind_tables.py`) 1회 실행 — 각 Agent.md 권한 표를 본 표 기준으로 재생성·비교.
> 3. 차이 발견 시 build fail + 수동 리뷰 요청.
> 4. 각 Agent.md에 사본 보유 시 반드시 `> kind 권한은 _shared/hp_memo_skill.md §1.2 단일 SoR을 참조함. 본 표는 사본.` 주석 포함.

| kind | authors (한글 actor) | severity 기본값 | 라우팅 | 비고 |
|---|---|---|---|---|
| `provenance` | 리서처, 작성자 | info | `paragraph.provenance[]` (자동 라우팅) | P-023 강제 라우팅. agent_notes로 들어오면 차단·이동 |
| `review` | 리뷰어 | info | `paragraph.agent_notes[]` | 단락 구조·논리 의견 |
| `factcheck` | 팩트체커, 컨버터(자동) | warning | `paragraph.agent_notes[]` | SSOT 1:1 대조 결과 |
| `quality` | 체커 | warning | `paragraph.agent_notes[]` | 렌더링·맞춤법·페이지 형식 |
| `revision` | 수정자 | info | `paragraph.agent_notes[]` | 어휘 교체·문장 분리 사유 |
| `chart` | 그래퍼 | info | `paragraph.agent_notes[]` | 차트 변환 표시 |
| `writer_question` | 작성자 | info | `paragraph.agent_notes[]` | 사용자 질의 (오케 경유) |

**동기화 대상 코드**(본 표 변경 시 함께 갱신):
- `01_Agent설정/_shared/append_agent_note.py`의 `_KIND_AUTHORS` / `_VALID_KINDS` / `_KIND_DEFAULT_SEVERITY`
- `01_Agent설정/07_컨버터/scripts/generate_hwpx.py`의 `_KIND_LABELS` / `_KIND_COLOR_MAP`

### 1.3 author 별명 (prefix 매칭) 허용 — SHARED-030

`_KIND_AUTHORS` 표의 authors는 **canonical 명**(`체커`, `작성자` 등)이며 다음 prefix 별명도 허용:
- exact match: `체커`, `작성자`
- prefix `<canon>_<별명>`: `체커_v2`, `작성자_자동`, `auto_checker` (※ `체커` canon이 아닌 별개 매핑이면 별도 추가)
- prefix `<canon>-<별명>`: `체커-라운드3`, `리뷰어-자동`

매칭 함수: `_author_allowed(author, kind)` (헬퍼 `append_agent_note.py`).
별명을 추가하려면 본 표의 authors 리스트에 canonical 명을 유지하고, 호출부에서 `체커_v2` 같이 명시.

#### 1.3.1 영문 author alias 매핑 — SHARED-043

CLI/외부 시스템(orchestrator, CI 스크립트)이 영문 author로 호출하는 경우 `_canonicalize_author(author)`가 자동 변환. 본 매핑이 단일 SoR.

| 영문 alias | 한글 canonical | 비고 |
|---|---|---|
| `writer` | `작성자` | |
| `reviewer` | `리뷰어` | |
| `researcher` | `리서처` | |
| `analyst` | `리서처` | 자료분석가 → 리서처(provenance 작성 권한) |
| `factchecker`, `fact_checker` | `팩트체커` | |
| `checker` | `체커` | |
| `reviser` | `수정자` | |
| `grapher` | `그래퍼` | |
| `orchestrator` | `오케스트레이터` | |
| `auto_converter`, `converter_auto` | `컨버터(자동)` | factcheck 자동 메모 |

규칙:
- 입력 author는 lowercase + `-`/` ` → `_` 정규화 후 매핑.
- prefix 매칭 (`writer_v2`, `reviewer-round3`)도 허용.
- 매핑 후 _KIND_AUTHORS 검사 통과해야 함.

본 매핑 변경 시 동기화 대상: `_shared/append_agent_note.py`의 `_AUTHOR_ALIASES`.

### 1.4 ts 필드 ISO 8601 강제 — SHARED-029

`agent_notes[].ts` 및 `provenance[]._ts`는 **ISO 8601 형식만 허용**. 헬퍼 `_validate_iso8601(ts)` 적용.
- 허용: `2026-05-27T12:34:56`, `2026-05-27T12:34:56.123`, `2026-05-27T12:34:56Z`, `2026-05-27T12:34:56+09:00`
- **차단**: `어제`, `방금`, `2026/05/27`, `now()` 등 자연어/비표준 → `ValueError`
- 미지정/빈문자열 → `_now_iso()` 자동 생성 (현재 시각 + 로컬 타임존 offset)
- CLI: `--ts "2026-05-27T12:34:56+09:00"` 옵션 (생략 시 자동 생성)

## 2. JSON 스키마

본문 paragraph dict에 두 가지 메모 필드 첨부:

```json
{
  "text": "본문 한 단락",

  "provenance": [
    {
      "type": "local | external",
      "source_id": "src_xxx",
      "local_path": "00_sources/...",
      "local_anchor": "L42",
      "external_url": "https://...",
      "external_fetched_at": "ISO-8601",
      "external_sha256": "...",
      "trust_level": "verified | official | secondary | tertiary",
      "publisher": "...",
      "reference_date": "YYYY-MM-DD",
      "evidence_excerpt": "원문 발췌 (최대 400자)",
      "ssot_key": "...",
      "note": "선택"
    }
  ],

  "agent_notes": [
    {
      "kind": "review | factcheck | quality | revision | chart | writer_question",
      "author": "리뷰어 | 팩트체커 | 체커 | 수정자 | 그래퍼 | 작성자",
      "ts": "2026-05-25T13:42:00+09:00",
      "text": "메모 본문 (자연어, 줄바꿈 가능)",
      "severity": "info | warning | blocking",
      "refs": {
        "ssot_keys": ["..."],
        "round": 2,
        "related_event_id": "evt_..."
      }
    }
  ]
}
```

- `provenance[]`: 출처 메모 — 자세한 스키마는 [./provenance_schema.md](./provenance_schema.md) 참조.
- `agent_notes[]`: 그 외 모든 에이전트 메모. 한 paragraph에 여러 에이전트가 동시에 add 가능.

## 3. 작성 규칙

### 3.1 공통

- `ts`는 ISO 8601, 타임존 포함.
- `author`는 에이전트 표시명 (한국어).
- `text`는 자연어로 명확히. 본문 인용 시 따옴표 또는 ※ 마커 사용.
- `severity`는 처리 우선순위 결정 — `blocking`은 컨버터 변환을 막을 정도, `warning`은 사용자 검토 필요, `info`는 참고 정보.
- `refs`에는 SSOT 키·라운드 번호·관련 이벤트 ID를 적어 추적 가능하게 함.

### 3.2 종류별 가이드

**`review`** (리뷰어)
- 단락 구조·논리·필수 항목 누락에 대한 의견
- 예: "○ 문장의 결론이 약함. ⇒ 결론 단락 추가 권고", "민원사례 인용이 본문 결론과 충돌"
- 다른 단락 참조 시 `refs.related_paragraph: "ch04/sec1/para3"` 형태로 명시

**`factcheck`** (팩트체커)
- SSOT 1:1 대조 결과, 외부 검증 결과
- 예: "SSOT stats_fertility_2023 = 0.72명, 본문 0.78명 (불일치 — blocking)", "통계청 1차 자료 확인 — 0.72 일치"
- `refs.ssot_keys`에 검증 대상 SSOT 키 명시. 정정 권고는 `04_reviews/factcheck_corrections.json`과 중복 작성하지 말고 메모에 `refs.correction_id: "COR-001"` 만 참조.

**`quality`** (체커)
- 렌더링 결과 기반 형식 결함
- 예: "이 단락이 페이지 경계를 넘어 절단됨. paragraph 분리 권고", "표 9열이 페이지 폭을 초과"
- `refs.page: 3`, `refs.render_report: "render_report.json#para_42"` 형태로 렌더링 결과 참조

**`revision`** (수정자)
- 정제 사유 기록 (행정용어 교체, 문장 분리, 어휘 통일 등)
- 예: "원문 '진행하고 있다' → '추진중'으로 정제. 행정용어 매트릭스 §4 적용", "30자 미만 단락이라 다음 단락과 통합"
- 본문 텍스트 자체는 직접 바꾸되, 변경 사유를 `revision` 메모에 남김.

**`chart`** (그래퍼)
- 표·차트 변환 대상 표시
- 예: "이 표는 chart_id=ch02_treatment_trend로 PPT 변환됨. 본문에서 표 인용 시 ID 사용", "차트 데이터 출처: stats_fertility_2018_2022"
- `refs.chart_id`, `refs.chart_path` 함께 기록.

**`writer_question`** (작성자)
- 본문 작성 중 확인 필요 항목
- 예: "이 수치의 기준연도 확인 필요 — SSOT에 없음", "원천자료에 표가 깨져 있어 본문 인용이 정확한지 확인 필요"
- `severity: warning` 또는 `blocking`. 오케스트레이터가 사용자에게 질의 후 답변 반영 시 메모 제거.

### 3.3 작성하지 말아야 할 것

- 같은 paragraph에 같은 `kind` 메모를 중복 작성하지 말 것 (1 paragraph + 1 author + 1 kind = 1개).
- 다른 에이전트의 메모를 수정·삭제하지 말 것 (read-only).
- 본문 텍스트 자체를 메모로 대체하지 말 것 — 본문은 본문에, 메모는 메모에.
- 개인정보·민감정보를 메모에 적지 말 것.

### 3.4 (v18+) `style_hint` 필드 — 메모 렌더링 방식 지정

작성자(또는 다른 에이전트)는 `agent_notes[]` 또는 paragraph dict의 `notes[]` 항목에 **`style_hint`** 필드를 추가하여, 컨버터가 해당 메모를 어떻게 시각화할지 명시할 수 있음.

| `style_hint` | 컨버터 처리 | 시각 결과 |
|---|---|---|
| `memo_field` | 정식 `<hp:fieldBegin type="MEMO">…<hp:fieldEnd/>` 한컴 메모로 처리 | 한컴 사이드바/팝업, 인쇄 옵션 분리 가능, PDF에 본문 노출 안 됨 |
| `footnote` | 본문 ※ 단락 + 페이지 하단 각주 (차후 구현, 현재는 ※ 단락 fallback) | 본문 각주 |
| `sidebar` | 본문 ※ 단락으로 처리하되 우측 사이드바 메타 (차후 구현, 현재는 ※ 단락 fallback) | 본문 옆 박스 |
| `warning` | 본문 ※ 단락 + 주황색 강조 (차후 구현, 현재는 ※ 단락 fallback) | 본문 강조 |
| `reference` | 본문 ※ 단락 + 출처 형식 마커 (현재 동작과 동일) | 본문 ※(출처 #N) |
| `memo` (또는 미지정) | 본문 ※ 단락으로 처리 (현재 기본 동작 유지) | 본문 ※ 마커 |

**예시 — 산정식·1차 출처를 한컴 메모로 옮기는 경우**:

```json
{
  "text": "2023년 합계출산율이 0.72명으로 역대 최저치를 기록함.",
  "notes": [
    {
      "kind": "provenance",
      "style_hint": "memo_field",
      "text": "통계청 2024-02-28 발표, 시도별 합계출산율, SHA256: …",
      "ssot_key": "stats_fertility_2023"
    }
  ]
}
```

**예시 — 본문 흐름 안 짧은 주석**:

```json
{
  "text": "위 지표는 OECD 평균 1.5명의 절반 이하임.",
  "notes": [
    { "text": "비교 대상은 OECD 38개국 2022년 평균값.", "style_hint": "memo" }
  ]
}
```

**작성자 의사결정 가이드 (v18+)**:

- 본문 분량이 1~2쪽을 초과할 위험이 있고, 산정식·SHA256·발췌·1차 출처 같이 사용자가 메모창에서만 보면 충분한 메타는 `style_hint: "memo_field"`로 분리 권고.
- 본문 흐름에 필수인 짧은 주석(전제, 한정 조건)은 `style_hint: "memo"` 또는 미지정 → 본문 ※ 단락 유지.
- `style_hint`를 지정하지 않으면 현재 행동(본문 ※ 단락)이 그대로 유지됨 — **호환성 보장**.

## 4. 컨버터의 통합 처리

컨버터(`generate_hwpx.py`)는 paragraph dict의 `provenance[]`와 `agent_notes[]`를 모두 수집하여 **단일 `<hp:fieldBegin type="MEMO">`** 로 통합 삽입함 (한컴은 한 위치에 메모 1개만 표시).

### 4.1 통합 메모 텍스트 포맷 (한글에서 메모창에 표시)

```
[메모 #N] 출처 P건 · 코멘트 Q건

▣ 출처
  ── 1/P · trust=verified · 통계청(2024-02-28)
  로컬: 00_sources/04_추진개요_추진배경.txt:L3
  외부: https://kostat.go.kr/... (fetched=…, sha256=…)
  발췌: "2023년 합계출산율 0.72명"
  SSOT: stats_fertility_2023

▣ 리뷰 (리뷰어, 2026-05-25T14:00)
  단락 길이가 30자 미만 — 다음 단락과 통합 권고
  severity: warning

▣ 팩트체크 (팩트체커, 2026-05-25T14:10)
  SSOT 일치 확인 (0.72명 — 통계청 1차 자료)
  severity: info
  refs: ssot_keys=[stats_fertility_2023]
```

### 4.2 메모 색상 결정

여러 메모가 한 paragraph에 있으면 **가장 위험한 등급**을 메모 색으로 사용 (시각적 경고 우선):

- `blocking` factcheck 또는 `tertiary` provenance가 있으면 → 빨강
- `warning` 등급이 있으면 → 주황
- 그 외 → 등급별 색상 (위 §1 표 참조)

> **DATA-053 SoR**: 색상 RGB 값과 키는 `01_Agent설정/_shared/source_trust_levels.md §"등급과 컨버터 메모 색상"` 표가 SoR이며, 컨버터 `01_Agent설정/07_컨버터/scripts/generate_hwpx.py` `_TRUST_LEVEL_COLORS` 사전(SHARED-003 구현)과 1:1 매핑된다. 7개 키 동기: verified/primary/official/secondary/tertiary/needs_check/needs_user_confirmation.

### 4.3 본문 인라인 마커

컨버터는 본문 텍스트 끝에 `※(출처 #N)` 또는 `※(메모 #N)` 마커를 자동 추가하여, 한글에서 메모를 열지 않아도 위치를 즉시 알 수 있게 함. 마커 형식:

- 출처만 있을 때: `※(출처 #N)`
- 코멘트만 있을 때: `※(메모 #N)`
- 둘 다 있을 때: `※(출처+메모 #N)`

### 4.4 PDF/인쇄 시 메모는 render되지 않음 (정상 동작)

한컴은 `<hp:fieldBegin type="MEMO">` 안의 모든 내용을 **PDF 변환·인쇄 출력에서 자동 제외**함 (한글 기본 동작). 따라서:

- **인쇄/배포 PDF**: 본문 + ※(출처 #N) 마커만 인쇄됨. 메모 안의 출처 URL·SHA256·발췌·SSOT 키·코멘트는 PDF에 나오지 않음 → **문서의 가독성·기밀성이 보장됨**.
- **한글로 열어 검토 시**: 메모창에서 메모 안의 모든 내용을 확인 가능 → **사용자가 1차 출처를 직접 검증할 수 있음**.
- **메타파일로 자동 검증 시**: `<output>_provenance_trace.json` 메타 파일이 본문 마커 #N과 1:1 매핑되므로, 한글 없는 환경(CI 등)에서도 검증 가능.

본 동작은 사용자 원본 HWPX(한글로 직접 단 메모) 및 우리 generate_hwpx.py 생성본 모두에서 airun-hwp / LibreOffice render로 검증됨. 체커가 render 결과 PDF에서 메모 내용을 찾지 못하는 것은 **정상**이며 결함이 아님.

### 4.5 (v18+) `style_hint` 기반 분기 처리

컨버터는 paragraph dict의 `notes[]`/`agent_notes[]`를 수집할 때 각 항목의 `style_hint`를 확인하여 다음 분기를 따름.

```python
# generate_hwpx.py — _collect_notes_for_paragraph(p) 의사 코드
def _route_note(note):
    hint = note.get("style_hint", "memo")
    if hint == "memo_field":
        # 정식 한컴 메모로 inject — _inject_hp_memo_to_paragraph 호출
        return "memo_field"
    if hint in ("footnote", "sidebar", "warning"):
        # 차후 구현 예정. 현재는 ※ 단락 fallback + warning log.
        return "inline_note_fallback"
    # memo, reference, 또는 미지정 → 현재 기본 동작 (본문 ※ 단락)
    return "inline_note"
```

**처리 순서**:

1. paragraph dict에서 `notes[]`와 `agent_notes[]` 수집.
2. 각 항목의 `style_hint`로 라우팅:
   - `memo_field` → 단일 `<hp:fieldBegin type="MEMO">` 통합 (§4.1 포맷, ※ 인라인 마커는 본문 끝에 추가).
   - 그 외 → 본문 ※ 단락으로 별도 paragraph 생성 (note role).
3. 한 paragraph에 `memo_field`와 기본 메모가 섞여 있으면 **각각 분리 처리** — 정식 메모는 한컴 메모창, 일반 메모는 본문 ※ 단락.
4. 컨버터가 `style_hint`를 인식하지 못해도 (구버전 호환) 기본 동작(본문 ※ 단락)을 유지.

## 5. 헬퍼 도구

### 5.1 CLI 헬퍼 (`01_Agent설정/_shared/append_agent_note.py`)

다른 에이전트가 JSON 초안 파일에 메모 1개를 안전하게 add할 수 있는 CLI 도구. agent_messages.jsonl 자동 로그.

```bash
python 01_Agent설정/_shared/append_agent_note.py \
  --report-dir "<보고서폴더>" \
  --json-path "03_chapter_drafts/draft_ch01_추진개요.json" \
  --json-pointer "$.sections[0].paragraphs[2]" \
  --kind review \
  --author 리뷰어 \
  --text "이 단락의 결론이 약함. ⇒ 결론 단락 추가 권고" \
  --severity warning \
  --ref-ssot-key stats_fertility_2023
```

#### 다중 SSOT 키 (SHARED-055 SoR)

`--ref-ssot-key`는 `action="append"`로 정의되어 있어 **여러 번 반복 명시**해야 다중 키가 누적된다. 콤마 구분 단일 인자는 인식 안 됨.

```bash
python append_agent_note.py \
  --report-dir "<보고서폴더>" \
  --json-path "03_chapter_drafts/draft_ch01_추진개요.json" \
  --json-pointer "$.sections[0].paragraphs[2]" \
  --kind factcheck \
  --author 팩트체커 \
  --text "출산율·인구·예산 3건 동시 검증" \
  --severity info \
  --ref-ssot-key stats_fertility_2023 \
  --ref-ssot-key population_2024 \
  --ref-ssot-key budget_2024
```

→ 결과 `refs.ssot_keys = ["stats_fertility_2023","population_2024","budget_2024"]`.

### 5.2 Python import

```python
from append_agent_note import add_agent_note_to_paragraph

add_agent_note_to_paragraph(
    paragraph_dict,
    kind="factcheck",
    author="팩트체커",
    text="SSOT 일치 확인",
    severity="info",
    refs={"ssot_keys": ["stats_fertility_2023", "population_2024"]},  # 다중 키 list
)
```

## 6. 검증 (팩트체커가 자동 수행)

- `agent_notes[].kind`가 해당 작성자 권한과 일치하는지 (리뷰어가 `factcheck` 작성 금지 등)
- `severity: blocking`인 메모가 해결되지 않은 채로 컨버터 단계에 넘어가지 않는지
- `provenance`가 비어 있는 paragraph는 `severity: blocking factcheck` 메모를 자동 부여

## 7. 참고

- 출처(`provenance`) 상세 스키마: [./provenance_schema.md](./provenance_schema.md)
- 출처 신뢰도 4등급: [./source_trust_levels.md](./source_trust_levels.md)
- HWPX 메모 XML 실제 구조: 컨버터 `generate_hwpx.py` 내 `_inject_hp_memo_to_paragraph` 함수 참조 (한컴 원본과 100% 동일한 `<hp:fieldBegin type="MEMO">` 구조)

## 8. (v18+) 컨버터 의사결정 트리 — 정식 한컴 메모 vs 본문 ※ 단락

컨버터(`generate_hwpx.py`)가 paragraph dict의 메모를 처리할 때 다음 트리를 따름. 본 트리는 작성자가 `style_hint`를 명시했을 때와 안 했을 때 모두 호환되도록 설계됨.

```
paragraph dict 들어옴
        │
        ▼
note item 1개씩 순회
        │
        ▼
┌── style_hint == "memo_field" ?
│       ├─ YES → ① 본문 텍스트 끝에 ※(메모 #N) 마커 inline 추가
│       │        ② _inject_hp_memo_to_paragraph(p, memo_text)
│       │        ③ <hp:fieldBegin type="MEMO"> 통합 메모 삽입 (§4.1 포맷)
│       │        ④ PDF render 시 메모창 내용 자동 제외 (§4.4)
│       │        ⑤ 한글 사이드바·메모창에서만 표시
│       │
│       └─ NO → 다음 분기
│
┌── style_hint in ("footnote", "sidebar", "warning") ?
│       ├─ YES → ① 본문 ※ 단락으로 fallback (현재 미구현)
│       │        ② warning log: "style_hint=<hint> 미구현 — note role로 fallback"
│       │        ③ note role paragraph 생성 (LEFT 정렬, 12pt)
│       │
│       └─ NO → 다음 분기
│
└── style_hint == "memo" 또는 "reference" 또는 미지정 → 본문 ※ 단락 (현재 기본 동작)
        ① note role paragraph 생성: "※ {note 본문}"
        ② notes role 폰트(맑은 고딕 12pt) 적용
        ③ 메모 본문 paraPr는 style.json의 `role_styles["memo_body"].pp`를 사용. 양식이 명시하지 않으면 컨버터가 LEFT 정렬 + intent=-1900 paraPr를 동적 생성(`style_header_patch`에 신규 paraPr 주입) — JUSTIFY spread 방지
        ④ PDF render 시 ※ 본문 그대로 인쇄
```

**오류 처리**:

- `style_hint`가 위 5개 값(`memo_field`, `footnote`, `sidebar`, `warning`, `reference`, `memo`) 외이면 → warning log + `memo` 동작으로 fallback.
- `style_hint == "memo_field"`인데 본문 paragraph가 비어 있으면 → blocking error (정식 메모는 부착할 본문 paragraph가 필수).
- 동일 paragraph에 `memo_field` 메모가 2개 이상이면 → 통합 단일 `<hp:fieldBegin>`로 합쳐 처리 (§4.1 통합 포맷).

**호환성 보장**:

- 작성자가 `style_hint`를 사용하지 않은 경우 v17 이전 동작이 그대로 유지됨 — 모든 메모가 본문 ※ 단락으로 렌더됨.
- 컨버터가 v18+ 미적용(구버전)인 경우 `style_hint`는 무시되고 모든 메모가 본문 ※ 단락으로 fallback.
