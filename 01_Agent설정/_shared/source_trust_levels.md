# Skill: 출처 신뢰도 4등급 분류

본 스킬은 리서처가 외부 자료를 수집할 때 부여하는 `trust_level` 값을 정의함. 모든 에이전트(특히 작성자·팩트체커·컨버터)는 본 분류를 동일하게 해석해야 함.

## P-001 SoR 4등급 통일 (2026-05-27 갱신)

`trust_level`의 SoR 어휘는 **`verified` / `primary` / `secondary` / `tertiary`** 4등급 + 보조 enum `needs_check`. 기존 `official`은 `primary`로 마이그레이션 (의미는 동일 — 정부공식). 자료분석가의 `confidence: high/medium/low/needs_check`는 다운스트림 merge에서 자동 변환:

| 기존 어휘 | 정규 어휘 (P-001 SoR) |
|---|---|
| `confidence: high` | `trust_level: verified` |
| `confidence: medium` | `trust_level: secondary` |
| `confidence: low` | `trust_level: tertiary` |
| `confidence: needs_check` | `trust_level: needs_check` |
| `trust_level: official` (legacy) | `trust_level: primary` |

자동 변환기는 `99_tools/merge_external_evidence.py` `_TRUST_ORDER` 매핑(P-001). 신규 산출물은 정규 어휘만 사용.

## 등급 정의

| 등급 (`trust_level`) | 정의 | 본문 인용 가능 여부 | 팩트체커 통과 기준 |
|---|---|---|---|
| `verified` | 1차 자료. 법령 원문(국가법령정보센터/korean-law MCP), 통계청·한국은행·HIRA 등 공식 통계 기관의 발표 원문 | ⭕ 확정값으로 인용 가능 | 통과 |
| `official` | 정부 부처·청·공공기관의 공식 공표 자료 (보도자료, 사업 안내, 지침). 발행기관과 발행일이 명시된 1차 자료 | ⭕ 확정값으로 인용 가능 (단, 원문 출처 URL 필수) | 통과 |
| `secondary` | 학회·연구기관·민간단체 공식 보고서, 또는 동일 사실에 대한 언론보도 2건 이상 교차 확인된 자료 | ⚠️ 인용 가능 (출처 명시 필수, "~로 보도됨" 형태 권장) | 조건부 통과 (사용자 검토 권장) |
| `tertiary` | 언론보도 단일 출처, 위키·블로그·SNS, 출처 미확인 통계 | ❌ 확정값 인용 금지 | 불통과 (확정값 사용 시 작성자 재작성) |

## 등급 판정 절차

### `verified` 부여 조건 (단계별 책임 분리 — DATA-036 SoR)

`verified` 자격은 **두 단계에 걸쳐 단계별로 충족**한다. 리서처 단계에서 본문 일치(§3)까지 확인하는 것은 본문이 아직 작성되지 않은 시점에서는 불가능하므로, 본 SoR은 SHARED-017/056과 통합하여 다음과 같이 책임을 분리한다.

**A. 리서처 단계 (preliminary verified — 자격 부여 가능)**:
1. 1차 자료 원문 URL 확보 (PDF/HTML, sha256 캐시 보존).
2. 발행기관이 1차 자료 발행 권한 보유 (법제처·통계청·부처 입법예고 등 — `verified 부여 경로` 1순위 또는 korean-law MCP / KOSIS API 직검 통과).
3. evidence_excerpt(인용 발췌)와 원문이 문자열·수치 단위까지 100% 일치.

→ 리서처가 위 3건을 충족하면 `trust_level: verified`를 부여한다. 본문 작성 전이므로 "본문 100% 일치"는 §A의 적용 대상이 아니다.

**B. 팩트체커 단계 (final verified — 자격 유지 조건)**:
4. 작성자가 본문에 인용한 표현이 evidence_excerpt와 1:1 일치 (factcheck §4 책임).

→ 팩트체커가 §B를 통과하지 못하면 `verified`를 `primary`로 자동 강등하고 `factcheck_corrections.json`에 `severity: blocking` 발행. 본 분리는 SHARED-017(경계 케이스) / SHARED-056(verified 경로 fallback) SoR과 통합된다.

→ 법령·고시·통계청·HIRA 1차 자료가 여기에 해당하며, **리서처 단계에서는 §A만 적용**, **팩트체커 단계에서 §B 통과 후에야 최종 verified로 확정**.

#### verified 부여 경로 (SHARED-056 / P-022 SoR)

`korean-law MCP` 외부 서비스 의존을 줄이고 사이트 변경에도 견딜 수 있도록 3단계 fallback 채택. 단, **`verified`로 자동 승격되는 경로는 1순위뿐이며**, 2·3순위는 **`primary`로 강등**한다 (정부 출처는 보존, verified 자격은 보류).

| 순위 | 경로 | 자동 등급 | 비고 |
|---|---|---|---|
| 1순위 (자동) | `korean-law MCP` `verify_citations` 통과 | `verified` | 기본 경로. 호출 trace는 `02_agent_notes/research_traces/`에 의무 저장 |
| 2순위 (fallback) | MCP 미연결 시 `law.go.kr` / `elaw.klri.re.kr` 등 정부 사이트에서 조문 검증 + URL/HTML 캐시 + sha256 보존 | `primary` (강등) | trace 의무 — fallback 사유·검증 URL·캐시 경로 기록 |
| 3순위 (수동) | 자료분석가/리서처가 1차 출처를 명시하고 사용자가 검토 승인 | `primary` (강등) | `notes[]`에 사용자 승인 시각 명시 |

> **결정 원칙**: MCP가 일시 미연결이라도 자료가 1차 정부 출처라면 `primary`로 보존(낭비 방지). `verified`로 자동 승격은 MCP 통과시에만 부여. 팩트체커는 `verified` 표기 자료를 발견 시 MCP trace 존재 여부로 자동 fallback 여부 확인 (없으면 `primary`로 정정).

### `official` 부여 조건 (모두 충족)

1. 부처·청·공공기관 공식 도메인(`*.go.kr` 등)의 원문 URL.
2. 발행기관·발행일 명시.
3. 사업 안내·지침·고시·보도자료 등 공표 형태.

→ 보건복지부 모자보건사업 안내, 인사혁신처 복무 안내, 국민권익위 보도자료 등.

### `secondary` 부여 조건 (둘 중 하나)

- 학회·연구기관 공식 보고서 (발행기관 사이트 직접 게재본).
- 동일 사실에 대해 **언론보도 2건 이상** 교차 확인. 매체는 서로 다른 발행 주체여야 함.

### `tertiary` (위 등급에 못 미치는 모든 자료)

- 단일 언론보도, 블로그, SNS, 위키, 캐시본, 광고성 사이트.
- `tertiary` 자료는 SSOT 확정값으로 사용 금지. 사용자에게 "확정값 부족 — 사용자 직접 확인 필요" 보고.

## 등급별 본문 인용 표현 (작성자 가이드)

| 등급 | 권장 본문 표현 |
|---|---|
| `verified` | "「생명윤리 및 안전에 관한 법률」제24조에 따라…", "통계청 발표(2024)에 따르면…" |
| `official` | "보건복지부 「2024년 모자보건사업 안내」에 의하면…" |
| `secondary` | "한국난임가족연합회(2023) 조사에서는…", "복수 언론보도에 따르면…" |
| `tertiary` | 확정값 인용 금지. 본문에 사용해야 한다면 `notes[]`에 "단일 보도 — 사용자 검증 필요"로 표시 |

## 등급과 컨버터 메모 색상

컨버터 `generate_hwpx.py`는 `<hp:memo>` 삽입 시 등급별 색상을 부여 (한글에서 메모 인디케이터 색으로 식별).

> **DATA-053 SoR**: 본 표는 `01_Agent설정/07_컨버터/scripts/generate_hwpx.py` `_TRUST_LEVEL_COLORS` 사전과 1:1 매핑이다. 코드 측 신설 시 본 표를 동시 갱신한다(SHARED-003 라운드에서 컨버터 측 구현 완료). `hp_memo_skill.md` §메모 색상 절도 동일 표를 참조한다.

| 등급 | 메모 색 (R,G,B) | 의미 | 코드 키 |
|---|---|---|---|
| `verified` | `0, 128, 0` (녹색) | 안전 | `verified` |
| `primary` | `0, 102, 204` (파랑) | 공식 | `primary` |
| `official` (legacy) | `0, 102, 204` (파랑) | 공식 (= primary 별칭) | `official` |
| `secondary` | `255, 153, 0` (주황) | 주의 | `secondary` |
| `tertiary` | `204, 0, 0` (빨강) | 위험 — 인용 재검토 권장 | `tertiary` |
| `needs_check` | `128, 128, 128` (회색) | 확인 필요 (자료분석가 판정 보류) | `needs_check` |
| `needs_user_confirmation` | `128, 0, 128` (보라) | 사용자 결정 대기 (충돌 잠금) | `needs_user_confirmation` |

## 팩트체커 처리 규칙

| 등급 | 팩트체커 처리 |
|---|---|
| `verified`, `official` | 자동 통과 (단, `evidence_excerpt`와 본문 1:1 대조 후) |
| `secondary` | 조건부 통과. `factcheck_corrections.json`에 `severity: warning` |
| `tertiary` | 본문에 확정값으로 사용되었으면 `severity: blocking` — 작성자 재작성 요구 |

## 등급 강등 사유

다음 사유 발견 시 등급을 한 단계 낮추고 `note_for_factchecker`에 기록:

- 본문 인용과 원문 발췌가 부분 일치 (`match_status: partial`)
- 원문 URL이 404 또는 리다이렉트
- 발행기관 또는 발행일이 미확인
- `sha256` 미기록

## 등급별 메모 삽입 의무

작성자가 본문에 인용하는 모든 데이터·문장은 **등급과 무관하게 `provenance` 첨부 의무**. `verified`·`official`·`secondary`는 컨버터가 `<hp:memo>`로 정상 삽입. `tertiary`는 본문에 사용되지 않아야 하지만, 사용자가 명시적으로 허용한 경우 메모 색을 빨강으로 부여하여 시각적으로 경고.

## 경계 케이스 결정 트리 (SHARED-017)

§"등급 부여 조건"의 핵심 규칙으로 판단이 모호한 자료(학술 preprint, 비공식 학회 발표, 국제기구 보고서, 메이저/인터넷 언론 등)에 대해 자료분석가/리서처가 일관된 등급을 부여하도록 명세한다.

| 자료 유형 | trust_level | 사유 |
|---|---|---|
| 법령·시행령·고시 (정부공식 원문) | `verified` | 정부 1차 출처, 변경 불가 사실 |
| 부처·청·공공기관 공식 도메인 게재본 | `primary` | `*.go.kr` 등 정부 권위 공표 |
| 외국 정부 공식 문서 (정부 도메인 직접 게재) | `primary` | 정부 권위 동급 |
| 국제기구 보고서 (WHO/OECD/UN/IMF 공식 사이트) | `primary` | 정부 동급 권위 |
| 학술 논문 (Q1 저널, 피어리뷰 완료) | `secondary` | 검증된 학술 권위 (1차 정부 출처 아님) |
| 학술 preprint (arXiv/SSRN, 피어리뷰 전) | `tertiary` | 미검증 — 본문 확정값 사용 금지 |
| 학회 발행 보고서 (공식 학회 사이트 직접 게재) | `secondary` | 학회 권위 |
| 비공식 학회 발표자료 (개인 슬라이드, 미발행) | `tertiary` | 검증 부족 |
| 메이저 언론 단독 (KBS/연합뉴스/조선/한겨레 등) | `tertiary` | 1차 출처 부족 — 단독 보도는 교차 확인 필요 |
| 메이저 언론 2건 이상 교차 (서로 다른 발행 주체) | `secondary` | §"`secondary` 부여 조건" 표준 룰 |
| 인터넷 매체 (디지털타임스, IT조선 등) | `tertiary` | 검증 약함 — 교차 확인 후에도 `secondary` 강등 권장 |
| 블로그/SNS/위키/캐시본/광고성 사이트 | `tertiary` | 확정값 사용 금지 |
| 사내 자료 (보고서 초안, 메모) | `needs_user_confirmation` | 외부 검증 불가, 사용자 결정 필요 |
| 자료분석가가 출처 미확인 | `needs_check` | 본 등급은 임시. 리서처가 1차 출처 확정 후 재등급 |

**자료분석가/리서처 사용 절차**:
1. 자료의 발행 주체·매체·검증 단계를 확인.
2. 본 표에서 가장 가까운 행으로 등급 결정.
3. 모호하면 한 단계 낮은 등급 + `note_for_factchecker`에 사유 기록.
4. 동일 사실 자료가 복수면 가장 높은 등급으로 채택, 단 충돌(예: 정부 vs 언론 수치 불일치)이면 `conflicting_values[]` 등록 + `needs_user_confirmation`.

> 본 트리는 §"등급 부여 조건"을 보충한다. 충돌 시 §"등급 부여 조건"이 우선하며, 본 표는 경계 케이스 판단 가이드.
