# mission-3 offline12 노드: 인터넷 없이 설치할 묶음

회사 운영 환경은 인터넷이 막혀 있다. docengine은 hwp 조판 라이브러리 rea-hwp를 패키지 색인이 아니라 GitHub의 고정 커밋에서 설치하므로(`pyproject.toml`의 `[tool.uv.sources]`), 그대로는 운영 기계에서 `pip install`도 `uv sync`도 할 수 없다. 이 노드는 인터넷이 되는 기계에서 설치에 필요한 wheel을 모두 한 폴더에 모으는 스크립트를 만들고, 네트워크를 끊은 새 환경에서 그 폴더만으로 설치한 docparse 0.4.0 호환 계층(`src/docparse`)이 개발 환경과 같은 출력을 내는지 확인했다.

출발 커밋은 907be60이고 새 커밋은 다음과 같다.

| 커밋 | 종류 | 내용 |
|---|---|---|
| 3b8cf92 | 동작 | 묶음 만들기 스크립트 `tools/build_offline_bundle.py`, 출력 해시 스크립트 `tools/compat_digest.py`, 단위 시험, dev 의존성 `packaging` |
| (이 기록) | 문서 | README 「인터넷 없이 설치」와 이 기록 |

## 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| c1: 인터넷이 되는 기계에서 docengine·rea-hwp·필요 의존성 wheel과 해시 목록을 한 폴더로 만드는 스크립트가 있고, 인터넷을 끊은 새 환경에서 그 묶음만으로 설치해 공개 hwp 표본의 호환 출력이 개발 환경과 같음을 보인다 | `tools/build_offline_bundle.py`가 wheel·`requirements.txt`(버전과 SHA-256 고정)·`SHA256SUMS`·`bundle.json`·`INSTALL.md`를 한 폴더에 만든다. `docker run --network none`인 세 이미지(glibc 2.41·2.28·2.17)에서 묶음만으로 설치했고, 공개 hwp 두 건의 `build_document`·`read_table_grid`·`chunk_document` 출력 repr 해시 6개가 세 환경 모두 개발 환경과 같았다 | 아래 「설치 검증」 |
| c2: README에 오프라인 설치 방법과 시스템 패키지가 없을 때의 동작 표가 있고, 스크립트 시험·전체 pytest·ruff·mypy가 통과한다 | README 「설치」 절 아래 「인터넷 없이 설치」에 명령·확인 방법·동작 표를 넣었다. 동작 표의 행은 모두 오프라인 컨테이너에서 실제로 돌려 본 결과다. 스크립트 시험 24건 통과, 전체 pytest 3,066 통과·실패 0·건너뜀 0, ruff·format·mypy 통과 | 아래 「빠진 구성 요소의 동작」「시험」 |

## 묶음의 범위

호환 계층이 hwp를 읽는 데 필요한 것은 docengine, rea-hwp, 그리고 rea-hwp의 의존성(cryptography, olefile)과 그 하위 의존성(cffi, pycparser)이다. `src/docparse`와 `src/docengine`이 import하는 바깥 패키지를 찾아 보면 hwp 경로는 `rea_hwp`만 쓰고, numpy·onnxruntime·PIL(이미지와 그림 OCR), pypdfium2(pdf), markdown_it(md), starlette·uvicorn(변환 서버)은 형식별 엔진과 서버에서만 쓴다. 그래서 묶음에는 `hwp` extras를 늘 넣고, `md`·`pdf`·`image`·`server`는 `--extra`로 골라 더하게 했다. `bench` extras는 AGPL인 pymupdf와 playwright를 담은 점수판 전용이라 배포물에 넣지 않는다는 규칙(REQ-NFR-045)에 따라 거절한다.

대상은 CPython 3.12, 리눅스 x86_64다. glibc 버전은 회사 운영 기계에서 확인하지 못했으므로 `--glibc`로 받는다. 기본값 2.28은 `image`의 onnxruntime 1.31.1이 리눅스 x86_64 wheel을 manylinux_2_28로만 내기 때문에 골랐다(`uv.lock`). hwp만 넣으면 cffi와 cryptography가 manylinux2014(glibc 2.17) wheel도 내므로 2.17까지 내릴 수 있다.

## 스크립트의 동작

`uv run python tools/build_offline_bundle.py --out <새 폴더> [--extra 이름 …] [--glibc 2.x] [--ref 커밋]`

1. 입력을 검사한다. 모르는 extras, `bench`, 비어 있지 않은 출력 폴더, `2.<숫자>` 꼴이 아니거나 2.5보다 낮은 glibc는 아무것도 만들지 않고 종료 코드 2로 끝난다.
2. `uv export --locked --no-dev --no-emit-project --format pylock.toml --extra …`로 고른 extras의 패키지 목록을 받는다. `--locked`이므로 `uv.lock`이 `pyproject.toml`과 어긋나면 uv가 거절한다. 이 출력에는 패키지마다 `uv.lock`과 같은 버전, 모든 wheel의 URL과 SHA-256, 환경 표식(marker)이 들어 있다.
3. 환경 표식을 CPython 3.12, 리눅스 x86_64 환경으로 판정해 대상에서 설치되지 않을 패키지를 뺀다. 빌드하는 기계의 운영체제와 상관없이 대상 환경으로 판정하므로, 다른 운영체제에서 만들어도 리눅스용 묶음이 나온다.
4. 패키지마다 대상에 맞는 wheel을 하나 고른다. 버전이 높은 CPython 태그를 먼저 보고, 같은 태그 안에서는 `--glibc` 이하에서 가장 높은 manylinux를 고른다(예: glibc 2.28이면 cryptography는 `cp311-abi3-manylinux_2_28`). 맞는 wheel이 없는 패키지가 하나라도 있으면 아무것도 받기 전에 그 이름을 밝히고 종료 코드 1로 끝나고, 출력 폴더도 만들지 않는다.
5. 고른 wheel을 받고, 받은 바이트의 SHA-256이 `uv.lock`과 다르면 파일을 남기지 않고 실패한다.
6. rea-hwp는 `uv.lock`에 고정된 커밋을 `git fetch --depth 1`로 받아 그 커밋인지 확인한 뒤 `uv build --wheel`로 빌드한다. 빌드한 wheel의 이름과 버전이 `uv.lock`(0.2.22)과 다르면 실패한다.
7. docengine은 `--ref`(기본 HEAD) 커밋을 `git archive`로 풀어 빌드한다. 작업 폴더의 커밋하지 않은 변경은 wheel에 섞이지 않는다.
8. `requirements.txt`(첫 줄 `docengine[고른 extras]`, 모든 줄에 `==버전 --hash=sha256:…`), `compat_digest.py`, `INSTALL.md`, `bundle.json`(대상, extras, `uv.lock` 해시, wheel마다 이름·버전·파일·해시·크기·출처)을 쓰고, 마지막에 묶음 안 모든 파일의 `SHA256SUMS`를 `sha256sum -c` 꼴로 쓴다.

설치는 `pip install --no-index --find-links wheelhouse --require-hashes -r requirements.txt`다. `--require-hashes`이므로 묶음 안 wheel이 바뀌었거나 빠진 의존성이 있으면 pip가 설치를 거절한다.

`tools/compat_digest.py`는 문서마다 `build_document`·`read_table_grid`·`chunk_document` 출력 repr의 SHA-256과 바이트 수를 낸다. 출력에는 원본 경로 문자열이 들어가므로, 문서가 있는 폴더로 옮겨 파일 이름만 넘겨 환경마다 폴더가 달라도 같은 값이 나오게 했다. 같은 비교 방식(출력 repr의 SHA-256)은 headopt8 등 이전 노드의 측정에서도 썼다.

## 설치 검증

### 표본

| 표본 | 출처·라이선스 | SHA-256(앞 16자) | 비고 |
|---|---|---|---|
| `156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp`(측정 폴더에서는 `rhwp-export-2024-05.hwp`로 복사) | rhwp 저장소 samples, MIT(저장소 라이선스, 문서 개별 권리는 확인하지 못함). `corpus/manifest/h1.csv` | 83fca0151c67e2ad | 표가 많은 문서 |
| `kr_156369128_189359172.hwp` | 정책브리핑 공개 보도자료(이용 조건 확인하지 못함). `corpus/manifest/h1.csv` | 82bd83ee14cd98d7 | 그림 3개가 든 문서 |

표본 파일은 저장소에 넣지 않았다.

### 개발 환경 값

이 worktree의 `uv sync --all-extras --python 3.12` 환경에서 `uv run python tools/compat_digest.py`를 두 번 돌려 두 출력이 같았다(`data/bench/offline12/dev-digest-1.txt`·`dev-digest-2.txt`). 기준 파일은 `dev-digest.txt`다.

| 표본 | 출력 | repr 바이트 |
|---|---|---|
| 보도자료 | build_document / read_table_grid / chunk_document | 12,486 / 27,716 / 4,269 |
| 수출입 현황 | build_document / read_table_grid / chunk_document | 269,959 / 1,410,916 / 49,287 |

### 오프라인 설치

컨테이너는 모두 `docker run --network none`으로 띄우고 사용자 권한으로 돌렸다. 컨테이너 안 첫 확인에서 `https://pypi.org/simple/` 요청이 이름 풀이 실패로 끝나 네트워크가 없음을 확인했다. 확인 스크립트는 `data/bench/offline12/offline_check.sh`이고, 순서는 네트워크 확인, `sha256sum -c SHA256SUMS`, `python -m venv`, 위 pip 설치, `compat_digest.py`, 형식별 `docengine md`, `docengine package`다.

| 실행 | 이미지(glibc, pip) | 묶음 | 설치 결과 | pip 설치 시간 | 가상환경 크기 | 출력 해시 6개 | 근거 |
|---|---|---|---|---|---|---|---|
| run-hwp-final | python:3.12-slim(Debian 13, glibc 2.41, pip 25.0.1) | hwp, glibc 2.28 | 성공 | 1.15초 | 37,285,334바이트 | 6/6 같음 | `run-hwp-final/log.txt`, `run-hwp-final/out/offline-digest.txt` |
| run-all-final | python:3.12-slim(위와 같음) | 선택 extras 전체, glibc 2.28 | 성공 | 3.98초 | 214,051,290바이트 | 6/6 같음 | `run-all-final/log.txt` |
| run-all-glibc228 | quay.io/pypa/manylinux_2_28_x86_64(AlmaLinux 8 계열, glibc 2.28, pip 26.3) | 선택 extras 전체, glibc 2.28 | 성공, numpy·onnxruntime(CPUExecutionProvider)·pillow import 성공 | 5.14초 | 217,008,368바이트 | 6/6 같음 | `run-all-glibc228/log.txt`, `native-imports.txt` |
| run-hwp-glibc217 | quay.io/pypa/manylinux2014_x86_64(CentOS 7 계열, glibc 2.17, pip 26.3) | hwp, glibc 2.17 | 성공 | 1.57초 | 38,732,797바이트 | 6/6 같음 | `run-hwp-glibc217/log.txt` |

`-final` 두 실행은 3b8cf92에서 만든 묶음(`bundle-hwp-final`, `bundle-all-final`)으로 돌렸다. glibc 2.28·2.17 두 실행은 그 전에 907be60 위 작업 폴더에서 만든 묶음(`bundle-all`, `bundle-hwp-glibc217`)으로 돌렸다. 그 사이 `uv.lock`은 dev 의존성 두 줄만 바뀌었고, `bundle-all`과 `bundle-all-final`의 `requirements.txt`는 바이트로 같다. 곧 묶음 안 wheel 23개의 SHA-256이 모두 같다. 907be60에서 만든 python:3.12-slim 실행(`run-hwp`, `run-all`)도 설치 1.11초·3.70초에 해시 6/6이 같았다. `python -m venv`는 1.84~2.66초 걸렸다. 위 시간은 한 번씩 잰 값이고 기계를 다른 작업과 같이 쓰는 중이었다.

### 묶음 크기와 만드는 시간

| 묶음 | wheel 수 | 폴더 크기 | 만드는 시간 | 근거 |
|---|---|---|---|---|
| hwp, glibc 2.28 | 6 | 7,330,517바이트 | 1.7초 | `bundle-hwp-final/bundle.json` |
| hwp, glibc 2.17 | 6 | 7,297,347바이트 | 측정하지 않음 | `bundle-hwp-glibc217/bundle.json` |
| 선택 extras 전체, glibc 2.28 | 23 | 59,985,278바이트 | 6.5초 | `bundle-all-final/bundle.json` |

선택 extras 전체 묶음의 큰 wheel은 onnxruntime 23,760,988바이트, numpy 16,727,283바이트, pillow 7,144,542바이트다. 만드는 시간은 uv의 빌드 캐시가 차 있는 이 기계에서 잰 값이다.

폴더 크기의 차이는 묶음에 넣는 파일 수정에서 나왔다(전체 묶음 24바이트는 `INSTALL.md` +3바이트와 `compat_digest.py` +21바이트, hwp 묶음 89바이트는 `wheelhouse/.gitignore` 제거). `bundle.json` 크기는 같다. 907be60과 3b8cf92에서 여섯 번 만든 묶음의 docengine wheel(`c21c4c63…`)과 rea-hwp wheel(`f4579fb8…`) SHA-256이 모두 같았다. 두 커밋의 `src`와 배포 메타데이터(`pyproject.toml` `[project]`·`README.md`)가 같으므로 같은 wheel이 나온다. README를 바꾼 7b60a22에서 만든 docengine wheel은 해시가 다르다.

## 빠진 구성 요소의 동작

README의 동작 표는 아래 관찰에서 나왔다. `docengine md`의 종료 코드 3은 오류 코드 `MISSING_COMPONENT`다. 형식별 표본(docx, pptx, xlsx, odt, odp, ods, pdf, doc, ppt, xls, png, hwpx, md, csv)은 프로젝트 측정 자료와 직접 지은 md·csv이고 저장소에 넣지 않았다.

| 환경 | 형식 | 결과 | 근거 |
|---|---|---|---|
| hwp 묶음(LibreOffice·pdf·md·image 없음) | pdf, md, png | 종료 코드 3, `"pdf 형식의 주 엔진이 설치되지 않았다"` 등 형식마다 같은 꼴의 메시지 | `run-hwp/log.txt` |
| 두 묶음 모두(LibreOffice 없음) | doc | 종료 코드 3, `"doc 형식의 주 엔진이 설치되지 않았다"` | `run-hwp/log.txt`, `run-all/log.txt` |
| 두 묶음 모두 | docx, pptx, csv, hwpx | `docengine md` 종료 코드 0 | 같음 |
| 선택 extras 전체(OCR 모델 폴더 없음) | png | 종료 코드 3, `"DOCENGINE_OCR_MODEL_DIR에 OCR 모델 폴더를 지정하지 않았다"` | `run-all/log.txt` |
| 선택 extras 전체(LibreOffice 없음) | docx, pptx의 `docengine package` | 종료 코드 0, 패키지에 `pages/` 없이 `flow.html`만 있고, 정본 경고 `RENDER_DEGRADED`("조판 백엔드가 모두 실패해 쪽 모델 없이 흐름 보기만 낸다: libreoffice: soffice을 실행하지 못했다") | `run-all/out/pkg-govuk__TN184.docx.tar` |
| 선택 extras 전체(LibreOffice 없음) | odt, odp의 `docengine package` | 종료 코드 0, `flow.html`만 있고 정본 경고 `RENDER_DEGRADED` | `run-office/log.txt` |
| 선택 extras 전체(LibreOffice 없음) | xlsx, ods의 `docengine package` | 종료 코드 0, `flow.html`만 있고 정본 경고 없음. 인쇄 영역이 있는 xlsx는 시험하지 않았다 | `run-office/log.txt` |
| 선택 extras 전체(LibreOffice 없음) | ppt, xls의 `docengine package` | 종료 코드 3, `"ppt 형식의 주 엔진이 설치되지 않았다"`, `"xls …"` | `run-office/log.txt` |
| 선택 extras 전체(OCR 모델 폴더 없음, 글꼴 폴더 없음) | hwp의 `docengine package` | 종료 코드 0, 쪽 SVG 3개, 정본 경고 `TEXT_LOSS`("OCR 모델이나 [image] 묶음이 없어 그림 3개 속의 글을 읽지 못했다") | `run-all/out/pkg-kr_156369128_189359172.hwp.tar` |

python:3.12-slim에는 `/usr/share/fonts`가 없고 `soffice`도 없다. 개발 환경에서 낸 비교용 값도 `DOCENGINE_OCR_MODEL_DIR` 없이 냈으므로, 운영 기계에서 이 변수를 주면 그림이 있는 hwp의 호환 출력이 기준과 달라질 수 있다.

## 시험

`tests/unit/test_build_offline_bundle.py` 24건이다.

| 확인하는 동작 | 시험 |
|---|---|
| 잘못된 입력은 출력 폴더를 만들지 않고 종료 코드 2로 끝난다 | 모르는 extras, `bench`, 비어 있지 않은 출력 폴더(안의 파일은 그대로), 잘못된 glibc 다섯 가지 |
| 맞는 wheel이 없으면 출력 폴더를 만들지 않고 종료 코드 1로 끝난다 | `--glibc 2.17 --extra image`(실제 `uv.lock`) |
| hwp 묶음이 `uv.lock`의 버전을 따르고 rea-hwp가 `pyproject.toml`의 고정 커밋이다 | 실제 `uv.lock`으로 `uv export`를 돌려 패키지 다섯 개와 버전, 커밋을 대조 |
| 대상에 맞지 않는 환경 표식의 패키지를 뺀다 | win32, 3.11 미만 표식은 빠지고 PyPy 아님, 3.15 미만 표식은 남는다 |
| glibc 상한 안에서 가장 높은 manylinux, 같은 조건이면 CPython 3.12용을 고른다 | `uv.lock`의 실제 cryptography·onnxruntime wheel 이름으로 glibc 2.17·2.28·2.41 |
| 받은 wheel의 해시가 다르면 파일을 남기지 않는다 | `file://` URL로 맞는 해시와 틀린 해시 |
| `SHA256SUMS`가 모든 파일을 `sha256sum -c` 꼴로 적고, 다시 써도 자기 자신을 넣지 않는다 | 알려진 SHA-256 값(`abc`, 빈 파일)으로 대조 |
| `requirements.txt`가 모든 wheel을 버전과 해시로 고정한다 | 문자열 전체 대조 |
| `compat_digest.py`가 없는 문서를 거절한다 | 종료 코드 2 |

시험이 처음부터 통과했으므로 스크립트의 핵심 줄을 하나씩 깨서 시험이 실패하는지 확인하고 되돌렸다(`data/bench/offline12/mutation.txt`). wheel 고르기 차례 뒤집기, 해시 대조 빼기, 해시 목록이 자기 자신 넣기, 표식 판정 빼기, `bench` 거절 빼기, glibc 하한 빼기, 비어 있지 않은 폴더 받기, wheel 고르기를 폴더 만든 뒤로 옮기기 여덟 가지 모두 시험이 실패했다. 해시 목록 변이는 처음에 잡히지 않아 다시 쓰기 시험을 더한 뒤 잡혔다.

| 검사 | 결과 | 명령 |
|---|---|---|
| 스크립트 시험 | 24 통과 | `uv run pytest -q tests/unit/test_build_offline_bundle.py` |
| 전체 pytest(말뭉치·LibreOffice·계약 JSON·KaTeX·chromium 있음) | 3,066 통과, 실패 0, 건너뜀 0(36분 15초, 3b8cf92와 같은 작업 폴더, `data/bench/offline12/pytest-a.out`) | together11 (가)와 같은 변수로 `uv run --python 3.12 pytest -q -rs -p no:cacheprovider` |
| ruff | `ruff check src tests tools` 통과, `ruff format --check src tests tools` 359개 파일 그대로 | |
| mypy | `mypy src` 150개 파일 문제 없음, 새 파일 세 개 `mypy tools/build_offline_bundle.py tools/compat_digest.py tests/unit/test_build_offline_bundle.py` 문제 없음 | |

## 확인하지 못한 것

- 회사 운영 기계의 glibc 버전과 운영체제는 확인하지 못했다. glibc 2.41·2.28·2.17 세 컨테이너에서만 설치해 봤다.
- 묶음은 리눅스 기계에서만 만들어 봤다. 스크립트는 대상 환경을 고정해 판정하므로 macOS·Windows에서도 같은 묶음이 나오도록 짰지만 그 운영체제에서 돌려 보지 않았다.
- 패치 버전으로 가르는 환경 표식(`python_full_version >= '3.12.4'` 같은 꼴)은 3.12.0으로 판정한다. 지금 `uv.lock`의 패키지에는 그런 표식이 없다.
- 받기 시간 상한(120초)은 느린 망에서 재 보지 않았다.
- 검토 화면(`docengine review`)은 checkout의 `viewer/dist`를 읽으므로 묶음 설치만으로는 쓰지 않는다. 이 노드에서 바꾸지 않았다.
- 묶음을 만들 때 rea-hwp·docengine 빌드는 빌드 백엔드 `uv_build`를 패키지 색인에서 받으므로, 만드는 기계는 인터넷이 되어야 한다.
