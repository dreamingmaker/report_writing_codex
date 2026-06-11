# 공문서 스타일 패턴 인식 Skill

> **이 파일은 정책 v18+에 맞춰 갱신됨 (마지막 갱신: 2026-05-26)**
>
> **(v18+) 우선순위 정책**: 본 파일에 정의된 charPr/paraPr/borderFill/색상 매핑은
> **스타일러 산출 `*_style.json` 이 없을 때만 fallback 으로 적용**됨.
> 사용자가 제공한 HWPX(양식 또는 초안 또는 양쪽 모두) 가 있어 스타일러가 가동된 경우,
> 컨버터는 `*_style.json` 을 **권위 소스**로 사용하고 본 파일은 보조 참조로만 활용함.
>
> **컨버터 호출 우선순위 (SHARED-027 SoR 갱신)**:
>
> ```
> 1순위: doc["style"]["role_styles"][<role>]  ← 스타일러 *_style.json (가장 권위 있음)
> 2순위: REFERENCE_DECISION_STYLE[<role>]     ← preset 무관 모두 머지 (코드 _style_map)
> 3순위: 본 파일 §3 / §9 매핑 표               ← skill 명세 (호출부 fallback_pp/fallback_cp)
> 4순위: doc["style_strict_mode"]==True → ValueError (blocking error)
>        그 외는 ("0", "0") 반환 + warning
> ```
>
> **SHARED-027 변경 사항**: 종전(v17 이전) `REFERENCE_DECISION_STYLE`은 `preset=="reference_decision"`
> 일 때만 머지되었으나, v18+ 부터는 preset 조건 제거. preset 미지정 변환 경로에서도 2순위 fallback
> 으로 자동 적용된다. `style_strict_mode=True` 옵션을 doc에 지정하면 미정의 role 차단(blocking).
>
> **호출부 fallback_pp/fallback_cp 규약**: skill 명세값(`note`=`pp80/cp146`, `body`=`pp135/cp6` 등)
> 을 호출부에서 명시. `_role_style(doc, "note")` 호출 시 자동으로 skill 기본값 적용(SHARED-026).
>
> v17 이전에는 본 파일의 매핑이 1순위였으나, ※ 폰트 결함(charPr 17 하드코딩 → 15pt 가
> 본문 14pt 보다 큼) 재발 방지를 위해 v18+ 부터는 양식 분석 결과(`*_style.json`)가 우선임.
>
> 본 파일은 사용자 HWPX 가 전혀 없는 신규 작성 또는 디폴트 양식 보고서에서만 1순위로 사용.

## 1. 공문서 종류별 패턴

### 서면보고 (Written Report)
```패턴
메타정보: "서면보고 | 2026. 05. 21.(목) | 부서명 작성자"
  └─ 형식: "{문서종류} | {날짜} | {부서} {작성자}"
  └─ 구분자: " | " (파이프 양쪽 공백)
  └─ 날짜: "YYYY. MM. DD.(요일)" (요일: 월화수목금토일)

제목: 1×1 표, 중앙 정렬, 연하늘 배경(#DFEAF5), 하단+우측 굵은 테두리
  └─ 폰트: HY헤드라인M, 20pt, 검정
  └─ 글자 스타일: charPr title (id=1)
  └─ 문단 스타일: paraPr title (CENTER)

대제목 (Level 1): 1×3 표 [번호 | 간격 | 제목]
  └─ 번호 셀: 남색 배경(#003366) + 흰색 글자(맑은고딕, Bold, 15pt)
  └─ 간격 셀: 투명, 566 HWPUNIT
  └─ 제목 셀: 하단 남색 밑줄(#315F97, 0.5mm), HY헤드라인M 16pt
  └─ 번호 체계: Ⅰ, Ⅱ, Ⅲ, Ⅳ, Ⅴ, Ⅵ, Ⅶ, Ⅷ (로마 숫자 대문자)
  └─ 줄 간격: 160%

중제목 (Level 2): "□ 제목" 문단
  └─ 폰트: HY헤드라인M, 16pt
  └─ 들여쓰기: 1400 HWPUNIT
  └─ 이전 단락 간격: 2400 HWPUNIT
  └─ 줄 간격: 160%

소제목 (Level 3): "가. 제목" 문단
  └─ 폰트: HY헤드라인M, 16pt
  └─ 들여쓰기: 2800 HWPUNIT
  └─ 이전 단락 간격: 1400 HWPUNIT
  └─ 번호 체계: 가, 나, 다, 라, 마, 바, 사, 아

본문 (Level 1): "○ 내용" 문단
  └─ 폰트: 휴먼명조, 15pt
  └─ 들여쓰기: 2800 HWPUNIT
  └─ 줄 간격: 160%
  └─ 불릿: ○

본문 (Level 2): "- 내용" 문단
  └─ 폰트: 휴먼명조, 15pt
  └─ 들여쓰기: 4200 HWPUNIT
  └─ 불릿: -

주석: "※ 내용"
  └─ 폰트: 맑은고딕, 12pt
  └─ 들여쓰기: 2800 HWPUNIT
  └─ 줄 간격: 150%

결론: "⇒ 내용"
  └─ 폰트: 휴먼명조, 15pt
  └─ 들여쓰기: 2800 HWPUNIT

담당자 표: 3열 (담당 부서 | 담당자 | 연락처)
  └─ 헤더 행: Bold, 맑은고딕 12pt
  └─ 본문 행: 맑은고딕 12pt
  └─ 정렬: CENTER
```

### 보도자료 (Press Release)
```패턴
헤더 표: 2×2
  ┌────────────┬──────────────────────────────┐
  │ 보도자료   │                              │
  ├────────────┼──────────────────────────────┤
  │ 보도시점   │ (온라인) 2026.05.21 12:00 이후│
  │            │ (지면) 2026.05.22 조간부터    │
  └────────────┴──────────────────────────────┘

대제목: 별도 문단, 함초롬돋움 26pt
  └─ 굵게, 매우 큰 폰트

부제목: 대제목 다음 문단, 동일 스타일 체계
  └─ 대제목보다 작은 폰트

리드문: "- 리드문" 형식
  └─ 첫 줄: lead_first 스타일 (pp=40)
  └─ 이어지는 줄: lead_rest 스타일 (pp=41)

국정과제: "【관련 국정과제】 정책명"
  └─ 별도 스타일 (pp=42, cp=53)

본문: □ 소제목 → ○ 중제목 → - 본문
  └─ 서면보고와 동일한 계층 구조
  └─ 차이점: 보도자료는 더 다양한 charPr/paraPr ID 사용

담당자 표: 서면보고와 동일 구조
```

## 2. 표준 번호체계 (계층 인식)

공문서 표준 번호 체계 (행안부 가이드라인):

```
Level 1: Ⅰ. Ⅱ. Ⅲ. Ⅳ. Ⅴ. Ⅵ. Ⅶ. Ⅷ.
    └─ 인식 패턴: 로마숫자 대문자 + 마침표
    └─ 서면보고에서는 1×3 표로 렌더링
    └─ 넘어가면 Ⅸ, Ⅹ 등도 가능하나 8개까지 정의

Level 2: 1. 2. 3. 4. ...
    └─ 인식 패턴: 아라비아 숫자 + 마침표
    └─ 현재 코드에서는 □ (BULLET_H2)로 대체 사용
    └─ 가이드라인은 "1."을 권장하나 템플릿은 "□" 사용

Level 3: 가. 나. 다. 라. 마. 바. 사. 아.
    └─ 인식 패턴: 한글 자음 + 마침표
    └─ 8개까지 정의, 넘어가면 마지막 요소 유지

Level 4: 1) 2) 3) ...
    └─ 인식 패턴: 숫자 + 닫는 괄호
    └─ 현재 시스템에서는 지원하나 미구현

Level 5: 가) 나) 다) ...
Level 6: (1) (2) (3) ...
Level 7: (가) (나) (다) ...
Level 8: ① ② ③ ...
Level 9: ㉮ ㉯ ㉰ ...
```

**패턴 인식 규칙**:
- 번호 뒤에는 항상 마침표(.) 또는 괄호())가 옴
- 번호와 제목 사이에 공백 1칸
- Level 1 → Level 4로만 진행 (Level 2 생략 가능)
- Level 1에서 바로 Level 3으로 갈 수 없음 (단계 준수)

## 3. 폰트 사용 패턴

> **SHARED-025 SoR (2026-05-27)**: 본 표가 skill 측 SoR. 코드 fallback과 불일치 시
> 본 표를 권위로 사용하되, 양식별 `*_style.json` 이 있으면 그것이 우선(우선순위 §0 참조).
> 컨버터의 `DEFAULT_TABLE_DECORATION` body_cp 주석은 fallback ID(=11pt)이며,
> 실제 12pt 적용 책임은 스타일러가 양식 분석 시 12pt charPr ID 매핑으로 처리한다.

| 문서 요소 | 폰트 | 크기 | 굵기 | 색상 |
|-----------|------|------|------|------|
| 메타 정보 | 휴먼명조 | 13pt | 보통 | 검정 |
| 문서 제목 | HY헤드라인M | 20pt | 보통 | 검정 |
| 대제목 번호 | 맑은고딕 | 15pt | Bold | 흰색 |
| 대제목 텍스트 | HY헤드라인M | 16pt | 보통 | 검정 |
| 중제목(□) | HY헤드라인M | 16pt | 보통 | 검정 |
| 소제목(가.) | HY헤드라인M | 16pt | 보통 | 검정 |
| 본문 | 휴먼명조 | 15pt | 보통 | 검정 |
| 주석(※) | 맑은고딕 | 12pt | 보통 | 검정 |
| 결론(⇒) | 휴먼명조 | 15pt | 보통 | 검정 |
| 표 헤더 | 맑은고딕 | 12pt | Bold | 검정 |
| 표 본문 | 맑은고딕 | 12pt | 보통 | 검정 |
| 붙임 | HY헤드라인M | 16pt | 보통 | 검정 |

**코드 fallback ↔ SoR 매핑 (SHARED-025)**:

| skill SoR | 코드 fallback (DEFAULT_TABLE_DECORATION) | 비고 |
|---|---|---|
| 표 헤더 12pt | `header_cp` SoR=15(SHARED-028) → skill 일치 | charPr ID 15(맑은고딕 12pt) |
| 표 본문 12pt | `body_cp="75"` (11pt 맑은고딕) | SoR=12pt, 양식 미보유 시 11pt로 폴백 |
| 주석(※) 12pt | `note` role charPr → style.json 우선 | 양식 미보유 시 dynamic_role_patches 주입 |

**폰트 패턴 인식 키**:
- `HY헤드라인M` = 제목/헤딩 전용 (GOTHIC, weight=6, proportion=0)
- `맑은고딕` = UI/표/주석/메타 전용 (GOTHIC, weight=6, proportion=4)
- `휴먼명조` = 본문/서술 전용 (MYUNGJO, weight=6, proportion=0)
- `함초롬돋움` = 보도자료 대제목 전용

## 4. 레이아웃 패턴

### 페이지 설정
```
용지: A4 (59528 × 84186 HWPUNIT)
여백: 위=5668, 아래=4252, 좌=8504, 우=8504
머리글/바닥글: 4252
제본 방향: LEFT_ONLY
```

### 문단 여백/들여쓰기 패턴
| 요소 | 왼쪽여백 | 들여쓰기 | 줄간격 | 문단앞 | 문단뒤 |
|------|---------|---------|--------|-------|-------|
| 메타 | 0 | 0 | 130% | 0 | 700 |
| 제목 | 0 | 0 | 130% | 0 | 2000 |
| 중제목 | 1400 | 0 | 160% | 2400 | 400 |
| 본문 | 2800 | 0 | 160% | 400 | 0 |
| 세부본문 | 4200 | 0 | 160% | 200 | 0 |
| 주석 | 2800 | 0 | 150% | 1000 | 0 |
| 결론 | 2800 | 0 | 160% | 1200 | 0 |

### 표 레이아웃 패턴
```
제목 표: 1행 1열, 너비=42520, 높이=2466
  └─ borderFill: title_box (연하늘 배경 + 하단/우측 굵은선)

대제목 표: 1행 3열, 너비=42520, 높이=2466
  └─ 셀0(번호): 너비=2573, borderFill=sec_num_box (남색 배경)
  └─ 셀1(간격): 너비=566, borderFill=sec_gap (투명)
  └─ 셀2(제목): 나머지, borderFill=sec_title_box (하단 밑줄)

데이터 표: N행 M열, 행높이=3600
  └─ 첫 행: borderFill=tbl_hdr (상하 굵은선, Bold)
  └─ 나머지: borderFill=tbl_body (가는선)
  └─ 테두리 없음 표: borderFill=sec_hdr_tbl (NONE)

담당자 표: (1+N)행 3열
  └─ 헤더: "담당 부서" | "담당자" | "연락처"
```

## 5. 색상 패턴

| 색상명 | HEX 코드 | 용도 |
|--------|----------|------|
| 남색 (Navy) | #003366 | 대제목 번호 셀 배경 |
| 남색라인 (Navy Line) | #315F97 | 대제목 하단 밑줄 |
| 연하늘 (Title BG) | #DFEAF5 | 문서 제목 표 배경 |
| 검정 | #000000 | 모든 텍스트 기본색 |
| 흰색 | #FFFFFF | 남색 배경 위 텍스트 |

## 6. 테두리 패턴

| 스타일 | 좌 | 우 | 상 | 하 |
|--------|----|-----|----|-----|
| title_box | SOLID 0.12mm | SOLID 0.5mm | SOLID 0.12mm | SOLID 0.5mm |
| sec_num_box | SOLID 0.1mm 남색 | SOLID 0.1mm 남색 | SOLID 0.1mm 남색 | SOLID 0.1mm 남색 |
| sec_gap | NONE | NONE | NONE | NONE |
| sec_title_box | NONE | NONE | NONE | SOLID 0.5mm 남색라인 |
| sec_hdr_tbl | NONE | NONE | NONE | NONE |
| tbl_hdr | SOLID 0.12mm | SOLID 0.12mm | SOLID 0.4mm | SOLID 0.4mm |
| tbl_body | SOLID 0.12mm | SOLID 0.12mm | SOLID 0.12mm | SOLID 0.12mm |

## 7. AI 친화 행정문서 가이드라인 (5대 원칙)

행정안전부(2026.3.24) 발표 기준:

### 원칙 1: 주어·서술어 명확히
```
금지(개조식): "AI 시대 문서 체계 혁신 필요"
권장(서술식): "정부는 AI 시대에 맞는 문서 체계를 혁신할 필요가 있음."

인식 패턴:
  - 개조식: 명사 종결, 동사 원형, 생략 많음
  - 서술식: "~함", "~임", "~예정임", "~있음" 으로 종결
  - 문장 시작에 주어 존재
```

### 원칙 2: 표준 번호체계 준수
```
인식 패턴: Ⅰ. → 1. → 가. → 1) → 가) → (1) → (가) → ① → ㉮
단계 건너뛰기 금지, 역순 금지
```

### 원칙 3: 셀 병합 금지
```
인식 패턴: colSpan="1" rowSpan="1" (병합 없음)
금지 패턴: colSpan>1 또는 rowSpan>1
```

### 원칙 4: 불필요한 서식 제거
```
인식 패턴: 제목 박스/음영/배경색 최소화
불릿 기호(□○-)는 번호체계의 일부로만 사용, 단독 구분자로 사용 금지
```

### 원칙 5: AI 인식 수준별 정보 구조
```
일반 문자  → 정확하게 인식
단순 표   → 명확하게 인식
특수기호  → 인식 오류 발생 (□○- 로 문단 구분 금지)
셀 병합   → 복잡할수록 오류 증가
표 중첩   → 오류 다수 발생
```

## 8. 문서 구조 패턴 인식 (정규식)

```python
import re

def recognize_doc_type(text):
    """문서 종류 인식"""
    if '보도자료' in text: return '보도자료'
    if '서면보고' in text: return '서면보고'
    if re.search(r'기안|보고|검토|계획', text): return '서면보고'
    return '일반'

def recognize_heading_level(text):
    """제목 레벨 인식"""
    if re.match(r'^[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ][.\s]', text): return 1
    if re.match(r'^[1-9][.\s)]', text): return 2
    if re.match(r'^[가나다라마바사아자차카타파하][.\s)]', text): return 3
    if re.match(r'^[1-9][)]', text): return 4
    if text.startswith('□'): return 2  # BULLET_H2
    return 0

def recognize_para_type(text):
    """문단 타입 인식"""
    if text.startswith('○'): return 'bullet_l1'
    if text.startswith('- '): return 'bullet_l2'
    if text.startswith('※'): return 'note'
    if text.startswith('⇒'): return 'conclusion'
    if text.startswith('붙임'): return 'attachment'
    if '|' in text and any(k in text for k in ['서면보고', '기안', '보도자료']):
        return 'meta'
    if not text.strip(): return 'spacer'
    return 'body_normal'

def extract_dept_author(text):
    """메타정보에서 부서/작성자 추출"""
    parts = text.split('|')
    if len(parts) >= 3:
        last = parts[-1].strip()
        # "부서명 작성자" 패턴
        m = re.match(r'(.+?)\s+([^\s]+)$', last)
        if m: return m.group(1), m.group(2)
    return '', ''
```

## 9. 문서 템플릿별 스타일 매핑 패턴

### 서면보고 템플릿 (hwpx_template)
```
charPr ID 매핑:
  0: (기본)    7~: meta(7), title(8), sec_num(9), sec_title(10),
                  h2(11), body(12), body_bold(13), note(14),
                  tbl_hdr(15), tbl_body(16), conclusion(17)

paraPr ID 매핑:
  0: (기본)    1: meta, 2: title, 3: sec_num, 4: sec_title,
                  5: h2, 6: body, 7: body_sub, 8: note,
                  9: tbl, 10: conclusion, 11: spacer,
                  12: l3_heading, 13: attach

borderFill ID 매핑:
  0~2: (템플릿 기본)    4: title_box, 5: sec_num_box, 6: sec_gap,
                        7: sec_title_box, 8: sec_hdr_tbl,
                        9: tbl_hdr, 10: tbl_body
```

### 보도자료 템플릿 (press_template)
```
보도자료는 서면보고와 완전히 다른 charPr/paraPr ID 체계 사용
  - charPr: 42~66 범위
  - paraPr: 37~60 범위
  - 서면보고 템플릿과 호환되지 않으므로 별도 템플릿 필수
```

### 한컴 메모 (memo_body) — SHARED-057 / P-029 SoR

`<hp:fieldBegin type="MEMO">` 내부 subList paragraph 스타일. 컨버터 `_inject_hp_memo_to_paragraph()`가 사용.

| 슬롯 | fallback (양식 미정의 시) | 양식 override 키 (`style.json`) |
|---|---|---|
| `paraPrIDRef` | `"4"` (한컴 메모 본문 paraPr 기본) | `role_styles["memo_body"].parapr_id` |
| `charPrIDRef` | `"4"` (한컴 메모 본문 charPr 기본) | `role_styles["memo_body"].charpr_id` |
| `styleIDRef` | `"13"` (한컴 호환 메모 paragraph style 이름 슬롯) | `role_styles["memo_body"].style_id` |

> **주의**: paraPr/charPr ID `"4"`와 styleIDRef `"13"`은 **다른 슬롯**(전자는 paragraph property index, 후자는 style 이름 reference). 둘 다 별도로 양식 override 가능. style.json `role_styles["memo_body"]`에 누락된 키는 위 fallback이 자동 적용된다.

## 10. 패턴 인식 활용 예시

### 기존 문서 분석 → 스타일 추출

```python
# 기존 HWPX 파일에서 스타일 패턴 추출
import zipfile, xml.etree.ElementTree as ET

def extract_styles(hwpx_path):
    with zipfile.ZipFile(hwpx_path) as zf:
        # header.xml에서 charPr 목록 추출
        header = ET.fromstring(zf.read('Contents/header.xml'))
        char_prs = header.findall('.//{http://www.hancom.co.kr/hwpml/2011/head}charPr')
        styles = []
        for cp in char_prs:
            style = {
                'id': cp.get('id'),
                'height': cp.get('height'),
                'textColor': cp.get('textColor'),
                'fontRef': {}
            }
            fr = cp.find('.//{http://www.hancom.co.kr/hwpml/2011/head}fontRef')
            if fr is not None:
                style['fontRef'] = {k: v for k, v in fr.attrib.items()}
            styles.append(style)
        return styles
```

### 문서 내용 → JSON 구조 변환

```python
def parse_section_to_json(section_xml):
    """section0.xml → 파이썬 dict (create_gov_hwpx 입력 형식)"""
    root = ET.fromstring(section_xml)
    doc = {'sections': [], 'contacts': []}
    ns = {'hp': 'http://www.hancom.co.kr/hwpml/2011/paragraph'}
    
    current_section = None
    current_sub = None
    
    for p in root.findall('.//hp:p', ns):
        text = ''.join(p.itertext()).strip()
        if not text:
            continue
            
        level = recognize_heading_level(text)
        para_type = recognize_para_type(text)
        clean = re.sub(r'^[○□⇒※\-]\s*', '', text)
        clean = re.sub(r'^[ⅠⅡⅢⅣⅤⅥⅦⅧ][.\s]*', '', clean)
        clean = re.sub(r'^[가-하][.\s]*', '', clean)
        
        if level == 1:
            current_section = {'heading': clean, 'paragraphs': [], 'subsections': []}
            doc['sections'].append(current_section)
            current_sub = None
        # ... (이하 생략)
    
    return doc
```

## 11. 문서 스타일 일관성 검증 규칙

```
[검증] 제목 레벨이 Ⅰ→□→가 순서를 따르는가?
[검증] 동일 레벨에 혼합된 번호 체계가 없는가? (예: Ⅰ다음 □)
[검증] 모든 문장에 주어가 있는가?
[검증] 문장 종결이 ~함/~임/~예정임/~있음 으로 통일되었는가?
[검증] 표의 첫 행이 헤더 역할을 하는가?
[검증] 셀 병합(colSpan/rowSpan > 1)이 없는가?
[검증] 폰트가 일관되게 사용되었는가? (제목=HY헤드라인M, 본문=휴먼명조)
[검증] 들여쓰기가 일정한 간격(1400, 2800, 4200) 단위인가?
[검증] 테두리 스타일이 섞여 있지 않은가?
```

## 12. 문서 유형 자동 분류

```python
def classify_document(section_xml, header_xml=None):
    """HWPX 내용으로 문서 유형 자동 분류"""
    features = {
        'has_press_header': False,    # 보도자료 헤더 표
        'has_lead_lines': False,      # 리드문
        'has_policy_ref': False,      # 국정과제
        'has_report_meta': False,     # 서면보고 메타
        'has_sec_tables': False,      # 1×3 대제목 표
    }
    
    ns = {'hp': 'http://www.hancom.co.kr/hwpml/2011/paragraph'}
    root = ET.fromstring(section_xml)
    
    # 첫 번째 표 분석
    first_tbl = root.find('.//hp:tbl', ns)
    if first_tbl is not None:
        texts = [t.text for t in root.findall('.//hp:t', ns)]
        combined = ' '.join(filter(None, texts[:20]))
        if '보도자료' in combined and '보도시점' in combined:
            features['has_press_header'] = True
        if '【관련 국정과제】' in combined:
            features['has_policy_ref'] = True
    
    # 문단 분석
    texts = [''.join(p.itertext()) for p in root.findall('.//hp:p', ns)]
    for t in texts:
        if '서면보고' in t and '|' in t:
            features['has_report_meta'] = True
        if t.startswith('- ') and '리드' in t:
            features['has_lead_lines'] = True
    
    # 판별
    if features['has_press_header']: return '보도자료'
    if features['has_report_meta']: return '서면보고'
    if features['has_lead_lines']: return '보도자료'
    return '일반문서'
```

## 13. 패턴 인식 요약 테이블

| 패턴 | 서면보고 | 보도자료 | 비고 |
|------|---------|---------|------|
| 첫 요소 | 메타 줄 | 헤더 표 | |
| 제목 | 1×1 표 | 별도 문단 | |
| 대제목 | 1×3 표 (번호+제목) | □ 헤딩 | |
| 번호 | Ⅰ.Ⅱ.Ⅲ... | □.○ | |
| 본문 폰트 | 휴먼명조 15pt | 맑은고딕 | |
| 결론 | ⇒ | - | 보도자료에 결론 없음 |
| 담당자 | 항상 있음 | 항상 있음 | 동일 형식 |
| 첨부 | "붙임1" | "붙임1" | 동일 |
| charPr 범위 | 7~17 | 42~66 | 호환 불가 |
| paraPr 범위 | 1~13 | 37~60 | 호환 불가 |
| 페이지 당 섹션 | 1개 | 1개 | |
