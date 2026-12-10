# mission-5 pilotdoc14 노드: 시범 운영 안내와 명령 따라 하기

docparse 0.4.0과 rea-hwp로 hwp를 읽는 서비스가 의존 패키지만 바꿔 docengine으로 시범 운영을 하고, 문제가 있으면 원래 버전으로 돌아가는 순서를 `docs/pilot.md`에 적었다. 이 기록은 그 문서의 근거와, 문서의 명령을 네트워크 없는 깨끗한 컨테이너에서 따라 한 결과를 남긴다. 코드는 고치지 않았다.

출발 커밋은 f606b80이다.

| 커밋 | 종류 | 내용 |
|---|---|---|
| 8ebb7f4 | 문서 | `docs/pilot.md`, README 「인터넷 없이 설치」의 안내 한 문장, 이 기록 |
| c231d61 | 문서 | 교차 검토에서 사실 오류로 판정된 `docs/pilot.md`의 형식별 예외(3.2·3.3절), 오류 문구(3.3·5.1절), 2.1→2.4절 파일 옮기기, 2.5·5.5절의 파이썬 경로, 4.2절 서식 보기의 추론 표시를 고쳤다 |
| (이 기록) | 문서 | 고친 명령을 컨테이너에서 처음부터 다시 따라 한 결과(「다시 따라 한 결과」 「형식별 예외」), 경로 수 정정, 3.3절 줄 참조 정정 |

## 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| c1: docs/pilot.md에 들여오기·바꾸는 것과 바꾸지 않는 것·되돌리기·점검표·알려진 한계가 근거와 함께 있고, 회사 자료의 문장·경로·이름이 없다 | 다섯 부분을 2~6절에 두고, 사실마다 코드 위치·대응표 절·이 기록의 측정을 붙였다. 서비스 이름과 사내 경로는 「서비스」「서비스의 설치 묶음」으로 썼다. 공개 점검(회사 자료와 32자 겹침, 한글 13자 창 겹침, 사내 경로·이 기계 절대 경로·깊은 상대 경로, 회사 자료 식별자)에서 걸린 것은 아래 「공개 점검」에 있다 | 아래 「근거」「공개 점검」 |
| c2: 문서의 명령을 깨끗한 환경에서 따라 한 결과가 docs/mission/pilotdoc14.md에 있고, 문서의 경로·링크가 모두 실제로 있다 | `docker run --network none python:3.12-slim`에서 묶음 확인·설치·출력 해시 비교·버전 확인·요소와 청크 뽑기·서비스 묶음 바꿔 끼우기·되돌리기를 문서 명령 그대로 따라 했다. 되돌리기에서 원래 docparse 0.4.0과 rea-hwp 0.2.13 wheel은 없어 가짜 docparse wheel로 대신했다. c231d61로 만든 묶음으로 고친 문서의 명령을 처음부터 다시 따라 했다(2.1 비교 기준과 묶음 폴더에 넣기, 2.2 해시, 2.3 가·나, 2.4, 2.5, 3.2·3.3 형식별 예외, 5.5, 4.1 2~4단계). 문서의 링크 3개, 저장소 경로 15개, 대응표 절 이름 15개, 이 기록의 절 이름 4개가 모두 있다 | 아래 「다시 따라 한 결과」「형식별 예외」「따라 한 결과」「경로와 링크」 |

## 근거

문서에 적은 사실의 근거는 다음과 같다. 회사 대조 결과는 `docs/compat/mapping.md`에 이미 옮겨 둔 결론만 썼다.

| 사실 | 근거 |
|---|---|
| docengine wheel에 필수 의존 패키지가 없고 최상위 패키지가 `docengine`·`docparse`다 | 이번에 만든 wheel의 METADATA(`Requires-Dist`가 모두 extras 조건)와 zip 목록, `pyproject.toml`의 `dependencies = []`·`module-name` |
| rea-hwp 0.2.13과 0.2.22의 필수 의존 패키지가 같다 | rea-hwp 공개 저장소의 `pyproject.toml`: 0.2.13(ac6afc7)과 0.2.22(b81523f) 모두 `cryptography>=50.0.0`, `olefile>=0.47` |
| 버전 문자열 `0.4.0`, `OUTPUT_VERSION`, import 전에는 메타데이터가 없음 | `src/docparse/_distribution.py`, `src/docparse/meta.py`, 아래 따라 한 결과 |
| 문서마다 spawn 자식 프로세스, 주소 공간 상한 6,144MiB(hwp 5.0)·2,048MiB(기본), 처리 시간 240초 | `src/docengine/engines/worker.py`, `src/docengine/engines/limits.py` |
| 오류 번역과 확장자 표 | `src/docparse/extractors/select.py`(`translate_parse_error`, `_KINDS_BY_SUFFIX`) |
| 서식 보기 `format` 검사 | `src/docparse/render_rea.py`의 `render_rea_page_html`, 아래 따라 한 결과 |
| 경고 문구와 로거 | `src/docparse/_gap.py`, `src/docparse/assemble.py`, `src/docparse/_table_look.py` |
| 쪽 수 9 대 4, 쪽이 채워진 청크, 제목 수 차이, 확인할 것 | `docs/compat/mapping.md`의 각 절 |

## 따라 한 결과

### 환경

모든 실행은 이 worktree의 커밋 f606b80에서 만든 hwp 묶음으로 했다. 컨테이너는 `docker run --rm --network none --user <uid>:<gid> -e HOME=/work`로 띄우고 입력 폴더를 읽기 전용으로 붙였다.

| 항목 | 값 |
|---|---|
| 이미지 | python:3.12-slim(Debian GNU/Linux 13, glibc 2.41, Python 3.12.16, pip 25.0.1) |
| 네트워크 | 컨테이너 안에서 `https://pypi.org/simple/` 요청이 실패했다 |
| 묶음 | `uv run python tools/build_offline_bundle.py --out data/bench/pilotdoc14/bundle-hwp`, 종료 코드 0, wheel 6개 7,348,245바이트(docengine 0.0.1 wheel 1,385,317바이트, rea-hwp 0.2.22) |
| 확인 스크립트 | `data/bench/pilotdoc14/container_check.sh`(run1), `container_check2.sh`(run1 환경 재사용), `container_doc_commands.sh`·`container_doc_55.sh`(run2, 문서 명령을 글자 그대로) |
| 기록 | `data/bench/pilotdoc14/run1/log.txt`, `run1/log2.txt`, `run2/log.txt`, `run2/log-55.txt` |

`data/`는 저장소에서 무시하는 폴더라 위 파일은 커밋하지 않았다.

### 표본

표본 파일은 저장소에 넣지 않았다.

| 표본 | 출처·라이선스 | 바이트 | 쓴 곳 |
|---|---|---|---|
| `156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp`(측정 폴더에서는 `rhwp-export-2024-05.hwp`) | rhwp 저장소 samples, MIT(저장소 라이선스, 문서 개별 권리는 확인하지 못함), `corpus/manifest/h1.csv` | 418,816 | 출력 해시, 요소·청크 뽑기 |
| `kr_156369128_189359172.hwp` | 정책브리핑 공개 보도자료(이용 조건 확인하지 못함), `corpus/manifest/h1.csv` | 269,824 | 출력 해시, 요소·청크 뽑기, 서식 보기, 보호 없는 스크립트 |
| `law_17649223.hwp` | 법제처 국가법령정보센터 별표서식(저작권법 제7조), `corpus/manifest/h1.csv` | 17,408 | 보호 없는 스크립트(작은 입력) |
| `law_18543285.pdf` | 같은 서식의 참고 PDF, `corpus/manifest/h1.csv`의 reference_pdf | 34,253 | hwp 밖 형식 |
| `multicolumns.hwpx` | hwpjs 저장소 시험 파일, MIT, `corpus/manifest/parse-gold.csv` | 13,958 | hwp 밖 형식 |

### 문서 절별 결과

| 문서 절 | 따라 한 것 | 결과 |
|---|---|---|
| 2.1 묶음 만들기 | 이 worktree에서 `build_offline_bundle.py --out`(clone 단계는 이 worktree로 대신함) | 종료 코드 0, 묶음 구성 6개 항목이 문서 표와 같다 |
| 2.1 비교 기준 | `uv run python tools/compat_digest.py 표본1.hwp 표본2.hwp > dev-digest.txt` | `data/bench/pilotdoc14/dev-digest-doc.txt`. 그때 문서에는 이 파일과 표본을 설치 기계로 옮기는 단계가 없어 확인 스크립트가 따로 복사했다. c231d61에서 2.1절에 묶음 폴더로 넣는 단계를 더했다(「다시 따라 한 결과」) |
| 2.2 해시 확인 | `sha256sum -c SHA256SUMS` | 10줄 모두 OK, 종료 코드 0 |
| 2.3 가 설치 | `python3.12 -m venv .venv`, `pip install --no-index --find-links wheelhouse --require-hashes -r requirements.txt` | 6개 설치, 종료 코드 0. run1에서 pip 설치 1.72초(한 번 잰 값) |
| 2.4 출력 확인 | `compat_digest.py` 뒤 `diff dev-digest.txt offline-digest.txt` | 「같음」. 두 문서의 `build_document`·`read_table_grid`·`chunk_document` 해시 6개가 개발 환경과 같다(run1, run2 모두) |
| 2.5 버전 | 문서의 한 줄 명령 | `0.4.0 0.0.1 0.2.22` |
| 2.5 import 전 버전 | import 전 `importlib.metadata.version("docparse")`, `pip show docparse` | import 전 `PackageNotFoundError`, import 뒤 `0.4.0`, `pip show docparse`는 「Package(s) not found」와 종료 코드 1 |
| 2.5 엔진 프로세스 | 아래 「엔진 프로세스」 | 작은 입력은 `ENGINE_CRASH`, 큰 입력은 멈춤 |
| 2.3 나 서비스 묶음 | 가짜 docparse 0.4.0이 깔린 가상환경에서 `pip uninstall -y docparse` 뒤 `pip install --no-index --find-links <wheel 폴더> docengine==0.0.1 rea-hwp==0.2.22` | 의존 패키지는 「already satisfied」, docengine·rea-hwp 둘만 설치. 출력 해시가 개발 환경과 같고 가짜에만 있던 모듈 파일이 남지 않았다 |
| 2.3 나 덮어쓰기 | 가짜 docparse를 지우지 않고 같은 명령 | 아래 「설치 순서」 |
| 3.3 hwp 밖 형식 | `build_document`에 pdf와 hwpx, `source_kind_of`에 `a.hwpx`·`a.docx`·`a.hwp` | pdf는 `FormatNotInstalledError`(`unsupported_format`, 「pdf 형식의 주 엔진이 설치되지 않았다」), hwpx는 성공(요소 2개). `source_kind_of`는 hwpx·docx에 `UnknownFormatError`(`unsupported_format`), hwp에 `hwp`. pptx·xlsx는 이때 넣지 않았다. 형식 전체는 「형식별 예외」 |
| 3.3 엔진 제목 | 보도자료를 `DOCPARSE_ENGINE_HEADINGS` 0과 1로 | 제목 0개와 1개, 요소는 둘 다 26개 |
| 3.4 서식 보기 | 보도자료 `build_rea_layout`, JSON으로 저장했다 읽은 dict로 `render_rea_page_html` | `format` 2, `docparse_version` `0.4.0`, `rea_hwp_version` `0.2.22`, 3쪽. 저장 뒤 쪽 HTML 3개. `format` 1·3·문자열 `"2"`는 `VersionMismatchError(값, '2')`, `format` 키가 없는 dict는 쪽 HTML 3개 |
| 4.1 되돌리기 2단계 | `pip uninstall -y docengine rea-hwp`, `python -c "import docparse"` | `ModuleNotFoundError: No module named 'docparse'`, site-packages에 docparse·docengine·rea 흔적 없음 |
| 4.1 되돌리기 3·4단계 | 가짜 docparse 0.4.0 설치 뒤 문서의 버전 명령 | `docparse` 0.4.0은 import 없이 답하고 `pip show docparse`에 나온다. rea-hwp 0.2.13 wheel이 없어 `rea-hwp` 버전 조회는 `PackageNotFoundError`였다. 원래 버전 설치는 확인하지 못했다 |
| 5.1 경고 로그 | `DOCPARSE_ENGINE_HEADINGS=yes`로 `build_document` | 로거 `docparse.extractors.hwp.extract`에 WARNING 「DOCPARSE_ENGINE_HEADINGS 값은 0이나 1이어야 합니다(지금 'yes'). …」 한 줄 |
| 5.5 요소·청크 출력 | 문서의 스크립트를 문서 본문에서 그대로 뽑아(`doc_snippet.sh`) 묶음 폴더에서 실행 | 종료 코드 0. `elements.jsonl`(26줄), `chunks-markdown.jsonl`·`chunks-plain.jsonl`(2줄씩), `render_text.txt`, 빈 `warnings.log`, `summary.json`. run1에서 같은 스크립트로 수출입 현황도 뽑았다(요소 173, 청크 38개씩, 마지막 쪽 19) |

### 처리 시간

`dump_compat.py`의 `summary.json`에 적힌 `build_document` 한 번의 시간이다. 기계를 다른 작업과 같이 쓰는 중에 한 번씩 쟀다.

| 표본 | 실행 | 초 |
|---|---|---|
| 보도자료(3쪽) | run1 | 0.73 |
| 보도자료(3쪽) | run2 | 1.04 |
| 수출입 현황(마지막 요소 쪽 19) | run1 | 2.6 |

### 엔진 프로세스

호환 계층은 문서마다 spawn 방식의 자식 프로세스를 띄운다. 주 모듈을 다시 읽을 수 없거나, 다시 읽을 때 `build_document`를 또 부르는 스크립트에서 무엇이 일어나는지 봤다.

| 경우 | 입력 | 결과 | 근거 |
|---|---|---|---|
| 표준 입력 스크립트(`python - <<'PY'`) | 보도자료 269,824바이트 | 자식이 `<stdin>` 파일을 찾지 못해 `FileNotFoundError`로 끝나고, 부모는 293초 동안 끝나지 않았다. 부모의 대기 위치(`wchan`)는 `anon_pipe_write`였다. 개발 기계에서 직접 실행했고 프로세스를 끝내 멈췄다 | 개발 기계에서 직접 실행한 출력(기록 파일로 남기지 않음) |
| `__main__` 보호가 없는 스크립트 | 보도자료 269,824바이트 | 자식이 주 모듈을 다시 실행하다 `RuntimeError`(bootstrapping phase)로 끝나고, 부모는 `timeout 120`에 끊길 때까지 끝나지 않았다(종료 코드 124). 개발 기계와 run1 컨테이너 모두 같았다 | `run1/log.txt` 「__main__ 보호가 없는 스크립트」 |
| 같은 스크립트 | 법령 서식 17,408바이트 | 1초 만에 `DocumentParseError: ENGINE_CRASH: 엔진 프로세스가 종료 코드 1로 끝났다`, 종료 코드 1 | `run1/log2.txt` |
| 보호가 없는 서식 보기 확인 스크립트(이 노드의 실수) | 보도자료 | 같은 멈춤. 609초 뒤 프로세스를 끝냈다 | `run1/log.txt` 「서식 보기 저장 판」 |

입력 크기에 따라 결과가 갈리는 것은, 부모가 문서 바이트를 자식에게 파이프로 보내는 도중 자식이 죽으면 파이프 버퍼(리눅스 기본 64KiB)를 넘는 입력에서 쓰기가 끝나지 않기 때문으로 보인다(추론, 코드에서 확인하지 않음). 서비스처럼 주 모듈이 보호되어 있으면 생기지 않으므로 이 노드에서는 문서에 조건과 증상을 적는 것으로 그쳤다. 엔진이 자식의 비정상 종료를 알아채고 오류를 내도록 고칠지는 범위 밖이라 보고에 남긴다.

### 설치 순서

진짜 docparse 0.4.0 wheel은 이 기계에 없어, 같은 배포물 이름과 버전(`docparse` 0.4.0)에 `docparse/__init__.py`와 진짜에만 있다고 가정한 `docparse/only_in_real.py`를 넣은 가짜 wheel(`data/bench/pilotdoc14/make_fake_docparse.py`)로 순서를 확인했다.

| 순서 | 결과 |
|---|---|
| docparse를 먼저 지우고 docengine 설치 | `only_in_real.py`가 남지 않았다. 출력 해시가 개발 환경과 같다 |
| docparse를 지우지 않고 docengine 설치 | pip가 경고 없이 설치했다(종료 코드 0). `only_in_real.py`가 남았고, `importlib.metadata.version("docparse")`는 가짜 배포물의 0.4.0을 답했다 |
| 위 상태에서 `pip uninstall -y docengine` | `import docparse`는 `__file__`이 `None`인 빈 패키지가 되었고, `pip show docparse`는 여전히 0.4.0을 보였다. docparse를 쓸 수 없는 상태다 |
| 되돌리기: docengine·rea-hwp 지운 뒤 docparse 설치 | `import docparse`가 가짜 docparse를 읽었다(`FAKE_DOCPARSE` 참). docengine 흔적이 없다 |

## 다시 따라 한 결과

교차 검토(오프라인 python:3.12-slim 컨테이너와 코드 대조)가 3.2·3.3절의 형식별 예외, 3.3절의 오류 문구, 2.1→2.4절의 파일 옮기기, 2.5절의 파이썬 경로, 4.2절의 추론 표시를 사실과 다르다고 판정했다. c231d61에서 문서를 고친 뒤, 그 커밋으로 묶음을 새로 만들어 고친 명령을 처음부터 다시 따라 했다.

| 항목 | 값 |
|---|---|
| 묶음 | `uv run python tools/build_offline_bundle.py --ref c231d61 --out …/docengine-bundle`, 종료 코드 0, wheel 6개 7,348,311바이트(docengine 0.0.1 wheel 1,385,383바이트). f606b80 묶음(7,348,245바이트)과 바이트 수가 다른 것은 wheel의 METADATA에 들어가는 README에 8ebb7f4가 한 문장을 더했기 때문이다. 두 docengine wheel을 풀어 비교하면 `METADATA`와 `RECORD` 두 파일만 다르다 |
| 2.1 비교 기준 | `git archive c231d61` 사본을 `PYTHONPATH`로 두고 문서의 `compat_digest.py` 명령과 `cp dev-digest.txt 표본1.hwp 표본2.hwp docengine-bundle/`를 실행했다. 해시 6개가 f606b80 때 기준(`dev-digest-doc.txt`)과 같다 |
| 컨테이너 | `docker run --rm --network none --user <uid>:<gid> -e HOME=/work python:3.12-slim`(Python 3.12.16, pip 25.0.1). 안에서 `https://pypi.org/simple/` 요청은 이름 풀이 실패(`URLError`)였다 |
| 스크립트 | `data/bench/pilotdoc14/review1/make_script.py`가 `docs/pilot.md`의 bash 블록 7개 가운데 2.2·2.3 가·2.3 나·2.4·5.5와, 2.5절 표의 버전 명령, 4.1절 2·4단계 명령을 글자 그대로 뽑아 `container_follow.sh`를 만들었다. 바꾼 것은 자리 표시(`<wheel 폴더>`, `문서.hwp`)뿐이다 |
| 기록 | `data/bench/pilotdoc14/review1/run3-log.txt`, 2.1은 `review1/host/host-log.txt` |
| 시험 | 문서만 바꿨으므로 문서가 기대는 호환 계층·묶음 시험만 돌렸다. `test_req_cmp_001_compat_package.py`, `test_req_cmp_001_contract_names.py`, `test_req_cmp_002_parse_error_codes.py`, `test_req_cmp_002_extract_failures.py`, `test_req_cmp_002_contract_signatures.py`, `tests/unit/test_build_offline_bundle.py`에서 99 passed(`review1/pytest.txt`). 전체 pytest는 돌리지 않았다 |

| 문서 절 | 결과 |
|---|---|
| 2.2 | 묶음 폴더에 `dev-digest.txt`·`표본1.hwp`·`표본2.hwp`가 함께 있었고, `sha256sum -c SHA256SUMS`는 10줄 모두 OK, 종료 코드 0. 더한 세 파일은 `SHA256SUMS`에 없어 검사하지 않았다 |
| 2.3 가 | 6개 설치, 종료 코드 0 |
| 2.4 | 묶음 폴더 안에서 문서 명령 그대로 실행해 「같음」. 따로 복사하는 단계 없이 됐다 |
| 2.5 | 버전 명령(`.venv/bin/python -c …`)이 `0.4.0 0.0.1 0.2.22`. import 전 `importlib.metadata.version("docparse")`는 `PackageNotFoundError`, `pip show docparse`는 「Package(s) not found」와 종료 코드 1 |
| 3.2·3.3 | 아래 「형식별 예외」 |
| 5.5 | 묶음 폴더에서 문서의 스크립트를 그대로 실행해 종료 코드 0. 보도자료(3쪽)는 요소 26, 마지막 쪽 3, `build_document` 0.91초. 출력 폴더에 파일 6개 |
| 2.3 나 | 가짜 docparse 0.4.0이 깔린 가상환경에서 `pip uninstall -y docparse` 뒤 문서의 설치 명령. docengine·rea-hwp 설치, 출력 해시가 개발 환경과 같고 `only_in_real.py`가 남지 않았다 |
| 4.1 2단계 | `pip uninstall -y docengine rea-hwp` 뒤 `python -c "import docparse"`가 `ModuleNotFoundError` |
| 4.1 3·4단계 | 가짜 docparse 0.4.0만 설치했다. 4단계 명령은 rea-hwp 0.2.13 wheel이 없어 `PackageNotFoundError`(rea-hwp)였고, `docparse` 버전은 import 없이 0.4.0, `pip show docparse`에 나왔다. 마지막 `pip show docparse | head -2`에서 pip가 `BrokenPipeError`를 남긴 것은 `head`가 먼저 끝났기 때문이다 |

## 형식별 예외

hwp 묶음만 설치한 컨테이너에서 파일마다 `source_kind_of(파일 이름)`과 `build_document(파일)`를 불렀다(`data/bench/pilotdoc14/review1/exc_check.py`, 결과는 `run3-log.txt`와 그 전 확인 `review1/exc_check.log`에서 같았다). 깨진 파일은 어느 형식 서명과도 맞지 않는 330바이트 글자 파일에 확장자만 붙여 만들었다.

| 파일 | 출처 | `source_kind_of` | `build_document` |
|---|---|---|---|
| `Tables.xlsx` | Apache POI test-data, Apache-2.0, `corpus/manifest/o-office.csv` | `xlsx` | 성공, `source_kind` `xlsx`, 요소 12 |
| `group-connector-descr.pptx` | LibreOffice core sd/qa, MPL-2.0, `corpus/manifest/o-office.csv` | `pptx` | 성공, `source_kind` `pptx`, 요소 2 |
| `python-docx__test.docx` | python-docx tests, MIT, `corpus/manifest/o-office.csv` | `UnknownFormatError` | 성공, `source_kind` `docx`, 요소 2 |
| `multicolumns.hwpx` | 위 「표본」 | `UnknownFormatError` | 성공, `source_kind` `hwpx`, 요소 2 |
| `law_18543285.pdf` | 위 「표본」 | `pdf` | `FormatNotInstalledError`(`unsupported_format`), 「pdf 형식의 주 엔진이 설치되지 않았다」 |
| `a.png`(1×1 그림) | 이 노드가 만든 파일 | `image` | `FormatNotInstalledError`, 「image 형식의 주 엔진이 설치되지 않았다」 |
| `broken.pdf`·`broken.pptx`·`broken.xlsx` | 이 노드가 만든 파일 | `pdf`·`pptx`·`xlsx` | `FormatNotInstalledError`, 「.pdf 파일을 읽지 못했습니다: 2절의 어느 형식 서명과도 맞지 않는다」처럼 확장자로 시작 |
| `broken.hwp` | 이 노드가 만든 파일 | `hwp` | `DocumentParseError`(`parse_error`), 「UNSUPPORTED_FORMAT: 2절의 어느 형식 서명과도 맞지 않는다」 |
| `broken.docx` | 이 노드가 만든 파일 | `UnknownFormatError` | `UnknownFormatError`(`unsupported_format`), 「2절의 어느 형식 서명과도 맞지 않는다」 |
| `hwp-as.pptx`(법령 서식 hwp에 확장자만 바꿈) | 위 「표본」 | `pptx` | 성공, `source_kind` `hwp`, 요소 21 |
| `pdf-as.xlsx`(법령 서식 pdf에 확장자만 바꿈) | 위 「표본」 | `xlsx` | `FormatNotInstalledError`, 「pdf 형식의 주 엔진이 설치되지 않았다」 |

정상 `.pptx`·`.xlsx`·`.docx`·`.hwpx`가 읽히는 것은 이 네 형식의 엔진이 외부 패키지 없이 늘 등록되기 때문이다(`src/docengine/engines/__init__.py`의 `_register_installed_engines`). `FormatNotInstalledError`가 나는 것은 선택 설치 묶음이 없는 형식(pdf·그림)과, 확장자가 `.pdf`·`.pptx`·`.xlsx`인데 내용을 읽지 못한 파일이다(`src/docparse/extractors/select.py`의 `translate_parse_error`). 오류 문구가 docengine 오류 코드로 시작하는 것은 `DocumentParseError`뿐이다. `EncryptedDocumentError`는 같은 함수에서 설명 문장만 담도록 만들지만 실행해 보지는 않았다.

## 경로와 링크

c231d61 뒤 문서를 다시 셌다. 마크다운 링크 3개(`compat/mapping.md`, `mission/pilotdoc14.md`, uv 문서 주소), 저장소 경로 15개(`docs/` 2개, `src/docparse/`와 그 아래 6개, `src/docengine/` 아래 4개, `tools/` 아래 3개), `mapping.md 「…」`로 가리킨 절 이름 15개, `docs/mission/pilotdoc14.md 「…」`로 가리킨 이 기록의 절 이름 4개(「설치 순서」「엔진 프로세스」「처리 시간」「형식별 예외」)를 스크립트로 대조해 모두 있음을 확인했다. 앞선 기록은 경로를 13개(`tools/` 2개)로 적었으나 그때도 `tools/` 아래 경로는 3개(`build_offline_bundle.py`, `check_compat.py`, `compat_digest.py`)로 모두 14개였다. 늘어난 경로 하나는 3.3절에 근거로 더한 `src/docengine/engines/__init__.py`이고, 늘어난 절 이름 하나는 「이름별 대응」이다. 3.3절이 가리키던 이 기록의 「hwp 밖 형식」은 절 제목이 아니라 표의 한 줄이어서 「형식별 예외」 절을 새로 두고 가리키게 했다. 3.2절이 3.3절을 가리킬 때도 「3.3절 표의 「hwp 밖 형식」 줄」로 적었다. uv 문서 주소는 `curl -L`이 HTTP 200을 돌려주었다(다시 셀 때도 200). 처음 대조에서 절 이름 두 개(「엔진 제목 선택지」「본문 상자 펴기와 표 행 칸 글에서 확인할 것」)가 괄호 부분을 빠뜨려 실제 제목과 달랐고, 실제 제목으로 고쳤다. 깊은 상대 경로 없음.

## 공개 점검

together13의 점검 스크립트 사본에 head11의 한글 창 검사를 더해(`data/bench/pilotdoc14/public_check.py`, `internal_names.py`) f606b80 대비 추가 줄 전체를 회사 자료 33개 파일(2026-11-12~12-09)과 대조했다. 새 파일은 `git add -N`으로 먼저 추적 표시를 했다.

| 검사 | 걸린 수 | 판단 |
|---|---|---|
| 32자 겹침 | 17줄(이 기록이 걸린 이름을 다시 적은 줄 포함) | 모두 코드 식별자·저장소 경로(`importlib.metadata.version("docparse")`, `src/docparse/extractors/select.py`, `tools/check_compat.py signatures`, `uv sync --all-extras --python 3.12`, wheel 파일 이름, 덤프 스크립트의 표준 라이브러리 호출)와 공개 표본 파일 이름이다. 회사 쪽 글은 없다 |
| 한글 13자 창 겹침 | 5줄(같음) | 공개 표본 이름(「월간 수출입 현황(확정치」), 출처 이름(「법제처 국가법령정보센터」), 일반 표현(「…는지는 확인하지 못했다.」) 넷과, 6절 제목 묶음의 확인 항목을 적은 구절 하나였다. 마지막 구절은 저장소의 `docs/mission/head10.md`에 이미 있는 표현이지만 다른 말로 바꿨다 |
| 사내 코드 폴더로 시작하는 경로, 이 기계 절대 경로, 깊은 상대 경로, docparse 소스 위치, 회사 자료의 커밋 값 | 0 | |
| 회사 자료 식별자(8자 이상), 밑줄로 시작하는 비공개 이름 | 0, 0 | |

c231d61과 이 기록의 변경(8ebb7f4 대비 추가 줄 89줄과 커밋 메시지 11줄)도 같은 스크립트로 다시 대조했다(`data/bench/pilotdoc14/review1/public-check.json`). 32자 겹침 7줄은 모두 저장소 경로와 코드 식별자(`src/docparse/extractors/select.py`, `src/docengine/engines/__init__.py`, `tools/check_compat.py signatures`, `importlib.metadata.version("docparse")`)였고, 한글 13자 창 겹침 4줄은 「…는지는 확인하지 못했다.」 같은 일반 표현이었다. 사내 경로·이 기계 절대 경로·깊은 상대 경로·docparse 소스 위치·회사 커밋 값·회사 자료 식별자는 0이었다.

회사 회신에 나온 운영 환경(호스트 운영체제, 컨테이너 기반), 서비스의 배포 스크립트와 wheel 폴더 이름, 시험 이름은 문서에 넣지 않았다. 문서의 대상 환경은 묶음이 만드는 대상(CPython 3.12, 리눅스 x86_64, glibc 2.28 이상)으로만 적었고, 확인 환경 python:3.12-slim은 이 노드가 고른 시험 환경이다.

## 확인하지 못한 것

- 진짜 docparse 0.4.0과 rea-hwp 0.2.13 wheel로 바꿔 끼우기와 되돌리기를 하지 못했다. 가짜 wheel로 pip의 파일 처리만 확인했다.
- docparse 0.4.0의 `render_rea_page_html`이 호환 계층이 만든 서식 보기 dict를 받아들이는지, `rea_hwp_version`(`"0.2.22"` 대 되돌린 환경의 0.2.13)을 검사하는지, 받아들일 때 docengine이 만든 쪽 SVG와 글 층을 그대로 표시하는지 확인하지 못했다.
- `EncryptedDocumentError`의 문구가 오류 코드 없이 설명 문장만 담는다는 것은 `translate_parse_error` 코드에서 읽었고, 암호 걸린 문서로 실행하지 않았다.
- 선택 설치 묶음이 있는 docparse가 정상 `.pptx`·`.xlsx`에 내는 결과는 확인하지 못했다. 서비스 환경의 docparse에 그 묶음이 있는지도 서비스 쪽에서만 확인할 수 있다.
- 서비스 코드가 `importlib.metadata.version("docparse")`를 import 전에 부르는지, 주 모듈이 보호되어 있는지, 쪽 수를 어떻게 정하는지는 서비스 쪽에서만 확인할 수 있다.
- 컨테이너 메모리 상한이 엔진 주소 공간 상한보다 낮을 때 어떤 예외가 나는지 확인하지 못했다.
- 2.1절의 `git clone`부터 시작하는 순서는 이 worktree로 대신했다. 공개 저장소의 기본 브랜치에 이 문서가 기준으로 삼은 커밋이 들어 있는지는 확인하지 못했다.
