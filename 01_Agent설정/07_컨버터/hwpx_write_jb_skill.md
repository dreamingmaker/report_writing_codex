# HWPX 파일 문제없이 생성하는 Skill

> **이 파일은 정책 v18+에 맞춰 갱신됨 (마지막 갱신: 2026-05-26)**
> - (v18+) §0 charPr/paraPr 하드코딩 금지 규정 신설 — 모든 ID는 style.json에서 조회
> - (v18+) §0.4 양식에 없는 charPr는 `header_patch[]`로만 신규 등록 (스타일러 명세 필수)
> - (v17+) 라이브러리 누락 시 사용자 동의 절차 (Agent.md §0 참조)

## 0. (v18+) charPr/paraPr/borderFill 하드코딩 금지 규정 — 필수 준수

`generate_hwpx.py`(및 보조 스크립트)는 **모든** `charPrIDRef`/`paraPrIDRef`/`borderFillIDRef` 값을 다음 우선순위로 결정해야 함. 코드에 숫자 리터럴(`"4"`, `"17"` 등)을 직접 set하는 방식은 v18+ 에서 금지.

> **HWPX-081 (v15+ 추가)**: `borderFillIDRef`는 표 셀·문단 경계선·배경색 등에 적용되는 ID로, charPr/paraPr와 동일하게 양식 header.xml에 사전 정의된 ID만 사용 가능. 본문에서 신규 borderFill 필요 시 스타일러 `header_patch[]`에 `{"kind": "borderFill", "new_id": "...", "xml": "..."}` 명세 필요. 컨버터 임의 생성 금지. 위반 grep 패턴: `set\(["\']borderFillIDRef["\'],\s*["\']\d+["\']\)`.

### 0.1 ID 조회 우선순위

```
1순위: doc["style"]["role_styles"][<role>]["cp" | "pp"]   ← 스타일러 *_style.json
2순위: REFERENCE_DECISION_STYLE[<role>]["cp" | "pp"]      ← --style-preset reference_decision 기본값
3순위: govern_style_patter_skill.md §9 매핑 표           ← 양식 기본 fallback
4순위: 그 외 → blocking error (스타일러 신규 가동 요청)
```

### 0.2 위반 패턴 grep 예시

다음 패턴이 컨버터 스크립트에 있으면 v18+ 정책 위반임. 정기 점검 시 CI에서 grep 차단 권고.

```bash
# Bash / WSL
grep -nE 'set\(["\x27]?(char|para)PrIDRef["\x27]?,\s*["\x27]?[0-9]+["\x27]?\)' \
  01_Agent설정/07_컨버터/scripts/generate_hwpx.py

# PowerShell
Select-String -Path generate_hwpx.py -Pattern 'set\("(char|para)PrIDRef",\s*"\d+"\)'
```

**허용되는 패턴**: 변수 또는 style.json 조회 결과만 set.

```python
# OK: 변수 경유
cp = _role_charpr(doc, "note")        # role_styles[note].cp 조회
run.set("charPrIDRef", cp)

# OK: 함수 헬퍼 경유
mp.set("paraPrIDRef", _role_parapr(doc, "memo"))

# NOT OK (v18+ 위반): 숫자 리터럴 직접 set
run.set("charPrIDRef", "17")
```

### 0.3 메모 단락의 ID 결정 (v18+)

`_inject_hp_memo_to_paragraph()` 안에서 메모 본문 paragraph의 `paraPrIDRef`/`charPrIDRef`는 다음 순서로 결정:

```
1. doc["style"]["role_styles"]["memo"]["pp" | "cp"]    ← 스타일러 명세 (있으면)
2. doc["style"]["role_styles"]["note"]["pp" | "cp"]    ← 주석 role과 공유 (fallback)
3. 양식 기본 메모 스타일 ID (header.xml에서 "메모" styleId 탐색)
4. 그 외 → blocking error + 스타일러 재가동 요청
```

v17 이전에 `mp.set("paraPrIDRef", "4")`, `mr.set("charPrIDRef", "4")` 같이 하드코딩한 위치는 모두 위 헬퍼로 교체 필요. **현재 generate_hwpx.py의 `_inject_hp_memo_to_paragraph` 함수 내부에 잔존하는 하드코딩은 TODO로 등록됨** (§0.5 참조 — 라인 번호 대신 함수명/심볼로 추적).

### 0.4 양식에 없는 charPr 신규 등록 (header_patch)

본문에서 필요한 charPr 또는 paraPr이 양식 header.xml에 없으면 **컨버터가 임의로 만들지 말 것**. 다음 절차를 따름.

1. 스타일러가 `*_style.json` 안 `header_patch[]`에 명세를 제공해야 함:
   ```json
   {
     "header_patch": [
       {
         "kind": "charPr",
         "new_id": "100",
         "purpose": "memo body — 12pt 맑은 고딕",
         "xml": "<hh:charPr id=\"100\" height=\"1200\" textColor=\"#000000\">…</hh:charPr>"
       }
     ]
   }
   ```
2. 컨버터의 `_apply_header_patch(header_root, patch_list)` 헬퍼가 각 patch를 header.xml에 inject.
3. 컨버터는 patch에 명시된 `new_id`만 사용 가능 — 임의 charPr/paraPr 생성 금지.
4. patch가 적용 안 되었으면 (체커 F2가 검출) → blocking, 컨버터 재호출.

### 0.5 현재 잔존 하드코딩 (HWPX-096 — v18+ 함수명 기반 추적 SoR)

`scripts/generate_hwpx.py` 에 다음 위치에 숫자 리터럴 잔존 (라인 번호 대신 **함수명/심볼**로 추적 — HWPX-024+HWPX-096 SoR. 라인 번호는 리팩토링 시 자주 바뀌므로 사용 금지):

| 함수/심볼 | 코드 | 용도 | 현재 정리 상태 |
|---|---|---|---|
| `_render_section_heading_row` outer run | `run.set("charPrIDRef", "0")` | 대제목 1×3 표 outer run | 양식 기본 charPr 0번 fallback (HWPX-097 cp=0 존재 검증 추가) — 안정 |
| `_render_table_object` cell paragraph init | `cell_p.set("paraPrIDRef", "0")` | 표 셀 안 paraPr | 양식 기본 0번 fallback (HWPX-097 pp=0 존재 검증 추가) — 안정 |
| `_inject_hp_memo_to_paragraph` memo paraPr | `_role_parapr(doc, "memo_body", "4")` | 메모 본문 단락 paraPr | **SHARED-009 정리 완료** — style.json `role_styles["memo_body"]` 동적 매핑, 누락 시 SHARED-001 dynamic patch |
| `_inject_hp_memo_to_paragraph` memo run | `_role_charpr(doc, "memo_body", "4")` | 메모 본문 run charPr | **SHARED-009 정리 완료** — 위와 동일 |
| `_inject_hp_memo_to_paragraph` MemoShapeIDRef | `_styles["memo_body"].memoShape_id or "65535"` | 메모 shape ID | **HWPX-092 정리 완료** — style.json 동적 조회, 미정의 시 65535 fallback |

보도자료 ID 전체 하드코딩(HWPX-038)도 함수 호출 기반 매핑으로 정리 완료. 신규 잔존 발견 시 본 표에 **함수명**을 추가하며 라인 번호는 기재 금지.

## v12+ provenance 처리 (필수)

작성자가 본문 단위(paragraph/subparagraph/note/conclusion/표 셀)에 `provenance[]`를 첨부했으면, `generate_hwpx.py`의 `_collect_provenance_for_memos(doc)`가 자동 처리:

1. 본문 텍스트 끝에 `※(출처 #N)` 인라인 마커를 in-place 삽입 (한글에서 즉시 보임).
2. `doc["_provenance_trace_notes"]`에 #N별 출처 메타 적재 (한글 메모 텍스트 포맷 포함).
3. 출력 직후 `<output>_provenance_trace.json` 메타 파일로 저장.
4. 사용자는 한글에서 본문 마커를 확인 → 메타 파일로 로컬 파일 경로/외부 URL/SHA256/발췌/SSOT 키를 직접 검증.

스키마와 신뢰도 등급은 `01_Agent설정/_shared/provenance_schema.md`와 `01_Agent설정/_shared/source_trust_levels.md` 참조. v12+ 부터 한컴 호환 `<hp:fieldBegin type="MEMO">` 정식 삽입 + 본문 ※(출처 #N) 마커 + `*_provenance_trace.json` 메타 파일 3중 출력으로 사용자 검증 가능.

**PDF/인쇄 render 시 메모는 자동 제외**됨 (한컴 기본 동작). 본문에 ※(출처 #N) 마커만 인쇄되고, 메모창 내용(URL/SHA256/발췌/SSOT 키)은 PDF에 나오지 않음 — 문서의 가독성·기밀성을 위한 의도된 동작. 자세한 내용은 `_shared/hp_memo_skill.md` §4.4.

## 1. HWPX 파일 포맷 이해

HWPX = ZIP 아카이브 (압축된 XML들의 집합)

```
문서.hwpx (ZIP)
├── mimetype                    ← "application/hwp+zip" (ZIP_STORED, 첫 번째 파일)
├── META-INF/
│   ├── container.xml           ← 루트 파일 선언
│   ├── container.rdf           ← 메타데이터 RDF
│   └── manifest.xml            ← 포함 파일 목록
├── Contents/
│   ├── content.hpf             ← OPF 패키지 선언 (spine 순서)
│   ├── header.xml              ← ⭐ 핵심: 폰트/문자스타일/문단스타일/테두리채움 정의
│   └── section0.xml            ← 본문 내용 (섹션 단위 XML)
├── Preview/
│   ├── PrvImage.png            ← 미리보기 이미지
│   └── PrvText.txt             ← 미리보기 텍스트
├── settings.xml                ← 커서 위치 등 문서 설정
└── version.xml                 ← 한글 버전 정보
```

**핵심 규칙**: `mimetype`은 반드시 **압축 없이(ZIP_STORED)** 첫 번째 파일로 저장되어야 함. 그렇지 않으면 한글에서 "손상된 파일" 오류 발생.

## 2. 템플릿 기반 접근법 (필수)

**직접 XML을 처음부터 생성하지 말 것.** 반드시 한글 프로그램으로 만든 **검증된 base64 템플릿**을 내장하고 section0.xml만 교체하는 방식 사용.

### 왜 템플릿이 필수인가?
- header.xml에는 수많은 폰트ID/스타일ID/테두리ID 참조 관계가 존재
- content.hpf는 OPF 규격을 따라야 함
- container.xml/container.rdf 간의 참조 일치 필요
- 한글이 엄격하게 검증하는 바이너리 시그니처 존재
- 템플릿을 그대로 두고 section0.xml만 교체하면 **어떤 환경에서도 100% 정상 파일 생성**

### 템플릿 구성 예시
```python
# template 딕셔너리 구조
TEMPLATE = {
    "mimetype": base64("application/hwp+zip"),
    "Contents/content.hpf": base64(...),  # OPF 패키지
    "Contents/header.xml": base64(...),   # 스타일 정의 (수정 필요 시 패치)
    "Contents/section0.xml": base64(...), # 빈 section (본문으로 교체)
    "META-INF/container.xml": base64(...),
    "META-INF/container.rdf": base64(...),
    "META-INF/manifest.xml": base64(...),
    "settings.xml": base64(...),
    "version.xml": base64(...),
}
```

## 3. 생성 파이프라인 (4단계)

### STEP 1: section0.xml 빌드
- 템플릿의 section0.xml을 파싱
- 첫 번째 `<hp:p>` (secPr 포함)는 유지, 나머지 단락 제거
- 문서 구조에 따라 새 단락/표를 순서대로 추가

**핵심 XML 요소**:
```xml
<hp:p id="123456789" paraPrIDRef="0" styleIDRef="0" pageBreak="0" columnBreak="0" merged="0">
  <hp:run charPrIDRef="0">
    <hp:t>문장 내용</hp:t>
  </hp:run>
</hp:p>
```

**표 생성 구조**:
```xml
<hp:p>
  <hp:run charPrIDRef="0">
    <hp:tbl id="..." rowCnt="3" colCnt="3" borderFillIDRef="3" cellSpacing="0">
      <hp:sz width="42520" height="10800"/>
      <hp:pos treatAsChar="1" .../>
      <hp:outMargin left="0" right="0" top="0" bottom="0"/>
      <hp:inMargin left="0" right="0" top="0" bottom="0"/>
      <hp:tr>
        <hp:tc borderFillIDRef="3" hasMargin="0">
          <hp:subList vertAlign="CENTER">
            <hp:p><hp:run><hp:t>셀내용</hp:t></hp:run></hp:p>
          </hp:subList>
          <hp:cellAddr colAddr="0" rowAddr="0"/>
          <hp:cellSpan colSpan="1" rowSpan="1"/>
          <hp:cellSz width="14173" height="3600"/>
          <hp:cellMargin left="0" right="0" top="0" bottom="0"/>
        </hp:tc>
      </hp:tr>
    </hp:tbl>
  </hp:run>
</hp:p>
```

**셀 병합 금지**: `colSpan`/`rowSpan`은 반드시 `"1"`

### STEP 2: header.xml 패치
템플릿 header.xml에 동적으로 필요한 스타일 추가:

**① 폰트 등록**: `<hh:fontfaces>`에 3개 폰트 필수 등록
| 폰트 | familyType | 용도 |
|------|-----------|------|
| 맑은 고딕 | FCAT_GOTHIC | 본문/표/주석/메타 |
| HY헤드라인M | FCAT_GOTHIC | 제목/대제목/중제목 |
| 휴먼명조 | FCAT_MYUNGJO | 본문/결론 |

한글(HANGUL), 라틴(LATIN), 한자(HANJA) 각 언어별로 동일 폰트 등록 필요

**② 문자 스타일(charPr)**: 11개 스타일
```javascript
// [name, height(pt*100), font, bold, color]
['meta',       1300, '휴먼명조',    false, '#000000']
['title',      2000, 'HY헤드라인M', false, '#000000']
['sec_num',    1500, '맑은 고딕',   true,  '#FFFFFF']  // 흰색 on 남색
['sec_title',  1600, 'HY헤드라인M', false, '#000000']
['h2',         1600, 'HY헤드라인M', false, '#000000']
['body',       1500, '휴먼명조',    false, '#000000']
['note',       1200, '맑은 고딕',   false, '#000000']
['tbl_hdr',    1200, '맑은 고딕',   true,  '#000000']
['tbl_body',   1200, '맑은 고딕',   false, '#000000']
['conclusion', 1500, '휴먼명조',    false, '#000000']
```

**③ 문단 스타일(paraPr)**: 13개 스타일
```javascript
// [name, halign, leftMargin, indent, linePct, prev, next]
['meta',       'CENTER',  0,    0, 130,    0,  700]
['title',      'CENTER',  0,    0, 130,    0, 2000]
['sec_num',    'CENTER',  0,    0, 160,    0,    0]
['sec_title',  'JUSTIFY', 0,    0, 160,    0,    0]
['h2',         'JUSTIFY', 1400, 0, 160, 2400,  400]
['body',       'JUSTIFY', 2800, 0, 160,  400,    0]
['body_sub',   'JUSTIFY', 4200, 0, 160,  200,    0]
['note',       'JUSTIFY', 2800, 0, 150, 1000,    0]
['tbl',        'CENTER',  0,    0, 160,    0,    0]
['conclusion', 'JUSTIFY', 2800, 0, 160, 1200,    0]
['spacer',     'JUSTIFY', 0,    0, 130,    0,    0]
['l3_heading', 'JUSTIFY', 2800, 0, 160, 1400,  400]
['attach',     'JUSTIFY', 0,    0, 160, 2800,    0]
```

**④ 테두리/채움(borderFill)**: 7개 정의
| ID | key | 용도 |
|----|-----|------|
| 4 | title_box | 연하늘(#DFEAF5) 배경, 하단+우측 굵은선 |
| 5 | sec_num_box | 남색(#003366) 배경, 흰색 글자 |
| 6 | sec_gap | 투명 |
| 7 | sec_title_box | 하단 남색(#315F97) 밑줄 |
| 8 | sec_hdr_tbl | 테두리 없음 |
| 9 | tbl_hdr | 표 헤더 (상하 굵은선) |
| 10 | tbl_body | 표 본문 (가는선) |

### STEP 3: section0.xml 스타일 패치
STEP 1에서 생성한 section0.xml의 모든 단락/표에 STEP 2에서 정의한 스타일 ID를 매핑:

**표 타입 판별 로직**:
```
- 1행 1열 + 첫 텍스트 == 문서 제목 → title_box 테두리 적용
- 1행 3열 + 첫 텍스트가 로마숫자(Ⅰ~Ⅷ) → sec_header 테이블 적용
- 그 외 → data_table (첫 행 header, 나머지 body)
```

**문단 타입 판별 로직**:
```
- 빈 텍스트 → spacer
- 텍스트에 "|" 포함 + "서면보고/기안/보고" 포함 → meta
- "□" 시작 → h2
- "⇒" 시작 → conclusion
- "※" 시작 → note
- "붙임" 시작 → attach
- "○" 시작 → body
- "- " 시작 → body_sub
- "가.나.다.라." 시작 → l3_heading
```

### STEP 4: ZIP 조립
```python
import zipfile, base64, io

buf = io.BytesIO()
with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
    for filename, b64_data in template.items():
        raw = base64.b64decode(b64_data)
        if filename == "mimetype":
            zf.writestr(filename, raw, compress_type=zipfile.ZIP_STORED)
        elif filename == "Contents/section0.xml":
            zf.writestr(filename, new_section.encode('utf-8'))
        else:
            zf.writestr(filename, raw)
```

**ZIP 저장 순서** (엄격히 준수):
1. mimetype (ZIP_STORED, 압축 없음)
2. META-INF/container.xml
3. META-INF/container.rdf
4. META-INF/manifest.xml
5. Contents/content.hpf
6. Contents/header.xml
7. Contents/section0.xml
8. Preview/PrvImage.png
9. Preview/PrvText.txt
10. settings.xml
11. version.xml

## 4. 번호/불릿 체계

```
Level 1 (대제목): Ⅰ, Ⅱ, Ⅲ, Ⅳ, Ⅴ, Ⅵ, Ⅶ, Ⅷ → 1×3 표 [번호 셀 | 간격 | 제목]
Level 2 (중제목): □ (BULLET_H2)
Level 3 (소제목): 가, 나, 다, 라, 마, 바, 사, 아 → "가. 제목"
본문 1단계: ○ (BULLET_L1)
본문 2단계: - (BULLET_L2)
주석: ※
결론: ⇒
```

**중요**: heading/paragraphs 입력값에서 번호/불릿 접두사 제거(strip) 후 자동 추가. 사용자가 "□ 추진배경"을 입력해도 "추진배경"만 추출하여 시스템이 □를 자동 추가함.

### 본문 prefix 공백 (leading_spaces) 적용 규칙

마커 앞 공백 칸수는 paraPr의 들여쓰기(`margin.left`)와 별개로, 본문 텍스트 자체에 공백 문자를 부여하여 표현함. 칸수의 출처는 다음 우선순위로 결정함.

1. `doc["style"]["role_styles"][<role>]["leading_spaces"]` (스타일러 `--style-json`에서 전달된 값)
2. `REFERENCE_DECISION_STYLE[<role>]["leading_spaces"]` (`--style-preset reference_decision`일 때의 기본값)
3. `0` (정의되지 않은 역할)

`generate_hwpx.py`의 `_role_leading_spaces(doc, role)` / `_role_prefix(doc, role)` 헬퍼가 이를 일관되게 처리하며, `_render_paragraphs`, h2, l3_heading, section_heading, note, conclusion 출력 시 `f"{prefix}{bullet} {text}"` 형태로 prefix를 그대로 부여함.

참고 의결서 기본값 예시:

| role | 마커 | leading_spaces |
|---|---|---:|
| `section_heading` | `Ⅰ.` | 2 |
| `h2` | `□` | 0 |
| `body` | `○` | 1 |
| `body_sub` | `-` | 3 |
| `note` | `※` | 4 |
| `attach` | `붙임` | 0 |

`paragraphs`는 기존 문자열 배열과 함께 다음 객체 형식을 허용함. `subparagraphs`는 본문 2단계 `-`로 렌더링함.

```json
{
  "style": {
    "section_heading_table": {
      "cell_widths": [2800, 900, 38820]
    }
  },
  "paragraphs": [
    {
      "text": "본문 1단계 내용",
      "subparagraphs": ["본문 2단계 세부 내용"]
    }
  ],
  "notes": ["주석 내용"]
}
```

샘플 HWPX를 스타일러로 분석한 경우 `_style.md`의 `컨버터 전달용 스타일 JSON` 블록을 doc 객체에 병합함. 특히 `style.section_heading_table.cell_widths`는 Level 1 대제목 1×3 표의 `[번호 셀, 간격 셀, 제목 셀]` 가로 길이로 그대로 사용함.

## 5. 문서 유형별 구조

### 서면보고
```
메타 줄: "서면보고 | 2026. 05. 21.(목) | 부서명 작성자"
[제목 표: 1×1]
Ⅰ. 대제목 [1×3 표: 번호 | 간격 | 제목]
  □ 중제목
    ○ 본문
    가. 소제목
      ○ 본문
        - 세부내용
  ※ 주석
  ⇒ 결론
  [데이터 표]
붙임1 첨부파일명
[담당자 표: 3열]
```

### 국민권익위원회 의결서
```
의     결
국 민 권 익 위 원 회
의   결
의안번호  제0000 - 00호
의 안 명  ｢제도개선 안건명｣
대상기관  대상기관명
의 결 일  0000. 00. 00.

주   문
｢제도개선 안건명｣을 별지와 같이 ｢부패방지 및 국민권익위원회의 설치와 운영에 관한 법률｣ 제47조 규정에 따라 대상기관의 장에게 권고한다.

이   유
별지와 같다.

이에 주문과 같이 의결한다.
0000년 00월 00일
위원장/위원 명단

별 지
제도개선 안건명
목  차
Ⅰ. 추진개요
Ⅱ. 제도 현황
Ⅲ. 현황 및 문제점
Ⅳ. 개선방안
Ⅴ. 조치사항
```

`doc_type`이 `"의결서"`이면 `decision` 객체를 먼저 렌더링하고, 이후 `sections`를 별지 본문으로 렌더링함. `decision`의 의안번호, 대상기관, 주문, 이유를 일반 본문 문단에 중복 삽입하지 않음.

국민권익위 의결서의 깊은 본문은 `Ⅲ` → 문제 묶음 → 세부쟁점 → `현황/문제점`처럼 4단계 이상이 될 수 있음. 컨버터는 3단계를 초과하는 `subsections`를 오류로 처리하지 않고 `□` 제목 블록과 `○/-/※` 본문으로 풀어 렌더링함.

기준 우수보고서 기반 테스트에서는 변환 후 문단 수, `○`, `-`, `※`, 표 수, 핵심 출처 표지의 포함 여부를 비교 리포트로 남김.

### 완성 별지 HWPX 병합

최상위 JSON에 `appendices[]`가 있고 항목이 다음 형식이면, 해당 별지는 JSON으로 재작성하지 않고 본문 HWPX 생성 후 병합기로 처리함.

```json
{
  "id": "appendix_1",
  "title": "국민생각함 설문조사 결과",
  "type": "hwpx",
  "path": "00_sources/보고서명/별지1.hwpx",
  "insert_after": "Ⅴ. 조치사항",
  "merge_mode": "normalize_to_body_style",
  "include_in_toc": true
}
```

처리 원칙:

- `merge_mode`는 `"normalize_to_body_style"`을 기본으로 함. 별지 원형 서식 보존이 더 중요하고 본문과 스타일 체계가 같을 때만 `"preserve_original"`을 사용함.
- `sections[]`에는 별지 원본의 표·서식·신청서 양식을 중복 재작성하지 않음.
- `generate_hwpx.py`는 본문 HWPX만 생성함.
- `merge_hwpx_appendices.py`가 본문 HWPX와 별지 HWPX를 ZIP/XML 수준에서 병합함.
- `normalize_to_body_style` 병합기는 별지의 `secPr`를 본문 문서의 페이지 설정으로 교체하고, `charPrIDRef`, `paraPrIDRef`, `borderFillIDRef`를 본문 문서의 안전한 기본 스타일로 정규화함.
- 병합기는 `Contents/section*.xml`, `BinData/*`, 이미지/도형 리소스, 문단·표·컨트롤 ID 충돌을 처리해야 함.
- 병합기는 `insert_after` 앵커를 본문 `section0.xml`에서 찾아 해당 위치에 직접 삽입함. 대제목 앵커는 목차의 같은 문구가 아니라 실제 본문 쪽 마지막 일치 항목을 우선하고, 다음 대제목 직전에 별지를 삽입함.
- 병합기가 앵커를 찾지 못하면 문서 끝 삽입으로 제한하고 `appendix_merge_report`에 경고를 남김.
- 병합 실패 시 본문 HWPX만 최종물로 제출하지 않음.

### 보도자료
```
[보도자료 헤더 표: 2×2]
  - 보도자료 | (빈칸)
  - 보도시점 | (온라인) ... (지면) ...

대제목 (함초롬돋움, 2600)
부제목

- 리드문 (첫 줄)
- 리드문 (이어지는 줄)

【관련 국정과제】 정책명

□ 소제목
  ○ 중제목
    - 본문

[담당자 표]
붙임1 첨부파일명
```

## 6. 폰트 단위

- 폰트 크기: pt × 100 (10pt → 1000, 12pt → 1200, 14pt → 1400)
- 문서 너비: 42520 HWPUNIT
- 표 행 높이: 3600 HWPUNIT
- 제목 표 행 높이: 2466 HWPUNIT
- 들여쓰기 단위: HWPUNIT (2800 ≈ 1글자 들여쓰기)

## 7. 네임스페이스 (반드시 등록)

```python
HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"
HS = "http://www.hancom.co.kr/hwpml/2011/section"
HH = "http://www.hancom.co.kr/hwpml/2011/head"
HC = "http://www.hancom.co.kr/hwpml/2011/core"

# ElementTree에 등록 (serialize 시 접두사 유지)
for prefix, uri in [("hp", HP), ("hs", HS), ("hh", HH), ("hc", HC)]:
    ET.register_namespace(prefix, uri)
```

JavaScript에서는 DOMParser 사용 시 xmlns 속성으로 직접 지정.

## 8. Zero-Dependency Python 구현 포인트

```python
# 표준라이브러리만으로 구현 가능:
import zipfile      # ZIP 생성
import base64       # 템플릿 디코딩
import xml.etree.ElementTree as ET  # XML 조작
import io           # 메모리 버퍼
import os, re, sys, random
from datetime import datetime
```

**절대 사용 금지**: `python-hwpx`, `olefile`, `lxml` 등 외부 의존성. 표준 라이브러리만으로 동작해야 Timely, Claude Code, 로컬 등 모든 환경에서 실행 가능.

## 9. 자주 발생하는 오류와 해결

| 오류 | 원인 | 해결 |
|------|------|------|
| "손상된 파일" | mimetype이 ZIP_STORED 아님 | `compress_type=zipfile.ZIP_STORED` |
| "파일을 열 수 없음" | ZIP 항목 순서 문제 | mimetype을 첫 파일로 |
| "글꼴을 찾을 수 없음" | header.xml에 폰트 미등록 | REQUIRED_FONTS 3개 등록 확인 |
| 표 스타일 미적용 | borderFillIDRef 참조 오류 | patchHeader에서 bfMap 매핑 확인 |
| 문단 스타일 미적용 | paraPrIDRef가 0으로 고정 | patchSection에서 ppKey 매핑 확인 |
| 한글 깨짐 | UTF-8 인코딩 누락 | `.encode('utf-8')` 명시 |
| 셀 병합 의심 | colSpan/rowSpan이 1이 아님 | 반드시 "1"로 설정 |

## 10. 템플릿 준비 방법

실제 한글(hwp)에서 빈 문서를 hwpx로 저장 후:
1. ZIP으로 압축 풀기
2. section0.xml의 내용만 제거(placeholder 유지)
3. 각 파일을 base64 인코딩
4. 템플릿 딕셔너리로 코드에 내장

이렇게 하면 한글 버전/환경 차이에 관계없이 **항상 유효한 header.xml, content.hpf 등**을 보유할 수 있어 "손상된 파일" 오류가 근본적으로 방지됨.

## 11. 실행 예시

**Python CLI**:
```bash
python generate_hwpx.py -j my_data.json -o report.hwpx
python generate_hwpx.py -t press -j press_data.json -o press.hwpx
```

**Python 코드**:
```python
from generate_hwpx import create_gov_hwpx
create_gov_hwpx(doc)  # dict → .hwpx 파일
```

**Node.js**:
```javascript
const { createGovHwpx, today } = require('./generate_hwpx_node');
await createGovHwpx(doc, '보고서.hwpx');
```

## 12. 필수 체크리스트

생성 전 반드시 확인:
- [ ] mimetype이 ZIP_STORED + 첫 번째 파일인가?
- [ ] 3개 폰트(맑은고딕, HY헤드라인M, 휴먼명조)가 header.xml에 등록되었는가?
- [ ] charPr/paraPr ID 참조가 정확한가?
- [ ] borderFill ID 참조가 정확한가?
- [ ] section0.xml 첫 단락에 secPr이 유지되었는가?
- [ ] 모든 셀의 colSpan/rowSpan이 1인가?
- [ ] 한글 전용 폰트가 아닌 시스템 공용 폰트를 사용했는가?
- [ ] UTF-8 인코딩이 일관적인가?
