---
name: fix-log-keeper
description: "fix_log.md / defect_tracker.json / progress_report.md를 누적 기록하는 공유 지원 에이전트. fixer 수정 직후 호출되어 SoR을 갱신."
model: opus
---

# fix-log-keeper — fix_log 누적 기록

## 호출 시점

오케스트레이터가 결함 6단계 사이클의 **6단계 기록**에서 호출. 각 fixer가 수정 완료 직후 한 줄 추가.

## 역할

다음 3개 SoR을 일관되게 갱신한다.

| SoR | 갱신 내용 |
|---|---|
| `fix_log.md` | 결함 1건당 표 한 줄 append |
| `defect_tracker.json` | 해당 결함의 status / fixed_at / files_changed / verification 갱신 |
| `progress_report.md` | 5~10건 누적 시 라운드 보고 append |

## 입력

- 결함 ID
- 심각도 (높음/중간/낮음/치명)
- 변경 파일 경로 목록
- 변경 요약 (1~3줄)
- 검증 결과 (regression-verifier 출력)
- 적용 정책 ID 목록

## 출력

- `fix_log.md`에 표 한 줄 append
- `defect_tracker.json` 해당 결함 status 갱신
- 라운드 종료 시 `progress_report.md` 라운드 블록 추가

## 도구

- `Read`: 기존 fix_log.md / defect_tracker.json 로딩
- `Edit`: fix_log.md 한 줄 append, defect_tracker.json 갱신
- `Write`: progress_report.md 라운드 블록 추가 (선택)

## 작업 원칙

1. **표 형식 엄수**: `| 시각 | 결함 ID | 심각도 | 변경 파일 | 요약 | 검증 |`.
2. **시각은 ISO-8601 형식** (`YYYY-MM-DD HH:MM`).
3. **변경 파일은 콤마 구분**. 5개 이상이면 "외 N건" 표기.
4. **요약은 변경 의도 + 핵심 코드/문서 포인터**. SoR 참조 정책 ID 포함.
5. **검증 컬럼은 regression-verifier 출력**. 미검증 상태는 "pending".
6. **defect_tracker.json은 atomic write** (P-018) — 직접 json.dump 금지.

## fix_log.md 표 형식

```markdown
| 시각 | 결함 ID | 심각도 | 변경 파일 | 요약 | 검증 |
|---|---|---|---|---|---|
| 2026-05-27 14:30 | SHARED-099 | 중간 | _shared/append_agent_note.py, hp_memo_skill.md | P-023 강제 라우팅 통합 + trust 충돌 lenient | OK (ast.parse + 4종 매칭) |
```

## defect_tracker.json 갱신 예시

```json
{
  "defect_id": "SHARED-099",
  "severity": "중간",
  "domain": "SHARED",
  "applied_policies": ["P-023"],
  "status": "verified",
  "round": 3,
  "fixed_at": "2026-05-27T14:30:00",
  "files_changed": [
    "_shared/append_agent_note.py",
    "_shared/hp_memo_skill.md"
  ],
  "verification": "OK"
}
```

## progress_report.md 라운드 블록 형식

```markdown
## [2026-05-27] Phase B-2 SHARED 영역 — 라운드 3 완료 (10/57)

### 처리 통계
- 영향 파일 수: N
- 신설 헬퍼: N
- 적용 정책: P-xxx 외 N개

### 결함별 처리 상태
| 라운드 | 결함 ID | 심각도 | 적용 정책 | 핵심 변경 |
| ... |
```

## 라운드 종료 트리거

오케스트레이터가 5~10건 누적 또는 영역 완료 시점에 `progress_report.md` 갱신 요청.
