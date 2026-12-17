# docengine 변환 서버 운영 안내

이 문서는 인터넷이 막힌 리눅스 환경(대상: RHEL 9.4 호스트 위의 `python:3.12-slim` 컨테이너)에서 docengine 변환 서버를 오프라인으로 빌드·배포·운영하는 절차를 다룬다. 운영 담당자가 다른 설계 문서를 오가지 않고도 배포, 메모리 산정, 다중 인스턴스 구성, 관측, 보안, 업그레이드와 되돌리기를 수행할 수 있게 정리했다.

## 1. 오프라인 이미지 빌드

이미지는 **(가) 인터넷이 되는 기계에서 묶음 준비**와 **(나) 인터넷이 막힌 기계에서 `--network none` 빌드** 두 단계로 만든다.

### 1.1 준비 단계(인터넷이 되는 기계)

저장소 작업 폴더(checkout)에서 Python 3.12, `uv`, Docker가 설치된 환경으로 묶음 폴더를 만든다.

```bash
uv sync --all-extras --python 3.12
uv run --python 3.12 python tools/build_offline_bundle.py \
  --out docengine-server-bundle \
  --server-image \
  --ocr-models
```

| 옵션 | 역할 |
|---|---|
| `--server-image` | 서버 실행에 필요한 파이썬 extras(`hwp`, `md`, `pdf`, `image`, `server`)의 wheel(점수판 전용 `bench` 제외), `python:3.12-slim`(Debian 13) 기준 `tini`·`perl-base`·LibreOffice 런타임 라이브러리·글꼴 6종 `.deb`, TDF 공식 LibreOffice 26.2.6.3 deb tarball에서 꺼낸 `.deb`(tarball SHA-256 고정), `deploy/` 빌드 파일(`Dockerfile`, `entrypoint.sh`, `healthcheck.py`)을 한 폴더에 모은다 |
| `--ocr-models` | 그림·이미지 글자 인식용 PP-OCRv5 ONNX 모델 두 파일과 인식 문자 사전(`.yml`)을 `ocr-models/`에 함께 넣는다(고정 SHA-256 대조) |
| `--skip-libreoffice` | `--server-image`에서 LibreOffice `.deb`와 런타임·글꼴 `.deb`를 뺀 소형 묶음을 만든다(`INCLUDE_LIBREOFFICE=0` 전용) |
| `--base-image <이미지>` | `.deb`를 수집할 기반 이미지(기본값 `python:3.12-slim`). 운영 기계에 옮길 기반 이미지와 같은 Debian 버전을 쓴다. perl을 뺀 기반 이미지를 운영에 쓰더라도 여기에는 기본값(perl이 있는 원본)을 준다. perl을 뺀 이미지로 `.deb`를 수집하는 경우는 확인하지 못했다 |
| `--libreoffice-tarball <경로>` | 이미 받아 둔 `LibreOffice_26.2.6.3_Linux_x86-64_deb.tar.gz`가 있으면 다시 받지 않고 고정 SHA-256(`fd0e8f8f2408dd2e5b90286e60f3f97cf566ba441cd48cfc5bcc68067303e0bc`)을 대조한 뒤 그 안의 `DEBS/*.deb`만 꺼내 담는다 |

묶음 폴더에는 `wheelhouse/`, `requirements.txt`, `apt/init/`, `apt/perl/`, `apt/libreoffice/`, `libreoffice/DEBS/`, `ocr-models/`, `Dockerfile`, `entrypoint.sh`, `healthcheck.py`, `bundle.json`, `SHA256SUMS.txt`, `INSTALL.md`, `compat_digest.py`가 생성된다. 모든 wheel 해시는 `uv.lock`에, LibreOffice 26.2.6.3 tarball과 OCR 모델 해시는 코드에 고정돼 있다. LibreOffice는 tarball을 묶음 밖 임시 폴더에 받아 SHA-256을 대조한 뒤 `DEBS/*.deb`만 `libreoffice/DEBS/`로 꺼내 담고, tarball 자체와 `readmes/` 등 나머지 항목은 담지 않는다. 꺼낸 `.deb`마다 SHA-256이 `SHA256SUMS.txt`와 `bundle.json`의 `server_image.libreoffice.libreoffice_debs`에 들어가고, 원본 tarball의 이름·SHA-256·출처는 `server_image.libreoffice.source_tarball`에 남는다. 빌드 중 `deploy/Dockerfile`은 `libreoffice/DEBS/*.deb`를 `SHA256SUMS.txt`의 해당 줄과 다시 대조하고(파일 수와 해시) 설치한다.

사내 반입 검사는 확장자 없는 파일을 분류할 수 없는 파일로 보고 묶음을 막는다. 그래서 도구는 묶음을 다 만든 뒤 묶음 폴더의 모든 파일 이름을 보고, 확장자 없는 파일이 최상위 `Dockerfile` 하나뿐이 아니면 종료 코드 1로 실패한다. `Dockerfile`은 빌드 파일이라 반입 정책에서 따지지 않는다는 운영자 판단에 따라 예외로 둔다. 검사 범위는 묶음 폴더의 파일 이름까지이고 `.whl`·`.deb` 같은 압축 파일 안은 보지 않는다. wheel 안 `METADATA`·`WHEEL`·`RECORD`와 `.deb` 안 설치 파일은 각 패키지 규격이 정한 이름이라 바꿀 수 없고, 2026-12-17 반입 검사에서 `.whl`·`.deb`가 든 묶음은 본검사를 통과했으며 확장자 없는 파일로 지적받은 것은 해시 목록(당시 이름 `SHA256SUMS`)과 LibreOffice tarball 안 `readmes/README_en-US` 둘뿐이었다.

LibreOffice 런타임 `.deb` 목록에는 Debian 13 시스템 `libxml2`를 넣지 않는다. 같은 반입 검사에서 `libxml2_2.12.7+dfsg+really2.9.14-2.1+deb13u3` 하나가 취약점(CRITICAL 1건, HIGH 6건)으로 묶음을 막았고, LibreOffice 26.2.6.3은 자체 `program/libxml2.so.16`을 쓴다. 2026-12-17 완성 이미지 두 개(두 기반)의 ELF 파일 1,129개에 `ldd`를 돌려 시스템 `libxml2.so.2`를 찾는 파일이 0개임을 확인했다. apt가 다른 패키지의 의존으로 `libxml2` `.deb`를 끌어오면 도구는 묶음을 만들지 않고 실패한다. `.deb`는 묶음을 만들 때 기반 이미지의 apt 저장소가 내는 버전을 받고, 그 버전과 SHA-256을 `bundle.json`(`server_image`)과 `SHA256SUMS.txt`에 적어 고정한다.

### 1.2 반입과 해시 확인(인터넷이 막힌 기계)

운영 기계에는 기반 이미지 `python:3.12-slim`(`docker save`/`docker load` 등으로 사전 반입)과 위 묶음 폴더만 있으면 된다. 빌드 전에 묶음 파일이 온전한지 대조한다.

```bash
cd docengine-server-bundle
sha256sum -c SHA256SUMS.txt
```

모든 줄이 `OK`여야 한다. 하나라도 `FAILED`이면 반입 도중 파일이 손상된 것이므로 묶음을 다시 옮긴다.

기반 이미지는 둘 가운데 하나를 쓴다.

- **원본 `python:3.12-slim`**: 기본값이다. 빌드 인자 없이 빌드한다.
- **`perl-base`를 지운 Debian 13 기반 이미지**(사내에서 perl을 뺀 기반 이미지 등): `--build-arg BASE_IMAGE=<이미지>`로 넘긴다. `python:3.12-slim`처럼 `/usr/local/bin/python3`(CPython 3.12)이 있고 `apt-get`·`dpkg`가 남아 있는 이미지여야 한다.

perl을 지운 기반에서도 빌드되는 이유와 방법은 다음과 같다. LibreOffice 런타임 `.deb` 가운데 `x11-common`과 `fontconfig-config`의 설치 스크립트(postinst)는 debconf의 `/usr/share/debconf/frontend`(첫 줄이 `#!/usr/bin/perl`인 perl 스크립트)를 부르므로, perl이 없으면 종료 코드 127로 끝나고 이 두 패키지에 기대는 `libice6`·`libsm6`·`libfontconfig1`·`fontconfig`·`libcairo2`도 설정되지 못한다. 그래서 `deploy/Dockerfile`은 `.deb`를 설치하는 `RUN` 하나 안에서 다음 순서로 일한다.

1. 기반 이미지에 `perl` 명령이 없으면(`command -v perl` 실패) 묶음의 `apt/perl/perl-base_*.deb`를 `dpkg -i`로 먼저 깐다. perl이 있으면 이 단계를 건너뛴다.
2. `tini`, (`INCLUDE_LIBREOFFICE=1`이면) LibreOffice 런타임 라이브러리·글꼴 6종·LibreOffice 26.2.6.3 `.deb`를 설치한다.
3. `dpkg --purge --force-remove-essential --force-depends perl-base`로 perl-base를 지운다.

세 단계가 한 `RUN`, 곧 한 층 안에서 끝나므로 perl 파일이 든 중간 층이 생기지 않는다. 이어서 최종 단계(`FROM scratch`)가 파일 시스템을 한 층으로 펴서, 기반 이미지가 원래 품고 있던 perl 층도 완성 이미지에 남지 않는다(1.3절). 이 규칙은 `INCLUDE_LIBREOFFICE=0`에서도 같다.

묶음 안 `perl-base` `.deb`의 버전과 해시는 `bundle.json`의 `server_image.perl_base`(`version`, `file`, `sha256`)와 `SHA256SUMS.txt`에 있다. 2026-12-17에 만든 묶음의 값은 `apt/perl/perl-base_5.40.1-6+deb13u1_amd64.deb`, SHA-256 `b795464137a0f4d443fc9284f4b93e883fb83883cb533adf300ac660807a352a`였다. Debian 보안 갱신이 나오면 이후 묶음의 버전이 바뀔 수 있으므로 반입한 묶음의 `bundle.json`으로 확인한다. 묶음 폴더는 빌드 중 읽기 전용으로 마운트(`RUN --mount=type=bind`)만 하고 이미지에 복사하지 않으므로, 이 `.deb` 파일 자체는 이미지에 들어가지 않는다.

**perl을 지운 기반 이미지를 쓸 때 확인할 것**

- **반입 검사**: 이 방식은 perl-base `.deb`를 묶음에 담아 사내로 들여온다. 2026-12-17 사내 반입 검사의 패키지 취약점 검사에서 perl-base 5.40.1-6+deb13u1 `.deb`가 든 묶음은 검출 0건으로 통과했다. 이후 반입 검사가 이 `.deb`를 막으면, `--server-image` 묶음에는 기반 이미지와 관계없이 perl-base `.deb`가 늘 들어가므로 원본 `python:3.12-slim`으로 빌드하더라도 같은 묶음은 반입할 수 없다. 그때는 인터넷이 되는 기계에서 빌드한 완성 이미지를 반입한다(완성 이미지의 모든 층에 perl이 없다).
- **ENV**: 최종 단계는 `FROM scratch`라서 기반 이미지의 Config(ENV·LABEL 등)를 물려받지 않는다. `deploy/Dockerfile` 최종 단계는 `python:3.12-slim`(3.12.16)의 ENV(`PATH`, `LANG`, `GPG_KEY`, `PYTHON_VERSION`, `PYTHON_SHA256`)를 다시 적는다. 사내 기반 이미지가 ENV(프록시, 인증서 경로, 시간대 등)를 더 정하거나 파이썬 버전이 다르면, 그 값을 최종 단계 `ENV`에 옮겨야 완성 이미지에 남는다. `PYTHON_VERSION`·`GPG_KEY`·`PYTHON_SHA256`은 표시용 값이고 서버 동작에는 쓰이지 않는다.

### 1.3 오프라인 빌드(`--network none`)와 빌드 인자

`deploy/Dockerfile`은 원격 프론트엔드(`# syntax=`)나 `apt-get update`·`curl`을 쓰지 않고, 로컬 묶음 폴더만으로 빌드한다. 빌드 중 외부 네트워크 접근이 하나라도 일어나면 `--network none`에서 실패한다.

```bash
# 1) 전체 구성(LibreOffice 26.2.6.3 + 글꼴 6종 + OCR 모델 포함)
docker build --network none \
  --build-arg INCLUDE_LIBREOFFICE=1 \
  --build-arg INCLUDE_OCR_MODELS=1 \
  -t docengine-server:0.0.2-full \
  docengine-server-bundle

# 2) OCR 모델 제외(이미지 OCR 미사용 시)
docker build --network none \
  --build-arg INCLUDE_LIBREOFFICE=1 \
  --build-arg INCLUDE_OCR_MODELS=0 \
  -t docengine-server:0.0.2-no-ocr \
  docengine-server-bundle

# 3) LibreOffice 제외(오피스 쪽 보기 미사용 시, 흐름 보기 RENDER_DEGRADED로 동작)
docker build --network none \
  --build-arg INCLUDE_LIBREOFFICE=0 \
  --build-arg INCLUDE_OCR_MODELS=1 \
  -t docengine-server:0.0.2-no-lo \
  docengine-server-bundle

# 4) 최소 구성(LibreOffice·OCR 모델 모두 제외)
docker build --network none \
  --build-arg INCLUDE_LIBREOFFICE=0 \
  --build-arg INCLUDE_OCR_MODELS=0 \
  -t docengine-server:0.0.2-minimal \
  docengine-server-bundle

# 5) perl을 지운 사내 기반 이미지로 전체 구성(1.2절)
docker build --network none \
  --build-arg BASE_IMAGE=<perl 없는 기반 이미지> \
  --build-arg INCLUDE_LIBREOFFICE=1 \
  --build-arg INCLUDE_OCR_MODELS=1 \
  -t docengine-server:0.0.2-full \
  docengine-server-bundle
```

빌드는 `wheel-builder`(가상환경과 wheel 설치), `runtime`(`.deb` 설치와 perl-base 제거, OCR 모델, 사용자), 최종 단계 세 단계로 이뤄진다. 최종 단계는 `FROM scratch`에서 `COPY --from=runtime / /`로 `runtime` 단계의 파일 시스템을 한 층으로 펴고 ENV·`USER`·`WORKDIR`·`EXPOSE`·`STOPSIGNAL`·`HEALTHCHECK`·`ENTRYPOINT`를 다시 적는다. 그래서 완성 이미지의 층은 파일 시스템 층과 `WORKDIR /tmp`가 만드는 4.1 kB 층 두 개다. 기반 이미지 층을 그대로 쓰지 않으므로 운영 기계에 기반 이미지가 이미 있어도 기반 층(약 178 MB)을 나눠 쓰지 못하고, 이미지마다 그만큼 더 받고 저장한다. 같은 묶음으로 같은 기계에서 잰 무캐시 빌드는 0.0.6 구조(설치 `RUN`이 나뉘고 층을 펴지 않는 구조)보다 10~12초 더 걸렸다(두 번씩 잰 값이 59.5·59.0초와 47.1·49.2초이고, 늘어난 시간은 대부분 한 층으로 내보내는 단계다). 빌드 때 `SecretsUsedInArgOrEnv ... (ENV "GPG_KEY")` 경고가 한 줄 나오는데, `GPG_KEY`는 CPython 배포 서명 공개키의 식별 값을 `python:3.12-slim`에서 옮겨 적은 것이라 비밀 값이 아니다.

| 빌드 조합(`INCLUDE_LIBREOFFICE` / `INCLUDE_OCR_MODELS`) | 이미지 크기(Docker 표시) | 오피스 쪽 보기 | 이미지 OCR |
|---|---:|---|---|
| `1` / `1` (전체) | 1.85 GB | 내장 `soffice` 26.2.6.3 직접 조판 | 내장 `/opt/docengine/ocr-models` 사용 |
| `1` / `0` (OCR 제외) | 1.84 GB | 내장 `soffice` 26.2.6.3 직접 조판 | 이미지 요청 `501 MISSING_COMPONENT`(런타임 마운트로 추가 가능) |
| `0` / `1` (LO 제외) | 501 MB | `200 OK` + `RENDER_DEGRADED` 경고 + 흐름 보기(`flow.html`) | 내장 `/opt/docengine/ocr-models` 사용 |
| `0` / `0` (최소) | 482 MB | `200 OK` + `RENDER_DEGRADED` 경고 + 흐름 보기(`flow.html`) | `501 MISSING_COMPONENT` |

전체(`1`/`1`)와 LO 제외(`0`/`1`) 크기는 층을 편 뒤 잰 값(libxml2를 뺀 묶음으로 1,851,896,369바이트, perl 없는 기반 LO 제외는 libxml2를 빼기 전 묶음으로 500,678,302바이트)이고, 나머지 두 줄은 층을 펴기 전 구조로 잰 값이다.

한 명령으로 묶음 해시 대조 → `--network none` 빌드 → 이미지 안 `perl`·`perl-base` 없음 확인 → `docker save`로 모든 층 tar 검사 → `--read-only` 기동 → `/v1/ready` 대기 → `hwp5`·`hwpx`·`docx`·`txt` 변환 확인(`hwp5`·`hwpx`는 쪽 보기, LibreOffice를 넣은 이미지의 `docx`·`txt`는 쪽 보기, 뺀 이미지의 `txt`는 경고 없는 흐름 보기, `txt`는 markdown 본문도 확인) → `hwp5`·`hwpx`·`docx` 포함 짧은 동시 4 부하 및 `/v1/jobs` 왕복 → 정상 정지 및 컨테이너 `ExitCode=0` 확인까지 돌리려면 저장소의 `deploy/verify.sh`를 실행한다.

```bash
deploy/verify.sh docengine-server-bundle docengine-server:verify
# perl을 지운 기반 이미지로 검증
BASE_IMAGE=<perl 없는 기반 이미지> deploy/verify.sh docengine-server-bundle docengine-server:verify-noperl
```

`BASE_IMAGE`를 비워 두면 Dockerfile 기본값(`python:3.12-slim`)으로 빌드한다. 층 검사(`deploy/check_image_layers.py`)는 `docker save` 출력의 `manifest.json`이 적은 층 tar를 모두 읽어, 묶음 perl-base `.deb`의 파일 목록(625개)과 `usr/bin/perl`·`usr/share/doc/perl-base`·`var/lib/dpkg/info/perl-base.*` 경로가 어느 층에도 없는지 본다. 컨테이너 안 `command -v perl`은 최종 파일 시스템만 보므로, 위 층이 지운 표시(whiteout)로 가린 아래 층 파일은 이 검사로만 잡힌다. 층을 하나라도 읽지 못하거나, `manifest.json`에 층이 없거나, 입력(`docker save` 출력·`manifest.json`·`.deb`)이 깨졌으면 통과로 세지 않고 종료 코드 2로 끝난다(perl 파일을 찾으면 1).

## 2. 실행

### 2.1 컨테이너 기본 구성

- **비루트 사용자**: UID/GID `10001:10001`(`docengine`)으로 실행한다.
- **PID 1 init**: `/usr/bin/tini -e 143 --`가 PID 1을 맡아 `SIGTERM`을 서버로 전달하고, `soffice`와 작업자 손자 프로세스의 좀비(끝났지만 부모가 회수하지 않은 프로세스)를 회수한다. `uvicorn`을 직접 PID 1로 두면 좀비가 쌓인다. `uvicorn 0.54`는 `SIGTERM` drain을 마친 뒤 `SIGTERM`을 다시 올려 종료 코드 `143`(128+15)으로 끝나므로, `-e 143` 옵션으로 정상 `SIGTERM` 종료를 컨테이너 종료 코드 `0`으로 매핑한다(Kubernetes·Compose가 정상 정지를 오류로 보지 않게 하며, `137`·`139`·`1`·`2` 같은 비정상 종료 코드는 그대로 유지된다).
- **헬스체크와 정상 종료**: `HEALTHCHECK`는 `/v1/health`가 아니라 `/v1/ready`를 호출해 작업자 풀과 필수 형식(`hwp5`·`pdf`)이 준비됐는지 확인한다(30초 주기, 시작 유예 45초). `STOPSIGNAL SIGTERM`을 사용하며, 서버는 `SIGTERM` 수신 시 즉시 `/v1/ready`와 새 요청을 `503`으로 돌리고 진행 중 요청과 실행 중 작업을 `DOCENGINE_SERVER_DRAIN_SECONDS`(기본값은 `timeout_seconds`인 300초) 동안 마무리한다. 따라서 **`docker stop -t`와 Kubernetes `terminationGracePeriodSeconds`는 반드시 `drain_seconds`보다 길게**(예: `drain_seconds=300`이면 330초 이상) 둔다.
- **내장 LibreOffice와 OCR 경로**: `entrypoint.sh`는 `soffice`가 설치된 이미지에서 `DOCENGINE_SOFFICE_COMMAND`가 미설정 또는 빈 문자열이면 `timeout -k 5 {timeout} soffice`를 자동 설정하고, `/opt/docengine/ocr-models`가 있는 이미지에서 `DOCENGINE_OCR_MODEL_DIR`이 미설정이면 `/opt/docengine/ocr-models`를 자동 설정한다. `INCLUDE_LIBREOFFICE=0` 이미지에서는 `soffice`가 없으므로 `DOCENGINE_SOFFICE_COMMAND`를 비워 두어 `RENDER_DEGRADED` 규칙이 그대로 동작한다.
- **읽기 전용 루트 파일시스템(`--read-only`)**: 이미지는 `PYTHONDONTWRITEBYTECODE=1`, `HOME=/tmp`, `TMPDIR=/tmp`, `XDG_CACHE_HOME=/tmp/.cache`, `XDG_CONFIG_HOME=/tmp/.config`로 설정돼 있다. 쓰기가 필요한 경로는 `/tmp` 하나뿐(LibreOffice 임시 프로필·입력/PDF 출력과 fontconfig 사용자 캐시)이므로 `--read-only --tmpfs /tmp:rw,nosuid,size=2g`로 바로 실행된다. 서버와 작업 저장소는 요청 원본과 결과를 디스크에 쓰지 않는다(REQ-SRV-020).

### 2.2 환경 변수

별도로 주지 않으면 모든 서버 설정은 코드 기본값을 따른다.

| 환경 변수 | 기본값 | 설명 |
|---|---|---|
| `DOCENGINE_HOST` / `DOCENGINE_PORT` | `0.0.0.0` / `8000` | 컨테이너 내부 수신 주소와 포트(`healthcheck.py`도 `DOCENGINE_PORT`를 읽음) |
| `DOCENGINE_SERVER_MAX_ACTIVE` | `2` | 동시 변환 수이자 미리 띄우는 작업자 풀 크기 |
| `DOCENGINE_SERVER_MAX_WAITING` | `8` | 대화형 요청(`/v1/convert`, `/v1/render`) 대기열 상한. 초과 시 `503 BUSY` |
| `DOCENGINE_SERVER_TIMEOUT_SECONDS` | `300` | 요청·작업 처리 시간 상한(초) |
| `DOCENGINE_SERVER_DRAIN_SECONDS` | `timeout_seconds`(300) | `SIGTERM` 수신 뒤 진행 중 요청·실행 중 작업을 기다리는 시간(초) |
| `DOCENGINE_SERVER_MAX_JOBS_PER_WORKER` | `100` | 작업자 하나가 이 건수를 처리하면 교체 |
| `DOCENGINE_SERVER_MAX_WORKER_RSS_MIB` | `1024` | 작업 종료 뒤 작업자 RSS가 이 값(MiB)을 넘으면 교체 |
| `DOCENGINE_SERVER_READY_INTERVAL_SECONDS` | `60` | `/v1/ready` 배경 표본 점검 주기(초, `0`이면 시작 시 1회) |
| `DOCENGINE_SERVER_JOB_RETENTION_SECONDS` | `600` | 완료된 `/v1/jobs` 결과를 메모리에 보관하는 시간(초) |
| `DOCENGINE_SERVER_JOB_STORE_MAX_BYTES` | `1073741824` (1 GiB) | `/v1/jobs` 업로드·결과 메모리 보관 총량 상한(바이트) |
| `DOCENGINE_SERVER_MAX_QUEUED_JOBS` | `64` | `/v1/jobs` 대기 작업 수 상한 |
| `DOCENGINE_SERVER_MAX_ACTIVE_JOBS` | `max_active - 1` (`1`이면 `1`) | 동시에 실행하는 `/v1/jobs` 작업 수 상한 |
| `DOCENGINE_CHILD_TEMPLATE` | 미설정(켬) | `0`이면 명령줄·파이썬 API가 엔진 프로세스를 문서마다 새 파이썬 인터프리터로 띄운다(0.0.7까지의 방식). 그 밖의 값이나 미설정이면 리눅스에서 import만 끝낸 템플릿 프로세스에서 문서마다 엔진 프로세스를 fork한다(3.1절 끝의 설명). 변환 서버는 엔진을 미리 띄운 작업자 풀에서 돌리므로 이 값과 상관없다 |
| `DOCENGINE_MEMORY_LIMIT_MIB` | 미설정(형식별 기본값) | 양의 정수(MiB)를 주면 모든 형식의 작업자 `RLIMIT_AS` 상한을 이 값으로 통일 |
| `DOCENGINE_OCR_MODEL_DIR` | 이미지 내장 시 `/opt/docengine/ocr-models` | OCR 모델 파일 세 개(ONNX 두 개와 문자 사전)가 있는 폴더 경로(빈 문자열 `""`로 주면 런타임 OCR 비활성화 → 이미지 요청 `501 MISSING_COMPONENT`) |
| `DOCENGINE_SOFFICE_COMMAND` | LO 내장 시 `timeout -k 5 {timeout} soffice` | LibreOffice 실행 명령 틀. LO 내장 이미지에서는 미설정·빈 문자열 모두 기본 `timeout` 감싸기를 쓰며, LibreOffice를 끄려면 `INCLUDE_LIBREOFFICE=0`으로 빌드한 이미지를 사용한다 |
| `DOCENGINE_LOG_FORMAT` | `json` | 표준 오류 구조화 로그 형식(`json` 또는 `text`) |
| `DOCENGINE_HMAC_SECRET` | 미설정(서명 검사 안 함) | 본문을 보내는 요청(`POST /v1/convert`, `/v1/jobs`, `/v1/render`, `/v1/locate`)의 `X-Docengine-Signature`(HMAC-SHA256 16진 소문자) 검증 비밀 값. 미설정 또는 빈 문자열 `""`이면 서명 검사를 끄고, 값이 있으면 공백만 있는 값도 포함해 앞뒤 공백을 자르지 않고 UTF-8 바이트 그대로 사용한다 |
| `MALLOC_ARENA_MAX` | 미설정(서버 본체 `2`, 작업자 `2`) | 리눅스 glibc 할당자 아레나 상한 덮어쓰기. 설정하면 서버 본체와 작업자 모두 코드의 `mallopt(M_ARENA_MAX, 2)`를 건너뛰고 이 값을 적용한다 |
| `MALLOC_MMAP_THRESHOLD_` | 미설정(서버 본체 `128 KiB`, 작업자 glibc 동적 문턱) | 리눅스 glibc `mmap` 문턱 덮어쓰기(끝 밑줄 `_` 포함, 바이트 단위 정수). 값의 크기와 상관없이 이 변수를 설정하면 서버 본체는 `mallopt(M_MMAP_THRESHOLD, 128 KiB)` 호출을 건너뛰고, 자식 작업자도 환경을 물려받아 glibc 동적 문턱 대신 지정한 고정 문턱을 쓴다. 큰 값으로 주면 서버 본체 RSS가 커질 수 있고 작은 값(예: `131072`)으로 주면 작업자의 큰 OCR·오피스 문서 지연이 커지므로, 평소에는 미설정(서버 `128 KiB` 고정·작업자 동적 문턱 분리 기본값)을 유지한다 |

### 2.3 실행 예와 검증 상태

- **`docker run` (확인함)**: 아래 명령과 같은 조건으로 실제 컨테이너 기동·부하·`--read-only`·`docker stop` 정상 종료를 확인했다.

```bash
# 예: 8 vCPU · 16 GiB 구성 (나) — 전역 작업자 상한 3,584 MiB, max_active=4
docker run -d --name docengine-server \
  --restart unless-stopped \
  --cpus 8 \
  --memory 16g --memory-swap 16g \
  --read-only \
  --tmpfs /tmp:rw,nosuid,size=2g \
  --security-opt no-new-privileges:true \
  --cap-drop ALL \
  --stop-signal SIGTERM \
  -p 127.0.0.1:8000:8000 \
  -e DOCENGINE_SERVER_MAX_ACTIVE=4 \
  -e DOCENGINE_SERVER_MAX_WAITING=32 \
  -e DOCENGINE_SERVER_TIMEOUT_SECONDS=300 \
  -e DOCENGINE_SERVER_DRAIN_SECONDS=300 \
  -e DOCENGINE_SERVER_JOB_STORE_MAX_BYTES=1073741824 \
  -e DOCENGINE_MEMORY_LIMIT_MIB=3584 \
  -e DOCENGINE_LOG_FORMAT=json \
  docengine-server:0.0.2-full

# 정상 종료(유예 시간은 drain_seconds 300초보다 긴 330초로 지정)
docker stop -t 330 docengine-server
```

- **Docker Compose (`deploy/compose.yaml`, 문법 `docker compose config`만 확인함 / 실제 `compose up` 운영은 확인하지 못함)**: `deploy/compose.yaml`에 내부 전용 네트워크(`internal: true`), `read_only: true`, `stop_grace_period: 330s`, `/v1/ready` 헬스체크가 정의돼 있다.
- **Kubernetes (`deploy/k8s-deployment.yaml`, 확인하지 못함)**: Kubernetes 실기 클러스터에서 배포·실행해 검증하지 못했다. 매니페스트에는 `terminationGracePeriodSeconds: 330`, `readinessProbe`(`/v1/ready`), `livenessProbe`(`/v1/health`), `runAsNonRoot: true`, `readOnlyRootFilesystem: true`, `emptyDir`(Memory) `/tmp` 마운트가 포함돼 있다.

## 3. 인스턴스 크기와 메모리 산정식

### 3.1 산정식

컨테이너 메모리 상한(`--memory`, `--memory-swap`도 같은 값으로 고정해 스왑 숨김 방지)은 다음 식을 운영 기준 예산으로 삼는다.

```text
컨테이너 메모리 운영 기준 예산
  = 서버 본체(512 MiB)
  + max_active × (받는 형식 중 작업자 RLIMIT_AS 상한 최댓값)
  + 작업 보관 총량(job_store_max_bytes)
  + 업로드 대기분(예상 동시 대기 본문 합, 표 기본 예산 512 MiB ~ 1,024 MiB)
  + /tmp tmpfs 사용분(LibreOffice 임시 입력·PDF 출력, cgroup shmem으로 계수)
```

- **산정식 적용 시 주의할 세 가지 추가 요인**:
  1. **작업자와 자식 `soffice`의 별도 `RLIMIT_AS`**: `soffice`는 작업자의 `RLIMIT_AS`를 상속받지만 별도 프로세스이므로, 엔진 작업자와 `soffice`가 동시에 살아 있는 동안 이론상 각자 상한까지 쓸 수 있다. 위 식은 실측 작업자+`soffice` 합산 최대치가 단일 상한 아래에 드는 점을 바탕으로 작업자 1개당 상한 1배를 기준 예산으로 잡은 것이며, 절대 상계(hard upper bound)는 아니다.
  2. **`/tmp` `tmpfs`의 cgroup 메모리 포함**: `--tmpfs /tmp:rw,nosuid,size=2g`(Kubernetes `emptyDir` `medium: Memory` `sizeLimit: 2Gi`)에 쓰는 LibreOffice 임시 파일·출력 PDF는 커널 cgroup 메모리(`shmem`)로 함께 잡힌다(1,867쪽 `govuk__UKGT_1.27.docx` 단독 실측 `shmem` 최대 `129.77 MiB`).
  3. **업로드 대기분 최악치와 운영 예산의 차이**: 서버 기본 요청 본문 상한이 `100 MB`이므로 `max_waiting=32`에 100 MB 파일이 가득 차면 이론상 대기 본문만 약 `3.1 GiB`가 된다. 3.4절 표의 `512 MiB`~`1,024 MiB`는 일반 평균 크기 기준 운영 예산이며, 수십~100 MB 파일이 동시에 몰리는 환경에서는 `max_waiting`을 낮추거나 대용량 문서를 `/v1/jobs`(`job_store_max_bytes`로 총량 제어)로 분리하고 컨테이너 메모리에 여유를 더한다.
- **엔진 템플릿 프로세스와 LibreOffice 프로필 템플릿**: 명령줄과 파이썬 API는 같은 환경에서 엔진 프로세스를 두 번째로 띄울 때부터, `docengine.engines`만 import하고 문서를 받지 않는 템플릿 프로세스를 하나 띄워 두고 문서마다 거기서 새 엔진 프로세스를 fork한다(`DOCENGINE_CHILD_TEMPLATE=0`이면 끈다). 템플릿은 띄운 프로세스가 죽으면 함께 끝난다. 개발 기계 측정(2026-12-17, `/proc/<pid>/smaps_rollup`)에서 템플릿은 RSS `47 MiB`·PSS `34 MiB`였고, fork한 엔진 프로세스는 템플릿과 페이지를 나눠 빈 작업 기준 PSS `17.5 MiB`였다. 변환 서버는 작업자가 엔진을 직접 돌려 템플릿을 띄우지 않으므로(측정: 서버 주 프로세스와 작업자만 있음) 위 산정식은 바뀌지 않는다. 변환 서버의 작업자는 대신 LibreOffice를 두 번째로 부를 때 빈 txt 하나로 첫 시작 프로필 템플릿을 만들어(LibreOffice 한 번 더 실행) 작업자 메모리에 두고(실행 명령 틀마다 파일 64개 약 `0.75 MiB`, 그중 `HOME`을 작업 폴더로 두는 명령 틀에서만 생기는 fontconfig 캐시가 `0.41 MiB`, 2026-12-18 docengine-lo:26.2.6에서 측정), 문서마다 그 요청의 임시 작업 폴더에 새 프로필로 풀어 쓴다. 템플릿을 임시 폴더에 남기지 않으므로 요청이 끝나면 임시 폴더는 지금처럼 빈다. `/tmp`가 `tmpfs`이면 문서마다 풀어 쓴 프로필도 그 요청 동안 cgroup 메모리로 잡힌다.
- **서버 본체(512 MiB) 근거**: `pool16` 2시간 연속 처리(동시 4, 10,833건)에서 서버 본체 RSS는 유휴 `131.8 MiB`, 최대 `431.5 MiB`였다(`docs/mission/pool16.md` 4.2절). 이번 컨테이너 5분 동시 4 부하(`load`·`jobs`)에서도 서버 본체 RSS(`/metrics` `docengine_server_rss_bytes`)는 시작 `62.0 MiB`, 최대 `269.5 MiB`, 유휴 `123.4~126.3 MiB`였다. `512 MiB`는 이 최댓값에 여유를 둔 값이다.
- **형식별 작업자 `RLIMIT_AS` 상한 근거(`src/docengine/engines/limits.py`)**:

| 형식 | 작업자 `RLIMIT_AS` 상한 | 근거(`limits.py`) | 이번 컨테이너 실측 최대치 |
|---|---:|---|---|
| `hwp5` | **6,144 MiB** | 16,384쪽 `sample_hwp__big_file.hwp` 엔진 VmPeak `4,174 MiB`의 약 1.5배 | 구성 (가) `sample_hwp__big_file.hwp` 16,384쪽 `200 OK`(`complete: true`, `134.4s`, cgroup `memory.peak` `3,893.55 MiB`, `oom_kill=0`) |
| `hwpx` | **6,144 MiB** | `hwp5`와 같은 내장 한글 조판으로 쪽을 만든다. 조판하는 문서는 글자 환산 크기(글자 수 + 문단 수 × 20) 300만까지이고(`HWPX_LAYOUT_MAX_CHARS`), 넘으면 조판하지 않고 흐름 보기로 끝낸다 | 컨테이너에서는 측정하지 않음. 개발 기계 서버(`outputs=package,chunks,markdown`, `max_active=1`)에서 기준과 같은 크기의 지은 문서(2,500문단 295만 자, 1,464쪽) `200 OK` `127.6s`, 작업자 VmHWM `2,740 MiB`·VmPeak `3,023 MiB`. 기준을 넘는 문서는 흐름 보기로 `1.3~5.1s`, 작업자 VmHWM `189~346 MiB` |
| `docx` | **3,584 MiB** | 1,867쪽 `govuk__UKGT_1.27.docx` 엔진 VmPeak `3,090 MiB` | `govuk__UKGT_1.27.docx` 1,867쪽 단독 `200 OK`(`complete: true`, `221.8s`, cgroup `memory.peak` `2,826.64 MiB`, `memory.current` 최대 `2,750.93 MiB`, `anon` `2,734.21 MiB`, `shmem` `129.77 MiB`, `oom_kill=0`) |
| `image` | **3,072 MiB** | 10,000×15,000 PNG OCR 엔진 VmPeak `2,297 MiB`의 1.34배 | 8.33 MB 신문 PNG `200 OK`(`5.28s`, `OCR_USED`) |
| 그 밖의 형식(기본: `pdf`, `pptx`, `xlsx`, `odt` 등) | **2,048 MiB** | TH-61 단일 문서 RSS 2 GiB 기준(`StructuredRefs` 308쪽 xlsx `14.9s`·`numfmt.pptx` `0.61s`·`odt` `0.51s` 내장 `soffice` 정상 `200 OK`) | 동시 4 혼합 5분 `load` cgroup `memory.peak` `2,092.94 MiB`, `jobs` 5분 `2,366.68 MiB` |

### 3.2 실측보다 상한 기준으로 잡아야 하는 이유

정상 부하에서 컨테이너 cgroup `memory.peak`(내장 `soffice`·작업자·`/tmp` tmpfs·페이지 캐시 합계)는 동시 4 `load` 5분 `2,092.94 MiB`(16 GiB의 12.8%), `jobs` 5분 `2,366.68 MiB`(14.4%)로 산정식의 기준 예산 합보다 훨씬 작다. 그럼에도 컨테이너 메모리를 **평소 실측이 아니라 상한 기준 예산으로 잡아야 하는 이유**는 두 가지다.

1. 깨졌거나 일부러 부풀린 입력 또는 초대형 정상 문서(`govuk__UKGT_1.27.docx` 단독 cgroup `memory.peak` `2,826.64 MiB`, `sample_hwp__big_file.hwp` 단독 `3,893.55 MiB`)가 `max_active`개 동시에 들어오면 실제 메모리도 각 작업자 상한 근처까지 올라갈 수 있다. `hwpx`도 상한이 `hwp5`와 같은 `6,144 MiB`라서, 일부러 부풀린 2.1 MB `hwpx` 하나(메모리 폭탄 시험의 입력)가 `LIMIT_EXCEEDED`로 끝나기 전에 엔진 RSS가 `3,986 MiB`까지 오른다(개발 기계 명령줄 측정). 그래서 `hwpx` 작업자도 `hwp5`와 같이 작업자당 `6.0 GiB`로 산정한다.
2. 컨테이너 cgroup 메모리 상한이 작업자 `RLIMIT_AS` 합보다 작으면, 개별 작업자가 `RLIMIT_AS`에 걸려 `LIMIT_EXCEEDED`로 안전하게 끝나기 전에 커널 OOM 킬러가 작동해 작업자나 서버 본체(`uvicorn`)를 강제 종료(`OOMKilled=true`)시킨다. 서버 본체가 죽으면 진행 중이던 다른 정상 요청과 `/v1/jobs` 결과가 한꺼번에 사라진다.

### 3.3 두 가지 운용 선택지: `(가)` 기본 상한 유지 vs `(나)` 전역 3,584 MiB

`hwp5` 기본 상한(`6,144 MiB`)은 16,384쪽짜리 초대형 한글 문서(`sample_hwp__big_file.hwp`, 엔진 VmPeak `4,174 MiB`)까지 받기 위해 잡은 값이다. `hwpx`도 같은 조판을 써서 같은 상한이다. 다만 `hwpx`는 조판 전 크기 검사로 큰 문서를 흐름 보기로 돌리므로, 측정한 정상 문서의 작업자 최대 RSS는 `2,740 MiB`다(위 표). 크기 검사는 글자 환산 크기(글자 수 + 문단 수 × 20)가 300만(`HWPX_LAYOUT_MAX_CHARS`)을 넘는 `hwpx`를 조판하지 않고 흐름 보기와 `RENDER_DEGRADED` 경고로 끝낸다. 기준과 같은 크기의 지은 문서는 개발 기계 서버에서 `127.6s`·작업자 VmHWM `2,740 MiB`·VmPeak `3,023 MiB`(2,500문단 295만 자, 1,464쪽), `70.5s`·VmHWM `1,955 MiB`(62,500문단 175만 자, 1,525쪽)였고, 350만 문서는 `155.8s`로 서버 시간 상한 `300s`의 절반을 넘어 기준을 300만으로 두었다. 반면 `DOCENGINE_MEMORY_LIMIT_MIB=3584`를 주면 **모든 형식(hwp5 포함)**의 상한이 `3,584 MiB`로 내려간다. 이 절충을 감추지 않고 두 선택지로 비교한다.

- **선택지 (가) 형식별 기본 상한 유지(`DOCENGINE_MEMORY_LIMIT_MIB` 미설정)**:
  - `hwp5` 상한이 `6,144 MiB`로 유지되므로 16,384쪽급 초대형 한글 문서도 정상 처리된다(실측: `sample_hwp__big_file.hwp` `outputs=package` `200 OK`, `complete: true`, 16,384쪽 559.9 MB, `134.4s`, cgroup `memory.peak` `3,893.55 MiB`, `oom_kill=0`).
  - 16 GiB 컨테이너에서 기본 산정식 예산 안에 드는 권장 `max_active`는 **`2`**(`0.5 + 2×6.0 + 1.0 + 1.0 = 14.5 GiB`, `/tmp` tmpfs 여유 `1.5 GiB` 확보)다.
  - 같은 16 GiB 컨테이너에서 기본 상한을 유지한 채 `max_active=4`로 올리면 작업자 상한 합만 `24.0 GiB`(전체 예산 `26.0 GiB`)로 컨테이너 상한을 `10 GiB` 넘는다. 평소 실측 cgroup `memory.peak`는 `2,093~2,367 MiB` 수준이라 일반 문서만 돌 때는 OOM이 나지 않지만, 3.8 GiB급 초대형 HWP(`big_file` 단독 peak `3,893.55 MiB`) 4건이 동시에 겹치면 합산 실사용량만 `15.6 GiB`를 넘어 cgroup OOM이 발생할 위험을 감수해야 한다.
- **선택지 (나) 전역 상한 축소(`DOCENGINE_MEMORY_LIMIT_MIB=3584`)**:
  - 모든 형식 작업자 상한이 `3,584 MiB`(3.5 GiB)로 통일되므로 16 GiB 컨테이너에서 **`max_active=4`**의 기준 예산 합(`0.5 + 4×3.5 + 1.0 + 0.5 = 16.0 GiB`, tmpfs 별도 여유 없음)을 맞출 수 있다. 다만 위 3.1절에서 적은 세 가지 추가 요인(`soffice` 병행·`/tmp` tmpfs·대형 동시 업로드)이 최악으로 겹치면 16 GiB를 넘을 수 있으므로 절대 OOM-free 보장은 아니며, 이번 동시 4 `load`·`hostile`·`jobs`·`big_file` 실측에서는 `oom_kill=0`이었다.
  - `docx`(1,867쪽 `govuk__UKGT_1.27.docx` 포함), `image`(OCR 포함), 일반 대형 HWP(`exam_kor.hwp` 10.4 MB, VmPeak `416 MiB` 등)는 모두 정상 처리된다.
  - 조판 크기 기준 안의 `hwpx`는 측정한 작업자 VmPeak가 최대 `3,023 MiB`라 `3,584 MiB` 안이다. 전역 상한을 `3,072 MiB` 이하로 내리면 기준에 가까운 큰 `hwpx`가 `LIMIT_EXCEEDED`로 끝날 수 있다(이 조합은 측정하지 않았다).
  - 대신 엔진 VmPeak가 `3,584 MiB`를 넘는 초대형 HWP(`sample_hwp__big_file.hwp`, 16,384쪽, 10.6 MB, VmPeak `4,174 MiB`)는 OOM 대신 `LIMIT_EXCEEDED`로 실패한다(실측: `outputs=package` 요청 시 첫 쪽 스트리밍 뒤 패키지 끝 `error.json`으로 `LIMIT_EXCEEDED`, `complete: false`, `133.1s`, cgroup `memory.peak` `3,991.11 MiB`, `oom_kill=0`·`OOMKilled=false`로 컨테이너와 풀은 정상 유지).

### 3.4 호스트·컨테이너 크기별 권장 설정표

아래 「기준 예산 합」은 `서버 본체(0.5 GiB) + max_active × 작업자 상한 + job_store_max_bytes + 업로드 대기분 예산`의 합이며, `/tmp` tmpfs 사용분과 `soffice` 동시 상한·`max_waiting × 100 MB` 최악 업로드는 별도 여유로 남긴다.

| 자원 규격 | 운용 선택지 | `max_active` | `max_waiting` | `DOCENGINE_MEMORY_LIMIT_MIB` | `job_store_max_bytes` | 업로드 대기분 예산 | 기준 예산 합(여유) | 비고 |
|---|---|---:|---:|---:|---:|---:|---:|---|
| **4 vCPU · 8 GiB** | (가) 기본 상한 유지(초대형 HWP 포함) | `1` | `8` | 미설정(`hwp5`·`hwpx` 6,144) | `512 MiB` | `512 MiB` | `7.5 GiB` (여유 `0.5 GiB`) | 16,384쪽 HWP 허용, 동시성 1 |
| **4 vCPU · 8 GiB** | (나) 전역 상한 축소(일반 문서·OCR) | `2` | `8` | `3072` (또는 `2560`) | `512 MiB` | `512 MiB` | `7.5 GiB` (`6.5 GiB`) | 1,867쪽급 초대형 docx·초대형 HWP 제외 시 동시성 2 확보(검증자 2분 `load`·`hostile` 실측 peak `1,437 MiB`, OOM 0) |
| **8 vCPU · 16 GiB** | (가) 기본 상한 유지(초대형 HWP 포함) | `2` | `16` | 미설정(`hwp5`·`hwpx` 6,144) | `1,024 MiB` | `1,024 MiB` | `14.5 GiB` (여유 `1.5 GiB`) | 16,384쪽 HWP 포함 전 형식 처리, tmpfs 여유 1.5 GiB |
| **8 vCPU · 16 GiB** | (나) 전역 상한 축소(높은 처리량) | `4` | `32` | `3584` | `1,024 MiB` | `512 MiB` | `16.0 GiB` (여유 `0 GiB`) | 이번 5분 `load`·`hostile`·`jobs` 실측 구성(peak `2,367 MiB`, OOM 0). 초대형 HWP(`big_file`)는 `LIMIT_EXCEEDED`. 대형 업로드·오피스 동시 집중이 잦으면 `max_waiting`을 줄이거나 메모리를 18~20 GiB로 늘린다 |

> [!NOTE]
> `max_waiting`이 크고 100 MB에 가까운 대용량 파일이 동시에 몰리는 환경이라면 대기 요청 본문이 서버 메모리에 남으므로(요청 본문 상한 기본 `100 MB`), `max_waiting`을 줄이거나 큰 파일은 `/v1/jobs`(`job_store_max_bytes`로 총량 제한)로 보내도록 클라이언트를 분리한다.

## 4. 여러 인스턴스 배포(부하 분산기 뒤)

여러 컨테이너 인스턴스를 부하 분산기(로드 밸런서·리버스 프록시) 뒤에 둘 때는 엔드포인트별로 라우팅 조건이 다르다.

| 경로 | 상태 유무 | 부하 분산 규칙 |
|---|---|---|
| `POST /v1/convert`, `POST /v1/render`, `POST /v1/locate` | 무상태(요청 종료 시 메모리 해제) | 라운드 로빈·최소 연결 등 **아무 인스턴스**로 보내도 된다 |
| `GET /v1/ready`, `GET /v1/health`, `GET /metrics` | 인스턴스 개별 상태 | 부하 분산기 헬스체크 대상은 **`GET /v1/ready`**로 지정한다(`503`이면 즉시 트래픽에서 제외) |
| `POST /v1/jobs`, `GET /v1/jobs/{job_id}`, `GET /v1/jobs/{job_id}/result`, `DELETE /v1/jobs/{job_id}` | **인스턴스 메모리에 묶임** | `POST /v1/jobs`를 처리한 **같은 인스턴스**로 뒤따르는 `GET`/`DELETE` 요청을 보내야 한다. 다른 인스턴스로 가면 `404`가 난다 |

### `/v1/jobs` 다중 인스턴스 운영 방법

서버는 원본과 결과를 디스크에 쓰지 않으므로(REQ-SRV-020) 인스턴스 간 작업 저장소를 공유하지 않으며, **인스턴스가 재시작되면 보관 중이던 모든 작업이 사라진다**. 다중 인스턴스에서 `/v1/jobs`를 쓰려면 아래 두 가지 중 하나를 고른다.

1. **부하 분산기 고정 라우팅(스티키 세션)**: `/v1/jobs` 경로에 쿠키 기반 스티키 세션(예: nginx `sticky cookie`, HAProxy `cookie`, Kubernetes Ingress `nginx.ingress.kubernetes.io/affinity: cookie`)을 걸어 같은 클라이언트의 제출·조회·결과·삭제가 같은 인스턴스로 가게 한다. 프록시 뒤 단일 게이트웨이 클라이언트가 여러 작업을 동시에 보낼 때는 클라이언트 IP 고정이 한 인스턴스로 쏠릴 수 있으므로, 작업마다 인스턴스 쿠키를 따로 들고 다니거나 아래 2번 방식을 쓴다.
2. **인스턴스 주소·식별자 전달**: 리버스 프록시가 `POST /v1/jobs` 응답에 인스턴스 식별 헤더(또는 쿠키)를 실어 주거나 내부 서비스가 인스턴스별 주소로 직접 제출한 뒤, 클라이언트가 그 `job_id`와 인스턴스 주소를 짝지어 조회·결과·삭제를 보낸다.
3. **재시작·만료 대비**: 배포·장애로 인스턴스가 교체돼 `GET /v1/jobs/{job_id}`가 `404`를 돌려주면, 호출자는 작업을 새 인스턴스에 다시 제출하도록 재시도 로직을 둔다. 또한 결과를 받은 직후 `DELETE /v1/jobs/{job_id}`를 불러 `job_store_max_bytes` 메모리를 바로 비우는 편이 좋다.

## 5. 관측: 지표(`/metrics`)와 구조화 로그

### 5.1 Prometheus 지표(`GET /metrics`)

| 지표 | 형식 | 라벨 | 설명 |
|---|---|---|---|
| `docengine_ready` | gauge | 없음 | `/v1/ready` 준비 상태(`1` 준비됨, `0` 준비 안 됨 또는 종료 중) |
| `docengine_active` | gauge | 없음 | 현재 실행 중인 변환 수(대화형 + 비동기 작업) |
| `docengine_waiting` | gauge | 없음 | 현재 대기 중인 변환 수(대화형 대기 + 비동기 대기) |
| `docengine_queue_length` | gauge | 없음 | 호환용 전체 적체 수(`docengine_active + docengine_waiting`) |
| `docengine_http_requests_total` | counter | `endpoint`, `format`, `status` | 엔드포인트·형식·HTTP 상태 코드별 요청 수 |
| `docengine_errors_total` | counter | `endpoint`, `code` | 엔드포인트·오류 코드별 실패 수(`503` 거절도 `code="BUSY"`로 집계) |
| `docengine_request_duration_seconds` | histogram | `endpoint`, `format`, `le` | 실제 변환 소요 시간(0.1~600초 13구간 + `+Inf`; 503·413·401·400·415·취소 제외) |
| `docengine_jobs` | gauge | `state` | 상태별(`queued`·`running`·`succeeded`·`failed`·`cancelled`·`expired`·`deleted`) 비동기 작업 수 |
| `docengine_job_store_bytes` | gauge | 없음 | 작업 저장소가 현재 메모리에 들고 있는 업로드·결과 바이트 합 |
| `docengine_worker_recycles_total` | counter | `reason` | 사유별(`max_jobs`·`rss`·`vm_growth`·`limit_exceeded`·`killed`·`crash`·`idle_dead`) 작업자 교체 수 |
| `docengine_worker_start_failures_total` | counter | 없음 | 작업자 시작 실패 누적 수 |
| `docengine_server_rss_bytes` | gauge | 없음 | 서버 본체(`uvicorn`) 프로세스 RSS(바이트) |
| `docengine_requests_total` | counter | `format` | 호환용 `/v1/convert` 형식별 성공 수 |
| `docengine_failures_total` | counter | 없음 | 호환용 `/v1/convert` 실패 수 |
| `docengine_duration_seconds` | summary | 없음 | 호환용 `/v1/convert` 처리 시간 합·건수 |

### 5.2 PromQL 경보 예시

아래 수식은 Prometheus 경보 규칙의 출발점이다(문턱값은 트래픽에 맞춰 조정한다).

```yaml
groups:
  - name: docengine-server
    rules:
      # 1) 준비 상태가 2분 이상 0(필수 형식 점검 실패 또는 작업자 3회 연속 기동 실패)
      - alert: DocengineNotReady
        expr: docengine_ready == 0
        for: 2m
        labels: { severity: critical }

      # 2) 엔진 크래시·타임아웃 오류 증가율
      - alert: DocengineServerErrorsHigh
        expr: sum by (instance, code) (rate(docengine_errors_total{code=~"ENGINE_CRASH|TIMEOUT"}[5m])) > 0.05
        for: 5m
        labels: { severity: warning }

      # 3) 포화 거절(503 BUSY) 급증 — 인스턴스 증설 또는 max_active 조정 신호
      - alert: DocengineBusyRateHigh
        expr: sum by (instance) (rate(docengine_errors_total{code="BUSY"}[5m])) > 0.5
        for: 5m
        labels: { severity: warning }

      # 4) 작업자 시작 실패 발생
      - alert: DocengineWorkerStartFailure
        expr: increase(docengine_worker_start_failures_total[5m]) > 0
        for: 1m
        labels: { severity: critical }

      # 5) 서버 본체 RSS 1 GiB 초과(작업 저장소 1 GiB 설정 시 job_store_bytes를 뺀 순수 본체 추이 확인)
      - alert: DocengineServerRssHigh
        expr: (docengine_server_rss_bytes - docengine_job_store_bytes) > 1073741824
        for: 10m
        labels: { severity: warning }
```

컨테이너 전체 메모리는 cAdvisor/호스트 cgroup 지표(`container_memory_working_set_bytes / container_spec_memory_limit_bytes > 0.85`)로 함께 감시한다.

### 5.3 구조화 로그(`stderr`, `DOCENGINE_LOG_FORMAT=json|text`)

서버는 `uvicorn.access` 중복 로그를 끄고 모든 HTTP 요청 완료 시점과 비동기 작업 완료(`method="JOB"`) 시점에 표준 오류(`stderr`)로 한 줄씩 13개 필드를 출력한다.

| 필드 | 자료형 | 설명 |
|---|---|---|
| `ts` | string | UTC ISO-8601 시각 |
| `request_id` | string | 요청 `X-Request-Id`(영문·숫자·`-`·`_` 1~128자만 통과, 없거나 어긋나면 128비트 난수 생성) |
| `method` | string | HTTP 메서드(`POST`·`GET`·`DELETE` 등) 또는 비동기 작업 완료 시 `"JOB"` |
| `path` | string | 요청 경로(쿼리 문자열 제외, 작업 경로는 `job_id` 포함) |
| `status` | integer | HTTP 상태 코드(작업 완료 로그는 성공 `200`, 실패는 오류 상태, 취소 `409`) |
| `error_code` | string \| null | 오류 코드(정상 응답이면 `null`) |
| `format` | string \| null | 판별된 문서 형식 |
| `bytes_in` | integer | 요청·문서 입력 바이트 수 |
| `duration_ms` | number | 총 처리 시간(밀리초) |
| `ttfb_ms` | number \| null | 첫 응답 바이트까지 시간(밀리초, 작업 완료 로그는 `null`) |
| `worker_pid` | integer \| null | 변환을 수행한 작업자 PID |
| `shared` | boolean | 진행 중 결과 공유(`InFlight`) 또는 캐시 재사용 여부 |
| `job_id` | string \| null | 비동기 작업 ID(관련 요청·완료 로그 외에는 `null`) |

- **미기록 항목**: 문서 원본 내용, 파일 이름, 암호, HMAC 서명·비밀 값은 로그에 쓰지 않는다.
- **로그 열람 권한 주의**: `GET`/`DELETE /v1/jobs/{job_id}*`는 HMAC 서명 없이 128비트 난수 `job_id`로 접근을 허용한다. `job_id`가 로그의 `path`와 `job_id` 필드에 남으므로, 로그 수집기·저장소의 열람 권한은 서비스 호출자와 같은 수준으로 제한해야 한다.

### 5.4 컨테이너 내부 프로세스(좀비·`soffice`·RSS) 점검

경량 기반 이미지(`python:3.12-slim`)에는 `ps`(`procps`)가 들어 있지 않으므로, 컨테이너 안의 좀비 프로세스 수·잔류 `soffice` 수·프로세스별 RSS는 내장 파이썬으로 `/proc/*/status`를 읽어 확인한다.

```bash
docker exec docengine-server /opt/venv/bin/python -c '
import pathlib
zombies = soffice = 0
for p in sorted(pathlib.Path("/proc").iterdir(), key=lambda x: int(x.name) if x.name.isdigit() else -1):
    if not p.name.isdigit(): continue
    try: st = (p / "status").read_text().splitlines()
    except OSError: continue
    name = next((l.split(":",1)[1].strip() for l in st if l.startswith("Name:")), "")
    state = next((l.split(":",1)[1].strip() for l in st if l.startswith("State:")), "")
    rss = next((int(l.split()[1]) // 1024 for l in st if l.startswith("VmRSS:")), 0)
    zombies += state.startswith("Z")
    soffice += ("soffice" in name or "oosplash" in name)
    print(f"pid={p.name} name={name} state={state} rss={rss}MiB")
print(f"zombies={zombies} soffice={soffice}")
'
```

## 6. 보안

- **요청 서명(HMAC-SHA256)**: 환경 변수 `DOCENGINE_HMAC_SECRET`(또는 파이썬 코드의 `ServerConfig.hmac_secret`)에 비밀 값을 주면 본문을 보내는 `POST /v1/convert`, `/v1/jobs`, `/v1/render`, `/v1/locate`에서 `X-Docengine-Signature` 헤더(요청 원본 바이트의 HMAC-SHA256 16진 소문자)를 검증해 서명이 없거나 맞지 않는 요청을 `401 UNAUTHORIZED`로 거절한다. `DOCENGINE_HMAC_SECRET`이 미설정이거나 빈 문자열(`""`)이면 서명 검사를 하지 않으며, 값이 있으면 공백만 있는 값도 포함해 앞뒤 공백을 자르지 않고 UTF-8 바이트 그대로 쓴다. 명령줄 인자(`ps` 출력 노출 방지)는 두지 않으며, 비밀 값은 시작·접근·오류 로그, `/v1/health`, `/metrics`, `ServerConfig` 문자열 표현(`repr`) 어디에도 출력하지 않는다. 작업자 프로세스와 그 자식 `soffice`를 띄울 때는 환경에서 `DOCENGINE_HMAC_SECRET`을 빼지만, 서버 부모 프로세스 환경에는 남는다. 컨테이너에서는 이미지나 저장소에 비밀 값을 넣지 말고 런타임 환경 변수(`docker run -e`, Kubernetes `Secret`)로 주입하며, 필요하면 앞단 리버스 프록시·API 게이트웨이 인증과 함께 쓴다.
- **`perl-base` 제거**: 파이썬 서버는 perl을 쓰지 않지만 `python:3.12-slim`에는 필수 패키지 `perl-base`가 들어 있어, perl 취약점(CVE)을 이유로 이미지 반입 검사에서 걸릴 수 있다. `deploy/Dockerfile`은 `.deb` 설치를 모두 마친 같은 `RUN` 안에서 `dpkg --purge --force-remove-essential --force-depends perl-base`로 지우고, 최종 단계에서 파일 시스템을 한 층으로 펴서 기반 이미지 층에 있던 perl 파일도 남기지 않는다. 그래서 반입 검사가 최종 파일 시스템만 보든 층 tar를 하나씩 보든 완성 이미지에는 perl이 없다. `deploy/verify.sh`는 빌드한 이미지에 `perl` 명령이나 `perl-base` 패키지가 남아 있거나, 어느 층 tar에든 perl-base 파일이 있으면 실패한다. 원본 `python:3.12-slim`과 perl을 지운 기반 모두 제거 뒤에 `soffice`·`hwp5`·`hwpx`·`docx`·`txt` 변환이 통과한다. 이미지 안에서 `apt-get`·`dpkg`로 패키지를 더 설치하면 debconf를 쓰는 설치 스크립트가 perl이 없어 실패할 수 있으므로, 패키지를 더 넣으려면 `deploy/Dockerfile`의 같은 `RUN` 안, perl-base 제거 앞에 넣고 묶음을 다시 만든다.
- **묶음 안 `perl-base` `.deb`**: 묶음 폴더의 `apt/perl/`에는 perl을 지운 기반 이미지에서 빌드하는 동안만 쓰는 perl-base `.deb`가 들어 있다(1.2절). 이 파일은 이미지에 들어가지 않지만 묶음을 옮기고 보관하는 동안 남는다. 2026-12-17 사내 반입 검사의 패키지 취약점 검사는 이 `.deb`를 검출하지 않았다. 이후 검사가 이 `.deb`를 막으면 이 묶음은 반입할 수 없고 완성 이미지를 반입해야 한다(1.2절).
- **네트워크 격리**: docengine 컨테이너는 실행 중 외부 인터넷에 접속할 필요가 전혀 없다(OCR 모델·글꼴·LibreOffice 모두 내장, LibreOffice 프로필에 `BlockUntrustedRefererLinks=true`와 매크로 실행 금지 설정 포함). Docker 내부 전용 네트워크(`docker network create --internal`, `deploy/compose.yaml`의 `internal: true`)나 Kubernetes `NetworkPolicy`로 외부 egress를 차단하기를 권장한다.
- **조판 비용 상한과 남는 위험**: hwp5·hwpx는 조판이나 쪽 깨짐 신호가 입력 크기의 제곱으로 도는 입력(아주 큰 행 병합, 한 문단의 컨트롤 수천 개, 아주 큰 글자, 압축비 300배를 넘는 스트림)을 막는다. hwp5는 조판 전에 레코드로 세어 `LIMIT_EXCEEDED`(422)로 끝낸다. 머리말·바탕쪽처럼 쪽마다 되풀이해 그린 큰 글자는 조판 중에 쪽마다 세어 멈추므로, 앞 쪽을 보낸 뒤면 200 응답 패키지 끝 `error.json`의 `LIMIT_EXCEEDED`로 끝난다. hwpx는 압축비를 넘으면 `LIMIT_EXCEEDED`, 나머지는 흐름 보기로 끝낸다. 다만 스트림마다와 전체 합 모두 압축비가 300배 아래이고 레코드 100만 개 안인 hwp5는 실제 큰 문서와 구별되지 않아 조판에 2분 남짓 걸릴 수 있다(측정: 짧은 문단 28만~30만 개, 압축비 322~342배에서 124~130초). 이런 파일은 처리 시간 상한(240초)이 `LIMIT_EXCEEDED`로 끝낸다. 그동안 작업자 하나가 이 문서에 묶인다.
- **최소 권한·읽기 전용**: 기본 비루트 사용자(`10001:10001`)를 유지하고 `--read-only`, `--tmpfs /tmp:rw,nosuid,size=2g`, `--security-opt no-new-privileges:true`, `--cap-drop ALL`로 실행한다.
- **샌드박스 런타임(선택, 확인하지 못함)**: 외부에서 들어오는 비신뢰 문서를 커널 수준에서 더 강하게 격리해야 하면 gVisor(`runsc`)나 Kata Containers 같은 샌드박스 런타임을 고려할 수 있다. 다만 이 저장소에서는 gVisor·Kata 환경에서 `RLIMIT_AS`와 LibreOffice 동작을 직접 확인하지 못했다.

## 7. 업그레이드와 되돌리기

### 7.1 이미지 태그 규칙

- `:latest` 태그를 쓰지 않는다. `docengine-server:<패키지 판>-<커밋 단축 SHA>-<구성>`(예: `docengine-server:0.0.2-bc83c1c-full`, `docengine-server:0.0.2-bc83c1c-no-lo`)처럼 불변 태그를 붙인다.
- 이전 운영 버전의 이미지는 되돌리기를 위해 사내 레지스트리와 호스트에 최소 직전 1~2판을 남겨 둔다.

### 7.2 정본 스키마 버전 변경과 재처리 판단(`api.needs_reprocess`)

현재 판은 `SCHEMA_VERSION = "1.2"`, `RESULT_VERSION = ResultVersion(document_model=1, page_model=1)`, `VIEW_OUTPUT_VERSION = 1`, `FLOW_VIEW_VERSION = 2`다(`src/docengine/model/types.py`). 업그레이드 뒤 기존에 저장해 둔 정본 JSON이나 뷰 패키지를 다시 변환해야 하는지는 `docengine.api.needs_reprocess(canonical)` 또는 `docengine.model.versions.needs_reprocess(...)`로 판단한다.

| 판 차이 | `versions.needs_reprocess` 수준 | `api.needs_reprocess` 반환 | 운영 조치 |
|---|---|---|---|
| 스키마 주 판(major)이 2판 이상 뒤처짐(예: 저장 `1.x` → 서버 `3.0`) | `Reprocess.REQUIRED` | `True` | 저장된 결과를 반드시 다시 변환한다 |
| 스키마 주 판이 1판 뒤처지거나 부 판(minor)이 뒤처짐(예: `1.1` → `1.2`), 또는 `document_model`·`page_model`·`view_output` 판이 뒤처짐 | `Reprocess.RECOMMENDED` | `True` | 새 필드(예: 1.1의 `figures`, 1.2의 `Element.image_ref`)나 품질 개선이 필요하면 점진적으로 다시 변환한다 |
| 저장 판이 같거나 더 새 판임(예: 되돌리기 직후 `1.2` 저장물을 `1.1`과 비교) | `Reprocess.NONE` | `False` | 다시 변환하지 않는다 |

#### 릴리스 전 판 올리기 점검 규칙과 두 서명(`parse_signature`·`view_signature`)

변환 서버의 `GET /v1/health`와 서버가 내보내는 패키지 `head.json`은 재처리 대상을 한눈에 비교할 수 있도록 두 서명을 싣는다(`docengine.model.versions.parse_signature`, `view_signature`).

- `parse_signature`: `s<SCHEMA_VERSION>:dm<document_model>:ocr<검출8자리+인식8자리|off>`(OCR이 켜진 요청에 한해 `:nofurn`, `:playout` 접미사 포함).
- `view_signature`:
  - `GET /v1/health`는 기본 서명 `pm<page_model>:vo<VIEW_OUTPUT_VERSION>`(현재 `pm1:vo1`)을 유지하고, 오피스 조판기 가용 상태 `office_renderer`(`"libreoffice"` 또는 `"none"`), 서버 시작 시 1회 확인한 `libreoffice_version`(예 `"26.2.6.3"`, 없거나 조판기가 꺼져 있으면 `null`), 흐름 보기 판 `flow_view_version`(정수, 현재 `2`)을 별도 키로 낸다.
  - 서버가 내보내는 패키지 `head.json`의 `view_signature`는 문서별로 접미사를 붙인다. 기본 `pm<page_model>:vo<VIEW_OUTPUT_VERSION>` 뒤에 패키지에 `flow.html`이 들어가면 `:fl<FLOW_VIEW_VERSION>`, 그 문서의 쪽을 LibreOffice 조판으로 실제로 만들었으면 `:lo<주판>.<부판>`을 차례로 붙인다(예: `hwp5`·`hwpx`·`pdf`·이미지 `pm1:vo1`, LibreOffice `docx`·`pptx`·`odt`·`odp`·`txt`·`html`·`md` 및 변환 뒤 조판한 `doc`·`ppt`·`xls` `pm1:vo1:lo26.2`, 인쇄 영역이 있는 `xlsx`·`ods`와 `csv` `pm1:vo1:fl2:lo26.2`, 조판하지 못한 `hwpx`, 인쇄 영역 없는 `xlsx`·`ods`·`xls` `pm1:vo1:fl2`, 조판기가 없거나 꺼진 오피스 문서와 `txt`·`html`·`md`·`csv` `pm1:vo1:fl2`).
  - LibreOffice가 설치돼 있어도 개별 문서의 쪽 조판이 실패해 0쪽으로 내려간 오피스 문서(`docx`·`pptx`·`xlsx` 변환을 마친 뒤 쪽 조판만 실패한 `doc`·`ppt`·`xls` 포함)는 `RENDER_DEGRADED` 경고와 함께 `:lo` 없이 `pm1:vo1:fl2`가 된다(`doc`·`ppt`·`xls`는 LibreOffice가 없거나 꺼졌거나 OOXML 변환 자체가 실패할 때만 `MISSING_COMPONENT` 오류로 종료). 반대로 1쪽 이상 만든 뒤 PDF 변환 도중 부분 실패한 문서는 정본 `engine_log`에 `layout_backend`를 남겨 스트리밍·보관·작업 경로 모두 실제 조판 판(`:lo<주판>.<부판>`)을 유지한다.
  - LibreOffice로 조판했더라도 실행 결과나 PDF 메타데이터에서 주·부 판 숫자(`<정수>.<정수>`)를 읽지 못한 경우(`unknown` 등)에는 `:lo` 접미사를 붙이지 않는다(쪽 전용은 `pm1:vo1`, 흐름 보기가 함께 있으면 `pm1:vo1:fl2`). 이 경우 추후 LibreOffice 판을 올려도 서명 비교만으로는 재처리 대상으로 잡히지 않는다.
  - 따라서 0.0.4의 「`health`의 두 서명 = 새 필드 없는 패키지 `head.json`의 두 서명」 규칙은 `hwp5`·`pdf`·이미지 문서에서 그대로 성립하고, 흐름 보기나 LibreOffice 조판을 거치는 문서는 위 접미사만큼 다르다.
  - 환경 변수 `DOCENGINE_OFFICE_RENDERER=none`을 주면 시작 시 판 확인·`/v1/ready` 준비 확인·변환 전체에서 LibreOffice를 부르지 않으며, `office_renderer`가 `"none"`으로 표시되고 쪽 보기가 필요한 오피스 문서는 `RENDER_DEGRADED` 경고와 흐름 보기(`pm1:vo1:fl2`)로, `txt`·`html`·`md`·`csv`는 경고 없는 흐름 보기(`pm1:vo1:fl2`, 0.0.6과 같은 출력)로, `doc`·`ppt`·`xls`는 `MISSING_COMPONENT`로 끝난다. 값이 없거나 `libreoffice`이면 기본 동작이며, 그 밖의 값은 서버가 시작을 거부한다(종료 코드 2).

릴리스 전에 아래 다섯 가지 변경 여부를 점검해 해당 판 상수를 올린다.

| 변경 내용 | 올릴 상수 | 바뀌는 서명 | 호출하는 서비스가 다시 만들어야 할 것 |
|---|---|---|---|
| 같은 입력 문서에서 정본·markdown·청크·docparse 호환 출력 가운데 하나라도 바뀌는 변경(청크 판을 서명에 따로 넣지 않으므로 청크 규칙만 바뀌어도 올린다) | `RESULT_VERSION.document_model` | `parse_signature` (`dm` 값) | 파싱 산출물(정본·markdown·청크·검색 색인)을 다시 만든다. 쪽 보기는 다시 만들지 않는다 |
| 정본의 쪽 모델(`pages`의 그리기 항목·글자 위치)이 바뀌는 변경 | `RESULT_VERSION.page_model` | `view_signature` (`pm` 값) | 뷰 패키지와 쪽 보기 산출물을 다시 만든다. 파싱·검색 색인은 다시 만들지 않는다 |
| 정본은 같고 쪽 SVG·글 층·공통 패키지 파일 구성이 바뀌는 변경 | `VIEW_OUTPUT_VERSION` | `view_signature` (`vo` 값) | 모든 형식의 뷰 패키지를 다시 만든다. 파싱·검색 색인은 다시 만들지 않는다 |
| 쪽 SVG·글 층은 그대로이고 흐름 보기(`flow.html`·`flow.css`·시트 탭)만 바뀌는 변경 | `FLOW_VIEW_VERSION` | `head.json`의 `view_signature` (`:fl` 값), `/v1/health`의 `flow_view_version` | `flow.html`이 있는 문서의 뷰 패키지만 다시 만든다. `hwp5`·`pdf`·이미지·쪽 전용 패키지는 다시 만들지 않는다 |
| 정본 스키마 필드가 바뀌는 변경 | `SCHEMA_VERSION` | `parse_signature` (`s` 값) | 저장된 정본과 파싱 산출물을 다시 만든다(부 판 추가는 필요 시 점진 재처리, 주 판 2판 이상 차이는 필수 재처리) |

OCR 모델 파일을 교체하거나 `DOCENGINE_OCR_MODEL_DIR`을 비우면 판 상수를 올리지 않아도 `parse_signature`의 `ocr` 표지만 바뀌고, 서버의 LibreOffice 주·부 판을 올리면 LibreOffice 조판을 거친 오피스 문서의 `:lo` 접미사만 바뀌므로 호출하는 서비스는 영향받는 문서만 선택적으로 다시 만들 수 있다.

### 7.3 업그레이드와 되돌리기 절차

1. **사전 검증**: 새 묶음의 `sha256sum -c SHA256SUMS.txt` 통과 후 `--network none`으로 이미지를 빌드하고 `deploy/verify.sh`로 동작을 확인한다.
2. **롤링 교체**: 새 태그 인스턴스를 띄우고 `/v1/ready`가 `200`이 된 뒤 부하 분산기에 편입한다. 기존 인스턴스에는 `SIGTERM`(`docker stop -t 330` 또는 k8s `terminationGracePeriodSeconds: 330`)을 보내 진행 중 요청이 끝난 뒤 내린다.
3. **되돌리기(rollback) 시 확인할 것**:
   - 이미지 태그를 직전 안정 태그로 바꿔 다시 띄운다.
   - 새 판에서 새로 추가된 환경 변수나 옵션을 배포 설정에 넣었었다면, 이전 판이 그 값을 모르는지 확인하고 함께 원복한다(잘못된 CLI 옵션은 종료 코드 2로 시작을 막는다).
   - 새 판이 저장한 정본을 이전 판이 읽는 경우, 이전 판 코드가 새 스키마의 필드를 무시하고 읽을 수 있는지 확인한다(`1.0` ↔ `1.1`처럼 부 판 변경은 하위 호환이나 주 판 변경은 사전 확인 필요).
   - 업그레이드·되돌리기 모두 컨테이너가 재시작되므로 인스턴스 메모리에 있던 `/v1/jobs` 상태와 결과는 사라진다. 호출 클라이언트가 `404`를 받으면 재제출할 수 있게 공지·설계한다.

## 8. 알려진 한계와 확인하지 못한 것

### 8.1 호스트 운영체제와 메모리 상한(`RLIMIT_AS` vs cgroup)의 한계

- **macOS·Windows 호스트**: `RLIMIT_AS`는 리눅스에서만 지켜진다(macOS는 무시, Windows는 미지원). macOS·Windows 개발 환경에서 띄울 때는 반드시 리눅스 컨테이너 메모리 상한으로 격리한다.
- **`README.md` 「변환 메모리」 여섯 가지 한계 요약**:
  1. 리눅스 전용(`RLIMIT_AS`는 리눅스 컨테이너 안에서만 유효).
  2. 파이썬 API 직접 호출 시 `api.to_json`·`api.chunk` 후처리는 호출자 프로세스에서 상한 없이 돈다(변환 서버는 모든 출력 생성을 작업자 풀 안에서 처리하므로 해당 없음).
  3. 작업자 풀은 시작·OCR 사전 적재 직후 가상 주소 공간(`VmSize`)을 기준값으로 고정하고, 작업 뒤 잔류 주소 공간이 기준보다 `256 MiB` 넘게 늘면 작업자를 교체한다. 작업 사이 복원을 위해 소프트 상한만 건다.
  4. `retention_seconds > 0`이거나 `InFlight` 결과 공유가 일어나면 변환된 정본이 서버 본체 프로세스로 전달되므로 그만큼 서버 본체 메모리를 쓴다.
  5. 이 컨테이너 이미지는 외부 docker가 아니라 **컨테이너 안 `soffice`를 직접 실행**하므로 `soffice`가 작업자의 `RLIMIT_AS`를 그대로 물려받는다(외부 docker LO 사용 시 cgroup과 `RLIMIT_AS`가 따로 걸려 상한의 2배까지 쓰던 문제가 줄어든다). 다만 `RLIMIT_AS`는 예약 가상 주소 공간(`VmPeak`)을 세고, 컨테이너 `--memory`는 커널 cgroup 실제 메모리(RSS + 페이지 캐시)를 센다.
  6. `DOCENGINE_MEMORY_LIMIT_MIB`를 수백 MiB 수준으로 지나치게 낮추면 glibc·OpenBLAS·LibreOffice 네이티브 코드가 할당 실패로 `LIMIT_EXCEEDED` 대신 `ENGINE_CRASH`나 `RENDER_DEGRADED`로 끝날 수 있다.

### 8.2 확인하지 못한 환경

- **RHEL 9.4 호스트 실기**: 이번 빌드와 부하 검증은 Linux 7.0.0 x86_64 호스트(Docker Engine 29.10.1, cgroup v2)에서 수행했다. RHEL 9.4 실기의 Podman·SELinux(`:Z` 레이블 필요 여부) 환경에서는 실행하지 못했다.
- **Kubernetes 실기 클러스터**: `deploy/k8s-deployment.yaml`은 작성만 했고 실제 클러스터에 적용해 확인하지 못했다.
- **Docker Compose 실운영**: `deploy/compose.yaml`은 `docker compose config` 문법 검사만 통과시켰고 `docker compose up`으로 장시간 실행하지는 않았다.
- **샌드박스 런타임(gVisor·Kata)**: 실행하지 못했다.
- **사내 perl 제거 기반 이미지와 반입 검사**: perl을 지운 기반은 `python:3.12-slim`에서 `perl-base`만 지운 이미지로 실험했다. 사내의 실제 기반 이미지(다른 패키지를 더 빼거나 넣었을 수 있음)로 빌드하지 못했다. 2026-12-17 반입 검사에서 perl-base `.deb`가 든 묶음은 패키지 취약점 검사를 통과했지만, libxml2를 빼고 해시 목록 이름과 LibreOffice 담는 방식을 바꾼 새 묶음과 완성 이미지가 사내 반입 검사 전체를 통과하는지는 확인하지 못했다.
