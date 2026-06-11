# KOSIS Open API 설정 가이드 (v14+)

v14 배포본부터 `fetch_kosis.py`는 **환경변수 `KOSIS_API_KEY`만** 사용합니다. 키 파일 저장은 지원하지 않으며 보안상 운영 환경의 환경변수에 키를 직접 등록해야 합니다.

## 0. 마이그레이션: v13 → v14 (DATA-029 SoR)

v13까지는 `99_tools/_secrets/kosis_api_key.txt` 파일 fallback을 지원했으나, 보안상의 이유(소스 트리 동봉/실수 커밋 위험)로 v14부터 **전면 폐기(deprecated)** 되었습니다.

기존에 키 파일을 사용하던 경우:

1. 파일 내용을 안전한 비밀번호 관리자에 보관 (1Password/Bitwarden/Vault 등)
2. **환경변수로 이전** — 아래 §2 절차 그대로 진행
3. 키 파일 삭제 (Windows: `Remove-Item 99_tools\_secrets\kosis_api_key.txt`)
4. `_secrets/` 폴더가 비면 `Remove-Item 99_tools\_secrets -Recurse` 로 제거

`.gitignore`에 `_secrets/` 가 포함되어 있는지도 확인 권장. fetch_kosis.py는 키 파일이 남아있어도 더 이상 읽지 않으며, 환경변수 미설정 시 명시적 에러로 실패합니다(또는 `--allow-skip-on-missing-key` 분기로 skip).

## 1. KOSIS API 키 발급

1. [KOSIS 통계 OpenAPI 사이트](https://kosis.kr/openapi/index/index.jsp) 접속 → 회원가입
2. 로그인 후 **마이페이지 → 활용신청 → 신청서 작성**
3. 신청 승인 (자동 또는 1영업일 이내) → **인증키 발급**
4. 발급된 인증키를 안전한 곳에 보관

발급된 키 예시: `AbCdEfGhIjKlMnOpQrStUvWxYz1234567890==` (Base64 형식)

## 2. 환경변수 설정

### Windows (PowerShell 영구)

```powershell
# 사용자 환경변수 (재로그인 후 적용)
setx KOSIS_API_KEY "발급받은키"

# 시스템 환경변수 (관리자 PowerShell 필요)
setx KOSIS_API_KEY "발급받은키" /M
```

설정 후 **새 PowerShell/터미널 창**을 열어야 변수가 인식됩니다.

확인:
```powershell
echo $env:KOSIS_API_KEY
```

### Windows (cmd 임시, 현재 창만)

```cmd
set KOSIS_API_KEY=발급받은키
```

### Linux / macOS (Bash 영구)

```bash
echo 'export KOSIS_API_KEY="발급받은키"' >> ~/.bashrc
source ~/.bashrc
```

zsh 사용 시 `~/.zshrc`. fish 사용 시 `set -Ux KOSIS_API_KEY "발급받은키"`.

확인:
```bash
echo "$KOSIS_API_KEY"
```

### Docker / CI 환경

```bash
docker run -e KOSIS_API_KEY="$KOSIS_API_KEY" ...
```

GitHub Actions:
```yaml
env:
  KOSIS_API_KEY: ${{ secrets.KOSIS_API_KEY }}
```

## 3. 설정 검증

```bash
# 환경변수 확인
echo "$KOSIS_API_KEY"  # Linux/macOS
echo %KOSIS_API_KEY%   # Windows cmd
echo $env:KOSIS_API_KEY  # Windows PowerShell

# 헬퍼 호출 테스트 (인구 카테고리 목록 조회)
python 99_tools/fetch_kosis.py --report-dir . --action list --parent-list-id A
```

성공 시 인구동향조사 등 통계 목록이 JSON으로 출력됩니다. 실패 시 `_load_api_key` 함수의 상세 에러 메시지를 참고하세요.

## 4. 사용 예시

### probe (통계표의 itmId 자동 발견)

```bash
python 99_tools/fetch_kosis.py --report-dir <보고서폴더> --action probe --tbl-id DT_1B81A21
```

→ T1, T2, T3... 자동 시도 후 사용 가능한 항목·샘플 값 출력.

### data (실제 통계 데이터 수신 + inventory 자동 등록)

```bash
python 99_tools/fetch_kosis.py --report-dir <보고서폴더> --action data \
  --preset fertility_rate --start 2018 --end 2023 \
  --source-id src_kosis_fertility_2018_2023 \
  --ssot-key stats_fertility_rate_2023
```

→ `<보고서폴더>/00_sources/_external/src_kosis_fertility_2018_2023.json` 저장 + `external_sources_inventory.json` 자동 추가.

## 5. 보안 권고

- 키를 git 저장소에 커밋 금지 (`.gitignore`에 키 파일 패턴 추가)
- 공용 PC에 영구 환경변수 설정 시 다른 사용자 노출 위험 — 사용자 단위 변수 사용
- 키 노출 발견 시 즉시 KOSIS 사이트에서 키 재발급
- CI/배포 환경은 GitHub Secrets / Docker secret 등 표준 비밀 저장소 사용

## 6. preset 카탈로그

`fetch_kosis.py`의 `_PRESETS` 사전에 자주 사용하는 통계표가 미리 등록되어 있습니다 (예: `fertility_rate`, `unwed_birth`). 새 통계가 필요하면 `--action list`로 통계표 ID 발견 → `--action probe`로 itmId 발견 → `_PRESETS`에 등록 권장.

## 7. 문제 해결

| 증상 | 원인 | 해결 |
|---|---|---|
| `KOSIS API 키 미설정` 에러 | 환경변수 미설정 / 새 터미널 미실행 | §2 절차로 설정 후 새 터미널 |
| `err: 21, errMsg: 잘못된 요청 변수` | tblId / itmId 부정확 | `--action probe`로 정확 itmId 발견 |
| `WinError 10054` 등 SSL 오류 | KOSIS는 HTTP라 발생 안 함. 다른 정부 사이트 fetch 시 발생 | `fetch_public_source.py --insecure` 사용 |
