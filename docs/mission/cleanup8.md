# mission-12 cleanup8 노드: Python 3.13 계약 시험, 옛 기계 경로 기본값, 남은 문구

이 노드는 오래 남은 작은 문제 셋을 정리했다. 엔진 출력은 바뀌지 않아야 하므로, 고친 뒤 H1·오피스 표본을 고치기 전 커밋(1c41354)과 같은 방법으로 다시 채점해 결과 파일을 바이트로 대조했다.

1. 새 worktree에서 uv가 Python 3.13을 고르면 docparse 계약 시험 2건이 실패했다. 계약 추출 도구가 형 이름을 `__module__`에서 그대로 읽는데, 3.13은 `pathlib.Path`·`pathlib.PosixPath`를 비공개 모듈 `pathlib._local`에 두기 때문이다.
2. 도구와 시험 여러 곳이 옛 개발 기계의 절대 경로(`/home/`으로 시작)를 기본값으로 갖고 있었다. 지금 기계는 그 경로가 지금 사용자 폴더로 이어지는 기호 링크라서 드러나지 않았을 뿐, 다른 기계에서는 원인이 흐린 실패나 건너뜀이 된다.
3. 앞 노드 검토가 짚고 고치지 않은 문구 다섯 곳(오류 문구 셋, 주석 한 줄 상한 위반, tocchunk7 기록의 수치 하나)이 남아 있었다.

## 1. 측정 환경

| 항목 | 값 |
|---|---|
| 기계 | 개발 기계(CPU 12개, 메모리 27GB). 다른 작업자 셋과 같이 쓴다. 기준 장비가 아니다 |
| 환경 | 3.12: `uv sync --all-extras --python 3.12 --locked`(Python 3.12.16). 3.13: `uv run --all-extras --python 3.13`(Python 3.13.18). `viewer`는 `npm ci && npm run build` |
| 자료 | 주 checkout의 `data` 하위 항목을 이 worktree의 `data/`에 기호 링크로 이었다(together7 worktree와 같은 목록). 결과는 이 worktree의 실제 폴더 `data/bench/cleanup8`에만 썼다 |
| 측정 소스 | 표본 대조는 `git archive <커밋> src corpus docs/spec tools`를 `data/bench/cleanup8/src-<커밋>`에 풀고 `PYTHONPATH=<사본>/src`로 앞세웠다. 사본의 `docengine`을 불렀음을 `import docengine`의 `__file__`로 확인했다 |

## 2. Python 3.13 계약 시험

### 2.1 원인

`tools/extract_docparse_contract.py`의 `type_label`은 형 이름을 `<__module__>.<__qualname__>`으로 적는다. 회사에서 받은 3차 계약 JSON(Python 3.12에서 추출)에는 `pathlib.Path`와 `pathlib.PosixPath`가 들어 있다. 3.13에서는 두 형의 `__module__`이 `pathlib._local`이므로, 호환 계층을 같은 도구로 추출하면 `pathlib._local.Path`·`pathlib._local.PosixPath`가 되어 계약 대조가 어긋났다.

고치기 전 커밋 1c41354의 사본을 3.13 가상환경으로 돌려 실패를 재현했다(`data/bench/cleanup8/contract-313-before.out`). 실패한 시험은 다음 두 건이다.

- `test_req_cmp_002_contract_signatures.py::test_compat_layer_matches_the_company_contract`
- `test_req_cmp_002_contract_signatures.py::test_sample_output_shapes_differ_from_the_company_sample_only_where_known`(마지막 차이 줄이 `write_okf_return[]: 기준 ['pathlib.PosixPath'] / 실제 ['pathlib._local.PosixPath']`)

3.13에서 호환 계층을 직접 추출한 JSON에도 `pathlib._local.Path`가 4번 나왔다.

### 2.2 고친 것(8997c60)

`type_label`이 모듈 이름을 정할 때 `public_stdlib_module`을 거치게 했다. 규칙은 다음과 같다.

- 모듈의 맨 앞 이름이 표준 라이브러리(`sys.stdlib_module_names`)가 아니면 그대로 둔다. docparse 호환 계층의 비공개 모듈(예: `docparse._gap`)은 회사 계약과 대조하는 이름이므로 바꾸지 않는다.
- `_`로 시작하는 첫 마디 앞까지를 공개 모듈로 보고, 그 모듈이 같은 이름으로 같은 객체를 내보낼 때만 공개 모듈 이름으로 적는다. `pathlib._local.Path`는 `pathlib.Path is` 그 형이므로 `pathlib.Path`가 된다.

3.13에서 호환 계층을 다시 추출한 JSON은 `pathlib._local`이 `pathlib`로 바뀐 것 말고는 고치기 전 추출과 같다(바꾼 문자열을 되돌려 비교한 diff가 비어 있음). 회사 계약 JSON에는 `_`로 시작하는 마디가 든 형 이름이 없으므로, 3.12에서 추출하는 이름은 바뀌지 않는다.

### 2.3 더한 시험

3.12의 `pathlib`에는 비공개 모듈로 옮겨 간 형이 없어, 3.12에서만 돌리면 이 규칙을 시험이 잡지 못한다. 그래서 가짜 docparse 안에서 `__module__`을 `pathlib._moved`로 바꾼 형을 만들어 `pathlib`에 내보내고, 내보내지 않은 형과 `docparse._hidden`에 둔 형(그러나 `docparse`가 내보냄)을 함께 `render_text` 주석에 썼다. `test_req_cmp_002_extract_shapes.py`에 시험 셋을 더했다.

| 시험 | 확인하는 것 |
|---|---|
| `test_stdlib_type_in_private_module_is_named_by_the_public_module_that_exports_it` | 공개 모듈이 내보내는 표준 라이브러리 형은 `pathlib.Exported`로 적힌다 |
| `test_stdlib_type_the_public_module_does_not_export_keeps_its_private_module` | 내보내지 않으면 `pathlib._moved.Unexported`로 남는다 |
| `test_docparse_type_in_private_module_keeps_its_private_module` | docparse 비공개 모듈 형은 내보내더라도 `docparse._hidden.Hidden`으로 남는다 |

- 고치기 전 추출 스크립트(1c41354 사본)에서는 첫 시험이 `('pathlib._moved.Exported', ...) == ('pathlib.Exported', ...)` 단언으로 실패했다.
- 고친 코드에서 표준 라이브러리 조건(`parts[0] not in sys.stdlib_module_names`)을 일부러 빼면 세 번째 시험이 실패했다. 확인한 뒤 되돌렸다.

## 3. 옛 기계 경로 기본값

### 3.1 요청에 적힌 여섯 곳(f6dbfed)

| 곳 | 고친 방식 |
|---|---|
| `src/docengine/bench/rea_hwp_adapter.py` `REA_HWP_PYTHON` | 환경 변수 `REA_HWP_PYTHON`을 읽고, 없으면 지금 가상환경의 python(`sys.executable`)을 쓴다(4bb5d43). 아래 설명을 본다 |
| `tools/measure_m2.py` `MAIN_REPO` | 저장소 기준 경로(`REPO = Path(__file__).resolve().parents[1]`)로 바꿨다. 자료는 `REPO/data` 아래에서 찾는다 |
| `tools/measure_m2.py` `H1` | `h1_corpus()`가 `REA_HWP_CORPUS`를 읽고, 없으면 `SystemExit`로 무엇을 줘야 하는지 알린다. 말뭉치를 쓰는 `text-loss`·`scan-tables`에서만 부른다 |
| `tools/m0/h1_integrity.py` `REA_HWP_BENCH` | 환경 변수 `REA_HWP_BENCH`(rea-hwp 저장소의 bench 폴더)를 읽고, 없으면 rea-hwp 모듈을 import하기 전에 멈춘다. 사용법 독스트링에 변수를 더했다 |
| `tools/check_office_truth.py` `DATA` | 저장소 기준 `data` 폴더 |
| `tools/check_formula_truth.py` `BASE` | 저장소 기준 `data/docx-judge/docling` |

`REA_HWP_PYTHON`은 처음(f6dbfed)에 변수가 없으면 `render`가 멈추게 했다. 그러자 전체 pytest에서 rea-hwp 엔진으로 H1 한 건을 채점하는 시험 2건(`tests/bench/test_bench_run.py`의 `test_h1_first_document_scored_end_to_end_with_rea_hwp`, `test_h1_text_document_scores_high_ink_f1_and_origin_match`)이 3.12·3.13 모두 실패했다. 이 시험들은 옛 기본 경로(이 기계에서는 rea-hwp 저장소의 가상환경)에 기대고 있었다. 그 가상환경의 rea-hwp와 docengine이 의존성으로 설치한 rea-hwp는 같은 커밋(b81523f, 0.2.22)이므로, 변수가 없을 때는 docengine과 같은 가상환경의 python을 쓰게 했다. 기계 경로 없이 저장소가 고정한 의존성 버전을 쓰고, 이 기계에서 측정하는 rea-hwp 버전도 그대로다.

### 3.2 같은 꼴을 더 찾은 곳

`git grep`으로 `/home/`을 찾아, 실행할 때 기본값으로 쓰이는 곳을 함께 고쳤다.

| 곳 | 고친 방식 | 커밋 |
|---|---|---|
| 시험 8개 파일의 `CORPUS = Path(os.environ.get("REA_HWP_CORPUS", <옛 경로>))` | 이미 있는 `tests/external_inputs.py`의 `corpus_root()`(변수가 없으면 없는 경로를 돌려주고, 말뭉치 표시가 있는 시험은 건너뜀)를 쓴다 | 7428032 |
| `test_req_eng_002_signature.py`의 docx·PDF 표본 폴더, `test_req_eng_008_pdf_picture_text.py`·`test_req_eng_030_ocr.py`의 OCR 모델 폴더 기본값 | `external_inputs.REPO` 기준 `data` 아래 경로. OCR 모델 폴더는 `DOCENGINE_OCR_MODEL_DIR`가 있으면 그대로 그것을 쓴다 | 7428032 |
| `viewer/tests/make_fixture.py`(viewer 시험의 고정 자료 생성) | `main`에서 `REA_HWP_CORPUS`를 읽고 없으면 멈춘다 | f6dbfed |
| `tools/m0/run_cpu_models.sh` | 도구 폴더는 스크립트 위치, 자료 폴더는 저장소 `data`로 잡고 없으면 멈춘다 | 556dcd0 |

시험 파일 변경은 경로 기본값만 바꿨고 단언·기대값·건너뛰기 조건은 그대로다. 이 기계에서는 옛 경로가 지금 사용자 폴더로 이어지고 worktree `data`가 같은 자료를 가리키므로 시험이 읽는 파일은 같다.

### 3.3 그대로 둔 곳

- `tools/m0/lo_docx_timing.py`의 `file:///home/lo/...`는 LibreOffice 컨테이너 안의 프로필 경로라 이 기계 경로가 아니다.
- 문서 안의 경로(`HANDOFF.md`, `corpus/manifest/README.md`의 예시, `docs/research`, `docs/night7`, `docs/specs`·`docs/m0`·`docs/mission`의 지난 측정 기록과 그 기록에 딸린 판정 스크립트)는 기본값이 아니라 과거 기록이므로 고치지 않았다. `docs/specs`·`docs/m0`·`docs/mission`만 세면 52개 파일 123줄이다.

## 4. 남은 문구

| 곳 | 전 | 후 | 커밋 |
|---|---|---|---|
| `src/docengine/cli.py` 평가 묶음 목록 오류 두 곳 | 「평가 묶음 목록 {manifest}이 없다.」 | 「평가 묶음 목록이 없다: {manifest}.」 | f3a6c8a |
| `src/docengine/review/__init__.py` Host 거절 | 「검토 서버는 Host {host!r}를 받지 않는다.」 | 「검토 서버가 받지 않는 Host다: {host!r}.」 | f3a6c8a |
| `src/docengine/engines/render/pages.py` `_PAGE_TOKEN` `#:` 설명 | 두 줄 | 한 줄. 리더를 따로 한 단어로 두는 이유(문서 글의 탭 자리, 문서 글의 점선과 맞춤)는 남겼다 | fefe0d9 |
| `docs/mission/tocchunk7.md` 4.2절 | 「새로 이은 칸 8,740개는 맞는 쪽을 가리켰다」 | 「새로 이은 칸 8,783개 가운데 8,740개는 맞는 쪽을, 43개는 틀린 쪽을 가리켰다」 | cee982b |

- 오류 문구 셋은 together6.md 「남은 것」에 적힌 곳이다. 값의 받침에 따라 조사가 틀리므로, review6이 고친 다른 문구와 같은 꼴로 값을 뒤에 두었다. 이 문구를 단언하는 시험은 없다.
- 8,783과 43은 tocchunk7 2라운드 검토 기록(`hide mission show tocchunk7 --mission mission-11`의 claude 검토 줄)에서 가져왔다. together6.md의 「남은 것」은 그 시점의 기록이라 고치지 않았다.

## 5. 출력 대조(H1·오피스 표본)

엔진 코드에서 바뀐 것은 `pages.py`의 주석 한 줄과 오류 문구 셋뿐이지만, 고치기 전 1c41354와 고친 뒤 cee982b의 사본으로 같은 표본을 채점해 대조했다. 대조 스크립트는 together7이 쓴 `compare_bench.py`(문서별 채점 값·임계값·잉크 비교)의 사본과, 결과 파일을 바이트로 비교하는 `byte_compare.py`다.

| 표본 | 명령 | 결과 |
|---|---|---|
| H1 앞 40건 | `REA_HWP_CORPUS=<말뭉치> PYTHONPATH=<사본>/src docengine bench --corpus h1 --engine docengine --jobs 2 --limit 40` | 두 커밋 모두 통과 37, 실패 3, 검사불가 0. 결과 파일 40개가 `render_seconds`·`engine`(그리기 시간과 엔진 표시)을 빼면 바이트로 같다. 문서별 채점 값 차이 0, 결과 차이 0, 잉크 값 같음(`h1-compare.out`) |
| H1 앞 40건 문서 모델 | `canon_dump.py`로 `api.parse` 결과를 `to_json`으로 씀 | 40개 모두 `engine_log.timings[].ms`(단계별 처리 시간)만 다르고 나머지는 같다(`canon-h1-compare.out`) |
| 오피스 앞 20건 | `REA_HWP_CORPUS=<worktree data> PYTHONPATH=<사본>/src docengine bench --corpus o-office --engine docengine --jobs 2 --limit 20` | 결과 파일 20개가 시간 필드를 빼면 바이트로 같다(`office-compare.out`). 채점 값은 19건이 같고, `govuk__UKGT_1.27.docx` 한 건은 cee982b 실행에서 채점이 900초 상한을 넘어 검사불가가 됐다 |
| H1 앞 40건(4bb5d43) | 위 H1 명령을 4bb5d43 사본으로 | 1c41354와 비교해 결과 파일 40개가 시간 필드를 빼면 같고, 채점 값·결과·잉크 차이 0(`h1-compare-4bb5d43.out`) |
| UKGT 채점만 다시 | `rescore_ukgt.py`: cee982b 실행이 쓴 UKGT 결과 파일을 그대로 넣고 cee982b 사본의 `score_document`로 채점만 다시 함 | 상태 fail, 채점 필드가 1c41354와 모두 같다(`ukgt-rescore-compare.out`) |

- UKGT는 1,867쪽 문서라 부하가 높으면 시간 상한에 걸린다. 측정하는 동안 1분 부하가 9.6~9.9였다. 처음에는 한 건짜리 목록으로 그리기부터 다시 했으나 LibreOffice가 시간 상한(종료 코드 124)에 걸려 그리기 실패가 났다(`ukgt-cee982b.log`). 그리기 결과는 오피스 실행에서 이미 1c41354와 같다고 확인했으므로, 채점 단계만 다시 돌렸다.
- cee982b 뒤의 커밋 둘 가운데 556dcd0은 셸 스크립트 하나만 바꿨다. 4bb5d43은 `rea_hwp_adapter.py`를 바꿨고 docengine 엔진의 러너 실행 함수(`run_runner`)가 같은 파일에 있으므로, H1 표본만 4bb5d43 사본으로 한 번 더 대조했다.
- 표본은 together7의 전체 측정(H1 548건, 오피스 112건)이 아니라 목록 앞쪽 일부다. 바뀐 엔진 코드가 주석과 오류 문구뿐이므로 전체를 다시 측정하지 않았다.
- 출력 파일은 모두 `data/bench/cleanup8/` 아래에 있다.

## 6. 시험

시험 환경 변수는 together7과 같다(말뭉치, LibreOffice Docker 이미지와 명령, 회사 3차 계약 JSON, KaTeX). 두 버전을 같은 `.venv`에서 차례로 돌렸고, 시작 전에 가용 메모리 6GB 이상을 기다렸다(`data/bench/cleanup8/pytest-both.sh`).

| 실행 | 커밋 | 결과 | 출력 |
|---|---|---|---|
| (가) `uv run --all-extras --python 3.12 pytest -q -rs -p no:cacheprovider` | 4bb5d43 | 2,813 통과, 실패 0, 건너뜀 0(35분 34초) | `pytest-3.12.out` |
| (나) `uv run --all-extras --python 3.13 pytest -q -rs -p no:cacheprovider` | 4bb5d43 | 2,813 통과, 실패 0, 건너뜀 0(38분 35초). 출력 첫 줄이 `Using CPython 3.13.18`이다 | `pytest-3.13.out` |
| (다) ruff·format·mypy(3.12, 3.13 각각) | 4bb5d43 | `ruff check src tests tools` 통과, `ruff format --check src tests tools` 350개 파일 그대로, `mypy src` 149개 파일 문제 없음. 같은 명령의 `python -V`가 3.12.16과 3.13.18이다 | `lint-4bb5d43-py3.12.out`, `lint-4bb5d43-py3.13.out` |
| (라) 계약 시험 두 파일, 3.13 | 1c41354 사본 / 8997c60 작업 폴더 | 2건 실패·33 통과 / 35 통과 | `contract-313-before.out`, `contract-313-after.out` |

- 시험 수는 together7의 2,810건에 이 노드가 더한 3건(2.3절)을 더한 값이다.
- (가) 실행에서는 3.12 가상환경이 이미 맞춰져 있어 uv가 파이썬 버전을 출력하지 않았다. 버전은 (다)의 같은 `uv run --python 3.12` 명령으로 확인했다.
- 첫 번째 두 실행(556dcd0)은 3.12·3.13 모두 2,811 통과, 2건 실패였다. 실패한 시험과 고친 내용은 3.1절에 적었다(`pytest-3.12-run1.out`, `pytest-3.13-run1.out`).
- 경고 1건은 together7과 같은 `starlette.testclient`의 httpx 사용 경고다.

## 7. 남은 것

- 문서 안의 옛 기계 경로(3.3절)는 지난 기록이라 고치지 않았다. `corpus/manifest/README.md`의 예시 경로처럼 지금 읽는 사람이 따라 칠 수 있는 곳은 따로 정리할 수 있다.
- `viewer/tests/make_fixture.py`는 이 노드 전부터 `ruff format` 기준과 한 곳(마지막 `print` 줄)이 다르다. 이 파일은 lint 대상 폴더(`src tests tools`) 밖이라 고치지 않았다.
- 오피스 표본의 UKGT는 부하 때문에 채점 단계만 따로 돌렸다(5절). 그리기부터 단독으로 다시 한 값은 얻지 못했다.
