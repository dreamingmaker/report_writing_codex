# 국민권익위 의결서 멀티에이전트 시스템 v14 (배포본)

국민권익위원회 의결서를 자동 생성하는 멀티에이전트 보고서 작성 시스템. **Subagents 모드** (메인 오케스트레이터 + 11명 서브 에이전트) + **파일 기반 통신** 전용.

> 본 폴더는 검수·트리아지·작업 이력이 제거된 **배포 전용 깔끔 버전**입니다. 다른 환경/프로젝트에 그대로 이식 가능합니다.

## 핵심 특징

- **12개 전문 에이전트**: 통합오케스트레이터 + 스타일러 → 자료분석가 + 리서처 + 플래너 (병렬) → 작성자 → 수정자 → 리뷰어 + 팩트체커 → 그래퍼 → 컨버터 → 체커
- **16종 헬퍼 스크립트** (`99_tools/`): 통신 로그·SSOT 통합·상태 전이·차트 생성·렌더링·검증
- **HWPX 호환**: 컨버터가 한컴오피스 한글 의결서 표준 형식으로 직접 생성
- **출처 추적**: 모든 본문 단위에 `paragraph.provenance[]` 첨부 → `<hp:memo>` + ※(출처 #N) 자동 변환
- **KOSIS Open API 통합**: 통계청 통계 직접 수신 (HTTPS 우선)
- **30개 정책 SoR**: `.claude/skills/defect-triage/`에 트리아지 결과 정책 영구 등록
- **재사용 가능한 11개 에이전트 정의**: `.claude/agents/`에 영구 자산으로 등록

## 폴더 구조

```
멀티에이전트_v14_dist/
├── Agent.md                    ← 시스템 최상위 지침 (§4.0~§4.6 워크플로)
├── grill_me.md                 ← 사용자 요구사항 인터뷰 가이드 (12 필수 질문)
├── CLAUDE.md                   ← 하네스 포인터 (defect-triage 스킬 트리거)
├── requirements.txt            ← Python 의존성 (portalocker 권장)
├── 에이전트_통신_흐름도.html      ← 다른 AI 참조용 시스템 흐름도 (13개 섹션, Mermaid)
├── .claude/
│   ├── agents/                 ← 11명 에이전트 정의 (영구)
│   │   ├── defect-triage-orchestrator.md
│   │   ├── schema-fixer.md / shared-fixer.md / orch-fixer.md
│   │   ├── data-fixer.md / write-fixer.md / hwpx-fixer.md
│   │   ├── state-verifier.md / decision-assistant.md
│   │   └── regression-verifier.md / fix-log-keeper.md
│   └── skills/defect-triage/
│       └── SKILL.md            ← 검수·수정 메타 스킬 (트리거: /defect-triage)
├── 00_sources/
│   └── README.md               ← 사용자 자료 배치 안내 (실제 자료는 사용자가 추가)
├── 보고서서식/
│   └── README.md               ← HWPX 양식 배치 안내 (실제 양식은 사용자가 추가)
├── 01_Agent설정/               ← 12개 에이전트 Agent.md + 전용·공유 스킬
│   ├── 00_통합오케스트레이터/Agent.md
│   ├── 00_스타일러/{Agent.md, make_styleMD_skill.md, layout_gap_SKILL.md}
│   ├── 01_자료분석가/{Agent.md, source_inventory_skill.md}
│   ├── 01b_리서처/{Agent.md, public_source_collection_skill.md}
│   ├── 02_플래너/Agent.md
│   ├── 03_작성자/{Agent.md, report_json_struct_skill.md, 보고서_작성_스킬.md}
│   ├── 04_수정자/{Agent.md, 보고서_검수_스킬.md, 행정용어_뉘앙스_매트릭스.md}
│   ├── 05_리뷰어/Agent.md
│   ├── 06_팩트체커/Agent.md
│   ├── 07_컨버터/
│   │   ├── Agent.md, hwpx_write_jb_skill.md
│   │   └── scripts/{generate_hwpx.py, merge_hwpx_appendices.py, press_template.py, report_template.py}
│   ├── 08_그래퍼/{Agent.md, chart_SKILL.md, table_SKILL.md}
│   ├── 09_체커/
│   │   ├── Agent.md
│   │   └── scripts/{render_hwpx.py, check_paragraph_quality.py}
│   └── _shared/                ← 6개 공유 스킬 + append_agent_note.py
│       ├── context_bridge_skill.md / govern_style_patter_skill.md
│       ├── hp_memo_skill.md (P-023 SoR)
│       ├── provenance_schema.md (P-009 SoR)
│       ├── source_trust_levels.md (P-001 SoR)
│       └── source_validation_checklist.md
└── 99_tools/                   ← 16종 헬퍼 + KOSIS_SETUP.md
    ├── append_agent_message.py        ← 통신 로그 안전 append (P-006/P-018)
    ├── apply_corrections.py           ← factcheck 적용 권한 분리 (P-024)
    ├── build_chart_pptx.py            ← 그래퍼 PPT 생성 스켈레톤
    ├── check_converter_args.py        ← 컨버터 호출 전 인자 검증
    ├── diff_chapters.py               ← draft↔revised diff (수치 변경 검출)
    ├── dispatch_research_requests.py  ← 리서처 일괄 dispatch + 자동 chain
    ├── fetch_kosis.py                 ← KOSIS API (V1/V3 + HTTPS 우선)
    ├── fetch_public_source.py         ← 외부 URL fetch (한글 + SHA256 + 캐시)
    ├── load_ssot.py                   ← ssot_merged 우선 + fallback (P-025)
    ├── merge_chapter_drafts.py        ← 챕터별 JSON → final_report.json
    ├── merge_external_evidence.py     ← analyst + external → ssot_merged.json
    ├── migrate_notes_to_provenance.py ← 1회 마이그레이션 헬퍼 (P-009)
    ├── promote_chapter_status.py      ← user_review_status 전이 SoR (P-004/P-008)
    ├── render_hwpx.py                 ← HWPX → PDF/PNG 렌더링
    ├── update_context_bridge.py       ← derivative view 자동 재생성
    ├── validate_analyst_inventory.py  ← 자료분석가 §1~§3 자동 검증
    ├── verify_sums.py                 ← 표 합계·단위 검산
    ├── KOSIS_SETUP.md
    └── korean-law-mcp-main/           ← 한국 법령 MCP (별도 도구, 선택)
```

## 빠른 시작

### 1. 사전 환경 설정

#### Python 3.10+ 필수

```bash
python --version  # >= 3.10
```

#### 권장 패키지

```bash
pip install -r requirements.txt
# 또는 개별: portalocker certifi python-pptx pillow matplotlib pymupdf rhwp-python
```

#### Windows PowerShell 한글 호환 (권장)

```powershell
chcp 65001
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
```

#### KOSIS API 키 (리서처 통계 사용 시)

`99_tools/KOSIS_SETUP.md` 참조. 환경변수 `KOSIS_API_KEY` 설정.

#### LibreOffice (체커 PDF 렌더링)

미설치 시 XML fallback 동작 (체커 단락 검수만 가능, 페이지 시각 검수 제한):
- Windows: `winget install TheDocumentFoundation.LibreOffice`
- macOS: `brew install --cask libreoffice`
- Linux: `apt install libreoffice`

### 2. 자료 배치

| 자료 종류 | 배치 위치 | 처리 에이전트 | 비고 |
|---|---|---|---|
| **원천 자료** (txt/xlsx/hwpx/pdf 등) | `00_sources/<보고서 제목>/` 또는 `<보고서 제목>/00_sources/` | 자료분석가 입력 전용 | 인용·통계·참고 사실. 스타일러는 스캔하지 않음 (P-031 SoR) |
| **HWPX 양식** (의결서 표준·초안·참고 샘플) | `보고서서식/` | 스타일러 입력 전용 | style.json → 컨버터. 자료분석가는 인용하지 않음 (P-031 SoR) |

> **P-031 SoR — 입력 경로 분리**: 책임 분리를 위해 자료분석가는 `00_sources/`만, 스타일러는 `보고서서식/`만 스캔합니다. 동일 HWPX를 원천 자료와 양식 참고로 모두 쓰려면 두 폴더에 각각 복사하세요. 스타일러 가동 조건은 `보고서서식/`에 HWPX가 1건이라도 있을 때입니다.

### 3. 보고서 작성 시작

Claude (또는 다른 LLM)에게 다음과 같이 요청:

```
[<배포 경로>/Agent.md]를 읽고,
국민권익위 의결서 「<보고서 제목>」을 작성해줘.
자료는 00_sources/<보고서 제목>/ 에 있어.
```

오케스트레이터가 자동으로 수행:
1. `grill_me.md` 12 필수 결정 인터뷰 (사용자 질문 묶음)
2. 보고서별 작업 폴더 생성 + 자료 복사
3. 스타일러 (HWPX 분석) → 자료분석가 + 플래너 + 리서처 병렬 → SSOT 확정 → context_bridge 자동 chain
4. 작성자 챕터별 작성 → 사용자 챕터 검수 → 수정자 정제 → 리뷰어 + 팩트체커 → 그래퍼 차트 결정 → 컨버터 HWPX 생성 → 체커 렌더링 검수
5. `<보고서 제목>/05_final/final_report.hwpx` 최종 산출물

## 산출물 위치

```
<보고서 제목>/
├── 00_sources/                  ← 사용자 자료 사본 + _external/ (리서처 수집)
├── 01_requirements/             ← grill_me 결정표 + 사용자 QA 로그
├── 02_agent_notes/              ← SSOT·메타·context_bridge·통신 로그
├── 03_chapter_drafts/           ← 작성자 draft + 수정자 revised
├── 04_reviews/                  ← 리뷰어·팩트체커·체커 검수
└── 05_final/
    ├── final_report.hwpx        ⭐ 최종 산출물
    ├── final_report.json        ← merge_chapter_drafts 통합본
    ├── final_report_provenance_trace.json ← 출처 메모 trace
    ├── final_report_provenance_full.json  ← 400자 초과 evidence 원본
    ├── conversion_page_change_report.{json,md}
    ├── style_mapping_report.md  ← 컨버터 스타일 매핑 추적
    ├── charts/                  ← 그래퍼 PPT + PNG + 메타
    └── render_output/           ← 체커 PDF + 페이지 PNG + checker_report.md
```

## 시스템 흐름 다이어그램

`에이전트_통신_흐름도.html` 브라우저에서 열기 (Mermaid 8종 다이어그램 + 통신 매트릭스 + 정책 SoR 35종 + 다른 AI 사용 가이드).

## 정책 SoR (35종, 영구 자산)

`.claude/skills/defect-triage/SKILL.md` 및 메타 스킬에 35개 정책(P-001~P-035) 영구 등록. 결함 발견·수정 시 `/defect-triage` 스킬로 트리거 가능.

핵심 정책:
- **P-001**: trust_level 4등급 (verified/primary/secondary/tertiary) 통일
- **P-006/P-018**: portalocker + OS-native fallback + atomic write
- **P-007**: 단순작업 = sonnet-4-6/gpt-5.4, 복잡작업 = opus-4-7/gpt-5.5
- **P-009/P-023**: paragraph.provenance[] 단일 SoR + hp_memo_skill.md SoR
- **P-013**: 모든 도구 `--report-dir` 인자 통일
- **P-025**: ssot_merged.json 우선 + fallback
- **P-028**: 한글 식별자 전면 지원
- **P-031**: 스타일러 입력 경로 = `보고서서식/`만 (자료분석가는 `00_sources/`만)
- **P-032**: spacing 사전 검증 — 컨버터 호출 직전 `validate_spacing.py` 의무 실행
- **P-033**: 렌더링 기본 가동 + 의존성 누락 시 1회 사용자 질의(설치/건너뛰기/중단)
- **P-034**: 렌더링 5개 시각 체크리스트 자동 보고 — `validate_render_output.py`로 empty_page/truncation/text_overlap/table_overflow/layout_failure 분류
- **P-035**: 시각 결함 자동 재빌드·재검수 사이클 — `render_quality_round` 상태 (max 3회, P-008 일관)

## 운영 권고

| 항목 | 권고 |
|---|---|
| 의결서 표지 로고 (cover_logo) | 한컴에서 표지 페이지에 PNG 수동 삽입 (자동 미지원) |
| KOSIS preset itmId | 새 통계 사용 시 `fetch_kosis.py --action probe`로 itmId 동적 발견 |
| 체커 렌더링 | LibreOffice 설치 시 페이지 시각 검수 완전 동작. 미설치 시 XML fallback (P-015) |
| 한글 식별자 | `[\w가-힣]+` 패턴으로 source_id/ssot_key/anchor 모두 지원 (P-028) |
| HWPX 직접 검수 권장 | 한컴에서 최종 산출물 직접 열어 메모창·차트·표 시각 검증 |
| 한국 법령 MCP | `99_tools/korean-law-mcp-main/` 별도 도구. 필요 시 해당 폴더 README 참조. 미사용 시 폴더째 제거 가능 |

## 다른 AI/개발자에게 인계할 때

- **반드시 `에이전트_통신_흐름도.html`을 함께 전달** (Mermaid 다이어그램 + 통신 매트릭스 + 금지 사항 명시)
- 시스템은 **Subagents 모드 전용** — Team agents 모드 시도 금지
- 모든 에이전트는 `context_bridge.{json,md}` + `agent_messages.jsonl` + `decisions.md`를 작업 시작 시 read
- 다른 에이전트 산출물 직접 수정 금지 (patch JSON 작성 + 오케스트레이터 merge)

## 라이선스

본 시스템 자체는 사내·교육용. 사용자 자료(00_sources)와 최종 산출물(05_final)의 저작권·공개 범위는 사용자 책임.

KOSIS API·법령정보센터·건강보험심사평가원 등 외부 데이터는 각 기관의 이용약관 준수.

---

**버전**: v14 (Phase B-1~B-5 결함 수정 완료본 + Phase C 재사용 자산 포함)
**생성일**: 2026-05-27
