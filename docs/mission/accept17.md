# mission-12 accept17 노드: 실서버 인수(계약 A 번호 전부)와 뷰어 시험

이 문서는 mission-12의 `accept17` 노드(브랜치 `mission/accept17`, 출발 커밋 `develop` `822ec67`)에서 opts17·package17·fix17을 합친 develop을 실제 uvicorn 서버로 띄워 17차 계약 3절의 인수 조건(A3-1~A3-3, A6-1~A6-3, A1-1~A1-4, A2-1~A2-4)을 모두 확인하고, viewer 빌드가 필요한 시험 20건과 서버·패키지 시험 묶음을 돌린 결과를 기록합니다. 이 노드는 코드를 고치지 않았고, 커밋하는 파일은 이 문서 하나입니다.

## 1. 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| `c1`: fix17을 합친 develop의 실제 uvicorn 서버에 계약의 A 번호 인수 조건 전부를 docengine을 import하지 않는 받는 쪽 스크립트로 보내 확인한 명령과 결과가 이 문서에 있다 | 통과(A 번호 14개 모두 통과, 실패 0, 검사불가 0) | 4절 표, `data/mission17/accept17/run-M2/`, `run-M3/`, `run-M4/`, `run-sig2/`, `run-base2/` |
| `c2`: develop 트리에서 서버·패키지 시험 묶음과 viewer/dist가 필요한 시험 20건이 통과하고, 전체 pytest를 다시 돌리지 않은 근거가 기록에 있다 | 통과(20건 통과, 서버·패키지 묶음 371건 통과) | 5절, 6절, `data/mission17/accept17/tests/` |
| `check`: 공통 확인 명령 | 통과(93건) | `data/mission17/accept17/tests/check.out` |

원자료 경로는 모두 주 checkout 기준(`data/mission17/accept17/...`)으로 적습니다. 이 폴더는 git이 무시하므로 저장소에는 올라가지 않습니다.

## 2. 실행 조건

### 2.1 서버

모든 서버는 같은 venv(파이썬 3.12)의 `docengine serve`로 띄웠고, 포트는 이 노드에 배정된 `18172`(develop)와 `18180`(512f031 사본)만 썼습니다. 공통 옵션은 `--host 127.0.0.1 --max-active 4 --max-waiting 16 --timeout-seconds 300 --log-format json`이고, LibreOffice는 공통 규칙의 docker 명령(`docengine-lo:26.2.6`, `--network none`)을 `DOCENGINE_SOFFICE_COMMAND`로 주었습니다. 실행 명령 원문은 `data/mission17/accept17/servers/<이름>.command`, 로그는 `<이름>.log`에 있습니다.

| 이름 | 포트 | 코드 | OCR 모델(`DOCENGINE_OCR_MODEL_DIR`) | `/v1/health`의 서명 | 쓴 곳 |
|---|---|---|---|---|---|
| `M-model` | 18172 | develop `822ec67` | 모델 폴더 | `s1.1:dm1:ocra4319856+92f0b778`, `pm1:vo1` | A3, A6-1, A1-1~A1-3, A2-1~A2-3, WebP 동시 상한, A6-3 기준 |
| `N-nomodel` | 18172 | develop `822ec67` | 변수 없음 | `s1.1:dm1:ocroff`, `pm1:vo1` | A1-4, A2-4, A6-3 |
| `B-512f031` | 18180 | `git archive 512f031` 사본(`pyproject.toml` 포함, `PYTHONPATH`) | 변수 없음 | 서명 키 없음(512f031 코드임을 확인) | A1-4, A2-4 기준 |
| `X-swapped` | 18172 | develop `822ec67` | 모델 폴더 사본에서 검출 모델만 이전 판 파일로 바꾼 폴더 | `s1.1:dm1:ocroff`, `pm1:vo1` | A6-3(모델 교체) |
| `E-emptyenv` | 18172 | develop `822ec67` | 빈 문자열 | `s1.1:dm1:ocroff`, `pm1:vo1` | A6-3(변수 비움) |
| `V-vo2-model` | 18172 | `git archive HEAD` 사본에서 `VIEW_OUTPUT_VERSION = 2`로 한 줄만 바꿈 | 모델 폴더 | `s1.1:dm1:ocra4319856+92f0b778`, `pm1:vo2` | A6-2 |

`N-nomodel`과 `B-512f031`은 동시에 띄웠고, 나머지는 하나씩 띄웠다가 끝냈습니다. 모든 서버는 내가 띄운 pid에만 SIGTERM을 보내 끝냈고, 끝낸 뒤 자식·손자 프로세스가 남지 않았음을 `scripts/stop.sh` 출력으로 확인했습니다. 서버 로그의 HTTP 상태는 `M-model`이 200·202·400, `N-nomodel`과 `B-512f031`이 200·202·501뿐이었습니다. 400은 A3-3에서 일부러 보낸 잘못된 값이고, 501은 아래 4.5절의 PNG 입력입니다.

### 2.2 받는 쪽 스크립트

`data/mission17/accept17/scripts/recv.py`가 받는 쪽 스크립트입니다. 표준 라이브러리와 `cryptography`만 import하며, docengine이 설치되지 않은 시스템 파이썬 3.14를 격리 모드로 실행했습니다(`python3 -I -c "import docengine"`가 `ModuleNotFoundError`를 냅니다).

1. `http.client`로 multipart 요청을 보내고 응답 본문을 64KiB씩 받아 파일에 쓰면서, 같은 조각을 USTAR 헤더 해석기에 넣어 항목마다 이름, 헤더 위치, 페이로드 위치, 크기를 기록합니다. 헤더 체크섬, `ustar` 표지, 끝 블록 두 개, 받은 바이트 수와 해석 위치가 같은지도 봅니다.
2. 기록한 마지막 항목이 `complete.json`인지 보고, 그 위치로 잘라 (키가 있으면) AES-256-GCM(앞 12바이트 nonce, AAD = 항목 이름)으로 복호화합니다.
3. `entries`가 있으면 기록한 위치를 쓰지 않고 `entries`의 `offset`·`size`만으로 모든 항목을 잘라 복호화하고, `encoding`이 `gzip`이면 풉니다. 풀어낸 바이트의 길이를 `raw_size`와, SHA-256을 `files[name]`과 맞춥니다. `entries` 위치가 기록한 위치와 같은지, `encoding`이 계약 규칙(`head.json`·`complete.json`·`error.json`·`images/`만 `identity`)과 같은지, `encrypted`가 키 유무와 같은지도 봅니다.
4. `page_images`가 있으면 모든 쪽 SVG의 `href="../images/..."` 참조를 처음 나온 차례로 겹치지 않게 뽑아 쪽 번호마다 비교합니다.

A 번호 확인 스크립트(`accept_m.py`, `sig_snapshot.py`, `sig_judge.py`, `compare_base.py`, `canonical_diff.py`)도 같은 방식으로 docengine 없이 실행했습니다. A1-1·A1-3이 요구하는 `open_package()` 검증만은 docengine API를 불러야 하므로, 저장한 tar를 따로 `open_check.py`(develop venv)로 열었습니다. 큰 그림 입력은 `make_inputs.py`(Pillow·pymupdf)로 만들었습니다.

### 2.3 입력 문서

| 형식 | 문서(말뭉치 안 위치) | 쓴 곳 |
|---|---|---|
| hwp | `hwp-corpus/oss/rhwp/pic-in-head-01.hwp`(머리말 그림 2개) | A3-1, A1-4, A2-4 |
| hwp | `hwp-corpus/oss/rhwp/pic-in-head-02.hwp`(머리말 그림 3개, 본문 그림 1개) | A3-1 |
| hwp | `hwp-corpus/oss/rhwp/hwp-img-001.hwp`(본문 그림 4개) | A3-1, A3-2, A6, A1-4, A2-4 |
| hwp | `hwp-corpus/oss/rhwp/basic__Worldcup_FIFA2010_32.hwp` | A3-3, A6, A1-1~A1-4, A2-1, A2-2, A2-4 |
| hwp | `hwp-corpus/oss/rhwp/issue7333__aaaaaa.hwp`(50쪽, 변환 대상 그림 62개) | A2-1, A2-2, A1-4, A2-4, WebP 동시 상한 |
| hwpx | `hwp-corpus/_clones/hwpjs/.../fixtures/shapepict-scaled.hwpx` | A1-4, A2-4 |
| pdf | `data/odl-bench/pdfs/01030000000118.pdf`, `01030000000184.pdf` | A6, A1-1~A1-4, A2-1, A2-2, A2-4 |
| docx | `data/docx-sample/lo-timing-20261101/oasis__taxii-v2.1-os.docx`, `govuk__Encouraging_employers_to_advertise_jobs_as_flexible.docx` | A6-1, A1-1~A1-4, A2-1, A2-2, A2-4 |
| xlsx | `data/xlsx-judge/poi/test-data/spreadsheet/Tables.xlsx` | A1-4, A2-4 |
| pptx | `data/pptx-sample/lo-core/ShapePlusImage.pptx` | A1-4, A2-4 |
| png·pdf | `make_inputs.py`가 만든 `big-4000x3000.png`(RGB), `big-4000x3000.pdf`(그 PNG를 원래 해상도로 담음), `big-6000x6000-rgba.png`(3,600만 화소 RGBA), `multi-3x3000.pdf`(3000×3000 그림 3장) | A2-1, A2-3, A2-4, WebP 동시 상한 |

## 3. 실행한 명령

```bash
# 서버(이름 포트 모델 [사본 src])
scripts/serve.sh M-model 18172 model
scripts/serve.sh N-nomodel 18172 nomodel
scripts/serve.sh B-512f031 18180 nomodel data/mission17/accept17/src-512f031/src
scripts/serve.sh X-swapped 18172 data/mission17/accept17/models-swapped
scripts/serve.sh E-emptyenv 18172 ""
scripts/serve.sh V-vo2-model 18172 model data/mission17/accept17/src-vo2/src

# 받는 쪽 확인(시스템 파이썬, docengine 없음)
python3 -I scripts/accept_m.py --port 18172 --out run-M2 --server-pid <M pid> --only a3,a6_1
python3 -I scripts/accept_m.py --port 18172 --out run-M2 --server-pid <M pid> --only a1,a2
python3 -I scripts/accept_m.py --port 18172 --out run-M3 --server-pid <M pid> --only a2
python3 -I scripts/accept_m.py --port 18172 --out run-M4 --server-pid <M pid> --only webp
python3 -I scripts/sig_snapshot.py --label <model|nomodel|swapped|emptyenv|vo2-model> --out run-sig2
python3 -I scripts/sig_judge.py run-sig2
python3 -I scripts/compare_base.py --out run-base2
# open_package 보조 확인(develop venv)
.venv/bin/python scripts/open_check.py run-M2/open_check.json run-M2/tars/0*-a1-*.tar run-M3/tars/00[0-9]-a2-1-*.tar
```

A2는 `run-M2`에서 한 번 돌았으나, 정본 안 그림 ref를 읽는 스크립트 부분이 잘못된 키를 봐서 그 값이 빈 목록으로 나왔습니다. 스크립트를 고치고 「webp 파일 이름 = 정본 ref」 단언을 더해 새 폴더 `run-M3`에서 다시 돌렸고, A2 판정은 `run-M3`을 씁니다. `run-M`, `run-sig`, `run-base`는 스크립트 오류로 중간에 멈추거나 비교 규칙을 고치기 전의 출력이라 판정에 쓰지 않았습니다.

## 4. 인수 조건별 결과

셈은 각 A 번호에서 실제로 판정한 관찰 건수입니다. 모든 줄에서 실패 0건, 검사불가 0건입니다.

| A 번호 | 확인한 것 | 결과 | 통과·실패·검사불가 | 원자료 |
|---|---|---|---|---|
| A3-1 | `pic-in-head-01.hwp`에 `ocr_furniture_pictures=false`를 주면 머리말 그림 2개가 `/v1/convert`의 `outputs=canonical`, 패키지의 `canonical.json`, `/v1/jobs` 결과에서 모두 `furniture_skipped`이고, 기본값이면 `read`·`small`이었습니다. 패키지 `head.json`의 `parse_signature`는 `s1.1:dm1:ocra4319856+92f0b778:nofurn`이었습니다. 같은 옵션에서 본문 그림은 `hwp-img-001.hwp`가 `read` 1개·`small` 3개, `pic-in-head-02.hwp`는 머리말 3개가 `furniture_skipped`이고 본문 1개가 `read`였습니다 | 통과 | 6·0·0 | `run-M2/results-a3.json`의 `A3-1` |
| A3-2 | `hwp-img-001.hwp`에 `ocr_images=true`와 `false` 요청 6건(각 3건)을 barrier로 동시에 보냈습니다. 6건 모두 `canonical.json`이 같은 옵션으로 하나씩 보낸 요청과 바이트로 같았고, `true`는 `read`·`small`, `false`는 그림 4개 모두 `disabled`였으며, `parse_signature`는 각각 모델 표지와 `ocroff`였습니다 | 통과 | 8·0·0(순차 2, 동시 6) | `run-M2/results-a3.json`의 `A3-2`, `run-M2/tars/005~012` |
| A3-3 | `/v1/convert`와 `/v1/jobs`에 `ocr_images=maybe`, `ocr_furniture_pictures=maybe`, `picture_layout=maybe`, `ocr_images=True`, `ocr_images=`(빈 값)을 보내 10건 모두 `400`과 `{"error": "BAD_REQUEST"}`를 받았습니다 | 통과 | 10·0·0 | `run-M2/results-a3.json`의 `A3-3` |
| A6-1 | `/v1/health`에 `parse_signature`·`view_signature`가 있고, 새 필드 없이 보낸 패키지(hwp·pdf·docx의 `/v1/convert` 3건, hwp의 `/v1/jobs` 1건) `head.json`의 두 서명이 health와 같았습니다 | 통과 | 4·0·0 | `run-M2/results-a6_1.json` |
| A6-2 | `VIEW_OUTPUT_VERSION`만 2로 올린 사본 서버(`V-vo2-model`)의 health와 패키지 3건 `head.json`에서 `view_signature`만 `pm1:vo1`→`pm1:vo2`로 바뀌고 `parse_signature`는 모델 서버와 같았습니다. 같은 조건의 시험 `test_req_ver_010_a6_2_bumping_view_output_version_changes_only_view_signature`도 통과했습니다(5.3절) | 통과 | 1·0·0(서버 비교 1, 시험 1건 별도) | `run-sig2/sig-vo2-model.json`, `run-sig2/sig-judge.json`, `tests/ver010.out` |
| A6-3 | 모델 서버를 기준으로, 변수를 빼거나(`N-nomodel`), 검출 모델 파일을 이전 판으로 바꾸거나(`X-swapped`, 서버가 SHA-256 불일치 경고를 남기고 `ocroff`로 시작), 변수를 빈 값으로 둔(`E-emptyenv`) 세 서버 모두 `parse_signature`만 `ocroff`로 바뀌고 `view_signature`는 `pm1:vo1` 그대로였습니다. 서버마다 패키지 3건의 `head.json` 서명이 health와 같았습니다 | 통과 | 3·0·0 | `run-sig2/sig-*.json`, `run-sig2/sig-judge.json`, `servers/X-swapped.log` |
| A1-1 | hwp·pdf·docx에 `outputs=package,chunks`, `package,markdown`, `package,chunks,markdown`을 기본 청크 옵션과 바꾼 청크 옵션(`chunk_ceiling=300`, `chunk_context_header=false`, `chunk_table_format=key_value`)으로 보낸 15건이 모두 `200 application/x-tar`였습니다. `head.json`·`pages/0001.svg`·`canonical.json`·`complete.json`과 요청한 `chunks.json`·`markdown.md`가 있었고, 끝 차례가 `search.json → canonical.json → chunks.json → markdown.md → complete.json`(요청한 것만)이었으며, 받는 쪽 검증과 `open_package()`를 모두 통과했습니다 | 통과 | 15·0·0 | `run-M2/results-a1.json`의 `A1-1`, `run-M2/open_check.json` |
| A1-2 | 위 tar의 `chunks.json`의 `chunks`가 같은 옵션의 `outputs=chunks` 응답 배열과 JSON 값으로 같았고(12건, 바꾼 옵션은 청크 수를 hwp 2→9, pdf 2→6, docx 165→609로 바꿈), `markdown.md`가 `outputs=markdown` 본문과 바이트로 같았습니다(9건) | 통과 | 21·0·0 | `run-M2/results-a1.json`의 `A1-2` |
| A1-3 | hwp·pdf·docx에 `key`를 주고 `package,chunks,markdown`을 받았습니다. `chunks.json`·`markdown.md`의 tar 페이로드는 평문을 포함하지 않고 길이가 평문+28바이트(nonce 12, 태그 16)였으며, 받는 쪽이 키로 풀어 `files` 해시와 맞췄고, 다른 키로는 `InvalidTag`였습니다. `open_package(data, key)`는 3건 모두 열렸고 키 없이는 `PACKAGE_CORRUPT`로 거부했습니다 | 통과 | 3·0·0 | `run-M2/results-a1.json`의 `A1-3`, `run-M2/open_check.json` |
| A1-4 | 모델 없는 develop 서버와 512f031 서버에 `outputs=package`를 보낸 12건(hwp 4, hwpx 1, pdf 2, docx 2, xlsx 1, pptx 1, png 1)을 비교했습니다. 200인 11건은 항목 이름·차례, 512바이트 tar 헤더(허용 필드 밖), 페이로드, 패딩, 끝 블록이 같았고, 다른 곳은 C0-2 예외뿐이었습니다. `head.json`은 새 키 세 개(`parse_signature`·`view_signature`·`package_encoding`)를 빼고 같은 직렬화로 되돌리면 바이트가 같았고 `package_encoding`은 `identity`였습니다. `complete.json`은 `files["head.json"]`만 바꾸면 바이트가 같았습니다. tar 길이도 11건 모두 같았습니다. PNG 입력은 두 서버 모두 같은 본문의 `501`이었습니다 | 통과 | 12·0·0 | `run-base2/compare.json`의 `check`가 `A1-4 outputs=package`인 줄, `run-base2/new/`, `run-base2/base/` |
| A2-1 | `include_index=true`, `package_encoding=gzip`, `image_format=webp`, `key`를 함께 준 tar 5건(hwp 2, docx 1, pdf 2, 항목 합계 454개)에서 받는 쪽이 `entries`만으로 모든 항목을 잘라 복호화·해제했고, SHA-256·`raw_size`가 `files`와 모두 같았습니다. `entries` 위치는 스트림에서 직접 기록한 위치와 같았고, gzip 항목은 문서별로 6·104·96·6·6개(합계 218개)였습니다. 같은 입력의 `/v1/jobs` 결과는 키 없이 tar 바이트가 `/v1/convert`와 같았고, 키를 주면 복호화한 모든 항목·`complete.json`·항목 위치가 같았습니다. 한 바이트를 바꾼 tar는 받는 쪽이 `InvalidTag`로 잡았습니다 | 통과 | 7·0·0(tar 5, 작업 API 비교 1, 변조 1) | `run-M3/results-a2.json`의 `A2-1`, `run-M3/tars/001~009` |
| A2-2 | 위 5건에서 `page_images["1"]`이 `pages/0001.svg`의 `../images/...` 참조와 같았고(issue7333의 1쪽은 그림이 없어 둘 다 빈 목록), 모든 쪽(1·50·46·1·1쪽, 합계 99쪽)도 같았습니다 | 통과 | 5·0·0 | `run-M3/results-a2.json`의 `A2-2` |
| A2-3 | 4000×3000 PNG 입력과 그 PNG를 담은 PDF에 `image_format=webp&image_max_side=2000`을 보내 두 tar 모두 그림이 `images/<ref>.webp` 하나였고, 받는 쪽이 WebP 헤더에서 읽은 크기가 2000×1500이었으며, `pages/0001.svg`의 `href`도 같은 `.webp`를 가리켰습니다. 파일 이름의 ref는 정본 안 그림 ref와 같았고, PNG 입력에서는 입력 파일의 SHA-256과 같았습니다(원본 바이트 기준 ref 유지) | 통과 | 2·0·0 | `run-M3/results-a2.json`의 `A2-3`, `run-M3/tars/010-a2-3-png.tar`, `011-a2-3-pdf.tar` |
| A2-4 | 새 필드를 하나도 주지 않은 요청을 두 서버에 보내 비교했습니다. 필드 없는 패키지 12건과 `/v1/jobs` 패키지 3건은 A1-4와 같은 규칙으로 C0-2 예외 말고는 같았습니다. `outputs=canonical`·`markdown`·`chunks`·`canonical,markdown,chunks` 48건은 상태 코드와 Content-Type이 같았고, 36건은 바이트가 같았으며, 12건(hwp·pdf 정본이 든 응답)은 `engine_log.timings[*].ms`(실행 시간 측정값)만 달랐습니다. 이 값은 같은 develop 서버에 두 번 보내도 달라지므로 바뀐 동작이 아닙니다(`canonical_diff.py` 출력, 5.5절) | 통과 | 63·0·0 | `run-base2/compare.json`의 `A2-4` 줄, `run-base/canonical-diff/` |

### 4.1 fix17 WebP 동시 상한

`M-model` 서버에 `image_format=webp`, `include_index=true`, `ocr_images=false` 요청 8건(3,600만 화소 RGBA PNG 2건, 3000×3000 그림 3장 PDF 2건, issue7333 hwp 2건, 4000×3000 PNG 1건, 그 PDF 1건)을 barrier로 동시에 보냈습니다. 8건 모두 200이었고 받는 쪽 검증을 통과했으며, 모든 tar에 WebP 그림이 있었습니다(1·1·3·3·62·62·1·1개). 8건이 12.9초 안에 끝났고, 서버 주 프로세스의 최대 RSS(`/proc/<pid>/status`의 `VmHWM`)는 218,888kB에서 983,772kB로 늘었습니다. 근거는 `run-M4/results-webp.json`의 `WEBP-CONC`입니다. 동시에 도는 변환이 실제로 두 개를 넘지 않았는지는 실서버에서 세지 않았고, 시험 `tests/acceptance/test_req_srv_040_webp_images.py`(5.2절 묶음에 포함, 통과)가 봅니다.

## 5. 시험

시험 환경 변수는 공통 규칙의 값(`REA_HWP_CORPUS`, `DOCENGINE_TEST_LO_IMAGE`, `DOCENGINE_TEST_LO_COMMAND`, `DOCPARSE_CONTRACT_JSON`, `DOCENGINE_KATEX`)에 `TMPDIR=<worktree>/data/tmp`와 playwright chromium headless shell 1248 경로의 `DOCENGINE_CHROMIUM`을 더했고, `DOCENGINE_OCR_MODEL_DIR`은 주지 않았습니다(`data/mission17/accept17/scripts/testenv.sh`). worktree의 `data/`에는 시험이 찾는 `models`, `odl-bench`, `docx-sample`을 주 checkout `data/`의 기호 링크로 연결했습니다.

### 5.1 viewer/dist가 필요한 시험 20건

worktree `viewer`에서 `npm ci && npm run build`로 `viewer/dist`(`app`, `viewer.js`, `viewer.mjs`)를 만들었습니다. `git log 512f031..HEAD -- viewer`는 비어 있어, 이번 차수에서 viewer 소스는 바뀌지 않았습니다.

```bash
uv run --python 3.12 pytest -q -p no:cacheprovider tests/unit/test_review_server.py tests/unit/test_review_browser.py \
  "tests/bench/test_perf.py::test_perf_command_writes_all_eight_thresholds"
# 55 passed, 1 warning in 31.96s
```

어느 20건이 viewer/dist에 걸리는지는 viewer/dist가 없는 `git archive HEAD` 사본에서 같은 세 묶음을 돌려 정했습니다. 4건 실패와 16건 오류로 정확히 20건이 깨졌고(`tests/viewer20-nodist.out`, `4 failed, 35 passed, 1 warning, 16 errors in 23.89s`), 그 20건의 id(`tests/viewer20-ids.txt`)만 worktree에서 다시 돌려 모두 통과했습니다.

```bash
uv run --python 3.12 pytest -q -p no:cacheprovider $(cat tests/viewer20-ids.txt)
# 20 passed, 1 warning in 22.19s
```

### 5.2 서버·패키지 시험 묶음

```bash
uv run --python 3.12 pytest -q -p no:cacheprovider tests/acceptance/test_req_srv_*.py tests/acceptance/test_req_ver_*.py \
  tests/unit/server tests/acceptance/test_req_eng_047_flow_package.py tests/acceptance/test_req_mod_002_canonical_input.py \
  tests/acceptance/test_req_view_007_toc.py tests/acceptance/test_req_api_001_public_api.py tests/unit/test_render_page_only.py
# 371 passed, 1 warning in 173.97s (0:02:53)
```

뒤의 다섯 파일은 서버 묶음 밖에서 `read_package`·`open_package`·`build_package`·`stream_head`를 부르는 시험입니다. 첫 실행(`tests/server-package.out`)은 `test_req_srv_038_package_bundle.py`의 A1-1 pdf·docx 두 건이 「표본이 없다」는 단언으로 실패했습니다. worktree `data/`에 `odl-bench`와 `docx-sample` 링크가 없었기 때문이며, 링크를 연결한 뒤 같은 명령을 새 출력 파일(`tests/server-package-2.out`)로 다시 돌린 결과가 위 371건 통과입니다.

fix17이 바꾼 `src/docengine/server/outputs.py`를 서버 패키지 경유로 import하는 시험 가운데 위 묶음 밖의 두 파일도 돌렸습니다.

```bash
uv run --python 3.12 pytest -q -p no:cacheprovider tests/acceptance/test_req_eng_004_memory_limit.py tests/acceptance/test_req_view_006_flow_views.py
# 62 passed, 1 warning in 671.76s (0:11:11)
```

### 5.3 A6-2를 대신하는 시험

```bash
uv run --python 3.12 pytest -v -p no:cacheprovider tests/acceptance/test_req_ver_010_signatures.py
# test_req_ver_010_a6_2_bumping_view_output_version_changes_only_view_signature PASSED
# 6 passed, 1 warning in 2.16s
```

A6-2는 실서버(4절 `V-vo2-model`)로도 확인했으므로 이 시험은 보조 근거입니다.

### 5.4 공통 확인 명령(`check`)

```bash
uv run --python 3.12 pytest -q -p no:cacheprovider tests/acceptance/test_req_srv_001_package.py \
  tests/acceptance/test_req_srv_006_encryption.py tests/acceptance/test_req_srv_020_server.py \
  tests/acceptance/test_req_srv_023_streaming.py tests/acceptance/test_req_srv_025_result_keys.py \
  tests/acceptance/test_req_srv_034_jobs.py tests/acceptance/test_req_ver_001_versions.py
# 93 passed, 1 warning in 43.00s
```

### 5.5 `outputs=canonical` 차이 확인

`scripts/canonical_diff.py`로 같은 문서를 develop에 두 번, 512f031에 한 번 보내 다른 JSON 경로를 찾았습니다. 그 결과 `01030000000118.pdf`는 develop 두 번 사이와 develop·512f031 사이 모두 `engine_log.timings[1].ms`와 `timings[2].ms` 두 값만, `hwp-img-001.hwp`는 `timings[0~2].ms` 세 값만 달랐습니다.

## 6. 전체 pytest를 다시 돌리지 않은 근거

- package17의 전체 pytest는 `36ca542`에서 3,627건 통과였고, 실패 20건은 viewer/dist가 없어서 생겼습니다(mission 기록 package17 `check` 줄).
- develop `5c11b44`의 트리는 `36ca542`의 트리와 같습니다. `git rev-parse 5c11b44^{tree} 36ca542^{tree}`가 둘 다 `1e7c92d7864422251995c58975906f37abde8f90`입니다.
- 그 뒤 develop에 들어온 것은 fix17뿐이며, 바뀐 범위는 아래와 같습니다. 소스는 `src/docengine/server/outputs.py` 하나이고 나머지는 시험 세 파일과 문서입니다.

```text
$ git diff 5c11b44..HEAD --stat
 docs/api/README.md                                 |   8 +-
 docs/mission/package17.md                          |   8 +
 docs/spec/openapi.yaml                             |  28 +--
 src/docengine/server/outputs.py                    | 131 +++++++-------
 .../acceptance/test_req_srv_038_package_bundle.py  |  37 ++++
 tests/acceptance/test_req_srv_039_gzip_index.py    |  77 +++++++++
 tests/acceptance/test_req_srv_040_webp_images.py   | 191 +++++++++++++++++++--
 7 files changed, 394 insertions(+), 86 deletions(-)
```

- 바뀐 시험 세 파일은 5.2절 묶음에 들어 있고, `outputs.py`를 import하는 시험 파일(서버 패키지 경유 포함)은 5.1~5.2절에서 모두 돌렸습니다. package17에서 실패한 20건은 5.1절에서 통과했습니다.

## 7. 확인하지 못한 것

- C0-2의 두 번째 예외(원래 `image/webp`인 문서 속 그림의 `.bin`→`.webp` 이름 변화)는 실서버에서 관찰하지 못했습니다. 비교 스크립트는 이 경우를 허용하도록 썼지만, 고른 표본에 그런 그림이 없어 이름이 바뀐 항목이 0건이었습니다(`run-base2/compare.json`의 `notes`가 모두 빈 목록).
- A6-3의 「OCR 모델을 바꾸면」은 고정 SHA-256과 다른 모델 파일을 넣은 경우로 봤습니다. 서버는 이때 모델을 쓰지 않고 `ocroff`로 시작하므로, 다른 유효 모델로 바꿔 표지가 다른 값이 되는 경우는 실서버로 만들 수 없었습니다.
- A6-2의 실서버 확인은 저장소 상수를 바꾸지 않고 `git archive` 사본의 상수 한 줄을 바꾼 서버로 했습니다.
- WebP 변환이 동시에 두 개를 넘지 않는다는 상한 자체는 실서버에서 세지 않았습니다. 실서버에서는 8건 동시 요청이 실패 없이 끝났다는 것과 주 프로세스 최대 RSS만 확인했습니다.
- A2-3을 docx 입력으로는 보지 않았습니다. docx는 LibreOffice가 그림을 PDF로 옮기며 다시 인코딩하므로, 원본 그림이 그대로 들어오는 PNG·PDF 입력으로 확인했습니다.
- PNG 입력은 모델 없는 서버에서 develop과 512f031 모두 같은 본문의 `501`이어서, 그 문서의 A1-4·A2-4는 패키지 바이트가 아니라 상태 코드와 본문 일치로만 봤습니다.
- 전체 pytest와 정적 검사(ruff·mypy)는 실행하지 않았습니다. 이 노드는 코드를 바꾸지 않았고, 전체 pytest를 생략한 근거는 6절에 있습니다.
