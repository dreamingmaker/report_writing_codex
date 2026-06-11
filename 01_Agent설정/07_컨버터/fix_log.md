# 컨버터 fix_log (HWPX 영역 라운드 3 — 12건)

대상 파일: `01_Agent설정/07_컨버터/scripts/generate_hwpx.py`
작업 일자: 2026-05-27

## 라운드 3 수정 내역 (12건)

| # | 결함 ID | 1줄 변경 요약 | 검증 |
|---|---------|-------------|------|
| 1 | HWPX-010 | `_role_charpr/_role_parapr`에 strict 모드 추가. 누락 시 stderr warning + `agent_messages.jsonl`에 `kind:error subject:"스타일러 patch 누락"` 이벤트 발행. `_is_strict_style_mode`/`_report_style_patch_missing` 헬퍼 신설. strict 모드(`doc["style_strict_mode"]=True`)에서는 RuntimeError raise. | AST OK |
| 2 | HWPX-011 | docstring 라인 번호(L475/L534/L1187/L1193)를 함수명/심볼(`_add_section_heading_table`, `_inject_hp_memo_to_paragraph`)로 갱신. 정적 점검 명령은 docstring 하단으로 통합. | AST OK |
| 3 | HWPX-012 | `REFERENCE_DECISION_STYLE`에 누락 7키 추가: `memo_body`, `memo_field`, `table_cell`, `chart_caption`, `note_footnote`, `note_sidebar`, `note_warning`, `note_reference`. SHARED-009/P-029 SoR 기본값 명시. | AST OK |
| 4 | HWPX-013 | 표지 spacer 10개 강제 → 2개 + `_force_page_break(next_role="agency")`로 축소. spacer 누적 회피. | AST OK |
| 5 | HWPX-014 | `_force_page_break` 호출 시 parent의 마지막 단락이 이미 `pageBreak=1`이면 중복 부여 skip → 빈 페이지 방지. | AST OK |
| 6 | HWPX-015 | `_force_page_break`에 `next_role` 인자 추가. 다음 콘텐츠 role의 paraPr/charPr로 빈 단락 생성하여 spacer 폰트 강제 사용 회피. | AST OK |
| 7 | HWPX-016 | `_load_template_from_hwpx`에 양식 BinData 스캔 추가. header.xml `<hh:binItem>` + content.hpf `image-N` id 수집 → `template["__next_image_id__"]` / `__used_bin_ids__` 등록. 차트가 max(id)+1부터 사용 가능. | AST OK |
| 8 | HWPX-017 | `_apply_header_patch` 후 `injected != len(valid_patches)` 검사 추가. 불일치 시 stderr warning. strict 모드는 raise. | AST OK |
| 9 | HWPX-018 | `_apply_header_patch`의 itemCnt 갱신 시 부모 노드(예: `<hh:head>`)의 itemCnt도 자식 수 기반으로 일관성 갱신. | AST OK |
| 10 | HWPX-026 | `_collect_provenance_for_memos`에 `force_reset=False` 인자 추가. 라운드 단위 reset 지원 + `doc["_provenance_round_id"]` 변경 시 자동 reset. | AST OK |
| 11 | HWPX-027 | `_inject_hp_memo_to_paragraph`에 paragraph 단위 idempotent 가드 추가. 동일 paragraph에 동일 memo_no가 이미 부착되어 있으면 재부착 skip. docstring을 paragraph 단위 명세로 갱신. | AST OK |
| 12 | HWPX-029 | `_get_section_heading_widths` 동적 계산. `_detect_page_text_width(doc)` 신설하여 양식 secPr에서 pageWidth/margin/gutter 추출 → 본문 폭 산출. 합계 초과 시 title 셀 차감 또는 비례 축소. | AST OK |

## 검증

```
python -c "import ast; ast.parse(open('generate_hwpx.py','r',encoding='utf-8').read())"
→ AST OK (3036+ 라인 전체 파싱 성공)
```

## 누적 진척

- 라운드 1 (HWPX 영역 1-2 미상세, 18건 완료)
- 라운드 2 (HWPX 영역 18건 완료)
- 라운드 3 (HWPX-010 ~ HWPX-029 중 12건, 본 라운드)

## 다음 라운드 권고 (HWPX 라운드 4)

- **HWPX-019/020 후속**: `_load_template_from_hwpx`의 `__next_image_id__` 메타를 실제 차트 삽입 코드(`_add_chart_pic_paragraph` 등)가 활용하도록 image-id 발급 로직 정비.
- **HWPX-021 ~ HWPX-025**: chart_decision 처리, table border-fill 일관성, secPr 단락 안전 처리 등 라운드 4 후보.
- **HWPX 잔여 다수 (~80건)**: section0.xml 후처리, paraPr 중복 제거, memo subList paragraph 구조 점검 등.
- **양식 sample HWPX 테스트**: 의결서 양식.hwpx로 end-to-end 변환 실행하여 `_force_page_break` 페이지 분리 효과 + `_detect_page_text_width` 동적 계산 결과 시각 검증.
- **strict 모드 통합 테스트**: `style_strict_mode=True`로 라운드 실행 시 누락 patch 발견 → 즉시 raise + agent_messages.jsonl 이벤트 발행 확인.

본 라운드에서 추가된 헬퍼/시그니처:

- `_is_strict_style_mode(doc_or_style) -> bool`
- `_report_style_patch_missing(doc_or_style, role_name, attr)`
- `_force_page_break(parent, doc, role="spacer", next_role=None)` (signature 확장)
- `_collect_provenance_for_memos(doc, force_reset=False)` (signature 확장)
- `_detect_page_text_width(doc) -> int`
- `template["__next_image_id__"]`, `template["__used_bin_ids__"]` 메타 키

호출 측 영향:

- 기존 `_force_page_break(parent, doc, "spacer")` 호출부는 그대로 동작 (하위 호환 유지).
- `_role_charpr/_role_parapr` 호출 시 누락 role은 stderr warning이 추가 출력됨 (strict 모드 아니면 fallback 정상 동작).

---

## 라운드 5 수정 내역 (15건)

대상 파일:
- `01_Agent설정/07_컨버터/scripts/generate_hwpx.py`
- `01_Agent설정/07_컨버터/scripts/merge_hwpx_appendices.py`
- `01_Agent설정/09_체커/scripts/check_paragraph_quality.py`

작업 일자: 2026-05-27

| # | 결함 ID | 1줄 변경 요약 | 검증 |
|---|---------|-------------|------|
| 1 | HWPX-037 | `_render_table_object`에 colspan/rowspan 감지 시 stderr warning + 명시적 무시 안내(셀별 dict의 colspan/rowspan>1 합산하여 위반 셀 개수 출력). | AST OK |
| 2 | HWPX-039 | `_build_press_section`의 press_* role마다 `leading_spaces` 흡수 + `_press_lead()` 헬퍼로 □/○/- prefix를 통일된 공백으로 적용. REFERENCE_PRESS_STYLE 기본값(body_h1=0/body_h2=1/body_p=2). | AST OK |
| 3 | HWPX-040 | `check_paragraph_quality.py`에 `_update_page_change_report()` 헬퍼 신설 — PDF 렌더 완료 후 PyPDF2/pypdf로 페이지 수 추출 → `conversion_page_change_report.json` `page_count_known=true`+`page_count` 갱신. main에서 자동 호출. | AST OK |
| 4 | HWPX-041 | `_write_page_change_report`의 chart_candidates 게이트: `_normalize_chart_decision`로 정규화한 결정이 `approve`/`skip`이면 unresolved 제외, `defer`/pending만 포함. | AST OK |
| 5 | HWPX-042 | `_resolve_writable_output_path`의 broad OSError로 확장: PermissionError + IsADirectoryError + FileNotFoundError + 부모디렉토리 부재 사전감지(친절 메시지). | AST OK |
| 6 | HWPX-043 | `_format_korean_date()` 정규식 헬퍼 신설 — `YYYY-MM-DD`/`YYYY.MM.DD`/`YYYY/MM/DD`/`YYYY년 MM월 DD일` 모두 'YYYY년 MM월 DD일'로 정규화. `_add_decision_front_matter`의 front_date 호출부에 적용. | AST OK |
| 7 | HWPX-044 | 메모 본문 `styleIDRef="13"` 하드코딩 제거 → `role_styles["memo_body"].style_id`(없으면 styleId/styleID/styleIDRef) 동적 조회, fallback "13". | AST OK |
| 8 | HWPX-045 | `_add_decision_front_matter`의 agency 중복 출력에 의도 명시 docstring + 주석(a) 표지페이지 (b) 본문페이지 — 의도된 재출력임을 인라인 표기. | AST OK |
| 9 | HWPX-046 | `_g` 내부 helper에 dot-path 지원 추가: `_g("decision.agenda.no")` 같은 nested key 처리. 평탄 key + 한글 key fallback 기존 동작 유지. | AST OK |
| 10 | HWPX-047 | `--style-preset` argparse에 `type=lambda s: s.lower()` 정규화 + main에서 `doc["style"]["preset"]`도 `.lower()` 적용으로 case-insensitive 통일. | AST OK |
| 11 | HWPX-049 | `_inline_appendix_after_anchor`의 별지 첫 visible paragraph에 `pageBreak="1"` 부여 → 별지 시작이 항상 새 페이지. | AST OK |
| 12 | HWPX-050 | `_find_insert_index` anchor 매칭을 4단계(exact→suffix→prefix→substring) 우선순위로 변경 + `anchor_report["match_grade"]` 기록. | AST OK |
| 13 | HWPX-052 | `merge()`에 별지별 try/except 3중(unzip BadZipFile/OSError, header.xml OSError, section XML ParseError) — 잘못된 HWPX는 해당 별지만 status="failed" + stderr warning, 나머지 별지 정상 진행. | AST OK |
| 14 | HWPX-053 | `_pack`에 한컴 ZIP 우선순위 함수(`_order_key`)로 명시: mimetype(STORED, first)→META-INF→content.hpf→header.xml→section*.xml→Contents/기타→Preview→settings/version. | AST OK |
| 15 | HWPX-054 | `merge_hwpx_appendices.py` 상단에 `ET.register_namespace` 사전 등록 일괄 추가 — opf/hp/hh/hc/hs/dc/epub/ha. content.hpf 직렬화 시 `ns0:` 자동 prefix 방지. | AST OK |

## 검증

```
python -c "import ast; ast.parse(open('generate_hwpx.py','r',encoding='utf-8').read())"      → AST OK
python -c "import ast; ast.parse(open('merge_hwpx_appendices.py','r',encoding='utf-8').read())" → AST OK
python -c "import ast; ast.parse(open('check_paragraph_quality.py','r',encoding='utf-8').read())" → AST OK
```

## 누적 진척

- 라운드 1 (HWPX 영역 18건)
- 라운드 2 (HWPX 영역 18건)
- 라운드 3 (HWPX-010 ~ HWPX-029 중 12건)
- 라운드 4 (HWPX 영역 — 가정)
- **라운드 5 (HWPX-037 ~ HWPX-054 중 15건, 본 라운드)**

## 본 라운드에서 추가된 헬퍼/시그니처

- `_format_korean_date(raw) -> str` (HWPX-043)
- `_update_page_change_report(report_dir, hwpx_path) -> Optional[int]` (HWPX-040, in checker)
- `_press_lead(style_key)` (HWPX-039, _build_press_section 내부 closure)
- `_DATE_PATTERNS` 모듈 상수 (HWPX-043)
- `merge_hwpx_appendices.py` 상단 네임스페이스 상수: `HC/HS/DC/EPUB/HWPCS` (HWPX-054)
- `_pack`의 `_order_key(rel)` (HWPX-053)
- `_find_insert_index`의 4단계 매칭 + `match_grade` (HWPX-050)

## 다음 라운드 권고 (HWPX 라운드 6)

- **HWPX-038 / HWPX-048 / HWPX-051 후속**: REFERENCE_PRESS_STYLE role_styles override 회귀, body_style_profile Counter 기반 cp/pp 변경, BinData ID rename 매핑 적용 범위(header.xml의 binItem까지 확장 필요).
- **HWPX-055 ~ HWPX-070**: 양식별 styleIDRef 슬롯 동적 발급(_apply_style_header_patch + style.json의 style_id 동기화), table TC `colspan/rowspan` 실제 렌더링(HWPX-037 후속), `_inline_appendix_after_anchor`의 별지 페이지 분리에 `secPr` 단락 추가 옵션, content.hpf manifest의 BinData 항목 매핑(`_update_content_hpf` 일반화).
- **양식 sample HWPX 테스트**: 의결서 양식.hwpx 로 end-to-end 변환 후 (1) press_section leading_spaces 시각 검증, (2) merge_hwpx_appendices의 별지 페이지 분리 확인, (3) ns prefix 정상 직렬화 검증(ZIP 내 content.hpf grep).
- **체커 PDF 의존성**: HWPX-040의 PDF 페이지 수 추출은 pypdf 모듈 의존. `requirements.txt`에 `pypdf>=4` 추가 + render_hwpx.py 산출 PDF 경로 안정화 (현재는 후보 경로 fallback 사용).
- **strict 모드 회귀 테스트**: HWPX-044의 동적 styleIDRef 변경이 양식별 memo paragraph 슬롯과 충돌하지 않는지 확인.

## 라운드 7 수정 내역 (15건 — HWPX-073 ~ HWPX-088)

| # | 결함 ID | 1줄 변경 요약 | 검증 |
|---|---------|-------------|------|
| 1 | HWPX-073 | `check_paragraph_quality.py`에 `_detect_lang()` 추가. JUSTIFY 짧은 줄 임계를 ko=30/en=70 동적으로 분기. violation에 `lang`, `threshold` 필드 첨부. | Read OK |
| 2 | HWPX-075 | 체커 `Agent.md` 「차후 자동화 계획」을 v15+ TODO로 명시 — OCR 보조 스크립트(`check_page_header_consistency.py`) 스펙·종속성·SKIP 시 warning 강제 기재. | Read OK |
| 3 | HWPX-076 | 체커 `Agent.md`에 다중 `*_style.json` 분기 규칙 추가 — 양식 우선/union 검사/충돌 표시/`--style-json` 다중 지정 지원 명시. | Read OK |
| 4 | HWPX-077 | 체커 `scripts/render_hwpx.py` wrapper에 `RENDER_HWPX_PATH` 환경변수 + sys.path + cwd 4단계 검색 추가. 절대경로 의존 제거. | Read OK |
| 5 | HWPX-078 | `99_tools/render_hwpx.py:validate_outputs`의 PDF 임계 1024→100바이트 완화 + `%PDF-` 마법바이트 검사 추가(`pdf_magic_ok`). | Read OK |
| 6 | HWPX-079 | `99_tools/render_hwpx.py`에 `--vision-affects-status` 인자 추가. vision verdict가 fail이면 status→failed 강제 + `status_override` 메타 기록. | Read OK |
| 7 | HWPX-080 | 백업 파일 2종(`generate_hwpx.backup_v18.py`, `check_paragraph_quality.backup_v18.py`)을 `_archive/backup_v18/`로 이동. 루트 `.gitignore` 신설(_archive/, *.backup_*.py 등). | mv OK |
| 8 | HWPX-081 | `hwpx_write_jb_skill.md §0`을 charPr/paraPr/**borderFill** 하드코딩 금지로 확장. v15+ 추가 박스에 borderFillIDRef 정책·grep 패턴 명시. | Read OK |
| 9 | HWPX-082 | 체커 `Agent.md`에 「페이지 번호 확정 절차」 절 신설 — 컨버터 추정 vs PDF 렌더링 우선순위 표·충돌 처리 4단계 명시. | Read OK |
| 10 | HWPX-083 | `check_paragraph_quality.py` 종료부 + `generate_hwpx.py` main 종료부에 `agent_messages.jsonl` 자동 deliverable append 헬퍼 추가. | Read OK |
| 11 | HWPX-084 | 스타일러 `Agent.md` 지원 역할 키에 7개 추가(`memo_body`, `memo_field`, `chart_caption`, `note_footnote`, `note_sidebar`, `note_warning`, `note_reference`) + REFERENCE_DECISION_STYLE 동기화 명시. | Read OK |
| 12 | HWPX-085 | 통합오케스트레이터 `Agent.md`에 dispatcher 자동 chain `update_context_bridge.py` 호출 의무 명시 + 서브에이전트 의무 한 줄 부담 완화. | Read OK |
| 13 | HWPX-086 | 그래퍼 `Agent.md`의 json_path 폐기 노트를 v15+ 검증 완료 형태로 갱신 — 잔재 없음·legacy 마이그레이션만 보존·신규 patch 즉시 거부 명시. | Read OK |
| 14 | HWPX-087 | 체커 `Agent.md` 상단 메모 안내 박스 확장 — `checker_report.md` 메모 확인 가이드 3줄 강제 기재(PDF 비표시·provenance_trace.json 참조·한글에서 직접 열기). | Read OK |
| 15 | HWPX-088 | `generate_hwpx.py:_render_table_object`에 rows 타입 검증 추가 — list/tuple 아니면 stderr warning + 빈 표 처리 (silent crash 방지). | Read OK |

### 라운드 7 누적 통계

- 변경 파일: 8개 (`check_paragraph_quality.py`, `render_hwpx.py` x2, `generate_hwpx.py`, `Agent.md` x5, `hwpx_write_jb_skill.md`, `.gitignore` 신설)
- 이동: 2개 (백업 파일 → `_archive/backup_v18/`)
- 신설: 2개 (`_archive/backup_v18/` 디렉토리, 루트 `.gitignore`)

## 다음 라운드 권고 (HWPX 라운드 8)

- **HWPX-024 후속 (잔존 하드코딩 정리)**: `hwpx_write_jb_skill.md §0.5` 표의 4개 위치(`_render_section_heading_row`, `_render_table_object` cell init, `_inject_hp_memo_to_paragraph` x2)를 `_role_charpr/_role_parapr` 헬퍼로 일괄 교체.
- **HWPX-079 후속**: vision_review 결과의 verdict 키를 OpenAI·Claude 두 provider에서 동일하게 채우는 정규화 함수 추가(`normalize_vision_verdict`).
- **HWPX-083 후속**: 모든 99_tools 헬퍼(`merge_chapter_drafts.py`, `render_hwpx.py`, `update_context_bridge.py` 등)에도 동일한 자동 deliverable 발행 추가.
- **HWPX-088 후속**: 표 셀 dict 검증도 동일 패턴으로 추가 — cell이 dict인데 `text`도 없고 `children`도 없으면 stderr warning.
- **HWPX-076 후속**: 체커 `--style-json` 다중 지정 시의 union 검사 실제 구현(`check_paragraph_quality.py:F1` 보강).
