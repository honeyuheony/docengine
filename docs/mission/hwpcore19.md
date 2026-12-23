# mission-15 hwpcore19 노드: rea-hwp 0.2.22를 hwp 엔진 두 패키지로 흡수

이 문서는 mission-15(19차)의 `hwpcore19` 노드(브랜치 `mission/hwpcore19`, 출발 커밋 develop `0af07f3` = docengine 0.0.5) 기록입니다. 지금까지 hwp5 읽기와 한글 쪽 조판은 외부 패키지 rea-hwp(같은 저자의 공개 저장소, git 커밋 고정 의존성)가 맡았습니다. 이 노드는 rea-hwp 0.2.22(커밋 `b81523f`)의 코드를 docengine 패키지 안의 `src/docengine/engines/hwp/binary/`(hwp 5.0 읽기)와 `src/docengine/engines/hwp_layout/`(한글 쪽 조판)으로 옮기고, 옮긴 뒤 출력이 0.0.5와 바이트까지 같다는 것을 보이고, 의존성에서 rea-hwp를 빼고, 고지와 현재 사실 문서를 고쳤습니다. HMAC 환경 변수(C5)와 perl-base(C6), 인수 확인(A1~A5)은 다른 노드의 몫이라 하지 않았습니다.

원자료 경로는 모두 주 checkout 기준(`data/mission19/hwpcore19/...`, base19 결과는 `data/mission19/corpus/...`)입니다. 이 폴더는 git이 무시하므로 저장소에는 올라가지 않습니다.

## 1. 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| `c1`: 계약 C1·C2-1·C2-3. rea-hwp 0.2.22가 engines/hwp/binary와 engines/hwp_layout으로 옮겨져 src·tests·tools의 rea_hwp import가 0건이고, 모든 모듈을 새 인터프리터에서 각각 처음 import하는 시험과 tests/hwp_core로 옮긴 원본 시험이 원본 저장소와 같은 수로 통과한다 | 통과. rea_hwp import는 승인된 예외 두 파일(외부 rea-hwp 가상환경용 `bench/rea_hwp_runner.py`의 `main()` 안, `tools/m0/h1_integrity.py`)만 남았다. 모듈 94개 import 시험 통과(고치기 전 94개 모두 순환 실패). 원본 시험 id 대조에서 원본 통과 694건이 옮긴 뒤 모두 통과 | 3절, 5절, `import-before.json`, `compare-tests-{try3,feat}.json`, `feat-touched.xml`, `full-final.xml` |
| `c2`: 계약 C2-2. 이동을 마친 refactor 커밋의 서버로 받은 H1 548·hwpx 46·parse-gold hwp5·hwpx 출력이 base19의 0af07f3 출력과 바이트 차이 0건이다 | 통과. 737건 중 734건 tar SHA-256 일치, 3건은 양쪽 모두 같은 422 `ENCRYPTED` 응답, 차이 0건 | 6절, `c2-dd5cb44/compare.jsonl` |
| `c3`: 계약 C3·C4. [hwp] extra가 cryptography>=50.0·olefile>=0.47, uv.lock의 rea-hwp 0건, 휠에 두 패키지 모듈과 data 8개가 들고 --no-deps 설치에서 hwp5가 MISSING_COMPONENT이며, NOTICE·THIRD_PARTY.md에 rea-hwp·rhwp MIT 고지가 있다 | 통과. `[hwp]` extra는 `cryptography>=50.0`·`olefile>=0.47`, `uv.lock`의 rea-hwp 0줄, 휠에 두 패키지의 git 추적 파일 62개(모듈 54개와 data 8개)가 모두 들고, `--no-deps` 설치에서 hwp5 변환이 `MISSING_COMPONENT`, NOTICE에 rea-hwp·rhwp·kordoc MIT 전문, THIRD_PARTY.md에 포함한 코드와 자료 | 7절, 8절 |
| `check`: 공통 확인 명령 | 통과. 공통 확인 명령 7개 파일 184건 통과. 전체 pytest는 4,493 통과·28 건너뜀·11 실패이고, 실패 11건은 0af07f3에서도 같은 브라우저 환경 문제(10.2절) | 10절 |

## 2. 옮긴 것과 배치

복사 원본은 rea-hwp 저장소의 `git archive b81523f` 사본입니다(작업 폴더의 `__pycache__`가 섞이지 않게 하려고 저장소 파일이 아니라 archive를 썼습니다). 복사와 import 치환은 `data/mission19/hwpcore19/copy_rea_hwp.py`·`rewrite_imports.py`로 했습니다. 표준 배치는 Python src 레이아웃(패키지를 `src/` 아래 두는 배치)을 그대로 따랐습니다.

| 원본(`b81523f`) | 옮긴 곳 | 파일 수 |
|---|---|---|
| `src/rea_hwp/*.py`(`cli.py` 빼고) | `src/docengine/engines/hwp/binary/` | 9(`__init__.py` 포함) |
| `src/rea_hwp/models/*.py` | `src/docengine/engines/hwp/binary/models/` | 7(`__init__.py` 포함. 계약 1절 표의 8개와 다르다) |
| `src/rea_hwp/render/*.py` | `src/docengine/engines/hwp_layout/` | 29(`__init__.py` 포함) |
| `src/rea_hwp/render/equation/*.py` | `src/docengine/engines/hwp_layout/equation/` | 9 |
| `src/rea_hwp/render/data/*.json.gz` | `src/docengine/engines/hwp_layout/data/` | 8(원본과 바이트 같음) |
| `tests/*` | `tests/hwp_core/` | 5.1절 |
| `src/rea_hwp/cli.py` | 옮기지 않음 | docengine 명령줄이 대신한다 |

옮긴 코드에서 바꾼 것은 다음뿐입니다. 원본과 차이를 줄 단위로 대조해 이 목록 밖의 차이가 없음을 확인했습니다.

- `render`의 상위 상대 import(`from ..document import`, `from .. import tags` 등)를 `docengine.engines.hwp.binary` 절대 import로, binary 루트의 `from .render.X import`를 `docengine.engines.hwp_layout.X`로 바꾸고, 바뀐 import 블록만 정렬했습니다.
- 자원 경로 `resources.files("rea_hwp.render")` 세 곳(`symbols.py` 두 곳, `metrics.py`)을 `resources.files("docengine.engines.hwp_layout")`로 바꿨습니다. `equation/glyphs.py`·`legacy.py`는 `Path(__file__)` 기준이라 그대로 둡니다.
- `binary/__init__.py`와 `hwp_layout/__init__.py`를 새로 썼고(3절), `binary/structure.py`의 import 한 줄을 함수 안으로 옮겼습니다(3절).
- ruff가 경로가 길어진 두 줄(`decor.py`의 import, `metrics.py`의 자원 경로)을 줄바꿈했습니다.
- docs 커밋에서 옛 경로를 가리키는 주석을 새 경로로 고쳤습니다(8절).

## 3. import 순환 해소

원본 rea-hwp는 `rea_hwp/__init__.py`가 `render.*` 이름(render_pages·Page·Image·TextLine·RenderOptions·DocStyles 등)을 다시 내보내고, `structure.py:16`이 모듈 맨 위에서 `render.symbols`의 `plain_text`를 import합니다(계약 1절 표에는 `document.py`만 있고 이 줄은 없었습니다). 두 패키지로 나눈 뒤 이 구조를 그대로 두면 `binary.document` → `binary.structure` → `hwp_layout.symbols` → `hwp_layout/__init__` → `hwp_layout.layout` → `binary.document`(아직 읽는 중) 순환이 생깁니다.

| 상태 | 새 인터프리터 import 실패 모듈 | 근거 |
|---|---|---|
| 복사만 하고 순환을 안 푼 상태(binary가 조판 이름을 재수출, structure.py 최상위 import, hwp_layout이 공개 이름을 내보냄) | 94개 중 94개. 모두 `ImportError: cannot import name 'HwpDocument' from partially initialized module 'docengine.engines.hwp.binary.document'` | `data/mission19/hwpcore19/import-before.json` |
| 고친 뒤 | 94개 중 0개 | `tests/acceptance/test_req_eng_010_hwp_core_imports.py` |

고친 내용:

- `binary/__init__.py`는 binary 이름만 내보내고 조판 이름을 다시 내보내지 않습니다. 조판 이름은 `hwp_layout/__init__.py`가 원본 `rea_hwp/__init__.py`의 render import 차례대로 내보냅니다.
- `binary/structure.py`의 `plain_text` import를 그것을 쓰는 `Paragraph.text` 안으로 옮기고 이유를 주석 한 줄로 적었습니다. 원본 `document.py`의 `DocStyles`·`image_mime`은 원래 함수 안 import(타입용은 `TYPE_CHECKING`)여서 경로만 바꿨습니다. 그래서 binary의 모든 모듈은 모듈을 읽는 시점에 hwp_layout을 부르지 않습니다(같은 시험 파일의 AST 시험이 확인합니다).
- `engines/hwp/__init__.py`는 지연 import로 바꾸지 않았습니다. 위 두 곳만 고쳐도 94개가 모두 통과했고, `docengine.engines`의 등록 코드가 언제나 `engine.py`를 먼저 읽어 binary·hwp_layout을 차례대로 끝까지 읽기 때문입니다. 공개 이름 `Conversion`·`HwpEngine`·`convert`·`plain_paragraph_text`는 그대로 import됩니다.

import 시험은 `docengine.engines.hwp`(binary·models 포함)·`docengine.engines.hwp_layout`·`docengine.engines.hwpx`·`docparse`의 `*.py`에서 모듈 이름을 만들고(순환이 있어도 목록이 나오게 import 없이 만듭니다), 모듈마다 새 파이썬 프로세스에서 그 모듈을 처음 import한 뒤 외부 `rea_hwp` 모듈 객체가 `sys.modules`에 있으면 실패로 셉니다. `hwp_layout/symbols.py`에 `import rea_hwp`를 일부러 넣으면 94개가 모두 「외부 rea_hwp를 import했다」로 실패하는 것을 확인하고 되돌렸습니다.

## 4. 판 상수와 출력 값

- `HWP_CORE_VERSION = "0.2.22"`를 `binary/__init__.py`에 두고, `rea_hwp.__version__`을 쓰던 곳(엔진의 `EngineInfo` 판과 `HwpEngine.version`, 그 값을 읽는 docparse `rea_hwp_version` 메타와 점수판 엔진 판, `tools/compat_digest.py` 첫 줄)이 이 값을 냅니다.
- 출력에 나가는 이름과 문구는 바꾸지 않았습니다: 엔진 기록 이름 `ENGINE_NAME = "rea-hwp"`, 오류 문구 「rea-hwp가 문서를 읽지 못했다」, docparse 메타 키 `rea_hwp_version`과 엔진 이름 상수 `_REA_HWP_ENGINE`, 원본 조판 코드의 fonttools 안내 문구(`objects.py`, 「install rea-hwp[fonts]」), 공개 오류 클래스 이름 `ReaHwpError`.

## 5. 원본 시험 옮기기와 수 대조

### 5.1 원본 시험 수(원본 저장소에서 먼저 셈)

두 조건으로 셌습니다. 둘 다 `git archive b81523f` 사본에서 `REA_HWP_CORPUS`를 주었고 `REA_HWP_USER_CORPUS`(사용자 표본)는 이 기계에 없어 주지 않았습니다.

| 조건 | 명령 | 결과 | 근거 |
|---|---|---|---|
| 원본 저장소 방식 | `uv run --python 3.12 pytest -q` | 757건: 통과 694, 건너뜀 26, 실패 1, 오류 36 | `orig-tests.{log,xml}` |
| docengine 개발 환경과 같은 선택 패키지 | `uv run --python 3.12 --extra bench --with playwright pytest -q`, `REA_HWP_CHROMIUM`=chromium 1248 | 760건: 통과 730, 건너뜀 27, 오류 3 | `orig-tests-bench.{log,xml}` |

원본 저장소 방식의 실패·오류 37건 가운데 34건은 원본의 `bench` extra(pymupdf)를 `uv run`이 설치하지 않아서 났습니다(`test_breakage.py` 33건 오류, `test_ooxml_chart.py`의 slanted 1건 실패). 나머지 3건은 두 조건 모두에서 `test_text_layer.py`의 `band_pages` fixture가 사용자 표본(`user-report-title.hwp`)을 준비 단계에서 열다 난 `FileNotFoundError`입니다. 원본 `conftest.py`의 건너뛰기 훅이 시험 본문(call 단계)만 덮고 fixture 준비 단계는 덮지 않아서입니다. docengine 개발 환경에는 pymupdf와 playwright가 있으므로 두 번째 조건을 비교 기준으로 삼았습니다.

### 5.2 옮기지 않은 시험(지휘자 승인)

| 시험 | 수 | 이유 |
|---|---|---|
| `test_breakage.py` | 33 | rea-hwp 저장소의 채점기 `bench/breakage.py`(1,109줄)·`accuracy`·`divergence`·`corpus`(합계 2,173줄)의 판정 함수를 시험한다. 채점기는 흡수 대상이 아니다 |
| `test_viewer_copy.py` | 4(선택 패키지 조건에서 통과 2, 건너뜀 2) | 옮기지 않는 `cli.py`로 뷰어 HTML을 만든다 |
| `test_core.py::test_cli_render_writes_pages_and_viewer` | 1 | 옮기지 않는 `cli.py`의 `render` 명령을 시험한다 |

옮기지 않은 두 파일은 `data/mission19/hwpcore19/not-moved-tests/`에 남겼습니다.

### 5.3 옮기며 바꾼 것

- import 경로: 모든 `rea_hwp` import를 새 경로로 바꿨습니다(`from rea_hwp import 이름`은 원본 `__init__.py`가 그 이름을 render에서 가져왔는지에 따라 binary 또는 hwp_layout으로).
- `test_metrics.py`를 `test_hwp_layout_metrics.py`로 이름을 바꿨습니다. docengine의 `tests/bench/test_metrics.py`와 모듈 이름이 겹쳐 pytest가 같은 모듈로 읽기 때문입니다.
- `test_ooxml_chart.py`의 slanted 시험은 정답 PDF를 원본 `bench/accuracy.py`의 `pdf_pages`로 읽습니다. 그 파일(193줄, pymupdf만 씀)만 바꾸지 않고 `tests/hwp_core/rea_bench/accuracy.py`로 옮기고, 시험의 import(`bench.accuracy` → `rea_bench.accuracy`)와 그 폴더를 가리키는 상수(`REPO_ROOT` → `BENCH_PARENT`)만 바꿨습니다. docengine에도 `tests/bench`가 있어 원본 경로를 그대로 쓸 수 없습니다.
- `conftest.py`의 건너뛰기 규칙(말뭉치 변수가 없어 `corpus-not-configured` 아래 파일을 못 연 `FileNotFoundError`면 건너뜀)을 fixture 준비 단계(`pytest_runtest_setup`)에도 걸었습니다. 그래서 원본의 오류 3건이 건너뜀 3건이 됩니다(지휘자 승인).
- `test_core.py::test_package_version_matches_installed_metadata`의 단언을 `HWP_CORE_VERSION == importlib.metadata.version("rea-hwp")`에서 `HWP_CORE_VERSION == "0.2.22"`로 바꿨습니다. 의존성에서 rea-hwp 배포물이 빠지면 비교할 설치 메타데이터가 없기 때문입니다(지휘자 승인, feat 커밋). 시험 id 대조를 위해 이름은 그대로 뒀습니다.
- 옮긴 시험은 `tests/hwp_core/**`에만 ruff 규칙 예외를 두고 서식은 원본 그대로입니다(9절).

### 5.4 시험 id 대조

`data/mission19/hwpcore19/compare_tests.py`가 두 junit 파일을 시험 id(모듈 이름과 시험 이름, 바꾼 모듈 이름은 원래 이름으로 되돌리고, 사용자 표본 매개변수 id의 절대 경로는 지움)로 맞춥니다.

| 집합 | 통과 | 건너뜀 | 오류 | 근거 |
|---|---:|---:|---:|---|
| 선택 패키지 조건의 원본 760건 | 730 | 27 | 3 | `orig-tests-bench.xml` |
| 그 가운데 옮기지 않은 시험(5.2절) | 36 | 2 | 0 | `compare-tests-try3.json`의 `original_excluded` |
| 옮긴 시험의 원본 결과 | 694 | 25 | 3 | `original_moved` |
| `tests/hwp_core`(refactor 커밋 직전 작업 트리, worktree venv) | 694 | 28 | 0 | `hwp-core-try3.{log,xml}`, `ported` |
| `tests/hwp_core`(feat 커밋 작업 트리, rea-hwp 없는 가상환경) | 694 | 28 | 0 | `feat-touched.xml` |

결과가 다른 시험 id는 5.3절의 사용자 표본 3건(원본 오류 → 건너뜀)뿐입니다. 원본에서 통과한 694건은 모두 통과했습니다.

## 6. 바이트 비교(C2-2)

- 기준: base19가 0af07f3 사본 서버로 받은 `data/mission19/corpus/base-0af07f3/`(737건: h1 548, hwp-corpus의 hwpx 46, parse-gold의 hwpx 143. parse-gold에는 hwp5 문서가 없습니다). base19가 같은 서버로 두 번 받은 20건이 모두 같아, 비교에서 뺀 항목은 없습니다.
- 대상: refactor 커밋 `dd5cb44`를 `git archive`로 푼 사본(`data/mission19/hwpcore19/src-dd5cb44`)을 `PYTHONPATH`로 읽는 서버(포트 18201). 가상환경은 기준과 같은 develop checkout의 것이고, 그 안에 rea-hwp 0.2.22가 설치돼 있습니다. 대신 `PYTHONPATH` 끝에 `sys.modules["rea_hwp"] = None`을 넣는 `sitecustomize.py` 폴더(`block-rea-hwp`)를 더해, 서버와 엔진 자식 프로세스가 rea_hwp를 import하면 실패하게 했습니다. 실행 명령은 `serve_copy.sh`, 서버 자식 프로세스의 환경 변수는 `/proc/<pid>/environ`에서 확인했습니다(OCR 모델 변수 없음, LibreOffice는 공통 규칙의 docker 명령, `--max-active 4 --max-waiting 16 --timeout-seconds 300 --log-format json`).
- `/v1/health`는 기준과 키·값이 모두 같았습니다(`engine_version` `0.0.5`, 엔진 목록의 `rea-hwp` `0.2.22` 포함).
- 받기: base19와 같은 `fetch_packages.py --port 18201 --bundles h1,hwpx-corpus,parse-gold --formats hwp,hwp5,hwpx --jobs 4`(요청 필드 `outputs=package,chunks,markdown`), 191.2초.
- 비교: `compare.py --base base-0af07f3 --target c2-dd5cb44 --jobs 4`(전수).

| 판정 | 건수 | 내용 |
|---|---:|---|
| `same` | 734 | tar SHA-256과 바이트 전체가 같음 |
| `failed` | 3 | 암호 문서 3건(h1 2, hwpx 1). 양쪽 모두 422 `ENCRYPTED`이고 응답 본문(`error`·`message`)이 같음 |
| `diff` | 0 | |

근거: `data/mission19/hwpcore19/c2-dd5cb44/{compare.jsonl,compare.log,results.jsonl,health.json,server.log,fetch.log}`. 띄운 서버는 기록한 pid(래퍼와 uvicorn, 엔진 자식 4개)에만 SIGTERM을 보내 모두 끝났고 포트가 닫혔음을 확인했습니다.

## 7. 의존성과 묶음(C3)

- `pyproject.toml`: `[hwp]` extra는 `cryptography>=50.0`·`olefile>=0.47`입니다. server extra의 `cryptography>=44.0`은 그대로 뒀습니다. dev 그룹에서 `rea-hwp>=0.2.17`을 빼고 `cryptography>=50.0`·`olefile>=0.47`을 넣었고, `[tool.uv.sources]`의 rea-hwp 줄과 그 결정 주석을 지웠습니다.
- `uv.lock`: `uv lock`이 rea-hwp 0.2.22(git) 하나만 지웠고 다른 패키지 판은 그대로입니다(`grep -c "rea-hwp\|rea_hwp" uv.lock` 0). rea-hwp 없는 가상환경(`uv sync --all-extras --python 3.12`)에서 `rea_hwp` 모듈과 배포물이 없고 olefile 0.47·cryptography 50.0.2가 설치된 것을 확인했습니다.
- 등록 예외(C3-3): `engines/__init__.py`는 `ModuleNotFoundError`의 이름이 `olefile`·`cryptography`일 때만 hwp5·hwpx를 등록하지 않고 MISSING_COMPONENT로 남기며, 다른 이름은 그대로 올립니다. 이동 뒤 엔진이 rea_hwp 대신 이 두 패키지를 import하므로 예외 이름을 그대로 두면 [hwp] 묶음 없는 설치가 `from docengine.engines import REGISTRY`부터 멈추고 기존 시험이 실패했습니다(실측). 그래서 겉 동작을 지키려고 refactor 커밋에 넣었습니다(지휘자 승인). 새 시험 `tests/acceptance/test_req_eng_001_hwp_extra.py`는 두 패키지를 각각 설치되지 않은 것처럼 만든(같은 `ModuleNotFoundError`) 새 인터프리터에서 hwp5 조회가 `MISSING_COMPONENT`, hwpx 미등록, csv 등록인지 봅니다. 고치기 전에는 두 경우 모두 `[] == ['MISSING_COMPONENT', 'False', 'True']` 단언으로 실패했습니다.
- 오프라인 묶음(C3-4): `tools/build_offline_bundle.py`는 고치지 않았습니다. `[hwp]` 묶음을 내보내면 cffi·cryptography·olefile·pycparser 넷이고 VCS 패키지가 없으며, 도구가 묶는 모든 extras를 합쳐도 VCS 패키지가 없습니다. rea-hwp 휠을 단언하던 시험을 이 사실로 바꿨습니다. 도구의 VCS 패키지 처리 코드(`build_git_wheel`)는 쓰는 곳이 없어졌지만 일반 기능이라 남겼습니다.
- 휠(C3-5): `uv build --wheel --out-dir data/dist`(`0514290`의 작업 트리)로 만든 휠(2,286,927바이트)에 git이 추적하는 두 패키지 파일 62개(binary 16·hwp_layout 38 모듈과 data `.json.gz` 8개)가 모두 들어 있고 시험 파일은 없습니다(`wheel-final-list.txt`). METADATA에는 조건 없는 `Requires-Dist`가 없고, `hwp` extra는 `cryptography>=50.0`·`olefile>=0.47`입니다. 데이터 8개는 주 checkout의 로컬 제외 설정(`.git/info/exclude`의 `data` 줄, 어느 깊이의 `data` 폴더든 무시)에 걸려 경로를 적어 `git add -f`로 올렸습니다. 이 로컬 설정은 바꾸지 않았고, 한 번 추적한 파일에는 걸리지 않습니다.
- 격리 설치: `uv venv --python 3.12 data/venv-nodeps`에 휠만 `--no-deps`로 설치하면 `from docengine import api`가 되고, olefile·cryptography가 없으며, hwp 표본(`oss/rhwp/basic__NewYear_s_Day.hwp`) 변환이 `ParseError(MISSING_COMPONENT)`(「hwp5 형식의 주 엔진이 설치되지 않았다」)로 끝납니다(`nodeps-check.txt`).
- 점수판 「rea-hwp 단독」(C3-6): `bench/rea_hwp_runner.py`·`rea_hwp_adapter.py`는 남겼습니다. 러너는 외부 rea-hwp 가상환경에서 돌기 때문에 `import rea_hwp`를 `main()` 안으로 옮기고 그림 판정을 클래스 이름으로 바꿔, docengine 시험이 rea_hwp 없이 러너의 채점 함수(`page_record`·`symbol_text`)만 쓰게 했습니다. 어댑터는 `REA_HWP_PYTHON`이 없으면 현재 python으로 돌리지 않고, `docengine bench --engine rea-hwp`는 「REA_HWP_PYTHON에 rea-hwp를 설치한 가상환경의 python을 지정해야 한다」와 종료 코드 2로 멈춥니다(`--engine` 도움말에도 적었습니다). 외부 rea-hwp로 끝까지 채점하는 기존 시험 3건은 단언을 그대로 두고 맨 앞에서 `REA_HWP_PYTHON`이 실행 파일인지 단언합니다. 이 기계에서는 원본 사본의 가상환경(`data/mission19/hwpcore19/rea-hwp-b81523f/.venv/bin/python`)을 쓰며, 공통 규칙의 시험 환경 변수에도 더해졌습니다.

## 8. 고지와 문서(C4)

- `NOTICE`: rea-hwp 0.2.22(woo)의 MIT 전문과 옮긴 위치, rea-hwp가 담고 있던 rhwp(Edward Kim, 14개 파일)·kordoc(chrisryugj, 3개 파일)의 MIT 전문과 대상 파일 목록을 새 경로로 옮겼습니다. 세 MIT 문구가 원본 `LICENSE`·`NOTICE`와 글자까지 같은지 확인했습니다. 원본 NOTICE에는 계약 1절이 말한 rhwp 말고 kordoc 고지도 있어 함께 옮겼습니다.
- `THIRD_PARTY.md`: 자산 표에 `hwp_layout/data`의 `.json.gz` 8개(합계 452,595바이트, 각 파일의 내용과 만든 도구)와 휠 크기 변화(1,482,163바이트 → 2,286,438바이트, `0af07f3`·`dd5cb44` archive에서 빌드)를 적고, 「포함한 코드」 절(rea-hwp·rhwp·kordoc)을 만들고, 의존 표의 rea-hwp 행을 빼고 「포함한 코드」로 옮겼다는 안내를 적었습니다. 측정해 만든 수치 표의 원본(한/글 설치 글꼴·Windows 글꼴·정답 PDF·WG2 N4384·Adobe `symbol.txt`) 이용 조건은 검토하지 못했다고 「확인하지 못한 것」에 적었습니다.
- 현재 사실 문서: `README.md`(지원 형식 표, extras 표, 오프라인 묶음 표, 시험 안내의 `REA_HWP_PYTHON`), `docs/api/README.md`(시험 실행 조건의 `REA_HWP_PYTHON`), `docs/compat/README.md`(회사 기계 접속 전제, `uv sync` 설명, 사내 서비스 쪽 설치 명령), `docs/compat/mapping.md`(호환 계층이 표 서식을 읽는 패키지 두 줄), `docs/pilot.md`(의존 패키지, 묶음 구성, 설치 명령, 버전 확인 명령, 되돌리기의 rea-hwp 줄과 그렇게 고쳤다는 머리말), `docs/status.md`, `docs/spec/requirements.yaml`(REQ-ENG-010·REQ-VER-007 요약)을 고쳤습니다. `docs/mission/*`·`docs/release/*`의 지난 기록은 고치지 않았습니다. 말뭉치 이름(「rea-hwp 말뭉치」)과 docparse 0.4.0이 쓰던 rea-hwp 0.2.13을 설명하는 문장은 사실이라 그대로 뒀습니다.
- 주석: 옮긴 코드의 옛 경로 주석(`rea_hwp.crypto`·`rea_hwp.container`·`rea_hwp.RecordView`·`rea_hwp.symbol_unicode`·`render.symbols`)과 docengine 쪽에서 옛 외부 패키지 경로를 가리키던 주석(`engines/hwp/*.py`, `docparse/_okf.py`)을 새 모듈 경로로 고쳤습니다. 원본 rhwp 파일 이름은 그대로 뒀습니다.

## 9. ruff·mypy 예외

`pyproject.toml`에 아래 예외만 두었습니다. 옮긴 코드는 원본 저장소가 ruff E·F·I·B·UP만 검사했고 mypy를 쓰지 않았습니다.

| 대상 | 예외 |
|---|---|
| `src/docengine/engines/hwp/binary/**` | ruff `PLC0414`, `RUF012` |
| `src/docengine/engines/hwp_layout/**` | ruff `BLE001`, `FURB136`, `ISC004`, `PLR1704`, `PLR1730`, `RUF007`, `RUF012`, `RUF023`, `RUF034`, `RUF100`, `SIM102`, `SIM114`, `SIM401` |
| `tests/hwp_core/**` | ruff `FURB192`, `RUF007`, `RUF059` |
| mypy `docengine.engines.hwp.binary.*`, `docengine.engines.hwp_layout.*` | `ignore_errors = true`(옮긴 직후 strict 오류 657건: attr-defined 160, type-arg 93, no-any-return 78 등) |
| `src/docengine/bench/rea_hwp_runner.py`의 `import rea_hwp` 한 줄 | `# type: ignore[import-not-found]`(외부 가상환경에만 있는 패키지) |

## 10. 커밋과 시험

### 10.1 커밋

구조 변경(refactor)과 동작 변경(feat)을 나눴고, 고지는 앞 커밋의 시험 실패를 바로 고치려고 feat보다 먼저 두었습니다. 문서 기록 커밋이 마지막에 하나 더 붙습니다.

| 커밋 | 종류 | 내용 |
|---|---|---|
| `dd5cb44` | refactor | 코드·자료 복사(117개 파일), import·자원 경로 치환, 순환 해소, 판 상수, 등록 예외 이름, 원본 시험 `tests/hwp_core`, import 시험, ruff·mypy 예외. C2-2 바이트 비교 대상 |
| `0e8c20b` | docs | NOTICE·THIRD_PARTY.md에 옮겨 온 코드·자료 고지(`test_req_nfr_043` 실패 해소) |
| `5020e92` | feat | `[hwp]` extra·dev 그룹·`uv.lock`에서 rea-hwp를 빼고 olefile·cryptography로, `REA_HWP_PYTHON` 안내와 시험, 바뀐 의존성에 맞춘 시험 |
| `0514290` | docs | 현재 사실 문서와 옛 경로 주석(주석만 바꿈) |

### 10.2 시험과 정적 검사

| 대상 | 명령(공통 규칙의 시험 환경 변수와 `TMPDIR`를 줌) | 결과 | 근거 |
|---|---|---|---|
| `dd5cb44` 직전 작업 트리, 바뀐 곳 | `pytest` 23개 파일, `PYTHONPATH`에 rea_hwp import 차단 | 397 통과, 1 실패. 실패한 import 시험은 차단 장치가 넣은 `sys.modules["rea_hwp"] = None`을 import로 셌던 것이라, 검사를 「모듈 객체가 있는가」로 고친 뒤 그 파일 2건이 차단 유무와 상관없이 통과(그 커밋 메시지의 399건은 이 둘을 합친 수) | `touched-pre-commit1.log` |
| `dd5cb44` 직전 작업 트리, `tests/hwp_core` | `pytest tests/hwp_core` | 694 통과, 28 건너뜀 | `hwp-core-try3.{log,xml}` |
| `5020e92` 작업 트리, rea-hwp 없는 새 가상환경 | 바뀐 곳 26개 파일과 `tests/hwp_core` | 1,134 통과, 28 건너뜀 | `feat-touched.{log,xml}` |
| 새 동작 시험의 RED | `0e8c20b` 사본에 새 시험 파일만 얹어 실행 | 4건 모두 단언 실패 | `red-0e8c20b` |
| `0514290`, worktree 가상환경(rea-hwp 지운 뒤) | `uv run --python 3.12 pytest -q -p no:cacheprovider tests` | 4,493 통과, 28 건너뜀(모두 `tests/hwp_core`, 5.4절), 11 실패(2,988초). 실패 11건은 모두 브라우저 시험이 콘솔 오류 0건을 단언하는데 `favicon.ico` 404가 잡힌 것입니다(`test_req_srv_042_flow_style_tabs.py`의 a8_1 2건, `tests/unit/test_viewer_flow.py` 9건). 공통 시험 환경 변수 `DOCENGINE_CHROMIUM`이 가리키는 완전한 chrome(`chromium-1248/chrome-linux64/chrome`)이 favicon을 요청하기 때문이며, 같은 11건은 0af07f3 사본에서도 같은 메시지로 실패하고, 같은 판의 머리 없는 판(`chromium_headless_shell-1248`)으로는 이 커밋과 0af07f3 모두 11건 통과합니다. 이번 변경과 상관없는 시험 환경 문제라 고치지 않았습니다 | `full-final.{log,xml}`, `failed-final-headless.log`, `failed-final-at-0af07f3-chrome{,-headless-shell}.log` |
| `0514290` | `ruff check src tests tools`, `ruff format --check src tests tools`, `mypy src` | `All checks passed!`, `518 files already formatted`, `Success: no issues found in 216 source files` | |
| 마지막 커밋 | 공통 확인 명령(`check`) | `0514290`에서 184 통과(31.9초). 기록 문서 커밋 뒤에 같은 명령을 다시 돌린 결과는 mission 기록의 `check` 줄에 그 커밋과 함께 남깁니다 | `check-0514290.log` |

## 11. 바뀐 기존 시험과 범위 밖 영향

import 경로만 바꾼 시험: `tests/acceptance/test_req_cmp_004_output_shape.py`, `test_req_cmp_004_table_look_records.py`, `test_req_cmp_004_table_looks.py`, `test_req_cmp_004_text_once.py`, `test_req_eng_007_hwp_first_page.py`, `test_req_eng_010_hwp5_canonical.py`, `tests/unit/engines/test_hwp_page_cache.py`, `tests/bench/test_docengine_engine.py`(판 값을 `HWP_CORE_VERSION`으로).

그 밖에 바뀐 기존 시험:

| 시험 | 바뀐 것 | 근거 |
|---|---|---|
| `test_req_eng_064_csv.py::test_req_eng_064_registered_without_rea_hwp` | 막는 모듈을 `rea_hwp`에서 `olefile`로(단언 그대로, 이름 그대로) | 지휘자 승인 |
| `test_req_ver_001_versions.py::test_req_ver_007_…` | `[hwp]` extra 단언을 `rea-hwp>=…` 한 줄에서 `["cryptography>=50.0", "olefile>=0.47"]`와 범위 표기로 | 계약 C3-1 |
| `tests/unit/test_build_offline_bundle.py` | `…pins_rea_hwp_to_the_pyproject_commit`을 `…with_pypi_packages_only`로 바꾸고(이름과 단언), 모든 extras에 VCS 패키지가 없다는 시험을 더함 | 계약 C3-4 |
| `tests/unit/test_fetch_ocr_models.py` | 설치 묶음 없이 명령이 도는지 볼 때 막는 목록의 `rea_hwp`를 `olefile`로 | [hwp] 묶음의 실제 모듈 |
| `tests/bench/test_bench_run.py`의 종단 시험 2건, `test_req_qa_001_tooling.py`의 `bench` 명령 시험 | 맨 앞에 `rea_hwp_python()` 전제 단언(기존 단언 그대로) | 지휘자 승인 |
| `tests/hwp_core/test_core.py::test_package_version_matches_installed_metadata` | 5.3절 | 지휘자 승인 |

새 시험은 6건입니다: `test_req_eng_010_hwp_core_imports.py` 2건, `test_req_eng_001_hwp_extra.py` 2건, `test_bench_run.py::test_bench_command_with_rea_hwp_engine_needs_rea_hwp_python`, `test_build_offline_bundle.py::test_every_bundled_extra_resolves_without_vcs_packages`(이름을 바꾼 `…with_pypi_packages_only`는 위 표). 고치기 전 실패는 이렇게 확인했습니다. import 시험 2건은 복사만 한 상태에서(3절), REQ-ENG-001 2건은 등록 예외를 고치기 전 작업 트리에서 `[] == ['MISSING_COMPONENT', 'False', 'True']`로, `bench` 안내·REQ-VER-007·hwp 묶음·모든 extras 시험 4건은 바꾸기 전 커밋 `0e8c20b`의 사본에 시험 파일만 얹어(`data/mission19/hwpcore19/red-0e8c20b`) 각각 `assert 0 == 2`, `['rea-hwp>=0.2.17'] == [...]`, `{…, 'rea-hwp'} == {…}`, `['rea-hwp'] == []` 단언으로 실패했습니다.

범위 밖 영향:

- refactor 커밋 `dd5cb44` 단독으로는 `test_req_nfr_043_every_asset_in_package_is_listed_in_third_party`가 실패합니다. 옮긴 자료 8개가 THIRD_PARTY.md에 아직 없었기 때문이며, 바로 다음 커밋 `0e8c20b`에서 고쳤습니다. 이력을 고쳐 쓰지 않으려고 커밋을 하나 더 두었습니다.
- docengine 시험 수가 늘었습니다(`tests/hwp_core` 722건과 새 시험 6건). `tests/hwp_core`는 말뭉치 문서를 그리는 시험이 많아 단독으로 7분 48초 걸립니다(`hwp-core-try3.log`).
- `docengine bench --engine rea-hwp`와 그 경로의 시험 3건은 이제 `REA_HWP_PYTHON`이 있어야 돕니다.

## 12. 원문 5.6절 grep에 남은 줄

`grep -rn "rea_hwp\|rea-hwp" pyproject.toml uv.lock src/docengine/engines/ src/docparse/`에 남은 줄은 다음과 같습니다(`pyproject.toml`·`uv.lock` 0줄). 원문이 허용 예외로 든 것은 `rea_hwp_version` 메타 키와 `bench/rea_hwp_*`(이 grep 범위 밖)입니다.

| 줄 | 남긴 이유 |
|---|---|
| `engines/hwp/engine.py`의 `ENGINE_NAME = "rea-hwp"`와 오류 문구 | 정본 엔진 기록과 오류 메시지로 나가는 출력(계약 C1-3·C7) |
| `docparse/render_rea.py`의 `_REA_HWP_ENGINE = "rea-hwp"`, `"rea_hwp_version"` 키 | 위 엔진 이름으로 판을 찾는 호환 계층 상수와 원문이 허용한 메타 키 |
| `docparse/render_rea.py`의 rea-hwp 0.2.13 설명 독스트링 다섯 줄과 상수 주석 | docparse 0.4.0이 쓰던 rea-hwp 0.2.13의 글 층 모양을 따랐다는 사실 |
| `engines/hwp_layout/objects.py`의 「install rea-hwp[fonts]」 | 옮긴 원본 코드의 출력 문구(fonttools가 없을 때 글맵시를 빼는 사유) |
| `binary/__init__.py`·`hwp_layout/__init__.py` 독스트링과 `HWP_CORE_VERSION` 주석 | 옮긴 출처와 판 |

## 13. 확인하지 못한 것

- 사용자 표본(`REA_HWP_USER_CORPUS`)이 이 기계에 없어, 그 표본을 쓰는 옮긴 시험 19건(conftest 규칙으로 건너뜀 16건, `test_table_flow.py`의 「user sample not available」 3건)은 원본 저장소에서도 옮긴 뒤에도 실행하지 못했습니다. `test_textart.py`의 9건은 한글 2022 설치가 필요해 두 쪽 모두 건너뜁니다.
- refactor 커밋 `dd5cb44` 단독의 전체 pytest는 끝까지 돌리지 못했습니다. 그 커밋의 사본에서 `rea_hwp` import를 막고 돌리다가, 같은 기계의 다른 노드 전체 시험과 겹쳐 2시간 가까이 걸릴 속도여서 22% 지점(실패·오류 0)에서 멈췄습니다(`full-dd5cb44.log`). 그 커밋에서는 바뀐 곳의 시험(10.2절), `tests/hwp_core` 722건, C2-2 바이트 비교를 확인했고, 전체 pytest는 마지막 코드 커밋에서 한 번 돌렸습니다. `dd5cb44`의 `test_req_nfr_043` 실패는 11절에 적었습니다.
- 오프라인 묶음 전체 빌드(`tools/build_offline_bundle.py --out`)와 `--network none` 컨테이너 검증은 deploy19의 몫이라 실행하지 않았습니다. 이 노드는 묶음 도구가 내보내는 패키지 목록의 시험까지만 확인했습니다.
- `tools/check_compat.py`와 `docengine bench --corpus h1` 무결 비율 대조, 원문 5.6절 grep의 판정, 공개 점검(A3·A4·A5)은 together19의 몫이라 판정하지 않았습니다. 12절에 grep에 남은 줄과 그 이유만 적었습니다.
- `hwp_layout/data`의 수치 표를 만든 원본(한/글 설치 글꼴·Windows 글꼴·정답 PDF·WG2 N4384·Adobe `symbol.txt`)의 이용 조건이 수치 표에 미치는지는 검토하지 못했습니다.
- 외부 rea-hwp 가상환경은 이 기계에서 원본 사본(`data/mission19/hwpcore19/rea-hwp-b81523f/.venv`)으로만 만들어 확인했습니다. 다른 기계에서 rea-hwp 저장소를 내려받아 만드는 절차는 실행하지 못했습니다.
- 옮긴 조판 코드의 fonttools 안내 문구(「install rea-hwp[fonts]」)는 이제 맞지 않는 안내지만 출력 문구라 바꾸지 않았습니다. 바꾸려면 출력이 달라지는 것을 따로 다뤄야 합니다.
- 리눅스(CPython 3.12) 말고 다른 운영체제에서는 시험하지 못했습니다. 바꾼 코드와 시험은 `pathlib`·`subprocess`·`sys.executable`만 쓰고 운영체제별 경로를 가정하지 않습니다.
- 저장소에 PR 양식(`.github/pull_request_template.md`), `AGENTS.md`, 별도 시험 안내 문서가 없어 그에 맞춘 점검은 하지 않았습니다. 시험 안내는 `README.md` 「시험」과 `docs/api/README.md` 「시험 실행 조건」에 넣었습니다.
