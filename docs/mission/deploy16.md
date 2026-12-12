# deploy16 — 오프라인 서버 컨테이너 이미지와 운영 안내 기록

`mission-10` 노드 **deploy16**의 오프라인 컨테이너 이미지 설계·빌드·실행 검증·부하 측정·운영 안내 문서화 기록이다. 이 노드는 `docs/mission/baseline16.md` 6절의 **B-13**(동시 16에서 서버+자손 RSS 최대 `4,735.4 MiB`, LibreOffice가 외부 Docker 컨테이너로 따로 돌아 컨테이너 배포 시 메모리 설계와 내장 실행 구성이 필요함)을 해결한다.

- **출발점**: `develop` 브랜치(`baseline16`·`harden16`·`pool16`·`jobs16` 병합 상태), 작업 브랜치 `mission/deploy16`.
- **이미지 빌드·측정 대상 커밋**: 본 부하·hostile·jobs 측정은 `bc83c1c`, 1라운드 검증 지적(`S1`, `O1`~`O3`, `m1`~`m2`) 반영 후 재빌드·`verify.sh`·S1/O1/O2 재측정은 `8443a7c`. 서버·엔진 코드(`src/`)는 수정하지 않았다.
- **측정 환경**: Linux 7.0.0-44-generic x86_64, AMD Ryzen 5 8600G(논리 코어 12개), 메모리 26.49 GiB(측정 시작 시 가용 `20,701 MiB`), Docker Engine `29.10.1`, cgroup v2(`cgroup2fs`), 컨테이너 포트 `127.0.0.1:18164`. 원자료는 저장소 밖(`data/bench/deploy16/`)에 두었다.

---

## 1. 오프라인 묶음과 이미지 구성

### 1.1 두 단계 빌드 구조

1. **(가) 준비(인터넷이 되는 기계)**: `tools/build_offline_bundle.py`에 `--server-image`, `--skip-libreoffice`, `--base-image`, `--libreoffice-tarball` 옵션을 더했다. `--server-image --ocr-models`를 주면 아래 구성 요소를 한 폴더에 모으고 `SHA256SUMS`와 `bundle.json`으로 고정한다.
   - `wheelhouse/`·`requirements.txt`: 서버 extras(`hwp`, `md`, `pdf`, `image`, `server`, 점수판 전용 `bench` 제외) 23개 wheel(`uv.lock` SHA-256 고정, `57.29 MiB`).
   - `apt/init/`: `python:3.12-slim`(Debian 13 trixie, glibc 2.41) 안에서 `apt-get install --download-only --no-install-recommends`로 받은 `tini` 1개 `.deb`(`0.27 MiB`).
   - `apt/libreoffice/`: 같은 기반 이미지에서 받은 LibreOffice 런타임 공유 라이브러리 13개·글꼴 6종(`fonts-noto-cjk`, `fonts-nanum`, `fonts-liberation2`, `fonts-crosextra-carlito`, `fonts-crosextra-caladea`, `fonts-dejavu-core`)과 전이 의존 합계 52개 `.deb`(`79.66 MiB`).
   - `libreoffice/LibreOffice_26.2.6.3_Linux_x86-64_deb.tar.gz`: TDF 공식 보관소(`downloadarchive.documentfoundation.org`, `tools/m0/libreoffice/Dockerfile`과 같은 출처·판, `207.22 MiB`), 고정 SHA-256 `fd0e8f8f2408dd2e5b90286e60f3f97cf566ba441cd48cfc5bcc68067303e0bc` 대조.
   - `ocr-models/`: PP-OCRv5 ONNX 2파일(`17.46 MiB`, `models.py` SHA-256 고정).
   - `Dockerfile`, `entrypoint.sh`, `healthcheck.py`: `deploy/`에서 복사해 묶음 폴더 단독으로 오프라인 빌드할 수 있게 한다.
2. **(나) 오프라인 빌드(인터넷이 막힌 기계)**: `python:3.12-slim`과 묶음 폴더만으로 `docker build --network none`을 실행한다. `deploy/Dockerfile`은 원격 프론트엔드 조회를 일으키는 `# syntax=` 지시어나 `apt-get update`·`curl`을 쓰지 않고, 멀티스테이지(`wheel-builder`)와 `--mount=type=bind`를 써서 최종 이미지에 묶음 원본(`.whl`·`.deb`·`.tar.gz`)을 남기지 않는다.

### 1.2 컨테이너 기본 구성

| 항목 | 구성 | 근거 파일 |
|---|---|---|
| 기반 이미지 | `python:3.12-slim` (CPython 3.12.16, Debian 13.8 trixie, glibc 2.41) | `deploy/Dockerfile` |
| PID 1 init | `/usr/bin/tini -e 143 --` (Debian 13 `tini 0.19.0-3+b8`). `SIGTERM` 전달, `soffice`·작업자 좀비 회수, `uvicorn` 정상 `SIGTERM` 종료 코드 `143`을 `0`으로 매핑 | `deploy/Dockerfile` |
| 실행 사용자 | 비루트 고정 UID/GID `10001:10001`(`docengine`) | `deploy/Dockerfile` |
| 종료 신호 | `STOPSIGNAL SIGTERM` | `deploy/Dockerfile` |
| 헬스체크 | `HEALTHCHECK`(`/opt/venv/bin/python /usr/local/bin/docengine-healthcheck`), `127.0.0.1:${DOCENGINE_PORT:-8000}/v1/ready` HTTP 200 확인(30초 주기, 시작 유예 45초) | `deploy/Dockerfile`, `deploy/healthcheck.py` |
| 내장 LibreOffice 명령 | `soffice`가 설치된 이미지에서 `DOCENGINE_SOFFICE_COMMAND`가 미설정 또는 빈 문자열이면 `entrypoint.sh`가 `timeout -k 5 {timeout} soffice`를 설정(미설치 이미지에서는 미설정 유지 → `RENDER_DEGRADED`) | `deploy/entrypoint.sh` |
| OCR 모델 경로 | `/opt/docengine/ocr-models`가 있을 때 미설정이면 `DOCENGINE_OCR_MODEL_DIR=/opt/docengine/ocr-models` 설정(빈 문자열 `""`은 유지해 런타임 OCR 비활성화 허용) | `deploy/entrypoint.sh` |
| 읽기 전용 대응 | `PYTHONDONTWRITEBYTECODE=1`, `HOME=/tmp`, `TMPDIR=/tmp`, `XDG_CACHE_HOME=/tmp/.cache`, `XDG_CONFIG_HOME=/tmp/.config` → 단일 `/tmp` tmpfs로 `--read-only` 실행 | `deploy/Dockerfile` |
| 라이선스 고지 | `tini`·LibreOffice 26.2.6.3·글꼴 6종·직접 지정 Debian 13 라이브러리 13개의 확인 범위와 미확인 범위(전이 의존 31개, LO 내부 서드파티 개별 본문, OCR 모델)를 기록 | `THIRD_PARTY.md` |

### 1.3 빌드 명령, `--network none` 확인 및 층별 크기

실행 명령(원자료: `data/bench/deploy16/bundle-bc83c1c/bundle.json`, `build-*-bc83c1c.log`):

```bash
# (가) 묶음 준비
TMPDIR=data/tmp uv run --python 3.12 python tools/build_offline_bundle.py \
  --out data/bench/deploy16/bundle-bc83c1c --server-image --ocr-models

# (나) 해시 대조 및 4조합 오프라인 빌드(--network none)
(cd data/bench/deploy16/bundle-bc83c1c && sha256sum -c SHA256SUMS)
docker build --network none --build-arg INCLUDE_LIBREOFFICE=1 --build-arg INCLUDE_OCR_MODELS=1 \
  -t docengine-server:dev-bc83c1c data/bench/deploy16/bundle-bc83c1c
docker build --network none --build-arg INCLUDE_LIBREOFFICE=1 --build-arg INCLUDE_OCR_MODELS=0 \
  -t docengine-server:dev-bc83c1c-no-ocr data/bench/deploy16/bundle-bc83c1c
docker build --network none --build-arg INCLUDE_LIBREOFFICE=0 --build-arg INCLUDE_OCR_MODELS=1 \
  -t docengine-server:dev-bc83c1c-no-lo data/bench/deploy16/bundle-bc83c1c
docker build --network none --build-arg INCLUDE_LIBREOFFICE=0 --build-arg INCLUDE_OCR_MODELS=0 \
  -t docengine-server:dev-bc83c1c-minimal data/bench/deploy16/bundle-bc83c1c
```

4조합 빌드 모두 `--network none`에서 외부 접속 없이 종료 코드 0으로 끝났다(`build-*-bc83c1c.log`, `Need to get 0 B/...` 및 `Looking in links: /tmp/bundle/wheelhouse`).

| 이미지 태그 | `INCLUDE_LIBREOFFICE` | `INCLUDE_OCR_MODELS` | Docker 표시 크기 | 비고 |
|---|---:|---:|---:|---|
| `docengine-server:dev-bc83c1c` | `1` | `1` | **1.87 GB** | 전체 기능(내장 LO 26.2.6.3 + 글꼴 6종 + OCR 모델) |
| `docengine-server:dev-bc83c1c-no-ocr` | `1` | `0` | **1.84 GB** | 이미지 요청 시 `501 MISSING_COMPONENT` 확인 |
| `docengine-server:dev-bc83c1c-no-lo` | `0` | `1` | **513 MB** | 오피스 쪽 보기 `RENDER_DEGRADED` + `flow.html` 확인 |
| `docengine-server:dev-bc83c1c-minimal` | `0` | `0` | **482 MB** | hwp·hwpx·pdf·오피스 구조/흐름 보기 최소 이미지 |

전체 이미지(`docengine-server:dev-bc83c1c`)의 `docker history` 기준 층별 크기:

| 층 | 크기 | 내용 |
|---|---:|---|
| 기반 `python:3.12-slim` | `134.0 MB` (`87.7 MB` + `4.93 MB` + `41.4 MB`) | Debian 13 trixie + CPython 3.12.16 |
| PID 1 init | `1.22 MB` | `tini 0.19.0-3+b8` |
| LibreOffice + 글꼴 | `943 MB` | LibreOffice 26.2.6.3(50개 deb) + 런타임 라이브러리 + 글꼴 6종 + `fc-cache` |
| 파이썬 런타임 | `228 MB` | `/opt/venv`(23개 wheel, `--no-index --require-hashes`) |
| OCR 모델 | `18.3 MB` | `/opt/docengine/ocr-models/*.onnx` 2파일 |
| 사용자·진입점·헬스체크 | `69.6 kB` | UID/GID `10001:10001`, `docengine-entrypoint`, `docengine-healthcheck` |

---

## 2. 컨테이너 내장 LibreOffice `RLIMIT_AS`·선택 빌드·`SIGTERM`·`verify.sh` 확인

### 2.1 작업자 `RLIMIT_AS` 아래 컨테이너 내장 `soffice` 검증

컨테이너 안에서 `soffice`를 직접 실행하면 작업자 프로세스의 형식별 `RLIMIT_AS` 상한(`docx` 3,584 MiB, `pptx`·`xlsx`·`odt` 2,048 MiB, `image` 3,072 MiB)을 그대로 물려받는다. `docengine-server:dev-bc83c1c`를 기본 상한(`DOCENGINE_MEMORY_LIMIT_MIB` 미설정, `--memory 16g --memory-swap 16g`)으로 띄우고 대표 표본 5건을 `POST /v1/convert` (`outputs=package`)로 보낸 결과는 다음과 같다(원자료: `data/bench/deploy16/office-rlimit-bc83c1c.json`).

| 문서 | 크기 | 적용 `RLIMIT_AS` | HTTP 상태 | 소요 시간 | 응답 크기 | 쪽 수 | `complete` | `RENDER_DEGRADED` |
|---|---:|---:|---:|---:|---:|---:|---|---|
| `govuk__UKGT_1.27.docx` | `4.23 MB` | `3,584 MiB` | **200** | `219.412s` | `669.8 MB` | `1,867` | `true` | `false` |
| `numfmt.pptx` | `44.4 KB` | `2,048 MiB` | **200** | `0.607s` | `52.7 KB` | `9` | `true` | `false` |
| `StructuredRefs-lots-with-lookups.xlsx` | `325.4 KB` | `2,048 MiB` | **200** | `14.898s` | `56.2 MB` | `308` | `true` | `false` |
| `feature_table_text.odt` | `8.6 KB` | `2,048 MiB` | **200** | `0.509s` | `12.8 KB` | `1` | `true` | `false` |
| `newspaper_Chicago Tribune_0801@magazinesclubnew_page_032.png` | `8.33 MB` | `3,072 MiB` | **200** | `5.283s` | `8.76 MB` | `1` | `true` | `false` (`OCR_USED`) |

5건 모두 상한 안에서 `complete: true`로 성공했고, 컨테이너 상태는 `OOMKilled=false`, `Health=healthy`였다. 추가로 `8443a7c` 이미지(`docengine-server:dev-8443a7c`, `--read-only --tmpfs /tmp:rw,nosuid,size=2g`, `--memory 16g --memory-swap 16g`, 기본 상한)에서 `govuk__UKGT_1.27.docx` 단독 구간을 1초 간격 cgroup v2로 계측한 결과(원자료: `data/bench/deploy16/ukgt-cgroup-r2.json`·`ukgt-cgroup-r2.jsonl`), `200 OK`·`1,867쪽`·`complete: true`·`221.76s`였고 **cgroup `memory.peak` `2,826.64 MiB`**, `memory.current` 최대 `2,750.93 MiB`, `anon` 최대 `2,734.21 MiB`, `shmem`(`/tmp` tmpfs 포함) 최대 `129.77 MiB`, `oom_kill=0`, 종료 후 좀비 `0`·`soffice` `0`·컨테이너 `ExitCode=0`이었다.

### 2.2 선택 빌드 동작(`no-lo`·`no-ocr`)·빈 환경 변수(S1)·`SIGTERM` 정상 종료(O1) 확인

- **LibreOffice 제외 이미지(`dev-bc83c1c-no-lo`, 원자료 `data/bench/deploy16/nolo-bc83c1c.json`)**: `/v1/ready` `200`, `govuk__Encouraging_employers_to_advertise_jobs_as_flexible.docx` `outputs=package` 요청이 `200 OK`(`0.215s`, `complete: true`, `has_flow: true`, `pages: 0`, 경고 `["RENDER_DEGRADED"]`)로 응답했다.
- **OCR 모델 제외 이미지(`dev-bc83c1c-no-ocr`, 원자료 `data/bench/deploy16/noocr-bc83c1c.json`)**: `/v1/ready` `200`(필수 `hwp5`·`pdf` 통과, `image`만 `MISSING_COMPONENT`), 신문 PNG 요청이 `501 MISSING_COMPONENT`(`DOCENGINE_OCR_MODEL_DIR에 OCR 모델 폴더를 지정하지 않았다`, `0.074s`)로 응답했다.
- **빈 환경 변수 동작 확인(`dev-8443a7c`, 원자료 `data/bench/deploy16/r2-verify-summary.json`)**: LO·OCR 포함 이미지에 `-e DOCENGINE_SOFFICE_COMMAND=`와 `-e DOCENGINE_OCR_MODEL_DIR=`를 주었을 때, `DOCENGINE_SOFFICE_COMMAND`는 `timeout -k 5 {timeout} soffice` 기본값을 유지했고(맨 `soffice` 실행 방지), `DOCENGINE_OCR_MODEL_DIR=""`는 빈 값으로 남아 신문 PNG 요청이 `501 MISSING_COMPONENT`로 응답했다(`container_exit_code=0`).
- **`SIGTERM` 정상 종료(`docker stop -t 60`)**:
  - `bc83c1c` 측정(`data/bench/deploy16/sigterm-drain-bc83c1c.json`)에서는 `docker stop` 명령 자체의 반환값(`docker_stop_rc=0`)만 기록했으나, 실제 컨테이너 `ExitCode`는 `uvicorn 0.54`가 drain 완료 후 `SIGTERM`을 재발생시켜 `143`이었다(1라운드 검증 O1 지적).
  - `8443a7c`에서 `ENTRYPOINT`를 `tini -e 143`으로 고친 뒤 `oasis__mqtt-v5.0-os.docx` 변환 중 `docker stop -t 60`을 재측정한 결과(`data/bench/deploy16/sigterm-drain-r2.json`): 종료 대기 중 `/v1/ready` `503`·새 `/v1/convert` `503 BUSY`, 진행 중 요청은 끝까지 **HTTP `200`**(`20.189s`, `55.75 MB`) 완료, `docker stop` `18.696s` 완료, **실제 컨테이너 `ExitCode=0`**을 확인했다.

### 2.3 `deploy/verify.sh` 실행 출력

원자료: `data/bench/deploy16/verify-sh-8443a7c-full.log`(LO=1, OCR=1) 및 `verify-sh-8443a7c-nolo.log`(LO=0, OCR=1).

```text
[1/5] 묶음 해시 확인: .../data/bench/deploy16/bundle-8443a7c
      SHA256SUMS 통과
[2/5] 오프라인 이미지 빌드(--network none): docengine-server:dev-8443a7c (LO=1, OCR=1)
...
#13 unpacking to docker.io/library/docengine-server:dev-8443a7c 4.0s done
#13 DONE 24.7s
[3/5] 컨테이너 실행(--read-only, --memory 4g, 포트 127.0.0.1:18164)
[4/5] /v1/ready 대기 및 짧은 동시 부하(hwp·docx 포함) 확인
      /v1/ready 200: workers=2, formats=['csv', 'docx', 'html', 'hwp5', 'hwpx', 'image', 'md', 'pdf', 'txt']
      컨테이너 healthcheck(/v1/ready) 통과
      /v1/convert hwp5 경로 통과 (pages=1)
      /v1/convert docx 경로 통과 (LO=True, pages=1, degraded=False)
      /v1/convert 동시 4 짧은 부하(hwp·docx 포함): 12/12 성공
      /v1/jobs 왕복 확인 통과 (job_id=55fbd3f9c1abff71d1014b596c139c17)
      /metrics 확인 통과
      OOMKilled=false
[5/5] 정상 정지(docker stop -t 30) 및 컨테이너 종료 코드 확인
      컨테이너 ExitCode=0
      검증 완료: docengine-server:dev-8443a7c
```

같은 묶음으로 `INCLUDE_LIBREOFFICE=0 ./deploy/verify.sh`를 돌린 결과(`verify-sh-8443a7c-nolo.log`)도 `hwp5 pages=1`, `docx (LO=False, pages=0, degraded=True)`, 동시 4 `12/12`, `/v1/jobs`, `OOMKilled=false`, `컨테이너 ExitCode=0`으로 통과했다.

---

## 3. 컨테이너 실행 부하·깨진 입력·작업 API 측정 결과

`docengine-server:dev-bc83c1c`를 포트 `18164`에 띄우고 밖에서 `tools/stress/run.py --url http://127.0.0.1:18164`로 측정했다. 모든 컨테이너는 `--memory 16g --memory-swap 16g`(스왑 숨김 차단)를 적용했다. 원자료는 `data/bench/deploy16/step3-summary.json`과 하위 `run-b-*/`, `run-a-*/`, `run-ro-*/` 폴더에 있다.

- **본 측정 구성 (나)**: `8 vCPU · 16 GiB` 권장 구성 — `DOCENGINE_SERVER_MAX_ACTIVE=4`, `DOCENGINE_SERVER_MAX_WAITING=32`, `DOCENGINE_SERVER_JOB_STORE_MAX_BYTES=1073741824`(1 GiB), `DOCENGINE_MEMORY_LIMIT_MIB=3584`(산정식 상한 합 `0.5 + 4×3.5 + 1.0 + 0.5 = 16.0 GiB`).
- **비교 구성 (가)**: 형식별 기본 상한 유지(`DOCENGINE_MEMORY_LIMIT_MIB` 미설정, `hwp5 6,144 MiB`), `DOCENGINE_SERVER_MAX_ACTIVE=2`, `DOCENGINE_SERVER_MAX_WAITING=8`(산정식 상한 합 `14.5 GiB ≤ 16 GiB`).

### 3.1 동시 부하(`load`, 동시 4, 37건 말뭉치 표본) — `pool16`·`jobs16`과 비교

근거 파일: `docs/mission/pool16.md` 4.1절, `docs/mission/jobs16.md` 5.2절, `data/bench/deploy16/{run-b-load,run-a-load,run-ro-load}/summary.json`, `step3-summary.json`.

| 판 / 실행 형태 | 시간 | 성공 / 실패 / 503 | 표면 처리량(문서/분) | 고유 처리량(문서/분) | p50 / p95 / p99(s) | TTFB p50(s) | 서버 본체 RSS 시작/최대/유휴(MiB) | 전체 메모리 최대(MiB) | `oom_kill` / `OOMKilled` | 종료 후 좀비 / `soffice` |
|---|---:|---|---:|---:|---|---:|---|---:|---|---|
| `pool16`(`91e99b1`, 호스트+외부 LO) `4×32` | 10m | 885 / 0 / 0 | 86.83 | 72.21 | 0.993 / 13.498 / 18.811 | 0.957 | 55.1 / 337.8 / 127.7 | 2,638.0 (호스트 RSS, 외부 LO 제외) | - | 0 / 0 |
| `jobs16`(`5c03068`, 호스트+외부 LO) `4×32` | 5m | 421 / 0 / 0 | 81.41 | 73.10 | 1.006 / 15.610 / 19.586 | - | - / - / 97.6 | 1,866.9 (호스트 RSS, 외부 LO 제외) | - | 0 / 0 |
| **`deploy16` 구성 (나) 컨테이너** (`4×32`, `limit=3584`) | **5m** | **426 / 0 / 0** | **83.64** | **64.99** | **0.648 / 15.798 / 21.619** | **0.632** | **62.0 / 269.5 / 126.3** | **2,092.94** (cgroup `memory.peak`, LO 포함) | **0 / false** | **0 / 0** |
| **`deploy16` 구성 (가) 컨테이너** (`2×8`, 기본 상한) | **1m** | **48 / 0 / 0** | **39.59** | **39.59** | **2.335 / 18.400 / 19.442** | **2.335** | **61.5 / 87.7 / 60.7** | **1,166.07** (cgroup `memory.peak`, LO 포함) | **0 / false** | **0 / 0** |
| **`deploy16` `--read-only` 컨테이너** (`4×32`, `limit=3584`) | **1m** | **84 / 0 / 0** | **70.79** | **66.57** | **0.677 / 16.463 / 22.337** | **0.665** | **61.7 / 263.2 / 91.6** | **1,884.57** (cgroup `memory.peak`, LO 포함) | **0 / false** | **0 / 0** |

관찰: 컨테이너 내장 `soffice` 직접 실행으로 오피스 요청마다 Docker 컨테이너를 띄우는 기동 시간이 사라지면서 `deploy16` 구성 (나)의 중앙 지연(p50)이 `1.006s → 0.648s`로 줄었다. cgroup `memory.peak`는 내장 LibreOffice와 페이지 캐시까지 모두 합쳐 `2,092.94 MiB`(16 GiB 상한의 12.8%)였다. `--read-only --tmpfs /tmp:rw,nosuid,size=2g` 환경에서도 실패 0·503 0·OOM 0으로 동일하게 동작했다.

### 3.2 비동기 작업 API(`jobs` B-11, 큰 문서 c=4 + 작은 `hwpx`·`pdf` c=4) — `jobs16`과 비교

근거 파일: `docs/mission/jobs16.md` 5.1절, `data/bench/deploy16/run-b-jobs/summary.json`, `run-b-jobs/metrics.jsonl`, `step3-summary.json`.

| 항목 | `jobs16`(`5c03068`, 호스트+외부 LO, 10m) | **`deploy16` 구성 (나) 컨테이너(5m, 16 GiB)** |
|---|---|---|
| 작은 `hwpx` (`/v1/convert`) | 1,406건 (실패 0, 503 0) / p50 `0.213s` · p95 `1.468s` · p99 `1.888s` · max `2.862s` | **667건 (실패 0, 503 0)** / p50 **`0.218s`** · p95 **`1.641s`** · p99 **`2.109s`** · max **`3.216s`** |
| 작은 `pdf` (`/v1/convert`) | 2,454건 (실패 0, 503 0) / p50 `0.543s` · p95 `1.888s` · p99 `2.424s` · max `3.519s` | **1,164건 (실패 0, 503 0)** / p50 **`0.564s`** · p95 **`1.816s`** · p99 **`2.605s`** · max **`3.901s`** |
| 큰 문서 8종 (`/v1/jobs` c=4) | 183건 성공(실패 0, 503 0), `18.13 문서/분`, 제출 p50 `0.022s`·p95 `0.079s`, 완료 p50 `14.93s`·p95 `28.00s`·max `33.39s` | **88건 성공(실패 0, 503 0)**, **`16.63 문서/분`**, 제출 p50 **`0.016s`**·p95 **`0.068s`**, 완료 p50 **`14.92s`**·p95 **`29.70s`**·max **`40.32s`** |
| 서버 본체 RSS(시작/최대/유휴) | `55.5 / 166.5 / 86.4 MiB` | `112.7 / 193.5 / 123.4 MiB` (동일 컨테이너에서 `load`·`hostile` 뒤 연속 실행) |
| 전체 메모리 최대 | 호스트 RSS `2,173.6 MiB`(외부 LO 제외) | cgroup `memory.peak` **`2,366.68 MiB`**(LO·캐시 포함, `oom_kill=0`) |
| 안정화 후 잔류 | `job_store_bytes=0`, `active=0`, `waiting=0`, `ready=1`, 좀비 `0`, LO `0` | `job_store_bytes=0`, `active=0`, `waiting=0`, `ready=1`, `worker_start_failures=0`, 좀비 **`0`**, `soffice` **`0`** |

### 3.3 깨진·악성 입력 묶음(`hostile`, 54건 + 카나리 54건)

근거 파일: `data/bench/deploy16/run-b-hostile/summary.json`, `step3-summary.json`.

- **총괄**: 54건 전송 결과 **서버 생존 54/54**, **직후 정상 카나리 54/54 성공**, **XXE 노출 0/54**.
- **B-01~B-06 차단 유지**: `trunc10_docx`·`trunc50_docx`(`0.001s` `422 CORRUPT`), `zipbomb_docx`·`xlsx`·`pptx`·`odt`·`hwpx`(`0.001~0.002s` `422 CORRUPT`), `zipbomb_many_members_docx`(`0.644s` `422 LIMIT_EXCEEDED`), `xml_deep_nested_hwpx`(`0.001s` `422 LIMIT_EXCEEDED`), `pdf_many_pages`(`0.019s` `422 LIMIT_EXCEEDED`), `pdf_cyclic_refs`(`0.029s` `422 CORRUPT`) 모두 `harden16`·`jobs16`과 동일하게 차단됐다.
- **자원 상태**: `hostile` 구간 cgroup `memory.current` 최대 `1,027.21 MiB`, `oom_kill=0`, 종료 후 좀비 `0`, `soffice` `0`.

### 3.4 초대형 HWP(`sample_hwp__big_file.hwp`, 16,384쪽) — 구성 (나) vs 구성 (가) 대조

근거 파일: `data/bench/deploy16/run-b-bigfile.json`, `data/bench/deploy16/run-a-bigfile.json`, `step3-summary.json`.

| 구성 | `DOCENGINE_MEMORY_LIMIT_MIB` | `max_active` | 결과(`outputs=package`) | 소요 시간 | 응답 크기 | cgroup `memory.peak` | `oom_kill` / `OOMKilled` |
|---|---|---|---|---:|---:|---:|---|
| **구성 (나)** | `3584` (전역) | `4` | 스트리밍 중 패키지 끝 `error.json`으로 **`LIMIT_EXCEEDED`** (`complete: false`, 3,584 MiB 초과 안내) | `133.11s` | `154.9 MB` | `3,991.11 MiB` | `0` / `false` |
| **구성 (가)** | 미설정(`hwp5` `6,144 MiB`) | `2` | **HTTP `200`, `complete: true`, 16,384쪽 전체 성공**(32,773파일) | `134.37s` | `559.9 MB` | `3,893.55 MiB` | `0` / `false` |

두 구성 모두 컨테이너 OOM 없이 안전하게 동작했으며, 전역 `3,584 MiB` 설정의 절충(동시성 `4` 확보 vs `16,384쪽` 초대형 HWP의 `LIMIT_EXCEEDED` 거절)이 실측으로 확인됐다. 이 대조 결과는 `docs/ops/README.md` 3.3절과 3.4절에 그대로 반영했다.

### 3.5 OOM·좀비·정지 확인 요약

3개 측정 컨테이너(`deploy16-stress-b`, `deploy16-stress-a`, `deploy16-stress-ro`) 모두 종료 직전 확인 결과 `OOMKilled=false`, `Health=healthy`, `cgroup memory.events`의 `oom=0`·`oom_kill=0`·`oom_group_kill=0`, `memory.swap.peak=0`, 컨테이너 내부 `zombie_count=0`, `soffice_count=0`이었다(`step3-summary.json`). `docker stop -t 60` 정지 소요 시간은 유휴 상태 `0.497~0.650s`, 대형 docx 진행 중 `18.696s`(`sigterm-drain-r2.json`, 진행 중 요청 `200 OK` 완료, `tini -e 143` 적용 후 실제 컨테이너 `ExitCode=0`)였다.

---

## 4. 운영 안내 문서(`docs/ops/README.md`)와 저장소 반영

- `docs/ops/README.md`: 오프라인 준비·빌드·해시 대조, `docker run`(확인함)·`deploy/compose.yaml`(문법 확인)·`deploy/k8s-deployment.yaml`(미확인) 실행 예, 인스턴스 메모리 산정식과 `(가)`·`(나)` 절충·`4 vCPU · 8 GiB` 및 `8 vCPU · 16 GiB` 권장표, 다중 인스턴스 부하 분산기 조건(`/v1/jobs` 인스턴스 고정 라우팅과 재시작 시 작업 소멸), `/metrics` 15개 지표·PromQL 경보 5종·13개 JSON 로그 필드, 보안(HMAC·내부 네트워크·비루트·읽기 전용·샌드박스 런타임 선택), 업그레이드·되돌리기(`SCHEMA_VERSION`·`api.needs_reprocess`), 알려진 한계를 자립형으로 작성했다.
- `README.md`: 구성 목록에 `deploy`·`docs/ops`를 추가하고, 「인터넷 없이 설치」 아래에 오프라인 컨테이너 이미지 빌드·운영 요약 절을 넣었다.
- `THIRD_PARTY.md`: `deploy/Dockerfile`에 들어가는 `tini`·LibreOffice 26.2.6.3·글꼴 6종·직접 지정 Debian 13 공유 라이브러리 13개의 라이선스 확인 범위와 미확인 범위를 반영했다.

---

## 5. 시험 및 확인하지 못한 것

### 5.1 자동 시험

- 단위 시험(`tests/unit/test_build_offline_bundle.py`, 네트워크·Docker 불필요): 기존 30건 + 신규 10건(`--server-image`·`--skip-libreoffice`·`--libreoffice-tarball` 입력 검증, glibc 선검증, LibreOffice tarball 로컬/URL SHA-256 검증·실패 정리, apt `.deb` 다운로드 명령·해시 생성, `deploy/` 파일 복사, `INSTALL.md` 오프라인 빌드 안내) 총 **40건** 통과.
- 배포 설정 적합성 시험(`tests/acceptance/test_deploy_container_config.py`, Docker 불필요): `deploy/Dockerfile` 오프라인·비루트·`tini`·`HEALTHCHECK`·`STOPSIGNAL`·읽기 전용 불변식, `deploy/healthcheck.py` 로컬 HTTP `/v1/ready` 200/503/연결 거부 매핑, `deploy/entrypoint.sh` `soffice` 유무별 `DOCENGINE_SOFFICE_COMMAND` 자동 설정과 덮어쓰기 존중, `compose.yaml`·`k8s-deployment.yaml` 프로브·유예 시간 검증 총 **4건** 통과.
- 공통 확인 명령과 전체 `pytest`·`ruff`·`mypy` 결과는 마지막 커밋에서 실행해 `check` 줄과 완료 보고에 남긴다.

### 5.2 확인하지 못한 것

- **RHEL 9.4 호스트 실기**: 개발 호스트(Linux 7.0.0 x86_64, Docker Engine 29.10.1)에서 빌드·실행했다. RHEL 9.4 실기의 Podman·SELinux 환경에서는 실행하지 못했다.
- **Kubernetes 실기 클러스터**: `deploy/k8s-deployment.yaml`은 정적 구조와 매니페스트 검사는 했으나 실제 클러스터에 배포해 실행하지 못했다.
- **Docker Compose 실운영**: `deploy/compose.yaml`은 `docker compose config` 문법 검증만 했고 `docker compose up`으로 장시간 실행하지는 않았다.
- **샌드박스 런타임(gVisor·Kata Containers)** 및 **macOS·Windows 호스트 컨테이너 실행**: 실행하지 못했다.
- **서드파티 라이선스 개별 본문 일부**: LibreOffice 26.2.6.3 배포본 내부 서드파티 항목 전체, `python:3.12-slim` 기본 Debian 패키지 전체, 전이 의존 Debian 패키지 31개, PP-OCRv5 ONNX 모델 가중치 라이선스는 개별 본문을 검토하지 못했다(`THIRD_PARTY.md`에 명시).
