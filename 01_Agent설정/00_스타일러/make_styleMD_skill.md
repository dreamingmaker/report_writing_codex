# HWPX 스타일 분석 → 마크다운 패턴 정의 생성 Skill

> **이 파일은 정책 v18+에 맞춰 갱신됨 (마지막 갱신: 2026-05-26)**
> - (v18+) §0 4단계 분석 절차 (양식 분석 → 초안 분석 → 격차 진단 → header_patch 생성)
> - (v18+) `*_style.json` 스키마에 `header_patch[]` 추가
> - (v18+) 사용자 제공 HWPX(양식 또는 초안 또는 양쪽 모두) 1건이라도 있으면 의무 가동

## 0. (v18+) 4단계 분석 절차 — 양식+초안 동시 분석

스타일러는 사용자 제공 HWPX가 **양식 1건만 / 초안 1건만 / 양쪽 모두** 어느 경우라도 가동되어야 함. 양쪽이 다 있을 때는 다음 4단계 절차를 따라 결합 분석함.

### 0.1 단계 1 — 양식 분석 (서식 본진)

양식(샘플 보고서) HWPX의 header.xml + section0.xml을 분석하여 다음을 추출:

- 등록된 모든 `<hh:charPr>` 의 id/height/font/color/bold 표
- 등록된 모든 `<hh:paraPr>` 의 id/align/margin/intent/linePct 표
- 본문 단락 sampling — role 후보(meta, title, h2, body, body_sub, note, conclusion, attach)별 `paraPrIDRef`/`charPrIDRef` 최빈값
- borderFill / fontfaces / 색상 팔레트

산출: 양식 기준 `*_style.json` 의 `role_styles[<role>].cp/pp`, `leading_spaces`, `fontfaces[]`, `borderfills[]`.

### 0.2 단계 2 — 초안 분석 (사용자 작성 본문)

초안(작성자 1차본) HWPX의 본문에서 다음을 추출:

- 초안에서 실제로 사용한 role 빈도 (예: `note` 84건, `body` 312건, `h2` 24건)
- 초안 본문에 등장하는 charPr ID 의 빈도 (예: cp=17 — note에서 84건, cp=14 — body에서 312건)
- 초안의 ※ 단락의 charPr 통계화 — `note` role 의 권위 cp 결정 (가장 빈도 높은 cp를 채택)

산출: 초안 기준 role 빈도 표 + ※/⇒/□ 마커별 charPr 통계.

### 0.3 단계 3 — 격차 진단 (양식 vs 초안)

양식과 초안을 1:1 비교하여 다음을 진단:

| 격차 유형 | 진단 결과 | 보완 방법 |
|---|---|---|
| 양식에 정의된 role이 초안에서 미사용 | `role_styles[<role>]`는 그대로 유지 (작성자가 차후 사용 가능) | — |
| 초안에서 사용한 charPr가 양식에 없음 | header.xml 에 신규 등록 필요 → `header_patch[]` 명세 작성 | §0.4 |
| 양식과 초안의 role-charPr 매핑이 다름 | 작성자가 채택할 ID 명시 (양식 우선 또는 초안 우선 결정) | `role_styles[<role>].cp` 결정 |
| 위계 불일치 (예: ※가 본문보다 큰 height) | warning — `layout_gap_SKILL.md` 격차 카탈로그 추가 | header_patch로 수정 |
| 본문 prefix 공백이 양식과 다름 | `leading_spaces` 보정 | `role_styles[<role>].leading_spaces` |

산출: 격차 진단 표 + 각 격차의 보완 방법.

### 0.4 단계 4 — `header_patch[]` 생성 (양식에 없는 charPr 신규 등록)

격차 진단 결과 양식 header.xml 에 추가 등록이 필요한 charPr/paraPr 가 있으면 `*_style.json` 의 `header_patch[]` 에 다음 형식으로 명세:

```json
{
  "role_styles": {
    "note": { "cp": "100", "pp": "200", "leading_spaces": 4 }
  },
  "header_patch": [
    {
      "kind": "charPr",
      "new_id": "100",
      "purpose": "memo 본문 — 12pt 맑은 고딕 (양식에 없어 신규 등록)",
      "xml": "<hh:charPr id=\"100\" height=\"1200\" textColor=\"#000000\" shadeColor=\"none\" useFontSpace=\"0\" useKerning=\"0\" symMark=\"NONE\" borderFillIDRef=\"2\"><hh:fontRef hangul=\"1\" latin=\"1\" hanja=\"1\" japanese=\"1\" other=\"1\" symbol=\"1\" user=\"1\"/><hh:ratio hangul=\"100\" latin=\"100\" hanja=\"100\" japanese=\"100\" other=\"100\" symbol=\"100\" user=\"100\"/></hh:charPr>"
    },
    {
      "kind": "paraPr",
      "new_id": "200",
      "purpose": "memo 본문 — LEFT 정렬 (JUSTIFY spread 방지)",
      "xml": "<hh:paraPr id=\"200\" tabPrIDRef=\"0\" condense=\"0\" fontLineHeight=\"0\" snapToGrid=\"1\" suppressLineNumbers=\"0\" checked=\"0\"><hh:align horizontal=\"LEFT\" vertical=\"BASELINE\"/><hh:margin intent=\"-1900\" left=\"2800\" right=\"0\" prev=\"0\" next=\"0\"/><hh:lineSpacing type=\"PERCENT\" value=\"150\" unit=\"HWPUNIT\"/></hh:paraPr>"
    }
  ]
}
```

**규칙**:

- `new_id`는 양식 header.xml 에 없는 새 ID여야 함 (충돌 시 컨버터가 reject).
- `purpose`는 사람이 읽을 수 있는 설명 — 차후 정책 추적용.
- `xml`은 한컴 호환 XML 그대로. 네임스페이스 prefix 는 컨버터가 정규화.
- 컨버터의 `_apply_header_patch(header_root, patch_list)` 가 patch를 inject.
- 체커 F2 검수가 `new_id` 가 실제 header.xml 에 들어갔는지 확인.

### 0.5 결합 분석 출력 — `*_style.json` 확장 스키마 (v18+)

```json
{
  "source_files": {
    "form": "보고서서식/양식.hwpx",
    "draft": "보고서서식/초안.hwpx"
  },
  "role_styles": {
    "meta":            { "cp": "...", "pp": "...", "leading_spaces": 0 },
    "title":           { "cp": "...", "pp": "...", "leading_spaces": 0 },
    "section_heading": { "cp": "...", "pp": "...", "leading_spaces": 2 },
    "h2":              { "cp": "...", "pp": "...", "leading_spaces": 0 },
    "body":            { "cp": "...", "pp": "...", "leading_spaces": 1 },
    "body_sub":        { "cp": "...", "pp": "...", "leading_spaces": 3 },
    "note":            { "cp": "...", "pp": "...", "leading_spaces": 4 },
    "memo":            { "cp": "...", "pp": "...", "leading_spaces": 0 },
    "conclusion":      { "cp": "...", "pp": "...", "leading_spaces": 1 },
    "attach":          { "cp": "...", "pp": "...", "leading_spaces": 0 }
  },
  "section_heading_table": { "cell_widths": [2800, 900, 38820] },
  "header_patch": [ /* §0.4 형식 */ ],
  "gap_diagnosis": {
    "missing_in_form": ["note의 LEFT 정렬 paraPr"],
    "missing_in_draft": ["chart_caption role 미사용"],
    "hierarchy_warnings": ["note charPr height(15pt) > body charPr height(14pt) — 위계 역전"]
  }
}
```

### 0.6 note role 추출 절차 (초안 ※ 단락 통계화)

체커가 발견한 결함 사례 (※ charPr 17 → 15pt 가 본문 14pt 보다 큼) 재발 방지:

1. 초안 section0.xml 의 모든 `<hp:p>` 에서 텍스트가 `※` 로 시작하는 단락 추출
2. 각 단락의 `charPrIDRef` 빈도 카운트 (예: cp=17 → 80건, cp=14 → 4건)
3. 최빈 cp 를 `role_styles.note.cp` 후보로 채택
4. 양식 header.xml 에서 해당 cp 의 height 확인
5. body cp 의 height 와 비교 → note > body 이면 **격차 경고**:
   - 옵션 A: 양식의 다른 charPr 중 본문보다 작은 cp 검색 후 채택
   - 옵션 B: `header_patch[]` 로 신규 charPr 등록 (예: 12pt)
6. 결정된 cp 를 `role_styles.note.cp` 에 기록 + `gap_diagnosis.hierarchy_warnings[]` 에 변경 사유 기록

## 개요

기존 HWPX 파일을 분석하여 스타일 패턴을 추출하고,
`govern_style_patter_skill.md` 형식의 마크다운 정의 파일을 생성합니다.

## 입력/출력

```
입력:  .hwpx 파일 경로 (기존 보고서/보도자료)
출력:
  - <파일명>_style.md   : 사람이 읽는 스타일 분석 보고서
  - <파일명>_style.json : 컨버터 입력용 스타일 정의 (동일 폴더·동일 stem)
```

`_style.json`은 `_style.md`와 짝을 이루어 항상 자동 생성됩니다. 컨버터는 이 JSON을 `generate_hwpx.py --style-json <파일>_style.json`으로 받아 본문 paraPr/charPr ID와 본문 prefix 공백을 적용합니다.

## 워크플로우

### Step 1 — HWPX 파일 분석

분석 스크립트 실행:

```bash
python skill-python/scripts/analyze_hwpx_style.py <hwpx_file> [출력.md]
```

예시:
```bash
python skill-python/scripts/analyze_hwpx_style.py 보고서.hwpx
# → 보고서_style.md 자동 생성

python skill-python/scripts/analyze_hwpx_style.py 보고서.hwpx 내스타일정의.md
# → 내스타일정의.md 로 저장
```

### Step 2 — 분석 결과 확인

출력되는 마크다운에는 다음 항목이 포함됩니다:

| 항목 | 설명 |
|------|------|
| 문서 구조 개요 | 파일명, 문서 유형, 문단/표 개수, charPr/paraPr 범위 |
| 감지된 문서 패턴 | 메타/제목표/중제목/본문/주석/결론/붙임 여부 |
| 폰트 사용 패턴 | 등록 폰트 목록 + 폰트별 사용 빈도 |
| charPr 정의 | 글자 스타일(ID/높이/폰트/굵게/색상) 표 |
| paraPr 정의 | 문단 스타일(ID/정렬/여백/들여쓰기/줄간격) 표 |
| borderFill 정의 | 테두리/채움(ID/좌/우/상/하/채움색) 표 |
| 색상 패턴 요약 | 글자색/채움색/선색 팔레트와 사용 수 |
| 표 구조 패턴 | 표별 행×열, 표 너비, 첫 행 셀 너비, borderFill ID |
| 컨버터 전달용 스타일 JSON | 역할별 paraPr/charPr ID, 본문 prefix 공백 칸수(`leading_spaces`), 대제목 1×3 표 열 너비 등 컨버터가 그대로 사용할 구조화 값 |
| 스타일 패턴별 상세 | pp_cp 조합별 문단 수, 폰트/정렬/샘플 텍스트 |
| 추정 스타일 이름 매핑 | 텍스트 패턴 기반 역할 추정 (meta/h2/body/note 등) |
| 문서 구조 패턴 요약 | 서면보고/보도자료 표준 패턴과 비교 |
| charPr/paraPr ID 매핑 | 추정 이름별 사용된 ID 관계 |
| 스타일 일관성 검증 | 폰트 수/들여쓰기 간격/패턴 편중 분석 |

### Step 3 — 생성된 마크다운 검토 및 활용

생성된 `_style.md` 파일을 `govern_style_patter_skill.md`와 비교하여:

- 동일한 charPr/paraPr ID 매핑이면 기존 정의 재사용 가능
- 새로운 스타일 패턴이 발견되면 정의에 추가
- 폰트/색상/테두리 차이점 식별
- 대제목 번호 셀 배경색, 대제목 하단선, 표 헤더 채움색처럼 출력에 직접 필요한 색상은 컨버터 스타일 정의에 반영
- 대제목 1×3 표의 첫열/둘째열/셋째열 `cellSz width` 값은 컨버터 전달용 스타일 JSON의 `style.section_heading_table.cell_widths`에 반영

## 분석 스크립트 설명

스크립트 `analyze_hwpx_style.py`는:

1. HWPX(ZIP) 파일을 열어 `Contents/header.xml`과 `Contents/section0.xml`을 추출
2. **header.xml**에서:
   - `<hh:fontface>` → 등록된 폰트 목록
   - `<hh:charPr>` → 글자 스타일 (ID/높이/폰트/색상/굵기)
   - `<hh:paraPr>` → 문단 스타일 (ID/정렬/여백/들여쓰기/줄간격)
   - `<hh:borderFill>` → 테두리/채움 정의
   - 글자색/채움색/선색 → 색상 패턴 요약
3. **section0.xml**에서:
   - 모든 `<hp:p>` 요소의 `paraPrIDRef`/`charPrIDRef` 추출
   - `pp(paraPr ID)_cp(charPr ID)` 조합별로 그룹핑
   - 각 그룹의 문단 수, 샘플 텍스트, 표 포함 여부 수집
   - 단락 본문의 **앞 공백 칸수**(leading_spaces)를 측정하여 `body`/`body_sub`/`h2`/`section_heading`/`note` 등 역할별 최빈값 산출
   - 모든 `<hp:tbl>`의 `rowCnt`, `colCnt`, `<hp:cellSz width>`를 수집하여 1×3 대제목 표 열 너비 추출
4. 텍스트 패턴(□/○/※/⇒/붙임/메타)으로 각 스타일의 역할 추정
5. `govern_style_patter_skill.md` 형식의 마크다운으로 출력
6. `govern_style_patter_skill.md`는 동일한 폴더 위에 있음

## 의존성

- Python 3.7+ (표준 라이브러리만 사용)
- 외부 라이브러리 불필요

## 작업완료후 행동
- `_style.md`와 `_style.json` 두 경로를 함께 오케스트레이터에게 반환함
- 컨버터에는 `_style.json` 경로를 `generate_hwpx.py --style-json <경로>` 인자로, `_style.md`는 사람이 검토하는 보조자료로 제공하도록 안내함
- 컨버터의 본문 prefix 공백 적용은 `role_styles[<role>].leading_spaces`에 전적으로 의존하므로, 해당 필드가 비어 있는 역할이 있으면 오케스트레이터에게 경고함
