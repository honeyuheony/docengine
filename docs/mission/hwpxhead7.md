# mission-11 hwpxhead7 노드: hwpx 제목 판정과 정답 정의

6차 파싱 품질 측정(parse-gold, 척도 정의는 `docs/spec/parse-quality.md`)에서 hwpx 143건의 제목 F1(PQ-01)이 0.6735였다. 엔진이 낸 제목 130개 가운데 64개가 정답에 없는 제목이었고, 엔진은 그런 제목의 등급 출처를 모두 `outline_level`(원본 개요 수준)로 적었다. 이 노드는 틀린 제목을 원인별로 나누고, 엔진의 출처 기록과 판정 규칙을 고치고, 정답 정의가 좁은 부분을 지휘자 승인(letter-1615)을 받아 넓혔다.

- 출발 커밋: 3eac41b(`mission/hwpxhead7`). 결과 브랜치에는 이 노드의 커밋 여섯 개가 있다(7절).
- 측정은 커밋마다 `git archive`로 푼 사본을 `PYTHONPATH`로 앞세워 했다(bench가 문서마다 소스를 다시 읽어 측정 중 수정이 섞이지 않게 하려는 것이다). 결과는 이 worktree의 `data/bench` 아래에 있고 저장소에는 넣지 않았다.

## 1. 틀린 제목 분류

근거: together6의 parse-gold 실행(`pq-together6-eee4365`, 6차 값과 같다)의 `documents.csv`·`documents/<key>.json`·`predictions/<key>.json`.

| 원인 | 수 | 판단 |
|---|---:|---|
| 정답에 없는 제목(`paragraph_as_heading`) | 64(14개 문서) | 모두 정답 제목이 0개인 문서다. 원본 문단 겉모양과 hwpx 안 한글 미리보기(`Preview/PrvImage.png`, `PrvText.txt`)로 하나씩 맞댄 결과 60개는 화면에서 제목이다(서식 제목 24, 번호 절 제목 30, 문서 제목 6). 정답 정의가 좁은 문제다 |
| 그 가운데 실제 제목이 아닌 것 | 3 | `linespacing.hwpx`의 「\|H 글자에 따라 100%」 1개는 줄 간격 시험 글인데 줄 끝 「100%」만 20pt라, 문단 크기를 가장 큰 글자로 잡는 규칙이 제목으로 올렸다. `20251107/test.hwpx`·`test_re.hwpx`의 「2) 반응 엔탈피와 화학 평형」 2개는 같은 자리의 「1) 물질의 세 가지 상태와 용액」(11pt)과 짝인 표 머리 줄인데 12pt라 1pt 커서 올라왔다 |
| 그 가운데 제목의 일부만 잡은 것 | 1 | `table-bug.hwpx`의 「2026학년도」. 24pt 굵은 두 문단 표지 제목의 첫 줄만 제목이 됐다. 앞 「[붙임 3]」 꼬리표의 체계를 물려받아 `number_marker`가 되고, 둘째 줄은 「앞 문단과 같은 겉모양이면 줄바꿈한 본문」 규칙(`continued`)에 걸렸다 |
| 단계가 다른 제목(`heading_wrong_level`) | 1 | `outline.hwpx` 「개요10」. 정답 생성기가 개요 10수준을 단계 10으로 적었지만 정본 명세(REQ-MOD-009)의 단계는 1~9라 엔진은 9를 낸다. 정답 쪽 문제다 |
| 놓친 제목 | 0 | 정답 제목 66개를 모두 맞혔다 |
| 출처 오기 | 64 | 겉모양 제목 64개의 출처가 모두 `outline_level`이었다(`engines/hwpx/engine.py`가 출처를 늘 그 값으로 적음). 정답과 상관없는 엔진 문제다 |

hwpjs 시험 자료의 hwp5·hwpx 쌍 44개에서 두 엔진의 제목을 맞대 보니, 제목 id·단계는 모두 같고 출처(3쌍)와 제목 상자 표의 배치용 표시(`noori` 1쌍)만 달랐다. hwpx는 hwp5와 같은 판정 함수(`look_headings`)를 쓰고 있었으므로, 위 두 오류(`linespacing`, 「2026학년도」)는 hwp5에서도 똑같이 생긴다.

## 2. 정답 확장(지휘자 승인 letter-1615)

### 2.1 개요 단계 상한

정답 생성기(`tools/parse_gold/hwpx.py`)가 개요 단계를 `min(level + 1, 9)`로 적는다. 다시 만든 정답 343개·이미지 30개의 SHA-256을 다시 만들기 전과 맞대니 바뀐 것은 `outline.hwpx` 정답 하나였다(`data/bench/gold-before.sha256`, `gold-cap.sha256`).

### 2.2 사람이 표시한 겉모양 제목

표시 규칙과 목록 형식은 `docs/spec/parse-quality.md` 「hwpx 겉모양 제목 표시」에 적었다. 요약하면 다음과 같다.

- 표 밖 본문 문단과 글상자 문단 가운데, 화면에서 문서·절·서식의 제목 구실을 하고 본문보다 크거나 굵게 쓴 짧은 줄을 제목으로 표시한다. 두 문단으로 나눈 제목은 두 문단 모두 표시한다.
- 본문과 같은 굵기·크기의 번호 줄, 「가. 항목: 값」 줄, 부제, 붙임·별지·서식 꼬리표, ※ 줄, 꺾쇠로 싼 항목 이름, 서명·날짜·기관명 줄은 표시하지 않는다.
- 단계는 화면의 계층을 따른다. 표 안에 있는 장·절 제목도 단계를 세는 데 넣는다.
- 목록은 `tools/parse_gold/hwpx_headings.csv`다. 공개 저장소에 원문을 옮기지 않으려고 제목 글 대신 글 SHA-256 앞 16자를 적었고, 생성기는 표시한 블록이 문단이 아니거나 해시가 다르면 정답을 만들지 않고 멈춘다. 문서마다 근거 줄(미리보기 쪽·글자 크기·굵기·번호)을 하나씩 두었다.

검토 범위는 다음과 같다. 표시는 엔진 예측을 보지 않고, 정답 생성기의 블록 차례에 원본 XML의 글자 크기·굵기·문단 머리를 붙여 찍은 목록과 미리보기 그림만 보고 했다.

| 묶음 | 문서 | 표시한 제목 | 고른 방법 |
|---|---:|---:|---|
| 엔진이 표 밖 제목을 낸 문서 | 14 | 148 | 1절의 64개가 나온 문서 전부. 엔진이 낸 64개 가운데 61개(실제 제목 60, 두 문단 제목 첫 줄 1)를 표시하고, 엔진이 놓친 제목 87개를 더 표시했다. 1절의 실제 제목이 아닌 3개는 표시하지 않았다 |
| 엔진이 표 밖 제목을 내지 않은 문서 | 20 | 31 | 나머지 개요 없는 122건에서 본문보다 크거나 굵은 70자 미만 줄이 있는 문서를 원본 XML만으로 골랐다. 8건에 제목이 있었고(입법예고 `issue3307_outline_number`·`20230413/test`, □ 절 `36382471_masked` 등), 12건은 제목이 없다고 보고 근거 줄만 남겼다 |
| 합계 | 34 | 179 | 고르기에 걸리지 않은 102건은 겉모양이 본문과 같은 줄만 있어 위 규칙으로 제목이 없다 |

엔진이 낸 문서 14건만 표시하면 엔진이 찾은 문서에서만 정답이 넓어져 값이 엔진 쪽으로 기운다. 그래서 지휘자가 적은 14건에 원본 겉모양으로 고른 20건을 더했고, 이를 progress 편지(letter-1616)로 알렸다.

정답을 다시 만들 때는 parsegold6 worktree의 `data/bench/parse-gold`를 이 worktree의 실제 폴더로 복사해 썼고(parsegold6 쪽은 건드리지 않음), `tools/fetch_corpus.py --verify --bundle parse-gold --root data`가 일치 343, 불일치 0, 없음 0이었다. 다시 만든 정답에서 바뀐 것은 표시가 있는 hwpx 21개뿐이고, 목록(`corpus/manifest/parse-gold.csv`)은 hwpx 행의 `truth_sha256` 21개와 `truth_reviewer` 34개만 바뀌었다(`data/bench/gold-cap.sha256`, `gold-look.sha256`). docx·pptx·xlsx·이미지 정답 200개는 바이트까지 같다.

## 3. 엔진 수정

| 커밋 | 고친 것 | 그것 없이는 실패하는 시험 |
|---|---|---|
| 31c089a | hwpx 문서 노드가 제목 출처를 갖고 엔진이 그대로 옮긴다. 개요 문단은 `outline_level`, 겉모양 제목은 `look_headings`가 돌려준 출처다 | `test_hwpx_heading_chosen_by_large_text_records_font_emphasis_source`(합성), `test_hwpx_pair_has_same_heading_levels_and_sources`(쌍 44개, 고치기 전 `linespacing`·`noori`·`table-bug` 실패) |
| c2aa36b | hwpx도 hwp5처럼 겉모양 제목이 든 상자 표를 배치용 표로 표시해 md가 제목 줄로 낸다 | `test_hwpx_heading_in_title_box_is_a_markdown_heading_block`(합성, 고치기 전 md 제목 블록 0개), `test_hwpx_pair_marks_same_tables_as_layout_tables`(쌍 44개, 고치기 전 `noori` 실패) |
| 938d750 | hwp5·hwpx 모두 「개요 제목이 있는 문서」를 표 밖 개요만으로 센다. 서식 표 칸 안 개요 문단 몇 개가 본문 전체의 겉모양 판정을 끄던 문제다(`issue3307_outline_number.hwpx`) | `test_hwpx_outline_paragraph_only_inside_a_table_cell_still_lets_body_text_be_promoted`(합성), `test_hwp5_outline_paragraph_only_inside_a_table_cell_still_lets_look_headings_be_chosen`(H1 `basicsReport`) |

938d750을 넣기 전에 H1 hwp5 548건을 그 수정 있이·없이 변환해 제목 목록을 맞댔다(`data/bench/outline-impact-c2aa36b.jsonl`). 바뀐 문서는 `basicsReport` 1건이고, 표지 글상자 두 줄 제목 「리포트의 제목 / 두 줄로 작성」의 둘째 줄이 1단계 제목으로 새로 올라온다. 아래 3.1절의 두 문단 제목 한계와 같은 모양이다. 암호 문서 2건은 두 경우 모두 변환하지 못했다.

### 3.1 고치지 않은 것(지휘자 조건 라)

| 오류 | 고치지 않은 이유 |
|---|---|
| `linespacing.hwpx` 「\|H 글자에 따라 100%」 | 문단 크기를 「가장 큰 글자」 대신 「가장 많은 글자가 쓴 크기」로 잡으면 고쳐진다. 그러나 hwp5와 같이 쓰는 규칙이라 H1 hwp5 546건(암호 2건 제외)에 돌려 보니 29건의 제목이 바뀌었고, 좋아진 것(`multi-table-001·002`의 「1⃞ 기구 및 조직 현황」류 6개, pyhwp 사본 `linespacing`)과 나빠진 것(`exam_math`·`exam_math_no` 문항 줄 5개씩이 제목이 됨, `BookReview` 책 제목이 「월급쟁이,」 조각으로 바뀜, `exam_eng` 제목 3개가 빠짐, 해외직접투자 보도자료와 그 hwpx 변환본 12건의 단계·출처가 바뀜)이 섞였다(`data/bench/size-impact-3eac41b.jsonl`). hwp 제목 규칙의 절 경로 측정(`docs/mission/hwp-headings.md`) 없이 판정할 수 없는 변경이라 넣지 않았다 |
| `table-bug.hwpx` 두 문단 제목 「2026학년도 / 자율(전공) 동아리 프로젝트 보고서」 | 둘째 줄까지 제목으로 하려면 「여러 문단에 걸친 제목」을 hwp5·hwpx 공유 규칙에 들여야 한다. 둘째 줄을 같은 단계 제목으로만 올리면 「본문 없이 이어진 같은 단계 제목은 뺀다」 규칙(`_empty_headings`)이 첫 줄을 지우고, 두 문단을 한 제목으로 합치면 정본 요소 구조가 바뀐다. 같은 모양이 hwp5 `basicsReport`, 새 정답의 `20230728/test.hwpx` 표지·접수증 제목에도 있다 |

### 3.2 새 정답에서 고친 엔진이 놓친 제목

새 정답(245개)에서 고친 엔진은 130개를 맞혔고 115개를 놓쳤다(`data/bench/pq-newgold-938d750/documents/<key>.json`의 `scores.heading`). 대부분 hwp5와 같이 쓰는 규칙이 일부러 약한 제목으로 보고 버리는 줄이다. 약한 제목을 켜는 값(`WEAK_HEADINGS`)은 hwp 확인용 10건에서 절 경로 틀림을 15.6%로 늘려(끔은 2.2%) 꺼 둔 것이다(`docs/mission/hwp-headings.md`).

| 원인 | 수 | 예 |
|---|---:|---|
| 본문과 같은 크기의 굵은 번호·이름 줄 | 64 | `20230728/test.hwpx`의 13pt 굵은 「가. 과업목적」 43개, `split_guard`의 12pt 굵은 「1. 적용방법」「가. 시험자동차」 9개, `chart`의 「유형 1.」 4개 |
| □·■ 기호 줄 | 24 | `36382471_masked`·`36386907`·`saved_bounds_cumulative_page_break`의 □ 17pt 절, `20251107/test`의 ■ 월 머리 |
| 본문 뒤에 오는 부분 제목·표지 제목 | 19 | 입법예고 뒤 붙인 조례안·대비표 제목, `issue1880_takeplace`의 14pt 별표·표 제목(표 밖 문단끼리는 같은 크기), `20230728/test` 표지 제목 |
| 원 숫자 소절 | 5 | `saved_bounds_cumulative_page_break`의 「① …」(하나는 맞혔지만 단계가 다르다) |
| 두 문단 제목의 둘째 줄 | 3 | `table-bug` 표지, `20230728/test` 서식 1 접수증 |

이 가운데 무엇을 hwpx에서 켤지는 hwp5와 기준을 맞춘다는 이 노드의 방향과 부딪치므로 정하지 않았다. 다음 묶음이 hwp 절 경로 측정과 이 정답을 함께 보고 정할 몫이다.

## 4. 측정

### 4.1 parse-gold 제목 F1: 정답 확장 몫과 엔진 수정 몫

hwpx 143건. 출발 엔진은 3eac41b, 고친 엔진은 938d750이다. 확장 전 정답은 parsegold6 worktree의 정답(이 노드의 `data/bench/root-oldgold`가 가리킴), 확장 뒤 정답은 f2a8e25로 다시 만든 정답이다.

| 정답 | 엔진 | PQ-01 | PQ-02 | 정답 / 예측 / 맞음 / 단계 맞음 | 근거(`data/bench/…/report.json`의 `formats.hwpx`) |
|---|---|---|---|---|---|
| 확장 전 | 출발 | 0.673469 | 0.663265 | 66 / 130 / 66 / 65 | together6 `pq-together6-eee4365` |
| 확장 전 | 고친 | 0.663317 | 0.653266 | 66 / 133 / 66 / 65 | `pq-oldgold-938d750-hwpx` |
| 확장 뒤 | 출발 | 0.677333 | 0.672000 | 245 / 130 / 127 / 126 | `pq-newgold-start-3eac41b-hwpx` |
| 확장 뒤 | 고친 | **0.687831** | **0.682540** | 245 / 133 / 130 / 129 | `pq-newgold-938d750`(343건 전체 실행) |

- 정답 확장 몫: 출발 엔진에서 0.6735 → 0.6773(+0.0039). 정밀도는 0.51 → 0.98로 올랐지만 정답 제목이 66개에서 245개로 늘어 재현율이 1.0 → 0.52로 내려갔다.
- 엔진 수정 몫: 확장 뒤 정답에서 0.6773 → 0.6878(+0.0105). 늘어난 것은 938d750이 `issue3307`에서 맞힌 3개뿐이다. 31c089a(출처)와 c2aa36b(상자 표시)는 제목을 고르는 결과를 바꾸지 않아 PQ 값에 닿지 않는다. 확장 전 정답에서는 그 3개가 정답에 없는 제목이라 0.6635로 내려간다.
- c1 판정 근거: 확장 뒤 정답·고친 엔진의 0.6878이 0.674보다 높다. 이 상승은 정답 확장 몫(+0.0039)과 엔진 수정 몫(+0.0105)을 합친 것이고, 확장 전 정답으로는 고친 엔진이 0.674보다 낮다.
- 단계 차이 1개는 확장 뒤에도 남았다. 원 숫자 소절 「② …」을 엔진은 1단계, 정답은 3단계로 본다(`outline.hwpx` 「개요10」은 상한으로 맞았다).

### 4.2 parse-gold 다른 척도와 다른 형식

명령: `REA_HWP_CORPUS=<이 worktree의 data> DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> uv run docengine bench --corpus parse-gold --engine docengine --jobs 3 --out data/bench/pq-newgold-938d750`(938d750 사본, 22:04~22:16, 시작 부하 3.6). 오피스 형식은 다른 점수판과 같은 Docker LibreOffice 명령으로 조판했다.

| 형식 | 문서(엔진 실패) | PQ-01 | PQ-02 | PQ-03 | PQ-03s | PQ-04 | PQ-05 | together6과 |
|---|---:|---|---|---|---|---|---|---|
| docx | 73(0) | 0.994819 | 0.994819 | 1.0 | 1.0 | 0.999994 | 1.0 | 같음 |
| pptx | 73(1) | 0.951515 | 0.951515 | 1.0 | 1.0 | 0.941898 | 0.996234 | 같음 |
| xlsx | 24(0) | 값 없음 | 값 없음 | 0.970877 | 0.979289 | 1.0 | 1.0 | 같음 |
| hwpx | 143(0) | 0.687831 | 0.682540 | 0.997674 | 0.997674 | 0.999886 | 1.0 | PQ-01·02만 다름 |
| 이미지 | 30(0) | 0.0 | 0.0 | 0.176350 | 0.231182 | 0.903929 | 0.954802 | 같음 |

- 형식별 값을 together6 보고서(`pq-together6-eee4365/report.json`)와 기계로 맞대니 hwpx의 PQ-01·PQ-02만 다르고, 문서 343건의 채점 값(처리 시간 제외)은 hwpx 22건만 다르다. hwpx 표 구조(PQ-03 0.997674)와 글자 재현(PQ-04 113,891/113,904)은 together6과 같다.
- 확장 전 정답·c2aa36b 실행(`pq-oldgold-c2aa36b`, 343건)은 together6과 형식별 값·문서 채점 값이 모두 같고, 예측 블록은 hwpx 제목의 출처만 다르다(전 130개 `outline_level` → 개요 66, `font_emphasis` 59, `number_marker` 3, `paragraph_style` 2). 다른 형식 예측 블록은 바뀌지 않았다.

### 4.3 H1 548건(hwp5)

명령: `REA_HWP_CORPUS=<말뭉치> uv run docengine bench --corpus h1 --engine docengine --jobs 1 --baseline <rea-hwp 0.2.13 H1 보고서 report.json> --out data/bench/h1-938d750`(938d750 사본, 22:17~22:45, 시작 부하 4.6. 전체 pytest와 같이 돌렸다)

| 척도 | together6(eee4365) | 이 노드(938d750) |
|---|---|---|
| 문서 통과 | 536/548 | 536/548(실패 12, 검사불가 0) |
| TH-01 | 97.810% | 97.810% |
| TH-10 | 99.352% | 99.352% |
| TH-11 | 99.042% | 99.042% |
| TH-13 | 97.2495131 | 97.2495131 |

- 문서 548건의 채점 값(`documents`에서 처리 시간·결과 파일 이름을 뺌), 결과 파일 548개(`results/*.json`에서 그리기 시간과 엔진 표시를 뺌), 임계값 판정 전체(`thresholds`), 잉크 값(`ink`)이 together6과 모두 같다. H1 결과 파일에는 제목이 담기지 않으므로 938d750이 바꾼 `basicsReport`의 제목 하나는 이 값에 드러나지 않는다(제목 변화는 3절의 변환 비교로 확인했다).

## 5. 시험(check)

| 검사 | 결과 | 명령·근거 |
|---|---|---|
| 전체 pytest(말뭉치·LibreOffice·계약 JSON·KaTeX 있음) | 2,752 통과, 실패 0, 건너뜀 0(37분 50초, H1 측정·다른 작업자 측정과 같이 돌아 together6보다 느리다). 경고 1건은 together6과 같은 starlette 예고다 | 938d750, `data/bench/pytest-938d750.out`. 환경 변수는 together6.md (가)와 같다 |
| ruff | `ruff check src tests tools/parse_gold` 통과, `ruff format --check` 325개 파일 그대로 | `data/bench/lint-938d750.out` |
| mypy | `mypy src` 147개 파일 문제 없음 | `data/bench/lint-938d750.out` |
| 뷰어 | 시험 전에 `viewer`에서 `npm ci && npm run build` | `data/bench/viewer-build.out` |

- 시험 수: together6의 2,654건에 이 노드의 98건을 더하면 2,752건이다. 더한 시험은 hwp5·hwpx 쌍 시험 89건(제목 단계·출처 44, 배치용 표 표시 44, 겉모양 출처 포함 확인 1), 제목 판정 5건(합성 hwpx 4, 실제 hwp5 1), 정답 생성기 4건(개요 상한 1, 표시 적용 2, 실제 hwpx 1)이다.
- 고친 규칙마다 그것 없이 시험이 실패하는 것을 확인했다. 엔진 세 수정은 고치기 전 코드에서 새 시험을 돌려 단언 실패를 봤다(31c089a 4건, c2aa36b 2건, 938d750 2건). 정답 생성기는 시험을 구현 뒤에 써서 첫 실행부터 통과했으므로, 상한·글 블록 차례 계산·해시 검사·단계 적용을 하나씩 깨고 해당 시험이 단언 실패하는 것을 본 뒤 되돌렸다.
- `tools/parse_gold`에 `mypy`를 따로 돌리면 이 노드가 건드리지 않은 줄(`select.py` 201행 등)에서 오류 5건이 나온다. 저장소의 mypy 검사 범위는 `src`다.

## 6. 공개 저장소 점검

- 새 파일은 `tools/parse_gold/hwpx_headings.csv`와 이 기록이다. 목록에는 원문 대신 글 해시를 적었고, 근거 줄에는 「1.」「□」「유형 N.」 같은 번호·표지와 글자 크기만 적었다. 시험에는 hwpjs(MIT) `table-bug.hwpx`의 서식 제목 9개를 기대값으로 적었다(기존 시험이 같은 저장소의 `noori.hwpx` 글을 적는 것과 같다).
- 이 노드가 더하거나 고친 줄에 기기 절대 경로가 없음을 `git diff 3eac41b -- src tests tools docs corpus`의 더한 줄에서 확인했다. 회사 자료의 문장·JSON, 사내 경로는 넣지 않았다.

## 7. 커밋

| 커밋 | 종류 | 내용 |
|---|---|---|
| 31c089a | fix | hwpx 겉모양 제목의 등급 출처 기록 |
| c2aa36b | fix | hwpx 제목 상자 표를 hwp5처럼 배치용 표로 표시 |
| e543c55 | fix | parse-gold hwpx 정답의 개요 단계 상한 9 |
| f2a8e25 | feat | parse-gold hwpx 정답에 사람이 표시한 겉모양 제목(34개 문서, 179개) |
| 938d750 | fix | 서식 표 칸에만 개요 문단이 있는 한글 문서도 본문 제목을 겉모양으로 고름(hwp5·hwpx) |
| (이 기록) | docs | 이 문서 |

기존 시험의 단언·기대값·매개변수는 바꾸지 않았다.

## 8. 범위 밖 영향과 확인하지 못한 것

- hwp5 엔진: 938d750이 hwp5 `TreeBuilder`도 바꾼다. H1 548건에서 제목이 바뀐 문서는 `basicsReport` 1건이다(3절). 이 제목을 따라가는 것은 docengine md(제목 줄 1→2, 「# 두 줄로 작성」 추가)와 `api.chunk`(청크 3→4, 절 경로 「두 줄로 작성」)다. docparse 호환 계층은 제목을 스타일 이름으로 정하므로 따라가지 않는다. `docparse.build_document` 요소 42개가 3eac41b와 2cb7478에서 바이트까지 같고 제목은 0개다(검토 재측정).
- hwpx md·청크: c2aa36b로 제목 상자 표가 md에서 표 대신 제목 줄로 나온다(hwp5와 같은 동작). parse-gold 채점은 표를 표로 세므로 PQ 값에는 닿지 않는다.
- 정답 세트: hwpx 21개 정답과 목록 hwpx 행이 바뀌었다. 다음 묶음이 parse-gold를 측정할 때는 이 노드의 정답(이 worktree `data/bench/parse-gold`, parsegold6 worktree 사본에 표시를 더한 것)을 써야 한다. parsegold6 worktree의 정답 폴더는 건드리지 않았다.
- 확인하지 못한 것:
  - 표시는 한 사람(이 노드)이 했다. 같은 규칙으로 다른 사람이 표시했을 때 얼마나 일치하는지는 재지 않았다.
  - 고르기에 걸리지 않은 hwpx 102건은 겉모양 선별(본문보다 크거나 굵은 70자 미만 줄)만 봤다. 본문과 같은 겉모양으로 쓴 제목이 그 안에 있으면 정답에서 빠져 있다.
  - 미리보기 그림은 1쪽뿐이라, 2쪽 뒤의 제목은 원본 XML의 크기·굵기와 미리보기 글로만 판단했다.
  - 3.2절의 놓친 제목을 hwpx에서만 켜는 실험(약한 제목 켜기)은 하지 않았다.
