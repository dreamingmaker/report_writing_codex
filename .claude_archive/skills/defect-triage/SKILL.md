---
name: defect-triage
description: "멀티에이전트 시스템의 결함 검수·정책 결정·일괄 수정을 수행하는 메타 스킬. (1) '검수해줘', '결함 찾아내줘' 요청 시, (2) '하나하나 고쳐줘', '결함 수정' 요청 시, (3) 검수 보고서 docx 기반 후속 수정 작업, (4) 새 결함 발견 시 추적 시작, (5) 'defect-triage 시작', '결함 트리아지' 요청 시. 본 시스템에서 발견한 결함을 6개 영역(SCHEMA/SHARED/ORCH/DATA/WRITE/HWPX)으로 분류하고 35개 정책 SoR(decisions.md, P-001~P-035)에 따라 자동 수정한다."
---

# defect-triage — 멀티에이전트 시스템 결함 트리아지 메타 스킬

## 0. 한눈에 보기

- **대상 시스템**: 국민권익위 의결서 멀티에이전트 시스템 v14 이후
- **결함 분류 체계**: 6개 영역 (SCHEMA / SHARED / ORCH / DATA / WRITE / HWPX)
- **정책 SoR**: `_work/defect_triage/decisions.md` (P-001 ~ P-035)
- **추적 SoR**: `_work/defect_triage/defect_tracker.json`
- **수정 이력**: `_work/defect_triage/fix_log.md`
- **중간 보고**: `_work/defect_triage/progress_report.md`
- **오케스트레이터**: `defect-triage-orchestrator`
- **fixer**: 6명 (영역별)
- **공유 지원**: 4명 (state-verifier / decision-assistant / regression-verifier / fix-log-keeper)

---

## 1. 시스템 개요 — 6단계 사이클

각 결함은 다음 6단계 사이클을 통해 처리된다.

```
[1] 현재 상태 확인 (state-verifier)
      ↓ 결함이 여전히 유효한가?
[2] 의존성 검사 (orchestrator)
      ↓ 선행 결함이 남아 있는가?
[3] 의사결정 (decision-assistant)
      ↓ decisions.md에 적용 정책이 있는가?
      ↓ 없으면 사용자에게 옵션 제시 → decisions.md에 SoR 추가
[4] 수정 실행 (영역별 fixer)
      ↓ Read → 수정 → Read 재검증
[5] 회귀 검증 (regression-verifier)
      ↓ ast.parse / --help 확인 / grep 잔존 0건
[6] 기록 (fix-log-keeper)
      ↓ fix_log.md 한 줄 append
      ↓ defect_tracker.json status 갱신
      ↓ progress_report.md 라운드 보고 (5~10건마다)
```

---

## 2. 에이전트 팀 구성표 (11명)

| 분류 | 이름 | 역할 |
|---|---|---|
| **오케스트레이터** | `defect-triage-orchestrator` | 결함 목록 로딩, 의존성 분석, 영역별 fixer dispatch, 사용자 의사결정 분기, 중간 보고 |
| **fixer (6명)** | `schema-fixer` | SCHEMA 영역 (스키마·경로·컨벤션) |
| | `shared-fixer` | SHARED 영역 (provenance/hp_memo/잠금) |
| | `orch-fixer` | ORCH 영역 (오케스트레이션·통신) |
| | `data-fixer` | DATA 영역 (자료/리서치) |
| | `write-fixer` | WRITE 영역 (작성/수정/리뷰/팩트체크) |
| | `hwpx-fixer` | HWPX 영역 (변환/렌더/체커) |
| **공유 지원 (4명)** | `state-verifier` | 결함의 현재 유효성 확인 |
| | `decision-assistant` | 정책 SoR 매칭 + 미정 항목 사용자 옵션 제시 |
| | `regression-verifier` | 수정 후 회귀 검증 |
| | `fix-log-keeper` | fix_log.md / defect_tracker.json 갱신 |

---

## 3. Phase A/B/C 워크플로우

### Phase A — 정책 일괄 결정 (1회성)

1. 검수 보고서(docx) 또는 결함 목록(JSON) 로딩.
2. 정책 의사결정이 필요한 항목을 추출 → 30개 정책 카드 생성.
3. 사용자 일괄 결정 → `decisions.md` 확정 (SoR).
4. 정책 ↔ 결함 매핑표를 `decisions.md` 말미에 기록.

**산출물**: `_work/defect_triage/decisions.md`, `_work/defect_triage/policy_items.json`

### Phase B — 영역별 일괄 수정

처리 순서는 **토폴로지 정렬** 기반:

```
SCHEMA  →  SHARED  →  ORCH  →  DATA + WRITE (병렬)  →  HWPX
```

각 영역은 5~10건씩 라운드 단위로 처리하며, 라운드 종료마다 `progress_report.md`에 중간 보고를 append한다.

**산출물**: 각 영역의 코드/문서 수정, `fix_log.md` 라인 누적

### Phase C — 재사용 자산 저장 (본 스킬 자체)

수정 완료 후, 다음 세션에서 재사용 가능한 형태로 자산을 보존한다.

- `.claude/skills/defect-triage/SKILL.md` (본 파일)
- `.claude/agents/defect-triage-orchestrator.md` 및 fixer/지원 에이전트 정의
- `_work/defect_triage/helper_catalog.md` (신설 헬퍼 카탈로그)
- 루트 `CLAUDE.md`에 하네스 포인터

---

## 4. 토폴로지 정렬 처리 순서

각 영역은 다음 영역의 입력이 되므로 순서를 엄수한다.

| 단계 | 영역 | 이유 |
|---|---|---|
| 1 | **SCHEMA** | 키 이름·enum·경로 SoR를 먼저 통일해야 후속 fixer가 일관된 스키마로 작업 가능 |
| 2 | **SHARED** | provenance/hp_memo/잠금 등 공유 모듈은 모든 도메인이 의존 |
| 3 | **ORCH** | 오케스트레이터/dispatcher가 영역간 chain 책임 |
| 4 | **DATA + WRITE** | 자료(DATA)와 본문(WRITE)은 상호 독립 → 병렬 가능 |
| 5 | **HWPX** | 변환·렌더·체커는 모든 입력이 확정된 후 수행 |

---

## 5. 정책 SoR — decisions.md 30건 요약

| ID | 카테고리 | 핵심 결정 |
|---|---|---|
| P-001 | schema | trust_level 4등급 통일 (verified/primary/secondary/tertiary) |
| P-002 | schema | `definition_xml` 키 통일 |
| P-003 | schema | id 기반 매칭 표준화, json_path 폐기 |
| P-004 | state | `promote_chapter_status.py` 신설로 강제 전이 |
| P-005 | schema | dispatcher 6값 enum 통일 |
| P-006 | tool | portalocker 우선 + OS-native fallback |
| P-007 | model | 단순/형식 = sonnet-4-6, 복잡/판단 = opus-4-7 |
| P-008 | threshold | revision 최대 3회 + 강제 사용자 결정 |
| P-009 | schema | `paragraph.provenance[]` 단일 SoR |
| P-010 | permission | 거부 시 keep + tertiary 강등 |
| P-011 | permission | 자료분석가 1차 추출, 리서처 검증·단독 처리 |
| P-012 | permission | chart_candidates는 그래퍼 단독 |
| P-013 | tool | 전 도구 `--report-dir` 통일 |
| P-014 | policy | HTTPS 우선 + `--allow-http` 강제 |
| P-015 | tool | `--auto-install` 옵션화 + XML fallback |
| P-016 | schema | enum 엄격 `approve/skip/defer` |
| P-017 | threshold | evidence_excerpt 400자 + truncate + 원본 보존 |
| P-018 | tool | atomic write + ms event_id |
| P-019 | schema | `source_copy_inventory.md` 분리 |
| P-020 | schema | 작성 시점 결정 (notes/system_notes) |
| P-021 | schema | summary 6키 표준 |
| P-022 | policy | korean-law MCP 미연결 시 정부 사이트 fallback |
| P-023 | permission | `hp_memo_skill.md` 단일 SoR, provenance 강제 라우팅 |
| P-024 | permission | 수정자 적용 + 오케스트레이터 기록 |
| P-025 | policy | `ssot_merged.json` 우선 |
| P-026 | schema | 최초 등장 우선 (appendices/meta) |
| P-027 | tool | context_bridge derivative view 통합 확장 |
| P-028 | policy | 한글 식별자 전면 지원 |
| P-029 | schema | role 키 전체 SoR 표 명세 |
| P-030 | policy | 사용자 우선 + 위반 시 경고 |
| P-031 | policy | 스타일러 입력 = `보고서서식/`만 (입력 경로 분리) |
| P-032 | tool | spacing 사전 검증 (`validate_spacing.py`, 컨버터 호출 직전) |
| P-033 | tool | 렌더링 기본 가동 + 의존성 누락 시 1회 사용자 질의 (P-015 보완) |
| P-034 | tool | 렌더링 5개 시각 체크리스트 자동 보고 (`validate_render_output.py`) |
| P-035 | state | 시각 결함 자동 재빌드·재검수 사이클 (`render_quality_round` 상태) |

전체 표는 `_work/defect_triage/decisions.md` 참조.

---

## 6. 신설 헬퍼 카탈로그

**99_tools/ 신설 헬퍼 7개**:
- `promote_chapter_status.py` — 챕터 상태 강제 전이 (P-004)
- `migrate_notes_to_provenance.py` — notes→provenance[] 마이그레이션 (P-009)
- `migrate_jsonpath_to_id.py` — json_path→id 기반 패치 마이그레이션 (P-003)
- `load_ssot.py` — SSOT 공통 로더 (P-025)
- `normalize_provenance_routing.py` — provenance 강제 라우팅 (P-023)
- `verify_role_mapping.py` — role/charPr/paraPr 매핑 SoR 검증 (P-029)
- `validate_decisions_ledger.py` — decisions.md ↔ 코드 정합성 검증

**99_tools/ 변경 헬퍼들의 신규 CLI 옵션** (P-013 통일):
- 모든 보고서 생성 도구에 `--report-dir` 인자 통일
- `--allow-http` 플래그 (P-014)
- `--auto-install` 옵션 (P-015)
- `--max-summary-len N` (P-021)
- `--round-count N` (P-008)

**인라인 헬퍼 30+**: `_os_lock/_os_unlock`, `_file_lock`, `_atomic_write_json`, `_build_event_id`, `_canonicalize_trust`, `_TRUST_ORDER`, `_KIND_DEFAULT_SEVERITY`, `_style_hint_to_role`, `_ensure_role_style_dynamic`, `_TRUST_LEVEL_COLORS`, `_worst_trust_color`, `_validate_provenance_against_ssot`, `_load_ssot_merged_for_validation`, `_normalize_deadline_phase`, `_kind_label` 등 — 자세한 목록은 `_work/defect_triage/helper_catalog.md` 참조.

---

## 7. 진행 추적

### 7.1 `defect_tracker.json`

각 결함의 상태를 추적하는 SoR. 핵심 필드:

```json
{
  "defect_id": "SCHEMA-001",
  "severity": "중간",
  "domain": "SCHEMA",
  "applied_policies": ["P-013"],
  "status": "fixed",
  "round": 1,
  "fixed_at": "2026-05-27T11:05:00",
  "files_changed": ["..."],
  "verification": "OK"
}
```

상태: `open` → `in_progress` → `fixed` → `verified` → `closed`.

### 7.2 `fix_log.md`

표 형식 한 줄 누적:
```
| 시각 | 결함 ID | 심각도 | 변경 파일 | 요약 | 검증 |
```

### 7.3 `progress_report.md`

5~10건 단위 중간 보고. 라운드별 통계 + 결함별 처리 상태 + 후속 영역 위임 TODO.

---

## 8. 재실행 가이드

### 8.1 새 결함이 추가됐을 때

1. 사용자가 docx 검수 보고서 또는 결함 목록을 제공.
2. 오케스트레이터가 `defect_tracker.json`에 새 결함을 append (status=open).
3. 결함 영역에 맞는 fixer 호출.
4. 새 결함이 기존 정책(P-001~P-035)으로 처리 불가하면 `decision-assistant` 호출 → 사용자 옵션 제시 → `decisions.md`에 P-036 추가 (P-031~P-035는 이미 사용됨: 입력 경로 분리·spacing 사전 검증·렌더링 기본 가동·5개 시각 체크리스트·재빌드 사이클).

### 8.2 특정 영역만 재처리할 때

```
사용자: /defect-triage SHARED 영역만 재검증해줘
→ 오케스트레이터가 defect_tracker.json에서 domain=SHARED, status!=closed 결함 조회
→ shared-fixer dispatch
```

### 8.3 검증만 실행할 때

```
사용자: /defect-triage 검증만 돌려줘
→ regression-verifier 호출
→ defect_tracker.json의 모든 fixed 항목에 대해
   - ast.parse 코드 정합성
   - --help 출력 정합성
   - grep 잔존 0건 확인
   - decisions.md ↔ 코드 정합성 (validate_decisions_ledger.py)
```

### 8.4 새로운 검수 사이클 시작

```
사용자: /defect-triage 시작
→ 오케스트레이터가 다음을 확인:
   1) _work/defect_triage/ 폴더 존재?
   2) decisions.md 존재? → 없으면 Phase A
   3) defect_tracker.json status별 카운트
   4) 미처리 결함 있으면 Phase B 재개
   5) 모두 closed면 Phase C 자산 점검
```

---

## 9. 호출 컨벤션

### 9.1 사용자 트리거 예시

- "결함 검수해줘" → Phase A 시작
- "결함 하나하나 고쳐줘" → Phase B 시작 (다음 영역)
- "v15 검수 보고서로 트리아지 돌려줘" → Phase A부터 재시작
- "SHARED-057만 다시 확인해줘" → state-verifier → 필요 시 shared-fixer

### 9.2 fixer 호출 인터페이스

오케스트레이터는 각 fixer를 다음 컨텍스트로 호출한다:
- 결함 ID 목록 (라운드 단위 5~10건)
- 적용 정책 ID 목록 (decisions.md 참조)
- 작업 디렉터리: `_work/defect_triage/`
- 기록 헬퍼: `fix_log.md`에 작업 종료 직후 append

각 fixer는 작업 종료 시 `fix-log-keeper`에게 라인을 전달하고, `state-verifier`에게 status 갱신을 요청한다.

---

## 10. 산출물 위치 요약

| 자산 | 절대경로 |
|---|---|
| 메타 스킬 본문 | `.claude/skills/defect-triage/SKILL.md` |
| 오케스트레이터 정의 | `.claude/agents/defect-triage-orchestrator.md` |
| 영역 fixer 정의 | `.claude/agents/{schema,shared,orch,data,write,hwpx}-fixer.md` |
| 공유 지원 에이전트 정의 | `.claude/agents/{state-verifier,decision-assistant,regression-verifier,fix-log-keeper}.md` |
| 정책 SoR | `_work/defect_triage/decisions.md` |
| 결함 추적 | `_work/defect_triage/defect_tracker.json` |
| 수정 이력 | `_work/defect_triage/fix_log.md` |
| 라운드 보고 | `_work/defect_triage/progress_report.md` |
| 헬퍼 카탈로그 | `_work/defect_triage/helper_catalog.md` |
| 정책 항목 | `_work/defect_triage/policy_items.json` |
| 하네스 포인터 | `CLAUDE.md` |

---

## 11. 핵심 원칙

1. **decisions.md = SoR**. 모든 fixer는 정책을 직접 결정하지 않으며, decisions.md를 참조한다.
2. **Read → 수정 → Read 재검증**. 모든 수정 전후 파일을 읽어 차이를 확인한다.
3. **라운드 5~10건**. 너무 많이 일괄 처리하지 않는다. 라운드 종료 시 중간 보고.
4. **회귀 검증 의무**. 코드 변경은 `ast.parse OK`, CLI 변경은 `--help` 출력 확인.
5. **사용자 우선** (P-030). 가이드라인보다 사용자 명시 결정을 우선하되 위반 시 경고 로그.
6. **새 결함은 추적**. defect_tracker.json에 등록되지 않은 결함은 처리하지 않는다.
