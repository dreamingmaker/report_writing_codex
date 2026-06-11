# Skill: 공개자료 수집 절차

본 스킬은 리서처가 4종 출처 카테고리별로 사용할 도구·1차 출처·교차검증 규칙을 명시함. 각 카테고리의 절차를 순서대로 따르며, 1단계 실패 시 2단계로 fallback함.

## 카테고리 매핑 (요약)

| 카테고리 (`category`) | 1순위 도구 | 1차 출처 도메인 | 최소 신뢰 등급 |
|---|---|---|---|
| `law` (법령·조례·고시·지침) | korean-law MCP | `law.go.kr`, `casenote.kr`, `elis.go.kr` | `verified` |
| `gov_doc` (정부 공식 자료) | WebFetch | `*.go.kr` (부처·청·위원회 공식 사이트) | `official` |
| `statistics` (공식 통계) | WebFetch + WebSearch | `kosis.kr`, `kostat.go.kr`, `hira.or.kr`, `khidi.or.kr`, `data.go.kr`, `oecd.org` | `verified` 또는 `official` |
| `news_or_3rd` (언론보도·3자 기관자료) | WebSearch | 주요 언론사 도메인, 학회·민간단체 공식 사이트 | `secondary` 또는 `tertiary` (교차 2건 이상 필요) |

## 카테고리 분류 결정 트리 (DATA-010 SoR)

위 4종 enum 분류 모호 케이스(국회 의안·판례·국제기구·공공기관 보도자료 등)에 대한 결정 룰. 자료분석가·리서처 양측 동일 분류 보장.

```
1. law (법령·조례·고시·판례·의안)
   - law.go.kr / elaw.klri.re.kr / casenote.kr
   - 의안정보시스템 (likms.assembly.go.kr) — 입법안·발의안
   - 헌법재판소·대법원·각급 법원 판례
   - 자치법규 (elis.go.kr) / 조약 / 시행령·시행규칙·고시·훈령·예규

2. gov_doc (정부 공식 자료 — 통계 제외)
   - *.go.kr 도메인 보도자료·지침·사업안내·정책설명자료
   - 공공기관 보도자료 (NHIS, NPS, 한국교육개발원 등) — 통계가 아닌 정책·운영자료
   - 국제기구 공식 보고서 (WHO/OECD/UN/IMF/ILO) — 정부 동급 권위
   - 정부24·정책브리핑 (korea.kr)

3. statistics (공식 통계 — 숫자 데이터)
   - kosis.kr / kostat.go.kr / KOSTAT 통계청 1차
   - 공공기관 통계 (NHIS 건강검진통계, NPS 가입자통계, HIRA 진료통계 등)
   - data.go.kr 의 통계 원시데이터
   - OECD/WHO Health Statistics 등 국제 비교 통계
   - 핵심 기준: "수치 집계·표·통계표 ID 보유" → statistics

4. news_or_3rd (언론·3자)
   - 일간지·통신사·인터넷 매체 (DATA-009 매체 신뢰도 표 참조)
   - 학회·연구원·민간단체 공식 보고서
   - 학술 논문 (피어리뷰)
```

### 경계 케이스 결정 룰

| 자료 | 분류 | 사유 |
|---|---|---|
| WHO/OECD 정책 보고서 | `gov_doc` | 정부 동급 권위 (통계 부수 포함이라도 보고서 본체는 정책자료) |
| WHO Health Statistics 원시 데이터 표 | `statistics` | 수치 집계가 주산출물 |
| 공공기관(NHIS) 보도자료 | `gov_doc` | 정책 안내·운영자료 |
| 공공기관(NHIS) 건강검진통계 표 | `statistics` | 통계 데이터 1차 발표 |
| 국회 의안정보시스템 발의안 | `law` | 입법 절차 1차 자료 |
| 헌재·대법원 판례 | `law` | 사법 1차 자료 |
| 정책연구원 보고서 (KDI, 보사연 등) | `news_or_3rd` | 정부 위탁 연구라도 3자 — secondary 권위 |
| 정부24 안내 페이지 | `gov_doc` | 정부 공표 자료 |
| 정책브리핑 (korea.kr) | `gov_doc` | 정부 공식 게시 |

> 단일 자료가 두 카테고리에 걸리면 **본문 인용 목적**으로 선택. 수치 인용이면 `statistics`, 제도·정책 설명이면 `gov_doc`, 조문 인용이면 `law`.

## 1. 법령·조례·고시·지침 (`law`)

### 도구 우선순위

1. **korean-law MCP가 연결되어 있으면 무조건 우선 사용** — `mcp__korean-law__search_law`, `mcp__korean-law__get_law_text`, `mcp__korean-law__verify_citations`, `mcp__korean-law__chain_full_research`.
2. MCP 미연결 환경이면 `WebSearch` 호출 시 `allowed_domains: ["law.go.kr", "casenote.kr", "elis.go.kr"]`로 제한.
3. 그래도 안 되면 해당 URL을 `WebFetch`로 직접 조회.

### 절차

1. 본문에 표기된 법령명·조문번호로 검색 (예: "생명윤리 및 안전에 관한 법률 제24조").
2. 조문 원문을 가져와 본문 인용과 1:1 대조.
3. **조문번호가 HWPX 추출 시 손상되었을 가능성**(예: "제0조"로 잘림)을 항상 의심. 조문 텍스트 패턴으로 역추적하여 정확한 조항을 확인.
4. 시행일·개정 이력을 함께 기록(`reference_date` 필드).
5. 자치법규(시·도 조례)는 `elis.go.kr`(자치법규정보시스템)에서 확인.

### 출력 표기

- `category: "law"`
- `trust_level: "verified"` (1차 자료만)
- `evidence_excerpt`에는 조문 본문 그대로, 줄임표 사용 금지.

## 2. 정부 공식 자료·지침 (`gov_doc`)

### 도구

- `WebSearch` + `allowed_domains: ["*.go.kr"]`로 1차 검색.
- 결과 URL을 `WebFetch`로 직접 조회하여 원문 텍스트 추출.

### 주요 도메인

| 자료 | 도메인 |
|---|---|
| 보건복지부 모자보건사업 안내 | `mohw.go.kr` |
| 인사혁신처 공무원 복무제도 | `mpm.go.kr` |
| 고용노동부 일생활균형 | `moel.go.kr`, `worklife.kr` |
| 행정안전부 | `mois.go.kr` |
| 국민권익위원회 | `acrc.go.kr` |
| 공공데이터포털 | `data.go.kr` |
| 정부24 (서비스 안내) | `gov.kr` |
| 공공보건포털 | `e-health.go.kr` |
| 복지로 | `bokjiro.go.kr` |
| 정책브리핑 | `korea.kr` |

### 절차

1. 자료명·발행기관·발행연도로 검색.
2. PDF 또는 HTML 원문을 `00_sources/_external/`에 저장.
3. 발행기관·발행일·게시판 ID·자료 ID를 기록.

### 출력 표기

- `category: "gov_doc"`
- `trust_level: "official"`
- `publisher`에 정확한 발행기관명(예: "보건복지부 인구아동정책관실").

## 3. 공식 통계 (`statistics`)

### 도구

- 통계청 KOSIS는 `kosis.kr` 또는 보도자료 `kostat.go.kr`.
- 건강보험심사평가원은 `hira.or.kr`의 "보도자료" 또는 `data.go.kr`의 원시데이터.
- OECD 비교 통계는 `oecd.org` 또는 한국 통계청 발표 원문.

### 절차

1. 통계명·기준연도로 1차 발표 보도자료를 검색.
2. 보도자료가 인용한 통계표 ID(KOSIS 통계표 코드, HIRA 보고서 번호)를 함께 기록.
3. **기준연도·집계 시점·표본 수**를 반드시 함께 추출. 기준연도가 본문과 다르면 `match_status: conflict`.
4. OECD 비교 통계는 한국 통계청 발표 원문을 1차로, OECD 원문을 2차로 교차 확인.

### 출력 표기

- `category: "statistics"`
- `trust_level: "verified"` (통계청·HIRA 1차) 또는 `"official"` (부처 인용 2차).
- `reference_date`에 기준연도·기준일자 모두 기록.

## 4. 언론보도·3자 기관자료 (`news_or_3rd`)

### 도구

- `WebSearch`로 키워드 검색.
- 결과 URL은 가급적 `WebFetch`로 직접 조회하여 원문 헤드라인·본문 일부 추출.

### 절차

1. 동일 사실에 대한 **언론보도 2건 이상**을 교차 확인 (단일 출처 인용 금지).
2. 학회·민간단체 보고서는 발행기관의 공식 사이트에서만 수집. 페이스북·블로그·뉴스 클러스터 사이트는 금지.
3. 보도일자·기자명·매체명 기록.

### 출력 표기

- 교차 2건 이상: `trust_level: "secondary"`
- 단일 출처만 확보: `trust_level: "tertiary"`, `match_status: "partial"` + 사용자 검토 필요 표시
- 동일 매체 재인용이 다수면 1건으로 계산.

### 매체 신뢰도 표 (DATA-009 / SHARED-017 SoR)

`news_or_3rd` 카테고리 내 매체 분류 기준. `_shared/source_trust_levels.md` §"경계 케이스 결정 트리"와 동기화.

| 매체 유형 | 예시 도메인/매체 | 단독 인용 시 trust_level | 비고 |
|---|---|---|---|
| 공중파 방송사 | KBS, MBC, SBS, EBS | `secondary` (단독 가능) | 공영·민영 공중파 — 자체 취재력 인정 |
| 종합지 (전국지) | 조선, 중앙, 동아, 한겨레, 경향, 한국, 국민, 서울, 세계, 문화 | `secondary` (단독 가능) | 검증된 종합 일간지 — 단독 보도 인정 |
| 통신사 | 연합뉴스, 뉴시스, 뉴스1 | `secondary` (단독 가능) | 통신사 1차 보도는 단독 인용 허용 |
| 경제지 (메이저) | 매일경제, 한국경제, 서울경제, 파이낸셜뉴스 | `secondary` (단독 가능) | 종합지 동급 |
| 인터넷 전문 매체 | 디지털타임스, IT조선, 머니투데이, 아주경제, 이데일리 등 | 단독 = `tertiary`, **2건 교차 = `secondary`** | 검증 약함 — 교차 확인 필수 |
| 종교·이념 매체 | 데일리굿뉴스, 뉴데일리, 미디어오늘 등 | `tertiary` (교차 후에도 강등 권장) | 이념성 강함 — 사실 보도만 채택 |
| 블로그/SNS/카페 | 네이버 블로그/카페, 페이스북, 트위터, 유튜브 | 항상 `tertiary` | 본문 확정값 사용 금지 |
| 위키 / 캐시본 | 위키백과, 나무위키, archive.org 등 | 항상 `tertiary` | 1차 출처 역추적 필수 |

**판정 절차**:
1. 매체명·도메인 확인 후 본 표에서 가장 가까운 행 선택.
2. 메이저 + 인터넷 매체가 혼합된 교차 확인 시 → 메이저 단일 + 인터넷 매체 추가 = `secondary` 유지 (메이저가 1건 기준값 역할).
3. 인터넷 매체만 2건이면 `secondary`로 승격하되 `note_for_factchecker`에 "인터넷 매체 교차" 명시.
4. 블로그/SNS는 교차에 카운트하지 않음 — `tertiary` 유지.
5. 모호한 경우 `_shared/source_trust_levels.md` §"경계 케이스 결정 트리" 참조.

## 5. 공통 규칙

### 5.1 원문 보존

모든 수집 자료는 `00_sources/_external/<source_id>.<ext>`에 저장. 가능 확장자: `.html`, `.pdf`, `.txt`, `.xlsx`, `.csv`, `.json`. fetch 실패 시 빈 `<source_id>.fetch_failed.json`에 실패 사유를 기록.

### 5.2 SHA256 해시

저장한 원문 파일의 SHA256을 계산하여 `external_sources_inventory.json`의 `sha256` 필드에 기록. 헬퍼 스크립트 `99_tools/fetch_public_source.py`가 자동 처리.

### 5.3 통신 로그

각 외부 호출 1건당 `agent_messages.jsonl`에 `kind: decision` 이벤트 1건:

```json
{
  "ts": "2026-05-25T13:42:00+09:00",
  "from": "리서처",
  "to": "오케스트레이터",
  "kind": "decision",
  "subject": "WebFetch 호출 — KOSIS 인구동향조사 보도자료",
  "refs": {
    "files": ["00_sources/_external/src_kostat_2023_fertility.html"]
  },
  "summary": "URL: https://kostat.go.kr/board.es?... / Tool: WebFetch / Trust: verified / SHA256: abc123",
  "decision_basis": "selSSOT key stats_fertility_2023의 confidence=needs_check, 통계 카테고리 자동 수집 대상",
  "event_id": "evt_2026-05-25T13:42:00_리서처"
}
```

### 5.4 fallback

1차 도구가 실패하면 2차 도구로 자동 fallback. 모든 시도가 실패하면 `match_status: "not_found"`와 함께 시도한 도구·URL 목록을 `note_for_factchecker`에 기록.

### 5.5 호출 한도

- 1개 SSOT 후보당 외부 호출 5회 이내. 5회를 초과해도 1차 출처 확보 실패 시 사용자에게 보고.
- 1회 작업 세션당 총 외부 호출 50회 이내. 초과 시 오케스트레이터에 보고하고 사용자 승인 받음.

### 5.6 캐시

같은 URL을 동일 세션 내에서 중복 호출하지 않음. `researcher_external_trace.json`에 호출 이력을 적재하여 중복 방지.
