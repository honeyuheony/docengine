# 평가 묶음 v2 목록

이 폴더는 요구사항 정의서 16.2절의 평가 묶음 v2 목록을 담는다. 문서 파일은 저장소에 넣지 않고, 묶음마다 문서의 위치·SHA-256·출처·라이선스·정답 종류만 CSV로 둔다. 재배포가 허용된 문서도 지금은 저장소에 넣지 않았다(REQ-QA-021). 실제 파일은 저장소 밖 폴더에 두고 `tools/fetch_corpus.py`로 내려받거나 대조한다.

## 목록 파일

| 파일 | 묶음 | 건수 | `--root`로 지정할 폴더 |
|---|---|---|---|
| `h1.csv` | H1 한글 말뭉치(hwp5) | 548 | rea-hwp 말뭉치 폴더(예: `/home/kwh1019/tools/hwp-corpus`, 환경 변수 `REA_HWP_CORPUS`) |
| `p.csv` | P 공개 벤치마크(opendataloader-bench 200건, OmniDocBench 1651쪽) | 1851 | `fetch_corpus.py --bundle p --out <폴더>`로 내려받은 폴더 |
| `p-pdf.csv` | P의 opendataloader-bench PDF 200건을 입력 PDF 자체로 채점하는 묶음(TH-04 대리 측정) | 200 | `p.csv`와 같은 폴더 |
| `o-docx-seed.csv` | O 오피스 화질 묶음의 docx 시작 표본 | 37 | M0 조판 시간 측정에 쓴 docx 폴더(예: `/home/kwh1019/proj/docengine/data/docx-sample/lo-timing-20261101`) |
| `parse-gold.csv` | 파싱 품질 정답 묶음(docx 73, pptx 73, xlsx 24, hwpx 143, 이미지 56: 영어 30, 한국어 26). 채점 척도는 `docs/spec/parse-quality.md` | 369 | 아래 「parse-gold 폴더 구성」의 폴더 |
| `benchmarks.yaml` | P 묶음 벤치마크 세 개의 고정 revision·규모·라이선스·확인 방법 | 3 | — |

`p-pdf.csv`의 정답은 입력 PDF 자체이고(`truth_location`이 `location`과 같다), 점수판은 정답을 MuPDF로 읽고 PDF 엔진은 문서를 PDFium으로 읽는다. 16.2절 표에 TH-04를 쓰는 묶음이 없어 이 묶음의 TH-04 값은 대리 측정이다.

H1은 rea-hwp 말뭉치의 `manifest.csv` 561행 가운데 `other/` 아래 13건을 뺀 548건이다(rea-hwp bench와 같은 기준). 요구사항 표의 최소 규모(hwp5 513건)를 넘는다. 정답 PDF는 같은 폴더의 `ref2022/` 아래에 문서와 같은 상대 경로로 있다.

## 열

| 열 | 뜻 |
|---|---|
| `doc_id` | `<묶음>:<문서 이름>` 형태의 고유 이름 |
| `bundle` | 묶음 이름(`h1`, `p`, `p-pdf`, `o-docx-seed`) |
| `format` | 파일 형식(확장자) |
| `location` | `--root` 폴더 기준 상대 경로. 상위 폴더를 가리키는 경로와 절대 경로는 쓰지 않는다 |
| `sha256`, `bytes` | 문서 파일의 SHA-256과 크기 |
| `source` | 원래 출처 URL. 가능하면 커밋이나 revision을 고정한 주소를 쓴다 |
| `license_or_terms` | 출처가 밝힌 라이선스나 이용 조건 |
| `truth_kind` | 정답 종류. `reference_pdf`(원본 프로그램 인쇄 PDF), `reviewed_md`(사람이 검수한 md), `benchmark_gt`(벤치마크가 배포한 정답), `structure_gold`(원본 XML·공개 벤치마크 정답에서 docengine과 독립된 생성기 `tools/parse_gold`로 만든 제목·표·차례 구조 정답 JSON), `pending`(정답을 아직 만들지 않음) |
| `truth_location`, `truth_sha256` | 정답 파일의 상대 경로와 SHA-256 |
| `truth_method`, `truth_reviewer` | 정답을 만든 방법과 검수자(REQ-QA-005). 기록이 없으면 「기록 없음」이라고 적는다 |
| `redistributable` | 저장소에 넣어도 되는지. `yes`는 문서 자체에 재배포 허용 조건이 붙은 경우만 쓴다. 표본을 담은 저장소의 라이선스만 알고 문서 개별 권리를 확인하지 못했으면 `unknown`이다 |
| `notes` | 그 밖의 기록 |

## parse-gold 폴더 구성

`--root`(채점 때는 `REA_HWP_CORPUS`)로 줄 폴더 아래에 다음이 있어야 한다. 앞의 여섯은 다른 묶음과 같은 표본 폴더다.

| 하위 폴더 | 내용 |
|---|---|
| `docx-sample`, `pptx-sample`, `xlsx-judge` | o-office와 같은 표본(GOV.UK·LibreOffice·Apache POI) |
| `docx-judge/docling`, `pptx-judge/docling` | docling 커밋 0fa0918의 `tests/data` 표본(MIT) |
| `odl-bench` | opendataloader-bench 커밋 7af1d8f(이미지 표본의 원본 PDF와 정답 md) |
| `hwp-corpus` | rea-hwp 말뭉치 폴더. `_clones/hwpjs`(hwpjs 커밋 e095e1c, MIT)의 hwpx와, 한국어 이미지 표본의 원본인 `ref2022/`(말뭉치 hwp를 한글 2022로 변환한 PDF)·`manifest.csv`(그 hwp의 출처·이용 조건)를 쓴다 |
| `bench/parse-gold/inputs` | 이 묶음을 만들며 내려받은 표본: Apache POI 커밋 39edce9의 `test-data/slideshow` pptx, rhwp 커밋 981ce66의 `fuzz/corpus/parse_hwpx`, hwpxlib 커밋 5c41a49의 hwpx. 행마다 `source`에 커밋을 고정한 주소가 있다 |
| `bench/parse-gold/image`, `bench/parse-gold/gold` | `tools/parse_gold build`가 만든 이미지 표본(PNG)과 정답 JSON |

o-office에서 가져온 docx·pptx·xlsx는 그 목록의 행을 모두 쓴다(정답 블록이 없는 pptx도 남는다). 나머지 폴더에서는 암호 문서, 정답 생성기가 읽지 못하는 파일, 정답 블록이 하나도 없는 파일을 고르지 않는다. 형식별 선정 규칙은 `tools/parse_gold/select.py`에 있다.

## 정답이 없는 묶음

아래 묶음은 목록에 넣을 정답이 아직 없어서 빈 목록 파일을 만들지 않았다.

| 묶음 | 최소 규모(16.2절) | 없는 이유 |
|---|---|---|
| H2 | hwpx 100 | 정답은 한글로 인쇄한 PDF인데, hwpx 저장본과 그 PDF를 만들 한글 설치 PC가 아직 없다. 공공기관 공개 hwpx도 모으지 않았다 |
| H3 | hwp3 30 | hwp3 엔진이 M3 범위이고, 정답 PDF를 만들 한글 설치 PC가 없다. 표본도 모으지 않았다 |
| O | 480 | docx 37건만 `o-docx-seed.csv`에 시작 표본으로 두었다. 정답인 Word·Excel 인쇄 결과를 만들 Office 설치 Windows PC가 없어 정답 종류는 `pending`이다. pptx·xlsx·doc·ppt·xls·odt·odp·ods 표본은 아직 없다 |
| K | 295 | 정답은 사람이 검수한 md이며 검수를 시작하지 않았다 |
| R | 300쪽 | AI Hub 공공행정문서 OCR 표본은 이용 승인을 받지 않았고, 대신 쓸 공개 스캔 문서도 모으지 않았다 |
| P의 olmOCR-bench | PDF 1,403개 | 이 기계에 내려받은 사본이 없어 고정 revision을 확인하지 못했다. `benchmarks.yaml`의 revision을 채운 뒤 내려받고 목록을 만든다 |
| 추가 묶음 | 선별·서식 정답·표 칸 상자·결함 주입·퍼징·뷰어 성능·수식 정답·쪽을 넘는 표·균등 배분 | 각 묶음의 정답과 표본 선정 기준을 아직 정하지 않았다 |

## 명령

```sh
# 저장소 밖 폴더의 파일 해시를 목록과 대조한다. 불일치나 없음이 있으면 종료 코드 1이다.
uv run python tools/fetch_corpus.py --verify --bundle h1 --root /home/kwh1019/tools/hwp-corpus

# benchmarks.yaml의 고정 revision으로 공개 벤치마크를 내려받는다. --dry-run은 명령만 출력한다.
uv run python tools/fetch_corpus.py --bundle p --out /path/to/bench --dry-run

# 행마다 source URL에서 내려받아 location에 저장하고 해시를 대조한다.
uv run python tools/fetch_corpus.py --bundle o-docx-seed --out /path/to/docx
```
