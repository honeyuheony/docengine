# 시범 운영 안내: docparse 0.4.0 자리에 docengine을 넣고 되돌리기

이 문서는 docparse 0.4.0과 rea-hwp로 hwp 문서를 읽는 서비스가 코드를 고치지 않고 docengine으로 넘어가 시범 운영을 하는 순서를 적는다. 들여오기, 바뀌는 것과 그대로인 것, 원래 버전으로 되돌리기, 시범 기간에 볼 점검표, 알려진 한계를 차례로 다룬다. 서비스 코드와 배포 스크립트의 이름은 서비스마다 다르므로 여기서는 「서비스」와 「서비스의 설치 묶음」으로 부른다.

docengine은 문서를 읽어 쪽 보기와 LLM·검색용 파싱 출력을 내는 파이썬 엔진이다. 같은 배포물 안에 `docparse`라는 이름으로 import되는 호환 계층(`src/docparse/`)이 들어 있다. 호환 계층은 docparse 0.4.0의 공개 이름(함수·클래스·상수 30개와 로거 1개)을 같은 import 경로와 시그니처(매개변수와 반환 형)로 제공하고, 안에서는 docengine 엔진으로 문서를 읽는다. 그래서 서비스는 의존 패키지만 바꾸면 된다. 이름마다의 대응과 근거는 [docs/compat/mapping.md](compat/mapping.md)에 있고, 이 문서는 그 가운데 운영에 필요한 것만 옮긴다.

이 문서의 명령과 값은 커밋 f606b80의 코드에서 확인했다. 다만 19차에서 rea-hwp 코드를 docengine 안으로 옮겨 rea-hwp 배포물을 따로 설치하지 않게 되었으므로, 의존 패키지·묶음 구성·설치·버전 확인·되돌리기에서 rea-hwp를 다루는 줄은 그 변경에 맞춰 고쳤다([docs/mission/hwpcore19.md](mission/hwpcore19.md)). 고친 명령의 `<판>`은 설치하는 docengine 판이다. 명령을 깨끗한 컨테이너에서 따라 한 결과는 [docs/mission/pilotdoc14.md](mission/pilotdoc14.md)에 있다. 2.5절의 엔진 프로세스 동작은 엔진 프로세스를 띄우는 방식을 바꾼 뒤의 코드(dd48bee)에서, 메모리 값과 5.2절의 처리 시간은 같은 방식의 앞선 코드(f8249e4)에서 다시 확인했고, 그 결과는 [docs/mission/daemon14.md](mission/daemon14.md)에 있다.

## 1. 한눈에 보기

| 항목 | 지금 | 시범 운영 |
|---|---|---|
| `import docparse`가 가리키는 패키지 | docparse 0.4.0 배포물 | docengine 0.0.2 배포물 안의 호환 계층 |
| hwp 조판 라이브러리 | rea-hwp 0.2.13 | docengine 배포물 안의 hwp 읽기·조판 코드(rea-hwp 0.2.22에서 옮김, 따로 설치하지 않음) |
| 새로 들여올 의존 패키지 | 없음 | 없음. docengine wheel(파이썬 배포 파일)은 필수 의존 패키지가 없고, `hwp` 설치 묶음의 의존 패키지(`cryptography>=50.0`, `olefile>=0.47`)는 rea-hwp 0.2.13의 필수 의존 패키지와 같다 |
| 서비스 코드 | 그대로 | 그대로 |
| 대상 환경 | | CPython 3.12, 리눅스 x86_64, glibc 2.28 이상 |

근거는 다음과 같다. docengine wheel의 메타데이터에는 필수 의존 줄(`Requires-Dist`에 조건이 없는 줄)이 없고, olefile·cryptography는 선택 설치 묶음 `hwp`에 걸려 있다(cryptography는 `server`에도 걸려 있다). wheel 안의 최상위 패키지는 `docengine`과 `docparse` 둘이다(`pyproject.toml`의 `[tool.uv.build-backend] module-name`). rea-hwp 두 버전의 의존 패키지는 공개 저장소 github.com/honeyuheony/rea-hwp의 `pyproject.toml`(0.2.13은 커밋 ac6afc7, 0.2.22는 b81523f)에서 비교했다.

## 2. 들여오기

### 2.1 묶음 만들기

인터넷이 되는 기계에 docengine 저장소를 내려받은 뒤 그 작업 폴더(checkout)에서 묶음 폴더를 만든다. 이 명령을 실행하려면 Python 3.12와 [uv](https://docs.astral.sh/uv/)가 설치되어 있어야 한다.

```bash
git clone https://github.com/honeyuheony/docengine
cd docengine
uv sync --all-extras --python 3.12
uv run python tools/build_offline_bundle.py --out docengine-bundle
```

`tools/build_offline_bundle.py`는 기본으로 hwp에 필요한 wheel만 넣는다. 묶음에는 다음이 들어간다.

| 파일 | 내용 |
|---|---|
| `wheelhouse/` | wheel 5개: docengine, cryptography, cffi, pycparser, olefile. rea-hwp wheel은 없다(hwp 읽기·조판 코드가 docengine wheel 안에 있다) |
| `requirements.txt` | 모든 wheel을 버전과 SHA-256으로 고정한 설치 목록 |
| `SHA256SUMS.txt` | 묶음 안 모든 파일의 해시 |
| `bundle.json` | 만든 커밋, `uv.lock`의 해시, wheel마다의 버전·해시·바이트 수·출처 |
| `INSTALL.md` | 설치 기계에서 할 일 |
| `compat_digest.py` | 출력 비교용 스크립트(2.4절) |
| `ocr-models/` | `--ocr-models`를 줄 때만: OCR 모델 두 파일(2.6절) |

그림·이미지 속 글을 OCR로 읽어야 하면 `--ocr-models`를 더한다. 이 옵션은 OCR 모델 두 파일(PP-OCRv5 ONNX)을 `docengine fetch-ocr-models`와 같은 코드로 받아 해시를 대조한 뒤 `ocr-models/`에 넣고, OCR을 돌리는 `image` extras(numpy·onnxruntime·pillow)를 함께 넣는다. 모델 파일은 `SHA256SUMS.txt`와 `bundle.json`의 `ocr_models`에 들어간다. 옵션을 주지 않으면 묶음은 위 표와 같다.

docengine wheel은 `--ref`로 준 커밋(기본 HEAD)을 `git archive`로 풀어 빌드하므로 커밋하지 않은 변경은 섞이지 않는다. 설치할 기계의 glibc가 2.28보다 낮으면 `--glibc 2.17`처럼 준다. 종료 코드는 0이 성공, 1이 받기·빌드·해시 대조 실패, 2가 잘못된 입력(모르는 선택 설치 묶음 이름, 비어 있지 않은 출력 폴더 등)이다.

같은 기계에서 비교 기준을 함께 낸다. 시범 운영에 쓸 hwp 문서 몇 건(표가 많은 문서, 그림이 든 문서, 글상자가 많은 문서처럼 성격이 다른 것)을 골라 개발 환경의 출력 해시를 저장하고, 해시 파일과 문서를 묶음 폴더에 넣어 함께 옮기게 한다. 아래 명령은 문서 두 건을 작업 폴더에 둔 모양이다.

```bash
uv run python tools/compat_digest.py 표본1.hwp 표본2.hwp > dev-digest.txt
cp dev-digest.txt 표본1.hwp 표본2.hwp docengine-bundle/
```

`compat_digest.py`는 파일 이름만 출력하고 폴더는 적지 않으므로, 문서를 다른 폴더로 옮겨도 비교에 영향이 없다. 묶음 폴더에 더한 이 세 파일은 `SHA256SUMS.txt`에 들어 있지 않아 2.2절의 해시 확인 대상이 아니다.

### 2.2 옮기기와 해시 확인

묶음 폴더(2.1절에서 넣은 `dev-digest.txt`와 표본 문서 포함)를 통째로 설치할 기계에 옮기고, 그 기계에서 파일이 온전한지 확인한다.

```bash
cd docengine-bundle
sha256sum -c SHA256SUMS.txt
```

모든 줄이 `OK`여야 한다. 하나라도 `FAILED`이면 옮기는 중에 파일이 바뀐 것이므로 묶음을 다시 옮긴다.

### 2.3 설치

설치에는 두 방법이 있다.

**가. 묶음 그대로 새 가상환경에 설치(출력 확인용).** 서비스에 넣기 전에 같은 기계에서 호환 계층이 개발 환경과 같은 출력을 내는지 보는 데 쓴다.

```bash
python3.12 -m venv .venv
.venv/bin/pip install --no-index --find-links wheelhouse --require-hashes -r requirements.txt
```

`--no-index`는 패키지 색인에 접속하지 않게 하고, `--require-hashes`는 `requirements.txt`의 SHA-256과 다른 wheel을 거절하게 한다.

**나. 서비스의 설치 묶음에 넣기.** 서비스가 자기 설치 묶음(wheel 폴더와 의존 목록)으로 배포한다면, 그 묶음에서 docparse wheel과 의존 목록 줄을 docengine으로 바꾸고 rea-hwp wheel과 그 의존 목록 줄은 뺀다.

| 빼는 것 | 넣는 것 |
|---|---|
| `docparse-0.4.0-…whl` | `wheelhouse/docengine-0.0.2-py3-none-any.whl` |
| `rea_hwp-0.2.13-…whl` | 없음(hwp 읽기·조판 코드가 docengine wheel 안에 있다) |
| 의존 목록의 `docparse==0.4.0` | `docengine==0.0.2` |
| 의존 목록의 `rea-hwp==0.2.13` | 없음. rea-hwp가 끌어오던 `cryptography`·`olefile`은 의존 목록에 남기거나 `docengine[hwp]`로 적는다 |

해시를 고정해 설치한다면 wheel의 SHA-256은 묶음의 `requirements.txt`와 `bundle.json`에 있는 값을 쓴다. 의존 목록에 `docengine[hwp]`처럼 선택 설치 묶음을 적어도 되고, `cryptography`·`olefile`을 따로 적으면 `docengine`만 적어도 된다.

이미 docparse가 설치된 환경을 바꿀 때는 **docparse를 먼저 지우고** docengine을 설치한다. 아래 `pip`는 서비스 환경의 것이다.

```bash
pip uninstall -y docparse
pip install --no-index --find-links <wheel 폴더> "docengine[hwp]==<판>"
```

두 배포물이 같은 `docparse` 폴더에 파일을 둔다. docparse를 지우지 않고 docengine을 설치하면 pip는 경고 없이 겹치는 파일을 덮어쓰고, docparse에만 있던 모듈 파일은 그 폴더에 남아 두 배포물의 파일이 섞인다. 그 상태에서 나중에 docengine을 지우면 docengine이 덮어쓴 파일까지 지워져 docparse도 쓸 수 없게 된다. 이 동작은 가짜 docparse wheel로 확인했다(docs/mission/pilotdoc14.md 「설치 순서」). 서비스가 컨테이너 이미지를 처음부터 다시 만든다면 이 문제는 생기지 않는다.

### 2.4 출력 확인

2.3절 「가」에서 설치한 환경에서, 묶음 폴더로 함께 옮긴 문서로 해시를 내고 개발 환경 값(`dev-digest.txt`)과 비교한다. 명령은 묶음 폴더(`docengine-bundle`) 안에서 실행한다.

```bash
.venv/bin/python compat_digest.py 표본1.hwp 표본2.hwp > offline-digest.txt
diff dev-digest.txt offline-digest.txt && echo 같음
```

`compat_digest.py`는 문서마다 `docparse.build_document`·`read_table_grid`·`chunk_document` 출력을 `repr`로 바꾼 문자열의 SHA-256과 바이트 수를 한 줄씩 내고, 첫 줄에 docengine 판과 그 안에 든 hwp 엔진 판(rea-hwp 0.2.22)을 적는다. 문서 글은 출력하지 않는다. 세 값이 모두 같으면 설치한 호환 계층이 개발 환경과 같은 출력을 낸다는 뜻이다. 그림 속 글을 읽는 OCR 모델 폴더(`DOCENGINE_OCR_MODEL_DIR`)를 준 환경에서는 그림이 든 문서의 출력이 기준과 달라질 수 있다. 비교 기준 해시를 이 변수 없이 냈기 때문이다.

### 2.5 서비스를 띄우기 전 확인

| 확인 | 방법 | 기대 |
|---|---|---|
| 버전 | `.venv/bin/python -c "import docparse, importlib.metadata as m; from docengine.engines.hwp.binary import HWP_CORE_VERSION; print(m.version('docparse'), docparse.engine_version(), HWP_CORE_VERSION)"` | `0.4.0 <판> 0.2.22` |
| import 전에 버전을 묻는 코드 | 서비스가 `importlib.metadata.version("docparse")`를 `import docparse`보다 먼저 부르는지 본다 | 호환 계층은 `import docparse` 때 메타데이터를 등록하므로, 그 전에는 `PackageNotFoundError`가 난다. `pip show docparse`에도 나오지 않는다 |
| 엔진 프로세스 | 서비스가 문서를 읽는 방식(daemon 작업자 풀, 스크립트)과 동시에 처리하는 문서 수 | 아래 설명 |
| 엔진 제목 선택지 | 배포 설정에 `DOCPARSE_ENGINE_HEADINGS`가 없는지 | 시범 초기에는 두지 않는다(3.3절) |

표의 버전 명령은 2.3절 「가」의 묶음 폴더에서 실행하는 모양이다. 서비스 환경에서 확인할 때는 `.venv/bin/python` 자리에 서비스의 파이썬을 쓴다.

호환 계층은 문서마다 엔진을 별도의 자식 프로세스(엔진 프로세스)에서 돌린다(`src/docengine/engines/worker.py`). 리눅스와 macOS에서는 엔진 프로세스를 `subprocess`로 띄운 새 파이썬 인터프리터에서 돌리고, 서비스 프로세스의 `sys.path`·`sys.argv`·작업 폴더만 넘긴다. 리눅스에서는 한 서비스 프로세스가 같은 환경에서 엔진 프로세스를 두 번째로 띄울 때부터, 그 인터프리터를 문서마다 새로 띄우지 않고 `docengine.engines`만 import한 템플릿 프로세스를 하나 띄워 두고 문서마다 거기서 엔진 프로세스를 fork한다. 템플릿은 문서를 받지 않고 엔진 프로세스는 문서 하나를 끝내면 끝나므로, 문서마다 새 프로세스와 새 주소 공간 상한이 걸리는 것은 같다(엔진 프로세스를 띄우는 시간은 약 0.2초에서 0.01초 아래로 준다). 환경 변수 `DOCENGINE_CHILD_TEMPLATE=0`이면 템플릿을 쓰지 않는다. 그래서 서비스의 처리 방식에 따라 다음과 같이 동작한다.

| 서비스의 처리 방식 | 동작 |
|---|---|
| 문서 변환을 `multiprocessing`의 daemon 작업자(`multiprocessing.Pool`의 작업자나 `daemon=True`로 띄운 프로세스) 안에서 돌린다 | 그 안에서 `build_document`를 불러도 된다. 상한을 넘으면 `LIMIT_EXCEEDED`, 엔진 프로세스가 죽으면 `ENGINE_CRASH`가 담긴 `DocumentParseError`로 그 문서만 실패한다 |
| 주 모듈 맨 위에서 바로 `build_document`를 부르는 스크립트, 표준 입력으로 넘긴 스크립트(`python - <<EOF`) | 엔진 프로세스가 주 모듈을 다시 읽지 않으므로 그대로 돈다 |
| 스크립트에 정의한 함수·클래스나 그 객체를 엔진에 넘긴다(docengine 파이썬 API `CappedCall`의 작업 함수, 직접 만든 엔진) | 엔진 프로세스가 입력을 풀다 그것을 찾을 때 주 모듈을 다시 읽는다. 다른 모듈의 함수·클래스와 내장 메서드(`bytes.fromhex` 등)만 넘기면 다시 읽지 않는다. 엔진을 부르는 코드를 `if __name__ == "__main__":` 아래에 두고 파일로 저장한 스크립트로 실행해야 한다. 보호가 없으면 엔진 프로세스가 시작하지 못하고 곧바로 「엔진 프로세스가 시작하지 못하고」로 시작하는 `ENGINE_CRASH`가 난다. `build_document`만 부르는 서비스에는 해당하지 않는다 |
| 서비스 프로세스가 죽는다(작업자 풀이 작업자를 끝내는 경우 포함) | 엔진 프로세스와 템플릿 프로세스도 스스로 끝나며 고아 프로세스로 남지 않는다 |

근거 시험은 `tests/acceptance/test_req_eng_006_daemon_caller.py`와 `tests/acceptance/test_req_eng_006_process_crash.py`다. Windows에서는 `subprocess`로 파이프를 물려줄 수단(`pass_fds`)이 없어 `multiprocessing`의 spawn으로 엔진 프로세스를 띄운다. 그래서 Windows에서는 주 모듈을 늘 다시 읽고 daemon 작업자 안에서 부를 수 없다. 시범 대상 환경은 리눅스다.

엔진 프로세스에는 주소 공간 상한이 걸린다. hwp 5.0은 6,144MiB, docx는 3,584MiB, 그림은 3,072MiB, 그 밖의 형식은 2,048MiB이고, 환경 변수 `DOCENGINE_MEMORY_LIMIT_MIB`(MiB 단위 양의 정수)를 주면 모든 형식에 그 값을 쓴다(`src/docengine/engines/limits.py`). 처리 시간 상한은 hwp 5.0이 240초다. 상한을 넘으면 그 문서만 `DocumentParseError`(`LIMIT_EXCEEDED`)로 끝나고 서비스 프로세스는 그대로다.

상한은 엔진 프로세스 하나에 걸린다. 서비스가 문서를 동시에 N건 처리하면 엔진 프로세스도 N개 뜨므로, hwp만 받아도 상한의 합은 N × 6,144MiB다. 이 합이 기계 메모리를 넘어도 곧바로 문제가 되지는 않는다. 상한은 프로세스가 예약한 주소 공간(VmPeak로 보는 값)에 걸리고, 실제로 차지하는 메모리(최대 RSS, VmHWM으로 보는 값)는 대개 그보다 훨씬 작다. 컨테이너 메모리 상한(cgroup)이 세는 것은 실제 메모리다. 개발 기계(리눅스 x86_64, Python 3.12, rea-hwp 0.2.22)에서 H1 말뭉치(공개 hwp 548건)의 크기 분위별 문서와 가장 큰 문서를 문서마다 새 프로세스로 읽어 측정한 값은 다음과 같다. 엔진 프로세스의 두 열은 docengine 파이썬 API `docengine.engines.run`에 출력 생성 함수(`finish`)를 주어 엔진 프로세스 안에서 `/proc/self/status`의 VmHWM(최대 RSS)과 VmPeak(주소 공간 최댓값)를 읽은 값이다. 서비스 쪽 열은 `build_document` 한 번 뒤 그 프로세스의 최대 RSS다. 서비스 쪽은 엔진 프로세스가 돌려준 정본으로 요소를 만들므로 문서가 크면 함께 커진다.

| 문서 | 크기 | 엔진 프로세스 최대 RSS | 엔진 프로세스 주소 공간 최댓값 | 서비스 쪽 최대 RSS |
|---|---|---|---|---|
| 크기 하위 10% | 9,216바이트 | 65MiB | 214MiB | 측정하지 않음 |
| 크기 중앙값 | 34,816바이트 | 67MiB | 214MiB | 측정하지 않음 |
| 크기 상위 10% | 1,023,488바이트 | 231MiB | 436MiB | 측정하지 않음 |
| 크기 상위 1% | 10,418,688바이트 | 253MiB | 416MiB | 98MiB |
| 가장 큰 파일 | 16,711,680바이트 | 325MiB | 529MiB | 194MiB |
| 16,384쪽 시험 파일 | 10,602,496바이트 | 3,247MiB | 3,744MiB | 1,421MiB |

엔진 프로세스는 시작만으로 주소 공간 약 150MiB를 잡는다. 그 가운데 72MiB는 서비스 프로세스가 죽었는지 지켜보는 스레드의 몫(스택과 malloc 영역 예약)이고, 이 몫은 상한에 자동으로 더해지므로 문서 처리에 쓸 수 있는 몫을 줄이지 않는다. 실제 메모리는 거의 쓰지 않는다(작은 문서의 최대 RSS는 이 몫이 없던 버전과 1MiB 안에서 같다). 측정 방법과 문서 이름은 docs/mission/daemon14.md 「자식 메모리」에 있다.

`DOCENGINE_MEMORY_LIMIT_MIB`와 컨테이너 메모리는 다음 순서로 정한다.

1. 서비스가 받는 가장 큰 정상 문서 몇 건으로 엔진 프로세스의 최대 RSS(R)와 서비스 쪽 최대 RSS(S)를 측정한다. 아래 스크립트를 문서마다 새 프로세스로 돌린다. 프로세스마다 엔진 프로세스를 한 번만 띄우므로 템플릿을 거치지 않고, `build_document`가 돌아올 때 엔진 프로세스는 이미 끝나 거둬졌으므로 `RUSAGE_CHILDREN`의 값이 그 엔진 프로세스의 최대 RSS다. 위 표의 문서를 따로 띄운 두 실행에서 이 값과 엔진 프로세스 안에서 읽은 VmHWM을 비교하면, 다섯 건은 2MiB 이하로 같았고 16,384쪽 시험 파일은 이 값이 29MiB 작았다. 큰 문서일수록 R에 여유를 둔다.
2. 컨테이너 메모리는 「N × R + S + 서비스가 문서 없이 쓰는 메모리」보다 넉넉히 잡는다. 서비스 쪽 메모리도 동시 처리 수만큼 겹칠 수 있다.
3. `DOCENGINE_MEMORY_LIMIT_MIB`는 처음에는 주지 않는다(hwp 6,144MiB). 상한은 망가졌거나 일부러 부풀린 문서가 메모리를 끝없이 쓰지 못하게 막는 장치다. 그런 문서가 N건 겹치면 실제 메모리도 N × 상한까지 갈 수 있으므로, 그 최악의 경우까지 컨테이너 안에 두려면 상한을 「(컨테이너 메모리 − 서비스 쪽 메모리) ÷ N」 이하로 낮춘다. 다만 1.5 × R + 256MiB보다 낮추면 정상 문서도 `LIMIT_EXCEEDED`로 실패할 수 있다. 위 표에서 주소 공간 최댓값은 최대 RSS보다 147~497MiB 컸고, 1.5 × R + 256MiB를 넘은 문서는 없었다(가장 작은 여유 139MiB). 예를 들어 위 표의 「가장 큰 파일」까지 받는 서비스는 744MiB 아래로 낮추지 않는다. 16,384쪽 시험 파일 같은 문서까지 받으려면 기본값(6,144MiB)을 둔다.

```python
# engine_rss.py: python engine_rss.py 문서.hwp
import resource
import sys

import docparse

if __name__ == "__main__":
    docparse.build_document(sys.argv[1])
    print("엔진 프로세스", resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // 1024, "MiB")
    print("서비스 쪽", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024, "MiB")
```

컨테이너 메모리 상한에 엔진 상한보다 먼저 닿으면 운영체제가 프로세스를 끝낸다. 엔진 프로세스가 끝나면 그 문서는 `ENGINE_CRASH`로 실패할 것으로 보지만, 운영체제가 서비스 프로세스를 고르는 경우를 포함해 실제로 어떤 일이 나는지는 확인하지 못했다.

### 2.6 OCR 모델(선택)

그림·이미지 속 글을 읽으려면 OCR 모델 두 파일과 `image` extras가 있어야 한다. 엔진은 실행 중에 모델을 받지 않고, 환경 변수 `DOCENGINE_OCR_MODEL_DIR`가 가리키는 폴더에서만 읽는다. 들여오는 방법은 둘이다.

- 인터넷이 되는 기계에서 설치했다면 설치한 docengine의 명령으로 받는다: `docengine fetch-ocr-models <폴더>`. 고정한 URL에서 받아 고정한 SHA-256과 대조하고, 해시가 다르거나 받는 중 연결이 끊기거나 폴더를 만들거나 쓰지 못하면 받다 만 파일을 남기지 않고 종료 코드 1로 끝난다. 해시가 이미 맞는 파일은 다시 받지 않는다.
- 인터넷이 막힌 기계에는 2.1절에서 `--ocr-models`를 준 묶음을 옮긴다. 모델은 묶음의 `ocr-models/`에 있고 2.2절의 `sha256sum -c SHA256SUMS.txt`가 모델 해시도 대조한다.

어느 쪽이든 서비스 환경에 그 폴더의 절대 경로를 준다. 아래는 묶음 폴더 안에서 실행할 때의 모양이다.

```bash
export DOCENGINE_OCR_MODEL_DIR="$(pwd)/ocr-models"
```

2.4절의 비교 기준 해시는 이 변수 없이 냈으므로, 변수를 준 환경에서는 그림이 든 문서의 출력이 기준과 달라질 수 있다. 2.4절의 비교는 변수 없이 한다.

## 3. 바꾸는 것과 바꾸지 않는 것

### 3.1 호환 계층이 내는 공개 이름

호환 계층은 docparse 0.4.0의 공개 이름을 같은 모듈 경로에 둔다. 회사 기계의 docparse 0.4.0에서 뽑은 시그니처 자료와 대조하면 30개 모두 종류·매개변수·기본값·반환 형·데이터 클래스 필드·`frozen` 여부(만든 뒤 필드를 바꿀 수 없게 했는지)·예외의 상위 클래스와 `code`가 같다(`tools/check_compat.py signatures`, mapping.md 「시그니처 대조 결과」).

| 모듈 | 이름 | 상태 |
|---|---|---|
| `docparse` | `OUTPUT_VERSION`, `TableGrid`, `UnknownFormatError`, `build_document`, `chunk_document`, `read_hwp_view`, `read_table_grid`, `write_okf` | 동작 |
| `docparse` | `extractor_for` | 부분 동작: hwp만 추출기를 돌려주고, 추출기 메서드는 표 격자를 읽는 경로 말고는 미완성이다 |
| `docparse.document` | `Cell`, `Element`, `ElementKind`, `OkfDocument`, `Table` | 동작 |
| `docparse.outline` | `split_note_line`, `release_orphan_cell_pictures`, `recompute_section_paths` | 동작 |
| `docparse.layout` | `CellLook`, `TableLook`, `cell_look_for` | 동작 |
| `docparse.render` | `render_text` | 동작 |
| `docparse.render_rea` | `build_rea_layout`, `render_rea_page_html` | 동작(hwp 5.0만) |
| `docparse.errors` | `DocumentParseError`, `VersionMismatchError` | `DocumentParseError`는 동작. `VersionMismatchError`는 부분 동작이며 저장한 서식 보기의 `format`이 다를 때만 낸다(3.4절) |
| `docparse.extractors.select` | `FormatNotInstalledError`, `UnknownFormatError`, `source_kind_of` | 동작 |
| `docparse.eval.hwp_source` | `read_grade_signals`, `read_table_shapes` | 동작. 일부 필드는 빈 값이다(6절) |
| 로거 | `docparse.extractors.hwp.extract` | 호환 계층의 경고를 남긴다(5.1절) |

「미완성」인 호출은 이름과 시그니처는 있지만, 부르면 로거 `docparse.extractors.hwp.extract`에 WARNING을 남긴 뒤 `docparse._gap.CompatGapError`(`NotImplementedError`의 하위 클래스)를 낸다.

### 3.2 같은 것

- 버전 문자열: `importlib.metadata.version("docparse")`와 서식 보기의 `docparse_version`은 `0.4.0`이다(`src/docparse/_distribution.py`). `OUTPUT_VERSION`은 `{"text": "0.3.4", "view": "0.3.5"}`로 docparse 0.4.0의 값과 같다(`src/docparse/meta.py`). 서비스가 버전 문자열을 기록하거나 버전으로 다시 처리할 문서를 고른다면, 시범 운영 중에 저장한 결과와 그 전 결과는 버전으로 구분되지 않는다(4.2절).
- 예외 클래스와 `code`: 깨진 hwp는 `DocumentParseError`(`code="parse_error"`), 모르는 확장자는 `UnknownFormatError`(`unsupported_format`), 암호 걸린 문서는 `EncryptedDocumentError`(`encrypted`)다. 필요한 선택 설치 묶음이 없는 형식(hwp 묶음만 설치했을 때의 `.pdf`와 그림 파일)은 `FormatNotInstalledError`(`unsupported_format`)다. 확장자가 `.pdf`·`.pptx`·`.xlsx`인데 내용이 어느 형식으로도 읽히지 않는 파일도 docparse에 선택 설치 묶음이 없을 때처럼 `FormatNotInstalledError`다(`src/docparse/extractors/select.py`의 `translate_parse_error`). 정상 `.pptx`·`.xlsx`는 예외 없이 읽힌다(3.3절 표의 「hwp 밖 형식」 줄).
- 표: 표 수와 칸 수, 병합 칸, 중첩 표를 따로 된 표 요소로 내는 것, 표 캡션을 표 앞 문단으로 내는 것은 공개 hwp 표본에서 docparse 출력과 같게 맞췄다(mapping.md 「2차 대조 4·5절의 차이별 처리」).
- 청크: `chunk_document(document, ceiling=1200, text_style="markdown"|"plain")`의 12개 필드와 절 경계, 80자 하한 규칙을 docparse 규칙에 맞췄다(mapping.md 「청크」).

### 3.3 다른 것

| 차이 | 내용 | 근거 |
|---|---|---|
| 쪽 번호 | 호환 계층은 모든 요소에 원본 쪽을 둔다. docparse는 한 쪽에 다 들어가지 않을 수 있는 표를 처음 만나면 그 표와 뒤 요소에 쪽을 두지 않는다. 그래서 청크의 `page_end` 최댓값이 docparse보다 크다. 대조에 쓴 9쪽짜리 입찰 공고 양식에서 호환 계층은 9쪽, docparse는 4쪽이었다. 이 차이는 맞추지 않았다 | mapping.md 「5차 대조 뒤 청크」 5번 |
| 쪽이 채워진 청크 | 위와 같은 까닭으로 호환 계층 청크는 거의 모두 쪽 범위가 있고, docparse 청크는 일부만 있다 | mapping.md 「2차 대조 4·5절의 차이별 처리」 5절 줄 |
| 엔진 제목 선택지 | 환경 변수 `DOCPARSE_ENGINE_HEADINGS=1`을 주면, 문단 스타일 없이 만든 문서에서 docengine 엔진이 글씨 크기로 제목으로 본 줄을 제목으로 더한다. 기본은 끔(변수 없음이나 `0`)이고 이때 docparse 0.4.0과 같은 규칙이다. 그 밖의 값은 끔으로 동작하고 경고를 남긴다. 켜면 청크의 절 경로가 채워지는 대신 출력이 docparse와 달라지므로, 끈 상태로 시범을 시작하고 검색 비교(5.4절)를 한 번 마친 뒤 따로 켜 보기를 권한다 | mapping.md 「엔진 제목 선택지(`DOCPARSE_ENGINE_HEADINGS`)」, `src/docparse/assemble.py`의 `engine_headings_from_env` |
| 글자 | 목차 줄의 채움 점(원본 글자가 아니라 탭의 그리기 모양)을 넣지 않는다. 사용자 정의 영역 글자를 옛한글·기호로 바꾼 글을 낸다 | mapping.md 「2차 대조 4·5절의 차이별 처리」 |
| 공백과 들여쓰기 | 표 칸 글과 문단 글의 공백 몇 군데, `render_text`·plain 청크의 개조식 줄 들여쓰기가 docparse와 다를 수 있다 | mapping.md 「문단 글 다듬기에서 확인할 것」, 「본문 상자 펴기와 표 행 칸 글에서 확인할 것(bid13)」 |
| 제목 수 | 공개 대조 표본 가운데 일부(문서마다 수 개~수십 개)가 docparse와 다르다 | mapping.md 「호출·표 서식·제목」 13번 |
| hwp 밖 형식 | hwp 묶음만 설치해도 `build_document`는 정상 `.hwpx`·`.docx`·`.pptx`·`.xlsx`를 docengine 엔진으로 읽고, 결과의 `source_kind`는 각각 `hwpx`·`docx`·`pptx`·`xlsx`다. 이 네 형식의 엔진은 외부 패키지가 필요 없어 늘 등록되기 때문이다. 대조에 쓴 환경의 docparse는 선택 설치 묶음이 없어 `.pdf`·`.pptx`·`.xlsx`를 파일을 열기 전에 `FormatNotInstalledError`로 멈췄으므로, 정상 `.pptx`·`.xlsx`에서 결과가 다르다. `.hwpx`·`.docx`는 docparse가 받지 않았을 수 있다. 엔진은 확장자보다 내용의 형식 서명(파일 앞부분의 형식 표지)을 따르므로, hwp 내용에 `.pptx` 확장자를 붙인 파일은 `source_kind`가 `hwp`인 결과가 된다. `source_kind_of`는 확장자만 보고 `.hwp`·`.pdf`·`.pptx`·`.xlsx`·그림 확장자를 통과시키고 `.hwpx`·`.docx`에만 `UnknownFormatError`를 낸다. 그래서 서비스가 hwp만 받으려면 `source_kind_of`의 반환값이 `"hwp"`인지 확인한다 | `src/docengine/engines/__init__.py`의 `_register_installed_engines`, `src/docparse/extractors/select.py`, mapping.md 「이름별 대응」의 `docparse.build_document` 줄, docs/mission/pilotdoc14.md 「형식별 예외」 |
| 오류 문구 | 예외 클래스와 `code`는 같지만 문구는 docparse와 다르다. `DocumentParseError`의 문구는 docengine 오류 코드(`CORRUPT`, `UNSUPPORTED_FORMAT`, `LIMIT_EXCEEDED`, `ENGINE_CRASH` 등)와 쌍점으로 시작한다. `UnknownFormatError`·`EncryptedDocumentError`는 오류 코드 없이 docengine의 설명 문장만 담는다. `FormatNotInstalledError`는 설명 문장만 담거나, 확장자가 `.pdf`·`.pptx`·`.xlsx`인 파일을 읽지 못했을 때는 「.pptx 파일을 읽지 못했습니다: 」처럼 확장자로 시작한다 | `src/docparse/extractors/select.py`의 `translate_parse_error`, `src/docengine/errors.py`의 `ParseError`, docs/mission/pilotdoc14.md 「형식별 예외」 |
| 경고 수 | 호환 계층은 미완성 호출과 빈 값으로 둔 필드를 같은 로거에 WARNING으로 남긴다. 서비스가 이 로거의 경고 수를 저장한다면 그 수가 docparse 때와 다를 수 있다 | mapping.md 「미완성 호출과 로그」, 「빈 값으로 둔 칸」 |
| 처리 방식 | 문서마다 자식 프로세스를 띄우고 메모리·시간 상한을 건다(2.5절). 처리 시간이 docparse와 다를 수 있다 | `src/docengine/engines/worker.py` |

### 3.4 저장한 서식 보기의 버전

`build_rea_layout`·`read_hwp_view`가 돌려주는 서식 보기 dict(「rea 서식」)는 `format`·`docparse_version`·`rea_hwp_version`·`pages` 키를 가진다. 서비스가 이 dict를 저장했다가 `render_rea_page_html`로 쪽 HTML을 만든다면 버전 호환은 다음과 같다.

| 키 | 호환 계층 값 | docparse 0.4.0이 만든 서식 |
|---|---|---|
| `format` | `2`(`REA_LAYOUT_FORMAT`) | `2` |
| `docparse_version` | `"0.4.0"` | `"0.4.0"` |
| `rea_hwp_version` | `"0.2.22"` | rea-hwp 0.2.13으로 만들었다면 `"0.2.13"` |

- 호환 계층 `render_rea_page_html`은 `format`이 정수 2가 아니면 `VersionMismatchError(found=그 값, minimum="2")`를 낸다. 1과 3은 물론 문자열 `"2"`도 거절한다. JSON으로 저장하고 읽으면 정수가 그대로 남지만, 서비스가 이 값을 문자열 열에 따로 저장했다가 dict를 다시 만든다면 거절된다. `format` 키가 없는 서식은 받아들인다. `docparse_version`과 `rea_hwp_version`은 비교하지 않는다(`src/docparse/render_rea.py`). 비교 방식은 근거가 추론이다(mapping.md 「rea 서식 형식 2」).
- 호환 계층은 저장된 서식의 쪽 SVG를 그대로 쓰고 문서를 다시 읽지 않는다. 저장된 글 층(`text_layer`)이 `<svg class="text-layer"`로 시작하면 그대로 넣는다. 그래서 docparse가 만든 서식도 시범 운영 중에 그대로 보인다(추론, 같은 절).
- 호환 계층이 만든 서식의 쪽 SVG는 docengine이 그린 것이라 docparse가 그린 쪽과 모양이 조금 다르다. 글 층은 docparse와 같은 모양(줄마다 `<text class="ln">`)으로 만들지만 값의 일부는 추론으로 정했다(mapping.md 「글 층」).

## 4. 되돌리기

### 4.1 순서

이 절의 `pip`·`python`은 서비스 환경의 것이다.

1. 서비스를 멈추거나 새 문서 처리를 막는다.
2. docengine을 지운다: `pip uninstall -y docengine`. 이 명령을 실행하면 `docparse` 폴더의 호환 계층 파일도 함께 지워진다(docengine 배포물의 설치 파일 목록인 `RECORD`에 들어 있기 때문이다). 지운 뒤 `python -c "import docparse"`가 `ModuleNotFoundError`로 끝나는지 본다.
3. 원래 wheel을 설치한다: 서비스의 이전 설치 묶음에서 `docparse 0.4.0`과 `rea-hwp 0.2.13`을 설치한다. 서비스 설치 묶음의 wheel 두 개와 의존 목록 두 줄을 2.3절 표의 반대로 되돌리면 된다.
4. `python -c "import importlib.metadata as m; print(m.version('docparse'), m.version('rea-hwp'))"`가 `import docparse` 없이도 `0.4.0 0.2.13`을 내는지 본다. 진짜 docparse 배포물은 설치 도구에 등록되므로 import 전에도 답한다. `pip show docparse`에도 나온다.
5. 배포 설정에서 `DOCPARSE_ENGINE_HEADINGS`와 `DOCENGINE_MEMORY_LIMIT_MIB`를 지운다. docparse는 이 변수를 읽지 않으므로 남겨도 동작은 바뀌지 않지만, 나중에 다시 넣을 때 헷갈리지 않게 지운다.
6. 서비스를 다시 띄운다.

컨테이너 이미지를 다시 만드는 배포라면 2~3단계는 이전 이미지로 돌아가는 것으로 대신한다. 2단계를 빼고 docparse를 덮어 설치하면 2.3절에서 적은 것처럼 두 배포물의 파일이 섞인다.

### 4.2 이미 저장한 결과

시범 기간에 저장한 결과는 서비스 데이터베이스에 문자열과 숫자로 남아 있으므로 되돌린 뒤에도 읽힌다. 다만 버전 문자열로는 시범 기간의 결과를 가려낼 수 없다.

| 저장한 것 | 되돌린 뒤 | 근거 |
|---|---|---|
| 요소·청크 글, 임베딩 | 그대로 쓰인다. 글이 docparse 출력과 조금 다를 뿐(3.3절) 형식은 같다. 임베딩은 그 글에서 만든 것이라 검색에 그대로 쓸 수 있다 | 청크 필드와 형이 같다(mapping.md 「청크」) |
| 기록한 버전(`docparse 0.4.0`)과 `OUTPUT_VERSION` | 시범 전후 값이 같다. 버전으로 다시 처리할 문서를 고르는 방식으로는 시범 기간 문서가 골라지지 않는다 | 3.2절 |
| 서식 보기 dict | docparse 0.4.0이 같은 `format` 2와 `docparse_version` `0.4.0`을 내므로 이 두 값의 검사에서 거절될 까닭은 보이지 않는다(추론). 저장한 dict의 `rea_hwp_version`은 `"0.2.22"`이고 되돌린 환경의 rea-hwp는 0.2.13인데, docparse 0.4.0이 이 값을 검사하는지는 확인하지 못했다. 받아들인다면 docengine이 만든 쪽 SVG와 글 층이 그대로 보일 것으로 추론하지만, docparse의 `render_rea_page_html`이 이 dict를 실제로 받아들이는지와 그 SVG·글 층을 그대로 표시하는지는 확인하지 못했다 | 3.4절 |
| 표 서식(`TableLook`)과 셀 서식 | `CellLook.style`이 `None`이고 일부 칸 높이가 원본 저장값과 다를 수 있다. 서비스가 네 변만 읽는다면 영향이 없다 | mapping.md 「빈 값으로 둔 칸」, 「호출·표 서식·제목」 1번 |
| 경고 수 | 호환 계층 경고가 더해진 수가 남는다 | 3.3절 |

그래서 시범을 시작할 때 시각을 적어 두고, 시범 기간에 처리한 문서 목록(문서 id와 처리 시각)을 서비스 쪽에서 남긴다. 되돌린 뒤 docparse 출력으로 맞춰야 하면 그 목록의 문서만 다시 처리한다.

## 5. 시범 운영 점검표

### 5.1 적재 실패와 경고 로그

| 볼 것 | 어디서 | 정상 |
|---|---|---|
| 문서 읽기 실패 | `build_document`·`read_table_grid`·`read_hwp_view`가 낸 예외. 클래스(`DocumentParseError`, `EncryptedDocumentError`, `FormatNotInstalledError`, `UnknownFormatError`)와 `code`, `DocumentParseError` 문구 앞의 docengine 오류 코드 | docparse 때와 같은 문서에서만 실패한다. `LIMIT_EXCEEDED`(메모리·시간 상한), `ENGINE_CRASH`(엔진이 처리하지 못한 예외)는 문서 이름과 함께 따로 모은다 |
| 호환 계층 경고 | 로거 `docparse.extractors.hwp.extract`의 WARNING. 문구는 「docparse 호환 계층의 미완성 호출: …」, 「docparse 호환 계층의 빈 값 칸: …」, 「DOCPARSE_ENGINE_HEADINGS 값은 0이나 1이어야 합니다…」로 시작한다 | 미완성 호출 경고는 서비스가 그 호출을 쓰지 않으면 나오지 않는다. 나오면 어느 호출인지 적어 알려 준다 |
| `CompatGapError` | 미완성 호출이 내는 예외 | 나오지 않는다 |

서비스가 서식 보기와 표 구조를 넓은 `except Exception`으로 받아 넘어가는 구조라면, 실패가 화면에 드러나지 않고 경고 로그에만 남을 수 있다. 시범 초기에는 이 로거의 WARNING을 따로 모아 매일 본다.

### 5.2 처리 시간

문서마다 `build_document`(또는 서비스가 부르는 첫 호출)의 시작과 끝 시각을 남겨 docparse 때와 비교한다. 같은 문서를 docparse로 처리한 기록이 있으면 그 문서들로 비교하고, 없으면 시범 전 같은 문서를 docparse로 한 번 처리해 둔다. 참고로 네트워크 없는 python:3.12 컨테이너에서 `build_document` 한 번은 3쪽 보도자료 hwp(269,824바이트)가 0.73초와 1.04초(두 번 잰 값), 표가 많은 19쪽짜리 hwp(418,816바이트)가 2.6초(한 번 잰 값)였다(docs/mission/pilotdoc14.md 「처리 시간」). 호환 계층은 문서마다 자식 프로세스를 띄우므로 이 시간에는 프로세스를 띄우는 시간(개발 기계에서 약 0.22초)도 들어 있다. 엔진 프로세스를 띄우는 방식을 바꾼 뒤 같은 두 문서를 개발 기계에서 바꾸기 전·후 코드로 번갈아 10번씩 측정한 중앙값은 0.607초와 0.611초, 2.109초와 2.095초로 같았다. 예전에는 엔진 프로세스가 서비스의 주 모듈을 다시 읽었으므로, 주 모듈이 무거운 라이브러리를 import하면 그만큼 문서마다 느려졌다. 주 모듈이 pymupdf를 import한 경우 작은 hwp(22,016바이트) 한 건이 0.833초에서 0.373초로 줄었다(docs/mission/daemon14.md 「시작 시간」). 240초를 넘는 hwp는 `LIMIT_EXCEEDED`로 끝난다.

### 5.3 쪽 수

서비스가 문서의 쪽 수를 청크 `page_end`의 최댓값으로 정한다면, 큰 표가 있는 문서에서 쪽 수가 docparse 때보다 커진다(3.3절). 호환 계층 값은 원본 쪽 수와 같다. 쪽 수를 기대값으로 둔 서비스 시험이 있다면 그 기대값이 원본 쪽 수와 맞는지 본다. 원본 쪽 수는 서식 보기 dict의 `len(pages)`로도 확인할 수 있다.

### 5.4 검색 결과 비교

출력 형식이 같아도 청크 경계와 글이 조금 달라 검색 결과가 바뀔 수 있다. 같은 질문의 상위 5건을 두 환경에서 비교한다.

1. 시범 전에 질문 20~30개를 고른다. 실제 사용자 질문 기록에서 고르되, 표 안의 값을 묻는 질문, 절 제목을 묻는 질문, 여러 쪽에 걸친 내용을 묻는 질문을 섞는다.
2. 같은 문서 묶음을 docparse로 색인한 환경과 docengine으로 색인한 환경에서 질문마다 상위 5건을 뽑는다. 두 색인을 나란히 둘 수 없으면 시범 전에 docparse 색인으로 상위 5건을 먼저 저장해 둔다.
3. 청크 id는 두 환경에서 다르므로 (문서, 쪽 범위, 절 경로, 글 앞 50자)로 짝을 짓는다.
4. 질문마다 두 목록이 겹치는 수(0~5)와, 정답이 든 청크가 각 목록의 몇 번째에 있는지 적는다. 정답 위치가 나빠진 질문은 두 청크의 글을 나란히 붙여 알려 준다.

임베딩용 글이 `text_style="plain"` 청크라면 그 글로 비교한다. 엔진 제목 선택지를 켜 볼 때도 같은 질문 목록으로 한 번 더 비교한다.

### 5.5 문제를 알려 줄 때 필요한 자료

| 자료 | 얻는 방법 |
|---|---|
| 버전 | 2.5절의 버전 명령 출력 |
| 환경 변수 | `DOCPARSE_ENGINE_HEADINGS`, `DOCENGINE_MEMORY_LIMIT_MIB`, `DOCENGINE_OCR_MODEL_DIR` 값 |
| 출력 해시 | 묶음 폴더에서 `.venv/bin/python compat_digest.py 문서.hwp`(서비스 환경에서는 서비스의 파이썬). 문서 글이 없으므로 문서를 밖으로 보낼 수 없을 때도 보낼 수 있다 |
| 예외와 경고 | 예외 클래스·`code`·문구, 5.1절 로거의 WARNING |
| 요소·청크 출력 | 아래 스크립트. 문서 글이 들어 있으므로 반출 규칙을 따른다. 글을 보낼 수 없으면 요소 수·청크 수·쪽 수와 해시만 보낸다 |

요소·청크 출력은 아래 스크립트를 파일로 저장해 돌린다. 리눅스에서는 보호 없이도 돌지만, Windows에서도 돌 수 있게 `if __name__ == "__main__":` 보호를 둔다(2.5절). 아래 명령은 2.3절 「가」에서 설치한 묶음 폴더(`docengine-bundle`)에서 실행하는 예시다. 서비스 환경에서 돌릴 때는 `.venv/bin/python` 자리에 서비스의 파이썬을 쓴다.

```bash
cat > dump_compat.py <<'PY'
import dataclasses
import json
import logging
import sys
import time
from pathlib import Path

import docparse
import docparse.render


def write_jsonl(path, rows):
    with path.open("w", encoding="utf-8") as out:
        for row in rows:
            out.write(json.dumps(dataclasses.asdict(row), ensure_ascii=False, default=str) + "\n")


def main():
    source, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True)
    logging.basicConfig(filename=out / "warnings.log", level=logging.WARNING,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    started = time.perf_counter()
    document = docparse.build_document(source)
    elapsed = time.perf_counter() - started
    write_jsonl(out / "elements.jsonl", document.elements)
    write_jsonl(out / "chunks-markdown.jsonl", docparse.chunk_document(document))
    write_jsonl(out / "chunks-plain.jsonl", docparse.chunk_document(document, text_style="plain"))
    (out / "render_text.txt").write_text(docparse.render.render_text(document.elements), encoding="utf-8")
    pages = [element.page for element in document.elements if element.page is not None]
    summary = {
        "docengine": docparse.engine_version(),
        "elements": len(document.elements),
        "last_page": max(pages, default=None),
        "build_document_seconds": round(elapsed, 2),
    }
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(summary)


if __name__ == "__main__":
    main()
PY
.venv/bin/python dump_compat.py 문서.hwp 보고서-문서
```

출력 폴더(없는 폴더여야 한다)에는 요소 목록(`elements.jsonl`), markdown·plain 청크(`chunks-markdown.jsonl`, `chunks-plain.jsonl`), `render_text` 글, 경고 로그, 요약(`summary.json`: docengine 버전, 요소 수, 마지막 쪽, `build_document` 초)이 생긴다. 서비스가 `DOCPARSE_ENGINE_HEADINGS`를 켜고 돈다면 같은 값을 주고 돌린다.

## 6. 알려진 한계와 확인 목록

호환 계층은 docparse 0.4.0 소스 없이, 회사 기계에서 뽑은 시그니처 자료와 출력 비교 결과를 근거로 만들었다. 근거가 추론인 규칙은 mapping.md 「회사에서 확인할 것」에 모여 있다. 시범 운영에서 영향이 클 수 있는 것을 묶으면 다음과 같다.

| 묶음 | 확인할 것 |
|---|---|
| 쪽 | docparse가 요소에 쪽을 두는 규칙. 호환 계층은 모든 요소에 원본 쪽을 둔다(3.3절) |
| 제목 | 스타일 제목의 글자 수 상한(호환 계층 40자), 이름에 단계가 없는 스타일의 단계, 번호·기호 줄 묶음이 제목이 되는 조건, 제목이 없는 문서의 단독 항목. 공개 대조 표본 일부에서 제목 수가 다르다 |
| 공백과 들여쓰기 | 문단 안 공백 다듬기(낱자 띄운 말 붙이기, 빈 날짜 칸 붙이기), 표 칸 글 앞뒤 공백, `render_text`의 개조식 들여쓰기 깊이와 이어지는 줄 |
| 청크 | 하한으로 합친 청크의 절 경로, 상한을 넘는 절을 나누는 하위 절 머리, 양식 머리말 요소를 청크에서 빼는 조건 |
| 표와 표 서식 | 선 없는 표를 문단으로 푸는 단위, `CellLook`의 칸 높이·밑줄 종류·자간, 칸 안 각주의 참조 표지 |
| 서식 보기 | `render_rea_page_html`의 버전 거절 조건(`!=`인지 `<`인지), 쪽 `div`의 속성과 글꼴, 글 층의 `data-band` 값 |
| 빈 값 필드 | `HwpExtractor`의 `strict`·`visible_tables`, `TableShape.readable`, `write_okf` 머리말의 `type`·`description`·`tags` |
| 미완성 호출 | `extractor_for`의 hwp 밖 형식과 추출기 메서드 대부분, `docparse.layout.runs_for`. 부르면 경고를 남기고 `CompatGapError`를 낸다 |
| 배포물 | 호환 계층은 `docparse`라는 따로 된 배포물이 아니라 docengine 배포물 안의 패키지다. 그래서 `import docparse` 전에는 `importlib.metadata.version("docparse")`가 답하지 않는다(2.5절) |

docengine 자체에 없는 기능(원본에 저장된 칸 폭·높이와 문단 모양, 원본 기록 위치를 내는 공개 API 등)은 호환 계층에서도 새로 만들지 않았다(mapping.md 「docengine에 없는 기능」). 확인되지 않은 규칙 때문에 문제가 생기면 5.5절의 자료와 함께 어느 항목인지 알려 준다.
