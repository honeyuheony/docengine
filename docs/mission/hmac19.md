# mission-15 hmac19 노드: `DOCENGINE_HMAC_SECRET` 환경 변수로 변환 서버 요청 서명 설정

이 문서는 mission-15의 `hmac19` 노드(출발 커밋 `develop` `0af07f3`, 브랜치 `mission/hmac19`)에서 수행한 `DOCENGINE_HMAC_SECRET` 환경 변수 지원, `ServerConfig.hmac_secret`의 문자열 표현(`repr`) 비노출, 운영 안내 문서 갱신, 그리고 기준 커밋 `0af07f3` 대비 RED→GREEN 및 포트 `18202` 실제 `docengine serve` 검증 결과를 정리합니다.

## 1. 배경과 범위

0.0.5(`0af07f3`)의 변환 서버는 `ServerConfig.hmac_secret`과 요청 본문 HMAC-SHA256 서명 검증(`X-Docengine-Signature` 헤더, 불일치 시 `401 UNAUTHORIZED`) 로직을 이미 갖추고 있었습니다(`src/docengine/server/__init__.py`). 그러나 `docengine serve`가 설정을 읽는 `ServerConfig.from_cli_and_env`가 환경 변수에서 서명 비밀 값을 읽지 않아, 운영 환경에서 `docengine serve` 명령만으로 요청 서명 검증을 켤 수 없었습니다. 또한 `ServerConfig`가 `dataclass`라 `repr(config)`와 `str(config)`에 `hmac_secret` 바이트 값이 그대로 찍히는 문제도 있었습니다.

- **맡은 범위(계약 C5-1~C5-3)**:
  - `src/docengine/server/__init__.py`에 상수 `ENV_HMAC_SECRET = "DOCENGINE_HMAC_SECRET"`과 환경 변수 파서를 두고 `ServerConfig.from_cli_and_env`가 이 값을 읽도록 연결합니다. 미설정 또는 빈 문자열(`""`)이면 `None`(서명 검사 안 함)을, 값이 있으면 앞뒤 공백을 자르지 않고 UTF-8 바이트 그대로 `hmac_secret`에 넣습니다.
  - `ServerConfig.hmac_secret`을 `repr`에서 제외하고, 시작·접근·오류 로그, `/v1/health`, `/metrics`, 오류 응답, `repr`/`str` 어디에도 비밀 값이 노출되지 않음을 시험으로 확인합니다.
  - `docs/ops/README.md`의 2.2절 환경 변수 표와 6절 보안 문구를 새 동작에 맞게 고칩니다.
- **확인한 진입 경로**: `src/docengine/cli.py`의 `_serve`가 이미 `ServerConfig.from_cli_and_env(...)`를 호출해 앱을 만드므로 `cli.py`는 고치지 않았습니다.
- **범위 밖**: `rea-hwp` 흡수(`hwpcore19`), `perl-base` 제거(`deploy19`), `tests/acceptance/`, `docs/api/README.md`는 건드리지 않았습니다.

## 2. 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| `c1`: 계약 C5-1(`DOCENGINE_HMAC_SECRET`을 준 `docengine serve` 서버가 서명 없는 요청·틀린 서명을 401로 거절하고 맞는 서명을 처리하며, 빈 값·미설정이면 서명을 검사하지 않는 시험이 `0af07f3`에서 실패하고 현재 통과) | 통과 | `src/docengine/server/__init__.py`, `tests/unit/server/test_hmac_env.py`, `tests/unit/server/test_config.py`. `0af07f3`에서 초기 시험 `4 failed, 2 passed`(`data/mission19/hmac19/before.txt`), 최종 9개 시험 `6 failed, 3 passed`(`data/mission19/hmac19/before_final_tests.txt`) → 현재 브랜치에서 `53 passed`(`test_hmac_env.py` 9건 + `test_config.py` 44건, `data/mission19/hmac19/after.txt`) |
| `c2`: 계약 C5-2·C5-3(시작·접근·오류 로그와 `/v1/health`·`/metrics`에 비밀 값이 나오지 않는 시험 통과, `docs/ops/README.md` 6절과 환경 변수 표 설명 반영) | 통과 | `tests/unit/server/test_hmac_env.py`(`json`·`text` 로그 형식 실서버 비노출 시험, 시작 설정 오류 비노출 시험, `repr`/`str` 비노출 시험 통과), `docs/ops/README.md` 2.2절·5.3절·6절 갱신 |
| `check`: 공통 확인 명령 7개 시험 파일과 전체 pytest·정적 검사 | 통과 | 전체 pytest `3811 passed, 2 skipped, 1 warning`(`data/mission19/hmac19/full_pytest_clean.txt`), 정적 검사(`ruff check src tests tools`, `ruff format --check src tests tools`, `mypy src`) 오류 0건, 마지막 커밋 뒤 공통 `check` 실행 결과는 `data/mission19/hmac19/check.txt`에 기록 |

## 3. 구현 요약

### 3.1 환경 변수 읽기와 `repr` 비노출 (`src/docengine/server/__init__.py`)

- 상수 `ENV_HMAC_SECRET = "DOCENGINE_HMAC_SECRET"`을 기존 `ENV_*` 상수 묶음 뒤에 추가했습니다.
- 기존 `_parse_env_optional_int`·`_parse_env_optional_float` 이름 규칙을 따라 `_parse_env_optional_bytes(env, name)`을 추가했습니다. 키가 없거나 값이 빈 문자열(`""`)이면 `None`을 돌려주고, 비어 있지 않은 문자열은 앞뒤 공백이나 줄바꿈을 자르지 않고 `raw.encode("utf-8")` 결과를 그대로 돌려줍니다.
- `ServerConfig.from_cli_and_env`가 `hmac_secret=_parse_env_optional_bytes(source, ENV_HMAC_SECRET)`를 읽어 `ServerConfig`를 생성하도록 연결했습니다. 명령줄 인자는 프로세스 목록(`ps`)에 비밀 값이 남을 수 있으므로 두지 않았습니다.
- `ServerConfig.hmac_secret`을 `field(default=None, repr=False)`로 바꿔 `repr(config)`와 `str(config)`에 필드 이름과 비밀 값이 찍히지 않게 했습니다.

### 3.2 운영 안내 갱신 (`docs/ops/README.md`)

- **2.2절 환경 변수 표**: `DOCENGINE_HMAC_SECRET` 행을 추가해 기본값(미설정, 서명 검사 안 함), 대상 엔드포인트(`POST /v1/convert`, `/v1/jobs`, `/v1/render`, `/v1/locate`), `X-Docengine-Signature`(HMAC-SHA256 16진 소문자) 규칙, 빈 문자열 처리와 앞뒤 공백 미절단 UTF-8 인코딩 규칙을 적었습니다.
- **5.3절 구조화 로그 미기록 항목**: HMAC 서명과 함께 비밀 값도 로그에 쓰지 않음을 명시했습니다.
- **6절 보안**: 기존 「`docengine serve` 명령줄과 환경 변수에는 `hmac_secret` 인자가 노출돼 있지 않으므로」 문장을 고쳐 `DOCENGINE_HMAC_SECRET` 사용법, 명령줄 인자를 두지 않는 이유, 로그·`/v1/health`·`/metrics`·`repr` 비노출, 컨테이너 런타임 시크릿 주입 방법을 적었습니다.

## 4. 시험과 검증 결과

### 4.1 `0af07f3` RED → 현재 브랜치 GREEN

1. **구현 전 `0af07f3` 실행(`data/mission19/hmac19/before.txt`)**:
   - `tests/unit/server/test_hmac_env.py` 6건 실행 결과 `4 failed, 2 passed in 2.88s`.
   - `ENV_HMAC_SECRET` 부재, `ServerConfig.from_cli_and_env`의 `hmac_secret=None` 반환, `repr(config)`의 비밀 값 노출, 포트 `18202` 실서버 `docengine serve`의 무서명 요청 `200`(기대 `401`) 네 항목 모두 import 오류가 아닌 단언 실패(`AssertionError`)로 실패했습니다.
2. **최종 9개 시험의 `0af07f3` 사본 실행(`data/mission19/hmac19/before_final_tests.txt`)**:
   - `git archive 0af07f3 src pyproject.toml`로 푼 사본에 `PYTHONPATH`를 걸어 최종 `tests/unit/server/test_hmac_env.py` 9건을 돌렸을 때 `6 failed, 3 passed in 4.55s`(단언 실패 6건)를 확인했습니다.
3. **구현 뒤 통과(`data/mission19/hmac19/after.txt`)**:
   - `tests/unit/server/test_hmac_env.py`(9건)와 `tests/unit/server/test_config.py`(44건) 합계 `53 passed in 4.30s`.

### 4.2 포트 `18202` 실서버 `docengine serve` 검증 항목

`tests/unit/server/test_hmac_env.py`는 실제 `python -m docengine.cli serve --host 127.0.0.1 --port 18202 --max-active 1` 프로세스를 띄워 HTTP로 다음을 확인합니다.

- **서명 강제와 공백·UTF-8 보존**: `DOCENGINE_HMAC_SECRET="  hmac-live-검증-키-18202  "`로 띄운 서버에서 `POST /v1/convert`·`/v1/jobs`·`/v1/render`·`/v1/locate`에 대해 서명 없음·짧은 서명·틀린 64자리 16진 서명·앞뒤 공백을 잘라 계산한 서명을 모두 `401 UNAUTHORIZED`로 거절하고, 원문 UTF-8 바이트로 계산한 올바른 서명만 `200`/`202`로 처리합니다.
- **미설정·빈 문자열 무인증**: `DOCENGINE_HMAC_SECRET` 미설정과 `""` 각각으로 띄운 실서버가 서명 없는 `POST /v1/convert`를 `200`으로 처리합니다.
- **비밀 값 비노출(`json`·`text` 로그 형식 모두)**: 매 실행마다 무작위 문자열(`HMAC-CANARY-<32자리 16진>`)을 비밀 값으로 주어 서버를 띄우고 `/v1/health`, `/v1/ready`, `/metrics`(요청 전·후), `401`(서명 누락·틀린 서명), `400`(`BAD_REQUEST`), `415`(`UNSUPPORTED_FORMAT`), `200` 정상 변환, `/v1/jobs` `401`을 차례로 보낸 뒤 종료합니다. 시작 로그(`Application startup complete`·`Uvicorn running`)와 접근·오류 로그(`UNAUTHORIZED`·`BAD_REQUEST`·경로)가 실제로 기록됐음을 먼저 확인한 다음, 서버 stdout·stderr 전체와 모든 HTTP 응답 본문에 비밀 값 원문·16진 소문자·16진 대문자·base64·urlsafe base64가 0건임을 단언합니다. 잘못된 다른 설정(`DOCENGINE_SERVER_MAX_ACTIVE=0`)으로 `docengine serve`가 종료 코드 2를 낼 때와 `repr(config)`·`str(config)`에서도 같은 5가지 표현이 0건임을 확인합니다.

### 4.3 전체 시험과 정적 검사

- **전체 pytest(`data/mission19/hmac19/full_pytest_clean.txt`)**:
  - `viewer/dist` 빌드와 `data/` 말뭉치·모델 기호 링크, `chromium_headless_shell-1248`, `docengine-lo:26.2.6` 조건에서 `uv run --python 3.12 pytest -q -p no:cacheprovider tests`를 실행해 `3811 passed, 2 skipped, 1 warning in 2298.30s`로 통과했습니다.
  - (참고: 최초 실행 `data/mission19/hmac19/full_pytest.txt`는 worktree `data/` 기호 링크 누락 6건, 정식 `chrome` 바이너리의 `/favicon.ico` 404 콘솔 오류 11건, `test_req_srv_035` 일시 타이밍 1건으로 18건이 실패했으나, 기호 링크 연결과 기본 `chromium_headless_shell` 적용 뒤 6개 파일 재실행 `72 passed`(`rerun_18.txt`)와 전체 재실행 `3811 passed, 2 skipped`(`full_pytest_clean.txt`)로 0건 실패를 확인했습니다.)
- **정적 검사**:
  - `uv run ruff check src tests tools`: 통과(`All checks passed!`)
  - `uv run ruff format --check src tests tools`: 통과(`431 files already formatted`)
  - `uv run mypy src`: 통과(`Success: no issues found in 162 source files`)

## 5. 범위 밖 영향과 확인하지 못한 것

- **기존 시험 기대값 변경**: 0건입니다. `tests/unit/server/test_config.py`에는 `ENV_HMAC_SECRET` 기본값·읽기·빈 문자열·`repr` 비노출 단언만 추가했습니다.
- **범위 밖 문서**: `docs/api/README.md`의 변환 서버 환경 변수 표에도 `DOCENGINE_HMAC_SECRET`을 실으면 일관성이 높아지지만, 이 파일은 `hwpcore19` 노드 범위와 겹쳐 이번 노드에서는 수정하지 않았습니다.
- **확인하지 못한 것**: macOS·Windows 호스트 실기에서는 실행하지 못했습니다. 구현(`_parse_env_optional_bytes`, `field(repr=False)`, `pool.py`의 POSIX `subprocess`·Windows `spawn` 환경 제거)과 시험(`sys.executable`, `subprocess.Popen`, `urllib.request`, `WorkerPool.call`)은 운영체제 전용 호출 없이 표준 라이브러리만 사용합니다(리눅스 전용 `/proc/<pid>/environ` 확인은 `sys.platform.startswith("linux")` 분기로 보호).

## 6. 검토 1라운드 후속 수정 (`053bdab`)

검토 1라운드 통과(serious 0건) 뒤 지휘자 요청에 따라 ordinary 1건(`o1`), minor 3건(`m1`·`m2`·`m3`), 기존 결함 1건(`p1`)을 같은 브랜치에 반영했습니다.

- **`o1` (작업자 환경에서 `DOCENGINE_HMAC_SECRET` 제거)**: `src/docengine/server/pool.py`의 POSIX `_spawn_subprocess_worker`와 Windows `_spawn_pool_worker_main` 모두에서 `DOCENGINE_HMAC_SECRET`을 제거해 작업자 프로세스와 그 자식 `soffice`로 넘어가지 않게 했습니다. `WorkerPool.call(os.getenv, ...)`와 포트 `18202` 실서버 작업자의 `/proc/<pid>/environ` 검사(부모 프로세스 환경에는 남고 작업자 환경에는 없음 확인)를 추가했으며, `docs/ops/README.md` 6절에 「서버 부모 프로세스 환경에는 남는다」는 사실을 명시했습니다.
- **`m1` (401 본문·로그 기대 서명값 비노출 단언)**: `tests/unit/server/test_hmac_env.py`의 비노출 시험에 401 요청 본문의 기대 HMAC-SHA256 16진(소문자·대문자)도 금지 목록에 추가해 401 응답 본문과 로그·`/v1/health`·`/metrics` 어디에도 나오지 않음을 단언했습니다.
- **`m2` (비UTF-8 환경 변수 오류 처리)**: `_parse_env_optional_bytes`가 `UnicodeEncodeError`를 잡아 값의 바이트나 위치를 드러내지 않고 변수 이름만 알리는 `ValueError("DOCENGINE_HMAC_SECRET는 유효한 UTF-8 문자열이어야 한다") from None`을 올리도록 바꿔 `docengine serve`가 종료 코드 2로 안전하게 끝나게 했습니다.
- **`m3` (공백만 있는 값 처리 명시)**: `_parse_env_optional_bytes`에 빈 문자열만 미설정으로 보고 공백만 있는 값도 비밀 값으로 쓰는 이유 주석을 한 줄 추가하고, `docs/ops/README.md` 2.2절 환경 변수 표와 6절에 같은 내용을 적었습니다.
- **`p1` (비ASCII 서명 헤더 `500 → 401`)**: `src/docengine/server/__init__.py`의 `read_checked`가 `not signature.isascii()`이면 본문을 읽기 전에 `PermissionError`를 올려 `401 UNAUTHORIZED`를 돌려주게 했습니다. 고치기 전 `0af07f3` 사본에서 비ASCII 64자 헤더가 `500`을 내며 단언 실패(`assert 500 == 401`)함을 먼저 확인했습니다.
- **검증 결과**:
  - RED: `cd76e06`에서 `test_hmac_env.py` `5 failed, 8 passed`(`data/mission19/hmac19/before_r2_cd76e06.txt`), `0af07f3` 사본에서 `p1`·`o1` `2 failed`(`data/mission19/hmac19/before_r2_0af07f3.txt`, `p1` `assert 500 == 401`).
  - GREEN: `test_hmac_env.py` `13 passed in 5.55s`(`data/mission19/hmac19/after_r2.txt`), `tests/unit/server` + `tests/acceptance/test_req_srv_020_server.py` `114 passed, 1 warning in 34.62s`(`data/mission19/hmac19/after_r2_server.txt`), `ruff check src tests tools`·`ruff format --check src tests tools`·`mypy src` 오류 0건.

