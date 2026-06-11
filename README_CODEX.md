# README_CODEX — 멀티에이전트 의결서 작성 시스템 v14 (Codex CLI 적응판)

본 폴더는 **OpenAI Codex CLI** 환경에서 사용하는 국민권익위 의결서 멀티에이전트 시스템입니다. Claude Code 원본(`멀티에이전트_v14_dist`)을 Codex CLI 사양으로 변환한 판입니다.

> 시스템 개요·정책 SoR·통신 규약 등은 `AGENTS.md`(루트)를 참조하세요. Codex CLI가 세션 시작 시 자동 로딩합니다.

---

## 0. 사전 요구사항

| 항목 | 요구 사항 | 비고 |
|---|---|---|
| Codex CLI | 2026년 4월 GPT-5.5 출시 빌드 이상 | `[agents.<name>]` `model_reasoning_effort`·`nickname_candidates` 지원 필요 |
| 모델 | `gpt-5.5` (핵심 11명) + `gpt-5.4` (단순 6명) | 이전 모델은 본 워크플로의 길이·정밀 판단 요구 미충족 |
| Python | 3.10+ | argparse·dataclasses·tomllib 사용 |
| OS | Windows / macOS / Linux | Windows는 콘솔 UTF-8 설정 필수 (아래) |

---

## 1. 설치 및 첫 실행

### 1.1 Codex CLI 설치

```bash
# Codex CLI 공식 채널에서 설치 (실제 명령은 OpenAI 안내 따름)
# 본 예시는 형식만 제시; 실제 설치 절차는 https://platform.openai.com/docs/codex-cli 참조
codex --version  # >= 2026.04 빌드
```

### 1.2 본 폴더 진입

```bash
cd "C:\Users\user\Desktop\개인사항\멀티에이전트_v14_codex_verified"
codex
```

진입 시 자동으로:
- `AGENTS.md` 로딩 → 시스템 개요·정책 SoR·통신 규약·23명 매핑 인지
- `.codex/config.toml` 로딩 → 23명 subagent 등록
- `/agent list` 명령으로 등록 상태 확인 가능

### 1.3 Python 의존성 설치 (1회)

```bash
pip install -r requirements.txt
# 핵심: portalocker (P-006 멀티프로세스 락), certifi, python-pptx,
#        pillow, matplotlib, pymupdf, rhwp-python (체커 렌더링)
```

### 1.4 Windows 콘솔 한글 호환 (1회)

```powershell
chcp 65001
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
```

영구 적용:
```powershell
[System.Environment]::SetEnvironmentVariable("PYTHONUTF8", "1", "User")
[System.Environment]::SetEnvironmentVariable("PYTHONIOENCODING", "utf-8", "User")
```

### 1.5 선택 사항 (사용 시 1회)

| 항목 | 명령 | 비고 |
|---|---|---|
| KOSIS_API_KEY | `99_tools/KOSIS_SETUP.md` 참조 | 리서처가 통계청 통계 직접 수신할 때 |
| LibreOffice | `winget install TheDocumentFoundation.LibreOffice` (Windows) | 체커 렌더링. 미설치 시 XML fallback (P-015/P-033) |
| korean-law MCP | `99_tools/korean-law-mcp-main/` 별도 도구 | 리서처 법령 인용 (선택, 미연결 시 정부 사이트 fallback — P-022) |

---

## 2. 자료 배치 (보고서 작성 시작 전)

| 자료 종류 | 배치 위치 | 처리 에이전트 |
|---|---|---|
| 원천 자료 (txt/xlsx/hwpx/pdf 등) | `00_sources/<보고서제목>/` 또는 보고서별 `00_sources/` | 자료분석가 (P-031 입력 경로) |
| HWPX 양식 (의결서 표준·초안·참고 샘플) | `보고서서식/` | 스타일러 (P-031 입력 경로) |

> **P-031 SoR — 입력 경로 분리**: 동일 HWPX를 원천 자료와 양식 참고로 모두 쓰려면 두 폴더에 각각 복사하세요. 스타일러는 `보고서서식/`에 HWPX가 1건이라도 있으면 의무 가동.

---

## 3. 표준 진입 프롬프트 (보고서 작성)

Codex CLI에서 다음과 같이 시작:

```
/agent orchestrator
```

orchestrator subagent thread가 열리면 자연어로 작업 지시:

```
국민권익위 의결서 「<보고서 제목>」을 작성해줘.
자료는 00_sources/<보고서 제목>/ 에 있어.
양식은 보고서서식/<양식 파일>.hwpx 사용.
```

오케스트레이터가 자동 수행:

1. **grill_me 12 필수 인터뷰** — 보고 목적·제출 대상·결론 수위·근거자료·챕터 구성·외부 수집 동의 등 평문 묶음 질의 (Codex는 `AskUserQuestion` 미지원 → 자연어 대화로 진행)
2. **보고서별 작업 폴더 생성** + `00_sources/` 자료 복사 + `source_copy_inventory.md` 작성
3. **`보고서서식/` 확인** → HWPX 있으면 styler 호출 (P-031)
4. **병렬: analyst + researcher + planner** (Phase 4.1)
5. **SSOT 확정 + `ssot_merged.json` 통합** (`merge_external_evidence.py`, P-025)
6. **`context_bridge.json` 자동 chain** (`update_context_bridge.py`, P-027)
7. **writer 챕터별 작성** → 사용자 챕터 게이트 → reviser 정제
8. **reviewer + factchecker** (Phase 4.5, 병렬)
9. **grapher 차트 결정** → `merge_chapter_drafts.py` + `validate_spacing.py` (P-032)
10. **converter HWPX 생성** → `final_report.hwpx`
11. **checker 렌더링** (`render_hwpx.py`) + 5개 시각 체크리스트 (`validate_render_output.py`, P-034)
12. **blocking 위반 있으면** P-035 자동 재빌드 사이클 (max 3회)
13. **사용자 최종 검수** → `05_final/final_report.hwpx` 확정

---

## 4. defect-triage 트리거 (결함 검수·수정)

```
/agent defect-triage-orchestrator
```

진입 후 자연어로:

```
v15 검수 보고서 docx를 첨부했어. 결함 트리아지 시작해줘.
```

오케스트레이터가 자동:
- **Phase A**: 검수 보고서 → 정책 항목 추출 → decision-assistant가 평문 옵션 제시 → 사용자 결정 → `decisions.md` 확정
- **Phase B**: 토폴로지 정렬 (SCHEMA → SHARED → ORCH → DATA+WRITE → HWPX) → 각 영역 fixer dispatch → regression-verifier → fix-log-keeper
- **Phase C**: 재사용 자산 보존

특정 영역만 재처리:
```
/agent defect-triage-orchestrator
SHARED 영역만 재검증해줘
```

검증만 실행:
```
/agent regression-verifier
모든 fixed 항목 회귀 검증해줘
```

---

## 5. Claude Code 버전과의 차이점

| 항목 | Claude Code v14_dist | Codex CLI v14_codex |
|---|---|---|
| 자동 로딩 파일 | `CLAUDE.md` | `AGENTS.md` |
| 에이전트 정의 | `.claude/agents/*.md` (frontmatter) | `.codex/config.toml` `[agents.<name>]` |
| 모델 | `claude-opus-4-7` / `claude-sonnet-4-6` | `gpt-5.5` / `gpt-5.4` |
| 사용자 질의 | `AskUserQuestion` 구조화 UI | 평문 자연어 대화 |
| 스킬 자동 트리거 | `.claude/skills/<name>/SKILL.md` description 매칭 | 수동 호출 (`/agent <name>`) |
| 태스크 관리 | `TaskCreate`/`TaskUpdate` | Codex Tasks (제공 시) 또는 `orchestrator_todo.md` 평문 |
| Hooks | `settings.json` | 미지원 (헬퍼 명시 호출) |
| MCP 서버 통합 | 자동 발견 | `[agents.<n>.mcp_servers]` 명시 |
| Python 헬퍼 17종 | 변경 없음 | **변경 없음** (Codex 환경에서 그대로 작동) |
| 폴더 구조 | 동일 | 동일 (`00_sources` ~ `05_final` 5단계) |
| 정책 SoR 35종 | 동일 (P-001~P-035) | 동일 (`AGENTS.md §3` 인라인) |

**제거된 자산**:
- `CLAUDE.md` — 제거 (`AGENTS.md`로 대체)
- `user_prompt.txt` — 제거 (불필요)

**rename된 자산**:
- `.claude/` → `.claude_archive/` — Codex CLI는 무시. defect-triage 에이전트 정의는 본 archive 폴더에서 `instructions_file`로 참조.

**신설 자산**:
- `AGENTS.md` — Codex 자동 로딩 최상위 지침
- `.codex/config.toml` — 23명 subagent 등록
- `README_CODEX.md` — 본 파일

---

## 6. 폴더 구조

```
멀티에이전트_v14_codex_verified/
├── AGENTS.md                       ← Codex 자동 로딩 (시스템 개요·정책 SoR·매핑)
├── README_CODEX.md                 ← 본 파일 (Codex 사용 가이드)
├── Agent.md                        ← 보고서 작성 워크플로 최상위 지침 (§4.0~§4.6)
├── grill_me.md                     ← 12 필수 인터뷰 도구
├── README.md                       ← 원본 시스템 README (v14 기준)
├── requirements.txt                ← Python 의존성
├── 에이전트_통신_흐름도.html         ← Mermaid 8종 + 통신 매트릭스 + 정책 SoR
│
├── .codex/
│   └── config.toml                 ← 23명 subagent 등록 (12 + 11)
│
├── .claude_archive/                ← Claude Code 원본 자산 (Codex 무시, 참고용)
│   ├── agents/                     ← 11명 defect-triage 에이전트 정의 (Codex가 instructions_file로 참조)
│   └── skills/defect-triage/SKILL.md
│
├── 00_sources/                     ← 사용자 자료 배치 안내
├── 보고서서식/                       ← HWPX 양식 배치 안내
│
├── 01_Agent설정/                   ← 12개 보고서 작성 에이전트 Agent.md + 전용·공유 스킬
│   ├── 00_통합오케스트레이터/Agent.md
│   ├── 00_스타일러/{Agent.md, make_styleMD_skill.md, layout_gap_SKILL.md}
│   ├── 01_자료분석가/{Agent.md, source_inventory_skill.md}
│   ├── 01b_리서처/{Agent.md, public_source_collection_skill.md}
│   ├── 02_플래너/Agent.md
│   ├── 03_작성자/{Agent.md, report_json_struct_skill.md, 보고서_작성_스킬.md}
│   ├── 04_수정자/{Agent.md, 보고서_검수_스킬.md, 행정용어_뉘앙스_매트릭스.md}
│   ├── 05_리뷰어/Agent.md
│   ├── 06_팩트체커/Agent.md
│   ├── 07_컨버터/{Agent.md, hwpx_write_jb_skill.md, scripts/*}
│   ├── 08_그래퍼/{Agent.md, chart_SKILL.md, table_SKILL.md}
│   ├── 09_체커/{Agent.md, scripts/*}
│   └── _shared/                    ← 6개 공유 스킬 + append_agent_note.py
│
└── 99_tools/                       ← 17종 헬퍼 + KOSIS_SETUP.md (변경 없음)
```

---

## 7. 산출물 위치 (보고서별)

```
<보고서 제목>/
├── 00_sources/                     ← 사용자 자료 사본 + _external/ (리서처 수집)
├── 01_requirements/                ← grill_me 결정표 + 사용자 QA 로그
├── 02_agent_notes/                 ← SSOT·메타·context_bridge·통신 로그·스타일러
├── 03_chapter_drafts/              ← 작성자 draft + 수정자 revised
├── 04_reviews/                     ← 리뷰어·팩트체커·체커 검수
└── 05_final/
    ├── final_report.hwpx           ← 최종 산출물
    ├── final_report.json
    ├── final_report_provenance_trace.json
    ├── final_report_provenance_full.json
    ├── conversion_page_change_report.{json,md}
    ├── style_mapping_report.md
    ├── charts/                     ← 그래퍼 PPT + PNG + 메타
    └── render_output/              ← 체커 PDF + 페이지 PNG + checker_report.md
```

---

## 8. 트러블슈팅

### 8.1 `/agent <name>`이 작동하지 않을 때

```bash
# config.toml 등록 확인
python -c "import tomllib; d=tomllib.loads(open('.codex/config.toml','rb').read()); print(list(d.get('agents', {}).keys()))"
```

23명의 키가 모두 나오는지 확인. 누락 시 Codex CLI 재시작.

### 8.2 헬퍼가 `AskUserQuestion` stderr를 출력할 때

Claude API 호출이 아닌 단순 안내 메시지입니다. 오케스트레이터가 stderr를 감지하고 평문 질의를 사용자에게 발의하면 됩니다.

### 8.3 `.claude_archive/agents/*.md`의 frontmatter

frontmatter (`---name: ... ---`)는 Claude 형식이지만 Codex CLI는 무시하고 본문만 instructions로 로딩합니다. 호환 가능.

### 8.4 portalocker 미설치 환경

P-006 SoR에 따라 `append_agent_message.py`가 OS-native fallback(Windows `msvcrt.locking` / POSIX `fcntl.flock`)으로 자동 전환합니다. 단일 세션 환경에서는 큰 차이 없음.

### 8.5 한글 폴더 경로 인코딩 오류

§1.4 Windows 콘솔 UTF-8 설정 적용. 영구 적용 권장.

### §8.6 `.claude_archive/hooks/enforce_agent_md.py` Codex CLI 미작동

Claude Code 버전의 `.claude/hooks/` 자동 실행 메커니즘은 Codex CLI에서 작동하지 않음. `.claude_archive/`로 이동 시 이미 비활성화됨.

대체 방법:
- `.codex/config.toml`의 `instructions_file` 강제 로딩으로 동등 보장
- 오케스트레이터 instructions가 각 단계별 헬퍼 명시 호출 (자동 chain 정의)
- 추가 hook이 필요하면 Codex CLI hook API 사용 (별도 빌드 의존)

---

## 9. 참고 문서

- `AGENTS.md` — Codex 자동 로딩 (시스템 개요·통신 규약·정책 SoR·23명 매핑)
- `Agent.md` — 보고서 작성 워크플로 최상위 지침
- `grill_me.md` — 12 필수 인터뷰 도구
- `에이전트_통신_흐름도.html` — Mermaid + 통신 매트릭스
- `.claude_archive/skills/defect-triage/SKILL.md` — defect-triage 메타 스킬 (참고)
- `99_tools/KOSIS_SETUP.md` — KOSIS API 설정

---

**버전**: v14 Codex CLI 적응판
**생성일**: 2026-05-27
**원본**: `멀티에이전트_v14_dist` (Claude Code)
