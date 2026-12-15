# mission-12 corpus17 노드: 말뭉치 860건 패키지 바이트 비교(512f031 대비)

이 문서는 mission-12의 `corpus17` 노드(브랜치 `mission/corpus17`, 출발 커밋 develop `822ec67`)에서 17차 변경을 모두 합친 develop 서버의 패키지 응답이 기준 커밋 `512f031`(0.0.3과 코드가 같음)의 응답과 바이트가 같은지 말뭉치 860건으로 비교한 결과를 기록합니다. 이 노드는 코드를 고치지 않았고, 이 문서 하나만 커밋합니다.

## 1. 결론

develop `822ec67` 서버로 860건을 새 폼 필드 없이 `outputs=package`로 받아 문서마다 512f031의 tar와 비교했습니다. 855건은 17차 계약 C0-2가 허용하는 차이(아래 2절)만 있었고, 3건은 두 커밋 모두 같은 상태 코드와 같은 오류 본문으로 실패했으며, 예외 밖 차이는 2건이었습니다. 그 2건(`o-office:customIndexedColors.xlsx`, `o-office:numfmt.pptx`)은 변환할 때의 시각을 쪽 글로 담는 오피스 문서이며, develop 서버로 같은 문서를 한 번 더 받았을 때도 같은 항목이 같은 식으로 달라졌습니다. 이번 변경 때문에 생긴 차이는 찾지 못했습니다.

## 2. 비교 기준

17차 계약 C0-2는 새 폼 필드를 하나도 주지 않은 요청의 응답이 512f031의 응답과 바이트가 같아야 한다고 정합니다. 허용하는 차이는 아래 세 가지뿐입니다.

1. 서버가 내보내는 `head.json`에 `parse_signature`·`view_signature`·`package_encoding` 세 키가 더해집니다. 세 키를 빼면 나머지 바이트가 같아야 합니다.
2. 그래서 `complete.json`의 `files["head.json"]`(head.json의 SHA-256) 값이 바뀝니다. 그 값만 바꾸면 나머지 바이트가 같아야 합니다.
3. 원래 media type이 `image/webp`였던 그림의 패키지 파일 이름이 `images/<ref>.bin`에서 `images/<ref>.webp`로 바뀝니다. 그림 파일 바이트는 같아야 하고, 쪽 SVG의 `href`와 `complete.json`의 `files` 키만 따라 바뀝니다.

tar 헤더는 위 변화가 낳는 name·size·chksum 필드 변화만 허용합니다.

### 2.1 비교 방법

비교 스크립트 `data/mission17/corpus/compare.py`는 문서마다 아래 순서로 판정합니다.

- 두 커밋의 `results.jsonl`에서 같은 `doc_id`를 짝짓고, 디스크의 tar SHA-256이 `results.jsonl`의 `tar_sha256`과 같은지 먼저 확인합니다.
- 어느 한쪽이라도 200이 아니면 상태 코드와 오류 코드(`error`)를 비교합니다. 같으면 「실패」, 다르면 「차이」로 셉니다.
- 둘 다 200이면 tar를 512바이트 블록 단위로 직접 나눠 항목마다 헤더 512바이트, 페이로드, 패딩, 그리고 마지막의 끝 블록을 얻습니다.
- 기준 tar에 2절의 예외만 적용해 기대 tar를 만듭니다. head.json은 기준 JSON에 세 키(값은 develop 서버 `/v1/health`의 두 서명과 `"identity"`)를 더해 패키지와 같은 직렬화(`sort_keys`, 공백 없는 구분자, `ensure_ascii=False`)로 다시 씁니다. complete.json은 `files["head.json"]`을 develop head.json의 SHA-256으로 바꿔 다시 씁니다. WebP 그림이 있으면 이름·SVG `href`·`files` 키를 바꿉니다. 기준 head.json·complete.json이 같은 직렬화를 따르는지도 확인합니다.
- 기대 헤더는 기준 헤더에서 name과 size 필드만 바꾸고 chksum을 다시 계산해 만듭니다. 그 밖의 필드(mode, uid, gid, mtime, typeflag, magic, uname, gname, prefix 등)는 바이트가 같아야 합니다.
- 항목 이름과 차례, 헤더 512바이트, 페이로드, 패딩(0으로 채운 길이), 끝 블록(0 1024바이트)이 기대값과 모두 같으면 「예외만 다름」, tar 전체가 처음부터 같으면 「같음」, 하나라도 다르면 「차이」로 판정합니다.

스크립트가 차이를 놓치지 않는지는 develop tar 한 건을 일부러 바꿔 확인했습니다. 쪽 SVG 페이로드 한 바이트, head.json 헤더의 mtime 필드, 패딩 한 바이트, 끝 블록 512바이트 추가, 서명 값을 각각 바꾸자 모두 해당 항목과 필드 이름으로 「차이」가 났습니다.

## 3. 실행 조건

| 항목 | 512f031(기준) | develop 822ec67(대상) |
| --- | --- | --- |
| 코드 | `git archive 512f031`로 푼 사본, `PYTHONPATH=<사본>/src` | worktree `mission/corpus17`(822ec67, fix17까지 합친 develop) |
| 파이썬 환경 | Python 3.12.16, uv.lock 그대로 | Python 3.12.16, 같은 uv.lock(512f031..822ec67 사이 `uv.lock`·`pyproject.toml` 변경 없음, 설치 패키지 목록 같음) |
| OCR 모델 | `DOCENGINE_OCR_MODEL_DIR` 없음 | 같음 |
| LibreOffice | `DOCENGINE_SOFFICE_COMMAND`에 Docker `docengine-lo:26.2.6` 명령 | 같은 명령 |
| 서버 옵션 | `--max-active 4 --max-waiting 16 --timeout-seconds 300 --log-format json`, 포트 18173 | 같은 옵션, 포트 18175 |
| 받기 | `fetch_packages.py --bundles h1,o-office,p-pdf --jobs 4` | 같은 스크립트·같은 인자 |
| 요청 폼 | `outputs=package`만 보냄(새 필드·`key` 없음) | 같음 |
| 실행 시각(UTC, `server.log`의 첫·마지막 변환 요청) | 2026-12-15 05:53~06:00 | 2026-12-15 06:36~06:42(5절의 재수집 포함) |
| 벽시계 시간 | 343.2초 | 346.3초 |

develop 서버의 `GET /v1/health`는 `parse_signature`가 `s1.1:dm1:ocroff`, `view_signature`가 `pm1:vo1`이었습니다(OCR 모델 변수가 없으므로 OCR 표지는 `off`입니다). 512f031 서버의 health에는 두 키가 없습니다. 받기 시작 직전 가용 메모리는 20,692MiB였습니다.

develop 서버 실행 명령과 받기 명령은 아래와 같습니다(`<worktree>`는 checkout 최상위).

```sh
env -u DOCENGINE_OCR_MODEL_DIR \
  TMPDIR=<worktree>/data/tmp \
  DOCENGINE_SOFFICE_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' \
  uv run --python 3.12 docengine serve --host 127.0.0.1 --port 18175 \
    --max-active 4 --max-waiting 16 --timeout-seconds 300 --log-format json

TMPDIR=<worktree>/data/tmp uv run --python 3.12 python data/mission17/corpus/fetch_packages.py \
  --port 18175 --out data/mission17/corpus/develop-822ec67 --bundles h1,o-office,p-pdf --jobs 4

python -I data/mission17/corpus/compare.py --base data/mission17/corpus/base-512f031 \
  --target data/mission17/corpus/develop-822ec67 \
  --out data/mission17/corpus/develop-822ec67/compare.jsonl --jobs 4
```

## 4. 결과

근거는 `data/mission17/corpus/develop-822ec67/compare.jsonl`의 `bundle`, `format`, `verdict` 필드입니다. 「같음」이 0건인 까닭은 200 응답의 head.json에 늘 세 키가 더해지기 때문입니다.

### 4.1 묶음별

| 묶음 | 건수 | 같음 | 예외만 다름 | 차이 | 실패 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `h1`(hwp 말뭉치) | 548 | 0 | 546 | 0 | 2 |
| `o-office`(오피스 문서) | 112 | 0 | 109 | 2 | 1 |
| `p-pdf`(PDF) | 200 | 0 | 200 | 0 | 0 |
| 합계 | 860 | 0 | 855 | 2 | 3 |

### 4.2 형식별

| 형식 | 건수 | 같음 | 예외만 다름 | 차이 | 실패 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `hwp` | 548 | 0 | 546 | 0 | 2 |
| `docx` | 37 | 0 | 37 | 0 | 0 |
| `pptx` | 45 | 0 | 44 | 1 | 0 |
| `doc` | 12 | 0 | 12 | 0 | 0 |
| `ppt` | 12 | 0 | 11 | 0 | 1 |
| `xlsx` | 6 | 0 | 5 | 1 | 0 |
| `pdf` | 200 | 0 | 200 | 0 | 0 |
| 합계 | 860 | 0 | 855 | 2 | 3 |

### 4.3 예외가 적용된 곳

- head.json 세 키는 200 응답 857건 모두에 있었고, 값은 모두 health의 두 서명과 `"identity"`였습니다. 세 키 때문에 head.json은 857건 모두 93바이트 늘었고 가장 긴 것도 447바이트라 한 블록(512바이트) 안에 들어갑니다. 그래서 tar 헤더의 size 필드가 바뀐 항목은 head.json뿐이었고, tar 전체 길이는 860건 모두 같았습니다(합계 3,635,764,736바이트로 두 커밋이 같음, 근거 `compare.jsonl`의 `base_bytes`·`target_bytes`).
- complete.json의 `files["head.json"]` 교체는 857건 모두에 적용했습니다. SHA-256 길이가 같으므로 complete.json 길이는 바뀌지 않았습니다.
- WebP 이름 예외는 이 말뭉치에서 한 번도 쓰이지 않았습니다. 512f031 tar 857건의 그림 파일은 `png` 1,613개, `svg` 1,084개, `jpg` 640개, `gif` 262개이고 `.bin` 그림이 없었습니다. 따라서 `.bin`→`.webp` 이름 바꾸기는 이 비교로 확인하지 못했습니다.
- 「예외만 다름」 855건에서 헤더의 다른 필드, 항목 이름·차례, 패딩, 끝 블록이 다른 문서는 없었습니다.

### 4.4 실패 3건

세 건 모두 두 커밋의 상태 코드, 오류 코드, 오류 본문(`results.jsonl`의 `error_body`)이 같았습니다.

| `doc_id` | 상태 | 오류 코드 | 원인 |
| --- | ---: | --- | --- |
| `h1:oss/pyhwp/tests__hwp5_tests__fixtures__password-12345` | 422 | `ENCRYPTED` | 암호가 걸린 hwp 5.0 표본이고 요청에 `password`를 주지 않았습니다 |
| `h1:oss/rhwp/hwp3-sample16-hwp5-2024-password-123456` | 422 | `ENCRYPTED` | 위와 같습니다 |
| `o-office:tdf173869.ppt` | 501 | `MISSING_COMPONENT` | LibreOffice 26.2.6이 ppt를 pptx로 바꾸지 못하고 종료 코드 1로 끝났습니다 |

## 5. 예외 밖 차이 2건과 원인

두 문서 모두 문서 안의 날짜·시각 필드가 변환할 때의 시각으로 채워지는 오피스 문서입니다. 글 속 시각은 각 tar를 저장한 시각(파일 수정 시각, UTC)과 1초 안으로 맞습니다. 쪽 SVG와 정본(`canonical.json`)의 글이 실행 시각만큼 다르고, complete.json은 두 파일의 SHA-256이 바뀐 만큼만 다릅니다. tar 헤더는 두 문서 모두 예외 말고는 같았습니다(바뀐 글자 수가 같아 크기도 같음).

| `doc_id` | 다른 항목 | 다른 글(512f031 → develop) |
| --- | --- | --- |
| `o-office:customIndexedColors.xlsx` | `pages/0001.svg`, `canonical.json`, `complete.json` | 쪽 글의 인쇄 날짜·시각 `12/15/2026 - - 05:57:54` → `06:40:03`(tar 저장 시각 05:57:55, 06:40:03). SVG에서는 그 시각을 글자마다 나눈 `<text>` 가운데 바뀐 글자 5바이트가 다릅니다 |
| `o-office:numfmt.pptx` | `pages/0004.svg`~`pages/0007.svg`, `canonical.json`, `complete.json` | 4~7쪽의 시각 필드 `05:57:22` → `06:39:31`(tar 저장 시각 05:57:22, 06:39:31) |

이 차이가 실행 시각에서 오는지 가리려고, 비교가 끝난 뒤 같은 develop 서버로 두 문서를 한 번 더 받았습니다(`data/mission17/corpus/develop-822ec67-repeat/`). 같은 커밋의 두 응답도 위 표와 같은 항목(numfmt는 SVG 네 개·canonical.json·complete.json, customIndexedColors는 SVG 한 개·canonical.json·complete.json)이 시각 글(`06:42:28`, `06:42:29`)만 다르고, tar 헤더는 같았습니다. 따라서 두 건은 같은 커밋으로 두 번 받아도 달라지는 출력이며, 부하나 이번 변경 때문이 아닙니다. 시간 상한에 걸린 문서는 두 커밋 모두 0건이어서 부하 탓 재측정은 하지 않았습니다.

16차 기록은 실행 날짜·시각을 글로 담는 오피스 문서로 위 두 건과 `o-office:56644.xlsx`를 함께 적었습니다. `56644.xlsx`는 쪽 머리글에 날짜(`12/15/2026`)만 담으므로, 두 커밋을 같은 날 실행한 이번 비교에서는 「예외만 다름」이었고 다시 받은 응답도 처음 응답과 바이트가 같았습니다. 날짜가 바뀌는 시점을 사이에 두고 실행하면 이 문서도 차이로 나옵니다.

## 6. 처리 시간

시간은 비교 판정 대상이 아니지만 같은 부하 조건이었는지 보려고 적습니다(근거 `compare.jsonl`의 `base_seconds`·`target_seconds`). 문서별 응답 시간 중앙값은 512f031이 0.081초, develop이 0.078초였습니다. 가장 오래 걸린 문서는 두 커밋 모두 `o-office:govuk__UKGT_1.27.docx`(1,867쪽 docx)로 512f031이 209.3초, develop이 211.9초였고, 두 번째는 `h1:oss/hwplib/sample_hwp__big_file`(16,384쪽 hwp)로 97.1초와 96.6초였습니다. develop 서버 로그(`server.log`)에서 5xx 응답은 `tdf173869.ppt`의 501 한 건뿐입니다.

## 7. 공통 확인 명령

이 노드는 코드를 바꾸지 않았으므로 아래 시험은 develop `822ec67`의 코드를 그대로 돌린 결과입니다. 시험 환경 변수는 mission 공통 규칙의 값(`REA_HWP_CORPUS`, `DOCENGINE_TEST_LO_COMMAND` 등)을 주었고, `TMPDIR`은 `data/tmp`로 두었습니다.

| 명령 | 결과 | 근거 |
| --- | --- | --- |
| 공통 확인 명령(`tests/acceptance/`의 `test_req_srv_001_package.py`, `test_req_srv_006_encryption.py`, `test_req_srv_020_server.py`, `test_req_srv_023_streaming.py`, `test_req_srv_025_result_keys.py`, `test_req_srv_034_jobs.py`, `test_req_ver_001_versions.py`) | 93건 통과(45.57초) | `data/mission17/corpus/develop-822ec67/check.out` |
| 전체 시험(`uv run --python 3.12 pytest -q -p no:cacheprovider tests`) | 3,698건 통과, 8건 건너뜀, 6건 실패(36분 39초) | `data/mission17/corpus/develop-822ec67/pytest-full.out` |
| 실패 6건이 든 시험 다시 실행(`test_req_srv_037_ocr_options.py`의 A3-1, `test_req_srv_038_package_bundle.py`의 A1-1 세 형식, `test_req_ver_010_signatures.py` 전체) | 10건 통과(10.18초) | `data/mission17/corpus/develop-822ec67/pytest-rerun.out` |

전체 시험의 실패 6건은 모두 시험이 쓰는 측정 자료가 worktree의 `data/`에 없어서 났습니다. 단언 메시지가 각각 OCR 모델 폴더 `data/models/ocr`, pdf 표본 `data/odl-bench/pdfs/...`, docx 표본 `data/docx-sample/...`이 없다고 알렸습니다. 세 폴더를 공용 checkout의 같은 자료에 기호 링크로 연결한 뒤 실패한 시험이 든 시험을 다시 돌렸더니 모두 통과했습니다. 전체 시험을 링크를 건 상태로 처음부터 다시 돌리지는 않았습니다.

## 8. 확인하지 못한 것

- WebP 이름 예외(`.bin`→`.webp`)는 말뭉치에 `.bin` 그림이 없어 이 비교로 확인하지 못했습니다.
- 작업 API(`POST /v1/jobs`) 경로의 패키지는 이 비교에서 받지 않았습니다. 860건은 모두 스트리밍 변환(`POST /v1/convert`)으로 받았습니다.
- OCR 모델을 준 서버(`DOCENGINE_OCR_MODEL_DIR` 있음)의 응답은 비교하지 않았습니다. 기준 수집과 같은 조건(모델 변수 없음)만 비교했습니다.

## 9. 원자료

checkout 최상위의 `data/`는 git이 무시하는 폴더이며, 아래 경로는 그 안의 위치입니다.

| 경로 | 내용 |
| --- | --- |
| `data/mission17/corpus/fetch_packages.py` | 말뭉치를 서버에 보내 tar와 `results.jsonl`을 저장하는 받기 스크립트(두 커밋 공용) |
| `data/mission17/corpus/compare.py` | 2.1절의 비교 스크립트 |
| `data/mission17/corpus/base-512f031/` | 512f031 기준 출력(tar 857개, `results.jsonl`, `health.json`, `command.txt`, `server.log`, `summary.md`) |
| `data/mission17/corpus/develop-822ec67/` | develop 출력(tar 857개, `results.jsonl`, `health.json`, `command.txt`, `server.log`, `fetch.log`) |
| `data/mission17/corpus/develop-822ec67/compare.jsonl` | 문서별 판정(`verdict`), 적용한 예외 수(`exceptions`), 예외 밖 차이(`differences`) |
| `data/mission17/corpus/develop-822ec67/compare.out` | 비교 실행 출력(합계 `{"documents": 860, "exception_only": 855, "failed": 3, "diff": 2}`) |
| `data/mission17/corpus/develop-822ec67-repeat/` | 5절의 같은 커밋 재수집 3건 |
| `data/mission17/corpus/develop-822ec67/check.out`, `pytest-full.out`, `pytest-rerun.out` | 7절의 시험 출력 |
