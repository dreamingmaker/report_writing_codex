# Skill: provenance 출처 메타 스키마

본 스킬은 모든 본문 단위(paragraph·subparagraph·note·table cell·conclusion)에 첨부하는 `provenance` 메타 스키마를 정의함. 컨버터가 한글 메모(`<hp:memo>`)로 직렬화하여 사용자가 한글에서 메모를 열면 즉시 1차 출처(로컬 파일 + 외부 URL)를 검증할 수 있도록 함.

## 출처 작성 SoR (P-009)

**출처는 `paragraph.provenance[]`에만 작성한다.** notes/system_notes/agent_notes에 출처를 직접 넣는 것은 금지.

- 작성자·리서처는 출처를 발견하면 무조건 `paragraph.provenance[]`에 append.
- 기존 산출물의 `notes[]`에 출처 메모(SSOT 키 trace·로컬 파일 경로·URL 등)가 섞여 있는 경우, **마이그레이션 헬퍼**(미구현, 추후 작업 — `99_tools/migrate_notes_to_provenance.py` 예정)가 1회 자동 이동시킴. 작성자/수정자는 사후 이동 금지(P-020).
- `kind=provenance` 메모가 `agent_notes[]`로 들어오면 `append_agent_note.py`가 거부하고 `paragraph.provenance[]`로 강제 라우팅(P-023, hp_memo_skill.md §1.1 SoR).

## 스키마 정의

`provenance`는 **배열**이며, 1개 본문 단위에 1개 이상의 출처가 들어갈 수 있음.

```json
{
  "text": "본문 한 문장 또는 단락",
  "provenance": [
    {
      "type": "local | external",
      "source_id": "src_kostat_2023_fertility",
      "local_path": "00_sources/<원천파일 상대경로>",
      "local_anchor": "L42 | p.3 | sheet:Sheet1!A1 | table:1,row:3,col:2",
      "external_url": "https://kostat.go.kr/...",
      "external_fetched_at": "2026-05-25T13:42:00+09:00",
      "external_sha256": "abc123...",
      "trust_level": "verified | official | secondary | tertiary",
      "publisher": "통계청",
      "reference_date": "2024-02-28",
      "evidence_excerpt": "원문에서 인용한 핵심 문장 (최대 400자, 초과 시 컨버터가 …로 truncate, 원본은 `*_provenance_full.json`에 보존)",
      "ssot_key": "stats_fertility_2023",
      "note": "선택 — 작성자·리서처가 남기는 추가 메모"
    }
  ]
}
```

### 필드별 의무·선택

| 필드 | 의무 여부 | 비고 |
|---|---|---|
| `type` | 필수 | `local` = `00_sources`(원천) 또는 `00_sources/_external`(리서처 수집), `external` 또는 `external_url` = 인터넷 직접 인용 (보존본 없을 때), `unknown` = 출처 미확정(임시, 리서처 호출 필요) |
| `source_id` | 필수 | 외부는 리서처가 부여, 로컬은 자료분석가가 부여 |
| `local_path` | `type=local` 시 필수, `type=external`/`external_url`/`unknown` 시 생략 또는 `null` (SHARED-049) | 보고서별 작업 폴더 기준 상대경로. 빈 문자열로 두는 self-violation 금지 — 출처가 없으면 `type`을 `unknown` 또는 `external`로 변경. |
| `local_anchor` | **type별 차등 의무 (SHARED-036)** | `type=local` AND `local_path`가 text/pdf 확장자(`.txt`, `.md`, `.csv`, `.pdf`)면 **필수** (line/page 단위). xlsx/csv는 `sheet:cell` 단위 권장. image/audio/video는 선택. 누락 시 strict 모드 ValueError, lenient 모드 warning (`append_agent_note.py` `_add_provenance_to_paragraph`). 팩트체커는 누락 발견 시 blocking 처리. |
| `external_url` | `type=external` 시 필수, `type=local`일 때는 원본이 인터넷에서도 확인 가능하면 권장 | |
| `external_fetched_at` | `external_url` 있을 때 필수 | ISO 8601, 타임존 포함 |
| `external_sha256` | `external_url` 있을 때 필수 | 리서처가 저장한 원문 파일의 SHA256 |
| `trust_level` | 필수 | `source_trust_levels.md` 4등급 |
| `publisher` | 권장 | 발행기관 정식 명칭 |
| `reference_date` | 권장 | 통계 기준일·법령 시행일·자료 발표일 |
| `evidence_excerpt` | 필수 | 본문 인용의 근거가 된 원문 발췌 — **최대 400자(P-017 SoR)**. 초과 시 컨버터가 `…`로 truncate하고 원본 전문은 `*_provenance_full.json`에 보존(메모리 누적 후 변환 종료 시 저장). |
| `ssot_key` | SSOT와 연결된 경우 필수 | `analyst_ssot_candidates.json` 또는 `ssot_schema.json`의 key |
| `note` | 선택 | 작성자·리서처 추가 메모 |

### local_anchor 표기 규칙

| 자료 유형 | `local_anchor` 예시 |
|---|---|
| 텍스트 파일 (.txt) | `L42` (42번째 줄), `L42-L48` (범위) |
| PDF | `p.3` (3페이지), `p.3,para:2` |
| 엑셀 (.xlsx) | `sheet:Sheet1!A1` 또는 `sheet:Sheet1!A1:D5` |
| HWPX | `section0,p:42` (42번째 paragraph) |
| HTML | `#h2_summary` (앵커 ID) 또는 `xpath://h2[1]` |

#### 한글/공백/괄호 시트명 이스케이프 규칙 (P-028, SHARED-032)

엑셀 시트명에 한글·공백·괄호 등 특수문자가 있으면 **반드시 큰따옴표(`"`)로 묶어** 파싱 충돌을 막아야 함:

| 시트명 유형 | `local_anchor` 예시 |
|---|---|
| 한글 시트명 | `sheet:"난임지원"!A1` |
| 공백 포함 | `sheet:"추진 배경 표"!B5` |
| 괄호 포함 | `sheet:"(별지) 명단"!A1:C10` |
| 영문(이스케이프 불필요) | `sheet:Sheet1!A1` (큰따옴표 생략 가능) |

- **자동 인코딩(옵션)**: 컨버터/체커 코드가 anchor를 URL로 노출할 때는 `urllib.parse.quote_plus`로 percent-encode 가능. 단, `local_anchor` JSON 필드 자체에는 raw 형태(큰따옴표) 그대로 저장 — 사용자가 한글에서 메모 열어 즉시 시트 이동할 수 있도록 보장.
- 작성자/리서처는 작성 시점에 반드시 큰따옴표 이스케이프 적용. 컨버터의 anchor 파서가 raw 한글/공백을 만나면 *현재는 그대로 표시*하나, 향후 자동 percent-encode 라우터 도입 시 큰따옴표 처리가 필수 전제(TODO).

## 어디에 첨부하는가

- **paragraph** (`paragraphs[]`): 본문 1단계 문단
- **subparagraph** (`paragraphs[].subparagraphs[]`): 본문 2단계 문단
- **note** (`notes[]`): ※ 주석
- **conclusion** (`conclusions[]`): ⇒ 결론
- **table cell** (`table.rows[][]`): 표 셀 (셀 단위 또는 표 전체에 1개)
  - 셀 단위: `table.cell_provenance[<row>][<col>] = [...]`
  - 표 전체: `table.provenance = [...]`

## 작성자 의무

- 작성자(`03_작성자`)는 본문 JSON 초안 작성 시 **모든 본문 단위에 `provenance[]` 첨부 필수**.
- 본문 텍스트만 쓰고 `provenance` 비워두는 것 금지. SSOT 키도 모르고 외부 자료도 없으면 `provenance: [{"type": "unknown", "source_id": "unknown", "evidence_excerpt": "출처 미확정 — 리서처 호출 필요", "trust_level": "tertiary", "note": "출처 확인 필요 — 리서처 호출"}]`로 표시하고 즉시 리서처 도움 요청 이벤트 발행 (SHARED-049: type=unknown은 local_path 생략 허용; type=local로 두고 local_path를 빈 문자열로 두는 self-violation 금지).
- `provenance`가 비어 있는 단락은 팩트체커가 `severity: blocking`으로 처리.

## 리서처 의무

- 리서처는 모든 외부 자료 수집 시 `external_ssot_evidence.json`에 SSOT 키별 `provenance` 후보를 생성.
- 작성자는 본문 작성 시 `external_ssot_evidence.json`을 조회하여 해당 SSOT 키의 `provenance`를 그대로 paragraph에 첨부.

## 컨버터 처리

- 컨버터는 paragraph의 `provenance[]`를 읽어 **한글 메모(`<hp:memo>`)로 직렬화**.
- 메모 텍스트 포맷 (사용자가 한글에서 메모 열었을 때 보이는 내용):

```
[출처 1/2 · trust=verified · 통계청(2024-02-28)]
로컬: 00_sources/난임지원제도_불편사항_개선방안/04_추진개요_추진배경.txt:L3
외부: https://kostat.go.kr/board.es?... (fetched: 2026-05-25T13:42:00+09:00, sha256: abc123)
발췌: "2023년 합계출산율은 0.72명으로 전년 대비 0.06명 감소"
SSOT: stats_fertility_2023

[출처 2/2 · trust=official · 보건복지부(2024-12)]
로컬: 00_sources/난임지원제도_불편사항_개선방안/25_모자보건사업안내_지원자격_제출서류.txt:L1-L20
외부: https://www.mohw.go.kr/board.es?mid=a10107010000&bid=0040&act=view&list_no=1480556
발췌: "부부 모두 건강보험 가입 및 보험료 고지 여부가 확인되는 자"
SSOT: gov_doc_mohw_2024_eligibility
```

- 메모 색상은 `trust_level` 최저 등급을 따름 (예: 1개라도 `tertiary`면 빨강).

## 팩트체커 처리

- 팩트체커는 모든 본문 단위의 `provenance` 존재 여부를 검사.
- `evidence_excerpt`가 본문 인용과 의미적으로 일치하는지 확인.
- `external_sha256`이 `external_sources_inventory.json`의 값과 일치하는지 확인 (변조 감지).
- 외부 자료 검증 시 `external_ssot_evidence.json`을 1차 참조하여 중복 호출을 방지.

## 예시 — 합계출산율 본문

```json
{
  "text": "○ 정부는 합계출산율 0.72명(’23년) 이라는 저출생 위기 극복을 위해 출산 의지가 있는 난임부부(전체부부의 15%)를 적극 지원중",
  "provenance": [
    {
      "type": "local",
      "source_id": "src_local_chuJin_baekyeong",
      "local_path": "00_sources/난임지원제도_불편사항_개선방안/04_추진개요_추진배경.txt",
      "local_anchor": "L3",
      "trust_level": "official",
      "publisher": "국민권익위원회 (의결서 본문)",
      "reference_date": "2024-12-23",
      "evidence_excerpt": "○ 정부는 합계출산율 0.72명(’23년) 이라는 저출생 위기 극복을 위해 출산 의지가 있는 난임부부(전체부부의 15%)를 적극 지원중",
      "ssot_key": "stats_fertility_2023"
    },
    {
      "type": "external",
      "source_id": "src_kostat_2023_fertility",
      "local_path": "00_sources/_external/src_kostat_2023_fertility.html",
      "external_url": "https://kostat.go.kr/board.es?mid=a10301010000&bid=204&list_no=430077",
      "external_fetched_at": "2026-05-25T13:42:00+09:00",
      "external_sha256": "abc123def456...",
      "trust_level": "verified",
      "publisher": "통계청",
      "reference_date": "2024-02-28",
      "evidence_excerpt": "2023년 합계출산율은 0.72명으로 전년의 0.78명보다 0.06명 감소",
      "ssot_key": "stats_fertility_2023"
    }
  ]
}
```

## 금지사항

- `provenance` 배열을 비워두고 본문 단락만 작성하는 것 금지.
- `evidence_excerpt`를 임의 요약·재해석하는 것 금지 (원문 그대로 발췌).
- `local_path`가 보고서 작업 폴더 밖을 가리키는 것 금지 (보안·이식성).
- 한 본문 단위에 SSOT 키가 충돌하는 여러 `provenance`를 섞는 것 금지 (충돌 시 자료분석가 회신).

## SHARED-038 SoR — sha256 표기 규칙 (메모창 prefix vs 전체)

| 위치 | 표기 | 길이 | 비고 |
|---|---|---|---|
| 한글 메모창 (`<hp:fieldBegin type="MEMO">`) | `sha256(prefix24)=<24자>…` | 24자 + `…` | 컨버터 `_format_provenance_memo_text`가 24자 prefix로 표시. `(prefix24)` 라벨로 전체와 명확히 구분 |
| `*_provenance_full.json` | `external_sha256` 전체 | 64자 hex | 컨버터가 변환 종료 시 자동 저장 |
| `external_sources_inventory.json` | `external_sha256` 전체 | 64자 hex | 리서처가 저장한 원문 파일 SoR |
| 본문 인쇄/PDF | 표시 안 됨 | — | 메모는 PDF에서 자동 제외 (한컴 기본) |

- 사용자가 한글 메모창에서 `sha256(prefix24)=abc123…` 형태를 보면, 전체 해시는 `external_sources_inventory.json` 또는 `*_provenance_full.json`에서 확인.
- 변조 감지 시 prefix 24자만으로 충돌(collision) 가능성은 무시할 수 있음(2^96 공간) — 빠른 시각 점검은 prefix로 충분.

## SHARED-037 SoR — evidence_excerpt truncate와 원본 보존

| 항목 | 위치 | 길이 | 비고 |
|---|---|---|---|
| 작성자/리서처 입력 | `paragraph.provenance[].evidence_excerpt` | **자유 (원문 그대로)** | 임의 요약 금지 — 원문에서 정확히 발췌 |
| 메모창(`<hp:fieldBegin type="MEMO">`) 표시 | 컨버터가 직렬화 후 한글 메모창 | 최대 400자, 초과 시 `…`로 truncate | 사용자가 한글 메모창에서 즉시 보는 텍스트 |
| **원본 보존 위치** | `<output_basename>_provenance_full.json` | **무제한 (전문 보존)** | 컨버터가 변환 종료 시 자동 저장. truncate된 메모창과 1:1 대응 |
| 본문 인라인 마커 | `※(출처 #N)` | 마커만 (텍스트 0자) | 메모 ID 참조용 |

- 컨버터의 `_normalize_provenance_entry(p, doc)`가 400자 초과 시 자동 `[:400] + "…"` truncate하고 원본 전문을 `doc["_provenance_full"][source_id::ssot_key]`에 메모리 누적. 변환 종료 직전에 `*_provenance_full.json`으로 디스크 저장.
- 팩트체커가 의미 일치 검증 시 메모창 텍스트가 `…`로 잘려 끝나면 `*_provenance_full.json`의 `evidence_excerpt_full` 원본을 1차 SoR로 사용.
- 작성자/수정자는 컨버터 truncate에 대비하여 **인용 핵심부를 앞 400자에 배치**하는 것을 권장.
