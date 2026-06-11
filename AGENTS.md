# AGENTS.md — 멀티에이전트 의결서 작성 시스템 v14 (Codex CLI 적응판)

본 파일은 **OpenAI Codex CLI**가 세션 시작 시 자동으로 로딩하는 최상위 지침입니다. (Claude Code의 `CLAUDE.md` 대응)

---

## 0. 시스템 개요

- **목적**: 국민권익위원회 의결서 자동 작성 멀티에이전트 시스템 (HWPX 한컴오피스 호환).
- **작동 환경**: Codex CLI (2026년 4월 GPT-5.5 출시 기준) — `~/.codex/` 또는 프로젝트 `.codex/config.toml`에 정의된 subagent 모델 기반.
- **모델 요건**: 핵심 에이전트는 `gpt-5.5` 이상 필요 (이전 모델은 본 워크플로의 길이·정밀 판단 요구를 만족하지 못함).
- **하위 워크플로 2종**:
  - **A. 보고서 작성** — 통합 오케스트레이터 + 11명 (스타일러/자료분석가/리서처/플래너/작성자/수정자/리뷰어/팩트체커/컨버터/그래퍼/체커).
  - **B. defect-triage** — defect-triage-orchestrator + 10명 (schema/shared/orch/data/write/hwpx-fixer + state-verifier/decision-assistant/regression-verifier/fix-log-keeper).
- **총 23명**의 subagent가 `.codex/config.toml` `[agents.<name>]`로 정의됨.

> 본 폴더는 **Claude Code 버전 `멀티에이전트_v14_dist`의 Codex CLI 적응판**입니다. 원본 Claude 자산은 `.claude_archive/`에 보존되어 있습니다.

**`.claude_archive/`**: Claude Code 버전의 자산 보존 폴더. Codex CLI는 본 폴더의 frontmatter/Claude 도구 표기를 자동 인식하지 않지만, **`.codex/config.toml`의 `instructions_file = ".claude_archive/agents/*.md"`로 명시 참조하여 defect-triage 11명의 본문 instructions를 활용한다.** 즉 "자동 로딩 없음, 명시 참조 있음".

---

## 1. 23명 subagent 매핑

### 1.1 보고서 작성 워크플로 (12명)

| # | subagent | 모델 (P-007) | 역할 한 줄 요약 | 정의 파일 |
|---|---|---|---|---|
| 0 | `orchestrator` | gpt-5.5 (high) | 전체 목표·순서·재작업 판단, grill_me 인터뷰, 챕터 게이트 | `01_Agent설정/00_통합오케스트레이터/Agent.md` |
| sty | `styler` | gpt-5.4 (medium) | `보고서서식/` HWPX 분석 → `*_style.json` 생성 (P-031) | `01_Agent설정/00_스타일러/Agent.md` |
| 1 | `analyst` | gpt-5.5 | `00_sources/` 원천자료 → `source_inventory.json` + SSOT 후보 | `01_Agent설정/01_자료분석가/Agent.md` |
| 1b | `researcher` | gpt-5.5 | 법령·정부자료·통계·언론보도 외부 1차 출처 수집 | `01_Agent설정/01b_리서처/Agent.md` |
| 2 | `planner` | gpt-5.5 | 목차·장별 지시서·SSOT 스키마·리서치 요청 일괄 | `01_Agent설정/02_플래너/Agent.md` |
| 3 | `writer` | gpt-5.5 | 챕터별 JSON 초안 작성 (`draft_chXX_*.json`) | `01_Agent설정/03_작성자/Agent.md` |
| 4 | `reviser` | gpt-5.5 | 행정 문체 정제 (`revised_chXX_*.json`) | `01_Agent설정/04_수정자/Agent.md` |
| 5 | `reviewer` | gpt-5.5 | 계획 준수·논리 구조·필수 항목 검토 | `01_Agent설정/05_리뷰어/Agent.md` |
| 6 | `factchecker` | gpt-5.5 | SSOT 1:1 대조 (수치·날짜·법령·고유명사) | `01_Agent설정/06_팩트체커/Agent.md` |
| 7 | `converter` | gpt-5.4 (medium) | 검증 완료 JSON → HWPX 변환 (`generate_hwpx.py`) | `01_Agent설정/07_컨버터/Agent.md` |
| 8 | `grapher` | gpt-5.5 | 표 장식·차트 후보·PPT/PNG 생성 (`build_chart_pptx.py`) | `01_Agent설정/08_그래퍼/Agent.md` |
| 9 | `checker` | gpt-5.4 (medium) | HWPX 렌더링·5개 시각 체크리스트·단락 품질 검수 | `01_Agent설정/09_체커/Agent.md` |

### 1.2 defect-triage 워크플로 (11명)

| # | subagent | 모델 (P-007) | 역할 | 정의 파일 |
|---|---|---|---|---|
| dt-0 | `defect-triage-orchestrator` | gpt-5.5 (high) | 결함 로딩·의존성 분석·영역 fixer dispatch | `.claude_archive/agents/defect-triage-orchestrator.md` |
| dt-1 | `schema-fixer` | gpt-5.5 | SCHEMA 영역 (스키마·경로·컨벤션) | `.claude_archive/agents/schema-fixer.md` |
| dt-2 | `shared-fixer` | gpt-5.5 | SHARED 영역 (provenance/hp_memo/잠금) | `.claude_archive/agents/shared-fixer.md` |
| dt-3 | `orch-fixer` | gpt-5.5 | ORCH 영역 (오케스트레이션·통신) | `.claude_archive/agents/orch-fixer.md` |
| dt-4 | `data-fixer` | gpt-5.5 | DATA 영역 (자료분석가·리서처) | `.claude_archive/agents/data-fixer.md` |
| dt-5 | `write-fixer` | gpt-5.5 | WRITE 영역 (작성/수정/리뷰/팩트체크) | `.claude_archive/agents/write-fixer.md` |
| dt-6 | `hwpx-fixer` | gpt-5.5 | HWPX 영역 (변환/렌더/체커) | `.claude_archive/agents/hwpx-fixer.md` |
| dt-7 | `state-verifier` | gpt-5.4 (medium) | 결함의 현재 유효성 확인 | `.claude_archive/agents/state-verifier.md` |
| dt-8 | `decision-assistant` | gpt-5.5 | 정책 SoR 매칭·사용자 옵션 제시 | `.claude_archive/agents/decision-assistant.md` |
| dt-9 | `regression-verifier` | gpt-5.4 (medium) | 수정 후 회귀 검증 (`ast.parse`, `--help`, grep) | `.claude_archive/agents/regression-verifier.md` |
| dt-10 | `fix-log-keeper` | gpt-5.4 (medium) | `fix_log.md` / `defect_tracker.json` 갱신 | `.claude_archive/agents/fix-log-keeper.md` |

### 1.3 모델 매핑 원칙 (P-007 SoR)

- **`gpt-5.5`**: 판단·계획·글쓰기·리뷰·팩트체크·그래프 해석 등 맥락 이해와 품질 판단이 중요한 역할.
- **`gpt-5.4`**: 컨버터·체커·로그키퍼·회귀검증·상태확인처럼 명세 기반·구조화 처리가 중심인 역할.
- 오케스트레이터·트리아지 오케스트레이터는 `model_reasoning_effort = "high"` 권장.

---

## 2. 통신 규약 — 3개 채널

### 2.1 채널 A — 파일 기반 (산출물)

각 subagent는 자기 산출물을 정해진 경로에 JSON/MD로 저장. 다른 subagent가 같은 경로를 read. 직접 수정 금지.

```
<보고서폴더>/
  00_sources/             ← 사용자 원천자료 + _external/ (리서처 수집)
  01_requirements/        ← grill_me 결정·사용자 QA 로그
  02_agent_notes/         ← SSOT·메타·context_bridge·통신 로그·스타일러
  03_chapter_drafts/      ← 작성자 draft + 수정자 revised
  04_reviews/             ← 리뷰어·팩트체커·체커 검수
  05_final/               ← 최종 HWPX·JSON·렌더링·차트
```

산출물 파일명 컨벤션은 `Agent.md §6.6.1` 참조 (47종 표).

### 2.2 채널 B — 메시지 기반 (`agent_messages.jsonl`)

모든 subagent의 입력 수신·출력 송신·결정 사유를 단일 공용 JSONL에 append.

- **경로**: `<보고서폴더>/02_agent_notes/agent_messages.jsonl`
- **호출 방법 (의무 — MISC-003 SoR)**: 직접 file append 금지. 반드시 헬퍼 사용:
  ```bash
  python 99_tools/append_agent_message.py \
      --report-dir <보고서폴더> \
      --from <에이전트명> --to <대상> \
      --kind deliverable|request|decision|warning|error|user_question|user_answer \
      --subject "..." \
      --ref-file 02_agent_notes/...
  ```
- **이벤트 스키마**: `Agent.md §6.5.2` 참조 (ts/from/to/kind/subject/refs/summary/decision_basis/event_id).
- **헬퍼는 `portalocker` + OS-native fallback (msvcrt/fcntl) 자동 적용** (P-006 SoR).

### 2.3 채널 C — 사용자 게이트 (자유 텍스트 대화)

**Codex CLI는 Claude Code의 `AskUserQuestion` 구조화 UI를 제공하지 않음.** 따라서 사용자 질의는 모두 **평문 자연어 대화**로 수행:

- 오케스트레이터가 사용자에게 질문 → Codex CLI 대화 창에 한국어 평문으로 출력.
- 사용자가 자유 텍스트로 답변 → 오케스트레이터가 답변 해석 후 `01_requirements/user_qa_log.md`에 기록 + `agent_messages.jsonl`에 `kind: user_answer` 이벤트 append.
- **묶음 질의**: grill_me 12항목처럼 연관 질문은 한 메시지에 4개까지 묶어 제시 가능 (단, 셋업 단계와 본문 단계는 섞지 않음).
- **헬퍼 코드 안의 "AskUserQuestion" 문구**: stderr 안내 메시지일 뿐 Claude API 호출이 아니므로 Codex 환경에서도 작동. 오케스트레이터가 해당 stderr를 보고 평문 질의를 발의함.

### 2.3 사용자 게이트 평문 변환 표준 (P-031 호환)

Codex CLI는 AskUserQuestion 구조화 UI를 지원하지 않으므로, 모든 사용자 게이트는 다음 양식으로 평문 출력해야 한다:

```
질문: <명확한 한 줄 질문>
(1) <옵션 1 라벨> — <짧은 설명> ★      ← ★는 추천
(2) <옵션 2 라벨> — <짧은 설명>
(3) <옵션 3 라벨> — <짧은 설명>
(4) <옵션 4 라벨> — <짧은 설명, 선택>
답변: 
```

사용자 답변은 다음 절차로 정규화:
1. "1" / "(1)" / "A" / "허용" 등 다양한 표현을 옵션 번호로 매핑
2. 매칭 실패 시 재질의 (라벨 명시 또는 번호만 입력 요청)
3. 정규화된 답변을 `01_requirements/user_qa_log.md`에 1행 append
4. `agent_messages.jsonl`에 `kind=user_answer` 이벤트 1건 발행 (`append_agent_message.py`)

#### 게이트별 평문 예시

**grill_me 12+1항목** → `grill_me.md` 참조 (전체 평문 양식 수록)

**챕터 검수**:
```
질문: ch01 「추진 개요」 초안 검수
(1) 승인 ★
(2) 거절 — 사유: 
(3) 더 많은 정보 필요
답변: 
```

**portalocker 1회 질의 (P-006)**:
```
질문: portalocker 미설치 감지. 설치 동의?
(1) 설치 — pip install portalocker (권장) ★
(2) OS-native fallback 사용 — msvcrt/fcntl (Windows/POSIX 자동)
(3) 작업 중단
답변: 
```

**렌더링 의존성 (P-033)**:
```
질문: 누락 패키지 [rhwp-python, pymupdf, pillow]. 설치 동의?
(1) 설치 — pip install rhwp-python pymupdf pillow ★
(2) XML fallback — 페이지 시각 검수 제한
(3) 작업 중단
답변: 
```

**max 3회 도달 (P-008)**:
```
질문: revision_requested 3회 도달. 어떻게 처리?
(1) 승인 — 현재 본문 그대로 진행
(2) 반려 — 챕터 작성 중단
(3) 연장 — 라운드 4~5 추가 허용 (사유 필요) ★
답변: 
```

**chart_decision (그래퍼 1차 pass)**:
```
질문: 차트 후보 N건 발견. 결정?
(1) approve — 모두 차트화 ★
(2) skip — 모두 표 유지
(3) defer — 다음 라운드 보류
(4) 개별 결정 — chart_id별로 명시
답변: 
```

---

## 3. 정책 SoR (P-001 ~ P-035) — 인라인 요약

원본은 `.claude_archive/skills/defect-triage/SKILL.md §5` 또는 `_work/defect_triage/decisions.md` (트리아지 진행 시 생성).

| ID | 카테고리 | 핵심 결정 |
|---|---|---|
| P-001 | schema | `trust_level` 4등급 (verified/primary/secondary/tertiary) |
| P-002 | schema | `definition_xml` 키 통일 |
| P-003 | schema | id 기반 매칭, json_path 폐기 |
| P-004 | state | `promote_chapter_status.py` 강제 전이 |
| P-005 | schema | dispatcher 6값 enum 통일 |
| P-006 | tool | `portalocker` 우선 + OS-native fallback |
| P-007 | model | 단순 = `gpt-5.4`, 복잡 = `gpt-5.5` (Codex), Claude는 sonnet-4-6 / opus-4-7 |
| P-008 | threshold | revision 최대 3회 + 강제 사용자 결정 |
| P-009 | schema | `paragraph.provenance[]` 단일 SoR |
| P-010 | permission | 거부 시 keep + tertiary 강등 |
| P-011 | permission | 자료분석가 1차, 리서처 검증·단독 처리 |
| P-012 | permission | `chart_candidates`는 그래퍼 단독 |
| P-013 | tool | 전 도구 `--report-dir` 통일 |
| P-014 | policy | HTTPS 우선 + `--allow-http` 강제 |
| P-015 | tool | `--auto-install` 옵션화 + XML fallback |
| P-016 | schema | enum 엄격 `approve/skip/defer` |
| P-017 | threshold | `evidence_excerpt` 400자 + truncate + 원본 보존 |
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
| P-028 | policy | 한글 식별자 전면 지원 (`[\w가-힣]+`) |
| P-029 | schema | role 키 전체 SoR 표 명세 |
| P-030 | policy | 사용자 우선 + 위반 시 경고 |
| P-031 | policy | 스타일러 입력 = `보고서서식/`만 (자료분석가는 `00_sources/`만) |
| P-032 | tool | spacing 사전 검증 (`validate_spacing.py`) — 컨버터 호출 직전 의무 |
| P-033 | tool | 렌더링 기본 가동 + 의존성 누락 시 1회 사용자 질의 |
| P-034 | tool | 렌더링 5개 시각 체크리스트 (`validate_render_output.py`) |
| P-035 | state | 시각 결함 자동 재빌드 사이클 (`render_quality_round`, max 3회) |

---

## 4. Codex CLI 실행 가이드

### 4.1 subagent 호출 방법

Codex CLI에서 subagent를 활성화하는 방법은 3가지:

1. **명시 호출**: `/agent <name>` (예: `/agent orchestrator`) — subagent thread로 전환.
2. **자연어 dispatch**: 메인 thread에서 "`<에이전트명>` 호출해줘" 또는 "`writer` subagent에게 ch01 작성 위임" 형태로 요청 → Codex가 `[agents.<name>]` 설정을 적용한 subagent thread를 spawn.
3. **선언적 워크플로**: 오케스트레이터가 단일 thread 안에서 "다음 단계로 자료분석가 호출" 같은 단계 선언을 출력 → 사용자가 `/agent analyst`로 전환하거나, Codex의 parallel subagent workflow 모드에서 자동 dispatch.

**자연어 dispatch 실패 시 fallback**: Codex CLI가 자연어 "writer 호출"을 인식하지 못하면, 사용자가 직접 `/agent writer` 명시 호출. config.toml의 23개 subagent name은 모두 lowercase + hyphen 표기.

### 4.2 권장 진입 명령

```
/agent orchestrator
```

orchestrator subagent thread가 열리면 `01_Agent설정/00_통합오케스트레이터/Agent.md`가 자동 로딩되어 grill_me 12 필수 인터뷰부터 시작.

#### §4.2 표준 프롬프트 예시 (Codex CLI)

`/agent orchestrator` 명령 후:

```
국민권익위 의결서 「<보고서 제목>」을 작성해줘.
- 원천 자료: 00_sources/<보고서 제목>/
- HWPX 양식: 보고서서식/ (없으면 기본 스타일)

다음 순서로 진행:
1. grill_me 13항목 평문 인터뷰 (옵션 번호 명시 묶음)
2. 보고서별 작업 폴더 생성
3. /agent styler (보고서서식/에 HWPX 있을 때)
4. /agent analyst + /agent researcher + /agent planner (병렬)
5. python 99_tools/merge_external_evidence.py + update_context_bridge.py
6. /agent writer 챕터별 + 평문 검수 게이트
7. /agent reviser → /agent reviewer + /agent factchecker (병렬)
8. /agent grapher 2-pass + chart_decision 평문 확인
9. python 99_tools/validate_spacing.py → /agent converter
10. python 99_tools/render_hwpx.py → validate_render_output.py
11. P-035 재빌드 사이클 (max 3) — 위반 시 자동 회귀
12. final_report.hwpx 전달

진행해.
```

### 4.3 traces (자동 기록)

Codex CLI는 모든 prompt·tool call·subagent hand-off를 자동으로 Traces dashboard에 기록. 본 시스템의 `agent_messages.jsonl`은 **시스템 내부 통신 로그**(P-018 ms event_id 기반)로 Codex traces와 별개입니다. 두 채널을 동시 사용 권장.

---

## 5. 워크플로 2개

### A. 보고서 작성 (12명)

```
[사용자] /agent orchestrator
       ↓
[orchestrator] grill_me 12항목 인터뷰 (평문 묶음 질의)
       ↓ 보고서 제목·작업폴더 확정
[orchestrator] 보고서별 작업 폴더 생성 + 00_sources 자료 복사
       ↓
[orchestrator] 보고서서식/ HWPX 1건 이상이면 → styler 호출 (P-031)
       ↓
[병렬: analyst + researcher + planner]  (Phase 4.1)
       ↓ SSOT 후보·외부 증거·목차 동시 진행
[orchestrator] merge_external_evidence.py → ssot_merged.json (P-025)
       ↓
[orchestrator] update_context_bridge.py → context_bridge.{json,md}
       ↓
[writer] 챕터별 JSON 초안 (사용자 챕터 게이트 1건씩)
       ↓
[reviser] 행정 문체 정제
       ↓
[병렬: reviewer + factchecker]  (Phase 4.5)
       ↓ 통과 시
[grapher] 표 장식 + 차트 후보 + PPT/PNG
       ↓
[orchestrator] merge_chapter_drafts.py + validate_spacing.py (P-032) → final_report.json
       ↓
[converter] generate_hwpx.py → final_report.hwpx
       ↓
[checker] render_hwpx.py + validate_render_output.py (P-033, P-034)
       ↓ blocking 위반 있으면 → P-035 재빌드 사이클 (max 3회)
[사용자] 최종 산출물 검수
```

### B. defect-triage (11명)

```
[사용자] /agent defect-triage-orchestrator
       ↓
[Phase A] 정책 일괄 결정
  - 검수 보고서(docx) 또는 결함 목록(JSON) 로딩
  - decision-assistant: 사용자 옵션 제시 → decisions.md 확정
       ↓
[Phase B] 토폴로지 정렬 일괄 수정
  SCHEMA → SHARED → ORCH → DATA + WRITE (병렬) → HWPX
  각 영역: state-verifier → fixer → regression-verifier → fix-log-keeper
       ↓
[Phase C] 재사용 자산 보존
  - .claude_archive/skills/defect-triage/SKILL.md (본 폴더에서는 archive 참조용)
  - _work/defect_triage/helper_catalog.md 갱신
```

---

## 6. Python 헬퍼 17~20종 (마이그레이션·검증 헬퍼 포함) 호출 (그대로 사용)

모든 헬퍼는 Codex CLI 환경에서도 **변경 없이 작동**합니다 (Python 3.10+ 표준 라이브러리 + argparse CLI).

> **표 행 수 = 20종** (운영 기본 17종 + `migrate_notes_to_provenance.py` 1회 마이그레이션 + `validate_spacing.py`·`validate_render_output.py` 검증 헬퍼 + `verify_agent_registry.py` 신설). 운영 환경에 따라 17~20종을 선택 사용한다.

**Codex CLI에서 "dispatcher" = `orchestrator` subagent**. 모든 헬퍼 자동 chain의 호출 주체는 orchestrator instructions가 명시 호출한다. dispatcher라는 별도 에이전트는 없다.

| 헬퍼 | 호출자 | 용도 |
|---|---|---|
| `append_agent_message.py` | 전 에이전트 | `agent_messages.jsonl` 안전 append (P-006/P-018) |
| `apply_corrections.py` | 수정자 | factcheck 정정 권고 적용 (P-024) |
| `build_chart_pptx.py` | 그래퍼 | PPT 스켈레톤 생성 |
| `check_converter_args.py` | 컨버터 직전 | 인자 검증 |
| `diff_chapters.py` | 오케스트레이터 | draft↔revised diff |
| `dispatch_research_requests.py` | 오케스트레이터 | 리서처 일괄 dispatch |
| `fetch_kosis.py` | 리서처 | KOSIS V1/V3 API (HTTPS 우선) |
| `fetch_public_source.py` | 리서처 | 외부 URL + SHA256 + 캐시 |
| `load_ssot.py` | 작성자/수정자/팩트체커 | ssot_merged 우선 + fallback (P-025) |
| `merge_chapter_drafts.py` | 오케스트레이터 (컨버터 직전) | 챕터 통합 → `final_report.json` |
| `merge_external_evidence.py` | 오케스트레이터 (리서처 후) | analyst + external → ssot_merged |
| `migrate_notes_to_provenance.py` | 1회 마이그레이션 | notes → provenance[] (P-009) |
| `promote_chapter_status.py` | 오케스트레이터 | user_review_status 전이 (P-004/P-008/P-035) |
| `render_hwpx.py` | 체커 | HWPX → PDF/PNG (P-033) |
| `update_context_bridge.py` | 오케스트레이터 (chain) | derivative view 재생성 (P-027) |
| `validate_analyst_inventory.py` | 자료분석가 종료 시 | §1~§3 자동 검증 |
| `validate_render_output.py` | 체커 | 5개 시각 체크리스트 (P-034) |
| `validate_spacing.py` | 컨버터 호출 직전 | paraPr/charPr 사전 검증 (P-032) |
| `verify_sums.py` | 팩트체커 | 표 합계·단위 검산 |
| `verify_agent_registry.py` | 오케스트레이터 (운영 시작 시 1회) | config.toml ↔ AGENTS.md 23명 이름 일치 검증 |

CLI 인자 표준 (P-013): 전 헬퍼가 `--report-dir <보고서폴더>`를 공통 인자로 사용. 일부 헬퍼는 `--allow-http` (P-014) / `--auto-install` (P-015) / `--max-summary-len 200` (P-021) / `--round-count N` (P-008) 옵션 지원.

---

## 7. 핵심 원칙

1. **Subagents 모드 전용** — Team agents 모드 시도 금지. 각 subagent는 독립 thread에서 실행되며 자신의 `instructions_file`만 읽음.
2. **에이전트 간 직접 통신 금지** — 모든 hand-off는 채널 A(파일) + 채널 B(`agent_messages.jsonl`)를 통해. subagent A가 subagent B의 산출물을 직접 수정하지 않음.
3. **사용자 게이트는 자유 텍스트** — Codex는 `AskUserQuestion` 구조화 UI 없음. 모든 결정 게이트는 오케스트레이터가 평문 질의 → 사용자 평문 답변.
4. **SSOT 우선** (P-025) — 모든 본문 작성·검증은 `ssot_merged.json` (없으면 `analyst_ssot_candidates.json` fallback).
5. **`보고서서식/` 입력 경로 분리** (P-031) — 자료분석가는 `00_sources/`만, 스타일러는 `보고서서식/`만.
6. **읽기-수정-재읽기** — 모든 헬퍼·fixer는 변경 전후 파일을 read하여 차이를 확인.
7. **사용자 결정 우선** (P-030) — 가이드라인과 충돌하면 사용자 결정 우선 + `warning` 이벤트 기록.

---

## 8. Codex CLI 한계 (잔존 제약)

| 항목 | Claude Code | Codex CLI | 회피 방법 |
|---|---|---|---|
| 사용자 질의 UI | `AskUserQuestion` (구조화 다중 선택) | 평문 자연어만 | 오케스트레이터가 옵션을 평문으로 명시. 사용자 답변을 정규화 후 `user_qa_log.md`에 기록. |
| 태스크 관리 | `TaskCreate`/`TaskUpdate` | Codex Tasks (다른 인터페이스) | Codex Tasks가 있으면 사용. 없으면 `02_agent_notes/orchestrator_todo.md`로 평문 추적. |
| 에이전트 정의 자동 로딩 | `.claude/agents/*.md` (frontmatter name/description) | `[agents.<name>]` in `.codex/config.toml` | 본 폴더의 `.codex/config.toml`이 23명 정의. `.claude_archive/`는 참고용으로만. |
| 스킬 자동 트리거 | `.claude/skills/<name>/SKILL.md` description 매칭 | 미지원 (수동 호출) | 정책 SoR은 본 `AGENTS.md` §3에 인라인. defect-triage는 `/agent defect-triage-orchestrator`로 명시 호출. |
| MCP 서버 통합 | 양호 (자동 발견) | 양호 (`mcp_servers` 명시) | `01b_리서처`가 korean-law MCP 사용 시 `[agents.researcher.mcp_servers]` 명시 (선택). |
| Hooks (settings.json) | 자동 실행 | 미지원 또는 다른 형식 | 본 시스템은 hooks 없음. `99_tools/` 헬퍼를 명시 호출. |
| 헬퍼 코드의 "AskUserQuestion" 문구 | 클라이언트가 실제 UI 발의 | stderr 안내만 (UI 없음) | 오케스트레이터가 stderr 감지 후 평문 질의를 발의. 동작 동등. |
| `WebFetch(url, prompt)` | Claude 내장 도구 | Codex 내장 web tool 또는 헬퍼 | `python 99_tools/fetch_public_source.py --url <URL> --source-id <id>` |
| `WebSearch(query)` | Claude 내장 도구 | Codex 내장 search tool 또는 MCP | korean-law MCP (법령) / KOSIS API (통계) / Codex web search 빌드 의존 |

**제거된 자산**: `CLAUDE.md`, `user_prompt.txt`, `.claude/` (→ `.claude_archive/`로 rename되어 참고용 보존).

---

## 9. 첫 실행 시 환경 점검 (사용자 1회)

Codex CLI에서 본 폴더 진입 직후 다음 항목을 확인하세요.

1. **Python 3.10+ 확인**: `python --version`
2. **권장 의존성 설치**: `pip install -r requirements.txt` (특히 `portalocker`)
3. **Windows 콘솔 UTF-8**: `chcp 65001; $env:PYTHONUTF8="1"; $env:PYTHONIOENCODING="utf-8"`
4. **KOSIS_API_KEY** (리서처 통계 사용 시): `99_tools/KOSIS_SETUP.md` 참조 → 환경변수 설정
5. **LibreOffice** (체커 렌더링 권장): 미설치 시 XML fallback 동작 (P-015/P-033)
6. **23명 subagent 등록 확인**: `cat .codex/config.toml` 또는 `/agent list` (Codex CLI 명령)

---

## 10. 시스템 흐름 다이어그램

`에이전트_통신_흐름도.html`을 브라우저에서 열면 Mermaid 8종 다이어그램 + 통신 매트릭스 + 정책 SoR 35종 + 다른 AI 사용 가이드 확인 가능. (Claude Code 원본과 동일 — Codex에서도 그대로 사용)

---

## 11. 변경 이력

| 날짜 | 변경 | 사유 |
|---|---|---|
| 2026-05-27 | Codex CLI 적응판 초기 구성. `CLAUDE.md` → `AGENTS.md` 대체, `.claude/` → `.claude_archive/` rename, `.codex/config.toml` 23명 등록, `README_CODEX.md` 신설 | GPT-5.5 출시(2026-04) 후 Codex CLI 환경 지원 요청 |

### 법령박스 / 사례박스 블록 계약 (v15+)

작성자 `sections[].boxes[]=[{type:"law"|"case", title, body, source}]` → 컨버터 `07_컨버터/scripts/box_render.py`가
부유 표 박스로 렌더. 프레임 정의는 `inject_box_frames`가 header.xml 끝에 추가 후 **목록 순번**으로 참조(LibreOffice 호환).
골격은 스타일러 `box_templates.json`(`보고서서식/박스/`) 우선, 없으면 빌트인 `box_templates_default.json`.
