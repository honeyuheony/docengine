# docengine

문서 파일 하나를 읽어 두 가지를 함께 만드는 파이썬 엔진이다. 하나는 RAG·LLM 에이전트가 읽을 파싱 본문(공통 규격 markdown과 검색용 청크)이고, 다른 하나는 브라우저 뷰어가 그릴 쪽 보기다. 이름은 임시다.

개발 중인 저장소다. 아래 값은 개발 기계에서 측정한 것이고 합격 판정이 아니다.

## 읽는 형식

| 형식 | 방식 |
|---|---|
| hwp 5.0 | [rea-hwp](https://github.com/honeyuheony/rea-hwp)로 조판한다 |
| pdf | PDFium으로 글자와 선을 읽고 규칙으로 제목·표·읽는 차례를 복원한다 |
| docx, pptx, xlsx, doc, ppt, xls, odt, odp, ods | 문서 구조는 직접 읽고, 쪽 보기는 LibreOffice로 조판한다 |
| 이미지 | OCR 모델이 있으면 글을 읽는다(아래 「OCR 모델 받기」) |
| csv, md, txt, html | 직접 읽는다 |
| hwpx | 문서 구조를 직접 읽는다. 조판 엔진이 없어 쪽 보기 대신 흐름 보기만 낸다. hwp 5.0과 같은 `[hwp]` 설치 묶음이 있어야 한다 |

변환 메모리는 프로세스마다 운영체제 상한으로 묶는다. 파이썬 API와 명령줄의 엔진은 문서마다 따로 띄운 프로세스에서 돌고, 그 프로세스가 시작할 때 주소 공간 상한(`RLIMIT_AS`)을 건다. 변환 서버는 `max_active`개의 미리 띄운 엔진 작업자 풀을 두어 모든 엔진 실행과 공유·보관 출력 생성을 그 풀 안에서 처리하고, 작업마다 같은 규칙으로 형식별 주소 공간 소프트 상한을 건 뒤 끝나면 복원한다(상한 초과·시간 초과·강제 중단·비정상 종료·처리 건수·RSS 초과 뒤에는 그 작업자를 버리고 새로 띄운다). 명령줄은 문서별 자식 프로세스 안에서, 변환 서버는 풀 작업자 프로세스 안에서 정본 JSON·markdown·청크·뷰 패키지 끝 파일까지 만든다. 상한을 넘으면 그 프로세스만 끝나고 호출자는 `LIMIT_EXCEEDED`(서버는 422, 첫 쪽을 보낸 뒤면 패키지 끝 `error.json`)를 받는다. 기본 상한은 2,048MiB이고, 정상 문서가 그보다 많이 쓰는 hwp5는 6,144MiB, docx는 3,584MiB, 이미지는 3,072MiB다. 환경 변수 `DOCENGINE_MEMORY_LIMIT_MIB`(MiB 단위 양의 정수)를 주면 모든 형식에 그 값을 쓴다. 엔진이 직접 띄운 LibreOffice(`soffice`)는 그 프로세스의 상한을 물려받는다. docker 컨테이너는 `RLIMIT_AS`를 물려받지 않으므로, LibreOffice 명령 틀(`DOCENGINE_SOFFICE_COMMAND`)에 `--memory {memory_mib}m --memory-swap {memory_mib}m`을 적어 그리는 파일 형식의 상한을 컨테이너 메모리 상한으로 넘긴다. 점수판의 기본 틀은 이렇게 적혀 있다. 컨테이너가 상한을 넘으면 docker가 soffice를 끝내고, 문서 모델은 그대로 둔 채 쪽 보기만 `RENDER_DEGRADED`로 남는다. 엔진과 출력 생성 프로세스는 numpy를 처음 import할 때 OpenBLAS가 코어 수만큼 버퍼를 잡다 상한에 걸리지 않게 `OPENBLAS_NUM_THREADS=1`로 시작한다. 운영자가 `OPENBLAS_NUM_THREADS`·`GOTO_NUM_THREADS`·`OMP_NUM_THREADS` 가운데 하나를 정했으면 그 값을 쓴다. 작게 만든 입력 하나로 2GiB 넘게 쓰던 9가지(docx·odt·pptx·ods·xlsx·md 두 가지·html·hwpx)는 명령줄과 서버에서 모두 이 상한 안에서 `LIMIT_EXCEEDED`로 끝난다. 측정한 값과 상한을 정한 근거는 [docs/mission/guard5.md](docs/mission/guard5.md)에 있다.

이 상한에는 여섯 가지 한계가 있다. 첫째, 리눅스에서만 지켜진다. macOS는 `RLIMIT_AS`를 지키지 않고 Windows에는 없으므로 그 운영체제에서는 컨테이너 메모리 상한을 따로 걸어야 한다. 둘째, 파이썬 API는 엔진만 묶는다. `api.parse`가 돌려준 정본으로 `api.to_json`·`api.chunk`를 부르면 그 일은 호출자 프로세스에서 상한 없이 돈다. 셋째, 엔진 프로세스가 변환 전에 미리 잡은 주소 공간(호출자가 죽었는지 지켜보는 스레드의 몫, 다시 읽은 주 모듈·sitecustomize·사전 적재 OCR 모델이 잡은 몫 가운데 평소 시작 크기 128MiB를 넘는 몫)은 상한에 더해 주므로, 그 공간을 변환이 실제로 쓰면 그만큼 상한을 넘는다. 다만 서버 작업자 풀은 시작·모델 적재 직후 잰 주소 공간을 기준값으로 고정해 앞 작업이 남긴 힙만큼 상한이 올라가지 않게 하며, 작업 뒤 잔류 주소 공간이 기준보다 256MiB 넘게 커지면 작업자를 교체한다(시작 뒤 지연 import한 모듈과 요청 입력 바이트는 기준값에 더하지 않으므로 작업 여유가 문서별 프로세스보다 최대 256MiB+입력 크기만큼 작을 수 있고, 작업 사이 상한을 복원해야 하므로 하드 상한은 유지한 채 소프트 상한만 건다). 넷째, 서버는 기본 설정(`retention_seconds=0`)에서 같은 입력을 공유하는 대기 요청이 없으면 정본 객체를 서버 프로세스로 받지 않지만, 결과 보관(`retention_seconds > 0`)을 켜거나 동시 요청이 같은 입력을 공유할 때는 변환에 성공한 정본을 서버 프로세스로 받으므로 그만큼 서버 프로세스 메모리를 쓴다. 다섯째, docker 명령 틀에 `{memory_mib}`를 넘기지 않으면 컨테이너 안 soffice는 묶이지 않는다. 컨테이너 상한은 주소 공간이 아니라 cgroup 메모리(RSS와 페이지 캐시)를 세고, 엔진 프로세스와 따로 걸리므로 LibreOffice를 쓰는 변환 하나는 상한의 두 배까지 쓸 수 있다. 여섯째, 상한을 수백 MiB로 낮추면 docker 클라이언트, glibc, OpenBLAS 같은 네이티브 코드가 할당에 실패해 `LIMIT_EXCEEDED`가 아니라 `ENGINE_CRASH`나 `RENDER_DEGRADED`로 끝날 수 있다. 예를 들어 기본보다 훨씬 낮은 상한(측정: 180·200MiB의 hwp 한 문서)에서는 OpenBLAS가 버퍼를 잡지 못하고 exit(1)해 `ENGINE_CRASH`로 끝난다. 기본 상한에서는 나지 않는다. 상한은 프로세스 하나에 걸리므로 동시 요청 수만큼 곱해진다.

엔진 프로세스는 리눅스·macOS에서 `subprocess`로 새 파이썬 인터프리터를 띄우고, 호출자의 `sys.path`·`sys.argv`·작업 폴더만 넘겨받는다. 그래서 `multiprocessing`의 daemon 프로세스(`Pool` 작업자, `daemon=True`로 띄운 프로세스) 안에서도 파이썬 API(`api.parse`, `docparse.build_document` 등)를 부를 수 있고, 호출한 스크립트(주 모듈)를 다시 읽지 않으므로 `if __name__ == "__main__":` 보호가 없는 스크립트나 표준 입력으로 넘긴 스크립트(`python - <<EOF`)에서도 돈다. 다만 엔진에 넘기는 함수·클래스나 그 객체(`CappedCall`의 작업 함수, 직접 만든 엔진 등)를 주 모듈에 정의하면 엔진 프로세스가 입력을 풀다 그것을 찾을 때 주 모듈을 다시 읽는다. 이 경우와 Windows(`multiprocessing`의 spawn으로 띄우므로 늘 주 모듈을 다시 읽고, daemon 프로세스 안에서는 띄우지 못한다)에서는 엔진 호출을 보호 아래에 두고 파일로 저장한 스크립트로 실행해야 한다. 보호가 없으면 호출자는 「엔진 프로세스가 시작하지 못하고 종료 코드 1로 끝났다」로 시작하는 `ENGINE_CRASH`를 받는다. 자식이 시작하지 못하거나 입력을 받는 도중 죽어도 호출자는 기다리지 않고 이 오류를 받으며, 자식이 입력을 받아 가지 않고 멈춰 있으면 처리 시간 상한에서 `LIMIT_EXCEEDED`로 끝난다. 리눅스·macOS에서는 호출한 프로세스가 죽으면 엔진 프로세스도 스스로 끝난다. 명령줄(`docengine`)과 변환 서버는 어느 운영체제에서든 이 조건을 지킨다.

## 구성

- `src/docengine`: 엔진(파이썬 API와 명령줄 도구 `docengine`), 변환 서버, 점수판
- `src/docparse`: 사내 라이브러리 docparse 0.4.0의 import 경로를 그대로 제공하는 호환 계층. 회사에서 docparse 0.4.0으로 뽑은 계약 JSON(2026-11-16) 기준으로 이름 30개의 시그니처·반환 형·예외 `code`·`frozen` 여부가 모두 맞는다. 3차 대조에서 회사가 docparse 소스를 읽고 알려 준 규칙으로 hwp 기본 출력의 선 없는 표 풀기, 머리말 안 표, 각주 줄 묶음, 칸 안 각주, 스타일 이름과 개조식 묶음에 따른 제목 판정, 표 서식(원본 칸·글자 모양 기록 값), `split_note_line`·`release_orphan_cell_pictures`·`Layout`을 맞췄다. 규칙이 정하지 않은 갈래는 추론으로 채웠고 [docs/compat/mapping.md](docs/compat/mapping.md)의 「회사에서 확인할 것」에 모았다. hwp 제목은 기본값에서 docparse처럼 스타일 이름과 개조식 묶음으로만 정하므로, 스타일 없이 만든 문서는 제목과 청크 절 경로가 비어 나온다. 환경 변수 `DOCPARSE_ENGINE_HEADINGS=1`을 주면 docparse 규칙으로 정한 제목은 그대로 두고 docengine 엔진이 제목으로 본 줄을 제목으로 더한다([docs/compat/mapping.md](docs/compat/mapping.md)의 「엔진 제목 선택지」). 칸 문단 모양처럼 docengine 정본에 없는 값은 빈 값으로 두고 경고를 남기며, 규칙을 모르는 호출(`HwpExtractor`의 메서드, `runs_for`, hwp 밖 형식의 `extractor_for`·`build_rea_layout` 등)은 경고를 남기고 오류를 낸다. docparse 0.4.0에 없는 docengine 확장으로, 이미 만든 정본 하나에서 OKF 문서·rea 서식·표 격자를 원본 기록 한 번 읽기로 조립하고 rea 글 층에 그림 OCR 글을 넣는 `docparse.assemble.hwp_views`가 있다([docs/compat/mapping.md](docs/compat/mapping.md)의 「hwp_views」). 이 배포물은 최상위 패키지 `docparse`를 함께 설치하므로 실제 docparse와 한 환경에 둘 수 없다. 대조 절차는 [docs/compat/README.md](docs/compat/README.md)에, 이름별 상태는 [docs/compat/mapping.md](docs/compat/mapping.md)에 있다
- `viewer`: 브라우저 모듈과 기본 뷰어 화면
- `deploy`: 변환 서버 오프라인 컨테이너 이미지(`Dockerfile`, `entrypoint.sh`, `healthcheck.py`, `compose.yaml`, `k8s-deployment.yaml`, `verify.sh`)
- `docs/spec`: 요구사항 목록, 정본·청크·markdown·뷰 패키지 규격, HTTP API
- `docs/api`: 파이썬 API와 명령줄 설명
- `docs/ops`: 변환 서버 오프라인 빌드·메모리 산정·다중 인스턴스·관측·보안·업그레이드 운영 안내
- `docs/mission`: 2026-11-12 기준선과 측정 기록
- `corpus/manifest`: 평가 묶음의 파일 목록. 문서 원본은 저장소에 없다

## 설치

Python 3.12 이상과 [uv](https://docs.astral.sh/uv/)가 필요하다.

```bash
git clone https://github.com/honeyuheony/docengine
cd docengine
uv sync --all-extras
```

rea-hwp는 패키지 색인에 없고 GitHub의 고정된 커밋에서 설치된다. 인터넷이 막힌 기계에는 아래 「인터넷 없이 설치」의 묶음으로 들여간다. 오피스 형식의 쪽 보기에는 LibreOffice가 따로 필요하다.

### OCR 모델 받기

이미지 파일과 hwp 그림 속 글은 OCR 모델 파일 세 개(PP-OCRv5 검출·한국어 인식 ONNX와 인식 문자 사전 `inference.yml`, PaddlePaddle 공식 허깅페이스 저장소의 커밋 고정 판)가 있어야 읽는다. 모델은 저장소와 휠에 들어 있지 않고, 엔진은 실행 중에 모델을 받지 않는다. 설치한 docengine의 명령으로 한 번 받고, 그 폴더를 환경 변수로 준다.

```bash
docengine fetch-ocr-models ocr-models                 # checkout에서는 uv run docengine fetch-ocr-models ocr-models
export DOCENGINE_OCR_MODEL_DIR="$(pwd)/ocr-models"
```

명령은 `src/docengine/engines/image/models.py`에 고정한 URL에서 받아 고정한 SHA-256과 대조하고, 해시가 이미 맞는 파일은 다시 받지 않는다. 해시가 다르거나 받는 중 연결이 끊기거나 폴더를 만들거나 쓰지 못하면 받다 만 파일을 남기지 않고 종료 코드 1로 끝나며, 네트워크 문제와 파일 문제를 나눠 무엇을 확인할지 적는다. 명령 자체는 extras 없이 돌지만, OCR을 돌리려면 `image` extras(numpy·onnxruntime·pillow)가 설치되어 있어야 한다. 인터넷이 막힌 기계에는 아래 묶음의 `--ocr-models`로 모델을 함께 들여간다.

```bash
uv run docengine --help
uv run docengine md 문서.hwp
```

### 인터넷 없이 설치

인터넷이 되는 기계의 checkout에서 묶음 폴더를 만들고, 그 폴더를 통째로 설치할 기계에 옮긴다. 묶음은 CPython 3.12, 리눅스 x86_64용이고, 모든 버전과 해시는 `uv.lock`을 따른다.

```bash
uv run python tools/build_offline_bundle.py --out docengine-bundle                         # hwp 호환 계층만
uv run python tools/build_offline_bundle.py --out docengine-bundle --extra pdf --extra md  # 선택 extras를 더할 때
uv run python tools/build_offline_bundle.py --out docengine-bundle --ocr-models            # OCR 모델과 image extras를 더할 때
```

- 늘 넣는 것: docengine wheel(`--ref`로 준 커밋, 기본은 HEAD를 `git archive`로 풀어 빌드하므로 커밋하지 않은 변경은 섞이지 않는다), rea-hwp wheel(`pyproject.toml`에 고정한 커밋을 받아 빌드한다), 그 의존성(cffi, cryptography, olefile, pycparser).
- `--extra`로 더하는 것: `md`, `pdf`, `image`, `server`. 점수판 전용 `bench`는 배포물에 넣지 않으므로 거절한다.
- `--ocr-models`(기본은 넣지 않는다): OCR 모델 파일 세 개를 `docengine fetch-ocr-models`와 같은 코드로 받아 `ocr-models/`에 넣고, OCR을 돌리는 `image` extras를 함께 넣는다. 모델의 URL과 SHA-256은 `--ref` 커밋의 `models.py` 값을 쓴다. 모델 파일은 `SHA256SUMS`와 `bundle.json`의 `ocr_models`에 들어가고, `INSTALL.md`에는 설치 기계에서 `DOCENGINE_OCR_MODEL_DIR`를 그 폴더로 주는 단계가 더해진다.
- `--glibc`(기본 2.28): 설치할 기계의 glibc 버전이다. 이 버전 이하용으로 만든 manylinux wheel만 고른다. hwp만 넣으면 2.17까지 내릴 수 있고, `image`는 onnxruntime 때문에 2.28 이상이어야 한다. 맞는 wheel이 없으면 아무것도 받기 전에 패키지 이름을 밝히고 멈춘다.
- 묶음 구성: `wheelhouse/`(wheel), `requirements.txt`(모든 wheel을 버전과 SHA-256으로 고정), `SHA256SUMS`(묶음 안 모든 파일의 해시), `bundle.json`(만든 커밋, `uv.lock` 해시, wheel 목록과 출처), `INSTALL.md`, `compat_digest.py`.
- 종료 코드: 0 성공, 1 받기·빌드·해시 대조 실패, 2 잘못된 입력(모르는 extras, 비어 있지 않은 출력 폴더, 잘못된 glibc 버전).

설치할 기계에서는 python3.12와 묶음 폴더만 있으면 된다.

```bash
cd docengine-bundle
sha256sum -c SHA256SUMS
python3.12 -m venv .venv
.venv/bin/pip install --no-index --find-links wheelhouse --require-hashes -r requirements.txt
.venv/bin/python compat_digest.py 문서.hwp
```

`compat_digest.py`는 문서마다 `docparse.build_document`·`read_table_grid`·`chunk_document` 출력 repr의 SHA-256과 바이트 수를 낸다. 같은 문서를 개발 checkout에서 `uv run python tools/compat_digest.py 문서.hwp`로 낸 값과 같으면 설치한 호환 계층이 개발 환경과 같은 출력을 낸다. 네트워크를 끊은 python:3.12 컨테이너(glibc 2.41)에서 잰 값은 hwp 묶음 7.3MB(wheel 6개)에 pip 설치 1.2초, 선택 extras를 모두 넣은 묶음 60.0MB(wheel 23개)에 pip 설치 4.0초였다. glibc 2.28과 2.17 시스템 이미지에서도 설치했고, 세 환경 모두 공개 hwp 두 건의 출력 해시가 개발 환경과 같았다([docs/mission/offline12.md](docs/mission/offline12.md)). `--ocr-models`를 준 묶음(extras hwp·image, wheel 12개 55.5MB와 모델 두 파일 18.3MB)도 네트워크를 끊은 python:3.12-slim 컨테이너에서 묶음만으로 설치했고, 묶음의 `ocr-models`를 `DOCENGINE_OCR_MODEL_DIR`로 주자 직접 그린 PNG의 글을 읽었다([docs/mission/fetch15.md](docs/mission/fetch15.md)). 0.0.2 휠로 만든 hwp 묶음과 `--ocr-models` 묶음은 네트워크를 끊은 glibc 2.28 시스템 이미지에서 설치해, 공개 hwp 두 건의 출력 해시가 개발 환경과 같고, 빈 폴더에 `docengine fetch-ocr-models`를 부르면 받다 만 파일 없이 종료 코드 1로 끝나며, 묶음의 모델 폴더에 부르면 다시 받지 않고 해시 일치로 끝나는 것을 확인했다([docs/release/0.0.2.md](docs/release/0.0.2.md)). 검토 화면(`docengine review`)은 checkout의 `viewer` 빌드를 읽으므로 묶음 설치만으로는 쓰지 않는다. docparse 0.4.0을 쓰는 서비스에 이 묶음을 넣고 되돌리는 순서와 시범 운영 점검표는 [docs/pilot.md](docs/pilot.md)에 있다.

기본 `hwp` 묶음 밖의 구성 요소(선택 extras, LibreOffice, OCR 모델, 글꼴)가 없을 때의 동작은 아래와 같다. 명령줄의 종료 코드 3은 오류 코드 `MISSING_COMPONENT`다.

| 없는 것 | 영향받는 형식·기능 | 동작 |
|---|---|---|
| LibreOffice(`soffice`가 PATH에 없고 `DOCENGINE_SOFFICE_COMMAND`도 없음) | docx, pptx, odt, odp의 쪽 보기 | 변환은 성공한다. 정본에 `RENDER_DEGRADED` 경고를 남기고 쪽 대신 흐름 보기(`flow.html`)만 낸다. 문서 구조, markdown, 청크는 그대로 나온다. 시험한 xlsx·ods 표본은 경고 없이 흐름 보기를 냈다 |
| LibreOffice | doc, ppt, xls | `MISSING_COMPONENT`로 실패한다 |
| `pdf`·`md`·`image` extras | pdf, md, 이미지 | 그 형식만 `MISSING_COMPONENT`로 실패한다 |
| OCR 모델 폴더(`DOCENGINE_OCR_MODEL_DIR`) | 이미지 | `image` extras가 있어도 `MISSING_COMPONENT`로 실패한다. 모델은 `docengine fetch-ocr-models`나 묶음의 `--ocr-models`로 들여간다 |
| OCR 모델 폴더 또는 `image` extras | hwp 안의 그림 | 변환은 성공하고, 그림 속 글을 읽지 못했다는 `TEXT_LOSS` 경고를 남긴다. 정본 그림 목록(`figures`)의 그림마다 사유 `no_model`이 남고, `image` extras가 없으면 화소 크기가 `null`이다. 개발 환경에서 낸 비교용 출력 해시도 이 변수 없이 낸 값이므로, 변수를 주면 그림이 있는 문서의 출력이 기준과 달라질 수 있다 |
| 서버의 글꼴 파일 | hwp 쪽 보기 | 글꼴 폴더가 없는 컨테이너에서도 쪽 SVG를 낸다 |

### 오프라인 컨테이너 이미지 배포와 운영

인터넷이 막힌 리눅스 기계에서 변환 서버(`docengine serve`)를 컨테이너로 띄울 때는 `tools/build_offline_bundle.py --server-image`로 wheel·`tini`·LibreOffice 26.2.6.3(SHA-256 고정)·글꼴 6종·선택 OCR 모델(`--ocr-models`)·`deploy/` 빌드 파일을 한 묶음 폴더에 모은 뒤, 기반 이미지 `python:3.12-slim`과 묶음 폴더만으로 `docker build --network none`을 실행한다.

```bash
# (가) 준비: 인터넷이 되는 기계
uv run --python 3.12 python tools/build_offline_bundle.py --out docengine-server-bundle --server-image --ocr-models

# (나) 빌드: 인터넷이 막힌 기계(python:3.12-slim 사전 반입)
(cd docengine-server-bundle && sha256sum -c SHA256SUMS)
docker build --network none --build-arg INCLUDE_LIBREOFFICE=1 --build-arg INCLUDE_OCR_MODELS=1 \
  -t docengine-server:0.0.2 docengine-server-bundle
```

컨테이너는 비루트(`10001:10001`), PID 1 `tini`, `/v1/ready` `HEALTHCHECK`, `STOPSIGNAL SIGTERM`, 읽기 전용 루트(`--read-only` + `/tmp` tmpfs)를 기본 지원하며, `INCLUDE_LIBREOFFICE=0`으로 빌드하면 LibreOffice·글꼴 층을 빼고 오피스 쪽 보기가 `RENDER_DEGRADED`로 동작한다. 한 명령 검증은 `deploy/verify.sh`, 메모리 산정식(4 vCPU·8 GiB, 8 vCPU·16 GiB 권장표와 기본 상한 vs 전역 상한 절충), 다중 인스턴스 `/v1/jobs` 라우팅 조건, `/metrics` 경보와 구조화 로그, 보안, 업그레이드·되돌리기 절차는 [docs/ops/README.md](docs/ops/README.md)에 있다.

## 검토 화면

파일마다 쪽 보기가 원본과 같은지와 LLM이 받을 파싱 출력이 맞는지를 나란히 보는 로컬 화면이다. 저장소를 내려받은 작업 폴더(checkout)에서 `viewer`를 먼저 빌드한다(`npm ci && npm run build`).

```bash
uv run docengine review 문서폴더 --port 8010
```

화면은 `http://127.0.0.1:8010/`에서 열리고 이 기계 밖에서는 열리지 않는다. 왼쪽 목록은 하위 폴더까지 읽을 수 있는 확장자의 파일을 보이고, 고른 파일의 형식·쪽 수·변환 시간·오류 코드를 채운다. 가운데는 기본 뷰어 화면이 그린 쪽 보기다. 쪽 모델이 없는 형식(hwpx, LibreOffice가 없을 때의 오피스 형식 등)은 흐름 보기로 나온다. 오른쪽 탭은 markdown(`to_markdown`), 청크(`docparse.chunk_document`의 절 경로·글자 수·쪽), OKF 요소(docparse 0.4.0 호환 계층이 내는 문서 요소 형식, `docparse.build_document`와 같은 조립), 접어서 여는 정본 JSON이다. 청크·OKF 탭은 화면을 띄울 때 준 `DOCPARSE_ENGINE_HEADINGS` 값을 따르므로, 엔진 제목을 더한 출력을 보려면 `DOCPARSE_ENGINE_HEADINGS=1 docengine review <폴더>`로 띄운다. 청크·OKF 탭은 기본으로 쪽 보기에서 지금 보는 쪽의 항목만 보인다. 변환은 다른 명령처럼 메모리 상한을 건 엔진 프로세스에서 파일마다 한 번 하고, 결과는 서버 메모리에 둔다. 같은 파일을 다시 고르면 보관한 결과를 쓰고, 파일의 크기·수정 시각·상태 변경 시각(권한만 고쳐도 바뀐다)이 바뀌면 다시 변환한다. 변환에 실패한 파일은 오류 코드와 함께 목록에 남는다. 읽기 권한이 없는 파일처럼 엔진 밖에서 실패한 경우는 `ENGINE_CRASH`로 표시한다. 오피스 형식의 쪽 보기를 보려면 `DOCENGINE_SOFFICE_COMMAND`로 LibreOffice 명령을 준다.

- 결과 보관 상한: 서버는 최근에 고른 결과부터 16건, 합계 512MiB(보관한 파이썬 객체 크기의 합, 프로세스 메모리는 이보다 크다)까지 두고, 넘으면 가장 오래 고르지 않은 결과부터 버린다. 방금 변환한 결과 하나는 크기 상한을 넘어도 남긴다. 상한은 `DOCENGINE_REVIEW_MAX_RESULTS`(1 이상의 정수)와 `DOCENGINE_REVIEW_MAX_MIB`(0보다 큰 수)로 바꾸며, 값이 잘못되면 명령이 종료 코드 2로 끝난다. 버린 파일은 목록에서 처음 상태로 돌아가고, 다시 고르면 다시 변환한다.
- 기호 링크: 폴더 안의 링크 파일은 링크를 푼 실제 위치가 그 폴더 안일 때만 목록에 오른다. 폴더 밖을 가리키는 링크 파일은 목록에서 빠지고, 폴더를 가리키는 링크는 따라 들어가지 않는다. 폴더 밖 문서를 함께 보려면 링크 대신 복사한다.
- 접속 제한: 서버는 요청의 Host가 `127.0.0.1` 또는 `localhost`이고 포트가 `--port` 값일 때만 응답하고, 그 밖의 Host에는 400(`BAD_HOST`)을 돌려준다. 외부 도메인 이름을 127.0.0.1로 풀리게 해서 다른 웹 페이지가 이 화면의 문서를 읽는 방식(DNS 재바인딩)을 막으려는 것이다. 변환 요청(POST)에 다른 출처의 Origin이 붙어 있으면 403(`BAD_ORIGIN`)으로 거절한다. 오류 응답을 포함한 모든 응답에 엄격한 CSP(브라우저가 불러올 수 있는 출처를 정하는 응답 헤더, Content-Security-Policy)와 `X-Content-Type-Options: nosniff`를 붙인다.

## 시험

```bash
uv run pytest -q
uv run ruff check src
```

시험 가운데 상당수는 평가용 문서 말뭉치와 그 정답 PDF를 읽는다. 말뭉치 위치는 환경 변수 `REA_HWP_CORPUS`로 주며, 주지 않았거나 그 폴더가 없으면 말뭉치를 읽는 시험은 사유를 밝히고 건너뛴다. 실제 LibreOffice로 도는 시험은 `DOCENGINE_TEST_LO_COMMAND`와 `DOCENGINE_TEST_LO_IMAGE`가 있을 때만 돈다. 뷰어 시험은 `npm`과 `viewer/node_modules`(`viewer`에서 `npm ci && npm run build`)가 없으면, 점수판의 브라우저 시험은 playwright chromium이 없으면 건너뛴다. 건너뛰는 조건은 `tests/external_inputs.py`에 모여 있다. 브라우저 시험·뷰어 인수 시험·점수판이 띄우는 chromium은 `docengine.bench.chromium`이 고른다. `DOCENGINE_CHROMIUM`에 실행 파일 경로를 주면 그것을 쓰고, 주지 않으면 playwright 브라우저 폴더(`PLAYWRIGHT_BROWSERS_PATH`, 없으면 리눅스 `~/.cache/ms-playwright`, macOS `~/Library/Caches/ms-playwright`, Windows `%LOCALAPPDATA%\ms-playwright`)의 `chromium_headless_shell-<판>` 가운데 실행할 수 있는 파일이 있는 가장 높은 판을 쓴다. 둘 다 없으면 `browser` 표시가 있는 파이썬 브라우저 시험은 건너뛰고, 점수판은 잉크 채점(TH-14) 문서와 뷰어 측정(TH-51)을 검사불가로 남긴다. 머리 없는 판(headless shell, 화면 없이 도는 chromium)은 `uv run playwright install chromium`으로 받는다. 뷰어 인수 시험은 브라우저를 띄우기 직전에 `uv run python -m docengine.bench.chromium`이 찍는 경로를 받아 같은 규칙을 쓰고, `DOCENGINE_CHROMIUM`이 있으면 uv를 부르지 않는다. `REA_HWP_CORPUS` 경로를 잘못 적어도 말뭉치 시험 400여 건이 실패 없이 건너뛰므로, 말뭉치로 검사할 때는 `pytest -rs`로 건너뜀 수와 사유를 확인한다. 뷰어 인수 시험(`viewer`에서 `npm run test:acceptance`)은 건너뛰지 않는다. 시험 패키지를 말뭉치 문서로 만들므로 `REA_HWP_CORPUS`가 없으면 `tests/make_fixture.py`가 그 변수를 달라는 메시지를 내고 멈추며, 시험 20건이 모두 실패한다. 이 시험은 `REA_HWP_CORPUS=<말뭉치 폴더> npm run test:acceptance`로 돌린다.

## 지금 수준

2026-12-10 개발 기계(CPU 12개, 메모리 27GB)에서 커밋 a8b4eb0으로 측정한 값이고, 말뭉치가 없는 기계에서는 재현할 수 없다. 0.0.2(합친 커밋 9ceee08)에서 2026-12-11에 다시 측정한 H1·오피스·ODL·parse-gold 채점 값과 호환 계층 출력은 이 값과 같다(오피스는 실행 날짜를 글로 담는 문서 둘 제외, [docs/mission/release15.md](docs/mission/release15.md)). 자세한 표와 측정 명령은 [docs/mission/together14.md](docs/mission/together14.md)에, 그 전 측정은 [docs/mission/together13.md](docs/mission/together13.md), [docs/mission/together12.md](docs/mission/together12.md), [docs/mission/together11.md](docs/mission/together11.md), [docs/mission/together10.md](docs/mission/together10.md), [docs/mission/together9.md](docs/mission/together9.md), [docs/mission/together8.md](docs/mission/together8.md), [docs/mission/together7.md](docs/mission/together7.md), [docs/mission/together6.md](docs/mission/together6.md), [docs/mission/together5.md](docs/mission/together5.md), [docs/mission/together4.md](docs/mission/together4.md), [docs/mission/together3.md](docs/mission/together3.md), [docs/mission/together2.md](docs/mission/together2.md), [docs/mission/together.md](docs/mission/together.md), [docs/mission/baseline.md](docs/mission/baseline.md)에 있다. hwp 5.0은 rea-hwp 0.2.22(공개 저장소 커밋 b81523f)로 조판한다. 오피스 pptx의 글자 원점처럼 실행마다 흔들리는 문서가 있는 값은 together4.md·together5.md·together6.md·together7.md·together8.md·together9.md·together10.md·together11.md·together12.md·together13.md·together14.md에 그 사실과 함께 적었다.

| 항목 | 값 |
|---|---|
| hwp5 548건: 무결 문서 비율 | 97.8% |
| hwp5 548건: 가장 큰 문서(16,384쪽)의 그리기 시간 | 78~79초(단독 두 번), 처리 시간 상한 240초 |
| pdf, opendataloader-bench 200건: 종합 / 표 TEDS / 제목 F1 | 0.914 / 0.862 / 0.753 |
| docx 37건(Office 정답 PDF 대조): 무결 / 쪽 수 일치 | 26건 / 31건 |
| pptx 45건: 무결 | 41건 |
| xlsx 인쇄 보기 6건: 무결 | 3건 |
| hwp5 547건 markdown 본문 보존: 누락 / 초과 글자 | 40 / 448(약 388만 글자 중) |
| hwp5 547건 청크: 절 경로가 채워진 청크 | 8,281 / 10,350(80.0%) |

0.0.2는 그림 속 글(OCR)을 다루는 기능 넷을 더했다. hwp5 정본의 그림 목록 `figures`(스키마 1.1)와 그림마다 OCR 결과·건너뛴 사유, 그림 OCR 줄을 제목·문단·표로 나누는 `EngineOptions.picture_layout`과 머리말·꼬리말 그림을 OCR하지 않는 `ocr_furniture_pictures`, 정본 하나로 OKF 문서·rea 서식·표 격자를 조립하는 `docparse.assemble.hwp_views`, OCR 모델을 받는 `docengine fetch-ocr-models`다. 새 선택지가 기본값이면 OCR 모델이 있든 없든 정본(`figures` 필드와 `schema_version` 말고)과 docparse 호환 출력이 0.0.1과 같다. 그림 레이아웃은 공개 hwp 그림 18개를 눈으로 판정한 표 27개 가운데 맞음이 4개라 기본값을 끔으로 두었다. 공개 API, 휠 SHA-256, 측정값과 확인하지 못한 것은 [docs/release/0.0.2.md](docs/release/0.0.2.md)에 있다.

xlsx 인쇄 보기 무결 3건 가운데 Tables.xlsx는 채점기 무결 판정을 세분한 것만으로, 56644.xlsx는 엔진 변경(쪽 수)과 판정 세분이 함께 있어 무결이 되었다. 세분한 판정에서는 정답 PDF에도 같은 자리에 있는 쪽 밖 넘침과 폭이나 높이가 1pt 미만인 정답 비트맵은 실패로 세지 않는다([docs/mission/together13.md](docs/mission/together13.md) 「오피스 정답 112건」). pptx 무결 41건 가운데 tdf105739와 tdf169088은 채점기 판정 변경만으로 무결이 되었다. 정답의 shading(그라데이션) 채우기를 그림 누락에서 빼고, 정답의 기호 글꼴 사설 영역 글자를 출력과 같은 규칙으로 읽게 한 것이다. 같은 묶음의 엔진 변경(pptx 첫 줄 기준선, Calibri Light 대체 글꼴)으로 바뀐 무결 판정은 없고, 엔진 변경은 글자 원점 일치(TH-12)를 pptx에서 446자(119 → 575/1,391자 가운데 판정 변경 4자와 날짜 필드 문서 6자를 뺀 몫), ppt에서 1,137자(563 → 1,700/2,274자) 올렸다(판정 변경 목록은 `src/docengine/bench/metrics.py`의 `JUDGMENT_CHANGES`, 엔진 변경 몫과 판정 변경 몫은 [docs/mission/together14.md](docs/mission/together14.md) 「오피스 정답 112건」). pdf 표 TEDS는 칠한 머리 행만 있는 세 칸 표를 아래 행까지 읽고, 어느 칸의 경계도 아닌 격자선과 글 없는 좁은 열을 지우고, 가로선 표의 두 줄 머리 칸을 한 행으로 두면서 0.821에서 올랐다([docs/mission/pdftable14.md](docs/mission/pdftable14.md)).

LLM·RAG용 파싱 출력의 품질은 공개 문서 369건으로 만든 정답 묶음 `parse-gold`로 측정한다(`docengine bench --corpus parse-gold`, 척도 정의는 [docs/spec/parse-quality.md](docs/spec/parse-quality.md), 정답 입력 자료는 저장소에 넣지 않고 [corpus/manifest/parse-gold.csv](corpus/manifest/parse-gold.csv)에 출처와 라이선스만 적었다). 정답은 원본에 적힌 구조(개요 수준, 표 병합 표시)에서 docengine과 따로 만든 것이라, docx·xlsx의 값이 1.0에 가깝다는 것은 원본 구조를 잃지 않는다는 뜻이고 서식만으로 만든 제목이나 선 없는 표를 찾는다는 뜻은 아니다. hwpx는 개요 제목이 없는 문서 136건 가운데 34건에 사람이 화면에서 표시한 겉모양 제목(글자 크기·굵기로 제목 구실을 하는 줄)을 정답에 더했다. 이미지는 OCR 모델이 있을 때의 값이고, 영어 30건(opendataloader-bench PDF를 그린 그림과 그 정답 markdown)과 한국어 26건(한글 문서를 한글 2022로 변환한 PDF 한 쪽을 그린 그림과 그 PDF의 책갈피·글 층·선에서 만든 정답)을 따로 적는다.

| 형식(문서 수) | 제목 F1 | 표 칸 일치 | 글자 재현 | 읽는 차례 |
|---|---|---|---|---|
| docx(73) | 0.995 | 1.000 | 0.99999 | 1.000 |
| pptx(73, 매크로 포함 파일 1건 거부) | 0.952 | 1.000 | 0.942 | 0.996 |
| xlsx(24) | 정답 제목 없음 | 0.971 | 1.000 | 1.000 |
| hwpx(143) | 0.938 | 0.998 | 0.99989 | 1.000 |
| 이미지 영어(30) | 0.737 | 0.793 | 0.967 | 0.972 |
| 이미지 한국어(26) | 0.515 | 0.439 | 0.971 | 0.993 |

이미지 두 줄은 imgko13이 커밋 1089f6d에서 올린 값이고, 합친 커밋 899083e와 a8b4eb0에서도 이미지 56건의 채점 값이 같다. hwpx 제목 F1은 기호 뒤 한 글자 월 머리, 별표로 가린 본문이 딸린 절, 굵은 「부칙」, 「유형 1.」 같은 이름 뒤 번호 줄을 제목으로 고르면서 0.878에서 올랐다([docs/mission/hwpxhead14.md](docs/mission/hwpxhead14.md)). 한국어 쪽은 1화소 회색 선으로 그은 표와 단계마다 들여쓴 개요 번호 줄(「가.」「1)」「(1)」)을 찾으면서 올랐고, 서식 표·점선 표와 정답 밖 화면 제목이 손실로 남아 있다([docs/mission/imgko13.md](docs/mission/imgko13.md)).

파일마다 쪽 보기와 이 파싱 출력을 눈으로 대조하려면 위 「검토 화면」의 `docengine review <폴더>`를 쓴다. 합친 커밋에서 hwp·hwpx·docx·pptx·xlsx·pdf·이미지 파일과 깨진 파일을 차례로 열어, 외부 요청과 화면 오류 없이 쪽 보기(쪽 모델이 없는 형식은 흐름 보기)와 markdown·청크·OKF·정본 탭이 나오는 것을 확인했다.

본문 보존의 누락 40글자는 한 문서에서 나눈 표마다 되풀이한 머리글 행 글자다. 측정 스크립트를 이 기계에서 다시 만들면서 청크를 나누는 설정이 바뀌어 생긴 값이고, 같은 스크립트로 잰 18f2f1f(네 번째 묶음)도 40이다. 청크 수와 절 경로가 채워진 청크 수는 아래 약한 제목 규칙이 제목을 더한 39건에서 바뀌었고(together7의 10,249 / 8,100에서 10,349 / 8,279), hwpxhead14가 「부칙」과 「유형 1.」 제목을 더한 두 문서에서 다시 바뀌었다(10,350 / 8,281).

16,384쪽 문서의 그리기 시간은 18f2f1f에서 같은 기계로 192초였다. 쪽마다 같은 그림을 다시 풀고 해시하던 일을 문서 한 건에 한 번으로 줄였다. 이 문서를 뷰 패키지까지 만드는 엔진 프로세스의 주소 공간 최댓값은 3,664MiB로 hwp5 상한(6,144MiB) 안이다. 다른 무거운 작업과 겹쳐 1분 부하가 5~10일 때는 이 고침을 넣은 코드에서 131초까지 늘어난 적이 있다.

오피스 형식의 쪽 보기는 LibreOffice 조판이 Office와 달라 생기는 차이가 크다. 그래서 LibreOffice로 조판할 때마다 저장소에 든 OFL 파생 글꼴 두 가지(Docengine Tall Sans, Docengine Narrow Mono)를 문서마다 만드는 임시 프로필에 넣고, 정답 PC에 없는 Humnst777 Lt BT와 LibreOffice에 같은 폭의 글꼴이 없는 Consolas를 이 글꼴로 바꿔 그린다. 이 바꾸기는 docx만이 아니라 LibreOffice를 거치는 모든 형식(pptx, 인쇄 영역이 있는 xlsx, odt·odp·ods, OOXML로 바꾼 doc·ppt·xls)에 똑같이 들어간다. `DOCENGINE_FONT_DIR`로 원본 글꼴 폴더를 주면 바꾸기 표와 파생 글꼴을 모두 쓰지 않는다. docx(OOXML로 바꾼 doc 포함)는 LibreOffice에 넘기기 전에, Word와 다르게 배치되는 표 설정 두 가지를 Word의 배치에 맞춘 사본으로 바꾼다. 떠 있는 표(글 둘러싸기를 켠 표)의 머리글 행 반복은 Word처럼 빼고, 칸 간격이 없는 표의 입체 테두리(칸 테두리 `w:tcBorders`와 표 테두리 `w:tblBorders`의 `outset`·`inset`)는 Word처럼 한 줄 굵기로 세도록 실선으로 바꾼다. 문서 모델은 원본으로 읽는다([docs/mission/docxview13.md](docs/mission/docxview13.md)). pptx(OOXML로 바꾼 ppt 포함)는 LibreOffice에 넘기기 전에 글 상자·표 칸·SmartArt 그리기 도형의 위·아래 여백을 같은 거리만큼 옮겨, 첫 줄 기준선을 PowerPoint 위치에 맞춘 사본을 쓴다. LibreOffice는 첫 줄 위를 글자 크기로 잡고, PowerPoint는 줄 높이(1.2×크기)를 글꼴의 usWin 위·아래 비율로 나눠 잡는다(Calibri 18pt에서 1.15pt 차이). 줄 간격 90~100%이고 정답 PDF로 비율을 잰 라틴 글꼴만 고치며, 문서 모델은 원본으로 읽는다([docs/mission/pptxview14.md](docs/mission/pptxview14.md)). Calibri Light는 폭이 같은 공개 글꼴이 없어, 너비가 가장 가까운 Carlito로 바꿔 그린다(대체표 `reference_pc`의 `near_width`). 인쇄 영역이 있는 xlsx(OOXML로 바꾼 xls 포함)는 조판 백엔드에 넘기는 사본에 한국어판 Excel이 인쇄할 때 쓰는 값을 적는다. 테마 글꼴(`scheme` minor·major)은 테마의 한글(`Hang`) 글꼴로 그리되 맑은 고딕은 숫자 폭이 같은 Liberation Sans로 적고, 기본 글꼴이 맑은 고딕 11pt이면 사용자 지정 높이가 아닌 행을 16.68pt 이상으로 고정하며, `paperSize`가 없는 시트는 A4로 인쇄한다. 문서 모델과 격자 모델은 원본으로 만든다([docs/mission/xlsxview13.md](docs/mission/xlsxview13.md)). 각주의 이어지는 줄은 4칸 들여쓰기로 내므로, 각주 확장이 없는 markdown 파서에서는 코드 블록으로 읽힌다.

hwp 제목은 문단 모양의 개요 수준뿐 아니라 번호 체계(「1.」「가.」「제N장」 등), 문단 스타일 이름, 문서 제목 조건으로도 고른다. 기본값은 확신이 높은 강한 제목을 올리고, 본문과 같은 크기라도 굵게 쓴 번호 줄(「가. 과업목적」)은 같은 꼴이 둘 이상이면 올린다. 기호로 시작하는 줄(「□ …」)은 같은 기호·자리·단계에서 아래에 본문이 딸린 줄이 둘 이상일 때만 약한 제목으로 올리고(기호 뒤 한글·영문이 한 글자여도 숫자와 합쳐 두 글자 이상이면 판정에 넣는다. 「■ 3월」, [docs/mission/hwpxhead14.md](docs/mission/hwpxhead14.md)), 글자 크기·굵기만으로 고른 번호 없는 줄은 올리지 않는다. 다만 참고문헌·색인·부칙처럼 이름이 정해진 뒷붙이 제목 줄은 표 밖에서 본문 크기 이상으로 굵게 쓰면 올린다. 규제영향분석서처럼 같은 서식을 되풀이하는 문서에서는 같은 글로 되풀이되는 굵은 괄호 머리(「< 규제 개요 >」) 가운데 바로 뒤에 본문이 있고 다음 번호 제목이 1로 다시 시작하는 줄도 올려, 앞 서식의 번호 절을 거기서 닫는다. 새 번호 절이 상위 절 머리를 못 고르는 문서에서는 뒤 내용을 덮는다. 원본에서 그 위 절 머리가 새로 시작하는데 엔진이 그 머리(번호 없는 큰 줄, 굵지 않은 서식 머리, 「6 경고 및 표시」처럼 번호 체계로 읽지 못하는 줄, 목차로 잘못 본 별첨 상자 등)를 고르지 못하면 새 절이 다음 제목 앞까지 이어진다. 표가 문단에 붙은 번호 절(「② 이해관계자 의견수렴」)은 본문 없는 목록 줄로 보고 지우므로, 앞 절(「① 대안의 비교」)이 그 표까지 덮는다. H1에서 제목이 바뀐 58건의 경로가 바뀐 청크 1,469개 가운데 136개는 1c41354에서 맞던 경로 대신 이렇게 틀린 조상을 받는다([docs/mission/weakhead8.md](docs/mission/weakhead8.md) 4.4절). 위 표의 80.0%는 경로가 채워진 비율이고 맞는 비율이 아니다. 경로가 맞는지는 규칙을 다듬으며 읽은 표본 84건에서만 확인했다. docparse 0.4.0 호환 계층은 기본값에서 docparse처럼 스타일 이름과 개조식 묶음으로만 제목을 정한다. 개조식 묶음에서는 유니코드 로마 숫자 장 줄을 표지로 보지 않고, 「o」 뒤에 공백이 오면 ○처럼 기호 머리로 보며, 제목이 하나도 없는 문서는 맨 바깥 단독 항목도 제목으로 올린다([docs/mission/head10.md](docs/mission/head10.md)). 그런 문서에서는 제목처럼 읽히는 「1.」 줄이 첫머리 요약 문장 기호 줄(◇ 등)의 항목도 닫는다. 또 문서의 다른 제목 유무와 관계없이 올라간 항목 아래 하나뿐인 「o」·「ㅇ」 줄은 묶음 조건을 채우면 제목이 된다([docs/mission/head11.md](docs/mission/head11.md)). hwp 5.0 문단·제목 글은 docparse처럼 공백 묶음을 빈칸 하나로 접고, 낱자를 띄운 말을 붙이며, 가로줄 글자만 있는 장식 줄을 내지 않는다([docs/mission/text10.md](docs/mission/text10.md)). 표 칸 글도 낱자를 띄운 말을 붙이고, 표 격자는 장식 줄을 문단으로 남기며, 묶음 승격으로 올린 제목은 줄 머리 표지 글자를 `list_marker`로 남긴다([docs/mission/form11.md](docs/mission/form11.md)). 호환 계층 청크도 docparse처럼 그 제목으로 나눈 절마다 끊고, 80자 미만 절만 이웃 절에 붙이며, 양식 머리말로 표시한 요소(`in_metadata`)를 넣지 않는다([docs/mission/chunk10.md](docs/mission/chunk10.md)). 상한을 넘는 절은 제목처럼 읽히는 「1.」·「가.」 번호 줄마다 하위 절로 나누고, 80자 미만 하위 절만 이웃 하위 절에 붙인다. 이 규칙은 6차 대조 입찰 공고의 docparse 청크 경계에서 추론했다([docs/mission/chunk11.md](docs/mission/chunk11.md)). H1 545건(암호 문서 2건 제외)의 호환 계층 청크 가운데 절 경로가 채워진 청크는 7,981 / 9,891(80.69%)다. 환경 변수 `DOCPARSE_ENGINE_HEADINGS=1`을 주면 docparse 제목은 그대로 두고 엔진이 제목으로 본 줄을 주변 docparse 제목에 단계를 맞춰 더한다. 40자를 넘는 줄은 문장 끝이 없고 빼면 내용이 앞 형제 제목 아래로 넘어갈 때만 더한다. 켬에서는 제목이 5,846개에서 6,786개로 늘고, 절 경로가 채워진 청크가 8,793 / 10,155(86.59%)가 된다. 더한 제목의 단계가 바로 뒤 docparse 제목보다 깊어 범위가 비는 경우는 0건이다. 단계 맞춤으로 더한 제목을 50개씩 두 번 뽑아 읽었을 때 틀린 제목은 2개와 3개였다([docs/mission/headopt8.md](docs/mission/headopt8.md)). 이 변수를 주지 않은 출력은 약한 제목 규칙을 넣은 뒤(ee367f3)까지 변수를 더하기 전 커밋(3eac41b)과 545건 모두 같았다(문서·청크·표 격자 출력 repr의 SHA-256으로 비교). 0·1 밖의 값을 주면 경고를 남기고 주지 않은 것과 같이 동작한다. 그 뒤 표 칸 줄마다 빈칸·U+00A0·U+3000 묶음을 빈칸 하나로 접고 앞뒤 빈칸을 걷게 해(docparse가 칸 줄을 다듬는 규칙, 회사 3차 대조), 끔·켬 모두 202건에서 칸 글과 그 글에서 나온 문단 글·제목 글·절 경로·청크 경계가 바뀌었다. 바뀐 값은 빈칸만 다르고, 공백을 걷어 비교하면 문서와 표 격자 출력이 545건 모두 같다. 호환 계층은 `importlib.metadata.version("docparse")`와 rea 서식의 `docparse_version`으로 docparse와 같은 `0.4.0`을 내고, docengine 판은 `docparse.engine_version()`으로 얻는다. `read_table_grid`는 `HwpExtractor(visible_tables=False).extract_with_layout`을 거쳐 표 격자를 만들고, 표 서식의 빈 `style`에 경고를 남기지 않는다([docs/mission/table10.md](docs/mission/table10.md)). `read_hwp_view`는 파일을 한 번 읽어 같은 추출기 메서드로 표 격자를 만들고, rea 서식은 쪽마다 docparse 모양 글 층(`<svg class="text-layer"`)을 담는다([docs/mission/view11.md](docs/mission/view11.md)). `render_text`와 plain 청크는 docparse처럼 개조식 항목을 깊이마다 빈칸 둘씩 들여쓰고 이어지는 줄은 둘 더 들여쓰며, hwp 5.0 본문 개조식 줄의 `list_level`은 원문 줄 앞 공백으로 중첩한다. 개조식 제목 아래에 있는 줄이라도 제목 깊이는 더하지 않고 `list_level` − 1 단계만 들여쓴다. 회사 8차 대조에서 docparse가 양식 처리를 거친 요소로 낸 `render_text`와 맞대어 확인한 규칙이다([docs/mission/indent12.md](docs/mission/indent12.md), [docs/compat/mapping.md](docs/compat/mapping.md) 「개조식 들여쓰기」). hwp 5.0 본문의 1×1 상자는 docparse처럼 개조식 표지로 시작하는 줄마다 문단으로 나누고(번호 줄에도 표지를 달고, 표지 없는 줄은 앞 항목의 이어지는 줄로 둔다), `render_text`와 plain 청크의 표 행은 칸 앞뒤 공백을 빈칸 하나로 남긴다([docs/mission/bid13.md](docs/mission/bid13.md)).

변환 서버는 결과 보관·진행 중 요청을 공유하는 키에 비밀번호와 파일 이름을 넣어, 틀린 비밀번호나 다른 파일 이름의 요청이 남의 결과를 받지 않는다. 진행 중 변환을 기다리던 요청은 변환을 맡은 요청이 정본을 만든 뒤 그 요청의 출력(outputs) 단계에서 실패하면 그 오류를 받지 않고 스스로 다시 변환한다. 그때만 같은 문서를 한 번 더 변환한다. 서명 비밀값을 주면 본문을 보내는 `POST /v1/convert`·`/v1/jobs`·`/v1/render`·`/v1/locate`에서 HMAC 서명이 맞지 않는 요청을 거절하고(작업 조회·결과·삭제인 `GET`·`DELETE /v1/jobs/{job_id}*`에는 서명을 요구하지 않으며 128비트 난수 `job_id` 자체가 보관 기간 접근 권한이다), 요청 크기 상한은 길이를 알리지 않은 본문에도 적용된다. 긴 문서를 비동기로 처리하는 `/v1/jobs`는 업로드 본문과 결과를 정해진 보관 시간·총량 상한 안에서 서버 프로세스 메모리에만 두며(서버·작업 계층은 디스크에 쓰지 않으나 LibreOffice 백엔드 형식은 `/v1/convert`와 같이 `TMPDIR`을 잠깐 썼다 지운다; 재시작 시 사라져 모르는 id는 404), 작업자 풀에서는 대화형 `/v1/convert`·`/v1/render`를 작업보다 먼저 배정한다. 운영 지표(`/metrics`)와 `X-Request-Id` 구조화 로그(원본·파일 이름·암호·서명 미기록, `job_id`는 기록됨)의 규격은 [docs/api/README.md](docs/api/README.md)와 [docs/spec/openapi.yaml](docs/spec/openapi.yaml)에 있다.

서버 안정성은 공개 말뭉치 37건을 실제 HTTP로 보내는 측정 도구 `tools/stress`로 잰다. 열여섯 번째 묶음을 합친 커밋 220bec7에서 동시 1·4·8·16(기본·확장 설정 각 10분), 2시간 연속 처리, 깨진·악성 입력 54건을 다시 잰 결과는 다음과 같다(2026-12-12~13, 같은 개발 기계, 출발 커밋 76b8d0d 값과 나란히 [docs/mission/together16.md](docs/mission/together16.md) 「안정성 재측정」). 서버가 죽거나 503이 아닌 오류를 낸 요청은 0건이고, 요청이 끝나고 30초 뒤 좀비·`soffice`·LibreOffice 컨테이너는 0개, 서버를 끈 뒤 남은 프로세스도 0개다. 서버 본체 메모리는 최대 92~509MiB(76b8d0d 273~1,707MiB), 확장 설정 동시 16의 서버와 자손 합은 최대 2,089MiB(76b8d0d 4,735MiB)이고, 2시간 연속 처리(9,959건)가 끝나고 30초 뒤 서버 메모리는 163MiB(76b8d0d 742MiB)다. 악성 입력 54건은 모두 서버를 살려 둔 채 끝나고, 76b8d0d에서 통과하던 압축 폭탄·잘린 docx·20만 멤버 docx·12만 쪽 PDF·순환 PDF 등 11건이 0.63초 안에 422로 거절된다. 220bec7에서는 작업자 풀의 할당자 설정 때문에 OCR이 도는 큰 hwp가 16~19% 느렸고, 작업자 설정을 서버 본체와 나눈 뒤(pool16 수정) 출발 커밋과 번갈아 세 번씩 잰 확장 설정 동시 4·8의 처리량은 11~12% 늘고 p95는 같거나 줄었으며, 큰 hwp 두 건의 처리 시간도 3~4% 줄었다(같은 기록 「큰 문서 지연」·「고친 커밋 재확인」).

## 라이선스

MIT. 의존 라이브러리는 배포물에 넣지 않고 설치할 때 따로 받는다. 설치된 패키지 메타데이터에서 확인한 의존 라이브러리의 라이선스와, 확인하지 못한 것(OCR·VLM 모델 가중치 등)은 [THIRD_PARTY.md](THIRD_PARTY.md)에 있다. 고지문은 [NOTICE](NOTICE)에 있다.
