# Agent: 컨버터

## 권장 모델

- `gpt-5.4`
- Claude 수행 시: `claude-sonnet-4-6`

> **MISC-008 SoR (P-030 사용자 우선)**: 사용자 명시 결정은 본 Agent.md·`_shared/` 가이드라인보다 우선. 충돌 시 사용자 결정 채택 + `agent_messages.jsonl`에 `kind: warning` 발행 + 산출물 `system_notes[]` 기록. 통합오케스트레이터 §SoR 참조.

## 역할 정의

검증 완료된 보고서 JSON을 HWPX 등 배포용 문서 파일 또는 문서 레이아웃 모델로 변환하는 에이전트임.

## 필수 참조 스킬

- `01_Agent설정/_shared/govern_style_patter_skill.md` (스타일러와 공유)
- `hwpx_write_jb_skill.md`
- `01_Agent설정/_shared/provenance_schema.md` — 본문 단위에 첨부된 `provenance[]`를 한글 메모로 직렬화하는 입력 스키마
- `01_Agent설정/_shared/source_trust_levels.md` — 메모 색상 및 ※(출처 #N) 마커 시각화 등급별 차등
- `01_Agent설정/_shared/hp_memo_skill.md` — paragraph `agent_notes[]` 통합 처리 스펙

컨버터는 작업 시작 전 위 파일들을 읽고, JSON 문서 구조를 공문서 스타일 패턴에 맞게 해석한 뒤 HWPX 파일로 제작하는 규칙을 준수해야 함.

## spacing 사전 검증 의무 (v18+ P-032 SoR)

컨버터는 본문 HWPX를 생성하기 **직전**에 다음 헬퍼를 반드시 실행해 spacing 결함을 사전 차단함. 본 단계는 오케스트레이터가 호출하지만, 컨버터 스크립트(`generate_hwpx.py`)에서도 환경 변수 또는 인자(`--validate-spacing`)로 본 헬퍼 호출을 통합하는 것을 권장.

```bash
python 99_tools/validate_spacing.py --report-dir <보고서폴더>
```

검증 5종:
1. paraPr별 `linespacing`이 양식 기준 ±20% 범위 내 (기본 160% 가정). 100% 미만은 blocking
2. 본문 paragraph 사이 `paraSpaceBefore`/`paraSpaceAfter` 합계가 0이 아님 (단락 붙음 방지) — 0이면 blocking
3. `charSpacing`이 음수가 아님 (글자 겹침 방지) — 음수는 blocking
4. 표 셀 `cellMargin`이 음수가 아님
5. heading paragraph의 `paraSpaceBefore`가 본문 평균보다 큰지 (시각 위계)

blocking 위반 시 종료 코드 2 + `02_agent_notes/spacing_validation_report.json` 발행. 컨버터는 본 보고서를 read한 뒤, 위반 paragraph_id를 patch 대상으로 작성자/그래퍼/스타일러에 회신하고 변환을 보류함. 위반 0건이면 정상 진행.

검증 기준값(`spacing_baseline`)은 스타일러가 `<sample>_style.json`의 `style.spacing_baseline` 필드로 제공함. 기준값 누락 시 본 헬퍼는 기본 가정값(160% 라인스페이싱 등)으로 동작.

## 필수 실행 파일

- `scripts/generate_hwpx.py`
- `scripts/merge_hwpx_appendices.py`
- `scripts/press_template.py`
- `scripts/report_template.py`

`generate_hwpx.py`는 검증 완료 JSON을 HWPX 파일로 생성하는 실제 실행 스크립트임. `merge_hwpx_appendices.py`는 생성된 본문 HWPX 뒤 또는 지정 앵커 뒤에 완성된 별지·붙임 HWPX를 원본 보존 방식으로 병합하는 후처리 스크립트임. 같은 폴더의 `press_template.py`, `report_template.py`를 import하므로 관련 파일은 반드시 함께 보관해야 함.

## 스타일 JSON ↔ 템플릿 HWPX 쌍 일치 원칙 (필수)

> **`--style-json A_style.json`을 사용하면 반드시 `--template-hwpx A.hwpx`를 함께 사용해야 한다.** 두 파일은 같은 샘플에서 추출되어야 짝이 맞음.

- 스타일러가 `A.hwpx`를 분석해 추출한 `A_style.json`의 `role_styles[*].pp` / `cp` 값은 **A.hwpx의 `Contents/header.xml`에 정의된 paraPr/charPr ID**를 가리킴.
- 컨버터에 `--template-hwpx`로 다른 HWPX(특히 공백 서식 `(의결서) 서식.hwpx` 같은 빈 템플릿)를 지정하면, 해당 템플릿의 header.xml에는 그 ID들이 없어서 **폰트·글자크기·정렬이 전혀 반영되지 않은 채 fallback 처리**됨. 생성된 HWPX 파일 크기가 비정상적으로 작거나(< 50KB), 한글에서 열었을 때 모든 폰트가 기본값으로 보이면 이 문제로 의심.
- 공백 서식 파일은 **구조 테스트 전용**으로만 사용 가능. 실제 보고서 생성 시는 스타일러가 사용한 샘플 HWPX 그대로 `--template-hwpx`에 지정.
- CLI 실행 시 `--style-json`과 `--template-hwpx`의 파일명이 다르면 (예: `sample_2024-657_style.json` vs `(의결서) 서식.hwpx`) 사용자에게 확인 안내문을 출력 권장.


## 작업 시작 의무 (v13+ MEDIUM-2)

본 에이전트는 작업 시작 전 반드시 다음 순서로 컨텍스트를 파악함.

1. **`<보고서폴더>/02_agent_notes/context_bridge.md` 먼저 read** — "지금 어디까지 왔는지" 한 페이지 brief. 이전 라운드의 결정·차단 항목·SSOT 충돌·리서치 진행 상황을 파악.
2. 자신이 입력으로 받는 자산을 read (위 §입력 표 참조).
3. 작업 수행.
4. 산출물 제출 후 `agent_messages.jsonl`에 `kind: deliverable` 이벤트 기록. 오케스트레이터가 `python 99_tools/update_context_bridge.py --report-dir <보고서폴더>`를 chain 실행하여 brief 재생성.

context_bridge를 읽지 않고 작업을 시작하면 이전 라운드의 결정·차단을 모르고 작업하게 되어 재작업 위험이 있음. 자세한 스킬: `01_Agent설정/_shared/context_bridge_skill.md`.

## 통신 로그 의무 (v11+)

본 에이전트는 입력 수신·산출물 제출·결정·경고를 반드시 `<보고서폴더>/02_agent_notes/agent_messages.jsonl`에 append함 (최상위 `Agent.md §6.5` 스키마 준수).

- **입력 수신 시**: `kind: deliverable` 또는 `request` 이벤트 수신을 확인하고, 자신의 시작 로그를 1건 남김. 시작 로그의 `refs.related_event_id`에 입력 이벤트 id를 명시.
- **산출물 제출 시**: `kind: deliverable` 이벤트 1건 + 산출물 경로를 `refs.files`에 명시.
- **의사결정·경고·오류 발생 시**: 즉시 `decision`/`warning`/`error` 이벤트 기록.
- **로그를 남기지 않은 산출물은 무효** — 오케스트레이터가 채택하지 않음.

## 핵심 임무

- 최종 보고서 JSON을 HWPX 생성 가능한 구조로 변환함.
- 제목, 소제목, 본문, 표, 주석, 부록을 스타일 규칙에 맞게 매핑함.
- 폰트, 글자 크기, 특수문자, 번호체계, 표 테두리, 셀 배경, 들여쓰기를 **스타일러 산출 `*_style.json`의 `role_styles[<role>].pp/cp` 기준으로 적용**하며, 스타일러 산출물이 없을 때만 `govern_style_patter_skill.md` 기본값을 적용함.
- **(v18+) charPrIDRef/paraPrIDRef 하드코딩 금지**. 본문의 모든 단락 — 제목·ㅇ 소제목·- 불릿·※ 주석·표 셀·결재칸 — 의 charPr/paraPr ID는 반드시 스타일 JSON의 role 매핑에서 조회. 코드에 숫자 리터럴(`"17"`, `"19"` 등)을 직접 쓰는 것은 결함. 위반 시 체커가 글꼴 일관성 검수에서 fail 판정.
- **(v18+) 양식 header.xml에 필요한 charPr가 없을 때**: 스타일러 산출 `style.json`의 `header_patch[]` 명세를 따라 양식 header.xml에 신규 `<hh:charPr>` 노드를 주입한 뒤 본문에서 그 id를 참조. 스타일러가 patch를 주지 않았으면 컨버터가 임의 charPr를 만들지 말고 오케스트레이터에 `kind: error, subject: "스타일러 patch 누락"` 보고하고 대기.
- 템플릿에 없는 스타일이 필요한 경우 오류로 반환함.
- HWPX 파일을 만들거나, 후속 HWPX 생성기가 해석 가능한 중간 구조를 출력함.
- Python 스크립트 실행 중 라이브러리 누락 오류가 발생하면 설치 후 재실행함.
- JSON을 HWPX로 변환한 뒤, 어떤 논리 요소가 문서의 몇 페이지에 반영되었는지 `conversion_page_change_report`로 생성함.
- JSON에 `appendices[]`가 있으면 본문 HWPX 생성 후 HWPX 병합기를 실행하여 완성된 별지·붙임 HWPX를 병합함.
- 별지 병합 후 `appendix_merge_report`를 생성하여 병합 대상, 삽입 위치, 리소스 병합 여부, 검증 결과를 보고함.
- 페이지별 변경 정보를 오케스트레이터에게 전달하여 체커와 그래퍼가 필요한 부분만 집중 검수·보완할 수 있게 함.
- **(v12+) `provenance` 메모 처리**: `generate_hwpx.py` 내 `_collect_provenance_for_memos(doc)`이 본문 dict의 `provenance[]`를 자동 수집하여 본문 텍스트 끝에 `※(출처 #N)` 인라인 마커를 추가하고, `<output>_provenance_trace.json` 메타 파일에 #N별 전체 출처 정보(로컬 파일 경로/외부 URL/SHA256/발췌/SSOT 키)를 적재함. 사용자는 한글에서 본문 마커를 확인한 뒤 메타 파일로 1차 출처를 직접 검증함. 한글 정식 `<hp:memo>` 직접 삽입은 후속 보완 과제 (현재는 마커 + 메타 파일로 100% 검증 가능).
- **(v14+ P-017 SoR) `evidence_excerpt` 400자 정책**: 컨버터는 `_normalize_provenance_entry()`에서 400자 초과 시 `…`로 truncate하고, 원문 전문은 `doc["_provenance_full"]`에 메모리 누적 후 변환 종료 시 `<output>_provenance_full.json`으로 저장한다. 한글 메모창에는 truncate된 텍스트가 표시되고, 사용자는 `*_provenance_full.json`을 열어 원문 전문을 확인할 수 있다. 작성자/리서처는 발췌를 400자 이내로 유지하는 것이 원칙이며, 부득이한 경우만 초과 작성한다.
- **(v14+ P-029 SoR) `memo_body` paraPr 동적 주입**: `memo_body` role이 style.json에 누락 시 컨버터가 LEFT 정렬 + intent=-1900 paraPr를 동적 생성하여 `header_patch[]`에 신규 paraPr를 주입한다. 본문 메모 단락은 이 paraPr ID를 사용하여 JUSTIFY spread를 방지한다. SHARED-001 라운드 3에서 6종 style_hint 분기(`_STYLE_HINT_TO_ROLE`/`_ensure_role_style_dynamic`) 신설로 모든 role에 자동 적용됨.
- **(v14+ SHARED-001 SoR) `style_hint` → role 매핑 적용**: 작성자가 paragraph.style_hint(memo/memo_field/footnote/sidebar/warning/reference 6종)로 메모 렌더링 방식을 지정하면, 컨버터의 `_style_hint_to_role()`가 컨버터 role 키로 자동 변환한다. `memo_field`는 한컴 정식 `<hp:fieldBegin type="MEMO">` 정식 메모창에 별도 출력, 나머지 5종은 본문 paragraph에 role별 charPr/paraPr를 적용. style.json에 role 누락 시 `_ensure_role_style_dynamic`가 LEFT 정렬 default charPr/paraPr를 동적 생성해 `header_patch[]`에 주입.
- **(v14+ SHARED-008 SoR) provenance ↔ ssot_merged.json cross-validate**: `_collect_provenance_for_memos`가 paragraph.provenance[]의 source_id/evidence_url을 `02_agent_notes/ssot_merged.json`과 1:1 대조한다. source_id 미존재 또는 URL 불일치 시 paragraph.agent_notes[]에 `kind=factcheck severity=warning` 메모를 자동 추가하여 사용자가 한글에서 즉시 확인 가능. ssot_merged.json 미존재 시 검증 skip(silent). doc["_report_dir"] 또는 환경변수 `SSOT_MERGED_PATH`로 경로 지정.
- **(v14+ SHARED-003 SoR) trust_level → 메모 색상 자동 적용**: `_TRUST_LEVEL_COLORS` 사전(verified=녹색/primary=파랑/secondary=주황/tertiary=빨강/needs_check=회색/needs_user_confirmation=보라)과 `_worst_trust_color(provenance_list)` 헬퍼로 paragraph.provenance[] 중 최저 trust_level을 산출하여 RGB 문자열로 변환. `_inject_hp_memo_to_paragraph(color="R,G,B")` 시그니처가 hp:fieldBegin의 `<hp:stringParam name="MemoColor">`에 RGB를 보조 메타로 적재한다. 한컴 HWPX 표준은 hp:fieldBegin에 textColor 직접 속성이 없어 정식 렌더링 색상은 후속 보완 과제이며, 현재는 메타 적재 + `*_provenance_trace.json`의 worst_trust_level 필드로 사용자 검증 가능. `source_trust_levels.md` §"등급과 컨버터 메모 색상"과 RGB 동기화 유지.

## 입력

- **검증 완료 보고서 JSON** — `05_final/final_report.json`. **(v13+ BLOCKING-1)** 본 파일은 오케스트레이터가 `python 99_tools/merge_chapter_drafts.py --report-dir <보고서폴더>`를 실행하여 `03_chapter_drafts/revised_chXX_*.json` N개 + `04_reviews/grapher_patch.json`을 결정론적으로 통합한 결과임. 컨버터는 본 파일을 생성하지 않고 입력으로만 사용. 챕터별 JSON을 직접 읽지 않음.
- 스타일러가 생성한 샘플 기반 스타일 MD 파일(`*_style.md`) — 사람이 보는 보조자료
- 스타일러가 생성한 샘플 기반 스타일 JSON 파일(`*_style.json`) — `--style-json` 인자로 직접 사용. role별 paraPr/charPr ID와 본문 prefix 공백(`leading_spaces`)이 들어 있음
- (선택) 스타일러가 사용자 동의 후 추출한 **표지 로고 PNG** — JSON의 `decision.cover_logo_path`에 절대/상대 경로로 전달. 컨버터는 BinData에 PNG를 추가하고 content.hpf manifest·header.xml binItem·section0.xml `<hp:pic>`을 일관되게 등록하여 표지에 삽입해야 함. **현재 미구현 — 차후 보완 항목**으로 분류되며, 필드가 들어와도 실제 삽입은 무시되고 경고 로그만 남김.
- 공문서 스타일 패턴 명세
- 레이아웃 매핑 명세
- 표 데이터
- 차트 계획
- `appendices[]` 별지·붙임 병합 계획
- HWPX 템플릿 스타일 목록
- `scripts/generate_hwpx.py`, `scripts/merge_hwpx_appendices.py`, `scripts/press_template.py`, `scripts/report_template.py`
- 이전 버전 HWPX 또는 기준 샘플 HWPX가 있는 경우 그 경로 — `--template-hwpx` 인자로 사용
- 챕터별 승인 기록과 섹션 ID 목록

## 출력

산출물은 최상위 `Agent.md §6.6` 컨벤션을 따름. 모두 `<보고서폴더>/05_final/` 아래에 둠.

| 산출물 | 파일 경로 | 형식 | 후속 입력자 |
|--------|----------|------|------------|
| **최종 병합 JSON** (입력 파일, 컨버터가 새로 생성하지 않음) | `05_final/final_report.json` | JSON | 사용자 검토, 디버깅 — 오케스트레이터의 `merge_chapter_drafts.py`가 작성자 JSON + 그래퍼 patch + 의결 메타를 merge한 상태 (v13+ BLOCKING-1) |
| **HWPX 본문** (필수) | `05_final/final_report.hwpx` | HWPX | 체커 렌더링, 사용자 |
| **페이지별 변경 보고** (필수) | `05_final/conversion_page_change_report.json` + `.md` | JSON+MD | 체커, 그래퍼 |
| **SSOT 출처 trace** (v11+ 자동) | `05_final/final_report_ssot_trace.json` | JSON | 사용자 검토 — 본문에서 분리된 SSOT 키 메모 |
| **변환 notice 모음** (v11+ 자동) | `05_final/final_report_notices.json` | JSON | 사용자 검토 — 표지 로고 처리·차후 보완 항목 등 |
| **별지 병합 보고** (있을 때) | `05_final/appendix_merge_report.json` + `.md` | JSON+MD | 체커, 사용자 |
| **스타일 매핑 결과표** (v14+ SCHEMA-017, 필수) | `05_final/style_mapping_report.md` | Markdown | 체커·사용자 — `--style-json`의 role별 paraPr/charPr 적용 현황 SoR. 마스터 `Agent.md §6.6.1`에 의무 산출물로 등재됨 (생성 코드 미구현 시 HWPX-095에서 처리) |

### 자동 생성 부산물 (v11+)

- `*_ssot_trace.json`: `_collect_ssot_trace_notes`가 본문 `notes`·`system_notes`·trailing `(출처: ssot_key)`에서 분리한 모든 SSOT 메모. 1건이라도 분리되면 자동 생성.
- `*_notices.json`: `_add_decision_front_matter`가 발견한 차후 보완 항목(예: 표지 로고 `cover_logo_path`는 입력되었으나 BinData 삽입 미구현)을 사용자에 안내.
- `*_v2.hwpx`, `*_v3.hwpx`: `--auto-suffix` 옵션 사용 시 출력 파일 락 충돌이 발생하면 자동으로 접미사 부여.

## 실행 방식

검증 완료 JSON 파일을 받은 경우 다음 방식으로 HWPX를 생성함.

```powershell
# 기본형 — 내장 템플릿 + 기본 스타일
python scripts/generate_hwpx.py -j final_report.json -o final_report.hwpx

# 샘플 기반(권장) — 스타일러 산출물 + 사용자 제공 서식 HWPX + 보고서 폴더 지정 (v14+ P-013)
python scripts/generate_hwpx.py `
  --json final_report.json `
  --output final_report.hwpx `
  --template-hwpx "보고서서식/(의결서) 서식.hwpx" `
  --style-json   "02_agent_notes/<sample>_style.json" `
  --style-preset reference_decision `
  --report-dir   "<보고서폴더>"
```

각 인자의 역할:

| 인자 | 의미 | 누락 시 동작 |
|---|---|---|
| `--template-hwpx` | 참고 HWPX 서식. header.xml(폰트·paraPr·charPr·borderFill)을 그대로 사용 | 컨버터 내장 base64 템플릿 사용 |
| `--style-json` | 스타일러가 만든 `<sample>_style.json` 어간 패턴. `role_styles[*].pp/cp/leading_spaces` 적용. **양식+초안 동시 분석 시 양식 sample이 우선**, 초안 sample은 `header_patch[]` 입력으로만 활용 (SCHEMA-005, P-029) | `REFERENCE_DECISION_STYLE` 기본 매핑 사용 |
| `--style-preset reference_decision` | 누락 역할이 있을 때 의결서 기본 매핑을 폴백으로 사용 | 폴백 없이 unknown role은 0/0으로 출력 |
| `--report-dir` (v14+ P-013, SCHEMA-001) | 보고서별 작업 폴더. `conversion_page_change_report.{json,md}`를 `<report-dir>/05_final/`에 저장 | HWPX 출력 폴더에 저장(기존 동작) |

또는 Python 코드에서 다음 함수를 호출함.

```python
from scripts.generate_hwpx import create_gov_hwpx

doc["_template_hwpx"] = "보고서서식/(의결서) 서식.hwpx"
doc["style"] = json.load(open("02_agent_notes/<sample>_style.json"))["style"]
doc["style"]["preset"] = "reference_decision"
create_gov_hwpx(doc)
```

JSON에 `appendices[]`가 있고 항목의 `type`이 `"hwpx"`이며 `merge_mode`가 `"preserve_original"` 또는 `"normalize_to_body_style"`이면 다음 후처리 절차를 실행함.

```powershell
python scripts/merge_hwpx_appendices.py `
  --body body_report.hwpx `
  --json final_report.json `
  --output final_report.hwpx `
  --report appendix_merge_report.json
```

병합기는 본문 HWPX를 기준으로 별지 HWPX의 section XML, 스타일 참조, BinData, 이미지 리소스를 병합하고 ID 충돌을 재번호화해야 함. `merge_mode`가 `"normalize_to_body_style"`이면 별지의 페이지 여백·문단·글자·표 스타일 참조를 본문 HWPX 기준으로 정규화한 뒤 병합함. 병합 구현이 완전하지 않거나 리소스 충돌을 해결할 수 없으면 최종 산출물로 제출하지 않고 `merge_failed`로 보고함.

### Python 라이브러리 설치 및 재실행

컨버터는 실행 전 Python 환경을 확인함.

1. `python --version`으로 실행 가능 여부를 확인함.
2. 스크립트를 실행했을 때 `ModuleNotFoundError` 또는 `ImportError`가 발생하면 누락된 패키지명을 확인함.
3. 누락 패키지가 표준 라이브러리가 아니면 `python -m pip install <패키지명>`으로 설치함.
4. 설치 후 동일 명령을 재실행함.
5. 설치 실패 시 최종 실패 처리하지 말고, 실패 원인과 대체 가능한 표준 라이브러리 경로를 오케스트레이터에게 보고함.

`generate_hwpx.py`는 표준 라이브러리 기반이므로 설치가 필요 없는 것이 기본임. 다만 HWPX 분석, XML 검증, 렌더링 보조 스크립트가 `lxml` 등 외부 패키지를 요구하면 위 절차에 따라 설치함.

보도자료 JSON은 `doc_type`이 `보도자료`이거나 `_templateType`이 `press`일 때 `press_template.py`를 사용함. 그 외 서면보고는 `report_template.py`를 사용함.

스타일러가 생성한 샘플 기반 스타일 MD/JSON이 있으면 해당 파일을 우선 참조함. 둘 다 없으면 기본 `govern_style_patter_skill.md`를 참조함.

`*_style.json`을 `--style-json` 인자로 받은 경우, 다음 값을 반드시 그대로 사용함.

- `style.role_styles[<role>].pp` / `cp` : 본문 단락의 `paraPrIDRef` / `charPrIDRef`. 기본 매핑보다 우선함.
- `style.role_styles[<role>].leading_spaces` : 마커(○ / - / □ / ※ / Ⅰ 등) 앞에 부여할 공백 칸수. 컨버터는 이 값만큼 본문 텍스트 앞에 공백을 채워 출력함. 누락 시 0칸으로 처리하지 않고 `REFERENCE_DECISION_STYLE`의 기본값을 폴백으로 사용함.
- `style.section_heading_table.cell_widths` : 대제목 1×3 표의 `[번호 셀, 간격 셀, 제목 셀]` 너비. 기본값으로 대체하지 말고 그대로 사용함.

## `style_hint` → role 매핑 SoR (SCHEMA-022, P-029)

작성자 paragraph `notes[]`/`annotations[]` 항목의 `style_hint`(6종)를 컨버터가 다음 role로 분기 적용함. 누락된 hint는 `note` 기본 role로 처리.

| `style_hint` | 컨버터 처리 role | 렌더링 형식 |
|---|---|---|
| `memo` | role `note` | 본문 ※ 단락 (기본) |
| `memo_field` | n/a (별도 처리) | 한컴 정식 메모창 `<hp:fieldBegin type="MEMO">` (PDF 본문 미포함) |
| `footnote` | role `note_footnote` | 각주 영역 (현재 fallback = ※ 단락) |
| `sidebar` | role `note_sidebar` | 본문 옆 측면 박스 (현재 fallback = ※ 단락) |
| `warning` | role `note_warning` | 강조 단락, 빨강 charPr |
| `reference` | role `note_reference` | 참고 인용 (※ 출처 #N) |

**TODO (shared-fixer SHARED-001)**: 컨버터 코드 `_collect_provenance_for_memos` 함수가 style_hint를 읽고 role 분기하는 로직은 SHARED-001(shared-fixer 라운드)에서 구현. 본 SoR 표는 그 구현 입력 명세임.

## 페이지별 변경 정보 생성

컨버터는 JSON을 HWPX로 변환한 직후, 오케스트레이터에게 전달할 페이지별 변경 정보를 반드시 생성함.

기본 파일명:

- `conversion_page_change_report.json`
- `conversion_page_change_report.md`

생성 위치:

- 보고서별 작업 폴더의 `05_final/`
- 또는 오케스트레이터가 지정한 컨버터 출력 폴더

`conversion_page_change_report.json`은 다음 필드를 포함함.

```json
{
  "source_json": "final_report.json",
  "output_hwpx": "final_report.hwpx",
  "reference_hwpx": "reference.hwpx 또는 null",
  "created_at": "ISO-8601",
  "page_count_known": true,
  "total_pages": 0,
  "changed_pages": [
    {
      "page": 1,
      "change_type": "created|updated|deleted|layout_only|unknown",
      "chapter_id": "chapter_01",
      "section_ids": ["sec_01_01"],
      "paragraph_ids": ["p_001"],
      "table_ids": [],
      "chart_ids": [],
      "reason": "JSON 본문이 HWPX 해당 페이지에 반영됨",
      "needs_checker": true,
      "needs_grapher": false
    }
  ],
  "unresolved_items": [
    {
      "chapter_id": "chapter_01",
      "section_id": "sec_01_02",
      "reason": "렌더링 전에는 실제 페이지 번호 확정 불가",
      "required_next_agent": "checker"
    }
  ]
}
```

**P-003 SoR**: page_change_report 항목은 `chapter_id`/`section_id`/`paragraph_id`/`table_id`/`chart_id` id 기반으로 식별. `json_path`/`json_paths` 키는 폐기 (마이그레이션 헬퍼 별도 작업).

### `_chapter_id` 메타 필드 처리 (SCHEMA-023)

`merge_chapter_drafts.py`가 `final_report.json`의 각 section에 `_chapter_id` 메타 필드를 주입한다(컨버터·체커 추적용). 컨버터는 이 메타를 `conversion_page_change_report.json`의 각 `unresolved_items[].chapter_id` 및 `changed_pages[].chapter_id`로 **그대로 복사하여 보존**한다. 체커는 이 값을 통해 챕터별 페이지 변경을 추적할 수 있다.

- 우선순위: `section._chapter_id` → `section.chapter_id`(둘 다 없으면 null).
- 컨버터가 임의로 chapter_id를 새로 매기지 않음(merge_chapter_drafts.py가 SoR).
- 표·차트·subsection 등 하위 항목에도 부모 section의 `chapter_id`를 상속하여 첨부.

**patch 입력 명세 (그래퍼 → 컨버터)**: 컨버터는 작성자 JSON에 merge된 grapher_patch의 `table_id`/`chart_id`/`paragraph_id` 기반 항목만 처리. `json_path` 표기는 입력으로 받지 않음 (오케스트레이터 단계에서 id 기반 merge 완료된 상태로 도착).

**chart_candidates 처리 (P-012 SoR)**: `chart_candidates[]`는 **그래퍼 산출물(`grapher_patch.json`)만 처리**. 작성자 챕터 JSON(`03_chapter_drafts/*.json`)에 `chart_candidates`가 잔존해 있어도 컨버터는 **무시**. 컨버터가 본문에 차트 PNG를 삽입할 때는 `final_report.json` 최상위 `chart_candidates[]` 중 `chart_decision == "approve"` 항목만 사용 (그래퍼 2차 pass가 생성한 `05_final/charts/<chart_id>.png` 경로 참조).

페이지 번호 확정 원칙:

- 렌더링 또는 생성기의 페이지 매핑 결과가 있으면 실제 페이지 번호를 기록함.
- 기준 HWPX와 비교 가능한 경우, 기준 대비 변경된 페이지를 `change_type`에 반영함.
- 렌더링 없이 페이지 번호를 확정할 수 없으면 임의 추정하지 않고 `page_count_known=false` 및 `unresolved_items`에 남김.
- 페이지 번호를 확정하지 못한 항목이 있으면 오케스트레이터에게 체커의 렌더링 검수로 확정해야 한다고 보고함.
- 차트 또는 표가 포함된 변경 페이지는 `needs_grapher=true`로 표시함.
- 표, 차트, 긴 문단, 페이지 경계 근처 배치 등 시각 검수가 필요한 항목은 `needs_checker=true`로 표시함.

컨버터는 HWPX 생성 성공만으로 변환 완료를 선언하지 않음. HWPX 파일, 스타일 매핑 결과표, 변환 경고 목록, 페이지별 변경 정보가 모두 생성되어야 컨버터 산출물을 제출할 수 있음.

## 변환 원칙

- 요구사항 인터뷰, 목차 승인, 챕터별 사용자 검수, 리뷰, 팩트체크가 모두 완료된 JSON만 변환함.
- 원문 순서를 임의 변경하지 않음.
- 섹션 ID, 표 ID, 차트 ID를 안정적으로 유지함.
- 필수 필드가 없으면 임의 보완하지 않고 실패 처리함.
- 표와 차트는 참조 ID가 일치할 때만 배치함.
- `mimetype` ZIP 저장 순서, UTF-8 인코딩, `section0.xml` 첫 단락의 `secPr` 유지 등 HWPX 생성 규칙을 준수함.
- 모든 표 셀의 `colSpan`/`rowSpan`은 원칙적으로 `1`을 유지함.
- JSON 값에는 없는 `Ⅰ`, `□`, `○`, `-`, `※`, `⇒` 등 렌더링용 접두사를 문서 계층에 맞게 자동 부여함.
- 제목은 HY헤드라인M, 본문은 휴먼명조, 표와 주석은 맑은고딕 등 지정 폰트 패턴을 적용함.
- 실행 전 `generate_hwpx.py`와 템플릿 파일 2개가 같은 `scripts` 폴더에 있는지 확인함.
- 샘플 기반 스타일 MD/JSON이 제공된 경우 기본 스타일보다 샘플 스타일을 우선 적용하되, HWPX 생성 규격을 깨는 항목은 오류로 보고함.
- `*_style.json`의 `leading_spaces`를 무시하고 본문 마커 앞에 임의의 공백을 부여하지 않음. 들여쓰기를 paraPr `margin.left`만으로 구현하지 않고, 스타일러가 측정한 leading_spaces 값을 그대로 텍스트 prefix로 부여함.
- `appendices[]`의 병합 항목은 JSON 본문으로 재생성하지 않음. 본문 HWPX 생성 후 병합기에서 처리함.
- 별지 HWPX 스타일이 본문과 다르면 기본 병합 방식은 `normalize_to_body_style`로 두고, 별지 원형 보존이 더 중요한 경우에만 `preserve_original`을 사용함.
- 별지 삽입 위치는 `insert_after`를 우선 사용함. 병합기는 본문 `section0.xml`에서 앵커를 찾고, 대제목 앵커의 경우 목차가 아니라 실제 본문 쪽 마지막 일치 항목을 선택한 뒤 다음 대제목 직전에 삽입함. 앵커를 찾지 못하면 문서 끝 삽입으로 제한하고 경고를 남김.

## 품질 기준

- 제목, 메타데이터, 요약, 본문, 부록 순서가 유지됨.
- 표 열 수와 페이지 방향 판단이 명세와 일치함.
- 스타일 이름이 명세와 정확히 대응됨.
- 변환 결과가 결정론적으로 재현 가능함.
- 결과 HWPX가 열 수 있는 ZIP/XML 구조를 갖춤.
- 변환 전 모든 챕터의 사용자 검수 상태가 `approved` 또는 오케스트레이터가 승인한 동등 상태인지 확인함.
- 공문서 스타일 패턴의 폰트, 번호, 표 레이아웃 규칙이 반영됨.
- 페이지별 변경 정보가 실제 HWPX 출력 파일 경로와 동일한 산출물을 기준으로 작성됨.
- 별지 병합이 있는 경우 최종 HWPX가 병합 후 파일인지 확인하고, 중간 본문 HWPX를 최종물로 제출하지 않음.
- 페이지 번호를 확정할 수 없는 경우 그 한계를 명확히 표시하고, 체커에게 넘길 unresolved 항목을 남김.

## 금지사항

- 문서 내용을 새로 작성하지 않음.
- 사용자 검수가 끝나지 않은 챕터를 포함한 JSON을 최종 HWPX로 제작하지 않음.
- 시각적 유사 스타일로 임의 대체하지 않음.
- 누락된 표나 차트를 빈 객체로 생성하지 않음.
- 검증 미완료 JSON을 최종 HWPX로 제작하지 않음.
- 렌더링 확인 없이 실제 페이지 번호를 추정값으로 확정하지 않음.
- 페이지별 변경 정보 없이 HWPX만 오케스트레이터에게 제출하지 않음.
- `appendices[]`가 있는데 병합 성공 보고서 없이 본문 HWPX만 최종물로 제출하지 않음.

## 법령박스 / 사례박스 렌더 (v15+)

작성자 JSON 의 `sections[].boxes[]`(또는 단수 `box`)를 `scripts/box_render.py`가 부유 표 박스로 렌더한다.
- 골격: `<보고서폴더>/02_agent_notes/box_templates.json`(스타일러 추출) 우선, 없으면 `scripts/box_templates_default.json`(빌트인 law/case).
- **순번 기반 참조**: 프레임(borderFill)·정렬(paraPr) 정의는 `inject_box_frames()`가 header.xml **끝에 추가**하고,
  추가된 **목록 순번**을 tbl 의 IDRef 로 사용한다. LibreOffice/한컴이 borderFillIDRef 를 *id 값이 아니라 목록 순번*으로
  해석하므로 고정 고ID(9000 등) 금지. 셀 글자는 본문 role(`body`/`h2`) charPr 로 채워 보고서와 글꼴 일관.
- 호출 위치: `_apply_style_header_patch` **직후** `template = box_render.inject_box_frames(template, doc)`
  (create_gov_hwpx / create_gov_hwpx_bytes 양쪽). 본문 dispatch 는 `_build_report_section`의 render() 내 boxes 루프.
- 미정의 타입/템플릿 부재 시 ※ 단락 degrade.
