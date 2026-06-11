# 보고서 내용 → JSON 문서 구조 변환 Skill

> **이 파일은 정책 v18+에 맞춰 갱신됨 (마지막 갱신: 2026-05-26)**
> - (v18+) §0 작성자의 charPr/paraPr 직접 명시 금지 + `style_hint` 의미 태그 신설
> - (v18+) notes[] 스키마에 `style_hint` 필드 추가 (memo / footnote / sidebar / warning / reference / memo_field)
> - (v18+) JSON 예시에 `style_hint` 활용 패턴 추가

## 0. (v18+) 작성자의 스타일 결정 권한·금지 사항

### 0.1 금지 — charPr/paraPr 직접 명시

작성자는 JSON paragraph/note/run 어느 위치에도 다음 필드를 **직접 명시할 수 없음**:

- `charPrIDRef`, `paraPrIDRef`, `styleIDRef`
- `font`, `font_size`, `font_color`, `bold`, `italic`
- `align`, `margin`, `intent`, `line_spacing`
- 그 외 한컴 HWPX header.xml 의 id/속성에 직접 매핑되는 모든 키

작성자는 **의미 단위**(role) 와 **선택적 의미 태그**(`style_hint`) 만 결정함. 실제 charPr/paraPr ID 결정은 스타일러(`*_style.json`) → 컨버터(`generate_hwpx.py`) 체인의 책임임.

### 0.2 허용 — 의미 태그(`style_hint`)

작성자는 paragraph 의 `notes[]` 항목에 `style_hint` 필드를 추가하여 컨버터에게 렌더링 방식을 **권고**할 수 있음. 컨버터는 양식이 지원하는 범위 안에서 이를 반영함.

**지원 값** (v18+):

| `style_hint` | 의미 | 컨버터 처리 |
|---|---|---|
| `memo` | 일반 본문 주석 (기본값, 미지정과 동일) | 본문 ※ 단락 |
| `footnote` | 페이지 하단 각주 형식 (차후 구현) | 현재는 ※ 단락 fallback |
| `sidebar` | 본문 옆 사이드바 메타 (차후 구현) | 현재는 ※ 단락 fallback |
| `warning` | 주황색 강조 주의사항 (차후 구현) | 현재는 ※ 단락 fallback |
| `reference` | 출처·참고문헌 형식 | 본문 ※(출처 #N) 마커 |
| `memo_field` | 한컴 정식 메모창 (사이드바·팝업, PDF 본문에서 분리) | `<hp:fieldBegin type="MEMO">` 통합 메모 |

자세한 의사결정 트리는 `01_Agent설정/_shared/hp_memo_skill.md` §3.4 / §8 참조.

### 0.2.1 notes[] 항목 스키마 SoR (v14+ WRITE-003)

**notes[] 항목은 다음 두 형식 모두 허용** (단일 SoR — 다른 곳에서 별도 정의 금지):

```text
notes[i] : string | { "text": string, "style_hint"?: enum6, "provenance"?: array }
```

| 형식 | 예시 | 컨버터 처리 |
|---|---|---|
| **문자열 단축형** | `"2024년 통계청 발표"` | `style_hint: "memo"`로 간주, 본문 ※ 단락 |
| **객체 확장형** | `{"text": "...", "style_hint": "memo_field"}` | `style_hint`에 따라 role 분기 (§0.2 표 참조) |

**규칙**:
- 수정자는 문자열 → 객체 자동 격상 **금지** (작성자가 직접 객체로 작성한 경우만 객체 처리).
- 객체 형식에서 `text`는 필수, 나머지 필드는 선택.
- 출처(provenance)는 **`paragraph.provenance[]` 단일 SoR** (P-009) — notes 객체의 `provenance` 보조 필드는 호환 용도이며, 컨버터가 paragraph 레벨로 자동 승격.
- 본 스키마는 작성자/수정자/컨버터/체커가 모두 이 절을 참조. 작성자 Agent.md / hp_memo_skill.md에서 별도 재정의하지 않음.

### 0.2.2 WRITE-002 SoR — `notes[].style_hint` vs `agent_notes[].style_hint` 분리

**두 필드 모두 `style_hint`를 보유할 수 있으나 역할·우선순위·소비자가 명확히 분리됨**:

| 필드 | 작성자 의도 | 컨버터 처리 | 우선순위 |
|------|----------|------------|--------|
| `notes[].style_hint` | **사람용 메모 표시 분기** (본문 ※ 단락의 시각 분류 — memo/footnote/sidebar/warning/reference) | role 매핑 후 본문 인쇄 (PDF 출력 대상) | **2순위** (agent_notes가 동일 paragraph에 있으면 그 결정이 우선) |
| `agent_notes[].style_hint` | **컨버터 렌더링 분기 전용** (한컴 메모창 vs 본문 ※ vs hidden — 같은 6종 enum 사용) | role 분기 후 한컴 정식 메모창(`<hp:fieldBegin type="MEMO">`) 또는 ※ 본문 또는 hidden | **1순위** (paragraph 렌더링 결정 최종 권한) |

**우선순위 룰**:
1. 동일 paragraph에 `notes[]`와 `agent_notes[]`가 공존 시 컨버터는 **`agent_notes[].style_hint`를 먼저 적용**한다.
2. `agent_notes[].style_hint`가 미지정이면 `notes[].style_hint`를 적용.
3. 양쪽 모두 미지정 시 기본 `memo` (본문 ※ 단락).

**충돌 검증**: 작성자가 같은 텍스트를 `notes[]`와 `agent_notes[]` 양쪽에 중복 작성하면 컨버터가 `system_notes`에 warning 부착 + agent_notes 우선 적용. 작성자는 의도가 표시(사람용)면 `notes[]`, 렌더링 분기(컨버터용)면 `agent_notes[]`만 선택해 작성하는 것을 권장.

**자세한 분리 정책**: `01_Agent설정/_shared/hp_memo_skill.md` §8 (agent_notes 렌더링 결정 트리) 참조.

### 0.3 예시 — `style_hint` 활용

```json
{
  "paragraphs": [
    {
      "text": "2023년 합계출산율이 0.72명으로 역대 최저치를 기록함.",
      "notes": [
        {
          "text": "통계청 2024-02-28 발표, 시도별 합계출산율, SHA256=abc...",
          "style_hint": "memo_field"
        },
        {
          "text": "비교 대상은 OECD 38개국 2022년 평균 1.5명.",
          "style_hint": "memo"
        }
      ]
    }
  ]
}
```

**처리 결과**:

- 첫 번째 note (출처 메타) → 한컴 정식 메모창에 표시, PDF 본문에는 ※(메모 #1) 마커만 인쇄
- 두 번째 note (짧은 비교 주석) → 본문에 ※ 단락으로 표시, PDF 에 전체 본문 인쇄

### 0.4 작성자 의사결정 가이드

본문 분량을 줄이고 사용자가 1차 자료를 검증할 수 있도록 다음 가이드를 따름.

| note 내용 | 권장 `style_hint` |
|---|---|
| 1차 출처 (publisher, reference_date, SHA256, 발췌, ssot_key) | `memo_field` |
| 산정식·계산 근거 | `memo_field` |
| 주의·전제 (본문 흐름에 영향 없음) | `memo_field` |
| 짧은 부연 설명 (본문 흐름에 필수) | `memo` (기본) |
| 비교 기준·OECD 대조 | `memo` 또는 `memo_field` (분량 따라) |
| 충돌 수치·정정 권고 | `warning` (현재 ※ fallback) |

`style_hint`를 미지정하면 모든 note 는 본문 ※ 단락으로 렌더링됨 (v17 이전 동작 유지).

## 개요

사용자가 자연어(초안, 메모, 키워드, 기존 문서 텍스트)로 입력한 보고서 내용을
`hwpx_write_jb_skill.md`가 요구하는 **JSON 문서 구조(doc 객체)**로 변환하는 스킬.

## 입력/출력

```
입력:  사용자의 자연어 텍스트 (초안, 메모, 키워드, 복붙 등)
출력:  hwpx_write_jb_skill.md JSON 스키마를 완전히 준수하는 doc 객체
```

## hwpx_write_jb_skill.md와의 관계

```
report_json_struct_skill (Step 1)              hwpx_write_jb_skill (Step 2)
─────────────────────────────                  ─────────────────────────────
사용자 입력 → JSON 문서 구조                   JSON 문서 구조 → .hwpx 파일
"올해 데이터 개방 3만 건..."                    {"title":"...","sections":[...]}
         │                                              │
         └───────────── JSON doc 객체 ──────────────────┘
```

이 스킬의 출력은 `hwpx_write_jb_skill.md`의 `createGovHwpx(doc)` / `create_gov_hwpx(doc)` 에
그대로 전달 가능해야 함.

## JSON 스키마 (hwpx_write_jb_skill.md와 완전히 동일)

### 서면보고

```json
{
  "title": "보고서 제목",
  "doc_type": "서면보고",
  "dept": "부서명",
  "author": "작성자",
  "date": "2026. 05. 21.(목)",
  "sections": [
    {
      "heading": "대제목",
      "subsections": [
        {
          "heading": "중제목",
          "paragraphs": [
            {
              "text": "본문 1단계 내용입니다.",
              "subparagraphs": ["본문 2단계 내용입니다."],
              "provenance": [
                {
                  "type": "local",
                  "source_id": "src_local_xxx",
                  "local_path": "00_sources/<원천파일>.txt",
                  "local_anchor": "L42",
                  "trust_level": "official",
                  "publisher": "발행기관",
                  "reference_date": "YYYY-MM-DD",
                  "evidence_excerpt": "원문 핵심 문장 발췌",
                  "ssot_key": "ssot_xxx"
                }
              ],
              "agent_notes": [
                {
                  "kind": "review|factcheck|quality|revision|chart|writer_question",
                  "author": "리뷰어|팩트체커|체커|수정자|그래퍼|작성자",
                  "ts": "YYYY-MM-DDTHH:MM:SS+09:00",
                  "text": "메모 본문 (자연어)",
                  "severity": "info|warning|blocking",
                  "style_hint": "memo|footnote|sidebar|warning|reference|memo_field",
                  "refs": { "ssot_keys": ["ssot_xxx"], "round": 1 }
                }
              ]
            }
          ],
          "subsections": [
            {
              "heading": "소제목",
              "paragraphs": ["세부 내용입니다."]
            }
          ]
        }
      ],
      "table": {
        "rows": [
          ["헤더1", "헤더2"],
          ["데이터1", "데이터2"]
        ]
      },
      "conclusions": ["결론 내용입니다."],
      "notes": ["주석 내용입니다."]
    }
  ],
  "contacts": [
    { "dept": "부서명", "name": "담당자", "tel": "044-205-xxxx" }
  ],
  "attachments": ["첨부 파일명"]
}
```

### 보도자료

```json
{
  "title": "헤드라인",
  "subtitle": "부제목",
  "doc_type": "보도자료",
  "_templateType": "press",
  "dept": "홍보담당관",
  "author": "담당자",
  "date": "2026. 05. 21.(목)",
  "press_time_online": "2026. 05. 21.(목) 12:00 이후",
  "press_time_print": "2026. 05. 22.(금) 조간부터",
  "lead_lines": [
    "리드문 첫 줄입니다.",
    "이어지는 리드문입니다."
  ],
  "policy_ref": "관련 국정과제명",
  "sections": [
    {
      "heading": "소제목",
      "subsections": [
        {
          "heading": "세부항목",
          "paragraphs": ["본문 내용입니다."]
        }
      ]
    }
  ],
  "contacts": [
    { "dept": "담당부서", "name": "담당자", "tel": "044-205-xxxx" }
  ],
  "attachments": ["첨부자료명"]
}
```

### 국민권익위원회 의결서

```json
{
  "title": "제도개선 안건명",
  "doc_type": "의결서",
  "date": "2024. 12.",
  "decision": {
    "agency": "국 민 권 익 위 원 회",
    "agenda_no": "제2024 - 000호",
    "agenda_title": "｢제도개선 안건명｣",
    "target_agencies": "대상기관명",
    "resolution_date": "2024. 12. 00.",
    "order": "｢제도개선 안건명｣을 별지와 같이 ｢부패방지 및 국민권익위원회의 설치와 운영에 관한 법률｣ 제47조 규정에 따라 대상기관의 장에게 권고한다.",
    "reason": "별지와 같다.",
    "members": [
      { "role": "위 원 장", "name": "○ ○ ○" },
      { "role": "위   원", "name": "○ ○ ○" }
    ]
  },
  "toc": [
    { "text": "Ⅰ. 추진개요" },
    { "text": "Ⅱ. 제도 현황" },
    { "text": "Ⅲ. 현황 및 문제점", "children": ["1. 문제 묶음명"] },
    { "text": "Ⅳ. 개선방안", "children": ["1. 개선방안명"] },
    { "text": "Ⅴ. 조치사항" }
  ],
  "sections": []
}
```

## 변환 규칙

### 규칙 1: 계층 구조 매핑

| 사용자 입력 패턴 | JSON 계층 | 비고 |
|---|---|---|
| `Ⅰ.`, `Ⅱ.`, `1.`, `가.` 등 번호로 시작 + 굵은 제목 | `sections[].heading` | 대제목 (Ⅰ 자동 할당) |
| `□`, `1)` 등 중간 레벨 제목 | `sections[].subsections[].heading` | 중제목 (□ 자동 할당) |
| `가.`, `(1)` 등 하위 제목 | `subsections[].subsections[].heading` | 소제목 (가. 자동 할당) |
| `○` 또는 일반 문단 | `paragraphs[]` 문자열 또는 `{ "text": "...", "subparagraphs": [...] }` | 본문 1단계 (○ 자동 할당) |
| `-` 하위 설명·세부 항목 | `paragraphs[].subparagraphs[]` 또는 `subparagraphs[]` | 본문 2단계 (- 자동 할당) |
| `※` 또는 "참고" 문단 | `notes[]` | 주석 (※ 자동 할당) |
| `⇒` 또는 "결론" 문단 | `conclusions[]` | 결론 (⇒ 자동 할당) |
| 표 형태의 데이터 | `table.rows[][]` | 데이터 표 |
| "붙임" 으로 시작 | `attachments[]` | 첨부 파일 |
| 담당자 정보 | `contacts[]` | 담당자 표 |

### 규칙 2: 불릿/번호 기호를 JSON 값에 넣지 말 것

heading, paragraphs, subparagraphs, conclusions, notes 값에 불릿 기호(○, □, ⇒, ※, -, Ⅰ, Ⅱ 등)를
절대 포함하지 마세요. hwpx_write_jb_skill이 자동으로 추가합니다.

```
잘못된 예:  "heading": "□ 추진 배경"
올바른 예:  "heading": "추진 배경"

잘못된 예:  "paragraphs": ["○ 데이터 개방 건수가 3만 건임."]
올바른 예:  "paragraphs": ["데이터 개방 건수가 3만 건임."]

잘못된 예:  "paragraphs": ["- 세부 추진일정은 별도 수립함."]
올바른 예:  "paragraphs": [
  {
    "text": "추진일정을 단계적으로 관리할 계획임.",
    "subparagraphs": ["세부 추진일정은 별도 수립함."]
  }
]
```

### 규칙 2-1: `subparagraphs`와 `notes` 사용 기준

- 본문 1단계는 `○ (BULLET_L1)`, 본문 2단계는 `- (BULLET_L2)`, 주석은 `※`로 렌더링됨.
- `subparagraphs`는 상위 `○` 문단의 의미를 구성하는 2단계 본문 요소에 한정함.
- `subparagraphs` 대상은 세부 실행항목, 추진방식, 유형·분류, 절차·단계, 조건, 핵심 사례 목록임.
- `○` 문장이 여러 하위 과제, 방식, 유형, 단계, 사례를 예고하는 경우 상위 문장은 `paragraphs[].text`에 두고, 각 하위 항목은 `paragraphs[].subparagraphs[]`에 넣음.
- `가. 현황`, `나. 문제점` 같은 소제목 아래의 핵심 문장도 `paragraphs[]`에 넣어 `○` 본문으로 렌더링하고, 그 하위 근거·사례만 `subparagraphs[]`에 넣음.
- 하위 항목이 1개뿐이거나 상위 문장과 위계가 불명확하면 `subparagraphs`를 강제하지 않음.
- 단순 부연 설명, 출처, 통계 근거, 용어 정의, 일정, 전제, 예외, 유의사항, 참고 설명은 `notes[]`에 넣음.
- 단순히 문장을 짧게 보이게 하려는 목적으로 `subparagraphs`를 만들지 않음.
- `-`를 지우면 상위 `○` 본문 구조가 무너질 때는 `subparagraphs`가 맞고, `※`를 지워도 본문 흐름이 유지되면 `notes`가 맞음.
- `subparagraphs`와 `notes`는 의무 작성 항목이 아니며, 본문만으로 충분하면 빈 배열 또는 생략할 수 있음.

### 규칙 2-2: 국민권익위원회 의결서 구성 규칙

- 국민권익위원회 제도개선 의결서는 `doc_type`을 `"의결서"`로 설정함.
- 의결서 앞부분의 의안번호, 의안명, 대상기관, 의결일, 주문, 이유, 위원 명단은 `decision` 객체에 넣고 별지 본문과 섞지 않음.
- 별지 본문은 `Ⅰ. 추진개요`, `Ⅱ. 일반 현황/제도 현황`, `Ⅲ. 현황 및 문제점`, `Ⅳ. 개선방안`, `Ⅴ. 조치사항` 순서를 기본으로 함.
- `Ⅲ. 현황 및 문제점`은 문제 묶음별로 `현황`과 `문제점`을 분리하고, `Ⅳ. 개선방안`은 같은 순서로 대응시킴.
- 개선방안에는 조치 방향, 담당기관, 조치기한, 기대효과가 드러나야 함.
- 조치사항은 대상기관별 `조치할 사항`과 `조치기한`을 표 또는 목록으로 작성함.
- 민원·간담회·실태조사·관계기관 의견은 출처 유형을 보존하고, 직접 근거인지 참고 의견인지 구분함.
- 기준 우수보고서를 역추출한 `source_pack.json`이 있으면 최상위 `source_files`에 해당 경로를 기록하고, `sections` 안에 본문뿐 아니라 붙임 성격의 설문조사·신청서식 섹션도 작성할 수 있음.
- 수십 페이지급 의결서 JSON은 3단계로만 제한하지 않음. `sections[].subsections[].subsections[].subsections[]`까지 사용할 수 있으며, `현황`, `문제점` 같은 깊은 제목 아래 핵심 문장은 `paragraphs[]`, 세부 사례는 `subparagraphs[]`, 참고·충돌·출처 설명은 `notes[]`에 둠.
- 민원사례, 국민생각함, 실태조사, 법령·지침, 언론보도, 해외사례는 본문 속 문자열로만 묻지 말고 출처 유형이 드러나도록 별도 문단 또는 note로 배치함.
- 수치 충돌이 있는 경우 `notes[]`에 `수치 충돌 확인 필요`를 남기고, 충돌값을 임의 병합하지 않음.
- HWPX 추출 과정에서 붙은 표 문자열이 있으면 `paragraphs[]`로 작성하지 말고 `table.rows[][]`로 복원함.
- **(P-012 SoR)** 작성자는 `chart_candidates[]`를 작성하지 않음. 차트화 가능한 표라고 판단되면 본문에 `<<CHART:[설명]>>` 마커만 사용. 그래퍼가 마커와 표를 보고 `chart_candidates`를 생성함. 작성자 JSON에 잔존 chart_candidates가 있으면 컨버터가 무시함.
- 이미 완성된 별지·붙임 HWPX를 원본 보존 방식으로 붙일 때는 최상위 `appendices[]`를 사용함.
- `appendices[]` 항목은 `{ "id": "...", "title": "...", "type": "hwpx", "path": "...", "insert_after": "Ⅴ. 조치사항", "merge_mode": "preserve_original", "include_in_toc": true }` 형식을 사용함.
- `appendices[]`에 들어간 HWPX 원본의 표·서식·문단을 `sections[]`에 중복 재작성하지 않음.
- 별지와 본문 HWPX의 스타일이 다를 때 본문 문서의 여백·문단·글자·표 스타일에 맞춰 붙이려면 `merge_mode`를 `"normalize_to_body_style"`로 설정함.

### 규칙 3: govern_style_patter_skill.md 적용 (AI 친화 행정문서 가이드라인)

**① 주어·서술어 명확 — 개조식 금지**

입력이 개조식(명사 종결, 동사 원형)이어도 JSON paragraphs는 완전한 서술문으로 변환:

| 입력 (개조식) | 출력 (서술식) |
|---|---|
| "AI 문서 체계 혁신 필요" | "정부는 AI 시대에 맞는 문서 체계를 혁신할 필요가 있음." |
| "데이터 개방 3만 건 돌파" | "올해 공공데이터 개방 건수가 3만 건을 돌파하였음." |
| "스타트업 380개 참여" | "민간 분야에서 380개 스타트업이 참여하였음." |

종결 어미 통일: `~함`, `~임`, `~예정임`, `~있음`, `~하였음`

**② 표준 번호체계 준수**

사용자 입력에서 번호 체계(Ⅰ→1→가→1)→가)→...)를 인식하여 올바른 JSON 계층에 배치.
건너뛴 단계는 추론하여 채움.

**③ 사용자 제공 수치·고유명사 변경 금지**

"3만 건", "380개", "270억", "혁신행정담당관", "박은희" 등은 절대 변환하지 않고 그대로 유지.

### 규칙 4: sections 최소 개수

- 서면보고: sections 최소 2개 (예: "추진 배경", "주요 내용", "향후 계획" 등)
- 보도자료: sections 최소 1개 이상

### 규칙 5: paragraphs는 구체적인 서술

- 한 문장은 1개의 paragraph 요소
- 2문장 이상이면 각각 별도 paragraph로 분할
- paragraphs 배열 값은 완전한 문장이어야 함 (명사 나열 금지)

### 규칙 6: 컨텍스트 우선순위

1. 사용자가 제공한 내용/초안의 수치, 고유명사, 사실 관계 최우선 반영
2. 사용자 내용이 불충분한 부분은 가이드라인에 따라 그럴듯하게 보강
3. 사용자가 명시하지 않은 부서/담당자는 빈 값 또는 추정치로 채움

### 규칙 7: 날짜 형식

date 필드는 반드시 `"2026. 05. 21.(목)"` 형식 (YYYY. MM. DD.(요일))
press_time_online/print도 동일한 날짜 형식 사용.

## 변환 예시

### 예시 1: 간단한 메모 → 서면보고 JSON

```
입력:
올해 데이터 개방 3만 건 돌파. 민간 활용 스타트업 380개, 매출 270억.
내년까지 5만 건 목표. 데이터 품질 고도화 추진 예정.
```

```json
{
  "title": "공공데이터 개방 현황 및 추진 계획",
  "doc_type": "서면보고",
  "dept": "데이터혁신담당관",
  "author": "",
  "sections": [
    {
      "heading": "추진 배경",
      "paragraphs": [
        "정부는 공공데이터 개방을 확대하여 민간 혁신을 촉진할 필요가 있음.",
        "올해 공공데이터 개방 건수가 3만 건을 돌파하였음."
      ]
    },
    {
      "heading": "주요 추진 성과",
      "subsections": [
        {
          "heading": "민간 활용 현황",
          "paragraphs": [
            "공공데이터를 활용하는 스타트업이 380개에 달함.",
            "민간 분야에서 창출된 매출이 270억 원에 이름."
          ]
        }
      ]
    },
    {
      "heading": "향후 계획",
      "paragraphs": [
        "데이터 품질 고도화를 추진할 예정임.",
        "내년까지 공공데이터 개방 건수를 5만 건으로 확대할 계획임."
      ]
    }
  ],
  "contacts": [
    { "dept": "데이터혁신담당관", "name": "", "tel": "" }
  ]
}
```

### 예시 2: 구조화된 텍스트 → 서면보고 JSON

```
입력:
Ⅰ. 추진 배경
  AI 도입 필요성 증가. 행정 효율성 제고 필요.
  □ 추진 근거
    디지털플랫폼정부법 제정. AI 행정서비스 확대 계획 수립.
  □ 주요 과제
    ○ 문서 자동생성 시스템 도입
    ○ 공무원 AI 활용 교육
  ※ 예산은 기존 사업 내에서 편성
  ⇒ 업무 효율 30% 향상 기대
```

```json
{
  "title": "AI 기반 행정문서 자동생성 도입 계획",
  "doc_type": "서면보고",
  "dept": "혁신행정담당관",
  "author": "",
  "sections": [
    {
      "heading": "추진 배경",
      "paragraphs": [
        "AI 도입 필요성이 증가하고 있으며 행정 효율성 제고가 필요함."
      ],
      "subsections": [
        {
          "heading": "추진 근거",
          "paragraphs": [
            "디지털플랫폼정부법이 제정되었음.",
            "AI 행정서비스 확대 계획이 수립되었음."
          ]
        },
        {
          "heading": "주요 과제",
          "paragraphs": [
            "문서 자동생성 시스템을 도입할 계획임.",
            "공무원 AI 활용 교육을 실시할 예정임."
          ]
        }
      ],
      "notes": [
        "예산은 기존 사업 내에서 편성됨."
      ],
      "conclusions": [
        "업무 효율 30% 향상이 기대됨."
      ]
    }
  ],
  "contacts": [
    { "dept": "혁신행정담당관", "name": "", "tel": "" }
  ]
}
```

### 예시 3: 키워드 → 보도자료 JSON

```
입력:
AI 행정서비스 도입 성과 발표. 국민 만족도 85%. 2026년 하반기 전 부서 확대.
```

```json
{
  "title": "AI 행정서비스 도입 성과 발표",
  "subtitle": "국민 만족도 85% 달성, 2026년 하반기 전 부서 확대",
  "doc_type": "보도자료",
  "_templateType": "press",
  "dept": "디지털정부혁신담당관",
  "author": "",
  "lead_lines": [
    "행정안전부는 AI 행정서비스 도입 성과를 발표하였음.",
    "국민 만족도 조사 결과 85%의 긍정 응답을 기록하였음.",
    "2026년 하반기에는 전 부서로 서비스를 확대할 예정임."
  ],
  "sections": [
    {
      "heading": "AI 행정서비스 도입 현황",
      "paragraphs": [
        "행정안전부는 작년 3월부터 AI 기반 행정서비스를 도입하여 운영 중임.",
        "현재 15개 기관에서 42개 서비스가 운영되고 있음."
      ]
    },
    {
      "heading": "국민 만족도 조사 결과",
      "paragraphs": [
        "이용자 대상 만족도 조사 결과 전체 평균 85%의 만족도를 보임.",
        "특히 문서 자동작성 서비스에서 90%의 높은 만족도를 기록하였음."
      ]
    },
    {
      "heading": "향후 확대 계획",
      "paragraphs": [
        "2026년 하반기에는 전체 중앙행정기관으로 서비스를 확대할 계획임.",
        "2027년까지 지방자치단체까지 단계적으로 확대할 예정임."
      ]
    }
  ],
  "contacts": [
    { "dept": "디지털정부혁신담당관", "name": "", "tel": "" }
  ]
}
```

## hwpx_write_jb_skill.md와의 정합성 체크리스트

생성한 JSON이 hwpx_write_jb_skill에 전달 가능한지 확인:

- [ ] `title` (문자열) — 필수
- [ ] `doc_type` ("서면보고" 또는 "보도자료") — 필수
- [ ] 보도자료의 경우 `_templateType`: "press" — 필수
- [ ] `sections` (배열) — 최소 1개 이상
- [ ] 각 `sections[].heading` (문자열) — 불릿/번호 없음
- [ ] `sections[].paragraphs` (문자열 또는 `{text, subparagraphs}` 배열, 선택) — 불릿/번호 없음
- [ ] `subparagraphs` (문자열 배열, 선택) — 본문 2단계 `-`로 변환할 내용
- [ ] `sections[].subsections` (배열, 선택) — 중첩 가능
- [ ] `sections[].conclusions` (문자열 배열, 선택) — 불릿 없음
- [ ] `sections[].notes` (문자열 배열, 선택) — 주석 `※`로 변환할 내용, 참고·전제·산식·유의사항은 이 필드 사용
- [ ] `sections[].table.rows` (2차원 배열, 선택)
- [ ] `contacts` (배열, 선택) — 각 항목: dept, name, tel
- [ ] `attachments` (문자열 배열, 선택)
- [ ] 보도자료: `subtitle`, `lead_lines`, `press_time_online`, `press_time_print`
- [ ] 모든 문자열은 완전한 서술문 (~함, ~임, ~예정임, ~있음)
- [ ] 사용자 제공 수치/고유명사가 그대로 유지되었는지 확인
- [ ] (v18+) `charPrIDRef`, `paraPrIDRef`, `font`, `font_size` 등 스타일 ID/속성 직접 명시 없음
- [ ] (v18+) `notes[]` 에 `style_hint` 가 있다면 지원 값(memo / footnote / sidebar / warning / reference / memo_field) 안에 있음
- [ ] (v18+) 1차 출처·산정식·SHA256 등 메타는 `style_hint: "memo_field"` 권고 (한컴 정식 메모로 분리)

## 파일 구조

```
hwpx-generator/
├── report_json_struct_skill.md    ← 이 파일 (Step 1: 내용 → JSON)
├── hwpx_write_jb_skill.md         ← Step 2: JSON → HWPX
└── govern_style_patter_skill.md   ← 행안부 가이드라인 패턴 참조
```
