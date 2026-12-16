# mission-15 deploy19 노드: 서버 이미지의 perl-base 제거 실측과 19차 오프라인 묶음 검증

이 문서는 mission-15의 `deploy19` 노드(출발 커밋 `develop` `ca5f910`, 브랜치 `mission/deploy19`)에서 한 일을 정리합니다. 서버 컨테이너 이미지에서 `perl-base`를 빼는 두 방법을 실제로 빌드해 비교했고, 그 결과에 따라 `deploy/Dockerfile`·`deploy/verify.sh`·운영 문서를 고쳤습니다. 이어서 19차 코드(rea-hwp 흡수와 HMAC 환경 변수가 들어간 코드)로 오프라인 묶음을 만들어 인터넷 없이 빌드하고 검증했으며, 앞선 노드의 병합 검토에서 남은 후속 수정 다섯 건도 처리했습니다.

## 1. 배경과 범위

공식 `python:3.12-slim`(Debian 13) 이미지에는 Debian의 필수 패키지 `perl-base`가 들어 있습니다. 파이썬 변환 서버는 perl을 쓰지 않지만, 이미지 반입 보안 검사가 perl 정규식 취약점(CVE)을 이유로 이미지를 막을 수 있습니다. 그런 운영 환경은 `perl-base`를 지운 파생 기반 이미지를 쓰기도 합니다. docengine 이미지는 `INCLUDE_LIBREOFFICE=1`(기본값)일 때 빌드 중 `apt-get install`·`dpkg -i`로 `tini`, LibreOffice 런타임 라이브러리, 글꼴, LibreOffice 26.2.6.3 `.deb`를 설치하며, 일부 `.deb`의 설치 스크립트가 perl을 부를 수 있습니다. 그래서 두 방법을 실측했습니다.

- **경우 1**: `perl-base`를 미리 지운 기반 이미지를 `--build-arg BASE_IMAGE=<이미지>`로 넘깁니다. 통과하면 Dockerfile을 고칠 필요가 없습니다.
- **경우 2**: 원본 `python:3.12-slim`으로 설치를 모두 마친 뒤, 비루트 사용자로 바꾸는 `USER 10001:10001` 직전에 아래 줄로 `perl-base`를 지웁니다.

```dockerfile
RUN if command -v dpkg >/dev/null && dpkg -s perl-base >/dev/null 2>&1; then \
      dpkg --purge --force-remove-essential --force-depends perl-base; \
    fi
```

결정 규칙(계약 C6-2)은 다음과 같습니다. 경우 1이 통과하고 경우 2가 필요 없으면 Dockerfile은 그대로 두고 운영 문서에 경우 1 방법만 적습니다. 경우 1이 실패하면 경우 2를 Dockerfile에 넣습니다. 둘 다 통과하면 경우 2를 넣어 기본 이미지에서도 `perl-base`가 빠지게 합니다.

범위 밖: 전체 pytest, h1 점수판, `tools/check_compat.py`, 공개 점검은 합치는 노드(together19)가 합니다. 판 올리기와 push도 하지 않았습니다.

## 2. 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| `c1`: 계약 C6-1(경우 1·경우 2 각각 `INCLUDE_LIBREOFFICE=1` 이미지를 `--network none`에서 빌드해 `deploy/verify.sh` 결과와 이미지 안 perl·perl-base 유무를 기록) | 기록함 | 3절 표. 경우 1은 빌드 실패, 경우 2는 빌드·verify.sh 통과와 perl·perl-base 없음 |
| `c2`: 계약 C6-2·원문 5절 5항(결정을 Dockerfile과 운영 문서에 반영, 19차 코드 묶음이 `--network none` 빌드와 verify.sh 통과) | 통과 | 4절(경우 2를 `ff25f55`에 반영), 5절(묶음 `ff25f55`의 `--no-cache` 빌드 rc=0, verify.sh rc=0) |

## 3. perl-base 실측(계약 C6-1)

### 3.1 perl 없는 기반 이미지

이 기계에는 perl-base를 지운 운영 환경의 기반 이미지가 없으므로, `python:3.12-slim`(이미지 id `5b5fe805d367`, Debian 13.8, `perl-base 5.40.1-6+deb13u1`)에서 `perl-base`만 지운 이미지를 만들었습니다. 운영 환경의 기반 이미지도 `python:3.12-slim`에서 `perl-base`만 뺀 파생 이미지라고 가정했으며, 다른 패키지를 더 빼거나 넣었다면 결과가 달라질 수 있습니다.

- 태그: `docengine-base:py312-slim-noperl-20261216`(id `sha256:40dbf5f9…`)
- 만든 방법: `dpkg --purge --force-remove-essential --force-depends perl-base`를 실행하고, 같은 빌드 안에서 `dpkg -s perl-base`가 실패하는지와 `command -v perl`이 아무것도 내지 않는지 확인했습니다. 빌드는 `--network none --no-cache`로 했습니다.
- 결과 이미지 확인: `command -v perl` 종료 코드 127, `dpkg -s perl-base` 종료 코드 1, `apt-get check` 종료 코드 0입니다. `python:3.12-slim`에서 `Depends`·`Pre-Depends`에 perl을 적은 설치 패키지는 없었습니다.

### 3.2 두 경우의 빌드 결과

두 경우 모두 `ca5f910`으로 만든 같은 묶음(`--server-image --ocr-models`)을 썼고, 경우 2는 그 묶음의 `Dockerfile`만 제거 줄을 넣은 판으로 바꾸고 `SHA256SUMS`를 다시 썼습니다(두 묶음의 해시 목록 차이는 `Dockerfile` 한 줄). 빌드는 모두 `docker build --network none --no-cache --build-arg INCLUDE_LIBREOFFICE=1 --build-arg INCLUDE_OCR_MODELS=1`입니다.

| 항목 | 경우 1: perl 없는 기반 이미지 | 경우 2: 원본 기반 이미지 + 설치 뒤 제거 | 참고: 고치기 전 Dockerfile |
|---|---|---|---|
| `--network none --no-cache` 빌드 | 실패(LibreOffice `.deb` 설치 단계, 종료 코드 100) | 성공 | 성공(verify.sh 안 빌드, `--no-cache` 아님) |
| `deploy/verify.sh` | 실행하지 못함(표 아래 설명) | 통과(rc=0) | 실패(rc=1, 새 perl 확인 단계) |
| 이미지 안 `command -v perl` | 이미지 없음 | 없음(종료 코드 127) | `/usr/bin/perl` |
| 이미지 안 `dpkg -s perl-base` | 이미지 없음 | 설치 안 됨(종료 코드 1) | `install ok installed` |
| 그 밖 | `tini` 설치 단계는 통과 | `soffice --version` = `LibreOffice 26.2.6.3`(UID 10001, `--read-only`), root `apt-get check` 종료 코드 0, 이미지 크기 1,874,324,779바이트 | 이미지 크기 1,873,718,278바이트 |

경우 1에서 verify.sh를 실행하지 못한 이유: verify.sh는 `BASE_IMAGE` 빌드 인자를 넘기지 않으므로 기반 이미지를 바꿔 돌릴 수 없고, verify.sh 2단계가 하는 빌드와 같은 빌드가 위에서 실패해 검증할 이미지가 없습니다.

경우 1의 실패 원인(빌드 로그의 해당 줄):

```text
/var/lib/dpkg/info/x11-common.postinst: 31: exec: /usr/share/debconf/frontend: not found
dpkg: error processing package x11-common (--configure):
 installed x11-common package post-installation script subprocess returned error exit status 127
/var/lib/dpkg/info/fontconfig-config.postinst: 31: exec: /usr/share/debconf/frontend: not found
 installed fontconfig-config package post-installation script subprocess returned error exit status 127
Errors were encountered while processing:
 x11-common libice6:amd64 fontconfig-config libfontconfig1:amd64 libsm6:amd64 fontconfig libcairo2:amd64
```

`x11-common`과 `fontconfig-config`의 설치 뒤 스크립트(postinst)가 debconf 설정 모듈을 읽고, 그 모듈은 `/usr/share/debconf/frontend`를 실행합니다. 이 파일의 첫 줄이 `#!/usr/bin/perl`이므로 perl이 없으면 셸이 「not found」로 끝납니다(종료 코드 127). 나머지 다섯 패키지(`libice6`, `libsm6`, `libfontconfig1`, `fontconfig`, `libcairo2`)는 이 두 패키지에 기대므로 설정되지 못했습니다. 같은 이미지에서 `/usr/sbin/dpkg-preconfigure: not found` 경고도 나왔지만 이것은 빌드를 멈추지 않았습니다.

## 4. 결정과 반영(계약 C6-2)

경우 1이 실패했으므로 계약 C6-2에 따라 경우 2를 `deploy/Dockerfile`에 넣었습니다(커밋 `ff25f55`).

- **제거 위치**: 사용자 만들기·진입점 설치 단계 뒤, `USER 10001:10001` 바로 앞입니다. 이 뒤에는 `USER`, `WORKDIR`, `EXPOSE`, `STOPSIGNAL`, `HEALTHCHECK`, `ENTRYPOINT`만 있고 `apt-get`·`dpkg`를 쓰는 단계는 없습니다. 제거 단계 앞의 사용자 만들기(`groupadd`·`useradd`)도 perl을 쓰지 않습니다.
- **`deploy/verify.sh`에 perl 없음 확인을 더함**: 빌드 직후 `docker run --rm --network none --entrypoint sh <이미지> -c 'command -v perl || dpkg -s perl-base'`가 성공하면(둘 중 하나라도 남아 있으면) 실패합니다. 이미지 안 상태는 Dockerfile 글만으로는 알 수 없고 빌드한 이미지에서만 확인할 수 있기 때문입니다. 반입 검사가 보는 것도 완성된 이미지입니다. 제거 줄이 없는 `ca5f910` 묶음에서는 이 단계가 「이미지에 perl 또는 perl-base가 남아 있다」로 실패했습니다(rc=1).
- **정적 시험을 더함**: `tests/acceptance/test_deploy_container_config.py`의 `test_dockerfile_purges_perl_base_after_every_package_install_and_before_switching_user`는 제거 줄이 마지막 `apt-get install`·`dpkg -i`보다 뒤에, `USER 10001:10001`보다 앞에 있는지 봅니다. 도커 없이 도는 시험이라 뒤에 누가 설치 단계를 제거 줄 아래에 넣는 실수를 매 시험에서 잡습니다. `ca5f910` Dockerfile에서는 `assert 2474 < -1`로, 제거 줄 아래에 `RUN apt-get install`을 넣은 변이에서는 `assert 4390 < 4311`로 실패했습니다. `tests/acceptance/test_req_nfr_040_security_and_packaging.py`는 Dockerfile을 읽지 않으므로 그 파일에는 넣지 않았습니다.
- **문서**: `docs/ops/README.md` 1.2절에 「원본 `python:3.12-slim`을 쓰고, perl을 미리 뺀 기반 이미지로는 LibreOffice 이미지가 빌드되지 않는다」와 실패 원인을, 1.3절의 verify.sh 단계 설명에 perl 확인을, 6절 보안에 `perl-base` 제거 항목을 넣었습니다. `README.md`의 서버 이미지 요약에도 한 줄을 더했습니다.

운영에 주는 뜻: perl을 뺀 기반 이미지만 들여올 수 있는 환경에서는 그 이미지로 LibreOffice 포함 이미지를 빌드할 수 없습니다. 그런 환경에서는 원본 `python:3.12-slim`을 반입하거나, 인터넷이 되는 기계에서 이 Dockerfile로 빌드해 perl이 빠진 완성 이미지를 반입해야 합니다.

## 5. 19차 오프라인 묶음 검증(원문 5절 5항)

### 5.1 묶음 만들기와 목록

`ff25f55`(Dockerfile 변경 커밋)에서 다음 명령으로 묶음을 만들었습니다. LibreOffice tarball은 같은 고정 SHA-256을 가진, 이미 받아 둔 파일을 `--libreoffice-tarball`로 넘겼고 도구가 해시를 대조했습니다.

```bash
uv run --python 3.12 python tools/build_offline_bundle.py --out <묶음> --server-image --ocr-models --libreoffice-tarball <tarball>
```

도구 출력은 「wheel 23개, 60893880 바이트, extras hwp,md,pdf,image,server, OCR 모델 3개 18341344 바이트, 서버 이미지(LO 26.2.6.3)」였습니다. `bundle.json`의 휠 23개는 아래와 같고, rea-hwp 휠은 없습니다(`wheelhouse`에서 `rea` 0건).

| 출처 | 휠 |
|---|---|
| `git ff25f55`(이 저장소) | `docengine-0.0.5-py3-none-any.whl` |
| `uv.lock`(PyPI) | anyio 4.16.0, cffi 2.1.1, click 8.5.0, cryptography 50.0.2, flatbuffers 25.12.19, h11 0.16.0, idna 3.20, markdown_it_py 4.2.0, mdurl 0.1.2, numpy 2.5.4, olefile 0.47, onnxruntime 1.31.1, packaging 26.3, pillow 13.0.0, protobuf 7.36.2, pycparser 3.12, pypdfium2 5.14.0, python_multipart 0.0.33, pyyaml 6.0.3, starlette 1.10.0, typing_extensions 4.16.0, uvicorn 0.54.0 |

### 5.2 `--network none` 빌드와 verify.sh

1. `docker build --network none --no-cache --build-arg INCLUDE_LIBREOFFICE=1 --build-arg INCLUDE_OCR_MODELS=1 -t docengine-server:verify19-ff25f55 <묶음>`: rc=0. 로그의 `CACHED`는 기반 이미지 `FROM python:3.12-slim@sha256:5b5fe805…` 한 줄뿐이고, `tini`·LibreOffice·휠·OCR 모델·사용자·`perl-base` 제거 단계는 모두 새로 실행됐습니다(`Removing perl-base (5.40.1-6+deb13u1)`).
2. `DOCENGINE_VERIFY_PORT=18203 bash deploy/verify.sh <묶음> docengine-server:verify19-ff25f55`: rc=0. verify.sh의 빌드도 `docker build --network none`입니다. 출력 요약은 아래와 같습니다.

```text
      이미지 안 perl·perl-base 없음
      /v1/ready 200: workers=2, formats=['csv', 'docx', 'html', 'hwp5', 'hwpx', 'image', 'md', 'pdf', 'txt']
      컨테이너 healthcheck(/v1/ready) 통과
      /v1/convert hwp5 경로 통과 (pages=1)
      /v1/convert docx 경로 통과 (LO=True, pages=1, degraded=False)
      /v1/convert 동시 4 짧은 부하(hwp·docx 포함): 12/12 성공
      /v1/jobs 왕복 확인 통과
      /metrics 확인 통과
      OOMKilled=false
      컨테이너 ExitCode=0
```

외부 접속이 없었다는 근거는 두 빌드를 모두 `--network none`으로 실행했다는 사실과, 그 조건에서 모든 설치 단계가 캐시 없이 성공한 빌드 로그입니다. 빌드 중 소켓을 따로 기록하지는 않았습니다.

### 5.3 HMAC 비밀 값 확인

같은 이미지(`verify19-ff25f55`)를 `--read-only`로 두 번 띄워 확인했습니다.

| 조건 | 결과 |
|---|---|
| `DOCENGINE_HMAC_SECRET` 없음 | 서명 없는 `POST /v1/convert`(txt) 200. `/v1/health`에 서명 관련 값 없음(`engines`에 `rea-hwp 0.2.22`는 계약 C1-3대로 그대로) |
| `DOCENGINE_HMAC_SECRET` 줌(실행마다 만든 임의 값) | 서명 없는 요청 401 `{"error":"UNAUTHORIZED","message":"서명이 없거나 맞지 않는다"}`, 맞는 서명 200. 비밀 값이 `/v1/health`·`/metrics`·컨테이너 로그에 나오지 않음 |

## 6. 병합 검토 후속 수정

| 번호 | 커밋 | 내용 | 확인 |
|---|---|---|---|
| F1 | `47f65ba` `refactor:` | `engines/hwp/binary/document.py`의 `DocStyles`·`image_mime` 함수 안 import에 `structure.py`와 같은 이유 주석 한 줄씩 | 코드 동작 변경 없음, import 시험 2 passed |
| F2 | `4e12995` `test:` | `test_req_eng_010_hwp_core_imports.py`의 load-time import 검사가 `from` 꼴에서 가져온 이름을 붙인 경로도 보고, 상대 import를 절대 경로로 풀어 검사 | `binary/__init__.py`에 `from docengine.engines import hwp_layout`, `from ...hwp_layout import render_pages`를 넣은 사본에서 고치기 전 시험은 1 passed로 놓치고, 고친 시험은 두 변이 모두 단언 실패 |
| F3 | `6930f4d` `test:` | `test_req_eng_001_hwp_extra.py`에 hwp 엔진이 import하는 `docengine.engines.hwp_layout`이 없으면 MISSING_COMPONENT로 숨지 않고 `ModuleNotFoundError`로 끝나는 시험(계약 C3-3) | `engines/__init__.py`가 모든 `ModuleNotFoundError`를 삼키게 바꾼 사본에서 단언 실패(`MISSING_COMPONENT False True` 출력) |
| F4 | `d988cf2` `fix:` | `bench/rea_hwp_adapter.py`가 `REA_HWP_PYTHON=""`도 지정하지 않은 것으로 보고 `render()`가 안내 오류(`MISSING_PYTHON`)를 냄. `cli.py`와 같은 기준 | 새 시험이 고치기 전 코드에서 단언 실패(`subprocess.run`이 빈 실행 파일 이름으로 예외), 고친 뒤 통과 |
| F5 | `1dc9f84` `docs:` | `docs/api/README.md` 서버 설정 표에 `DOCENGINE_HMAC_SECRET` 행(운영 문서 2.2절과 같은 뜻) | 문서만 |

## 7. 시험과 정적 검사

공통 시험 환경 변수를 주고 `1dc9f84`에서 실행했습니다.

- `pytest -q -p no:cacheprovider tests/acceptance/test_deploy_container_config.py tests/acceptance/test_req_eng_010_hwp_core_imports.py tests/acceptance/test_req_eng_001_hwp_extra.py tests/bench/test_bench_run.py tests/acceptance/test_req_nfr_040_security_and_packaging.py tests/unit/test_build_offline_bundle.py`: 99 passed
- `ruff check src tests tools`: All checks passed!
- `ruff format --check src tests tools`: 519 files already formatted
- `mypy src`: Success: no issues found in 216 source files
- `bash -n deploy/verify.sh`: 통과

원자료(빌드 로그, verify.sh 출력, perl 확인 출력, HMAC 확인 스크립트와 출력, 묶음)는 주 checkout의 `data/mission19/deploy19/`에 있습니다.

## 8. 범위 밖 영향과 확인하지 못한 것

- 기존 시험의 단언·기대값은 바꾸지 않았습니다. 시험은 더하기만 했습니다(F2는 검사 함수가 보는 범위를 넓혔습니다).
- verify.sh는 빌드 직후 perl 확인 단계가 늘었으므로, `perl-base`가 남는 다른 Dockerfile이나 기반 이미지로 만든 이미지는 이제 verify.sh에서 실패합니다.
- 운영 환경의 실제 perl 제거 기반 이미지로는 빌드하지 못했습니다. 3.1절의 가정(perl-base만 뺀 이미지)이 틀리면 경우 1 결과가 달라질 수 있습니다.
- perl 없는 기반 이미지로 `INCLUDE_LIBREOFFICE=0` 이미지를 끝까지 빌드하는 경우는 확인하지 못했습니다(경우 1에서 `tini` 설치 단계는 통과했습니다).
- 완성 이미지가 실제 반입 보안 검사를 통과하는지는 확인하지 못했습니다. 이 기계에는 그 검사 도구가 없습니다.
- 빌드 중 외부 접속은 소켓 기록으로 따로 확인하지 않았습니다(5.2절).
