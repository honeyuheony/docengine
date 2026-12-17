# mission-16 perlb20 노드: perl 없는 기반 이미지로 서버 이미지를 빌드하는 perl-base 묶음 방식

이 문서는 mission-16의 `perlb20` 노드(출발 커밋 `develop` `95ad725`, 브랜치 `mission/perlb20`)에서 한 일과 실측 결과를 정리합니다. 사내에서 perl을 지운 기반 이미지만 쓸 수 있는 폐쇄망에서도 서버 이미지를 빌드할 수 있게, 오프라인 묶음에 `perl-base` `.deb`를 넣고 `deploy/Dockerfile`·`deploy/verify.sh`를 고쳤습니다.

## 1. 배경

서버 이미지는 빌드 중 `tini`, LibreOffice 런타임 라이브러리, 글꼴 6종, LibreOffice 26.2.6.3 `.deb`를 설치합니다. 0.0.6까지의 `deploy/Dockerfile`은 이 설치를 `RUN` 두 개로 나눠 하고, 사용자 만들기 뒤 별도 `RUN`에서 `perl-base`를 지웠습니다. 이 구조에는 두 가지 한계가 있었습니다.

- perl을 지운 기반 이미지로는 빌드가 실패했습니다. `x11-common`과 `fontconfig-config`의 설치 뒤 스크립트(postinst)가 debconf의 `/usr/share/debconf/frontend`(첫 줄이 `#!/usr/bin/perl`)를 부르다가 종료 코드 127로 끝나고, 두 패키지에 기대는 `libice6`·`libsm6`·`libfontconfig1`·`fontconfig`·`libcairo2`도 설정되지 못했습니다(19차 deploy19 노드의 빌드 로그).
- 원본 `python:3.12-slim`으로 빌드해 perl을 지워도, perl 파일은 아래 층에 그대로 남았습니다. 위 층의 지운 표시(whiteout: 아래 층 파일을 가리는 빈 항목)는 최종 파일 시스템에서만 파일을 감추므로, 층 tar를 하나씩 읽는 반입 검사에는 perl이 보입니다.

이번 노드의 끝선은 다음 두 줄입니다.

- `c1`: --server-image 묶음에 고정 판 perl-base .deb와 SHA-256이 들고, Dockerfile이 perl 없는 기반에서만 그것을 설치해 LibreOffice·글꼴·tini 설치와 perl-base 제거를 한 RUN 안에서 끝낸다.
- `c2`: perl 없는 기반과 원본 python:3.12-slim 두 경우 모두 --network none --no-cache 빌드와 deploy/verify.sh가 통과하고, 완성 이미지의 모든 층 tar에 usr/bin/perl과 perl-base 파일이 없다.

## 2. 결과 요약

| 끝선 | 결과 | 근거 |
|---|---|---|
| `c1` | 통과 | 3.1절(묶음 `bundle.json`·`SHA256SUMS`의 perl-base 항목), 3.2절(한 `RUN` 구조), 시험 4절 |
| `c2` | 통과 | 5.1절 표(세 빌드 모두 `--network none --no-cache` rc=0, verify.sh rc=0, 층 2/2개에 perl-base 파일 없음) |

계획을 바꾼 곳이 하나 있습니다. `python:3.12-slim`의 Debian rootfs 층에 perl-base 파일이 들어 있고 19차 perl 없는 기반 이미지도 그 층을 그대로 품고 있으므로, `FROM <기반>` 위에 층을 쌓는 한 c2의 「모든 층」 조건은 어느 기반에서도 지킬 수 없습니다(3.3절의 실측). 지휘자 결정에 따라 최종 단계를 `FROM scratch`로 두고 파일 시스템을 한 층으로 폈습니다.

## 3. 바꾼 것

### 3.1 묶음: perl-base `.deb` 고정(`tools/build_offline_bundle.py`, 커밋 `acd309c`)

- `--server-image`이면 늘 기반 이미지(기본 `python:3.12-slim`) 안에서 `apt-get install --download-only --reinstall perl-base`로 `.deb`를 받아 `apt/perl/`에 둡니다. `tini`·LibreOffice `.deb`를 받는 `download_apt_packages`를 그대로 쓰고, 기반에 이미 깔린 패키지라 `--reinstall`만 더했습니다. 이 인자가 없으면 apt는 이미 깔린 perl-base를 받지 않습니다.
- 받은 파일 이름(`<이름>_<버전>_<아키텍처>.deb`, epoch 콜론은 `%3a`)에서 Debian 버전을 읽어 `bundle.json`의 `server_image.perl_base`에 `package`·`version`·`file`·`sha256`·`bytes`를 적습니다. 파일은 `SHA256SUMS`에도 들어갑니다. `uv.lock`의 wheel처럼, 묶음을 만들 때의 버전과 해시가 그 묶음에 고정됩니다.
- 받은 `.deb`가 perl-base 하나가 아니면 묶음을 만들지 않고 실패합니다.
- `INSTALL.md`의 서버 이미지 안내에 `--build-arg BASE_IMAGE=<이미지>`를 적었습니다.

실제 묶음(`bundle-acd309c`, `--server-image --ocr-models`)의 값은 아래와 같습니다. 지휘자가 따로 받아 둔 파일과 SHA-256이 같습니다.

```json
"perl_base": {
  "package": "perl-base",
  "version": "5.40.1-6+deb13u1",
  "file": "apt/perl/perl-base_5.40.1-6+deb13u1_amd64.deb",
  "sha256": "b795464137a0f4d443fc9284f4b93e883fb83883cb533adf300ac660807a352a",
  "bytes": 1666320
}
```

### 3.2 Dockerfile: 설치와 제거를 한 `RUN`으로(`deploy/Dockerfile`, 커밋 `1af6c7c`)

`runtime` 단계의 `.deb` 설치 `RUN` 두 개와 perl-base 제거 `RUN`을 하나로 합쳤습니다. 순서는 다음과 같습니다.

1. `INCLUDE_LIBREOFFICE`가 `0`·`1`이 아니면 바로 실패합니다(전에는 LibreOffice 단계에서 검사했습니다).
2. `command -v perl`이 실패하면 묶음의 `apt/perl/perl-base_*.deb`가 정확히 하나인지 보고 `dpkg -i`로 깝니다. perl이 있으면 건너뜁니다.
3. `tini` `.deb`를 설치합니다.
4. `INCLUDE_LIBREOFFICE=1`이면 LibreOffice 런타임·글꼴 `.deb`와 LibreOffice 26.2.6.3을 설치합니다.
5. `dpkg -s perl-base`가 성공하면 `dpkg --purge --force-remove-essential --force-depends perl-base`로 지웁니다.

`INCLUDE_LIBREOFFICE=0`에서도 2·3·5단계는 같게 돕니다. 사용자 만들기(`groupadd`·`useradd`)와 OCR 모델 복사는 perl을 쓰지 않으므로 제거 뒤에 둡니다.

### 3.3 Dockerfile: 최종 단계에서 층 펴기(`deploy/Dockerfile`, 커밋 `1af6c7c`)

`docker save docengine-base:py312-slim-noperl-20261216`을 층별로 풀어 보면, perl을 지운 기반에도 perl 파일이 남아 있습니다(원자료 `probe_layers.py`).

| 층(blob 앞 8자리) | 항목 수 | perl-base 관련 항목 |
|---|---:|---|
| `40748add`(Debian 13 rootfs) | 3,269 | `usr/bin/perl`, `usr/bin/perl5.40.1`, `usr/share/doc/perl-base/*` 등 |
| `e3e42809`(python 설치) | 1,828 | `var/lib/dpkg/info/perl-base.list` |
| `835de26e`(perl-base 제거) | 23 | 지운 표시 `usr/bin/.wh.perl`, `usr/share/doc/.wh.perl-base` 등 |

그래서 `runtime` 단계 뒤에 아래 최종 단계를 더했습니다.

- `FROM scratch`에서 `COPY --from=runtime / /`로 `runtime` 단계의 파일 시스템을 한 층으로 복사합니다.
- `FROM scratch`는 기반 이미지 Config를 물려받지 않으므로 `python:3.12-slim`(3.12.16)의 ENV(`LANG`, `GPG_KEY`, `PYTHON_VERSION`, `PYTHON_SHA256`; `PATH`는 runtime 값)와 runtime 단계 ENV를 다시 적고, `USER`·`WORKDIR`·`EXPOSE`·`STOPSIGNAL`·`HEALTHCHECK`·`ENTRYPOINT`를 최종 단계로 옮겼습니다. 기반 이미지 `CMD ["python3"]`는 0.0.6에서도 `ENTRYPOINT`가 비웠으므로 Cmd는 그대로 `null`입니다. 두 기반 모두 LABEL은 없습니다.

### 3.4 verify.sh와 층 검사 도구(커밋 `ea051c7`, `1af6c7c`)

- `deploy/verify.sh`는 환경 변수 `BASE_IMAGE`가 있으면 `--build-arg BASE_IMAGE=<값>`을 넘기고, 비어 있으면 Dockerfile 기본값으로 빌드합니다.
- 빌드 직후, 기존의 컨테이너 안 `command -v perl`·`dpkg -s perl-base` 확인에 이어 `docker save <이미지> | python3 -I deploy/check_image_layers.py --deb <묶음의 perl-base .deb>`를 실행합니다.
- `deploy/check_image_layers.py`는 `docker save` 출력을 디스크에 풀지 않고 흘려 읽으며, 층 tar마다 (가) 묶음 perl-base `.deb`의 `data.tar`에 든 파일 경로(디렉터리 제외 625개)와 (나) `usr/bin/perl`·`usr/share/doc/perl-base(/…)`·`var/lib/dpkg/info/perl-base.*`를 찾습니다. (나)는 `.deb`에는 없고 설치하면 생기는 dpkg 기록을 잡기 위한 것입니다. `manifest.json`이 적은 층을 하나라도 읽지 못하면 통과로 세지 않고 종료 코드 2로 끝납니다. 종료 코드는 0(없음)·1(있음)·2(검사하지 못함)입니다.

층 검사를 시험이 아니라 verify.sh 안에 둔 이유: 검사 대상은 빌드한 이미지라서 도커와 빌드가 필요하고, 운영자가 사내에서 이미지를 만들 때마다 같은 검사를 받아야 하기 때문입니다. 검사 로직은 별도 스크립트로 떼어 도커 없이 합성 층 tar로 단위 시험할 수 있게 했습니다. 스크립트는 표준 라이브러리만 쓰므로 묶음 없이 저장소의 `deploy/`에서 바로 돕니다.

## 4. 시험

| 시험 | 확인하는 것 | 고치기 전 결과 |
|---|---|---|
| `test_build_offline_bundle.py`의 새 시험 6건 | `--reinstall`을 요청할 때만 붙임, perl-base 버전·해시 기록, epoch `%3a` 복원, perl-base 하나가 아니면 실패, `INSTALL.md`의 `BASE_IMAGE` 안내 | 함수가 없어 오류. 통과 뒤 `--reinstall` 무시·`unquote` 제거·개수 검사 제거·이름 검사 제거 변이마다 해당 시험 실패 |
| `test_deploy_container_config.py`의 새 시험 7건 | `.deb` 설치·perl-base 제거가 한 `RUN`, perl-base 설치가 `command -v perl` 실패 분기 안, 최종 단계가 `FROM scratch`와 `COPY --from=runtime / /` 하나, 최종 단계 ENV가 python 이미지 ENV와 runtime ENV의 합과 같음, 최종 단계의 USER 등, verify.sh가 `BASE_IMAGE`를 넘기거나 비우면 넘기지 않음(가짜 `docker`로 인자 기록) | 0.0.6 Dockerfile·verify.sh에서 단언 실패 5건(`assert 3 == 1`, `assert 0 == 1`, `FROM scratch` 아님, ENV 다름, `BASE_IMAGE` 인자 없음). USER 등 시험과 `BASE_IMAGE`를 비운 경우 시험은 옮길 때 빠뜨리지 않게 지키는 시험이라 처음부터 통과 |
| `test_check_image_layers.py` 5건 | `.deb` 목록의 파일이 든 층, dpkg 기록이 든 층, gzip 층, 디렉터리만 겹치는 층, manifest 층 누락(종료 코드 2) | 파일이 없어 실패. 통과 뒤 판정 다섯 곳을 하나씩 깬 변이마다 해당 시험 1건 실패 |

실제 자료로도 확인했습니다. 원본 `python:3.12-slim`(층 4개)을 검사하면 rootfs 층에서 621개, python 층에서 1개 경로를 찾아 종료 코드 1로 끝납니다(`layers-python312slim.txt`).

## 5. 실측

모든 빌드는 이 기계(Linux 7.0.0 x86_64, Docker Engine 29.10.1, containerd 이미지 저장소)에서 같은 묶음 `bundle-acd309c`로 했습니다. 묶음의 `Dockerfile`은 커밋 `1af6c7c`의 `deploy/Dockerfile`과 같습니다(diff 0줄). 검증 포트는 18213입니다.

### 5.1 두 기반의 빌드·verify.sh·층 검사

| 항목 | perl 없는 기반, LO=1 | 원본 `python:3.12-slim`, LO=1 | perl 없는 기반, LO=0 |
|---|---|---|---|
| 기반 이미지 | `docengine-base:py312-slim-noperl-20261216` | `python:3.12-slim`(`sha256:5b5fe805…`) | `docengine-base:py312-slim-noperl-20261216` |
| 완성 이미지 태그 | `docengine-server:perlb20-noperl-lo1` | `docengine-server:perlb20-slim-lo1` | `docengine-server:perlb20-noperl-lo0` |
| `--network none --no-cache` 빌드 | rc=0, 79초 | rc=0, 68초 | rc=0, 25초 |
| 캐시를 쓴 단계 | 기반 이미지 `FROM`뿐 | 기반 이미지 `FROM`뿐 | 기반 이미지 `FROM`뿐 |
| perl-base 설치 단계 | `Setting up perl-base (5.40.1-6+deb13u1)` | 건너뜀(기반에 perl 있음) | `Setting up perl-base (5.40.1-6+deb13u1)` |
| perl-base 제거 | `Removing perl-base`(같은 `RUN`) | `Removing perl-base`(같은 `RUN`) | `Removing perl-base`(같은 `RUN`) |
| `deploy/verify.sh` | rc=0 | rc=0 | rc=0(`INCLUDE_LIBREOFFICE=0`) |
| 컨테이너 안 `perl`·`perl-base` | 없음 | 없음 | 없음 |
| 층 검사 | 층 2/2개, perl-base 파일 없음 | 층 2/2개, perl-base 파일 없음 | 층 2/2개, perl-base 파일 없음 |
| verify.sh 변환 확인 | hwp5 pages=1, docx pages=1·degraded=False, 동시 부하 12/12, jobs·metrics 통과, ExitCode=0 | 같음 | hwp5 pages=1, docx degraded=True(LO 제외 규칙), 동시 부하 12/12, ExitCode=0 |

원자료: `build-noperl-lo1.log`, `build-slim-lo1.log`, `build-noperl-lo0.log`, `verify-noperl-lo1.log`, `verify-slim-lo1.log`, `verify-noperl-lo0.log`.

### 5.2 층을 펴기 전과 Config·파일 비교

층을 펴기 전 이미지는 커밋 `1af6c7c` Dockerfile에서 최종 단계만 뺀 사본(`Dockerfile.unflattened`: 같은 한 `RUN` 구조이고 `USER` 등은 runtime 단계에 둠)으로 빌드했습니다.

| `docker inspect` Config 항목 | 두 기반 모두 펴기 전과 같음 |
|---|---|
| `Env`(순서 포함) | 예 |
| `Cmd` | 예(`null`) |
| `Entrypoint` | 예 |
| `User` | 예(`10001:10001`) |
| `WorkingDir` | 예(`/tmp`) |
| `ExposedPorts` | 예(`8000/tcp`) |
| `StopSignal` | 예(`SIGTERM`) |
| `Healthcheck` | 예 |
| `Labels`, `Volumes`, `OnBuild`, `Shell` | 예(모두 `null`) |

파일 시스템은 두 이미지 안에서 root로 `find / -xdev`(`/proc`, `/sys`, `/dev`와 실행 때 바인드되는 `/etc/hosts`·`/etc/hostname`·`/etc/resolv.conf` 제외)를 돌려 경로·권한·소유자·크기·링크 대상·링크 수를 비교했습니다. 두 기반 모두 항목 26,719개가 같고, 다른 줄은 디렉터리 34개의 크기와 링크 수뿐이었습니다. overlayfs가 여러 층을 합친 디렉터리에 보고하는 메타데이터라서 내용 차이가 아닙니다. 디렉터리가 아닌 항목은 모든 열이 같습니다(원자료 `files-*-unflattened.tsv`, `files-*-final.tsv`, `config-compare-*.md`).

층 검사를 펴기 전 이미지에 돌리면 perl 없는 기반은 층 10개, 원본 기반은 층 9개에서 rootfs 층 621개·python 층 1개 경로를 찾아 실패합니다(`layers-*-lo1-unflattened.txt`). 한 `RUN` 구조만으로는 c2를 채우지 못하고, 층 펴기가 남은 perl 파일을 없앴다는 근거입니다.

### 5.3 층 수·크기·빌드 시간

| 이미지(LO=1, OCR=1) | 층 수 | 크기(`docker inspect` `.Size`, 바이트) |
|---|---:|---:|
| 0.0.6 구조(`95ad725` Dockerfile), `python:3.12-slim` | 11 | 1,874,325,243 |
| 한 `RUN` 구조, 펴기 전, `python:3.12-slim` | 9 | 1,873,231,146 |
| 한 `RUN` 구조, 펴기 전, perl 없는 기반 | 10 | 1,873,531,215 |
| 이번 구조(펴기), `python:3.12-slim` | 2 | 1,854,208,856 |
| 이번 구조(펴기), perl 없는 기반 | 2 | 1,854,213,479 |
| 이번 구조(펴기), perl 없는 기반, LO=0 | 2 | 500,678,302 |

펴면 약 19 MB 줄어듭니다. 아래 층에 남아 있던 perl-base 파일(설치 크기 약 7.8 MB)과, 위 층이 덮어써 가려졌던 옛 파일이 빠지기 때문이라고 추정합니다. 줄어든 내역을 파일별로 세지는 않았습니다. 두 번째 층은 `WORKDIR /tmp`가 만드는 4.1 kB 층입니다. 대가로 기반 이미지 층(약 177 MB, `python:3.12-slim` `.Size` 177,271,216바이트)을 다른 이미지와 나눠 쓰지 못합니다. 운영 기계에 기반 이미지가 이미 있어도 이미지마다 그만큼 더 받고 저장합니다.

빌드 시간은 같은 묶음과 기반(`python:3.12-slim`)으로 0.0.6 구조와 번갈아 쟀습니다(`timing.sh`, `timing.tsv`). 측정 뒤 1분 평균 부하는 3.76이었습니다.

| 경우 | 이번 구조(초) | 0.0.6 구조(초) |
|---|---:|---:|
| 무캐시 첫째 실행 | 59.5 | 47.1 |
| 무캐시 둘째 실행 | 59.0 | 49.2 |
| 바뀐 것 없이 다시 빌드(캐시) | 0.6 | 0.5 |
| `entrypoint.sh` 한 줄만 바꾼 묶음으로 다시 빌드 | 59.5 | 48.8 |

무캐시 빌드는 10~12초 늘었습니다. 둘째 실행 로그에서 내보내기 단계가 26.7초에서 32.9초로, 평탄화 `COPY`가 2.1초, `WORKDIR`이 0.9초였습니다. 묶음 파일을 하나만 바꿔도 다시 빌드 시간이 무캐시와 같은 것은 두 구조가 같습니다. 모든 `RUN`이 묶음 폴더 전체를 바인드 마운트하므로 BuildKit 캐시 키에 묶음 전체 내용이 들어가기 때문입니다.

## 6. 문서

- `docs/ops/README.md` 1.1절: `--server-image`가 `perl-base` `.deb`를 넣는다는 사실, 묶음 폴더의 `apt/perl/`, `.deb` 버전·해시를 묶음을 만들 때 고정한다는 사실을 적었습니다.
- 1.2절: 두 기반(원본, perl을 지운 기반) 가운데 하나를 쓰는 방법, 한 `RUN`의 순서, 묶음 perl-base의 버전·해시와 확인할 곳, 반입 검사가 이 `.deb`를 막으면 이 방식을 쓸 수 없다는 사실, 최종 단계가 기반 ENV를 물려받지 않는다는 주의를 적었습니다.
- 1.3절: `BASE_IMAGE` 빌드 예, 세 단계 구조와 층 두 개, 기반 층을 나눠 쓰지 못하는 대가와 빌드 시간, `GPG_KEY` 경고의 뜻, 크기 표의 새 값, verify.sh의 `BASE_IMAGE`와 층 검사를 적었습니다.
- 6절: perl-base 제거 항목을 최종 파일 시스템과 층별 검사 모두에 perl이 없다는 내용으로 바꾸고, 묶음 안 perl-base `.deb`가 남기는 위험 항목을 더했습니다. 8.2절에 확인하지 못한 환경을 더했습니다.
- `README.md` 오프라인 컨테이너 이미지 절을 같은 사실로 맞췄습니다.

## 7. 남은 위험과 확인하지 못한 것

- **반입 검사**: 사내 반입 검사가 묶음 안 perl-base `.deb`를 막는지, 완성 이미지를 통과시키는지는 확인하지 못했습니다. 막으면 이 방식은 쓸 수 없고, 원본 `python:3.12-slim`을 반입하거나 완성 이미지를 반입해야 합니다.
- **사내 기반 이미지**: perl을 지운 기반은 `python:3.12-slim`에서 `perl-base`만 지운 실험 이미지입니다. 사내 이미지가 다른 패키지를 더 빼거나(예: `apt`·`dpkg`의 일부), ENV를 더 정했거나, 파이썬 버전이 다르면 결과가 달라질 수 있습니다. ENV는 최종 단계에 직접 옮겨야 남습니다.
- **고정한 python ENV**: 최종 단계의 `PYTHON_VERSION=3.12.16`·`GPG_KEY`·`PYTHON_SHA256`은 지금 `python:3.12-slim`에서 옮겨 적은 값입니다. 기반 이미지가 갱신되면 표시값이 실제 파이썬 버전과 어긋날 수 있습니다(서버 동작에는 쓰지 않습니다). 시험은 Dockerfile 안 두 단계의 ENV가 맞는지만 보고, 기반 이미지의 실제 값과는 비교하지 않습니다.
- **`.deb` 수집 기반**: perl을 지운 이미지를 `--base-image`로 주어 `.deb`를 수집하는 경우는 실행하지 못했습니다. 운영 문서에는 수집에는 원본을 쓰라고 적었습니다.
- **파일 속성**: 평탄화 전후 비교는 경로·권한·소유자·크기·링크 대상·링크 수만 봤습니다. 확장 속성(xattr)과 파일 capability는 비교하지 않았습니다.
- **빌드 중 외부 접속**: 모든 빌드를 `--network none`으로 했고 캐시는 기반 이미지 `FROM`만 썼다는 빌드 로그가 근거입니다. 소켓을 따로 기록하지는 않았습니다.
- **빌드 경고**: 최종 단계 `ENV GPG_KEY` 때문에 BuildKit이 `SecretsUsedInArgOrEnv` 경고를 한 줄 냅니다. 공개키 식별 값이라 비밀이 아니지만, 경고는 빌드마다 나옵니다.

원자료(묶음, 빌드 로그, verify.sh 출력, 층 검사 출력, Config·파일 비교, 시간 측정 스크립트와 결과)는 주 checkout의 `data/mission20/perlb20/`에 있습니다.
