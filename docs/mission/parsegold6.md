# mission-9 parsegold6 노드: 오피스·이미지·hwpx 파싱 품질 정답 세트와 척도

hwp는 한컴 정답 PDF와 docparse 대조로, pdf는 opendataloader-bench(ODL)로 파싱 품질을 측정해 왔다. docx·pptx·xlsx·hwpx·이미지는 제목·표 구조가 맞는지 측정한 적이 없어서, 이 형식들의 LLM용 파싱(정본의 본문 트리, md·청크의 입력)이 잘 되는지 판단할 수 없었다. 이 노드는 그 측정 수단을 만든다. 파싱 규칙은 고치지 않았다.

- 출발 커밋: 4c3e531. 이 노드의 커밋은 채점 코드(`src/docengine/bench/structure*.py`, `cli.py`의 분기)와 정답 생성기(`tools/parse_gold`), 목록, 문서만 더한다. 엔진 코드(`src/docengine/engines`·`model`·`view` 등)는 4c3e531과 같다(`git diff 4c3e531 HEAD -- src`가 bench 세 파일과 `cli.py`만 보인다).
- 척도 정의: `docs/spec/parse-quality.md`(PQ-01~05). 기존 TH 번호는 바꾸지 않았다.
- 목록: `corpus/manifest/parse-gold.csv`(343건).

## 1. 자료(c1)

| 형식 | 건수 | 출처(커밋 고정) | 라이선스 | 고른 규칙 |
|---|---:|---|---|---|
| docx | 73 | o-office의 docx 37건(GOV.UK 13, LibreOffice 시험 자료 등), docling 0fa0918 `tests/data/docx` 36건 | OGL v3·MPL-2.0·MIT·OASIS 고지 등(행마다 `license_or_terms`) | 두 폴더 전부 |
| pptx | 73 | o-office의 pptx 45건(LibreOffice `sd/qa/unit/data/pptx`), docling 8건, Apache POI 39edce9 `test-data/slideshow` 20건 | MPL-2.0·MIT·Apache-2.0 | POI는 내려받은 84건 가운데 정답 글 블록(제목·문단) 20개 이상인 파일을 SHA-256 차례로 최대 25건(조건을 채운 파일이 20건이었다) |
| xlsx | 24 | o-office의 xlsx 6건, Apache POI 39edce9 `test-data/spreadsheet` 18건 | Apache-2.0 | POI 353건 가운데 1MiB 이하, 이름에 clusterfuzz 없음, 값 있는 셀 20개 이상인 파일을 SHA-256 차례로 18건 |
| hwpx | 143 | hwpjs e095e1c 40건, rhwp 981ce66 `fuzz/corpus/parse_hwpx` 76건, hwpxlib 5c41a49 `testFile` 27건 | MIT·MIT·Apache-2.0 | 세 폴더에서 정답 생성기가 읽고 정답 블록이 하나 이상인 파일 전부 |
| 이미지 | 30 | ODL 7af1d8f의 PDF 1쪽을 pymupdf로 200dpi PNG로 그림, 정답은 ODL 정답 md | Apache-2.0(데이터 출처 DP-Bench, MIT) | 문서 id 차례로 정답 md에 표가 있는 문서 12, 표 없이 제목이 있는 문서 12, 둘 다 없는 문서 6 |

- 새로 내려받은 자료는 POI `test-data/slideshow` pptx 84건(22MB), rhwp `fuzz/corpus/parse_hwpx` hwpx 81건(1.7MB), hwpxlib `testFile` hwpx 48건이다. 모두 이 worktree의 `data/bench/parse-gold/inputs` 아래에 두었고, 행마다 `source`에 커밋을 고정한 원본 주소가 있다. 저장소에는 문서를 넣지 않았다. 웹에서 모은 문서(POI 발표 자료)와 사용자가 오류 보고에 붙인 문서(hwpxlib)가 섞여 있어 문서 개별 재배포 권리는 확인하지 못했다(`redistributable`은 `unknown`).
- python-hwpx(Apache-2.0)의 hwpx도 내려받기 시작했지만, 그 라이브러리가 만든 합성 시험 파일이 수백 건이라 형식 값이 그쪽으로 쏠려서 쓰지 않고 멈췄다. 받은 일부는 `data/bench/parse-gold/unused-python-hwpx-partial`에 옮겨 두었다.
- 고르지 않은 파일: POI pptx 84건 가운데 읽지 못함 1·정답 블록 없음 20·글 블록 20개 미만 43, POI xlsx 353건 가운데 읽지 못함 27·값 없음 33, hwpjs 46건 가운데 암호 문서 1·정답 블록 없음 5, rhwp 81건 가운데 정답 블록 없음 5, hwpxlib 48건 가운데 정답 블록 없음 21. o-office에서 가져온 행은 정답 블록이 없어도 모두 썼다(docx 4건, pptx 20건, xlsx 1건이 이렇다. 예측에 제목·표가 생기면 정밀도에만 닿는다).
- `tools/fetch_corpus.py --verify --bundle parse-gold --root <이 worktree의 data>`: 일치 343, 불일치 0, 없음 0.
- 정답 내용(정답 JSON에서 셈):

| 형식 | 문서 | 제목(있는 문서) | 문단 | 표(있는 문서) | 표 칸 | 블록 없는 문서 |
|---|---:|---:|---:|---:|---:|---:|
| docx | 73 | 2,688(40) | 25,481 | 1,134(33) | 150,955 | 4 |
| pptx | 73 | 314(28) | 2,594 | 30(16) | 719 | 20 |
| xlsx | 24 | 0 | 0 | 61(23) | 57,444 | 1 |
| hwpx | 143 | 66(7) | 2,273 | 430(89) | 7,507 | 0 |
| 이미지 | 30 | 17(14) | 191 | 17(12) | 590 | 0 |

- root 폴더(채점 때 `REA_HWP_CORPUS`)에는 기존 표본 폴더 외에 rea-hwp 말뭉치를 `hwp-corpus`라는 이름으로 연결해야 한다(이 worktree는 `data/hwp-corpus` 기호 링크로 연결했다).

## 2. 정답 만드는 방법과 한계(c1)

정답 생성기 `tools/parse_gold`는 표준 라이브러리(`zipfile`, `xml.etree`, `html.parser`)로 원본 XML과 ODL 정답 md를 직접 읽는다. 이미지 표본을 그릴 때만 점수판 묶음의 pymupdf를 쓴다. docengine·docparse를 import하지 않으며, `tests/bench/test_parse_gold.py`가 두 가지로 고정한다. 하나는 생성기 소스의 모든 import 문을 AST로 모아 `docengine`·`docparse`가 없는지 보는 것이고, 다른 하나는 격리 모드(`python -I`) 프로세스에서 생성기 모듈을 모두 불러 합성 docx를 읽은 뒤 `sys.modules`에 docengine·docparse 모듈이 하나도 없는지 보는 것이다. `blocks.py`에 `from docengine import api`를 일부러 넣으면 두 시험이 모두 실패하는 것을 확인했다.

예 대신 쓴 방법: 과제 설명은 python-docx·python-pptx·openpyxl을 예로 들었지만 새 의존성(uv.lock 변경) 없이 같은 정보를 얻을 수 있어 XML을 직접 읽었다. openpyxl도 셀의 저장 값을 돌려주므로 xlsx 정답의 뜻은 같다.

형식별 정답 규칙은 `docs/spec/parse-quality.md` 「형식별 정답 규칙」에 있다. 정답 방법 때문에 생기는 한계는 다음과 같다.

| 형식 | 한계 | 영향 |
|---|---|---|
| docx | 개요 수준이 없고 글자 크기·굵기·번호만으로 만든 제목은 정답에서 문단이다(손 대조 1의 「1. Guidance」) | 엔진이 서식으로 제목을 찾으면 PQ-01에서 정답에 없는 제목으로 센다 |
| docx | 자동 번호(「1.」, 「1.1」)는 `w:t`에 없어 정답 글에 없다 | 엔진이 번호를 제목 글에 붙이면 제목 글이 달라진다 |
| docx | 스타일 단계의 `w:vanish`(숨긴 글)는 보지 않고 문단 직접 서식만 본다 | 스타일로 숨긴 글은 정답에 남는다 |
| pptx | 제목 자리 표시자가 아닌 사각형으로 만든 제목은 정답에서 문단이다(손 대조 5의 1번 슬라이드) | PQ-01 |
| pptx | 읽는 차례는 최상위 도형 왼쪽 위 모서리 (y, x) 차례라 두 단으로 놓인 글상자는 위아래가 섞인다. 묶음 도형 안쪽은 spTree 차례다 | PQ-05 |
| pptx | 차트·SmartArt·그림 속 글, 노트는 정답에 없다 | 엔진이 내도 글자 재현에는 닿지 않는다(재현율만 센다) |
| xlsx | 칸 글은 저장 값이다. 날짜는 일련번호(예 45000), 숫자는 저장 자릿수 그대로다 | 숫자는 반올림 규칙으로 맞대고 글자열에서 뺀다. 날짜 칸은 표시 값과 맞지 않아 PQ-03 칸 글 오류로 남는다 |
| xlsx | 숨긴 시트는 넣고 veryHidden 시트는 뺀다 | - |
| hwpx | 개요 문단 머리만 제목이다. 공공 문서에서 흔한 「글자 크기·굵기로 만든 제목」, 「1×1 표 안의 제목」은 정답에서 문단·표 칸이다(손 대조 11) | hwpx PQ-01의 정답 제목은 7개 문서의 66개뿐이다 |
| hwpx | 수식 스크립트는 정답 글에 없다 | - |
| 이미지 | 정답 md가 쪽 머리글·쪽 번호(예 「17」)를 문단으로 담고 그림 속 글도 일부 담는다. 강조 표지는 지웠다 | OCR이 이를 빠뜨리면 글자 재현이 낮아진다 |
| 이미지 | ODL 문서는 영어가 대부분이고 한국어 정답 md는 1건이다(이번 30건에는 없다) | 한국어 OCR 품질은 이 값으로 판단할 수 없다 |
| 모든 형식 | 사람이 검수한 정답은 손 대조한 15건뿐이다 | 나머지는 생성기 출력이다(`truth_reviewer`) |

## 3. 손 대조(c1)

형식마다 3건을 열어 정답 JSON과 원본(원본 프로그램이 만든 정답 PDF, LibreOffice로 만든 PDF, hwpx 안의 한글 미리보기 `Preview/PrvText.txt`·`PrvImage.png`, 이미지 자체)을 맞댔다. 대조 도중 정답 규칙 세 가지와 척도 정의 하나를 고쳤다(아래 「대조로 고친 것」). 목록의 `truth_reviewer`에 15건을 표시했다.

| # | 문서 | 맞댄 것 | 결과 |
|---|---|---|---|
| 1 | docx `govuk__02_Industrial_5G_Testbeds…Application_Form.docx` | Word가 만든 정답 PDF 1·2쪽 | 제목(Title 스타일) 1, 표 6×2·2×1·3×2(첫 두 행 열 병합)가 PDF와 같다. 「1. Guidance」「2. Application Form」은 화면에서 제목처럼 보이지만 Normal 스타일에 번호·16pt만 준 문단이라 정답에서 문단이다(규칙대로 맞고, 한계로 적었다). 머리글 「OFFICIAL SENSITIVE」는 빠졌다 |
| 2 | docx `word_tables.docx` | docling 정답 JSON | 표 7개의 행·열·병합·글이 모두 같다. 늦게 시작하는 행(`gridBefore`)도 같다 |
| 3 | docx `docx_sdt_table_cells.docx` | docling 정답 JSON, XML | docling에 없는 1×1 표 「Cover value」가 정답에 있다. XML에 실제로 있는 칸 하나짜리 표이고 docling이 그런 표를 버리는 것이다. 2×3 표는 같다 |
| 4 | pptx `tdf135843_export.pptx` | PowerPoint가 만든 정답 PDF | 3×3 표와 「FOO」는 맞았지만 PDF에 없는 문단 「1」이 정답에 있었다. 슬라이드 번호 자리 표시자였다 → 규칙을 고쳤다 |
| 5 | pptx `aptia.pptx`(POI) | LibreOffice로 만든 PDF 9쪽 | 5×2 표와 칸 글이 같다. 2번 슬라이드는 그림에서 제목이 맨 위인데 spTree에서는 본문 상자가 먼저였다 → 차례 규칙을 고쳤다. 1번 슬라이드 제목은 자리 표시자가 아닌 사각형이라 문단으로 남는다(한계) |
| 6 | pptx `powerpoint_sample.pptx` | docling 정답 md·JSON, 슬라이드 XML의 도형 위치 | 9×7 표(행 병합 R3 2행, R4 3행, 열 병합 Class1·Class2 3열)가 같다. docling은 도형을 위치 차례로 읽어 「With footnote」를 표 뒤에 둔다. 도형 위치(y 5.43M EMU > 표 1.95M)가 그 차례와 맞아 차례 규칙을 위치 기준으로 바꿨다. 바꾼 뒤 docling pptx 8건 전체에서 PQ-05 계산으로 맞대 보니 자리를 찾은 49개 블록이 모두 같은 차례였다 |
| 7 | xlsx `Tables.xlsx` | Excel이 만든 정답 PDF 1쪽 | 26×10 범위, 병합 머리글(「PRSI Liability」 2열, 「EXAMPLE 1」 10열)이 같다. 화면 값은 반올림한 표시 값(435.84 → 436, 8.38… → 8)이다 → 숫자 비교 규칙을 고쳤다 |
| 8 | xlsx `WithVariousData.xlsx`(POI) | LibreOffice로 만든 PDF | A1:C10 값이 같다. 시트 머리글 「This is the header on sheet 1」은 빠졌다. 값 없는 시트 2개를 notes에 셌다 |
| 9 | xlsx `customIndexedColors.xlsx` | Excel 정답 PDF, 통합 문서 XML | PDF에는 값이 없는데 정답에 「template」「#REF!」가 있었다. `veryHidden` 시트 `_TGK_HIDDEN`의 값이었다 → 규칙을 고쳤다(고친 뒤 이 문서의 정답은 블록이 없다) |
| 10 | hwpx `ParaHead.hwpx`(hwpxlib) | 한글 미리보기 글 | 글 자체가 단계를 말하는 문서다. 「개요1」 1단계, 「개요1-1」 2단계, 「개요2-1-1」 3단계로 21개 블록이 모두 맞고, 글머리·번호 문단 14개는 제목이 아니다 |
| 11 | hwpx `noori.hwpx`(hwpjs) | 한글 미리보기 글 | 3×4 표(둘째 칸 3열 병합)와 □·o 문단 차례가 미리보기와 같다. 보도자료 제목은 1×1 표 안의 글이라 정답에서 표 칸이다(한계) |
| 12 | hwpx `19439117_gokseong_voucher_form.hwpx`(rhwp) | 한글 미리보기 글, XML | 20×9 서식 표의 병합(「지원 대상자(청소년)」 2행, 제목 9열)과 칸 글, 생년월일 칸 안의 3×13 표 세 개가 미리보기와 같다. 첫 칸 「(앞쪽)」은 두 번째 `hp:run`에 있고 정답에 들어 있다 |
| 13 | 이미지 `odl-01030000000045.png` | 그림 | 9×3 표(머리 행, 7행, 합계 행)와 문단 차례가 같다. 쪽 머리글 「Civil Society Engagement」와 쪽 번호 「17」도 정답 문단이다 |
| 14 | 이미지 `odl-01030000000021.png` | 그림 | 장 번호 「2」와 「The Lost Homeland」가 제목, 문단 셋, 쪽 번호 「5」가 같다 |
| 15 | 이미지 `odl-01030000000008.png` | 그림 | 두 단 쪽이다. 정답은 왼쪽 단 → 그림 캡션 → 오른쪽 단 → 각주 차례이고 그림과 맞는다. 그림 속 글 「TASTE in HIGH LIFE」가 정답에 있다 |

손 대조와 별도로, docling 정답이 있는 docx 36건·pptx 8건을 기계로 맞댔다. 표 28개 가운데 23개, 제목 89개 가운데 78개가 똑같았다. 제목 차이 11개는 docling이 자동 번호(「1 Section 1」)를 제목 글에 넣은 표현 차이이고, 표 차이 5개는 docling이 칸 하나짜리 표를 버리거나 체크박스·수식 글을 다르게 쓴 것이다. 정답 생성기 쪽 오류는 찾지 못했다.

### 대조로 고친 것

| 커밋 | 내용 |
|---|---|
| bb20994 | pptx 슬라이드 번호·날짜·바닥글 자리 표시자를 뺌, pptx 슬라이드 안 차례를 제목 먼저·위치 차례로, xlsx veryHidden 시트를 뺌 |
| f3dc6e7 | 표 칸 숫자 비교: 자릿수가 적은 쪽의 반올림 폭 안이면 같은 값 |
| d43d2db | PQ-04·PQ-05의 표 글에서 숫자 칸을 뺌. 첫 시험 실행(아래 4.1절)에서 xlsx 글자 손실 5만여 자가 대부분 저장 값과 표시 값의 자릿수 차이인 것을 `Tables.xlsx`로 확인하고 정했다. 결과를 본 뒤 바꾼 정의이므로 여기에 적는다 |

## 4. 첫 측정(c2)

### 4.1 실행

| 결과 폴더(`data/bench/parsegold6/`) | 채점 코드 | 쓰임 |
|---|---|---|
| `pq-7d685b6` | 7d685b6 | 시험 실행. 손 대조로 정답 규칙을 고치기 전이라 342건까지 채점하고 멈췄다(`report.json` 없음). xlsx 글자 손실이 표시 형식 차이라는 것을 여기서 찾았다 |
| `pq-c6091ef` | c6091ef | 정답 규칙·숫자 비교·숫자 칸 제외를 고친 뒤 끝까지 돌린 실행. 표 위치 맞춤을 고치기 전 값이다 |
| `pq-c5fe1b5` | c5fe1b5 | **최종 값**. 아래 표는 모두 이 실행의 `report.json`이다 |

- 엔진 코드는 세 실행 모두 4c3e531과 같다. `report.json`의 `context.source`가 `{"commit": "c5fe1b5…", "src_changed": false}`다.
- 명령: `REA_HWP_CORPUS=<이 worktree의 data> DOCENGINE_OCR_MODEL_DIR=<data/models/ocr> uv run docengine bench --corpus parse-gold --engine docengine --jobs 3 --out data/bench/parsegold6/pq-c5fe1b5`(12분 32초, 시작 때 1분 부하 13.2, 가용 메모리 8.9GB. 다른 작업자의 o-office 측정과 같이 돌았다). 오피스 형식은 다른 점수판과 같은 Docker LibreOffice 명령으로 조판했다(엔진 기록에 `libreoffice`가 있다).
- `pq-c6091ef`와 `pq-c5fe1b5`의 예측 파일 343개는 처리 시간을 빼면 모두 같다. 두 실행의 값 차이는 채점 코드(c5fe1b5의 표 위치 맞춤)에서만 온다.

### 4.2 형식별 값

근거: `data/bench/parsegold6/pq-c5fe1b5/report.json`의 `formats.<형식>`. PQ-03s는 칸 위치·병합만 본 값이다.

| 형식 | 문서(엔진 실패) | PQ-01 제목 F1(글) | PQ-02 제목 F1(글·단계) | PQ-03 표 칸 일치 | PQ-03s | PQ-04 글자 재현 | PQ-05 읽는 차례 |
|---|---:|---|---|---|---|---|---|
| docx | 73(0) | 0.9948 (2,688/2,688 맞음, 예측 2,716) | 0.9948 | 1.0000 (1,134표) | 1.0000 | 0.999994 (4,606,206/4,606,233) | 1.0000 (11,897/11,897, 정답 블록 26,417) |
| pptx | 73(1) | 0.9515 (314/314, 예측 346) | 0.9515 | 1.0000 (30표) | 1.0000 | 0.9419 (92,565/98,275) | 0.9962 (1,587/1,593) |
| xlsx | 24(0) | 값 없음(정답 제목 0, 예측 0) | 값 없음 | 0.9709 (60.19/62) | 0.9793 | 1.0000 (204,856/204,856) | 1.0000 (40/40) |
| hwpx | 143(0) | 0.6735 (66/66, 예측 130) | 0.6633 (단계 맞음 65) | 0.9977 (429/430) | 0.9977 | 0.999886 (113,891/113,904) | 1.0000 (1,455/1,455) |
| 이미지 | 30(0) | 0.0 (0/17, 예측 0) | 0.0 | 0.1764 (3.00/17, 예측 표 6) | 0.2312 | 0.9039 (35,801/39,606) | 0.9548 (169/177) |

- 참고 목표(판정 아님): TH-23 제목 F1 docx·hwpx ≥ 0.90, TH-26 표 구조 docx·hwpx·xlsx ≥ 0.90(TEDS라 PQ-03과 눈금이 다르다), TH-22 읽는 차례 image ≥ 0.90, 그 밖 ≥ 0.95. 이 묶음은 대리 측정이라 통과·실패를 적지 않는다.
- docx·xlsx·hwpx 값이 1.0에 가까운 것은 정답과 docengine이 같은 원본 구조(개요 수준, 표 병합 표시)를 읽기 때문이다. 이 값은 「원본에 적힌 구조를 잃지 않는가」를 보여 주고, 「원본에 적히지 않은 구조(서식만으로 만든 제목, 선 없는 표)를 찾는가」는 보여 주지 않는다(2절의 한계).
- PQ-05의 `located`가 `eligible`보다 적은 것(docx 11,897/26,417)은 같은 글이 되풀이되는 블록(표 안의 「Yes」, 목록의 비슷한 문장)이 많아 유일 고정점이 없기 때문이다. 차례 오류가 아니다.
- 표 위치 맞춤을 고치기 전(`pq-c6091ef`) 값은 xlsx PQ-03 0.9301·PQ-03s 0.9569, 이미지 PQ-03 0.1712·PQ-03s 0.2260이었다. 나머지는 같다.

### 4.3 가장 많이 틀리는 원인 상위 다섯

척도 값을 가장 많이 깎는 차례로 골랐다. 수는 `report.json`의 `formats.<형식>.causes`와 문서별 `documents/<key>.json`에서 셌고, 원인은 예측 파일과 원본 XML·그림을 열어 확인했다.

| 순위 | 형식·척도 | 원인 | 수와 근거 | 정답 쪽 몫 |
|---|---|---|---|---|
| 1 | 이미지 PQ-01 | 이미지 엔진이 제목을 하나도 내지 않는다. 정답 제목 17개 가운데 10개는 같은 글의 문단으로, 7개는 다른 글과 합친 문단으로 나왔다 | `heading_as_paragraph` 10, `heading_missing` 7. 예: `odl-01030000000001`의 「7 Variants of SJ Observer Models」 | 없음 |
| 2 | 이미지 PQ-03 | 그림 속 표를 찾지 못한다. 정답 표 17개 가운데 예측 표는 6개이고, 맺은 6쌍 가운데 3쌍은 구조가 다르다 | `table_missing` 11(8개 문서), `table_structure` 3, `table_cell_text` 2 | 없음 |
| 3 | hwpx PQ-01 | 개요 제목이 하나도 없는 문서에서 엔진이 겉모양(번호·글자 크기·굵기)으로 제목을 고른다(`engines/hwpx/document.py`의 `_promote_by_look`). 정답은 개요 문단만 제목으로 보므로 64개가 정답에 없는 제목이 된다. 또 엔진은 이렇게 고른 제목의 등급 출처를 버리고 모두 `outline_level`로 적는다(`engines/hwpx/engine.py` 18행) | `paragraph_as_heading` 64, 모두 정답 제목이 0개인 14개 문서. 가장 큰 문서는 hwpxlib `testFile/error/20230728/test.hwpx`(34개, 「1. 행사개요」「라. 주요 프로그램」은 문단 모양·스타일 「바탕글」 모두 문단 머리 `NONE`) | 큼. 화면에서 제목인 문단이 많아 엔진이 맞고 정답이 좁을 수 있다. 다만 출처를 `outline_level`로 적는 것은 정답과 상관없는 엔진 쪽 문제다 |
| 4 | 이미지 PQ-04 | OCR 글 손실 3,805자. 상위 4개 문서(같은 책의 두 단 쪽, `odl-…08~11`)가 2,911자다. `…08`은 단 순서는 맞지만 쪽 아래 두 단 각주를 줄 단위로 섞어 읽어(「…a brief ac / stance used it… / count of the…」) 차례대로 맞춘 글자가 줄었다 | `letters_lost` 3,805(28개 문서). 섞어 읽기는 `…08`에서만 확인했고 `…09~11`은 확인하지 못했다 | 작음. 정답 md가 쪽 머리글·쪽 번호·그림 속 글을 담는 몫이 섞여 있다 |
| 5 | pptx PQ-04 | `keyframes.pptx`(POI)는 확장자는 pptx지만 주 문서 형식이 매크로 포함 발표 자료(`application/vnd.ms-powerpoint.presentation.macroEnabled.main+xml`)라 형식 판별(`engines/detect.py`의 `_OOXML_MAIN`)이 `UNSUPPORTED_FORMAT`으로 거부한다 | 엔진 실패 1건, 글자 5,255자 손실(pptx 손실 5,710자의 92%). 이 문서를 빼면 pptx PQ-04는 0.9951(92,565/93,020) | 없음 |

그 다음 원인(값을 덜 깎는 차례):

| 형식·척도 | 원인 | 수 |
|---|---|---|
| pptx PQ-01 | 부제목 자리 표시자(`subTitle`)를 2단계 제목으로 낸다(`engines/pptx/shapes.py`의 `_TITLE_LEVELS`). 정답과 docling 정답은 부제목을 제목으로 보지 않는다 | 정답에 없는 제목 32개(15개 문서), 모두 2단계 |
| docx PQ-01 | 「TOC Heading」(Heading1 바탕이지만 `outlineLvl` 9로 개요에서 뺀 스타일)과 Title 바탕의 Subtitle 계열 스타일(「OASIS Standard」「Notices」)을 제목으로 낸다 | 정답에 없는 제목 28개(10개 문서) |
| xlsx PQ-03 | 사용한 범위 밖으로 이어지는 병합(마지막 값 열 너머, 첫 행 위)을 잘라 낸다(`52348.xlsx`, `MatrixFormulaEvalTestData.xlsx`, `49156.xlsx`, `dataValidationTableRange.xlsx`). veryHidden 시트도 표로 낸다(`customIndexedColors.xlsx`) | `table_structure` 5, `table_extra` 1 |
| xlsx PQ-03 | 날짜 칸: 정답은 저장 일련번호(38971), 엔진은 표시 값(September 11, 2006). 회계 형식의 0은 엔진이 「 - 」로 낸다 | `table_cell_text` 9(3개 문서). 정답 한계다 |
| pptx PQ-05 | 위치 차례 밖 블록 6개(4개 문서). 가장 많은 `60810.pptx` 3개 | `order_out_of_place` 6 |

### 4.4 다음 묶음이 고칠 차례를 고를 파일

- `data/bench/parsegold6/pq-c5fe1b5/documents.csv`: 문서마다 제목(정답·예측·맞음), 표(분모·내용 합·구조 합), 글자(맞음·정답), 읽는 차례(자리·차례 맞음), 원인 수. 형식과 원인 열로 걸러 고칠 문서를 고른다.
- `data/bench/parsegold6/pq-c5fe1b5/documents/<key>.json`: 놓친 제목·정답에 없는 제목·단계가 다른 제목 예시(최대 30개씩), 표 쌍 점수, 정답 notes.
- `data/bench/parsegold6/pq-c5fe1b5/predictions/<key>.json`: 엔진 예측 블록(제목의 등급 출처 포함).

## 5. 시험(check)

| 검사 | 결과 | 명령·근거 |
|---|---|---|
| 정답 생성기 시험 | 12 통과(합성 docx·pptx·xlsx·hwpx·md의 손계산 기대값, docengine import 없음 두 가지, 실제 hwpx 1건) | `tests/bench/test_parse_gold.py` |
| 척도 계산 시험 | 23 통과(제목 F1, 표 칸 일치·위치 맞춤·숫자 비교, 글자 재현, 읽는 차례의 손계산 기대값) | `tests/bench/test_structure_metrics.py` |
| 파이프라인 시험 | 6 통과(정본 → 예측 블록, 원인 분류, 형식별 합계, 합성 docx 끝에서 끝까지, 해시 불일치 검사불가) | `tests/bench/test_structure_pipeline.py` |
| 일부러 깨 본 확인 | 표 내용 비교, LIS, 단계 F1, 글자 재현, 메모 빼기, 엔진 실패 합산, 열 병합, 개요 단계, import 금지, 슬라이드 번호·제목 차례·veryHidden·숫자 반올림·숫자 칸 제외·위치 맞춤을 하나씩 깨거나 고치기 전 코드로 돌리면 해당 시험이 단언 실패한다 | 작업 중 실행 |
| 허용 값 시험(`test_req_qa_020_manifest_fields.py`) | `structure_gold`를 더하기 전 1 실패(`Extra items in the left set: 'structure_gold'`), 더한 뒤 7 통과. 지휘자 승인(letter-1464) | `data/bench/parsegold6/truth-kind-test.out` |
| 전체 pytest(말뭉치·LibreOffice·계약 JSON·KaTeX 있음) | 2,587 통과, 실패 0, 건너뜀 0(33분 36초). 경고 1건은 together5와 같은 starlette 예고다 | c5fe1b5, `data/bench/parsegold6/pytest-c5fe1b5.out`. 환경 변수는 together5의 (가)와 같다 |
| ruff | `ruff check src tests tools/parse_gold` 통과, `ruff format --check` 322개 파일 그대로 | |
| mypy | `mypy src` 146개 파일 문제 없음 | |

- 시험 수: 출발 커밋 2,546건에 이 노드의 41건을 더하면 2,587건이다.
- 뷰어는 시험 전에 `viewer`에서 `npm ci && npm run build`로 빌드했다.

## 6. 커밋

| 커밋 | 내용 |
|---|---|
| 5e5f872 | feat: docengine과 독립된 정답 생성기(`tools/parse_gold`)와 시험 |
| 7d685b6 | feat: `docengine bench` 파싱 품질 채점(PQ-01~05), `structure_gold` 목록 분기 |
| dff3204 | refactor: 파이프라인 시험의 가져오기 정렬·줄 나눔(동작 변경 없음) |
| bb20994 | fix: 손 대조에서 찾은 pptx·xlsx 정답 규칙 세 가지 |
| f3dc6e7 | fix: 표 칸 숫자 비교의 표시 반올림 |
| d43d2db | fix: 글자 재현·읽는 차례 글자열에서 표의 숫자 칸을 뺌 |
| c6091ef | feat: 예측 제목에 등급 출처를 남김 |
| 9881645 | docs: `docs/spec/parse-quality.md` |
| 3c3835b | feat: 목록 `corpus/manifest/parse-gold.csv`, README, 허용 값 시험 |
| c5fe1b5 | fix: 표 칸 일치의 위치 맞춤 |

## 7. 범위 밖 영향과 확인하지 못한 것

- 범위 밖 영향: `docengine bench`는 목록 첫 행의 `truth_kind`가 `structure_gold`일 때만 새 채점으로 간다. 기존 묶음(h1·o-office 등)의 경로와 점수는 바뀌지 않는다(엔진 코드 변경 없음, 전체 pytest 통과). 기존 시험의 기대값은 허용 값 집합 하나만 승인을 받아 늘렸다.
- 파싱 규칙은 고치지 않았다. 4.3절에서 찾은 엔진 쪽 문제(이미지 제목·표, hwpx 제목 출처 표기, 매크로 포함 pptx 판별, pptx 부제목, docx TOC Heading, xlsx 범위 밖 병합·veryHidden 시트)는 다음 묶음의 몫이다.
- 확인하지 못한 것:
  - 이미지 글자 손실 상위 문서 가운데 두 단 각주 섞어 읽기는 `odl-01030000000008`에서만 확인했다. `…09~11`의 손실 원인은 확인하지 못했다.
  - hwpx에서 엔진이 겉모양으로 고른 제목 64개가 화면에서 실제로 제목인지는 `test.hwpx`·`table-bug.hwpx`의 몇 개만 봤다. 정답 정의를 겉모양 제목까지 넓힐지는 정하지 않았다(그 경우 사람이 표시한 정답이 필요하다).
  - 손 대조는 15건이다. 나머지 328건의 정답은 생성기 출력이고, docling 정답과의 기계 대조(docx·pptx 44건) 말고는 사람이 보지 않았다.
  - 한국어 이미지 OCR 품질은 이 묶음으로 측정할 수 없다(이미지 30건이 모두 영어 쪽이다).
  - LibreOffice 조판 없이 파싱했을 때 본문 트리가 같은지는 비교하지 않았다. 측정은 다른 점수판과 같은 조판 명령으로 했다.
