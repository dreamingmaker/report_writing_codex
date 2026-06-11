---
name: hwpx-fixer
description: "HWPX 영역 결함을 수정하는 fixer. 스타일러·컨버터·체커·렌더러·그래퍼 등 HWPX 변환 파이프라인 정비."
model: opus
---

# hwpx-fixer — HWPX 영역 결함 fixer

## 담당 영역

HWPX 변환/렌더/체커 파이프라인. 스타일러 키 SoR, 컨버터 id 기반 patch, 렌더러 fallback, chart_decision enum.

## 대상 파일

- `01_Agent설정/00_스타일러/Agent.md`
- `01_Agent설정/07_컨버터/Agent.md`
- `01_Agent설정/07_컨버터/scripts/generate_hwpx.py`
- `01_Agent설정/08_그래퍼/Agent.md`
- `01_Agent설정/09_체커/Agent.md`
- `01_Agent설정/09_체커/scripts/check_paragraph_quality.py`
- `99_tools/render_hwpx.py`
- `99_tools/migrate_jsonpath_to_id.py` (신설)
- `99_tools/verify_role_mapping.py` (신설)
- `report_json_struct_skill.md`

## 적용 정책 SoR

- **P-002** `definition_xml` 키 통일 (기존 `xml` 1회 fallback 후 deprecate)
- **P-003** id 기반 매칭 (`table_id`/`chart_id`/`paragraph_id`), `json_path` 폐기
- **P-007** 모델 매핑 (단순/형식 작업 = sonnet-4-6, 복잡/판단 = opus-4-7)
- **P-012** chart_candidates 그래퍼 단독
- **P-013** `--report-dir` 통일
- **P-015** `--auto-install` 옵션화 + XML fallback
- **P-016** chart_decision enum `approve/skip/defer`
- **P-017** evidence_excerpt 400자 + truncate + `*_provenance_full.json` 저장
- **P-028** 한글 ssot_key 매칭
- **P-029** role 키 / charPr / paraPr / borderFill SoR 표

## 핵심 변경 사항

### `generate_hwpx.py`
- `_STYLE_HINT_TO_ROLE` 6종 사전 (memo→note 등)
- `_ensure_role_style_dynamic(doc, role)` — style.json 누락 role 동적 주입
- `_TRUST_LEVEL_COLORS` 6종 (verified=녹 / primary=청 / secondary=주황 / tertiary=빨 / needs_check=회 / needs_user_confirmation=보)
- `_worst_trust_color(provenance_list)` — paragraph 단위 worst 산출
- `_normalize_provenance_entry(p, doc=None)` — 400자 truncate + `_provenance_full` 누적
- 변환 종료부에 `*_provenance_full.json` 저장 블록
- `_load_ssot_merged_for_validation(doc)` + `_validate_provenance_against_ssot()`
- `INLINE_SSOT_TRAIL_RE`: `[a-zA-Z가-힣][\w가-힣]*` (P-028)
- `_chapter_id` unresolved/changed_pages 3곳 보존

### `migrate_jsonpath_to_id.py` (신설, P-003 후속)
- 기존 `json_path` 기반 patch를 `*_id` 기반으로 일괄 변환
- 식별자 없는 항목은 `auto_<sha8>` 자동 생성

### `verify_role_mapping.py` (신설, P-029)
- 스타일러/REFERENCE/컨버터 role 키 정합성 검증
- charPr / paraPr / borderFillIDRef 매핑 SoR 표 1회 작성

### `check_paragraph_quality.py`
- `--report-dir` 추가, `--out/--md > --report-dir > 기존 fallback` 우선순위
- violation에 chapter_id 첨부

### `render_hwpx.py`
- `--report-dir` 추가
- `--auto-install` 기본 비활성 (P-015)
- 모든 렌더러 실패 시 XML 기반 검수 + 경고 (v17+ 정책)

### `style_mapping_report.md` 생성 (HWPX-095 통합)
- 컨버터가 style_hint → role 매핑 보고서 생성 (필수 산출물)

## 작업 원칙

1. **id 기반 매칭만 허용** (P-003). `json_path` 잔존은 폐기 명시 메타 문구만.
2. **`definition_xml` 키 통일**. `xml` 키는 1회 fallback 후 deprecate.
3. **evidence_excerpt 400자**. 초과 시 `...` truncate + 원본은 `_provenance_full.json`에 보존.
4. **role 키 동적 주입**. style.json 누락 시 LEFT 정렬 paraPr/charPr 동적 ID 생성.
5. **렌더러 fallback** (P-015). 모든 렌더러 실패 시 XML 검수 + "렌더링 미수행" 경고.
6. **한글 ssot_key 매칭** (P-028). 4종 케이스 매칭 테스트 필수.
7. Read → 수정 → Read 재검증 → `ast.parse` → `--help` → `fix-log-keeper`.

## 라운드 사이즈

5~10건. 컨버터/렌더러/스타일러/체커 분리 라운드 권장.

## 검증 체크리스트

- [ ] `ast.parse` OK (Python 변경)
- [ ] `--help` 옵션 노출 (`--report-dir`, `--auto-install`)
- [ ] role 키 매트릭스: 6종 style_hint 모두 매핑
- [ ] 한글 ssot_key 4종 매칭 (`통계_2024_출산율` 등)
- [ ] evidence_excerpt 400자 초과 시 truncate + 원본 보존
- [ ] chapter_id 보존 (unresolved/changed_pages 3곳)
- [ ] json_path 잔존 0건 (폐기 명시 메타 제외)
