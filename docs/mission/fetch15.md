# mission-9 fetch15 노드: OCR 모델 받기 명령과 오프라인 묶음 선택

docengine은 이미지 파일과 hwp 그림 속 글을 PP-OCRv5 ONNX 모델 두 파일로 읽는다. 엔진은 실행 중에 모델을 받지 않고 환경 변수 `DOCENGINE_OCR_MODEL_DIR`가 가리키는 폴더에서만 읽는다. 지금까지 모델을 받는 방법은 저장소의 `tools/fetch_ocr_models.py`뿐이었는데, 이 스크립트는 휠에 들어가지 않아 휠로 설치한 환경에서는 쓸 수 없었다. 이 노드는 받기 코드를 휠 안으로 옮겨 `docengine fetch-ocr-models <폴더>` 하위 명령을 만들고, 인터넷이 막힌 기계용 오프라인 묶음(`tools/build_offline_bundle.py`)에 모델을 함께 넣는 선택 옵션을 더했다. 회사(agent-w)의 기능 보강 요청 D4에 해당한다.

출발 커밋은 feat/001의 69c14d6이고 커밋은 다음과 같다.

| 커밋 | 종류 | 내용 |
|---|---|---|
| 9963704 | 동작 변경 | `docengine.engines.image.fetch_models`(받기 코드), `cli`의 `fetch-ocr-models`, `models.OCR_MODELS`, 모델이 없을 때 오류 안내, `tools/fetch_ocr_models.py`를 같은 명령의 진입점으로, 새 시험 10건, `docs/api/README.md` |
| fae4414 | 동작 변경 | `tools/build_offline_bundle.py --ocr-models`, 새 시험 6건 |
| 74765fa | 문서 | `README.md`, `docs/pilot.md`, `THIRD_PARTY.md`, 이 기록의 첫 버전 |
| 2835e95 | 동작 변경 | 1차 검토 결함 반영: 폴더를 만들거나 파일을 읽고 쓰다 난 오류를 네트워크 오류와 나눠 종료 코드 1로 끝냄, 새 시험 5건, 도움말, `docs/api/README.md` |
| (이 버전을 더한 커밋) | 문서 | `README.md`·`docs/pilot.md`의 실패 안내, 이 기록의 묶음 파일 수(17개를 11개로)와 파일 실패 설명 |

## 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| c1 설치된 휠만으로 `docengine fetch-ocr-models`가 두 ONNX 모델을 받아 SHA-256을 검증하고 불일치·끊김은 0이 아닌 종료 코드로 끝나며, 각 동작을 69c14d6에서 실패하는 시험이 지킨다 | 충족. fae4414로 빌드한 휠만 extras 없이 새 가상환경에 설치하고 실제로 두 모델을 받았으며, 해시가 고정값과 같았다. 불일치·끊김·HTTP 오류·연결 거부와 폴더를 만들거나 파일을 읽고 쓰지 못한 경우는 받다 만 파일 없이 종료 코드 1로 끝난다. 새 명령 시험 10건은 69c14d6에서 모두 단언 실패한다 | 아래 「받기 명령」「실제 받기」「시험」 |
| c2 오프라인 묶음의 모델 옵션을 끄면 묶음이 69c14d6과 같은 파일 목록이고 켜면 모델과 설치 안내가 들어가며, 전체 pytest·ruff·mypy가 통과한다 | 충족. 끈 묶음은 69c14d6 묶음과 파일 11개의 목록이 같고 `INSTALL.md`도 같다. 켠 묶음에는 모델 두 파일과 image extras wheel 6개가 더해지고 `SHA256SUMS`·`bundle.json`·`INSTALL.md`에 반영된다. 네트워크를 끊은 컨테이너에서 켠 묶음만으로 설치해 OCR이 돌았다. 전체 pytest·ruff·format·mypy 결과는 아래에 있다 | 아래 「오프라인 묶음」「전체 시험과 검사」 |

## 받기 명령

`docengine fetch-ocr-models <폴더>`는 `src/docengine/engines/image/models.py`에 고정한 두 파일(검출 `ch_PP-OCRv5_det_mobile.onnx`, 인식 `korean_PP-OCRv5_rec_mobile.onnx`, RapidOCR 모델 저장소 v3.10.0)을 차례로 받는다.

1. 폴더가 없으면 만든다. 같은 이름의 파일이 있고 SHA-256이 고정값과 같으면 받지 않는다. 해시가 다른 파일이 있으면 다시 받아 바꾼다.
2. `<이름>.part`에 받으면서 SHA-256을 함께 계산한다. 응답의 `Content-Length`보다 적게 받고 연결이 닫히면 「받는 중 연결이 끊겼다(받은 N / M 바이트)」로 실패한다. 파이썬 3.12의 `http.client`는 이 경우 예외 없이 짧은 본문을 돌려주므로 받은 바이트 수를 직접 비교한다.
3. SHA-256이 고정값과 다르면 받은 값과 고정값을 모두 적고 실패한다. 같으면 `.part`를 원래 이름으로 바꾼다.
4. 어떤 실패든 `.part`를 지우므로 폴더에는 받다 만 파일이 남지 않는다. 종료 코드는 1이고, 표준 오류에 원인과 다시 할 일을 적는다. 실패는 두 가지로 나눠 안내한다.
   - 네트워크 실패(`urlopen`과 응답 읽기에서 난 `OSError`·`HTTPException`, 연결 끊김): URL과 원인, 그리고 네트워크·`HTTPS_PROXY`를 확인한 뒤 다시 실행하거나, 받을 수 없는 기계라면 받은 폴더를 옮기라고 적는다. 해시가 계속 다르면 배포처 파일이 바뀐 것이므로 docengine을 올리라고 적는다.
   - 파일 실패(모델 폴더 만들기, `.part` 열기·쓰기·닫기, 제자리로 옮기기, 이미 있는 모델 파일 읽기에서 난 `OSError`): 무엇을 하지 못했는지와 그 경로, 원인을 적고, 폴더가 있고 쓸 수 있는지(권한·남은 공간), 같은 이름의 파일이나 폴더가 자리를 막고 있지 않은지 확인하거나 다른 폴더를 주라고 적는다. 네트워크 안내는 붙이지 않는다.
5. 성공하면 파일마다 「받음」 또는 「있음(해시 일치)」을 적고, 마지막 줄에 `DOCENGINE_OCR_MODEL_DIR=<폴더>`를 주면 OCR이 켜진다고 적는다. 도움말(`--help`)에도 이 변수와, OCR을 돌리려면 `image` extras가 필요하다는 것을 적었다.

종료 코드를 1로 둔 까닭은 명령줄의 3(`ParseError`, 문서 처리 실패)과 argparse의 2(사용법 오류)와 구분하기 위해서다. 이 명령은 `review`·`perf`처럼 REQ-API-020의 하위 명령 10개(`cli.SUBCOMMANDS`) 밖의 보조 명령이라 그 목록에 넣지 않았다.

받기 코드(`fetch_models.py`)는 표준 라이브러리(`urllib.request`, `hashlib`, `http.client`)와 `models.py`만 쓴다. 그래서 extras 없이 휠만 설치한 환경에서도 돈다. 저장소의 `tools/fetch_ocr_models.py`는 지우지 않고 `docengine.cli.main(["fetch-ocr-models", …])`을 부르는 진입점으로 바꿨다. 이 스크립트를 부르는 시험·도구는 없었고, 이름이 나오는 곳은 `models.py` 독스트링, `ocr.py`의 오류 안내, `THIRD_PARTY.md`, 지난 기록(`docs/specs`, `docs/mission`)이다. 앞의 셋은 새 명령으로 고쳤고 지난 기록은 그때의 사실이라 그대로 두었다.

`ocr.py`의 오류 안내 두 가지(모델 파일이 없음, 해시가 다름)는 `docengine fetch-ocr-models <폴더>로 받는다`로 바꿨다. 이 안내는 `DOCENGINE_OCR_MODEL_DIR`를 주었는데 폴더에 맞는 파일이 없을 때만 나온다. 변수를 주지 않은 기본 경우의 오류 문구(「DOCENGINE_OCR_MODEL_DIR에 OCR 모델 폴더를 지정하지 않았다」)는 그대로다.

## 실제 받기

fae4414를 `git archive`로 풀어 `uv build --wheel`로 휠을 만들고, 새 가상환경(CPython 3.12.16)에 그 휠만 설치했다. 설치된 패키지는 `docengine 0.0.1` 하나다(필수 의존 없음). 그 환경의 `docengine fetch-ocr-models <폴더>`를 루트 폴더에서 실행했다(checkout의 소스를 읽지 않게 하려고).

| 파일 | 바이트 | 받은 파일의 SHA-256 | `models.py` 고정값과 |
|---|---|---|---|
| `ch_PP-OCRv5_det_mobile.onnx` | 4,819,576 | `4d97c44a…c6ae78ae` | 같음 |
| `korean_PP-OCRv5_rec_mobile.onnx` | 13,488,748 | `cd6e2ea5…25773c9b` | 같음 |

첫 실행은 종료 코드 0으로 두 파일 모두 「받음」이었고 4.3초 걸렸다. 같은 폴더로 다시 실행하면 두 파일 모두 「있음(해시 일치)」이고 받지 않았다. 근거는 작업 폴더의 `data/bench/fetch15/real-fetch-1.txt`, `real-fetch-2.txt`, `sha256-models-wheel.txt`다(측정 자료라 저장소에는 넣지 않았다).

## 오프라인 묶음

`tools/build_offline_bundle.py --ocr-models`를 주면 다음이 바뀐다. 주지 않으면 묶음은 69c14d6과 같다.

- extras에 `image`(numpy·onnxruntime·pillow)를 더한다. OCR은 이 셋이 있어야 돈다(`pyproject.toml`의 `image` extras, `ocr.py`의 import). 그래서 `image`가 요구하는 glibc 2.28보다 낮은 `--glibc`를 주면 아무것도 받기 전에 실패한다.
- `--ref` 커밋의 `models.py`를 `git show`로 읽어 그 커밋이 고정한 두 모델을 받기 명령과 같은 코드로 받아 `ocr-models/`에 넣는다. 묶음의 docengine wheel은 자기 `models.py`의 SHA-256으로 모델을 대조하므로, 실행한 checkout이 아니라 `--ref` 커밋의 값을 쓴다. 받기에 실패하면 종료 코드 1이다.
- `SHA256SUMS`는 묶음 안 모든 파일을 적으므로 모델 두 파일도 들어간다. `bundle.json`에는 `ocr_models`(폴더, 환경 변수 이름, 파일마다 묶음 안 경로·URL·SHA-256·바이트 수)가 더해진다. `INSTALL.md`에는 4단계로 `export DOCENGINE_OCR_MODEL_DIR="$(pwd)/ocr-models"`와, 이 변수를 주면 그림이 든 hwp의 출력이 비교 기준과 달라질 수 있으니 3단계 비교는 변수 없이 하라는 안내가 더해진다.

### 켜고 끈 묶음 비교

도구는 자기 checkout에서 `git archive`를 실행하므로 worktree 안의 `data/` 아래 사본에서는 빈 tar가 나온다(첫 시도가 이것으로 실패했다). 그래서 worktree를 로컬로 clone한 폴더에서 커밋을 바꿔 가며 세 묶음을 만들었다.

| 묶음 | 명령 | 결과 |
|---|---|---|
| 69c14d6 | 69c14d6을 checkout하고 `build_offline_bundle.py --out <새 폴더> --ref 69c14d6` | wheel 6개, 7,363,740 바이트, extras hwp |
| 끔 | fae4414를 checkout하고 `--ref fae4414` | wheel 6개, 7,366,524 바이트, extras hwp |
| 켬 | fae4414에서 `--ref fae4414 --ocr-models` | wheel 12개, 55,499,177 바이트, extras hwp,image, OCR 모델 2개 18,308,324 바이트 |

- 69c14d6과 끈 묶음: 파일 11개(`bundle.json`, `compat_digest.py`, `INSTALL.md`, `requirements.txt`, `SHA256SUMS`, `wheelhouse/`의 wheel 6개)의 목록이 같다(`diff` 빈 출력). 켠 묶음은 19개다. `INSTALL.md`는 바이트까지 같다. 내용이 다른 파일은 docengine wheel과, 그 해시를 적은 `requirements.txt`·`bundle.json`·`SHA256SUMS` 넷이다. docengine wheel은 커밋이 달라 당연히 다르다. `bundle.json`의 키 목록은 같고, docengine을 뺀 wheel 다섯 개의 항목도 같다.
- 끈 묶음과 켠 묶음: 켠 쪽에 `ocr-models/` 두 파일과 wheel 여섯 개(flatbuffers, numpy, onnxruntime, packaging, pillow, protobuf)가 더해졌다. `sha256sum -c SHA256SUMS`는 18줄 모두 OK이고, `requirements.txt` 첫 줄은 `docengine[hwp,image]==0.0.1`이다.

### 네트워크 없는 설치와 OCR

켠 묶음을 `docker run --network none`인 python:3.12-slim 컨테이너에 읽기 전용으로 붙이고 `INSTALL.md` 순서대로 했다. `sha256sum -c`는 18줄 모두 OK였고, `pip install --no-index --find-links wheelhouse --require-hashes -r requirements.txt`가 성공했다. 직접 그린 PNG(흰 바탕에 「HELLO WORLD」, 「OCR 2026」 두 줄)를 `docengine md`로 읽었다.

| 조건 | 결과 |
|---|---|
| `DOCENGINE_OCR_MODEL_DIR` 없음 | 종료 코드 3, `{"code": "MISSING_COMPONENT", "message": "DOCENGINE_OCR_MODEL_DIR에 OCR 모델 폴더를 지정하지 않았다"}`(69c14d6과 같은 문구) |
| `DOCENGINE_OCR_MODEL_DIR="$(pwd)/ocr-models"` | 종료 코드 0, 본문 「HELLO WORLD」, 「OCR 2026」 |

근거는 작업 폴더의 `data/bench/fetch15/offline-run/log.txt`와 `sha.txt`다.

## 기본 동작 불변

69c14d6에서 바뀐 `src` 파일은 `cli.py`(새 하위 명령), `engines/image/fetch_models.py`(새 파일), `engines/image/models.py`(`OCR_MODELS` 상수와 독스트링), `engines/image/ocr.py`(모델 폴더를 주었는데 파일이 없거나 해시가 다를 때의 오류 문구)뿐이다. 문서를 읽는 경로는 바뀌지 않았다. 확인한 것은 다음과 같다.

| 확인 | 결과 |
|---|---|
| `tools/check_compat.py names` | 통과 31, 결함 0. 69c14d6 출력과 같다 |
| `tools/check_compat.py signatures --reference-json <계약 JSON>` | 통과 30, 결함 0, 검사불가 0. 69c14d6 출력과 같다 |
| `tools/check_compat.py shapes`(표본 `public/law_17649223.hwp`) | 표본 구조 차이 15, 비교하지 못한 항목 0. 69c14d6 출력과 한 줄도 다르지 않다 |
| `tools/compat_digest.py`(공개 hwp 두 건, `DOCENGINE_OCR_MODEL_DIR` 없음) | 69c14d6과 fae4414의 출력 여섯 줄이 같다 |

H1·parse-gold·오피스 측정은 문서를 읽는 코드가 바뀌지 않아 다시 하지 않았다.

## 시험

새 시험은 네트워크를 쓰지 않는다. `tests/unit/test_fetch_ocr_models.py`는 `127.0.0.1`의 임의 포트에 띄운 HTTP 서버와 `models.OCR_MODELS`를 시험용 URL로 바꾼 값으로 명령(`cli.main`)을 돌린다. `tests/unit/test_build_offline_bundle.py`에 더한 시험은 `file://` URL로 받는다. 저장소에는 실제 네트워크를 쓰는 시험용 표시가 없어서 새 건너뛰기 표시를 만들지 않고, 실제 받기는 위 「실제 받기」에서 한 번 손으로 했다.

| 시험 | 확인하는 동작 | 69c14d6에서 |
|---|---|---|
| `test_fetch_writes_both_models_and_names_the_env_var` | 두 파일을 받아 내용이 같고 폴더에 다른 파일이 없으며 출력에 `DOCENGINE_OCR_MODEL_DIR=<폴더>`가 있다 | 실패(`assert 2 == 0`) |
| `test_models_whose_hash_already_matches_are_not_downloaded_again` | 해시가 맞는 파일은 요청하지 않고 틀린 파일만 다시 받으며, 두 번째 실행은 요청이 없다 | 실패(`assert 2 == 0`) |
| `test_hash_mismatch_exits_nonzero_and_leaves_no_file` | 종료 코드 1, 폴더가 비어 있고, 오류에 받은 값과 고정값이 있다 | 실패(`assert 2 == 1`) |
| `test_transfer_cut_short_exits_nonzero_and_leaves_no_file` | `Content-Length`보다 짧게 끊긴 응답이 종료 코드 1, 빈 폴더, 「연결이 끊겼다(받은 7 / 1007 바이트」 | 실패(`assert 2 == 1`) |
| `test_http_error_exits_nonzero_with_the_url_and_what_to_do` | 404가 종료 코드 1이고 오류에 URL·404·`HTTPS_PROXY`가 있다 | 실패(`assert 2 == 1`) |
| `test_unreachable_server_exits_nonzero_with_what_to_do` | 닫힌 포트가 종료 코드 1이고 다시 할 일이 적혀 있다 | 실패(`assert 2 == 1`) |
| `test_fixed_models_are_the_two_pp_ocrv5_files_the_engine_reads` | `OCR_MODELS`가 엔진이 읽는 두 파일이고 URL이 https이며 파일 이름으로 끝난다 | 실패(`None == (…)`) |
| `test_help_says_the_folder_goes_to_docengine_ocr_model_dir` | 도움말에 `DOCENGINE_OCR_MODEL_DIR`가 있다 | 실패(`SystemExit(2)`의 코드가 0이 아님) |
| `test_command_runs_without_any_extras_installed` | numpy·onnxruntime·PIL·rea_hwp 등 extras 모듈의 import를 막은 프로세스에서도 명령이 돈다 | 실패(종료 코드 2, 「invalid choice」) |
| `test_tools_script_runs_the_same_command` | `tools/fetch_ocr_models.py`가 같은 명령의 도움말을 낸다 | 실패(옛 스크립트의 사용법) |
| `test_folder_path_that_is_a_regular_file_exits_with_a_file_error` | 폴더 자리에 일반 파일이 있으면 종료 코드 1, 오류에 그 경로와 파일 안내가 있고 네트워크 안내가 없으며, 파일은 그대로이고 요청이 없다 | 74765fa에서 실패(처리하지 않은 `FileExistsError`) |
| `test_folder_under_a_read_only_parent_exits_with_a_file_error` | 상위 폴더가 0555면 같은 결과이고 아무것도 만들지 않으며 요청이 없다 | 74765fa에서 실패(처리하지 않은 `PermissionError`) |
| `test_directory_in_the_model_file_place_exits_with_a_file_error_and_leaves_no_part` | 모델 파일 자리에 같은 이름의 폴더가 있으면 종료 코드 1, `.part`가 남지 않고 그 폴더는 그대로다 | 74765fa에서 실패(처리하지 않은 `IsADirectoryError`) |
| `test_read_only_model_folder_exits_with_a_file_error_not_a_network_hint` | 모델 폴더가 0555면 `.part` 경로와 파일 안내가 나오고 `HTTPS_PROXY` 안내는 나오지 않는다 | 74765fa에서 실패(네트워크 안내가 나옴) |
| `test_unreadable_existing_model_exits_with_a_file_error` | 이미 있는 모델 파일을 읽지 못하면 종료 코드 1이고 요청이 없다 | 74765fa에서 실패(처리하지 않은 `PermissionError`) |
| `test_ocr_models_option_adds_the_image_extra` | `--ocr-models --glibc 2.17`이 image extras 패키지 이름을 밝히며 종료 코드 1로 끝나고 출력 폴더를 만들지 않는다 | 실패(argparse 종료 코드 2) |
| `test_bundled_ocr_models_go_to_their_folder_and_into_the_hash_list` | 모델이 `ocr-models/`에 들어가고, `bundle.json` 항목과 `SHA256SUMS` 줄이 기대값과 같다 | 함수가 없어 `AttributeError` |
| `test_bundled_ocr_model_with_a_different_hash_fails_and_leaves_nothing` | 해시가 다르면 `BundleFailed`이고 폴더가 비어 있다 | 함수가 없어 `AttributeError` |
| `test_bundled_ocr_models_follow_the_ref_commit` | `--ref` 커밋의 `models.py`에서 두 모델을 순서대로 읽는다 | 함수가 없어 `AttributeError` |
| `test_install_guide_with_ocr_models_sets_docengine_ocr_model_dir_to_the_bundled_folder` | 켠 안내에 `export DOCENGINE_OCR_MODEL_DIR="$(pwd)/ocr-models"`가 있다 | 인자 수가 맞지 않아 `TypeError` |
| `test_install_guide_without_ocr_models_says_nothing_about_them` | 끈 안내에 OCR이 나오지 않는다(바뀌지 않아야 하는 동작이라 69c14d6에서도 통과한다) | 통과 |

뒤의 다섯 건(1차 검토에 더함)은 74765fa 사본에 이 시험 파일만 넣어 돌렸고, 다섯 건 모두 단언 실패였다. 시험 도우미 `fetch`는 처리하지 않은 `OSError`를 「처리하지 않은 <예외 이름>」이라는 값으로 돌려주므로, traceback으로 끝나던 출발 코드에서도 종료 코드 비교의 단언 실패로 나타난다. 권한 시험은 폴더를 0555(파일은 0000)로 바꾸고, 바꾼 뒤에도 쓰기나 읽기가 되는 환경(root, Windows)에서는 같은 자리의 열기와 폴더 만들기를 `PermissionError`로 막는다. 그래서 건너뛰기 표시 없이 어느 환경에서든 같은 동작을 본다. 이 대체 경로는 docker 컨테이너(python:3.12-slim, 네트워크 없음)를 root로 띄워 확인했다. 그 안에서는 0555 폴더에 실제로 쓸 수 있었고, 시험 15건이 모두 통과했다.

`AttributeError`·`TypeError`로 끝난 네 시험은 단언 실패가 아니므로, fae4414의 사본에서 핵심 분기를 하나씩 깨고 새 시험이 실패하는지 따로 확인했다.

| 깬 곳 | 실패한 시험 |
|---|---|
| 해시 대조 조건을 거짓으로 | 해시 불일치 시험 두 건(명령·묶음) |
| 이미 있는 파일 건너뛰기를 거짓으로 | `…_not_downloaded_again` |
| 끊김 판정을 거짓으로 | `test_transfer_cut_short_…` |
| 안내의 OCR 절을 뺌 | `test_install_guide_with_ocr_models_…` |
| `--ocr-models`가 image extras를 더하지 않게 | `test_ocr_models_option_adds_the_image_extra` |
| `--ref` 모델 목록을 인식 모델 하나로 | `test_bundled_ocr_models_follow_the_ref_commit` |

다만 `test_bundled_ocr_models_follow_the_ref_commit`은 HEAD를 `--ref`로 쓰고, 지금까지 `models.py`의 고정값이 바뀐 커밋이 없어서 checkout의 값을 써도 통과한다. `--ref`와 checkout의 고정값이 다를 때 `--ref` 쪽을 고르는지는 이 시험으로 가르지 못한다.

`test_ocr_models_option_adds_the_image_extra`의 처음 단언은 실패한 패키지를 onnxruntime으로 적었는데, uv.lock 순서에서 glibc 2.17용 wheel이 없는 첫 image 패키지는 numpy였다. 기대가 틀렸으므로 「image extras의 세 패키지 가운데 하나」로 고쳤다.

## 전체 시험과 검사

| 검사 | 결과 | 명령 |
|---|---|---|
| (가) 전체 pytest, Python 3.12(말뭉치·LibreOffice·계약 JSON·KaTeX 있음) | 3,279 통과, 실패 0, 건너뜀 0(39분 17초). together14의 3,263건에 새 시험 16건을 더한 수다. 경고 1건은 이번에 건드리지 않은 `test_req_srv_023_streaming.py`의 starlette `TestClient` 사용 중단 경고다 | 시험 환경 변수와 `TMPDIR=<worktree>/data/tmp`를 주고 `uv run --python 3.12 pytest -q -rs -p no:cacheprovider`(작업 트리는 fae4414에 이 기록의 문서 변경만 더한 상태) |
| ruff | `ruff check src tests tools` 통과, `ruff format --check src tests tools` 377개 파일 그대로 | `uv run ruff check src tests tools`, `uv run ruff format --check src tests tools` |
| mypy | `mypy src` 155개 파일 문제 없음, `mypy tools/build_offline_bundle.py tools/fetch_ocr_models.py` 문제 없음 | `uv run mypy src` 등 |

새 시험과 바뀐 코드는 운영체제를 가리지 않는다. 받기 코드는 표준 라이브러리만 쓰고, 시험은 `127.0.0.1` 서버와 `file://` URL만 쓴다. 오프라인 묶음과 `INSTALL.md`의 셸 명령은 원래 리눅스 x86_64 대상이다.

## 공개 점검

69c14d6에서 작업 트리까지 더한 줄 659줄과 커밋 메시지 21줄을 회사 자료 34개 파일과 대조했다(together14·engproc14 노드가 쓴 점검 스크립트 사본). 한글 10자 이상 13자 창 겹침, 사내 경로, 이 기계 절대 경로, 깊은 상대 경로, docparse 소스 위치, 회사 자료의 커밋 값은 모두 0건이다. 회사 자료의 밑줄·점 식별자와 밑줄로 시작하는 비공개 이름 가운데 새로 들어온 것도 0건이다. 32자 겹침은 3건이다. 이 기록의 `tools/check_compat.py signatures --reference-json` 명령, 시험의 `with tempfile.TemporaryDirectory() as` 코드, 9963704 커밋 메시지의 「tools/fetch_ocr_models.py는 휠에 없」이다. 앞의 둘은 일반 명령과 코드다. 셋째는 이 저장소 도구 파일에 관한 사실을 적은 문장이고 회사 글을 옮긴 것은 아니지만, 커밋 메시지라 이력을 고치지 않고 그대로 두었다.

## 범위 밖 영향

- `DOCENGINE_OCR_MODEL_DIR`를 주었는데 폴더에 모델이 없거나 해시가 다를 때의 `MISSING_COMPONENT` 오류 문구가 바뀌었다. 이 문구는 이미지 파일을 읽을 때의 오류 메시지(명령줄 표준 오류의 JSON 등)로 나간다. hwp 그림 OCR(`picture_ocr.py`)과 pdf OCR 경로(`ocr_route.py`)는 이 오류를 받아도 문구를 출력에 쓰지 않으므로 그 설정에서도 출력이 같다. 변수를 주지 않은 기본 경우와 모델이 맞는 경우의 출력은 바뀌지 않는다.
- `tools/build_offline_bundle.py`가 `docengine`을 import한다(받기 코드를 함께 쓰려고). 이 도구는 원래 checkout에서 `uv run`으로 돌리므로 쓰는 방법은 같다.

## 확인하지 못한 것

- 회사 운영 기계와 회사 내부망에서의 받기와 묶음 설치는 확인하지 못했다. modelscope.cn 접속은 이 기계에서만 확인했다.
- 느린 망에서 받기 시간 상한(120초, 응답이 멈출 때 끝내려는 값)이 맞는지는 재지 못했다.
- 모델 가중치의 라이선스는 여전히 확인하지 못했다(`THIRD_PARTY.md`).
- 켠 묶음의 오프라인 설치는 glibc 2.41인 python:3.12-slim 하나에서만 했다. glibc 2.28 이미지에서는 하지 않았다.
- `--ref`와 checkout의 모델 고정값이 다를 때의 동작은 시험으로 가르지 못했다(위 「시험」).
- 받는 도중 디스크가 차서 `.part` 쓰기가 실패하는 경우는 시험으로 만들지 못했다. 코드에서는 열기·쓰기·닫기의 `OSError`를 같은 자리에서 파일 실패로 바꾸지만, 실제로 확인한 것은 열기 실패(0555 폴더)뿐이다.
