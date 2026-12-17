# mission-16 hwpxpage20 노드: hwpx 쪽 보기(한글 조판)

이 문서는 mission-16(20차)의 `hwpxpage20` 노드(브랜치 `mission/hwpxpage20`, 출발 커밋 develop `95ad725` = docengine 0.0.6) 기록입니다. 0.0.6까지 hwpx는 문서 구조만 읽고 흐름 보기(`flow.html`, 쪽 없이 글을 차례로 늘어놓은 화면)만 냈습니다. 이 노드는 hwpx를 hwp5와 같은 내장 한글 조판(`engines/hwp_layout`)으로 조판해, hwp5처럼 쪽 SVG·글 층·`search.json`을 내게 했습니다.

원자료 경로는 모두 주 checkout 기준(`data/mission20/hwpxpage20/...`, 19차 기준 출력은 `data/mission19/corpus/base-0af07f3/`)입니다. 이 폴더는 git이 무시하므로 저장소에는 올라가지 않습니다.

## 1. 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| `c1`: 계약 C1-1·C1-3. hwpx가 hwp5처럼 쪽 SVG·글 층·search.json을 내고 flow.html이 빠지며, 짝 44쌍에서 짝 hwp5 대비 쪽 수 일치 43쌍 이상·글자 원점 일치 비율 중앙값 0.99 이상·최솟값 0.90 이상이다 | 통과. 쪽 수 일치 44쌍, 비율은 44쌍 모두 1.0000, 쪽 SVG가 바이트까지 같은 쌍 42쌍 | 3절, `pairs/final-8222250.txt` |
| `c2`: 계약 C1-4·C1-5. hwpx 189건이 모두 쪽 보기나 정해진 오류로 끝나고(충돌·시간 상한 0), 정본 글·청크·markdown이 19차 기준 출력과 같으며 바뀐 필드 목록이 승인됐다 | 통과. 200이 188건(쪽 보기 187, 흐름 보기 1), 422 `ENCRYPTED` 1건(기준과 같은 응답), 500·504 0건. 정본 요소 id·글·구조 차이 0건. 바뀐 필드 목록은 지휘자가 승인 | 4절, `final-8222250/hwpx/compare.txt` |
| `c3`: 계약 C1-6. H1 548건 표본에서 hwp5 출력이 19차 기준 출력과 바이트까지 같다 | 통과. 548건 중 546건 tar SHA-256 일치, 2건은 양쪽 모두 같은 422 `ENCRYPTED` 응답, 차이 0건 | 5절, `final-8222250/h1/compare.jsonl` |
| `check`: 계획의 공통 확인 명령 | 통과(184 passed) | 8.3절 |

## 2. 구현 방식

### 2.1 HWPX를 hwp5 레코드로 옮겨 같은 조판에 넘긴다

조판이 hwp5 문서에서 읽는 정보를 먼저 목록으로 만들었습니다. 모델 객체의 속성 읽기를 실행 중에 추적해(짝 44쌍과 H1 문서) 조판이 실제로 읽는 필드 589개를 모았고, 코드 검색으로 빠진 것을 더했습니다(`inventory.md`, `trace-pairs.json`, `trace-h1.json`). HWPX의 XML 요소·속성은 hwp5 레코드의 필드와 거의 일대일로 대응합니다(짝 44건의 레코드 덤프와 XML을 나란히 놓고 확인, `dump/`, `xml/`).

그래서 조판 코드에 hwpx용 분기를 넣지 않고, HWPX를 hwp5 레코드로 옮겨 hwp5와 같은 입구로 넘깁니다.

1. `header.xml`과 `section*.xml`의 값을 `engines/hwp/binary/models`의 레코드 모델에 채우고 `encode()`로 레코드 바이트를 만듭니다.
2. 레코드를 DocInfo 스트림과 구역별 `BodyText/SectionN` 스트림으로 잇고, 압축하지 않는다고 적은 256바이트 FileHeader와 BinData(그림·OLE)를 더합니다.
3. 그 스트림 묶음으로 `HwpContainer`와 `HwpDocument`를 만들어 `hwp_layout.render_pages`에 넘깁니다.

`engines/hwp_layout`과 `engines/hwp/binary`는 한 줄도 고치지 않았습니다(`git diff 95ad725 HEAD -- src/docengine/engines/hwp_layout src/docengine/engines/hwp/binary`가 비어 있음). 새 모듈은 모두 `src/docengine/engines/hwpx/` 아래에 있습니다.

| 모듈 | 하는 일 |
|---|---|
| `owpml_values.py` | XML 열거 값 ↔ hwp5 번호 표, 색 읽기, 속성 읽기 도우미 |
| `record_writer.py` | 모델에 값을 채워 레코드 바이트로 만드는 `encode`, 레코드 차례와 깊이를 적는 `RecordWriter` |
| `docinfo_records.py` | `header.xml` → DocInfo 레코드(글꼴, 테두리·배경, 글자 모양, 탭, 번호, 글머리표, 문단 모양, 스타일, BinData 목록) |
| `section_records.py` | `section*.xml` → 구역 레코드(문단, 글, 글자 모양 범위, 줄 정보, 구역·단 정의, 표, 수식, 머리말·꼬리말, 각주·미주, 자동 번호, 필드, 글자 겹침, 덧말 등) |
| `shape_records.py` | 그리기 개체(사각형, 선, 연결선, 타원, 호, 다각형, 곡선, 그림, OLE, 묶음) |
| `hwp_document.py` | 위 레코드로 `HwpDocument`를 만드는 `synthesize`. BinData는 조판이 읽을 때 ZIP에서 꺼낸다 |

hwp5 쪽에서는 쪽을 모아 정본 쪽으로 바꾸는 부분을 `engines/hwp/pages.py`의 `PageCollector`로 뽑아 두 엔진이 함께 씁니다(구조 변경 커밋 `e9d1dd2`, hwp5 출력은 5절처럼 바이트까지 그대로).

### 2.2 문서 구조는 그대로 두고 쪽 정보만 더한다

정본의 요소 트리는 0.0.6과 같은 hwpx 읽기 코드가 만듭니다. 조판 결과에서 더하는 것은 `pages`, 요소의 `anchors`(쪽 위 자리)와 `glyph_map`(요소 글자 ↔ 쪽 글자), `metadata.page_count`, `text_loss_ratio`, `breakage`, 엔진 기록의 조판 백엔드 한 줄뿐입니다. 그래서 요소 id, 글, 제목, 표 구조는 0.0.6과 같습니다. hwpx 그림의 OCR과 `figures`는 넣지 않았고, `image_ref`는 그대로 둡니다.

쪽 위 글 조각이 어느 요소의 것인지는 XML 요소 객체로 잇습니다. 레코드를 만드는 쪽이 「구역:레코드 번호 → XML 요소」를 적고, 요소 트리를 만드는 쪽이 「XML 요소 → 요소 id」를 적어 둘을 맞댑니다. 짝 44쌍에서 요소마다 붙은 쪽 자리(`anchors`)는 44쌍 모두 hwp5와 같고, `glyph_map`은 43쌍이 같습니다.

### 2.3 값 대응 규칙

짝 44쌍의 hwp5 레코드와 XML을 필드 단위로 대조해 정했습니다(`tools/diff_records.py`, `pairs/diff-records-try3.txt`).

- 선 종류 번호는 NONE 0, SOLID 1, DOT 2, DASH 3 차례다(XML 스키마의 차례와 다르다). 밑줄·취소선 모양은 「없음」을 뺀 차례다.
- 색은 `#RRGGBB`로 읽는다. 다만 `version.xml`의 `appVersion`이 `10, 0, 0, 5060`으로 시작하는 파일은 `#BBGGRR`로 읽는다. 근거: 그 버전이 저장한 파일은 미리보기 그림(`Preview/PrvImage.png`)의 색과 XML 값이 빨강·파랑이 뒤바뀌어 있었다. 같은 테마 색이 그 버전 파일 14건에서만 `B5742E`이고 다른 버전 파일 54건에서는 `2E74B5`다.
- `hp:switch`는 `hp:default`를 쓴다(hwp5에 저장된 값과 같은 2배 값). 개요 번호 문단 머리만 `hp:case`를 쓴다.
- 각주·미주 번호는 주석 안의 `hp:autoNum`에서 읽는다.
- 개체의 현재 크기가 0이면 원래 크기를 쓴다.
- 바탕쪽은 `masterpageN.xml`을 구역 정의 아래 목록으로 넣는다.
- 형광펜과 변경 추적 표식은 글자 자리를 차지하지 않는다. 컨트롤은 hwp5처럼 8글자 자리를 차지한다.
- OLE BinData는 hwp5처럼 앞에 길이 4바이트를 붙인다.
- 대응하는 hwp5 레코드가 없는 개체(크기가 있는 것)는 보이지 않는 사각형으로 자리만 지키고 `UNSUPPORTED_CONTROL` 경고(「쪽에 그리지 못한 개체 <요소 이름> <수>개」)를 남긴다.

### 2.4 조판하지 못할 때

| 경우 | 결과 |
|---|---|
| 구역에 쪽 정의(`hp:pagePr`)가 없다 | 조판하지 않는다. 흐름 보기와 `RENDER_DEGRADED`(「구역에 쪽 정의(hp:pagePr)가 없어 쪽 크기를 알 수 없다」) |
| 문서가 조판 크기 기준을 넘는다(7.2절) | 조판하지 않는다. 흐름 보기와 `RENDER_DEGRADED`(문단 수·글자 수·기준 값) |
| 레코드로 옮기거나 조판하다 예외가 났다 | 읽은 문서 구조는 버리지 않는다. 흐름 보기와 `RENDER_DEGRADED`(예외 종류와 문구) |
| 상한(`ParseError`: 시간·쪽 수 등)이나 메모리 부족(`MemoryError`) | 문서 전체의 실패로 올린다(`LIMIT_EXCEEDED`) |

쪽은 조판이 끝난 뒤 한꺼번에 내보냅니다. 조판하다 실패한 문서가 쪽 일부와 흐름 보기를 함께 내지 않게 하기 위해서입니다. 경고 코드는 조판 백엔드가 모두 실패한 오피스 문서와 같은 `RENDER_DEGRADED`입니다.

189건과 짝 44쌍에서 `RENDER_DEGRADED`로 끝난 문서는 1건이고, 원인은 원본에 쪽 정의가 없는 것입니다(4.1절). 예외로 조판을 못 한 문서는 0건입니다.

## 3. 짝 44쌍 측정(계약 C1-3)

대상은 같은 문서를 `.hwp`와 `.hwpx`로 저장한 짝 44쌍입니다(`tests/acceptance/test_req_eng_013_hwpx_pairs.py`의 `PAIRS`. 이름이 같은 짝은 45쌍이고 암호 문서 한 쌍을 뺐습니다). 설계 단계에서 계약의 첫 목표(45쌍 중 40쌍, 중앙값 0.95)를 「44쌍 중 43쌍 이상, 중앙값 0.99 이상, 최솟값 0.90 이상」으로 올렸습니다.

- 척도: 글자 원점 일치 비율 = 같은 쪽의 같은 글자가 x·y 모두 1pt 안에 있는 글자 수 ÷ max(hwp5 글자 수, hwpx 글자 수). 글자가 없는 쌍은 1.0, 오류가 난 쌍은 0으로 셉니다.
- 결과(커밋 `8222250`): 쪽 수 일치 44쌍, 비율은 44쌍 모두 1.0000(중앙값 1.0000, 최솟값 1.0000), 오류 0쌍.
- 보조 척도: 패키지에 담기는 쪽 SVG가 바이트까지 같은 쌍은 42쌍입니다. 다른 두 쌍은 `charshape`(hwp5 파일에는 가운데 줄로 저장된 글자 모양이 hwpx 파일에는 취소선으로 저장돼 있음)와 `shapecontainer-2`(XML의 변환 행렬이 소수 여섯 자리로 적혀 hwp5의 값과 끝자리가 다름)입니다. 두 쌍 모두 원본 파일의 값이 다릅니다.
- 시험: `tests/acceptance/test_req_eng_013_hwpx_pages.py`가 위 목표와 SVG 일치 42쌍 이상, `anchors` 일치를 단언합니다.

시제품 첫 측정에서 쪽 SVG가 같은 쌍은 28쌍이었고, 레코드 대조로 값 대응 오류(선 종류 차례, 색 순서, 현재 크기 0, 바탕쪽 누락)를 고쳐 42쌍이 됐습니다.

## 4. hwpx 189건(계약 C1-4·C1-5)

대상은 19차 기준 출력의 hwpx 189건(hwp-corpus 46건, parse-gold 143건)입니다. 커밋 `8222250`의 src로 서버를 띄워 19차와 같은 방법(`data/mission19/corpus/fetch_packages.py`, `outputs=package,chunks,markdown`)으로 받고, `tools/compare_hwpx.py`로 19차 기준 출력(0.0.5 = `0af07f3`)과 비교했습니다.

### 4.1 끝난 상태

- 200이 188건, 422 `ENCRYPTED`가 1건입니다(`password-12345.hwpx`, 기준 출력과 같은 응답). 500(충돌)과 504(시간 상한)는 0건이고, 가장 느린 문서가 1.3초입니다.
- 200인 188건 가운데 쪽 보기가 187건, 흐름 보기가 1건입니다.
- 흐름 보기 1건(`RENDER_DEGRADED`)은 `parse-gold:hwpx/fuzz/corpus/parse_hwpx/issue_4287_hostile_row_col.hwpx`입니다. 퍼징(무작위로 망가뜨린 입력으로 하는 시험) 표본이고 구역에 쪽 정의(`hp:pagePr`)가 없어 쪽 크기를 알 수 없습니다. 원본에 정보가 없는 경우라 고칠 것이 없습니다.
- 쪽 보기 187건의 경고는 0건입니다(0.0.6은 hwpx마다 「조판 엔진이 없어 흐름 보기만 낸다」 경고를 냈습니다).

### 4.2 0.0.6 대비 바뀐 것(확정 목록)

지휘자가 승인한 목록입니다(2026-12-17). 문서별 결과는 `final-8222250/hwpx/compare.json`에 있습니다.

**정본.** 요소 id·종류·글·제목·표 구조는 차이가 0건입니다. 바뀐 필드는 아래와 같습니다.

| 필드 | 문서 수 | 내용 |
|---|---:|---|
| `metadata.page_count`, `pages`, `breakage` | 187 | 쪽이 생김 |
| `engine_log.engines` | 187 | 조판 백엔드 한 줄이 더해짐 |
| `warnings` | 187 | 0.0.6의 「조판 엔진이 없어 …」 `RENDER_DEGRADED`가 빠짐 |
| `warnings[].message` | 1 | 쪽 정의 없는 문서의 사유 문구 |
| 요소 `anchors`, `glyph_map` | 185 이상 | 쪽 위 자리와 글자 대응이 채워짐 |
| `document.text_loss_ratio` | 12 | 0이 아닌 값(아래) |

`text_loss_ratio`(요소 글 가운데 쪽에 그려지지 않은 글자의 비율)가 0이 아닌 문서는 12건입니다(`tools/text_loss.py`, `tools/guide_text.py`, `logs/guide-text.txt`, `logs/text-loss-2.txt`).

| 문서 | 값 | hwp5 대조 | 원인 |
|---|---:|---|---|
| `TestFinder` | 1.0 | hwp5로 저장한 파일 없음 | 글 19자가 모두 고치지 않은 누름틀(빈칸에 안내문을 보여 주는 입력 필드, `CLICK_HERE`·`dirty="0"`)의 안내문이다. 쪽 SVG를 그림으로 바꿔 눈으로 확인했다: 표 세 개, 글상자 세 개, 타원 하나만 있고 글이 없다 |
| `render-p35-font-native-bitmap` | 0.5 | 없음 | 확인하지 못함(요소 글 2자 가운데 1자) |
| `sample1` | 0.364 | 없음 | 누름틀 안내문 4자(「수학」 두 곳) |
| `프로젝트 계획서` | 0.353 | 없음 | 누름틀 안내문 145자(「이곳을 클릭하여 …」) |
| `issue3307_outline_number` | 0.283 | 없음 | 확인하지 못함. 둘째 구역 표의 칸 글 1,502자가 그려지지 않는다 |
| `issue1893_clickhere_field_roundtrip` | 0.202 | 없음 | 누름틀 안내문 68자 |
| `dangjik_dutylog` | 0.140 | 없음 | 확인하지 못함. 표 칸 글 204자가 그려지지 않는다 |
| `cell_trailing_ls_expand` | 0.133 | 말뭉치에 있는 같은 이름의 hwp5 표본도 0.133이고 그려지지 않은 요소 8개가 같다 | 조판의 동작(hwp5와 같음) |
| `hy_ladder3` | 0.1 | 없음 | 표가 쪽 아래로 넘쳐 25행부터 그려지지 않는다(쪽 SVG를 눈으로 확인). hwp5 조판과는 대조하지 못함 |
| `sample-5017`(두 사본) | 0.046 | 짝 hwp5도 0.046 | hwp5와 같음 |
| `Table` | 0.037 | 없음 | 누름틀 안내문 2자(「날짜」) |

조판은 고치지 않은 누름틀의 안내문을 hwp5에서도 인쇄하지 않습니다(`hwp_layout/layout.py`의 `_guide_text_chars`. 정답 PDF에 그 글이 없다는 것이 근거로 적혀 있습니다).

**markdown.** 187건에 `page_count` 줄이 더해졌고, 20건의 그림 줄이 `![]()`에서 `![](images/<sha>.<확장자>)`로 바뀌었습니다(6절). 그 밖의 본문 차이는 0건입니다.

**청크.**

- 168건은 쪽 번호(`page_start`, `page_end`)만 바뀌었습니다.
- 8건은 쪽 번호와 청크 글 안의 그림 주소만 바뀌었습니다: `sample-5017`(두 사본), `shapepict-scaled`, `paper_anchor_infront_pic`, `svg_picture_repro`, `saved_bounds_cumulative_page_break`, `test-image`, `프로젝트 계획서`.
- 12건은 청크 경계가 옮겨졌습니다: `latex`(두 사본), `sample-5017-pics`(두 사본), `noori`(네 사본), `156492236___min`, `issue1858_paper_anchor_float_stack`, `mot`, `20230728/test`. 12건 모두 청크를 이은 전체 요소 id 차례가 0.0.6과 같아, 빠지거나 더해진 요소는 없습니다. 쪽 번호가 생기고 그림 줄이 길어지면서 청크를 나누는 자리가 달라진 것입니다.

**패키지.**

- 더해진 항목: `pages/NNNN.svg`와 `text/NNNN.json`(187건), `images/`의 jpg 6·png 7·svg 31개.
- 빠진 항목: `flow.html`과 `flow.css`(187건), `images/`의 bmp 7개.
- `head.json`: `view_signature`(`pm1:vo1:fl2` → `pm1:vo1`)와 `page_sizes`(187건).
- `complete.json`: `page_count`, `page_sizes`, `files`, `metadata.page_count` 추가, `flow_images` 빠짐(187건), `toc`의 쪽 번호(41건).

## 5. hwp5 불변(계약 C1-6)

hwp5 엔진 파일(`engines/hwp/engine.py`, `pages.py`, `document.py`)을 구조 변경으로 고쳤으므로 표본 60건이 아니라 H1 548건 전체를 비교했습니다.

- 커밋 `8222250`의 src(`git archive`로 푼 사본)로 서버를 띄워 19차와 같은 인자·환경(`serve_tree.sh`, OCR 모델 환경 변수 없음)으로 H1 548건을 받았습니다.
- 548건 가운데 546건은 응답 tar의 SHA-256이 19차 기준 출력과 같고, 2건(`password-12345`, `hwp3-sample16-hwp5-2024-password-123456`)은 양쪽 모두 같은 422 `ENCRYPTED` 응답입니다. 차이는 0건입니다(`final-8222250/h1/compare.jsonl`, `compare.log`).
- 구조 변경 커밋 `e9d1dd2` 직후에도 같은 비교를 했고 결과가 같았습니다(`h1-refactor/compare.jsonl`).

## 6. 그림 처리 결정

hwpx가 쪽 보기를 내면서 그림이 두 갈래로 쓰입니다. 쪽 SVG는 조판이 넘긴 그림(BMP는 PNG로 바꾼 것)을 가리키고, 요소의 `image_ref`는 0.0.6처럼 원본 바이트의 SHA-256입니다. 지휘자 결정은 「원본 그림 유지」입니다.

- 엔진은 쪽이 쓰는 그림과 `image_ref`가 가리키는 원본 그림을 모두 내보냅니다. `noori.hwpx`는 `api.parse`가 그림 6개(쪽용 4개와 원본 BMP 2개)를 돌려줍니다. hwp5 짝은 4개입니다.
- 패키지는 쪽이 가리키는 그림만 담으므로 `noori`의 패키지 `images/`는 hwp5 짝과 같은 4개입니다(이름·크기 같음, 합계 194,781바이트). 원본 BMP(150,934바이트, 331,254바이트)는 패키지에 들어가지 않습니다(`logs/noori-images.txt`).
- 189건에서 0.0.6 패키지에 있던 BMP 7개가 빠지고, 쪽이 쓰는 jpg 6·png 7·svg 31개가 들어갔습니다.
- markdown의 그림 줄은 `![]()`에서 `![](images/<sha>.<확장자>)`로 바뀌었습니다(20건). 쪽이 생기면 markdown이 그림 주소를 채우는 기존 규칙(`understand/markdown.py`, 고치지 않음)이 hwpx에도 걸리기 때문입니다.

## 7. 메모리와 큰 문서

### 7.1 문서별 메모리

서버(`max_active=1`, `outputs=package,chunks,markdown`)에서 작업자 프로세스의 최대 RSS(VmHWM)를 0.0.6(`95ad725`)과 `09f051b`(쪽 보기를 넣은 커밋)에서 측정했습니다(`logs/memory-1.json`, `tools/measure_memory.py`).

| 문서 | 0.0.6 | 쪽 보기 |
|---|---:|---:|
| `mot`(189건에서 가장 큰 파일) | 107.0MiB | 111.9MiB |
| `noori`(그림 바이트가 가장 많은 문서) | 106.8MiB | 111.7MiB |
| `156492236___min` | 108.8MiB | 135.3MiB |
| `20230728/test`(189건에서 쪽 수와 문단 수가 가장 많은 문서, 39쪽) | 115.7MiB | 163.1MiB |
| 지은 문서: 24.8MiB BMP 10장 | 604.4MiB | 654.7MiB |
| 지은 문서: 2,000쪽(쪽마다 한 문단) | 111.1MiB | 191.8MiB |

모두 작업자 RSS 상한(`DOCENGINE_SERVER_MAX_WORKER_RSS_MIB`) 기본값 1,024MiB 안입니다. BMP 10장 문서의 응답 크기는 260.0MB에서 1.5MB로 줄었습니다(패키지가 원본 BMP 대신 쪽이 쓰는 PNG를 담기 때문).

### 7.2 조판 크기 기준과 메모리 상한

189건에서 문단이 가장 많은 문서는 1,773문단·20,570자(`20230728/test`)이고, 글자가 가장 많은 문서는 988문단·21,792자(`20251107/test`)입니다(`logs/corpus-sizes.tsv`). 그보다 훨씬 큰 문서의 비용은 지은 문서로 측정했습니다(`tools/scale_cost.py`, `tools/scale_real.py`, `logs/scale-cost-1.jsonl`, `scale-cost-2.jsonl`, `scale-real-1.jsonl`).

| 문서 | 글자 수 | 조판 시간 | 엔진 최대 RSS | 쪽 |
|---|---:|---:|---:|---:|
| 2,000문단 × 28자 | 5.6만 | 2.1초 | 123MiB | 49 |
| 2,000문단 × 280자 | 56만 | 16.6초 | 485MiB | 293 |
| 2,000문단 × 1,400자 | 280만 | 109.8초 | 2,124MiB | 1,366 |
| 72,000문단 × 28자 | 202만 | 68.2초 | 1,915MiB | 1,757 |
| 2,400문단 × 1,400자 | 336만 | 132.0초 | 2,490MiB | 1,640 |
| 실제 문서(줄 정보 있음)의 본문을 50번 되풀이: 9,100문단 | 13만 | 6.0초 | 314MiB | 64 |

조판 시간과 메모리는 문단 수보다 글자 수에 비례합니다. 메모리는 글자당 약 0.73KB, 문단당 5~13KB(실제 문서를 되풀이한 것이 13KB)입니다. 줄 정보(`hp:linesegarray`)가 있는 실제 문서도 같은 비율을 따릅니다.

쪽 보기를 넣은 직후(`09f051b`)에는 80,000문단 문서가 기본 메모리 상한 2,048MiB에서 54초 뒤 `LIMIT_EXCEEDED`로 끝났습니다. 0.0.6은 같은 문서를 흐름 보기로 3.5초에 냈으므로 실패로 바뀐 것입니다. 지휘자 결정에 따라 두 가지를 넣었습니다(커밋 `8222250`).

1. hwpx 변환 프로세스 메모리 상한을 hwp5와 같은 6,144MiB로 올렸습니다(`engines/limits.py`).
2. 조판 전에 문서 크기를 봅니다. 글자 환산 크기(글자 수 + 문단 수 × 20)가 300만(`HWPX_LAYOUT_MAX_CHARS`)을 넘으면 hwp5 레코드로 옮기지 않고 흐름 보기와 `RENDER_DEGRADED`로 끝냅니다. 문단 하나를 20자로 세는 것은 문단당 메모리 13KB가 글자 18자분이기 때문입니다.

기준 값은 서버 측정으로 정했습니다(`tools/server_size_check.py`, `logs/server-size-1.jsonl`, `server-size-2.jsonl`, `max_active=1`, `outputs=package,chunks,markdown`). 출발점은 「메모리 약 4,096MiB나 처리 시간이 서버 기본 시간 상한 300초의 절반(150초)을 넘는 지점 가운데 작은 쪽」입니다. 글자 환산 350만 문서가 155.8초(작업자 VmHWM 3,284MiB)로 150초를 넘어 300만으로 정했습니다. 메모리는 같은 비율로 약 436만에서 4,096MiB이므로 시간이 먼저 닿습니다.

| 문서(글자 환산 크기) | 0.0.6 | 새 코드 | 시간 | 작업자 VmHWM / VmPeak |
|---|---|---|---:|---:|
| 2,500문단 × 1,180자(300만, 기준과 같음) | 측정하지 않음 | 200, 쪽 보기 1,464쪽 | 127.6초 | 2,740 / 3,023MiB |
| 62,500문단 × 28자(300만, 기준과 같음) | 측정하지 않음 | 200, 쪽 보기 1,525쪽 | 70.5초 | 1,955 / 2,249MiB |
| 2,501문단 × 1,180자(300만 1,200, 기준 바로 위) | 200, 흐름 보기 1.3초 | 200, 흐름 보기 | 1.3초 | 189 / 423MiB |
| 62,501문단 × 28자(300만 48, 기준 바로 위) | 200, 흐름 보기 3.9초 | 200, 흐름 보기 | 4.0초 | 269 / 488MiB |
| 80,000문단 × 28자(384만) | 200, 흐름 보기 5.0초 | 200, 흐름 보기 | 5.1초 | 346 / 566MiB |

기준을 넘은 문서의 경고는 「hwpx를 조판하지 못해 쪽 모델 없이 흐름 보기만 낸다: 문서가 커서 조판하지 않는다(문단 80,000개·글자 2,240,000자, 글자 환산 크기 3,840,000 > 기준 3,000,000)」처럼 크기와 기준 값을 적습니다.

시험은 기준을 작은 값(90)으로 바꿔 기준과 같은 크기의 문서(쪽 보기)와 한 글자 많은 문서(흐름 보기, 레코드로 옮기는 함수를 부르지 않음), 빈 문단만 있는 문서를 봅니다(`test_req_eng_013_hwpx_pages.py`). 실제 기준 크기의 문서는 조판에 1~2분이 걸려 시험에 넣지 않았고, 위 서버 측정으로 확인했습니다.

### 7.3 상한을 올린 영향

메모리 폭탄 시험의 hwpx 입력(`hwpx_long_section_number`, 빈 문단 30만 개의 요소 id마다 4,300자리 구역 번호가 복사되는 2.1MB 파일)은 글자 환산 크기 600만이라 조판하지 않고 흐름 보기 경로로 갑니다. 새 상한에서도 `LIMIT_EXCEEDED`로 끝나지만, 끝나기 전에 엔진이 쓰는 메모리가 늘었습니다(`logs/bomb-1.jsonl`, `tools/bomb_check.py`).

| 코드 | 상한 | 결과 | 엔진 최대 RSS | 호출자 최대 RSS | 시간 |
|---|---:|---|---:|---:|---:|
| 0.0.6 | 2,048MiB | `LIMIT_EXCEEDED` | 1,997MiB | 50MiB | 49.2초 |
| 새 코드 | 6,144MiB | `LIMIT_EXCEEDED` | 3,986MiB | 51MiB | 51.9초 |

`tests/acceptance/test_req_eng_004_memory_limit.py`의 hwpx 폭탄 시험 두 건(명령줄, 서버)은 고치지 않고 통과합니다. 운영에서는 hwpx 작업자 하나가 쓸 수 있는 메모리 상한이 hwp5와 같아졌으므로, 인스턴스 메모리 산정(`docs/ops/README.md` 3절)에서 hwpx를 hwp5와 같은 줄로 셉니다. hwp5가 이미 6,144MiB였으므로 권장 설정표의 값은 바뀌지 않습니다.

## 8. 커밋과 시험

### 8.1 커밋

| 커밋 | 내용 |
|---|---|
| `e9d1dd2` | refactor: hwp5 엔진의 쪽 모으기를 `PageCollector`로 분리(hwp5 출력 불변, H1 548건 차이 0건) |
| `164a841` | refactor: hwpx 읽기에서 ZIP 열기와 그림 스트리밍 읽기를 함수로 분리(hwpx 189건 출력 불변) |
| `09f051b` | feat: hwpx 쪽 보기(hwp5 레코드로 옮겨 한글 조판으로 그림). 새 시험과 승인받은 기존 시험 두 건 수정 포함 |
| `596e7a2` | refactor: 쪽 깨짐 신호 붙이기를 hwp 엔진 함수 `with_breakage`로 분리 |
| `8222250` | fix: 큰 hwpx의 조판 전 크기 검사와 hwpx 메모리 상한 6,144MiB |
| `baff8e6` | docs: 기록 문서와 README·`docs/api`·`docs/ops`·`docs/spec/package.md`의 hwpx 문장 |
| `6927e27` | fix: 신뢰할 수 없는 hwpx 입력에서 레코드 옮기기와 조판이 멈추지 않게 자르기와 상한(검토 1차 지적, 10절) |
| 이 문서의 10절·11절을 담은 커밋 | docs: 검토 1차 지적과 수정, 재측정 |

3절·4절·5절의 측정은 `8222250`의 src로 했고, 검토 수정 `6927e27` 뒤에 같은 측정을 다시 했습니다(11절).

### 8.2 실패하는 시험 먼저

- 새 시험 `tests/acceptance/test_req_eng_013_hwpx_pages.py`는 기준 커밋 `95ad725`의 사본에서 28건 모두 실패했습니다(단언 실패 20건, 새 모듈을 import하는 시험의 ImportError 8건, `logs/red-95ad725.log`).
- import 오류로 끝난 8건은 구현 뒤 로직을 일부러 깬 사본에서 실패하는지 확인했습니다. 여섯 가지 변이(글자 모양 범위 한 칸 밀기, 형광펜에 글자 자리 주기, 각주 번호 무시, 조판 예외를 잡지 않기, 상한 오류를 삼키기, 조판 중에 쪽 내보내기) 모두 기대한 차이로 실패했습니다(`logs/mutation-check.txt`, `tools/mutate_check.py`).
- 크기 기준과 메모리 상한 시험 6건은 고치기 전 4건이 실패했고(`logs/red-size-limit.log`), 구현 뒤 기준 비교(`<=`)를 `<`로 깨면 기준과 같은 크기 시험이 실패했습니다.

### 8.3 시험과 정적 검사

**전체 pytest.** 커밋 `8222250`에 문서 변경(README, `docs/api`, `docs/ops`, `docs/spec/package.md`)을 더한 작업 트리에서 `pytest -q -p no:cacheprovider -rs tests`(파이썬 3.12)를 한 번 돌렸습니다. 결과는 4554 passed, 28 skipped, 실패 0건(2,824.70초)입니다(`logs/full-8222250.log`). 건너뛴 28건은 모두 `tests/hwp_core`의 기존 조건(사용자 표본 없음, 한글 2022 미설치)이고, 새로 넣은 건너뛰기는 없습니다.

그 앞에 `09f051b` 직전 트리의 사본에서 돌린 전체 pytest는 9건이 실패했고(`logs/full-wt2.log`), 원인과 처리는 다음과 같습니다.

| 시험 | 원인 | 처리 |
|---|---|---|
| `test_req_nfr_040…::test_req_nfr_060_engines_import_view_only_where_already_known` | hwpx 엔진이 `docengine.view.breakage`를 직접 import함 | `596e7a2`에서 hwp 엔진 함수를 부르게 고침. 시험은 그대로 |
| `test_req_srv_041_flow_images.py`의 noori 시험, `test_hwpx_images.py`의 `noori-4-4` | 사본이 승인받은 시험 수정을 넣기 전 트리였음 | `09f051b`에 수정 포함(9.1절) |
| `test_req_srv_037` 1건, `test_req_srv_038` 2건, `test_req_ver_010` 3건 | 사본에 `data/models`·`data/odl-bench`·`data/docx-sample`이 없음(코드와 무관) | 작업 트리에 그 폴더의 링크를 걸고 다시 돌려 통과 |

**바뀐 곳 시험.**

- hwpx 쪽·엔진·그림·흐름 그림·import 규칙 시험 112건 통과(`logs/fix-size-touched.log`).
- 구조 변경 `596e7a2` 뒤 hwp5 정본, hwpx 쪽·엔진·짝, `tests/unit/engines`의 hwp 시험 518건 통과(`logs/refactor3-touched.log`).
- 메모리 폭탄 시험의 hwpx 두 건(명령줄, 서버) 통과(`logs/bomb-tests-hwpx.log`).
- `tests/hwp_core`는 전체 pytest에 들어 있습니다.

**정적 검사.** `ruff check src tests tools`는 「All checks passed!」, `ruff format --check src tests tools`는 527 files already formatted, `mypy src`는 「Success: no issues found in 222 source files」입니다.

**공통 확인 명령(`check`).** 계획의 공통 확인 명령(`uv run --python 3.12 pytest -q -p no:cacheprovider`에 패키지·서버·버전·hwp5 정본·공개 API 인수 시험과 서버 설정·오프라인 묶음 단위 시험 일곱 파일)은 문서 커밋 직전 트리에서 184 passed입니다. 마지막 커밋에서 다시 실행한 결과는 mission 기록의 `check` 줄에 남깁니다.

## 9. 바뀐 기존 시험과 범위 밖 영향

### 9.1 바뀐 기존 시험(지휘자 승인)

| 시험 | 바꾼 것 | 이유 |
|---|---|---|
| `tests/acceptance/test_req_srv_041_flow_images.py::test_req_srv_041_corpus_noori_hwpx_and_hwp5_paged_package`(이름도 바꿈) | `noori.hwpx` 패키지에 `flow.html`·흐름 그림이 있다는 단언을, `flow.html`·`flow_images`가 없고 쪽 수 3·`view_signature` `pm1:vo1`·그림 4장이 모두 webp라는 단언으로 | hwpx가 쪽 보기를 내어 hwp5 짝과 같은 패키지가 된다 |
| `tests/unit/engines/test_hwpx_images.py::test_hwpx_corpus_picture_samples_populate_image_ref_matching_images` | 내보낸 그림 수가 기대값과 같다는 단언을, 그림 요소가 가리키는 서로 다른 `image_ref` 수가 기대값과 같고 패키지 `images/`가 hwp5 짝과 같다는 단언으로 | 엔진이 쪽용 그림도 내보내 그림 수가 늘었다(6절) |

`tests/acceptance/test_req_nfr_040_security_and_packaging.py`의 「engines가 view를 import하는 파일 목록」 시험은 고치지 않았습니다. hwpx 엔진이 `view.breakage`를 직접 import하지 않고 hwp 엔진의 `with_breakage`를 부르게 했습니다(커밋 `596e7a2`).

### 9.2 범위 밖 영향

- 패키지·서버 코드는 고치지 않았습니다. `flow.html`을 담을지와 `view_signature` 접미사는 정본에 쪽이 있는지로 갈리기 때문입니다.
- `engines/limits.py`의 hwpx 메모리 상한이 2,048MiB에서 6,144MiB로 올랐습니다(7.3절).
- `docs/spec/package.md`, `docs/api/README.md`, `docs/ops/README.md`, `README.md`의 hwpx 문장을 고쳤습니다. 같은 문장에 md·txt·html·csv가 함께 적힌 곳(`docs/spec/package.md`의 쪽 없는 정본 목록과 `view_signature` 표, `docs/ops/README.md`의 `view_signature` 예)은 textpage20 노드도 고치므로 병합할 때 겹칩니다.
- txt·html·md·csv 엔진과 `engines/render`, `understand/markdown.py`는 건드리지 않았습니다.

## 10. 검토 1차 지적과 수정

검토자가 신뢰할 수 없는 입력(일부러 만든 작은 hwpx)에서 레코드로 옮기는 단계나 조판이 멈추는 문제를 지적했습니다. 0.0.6은 이런 입력을 흐름 보기로 곧바로 냈으므로, 쪽 보기를 넣으며 생긴 약점입니다. 고친 뒤에는 모두 쪽 보기나 흐름 보기로 끝납니다(`tools/hostile_battery.py`, 고치기 전 `logs/hostile-before.jsonl`, 고친 뒤 `logs/hostile-after-3.jsonl`).

| 지적 | 원인 | 수정 |
|---|---|---|
| 바탕쪽 안의 구역 정의가 바탕쪽을 다시 펼쳐 7.7KB ZIP이 멈춤 | 바탕쪽을 펼치는 깊이와 횟수에 제한이 없었다 | 바탕쪽은 구역의 첫 구역 정의에서 한 번만 펼친다. 바탕쪽 안이나 뒤 문단의 구역 정의는 다시 펼치지 않는다 |
| 구역 정의 200개 × 바탕쪽 2,000문단이 601MiB를 쓴 뒤에야 멈춤 | 옮긴 레코드 수를 세지 않았다 | 문서 전체(DocInfo와 모든 구역)가 함께 쓰는 예산으로 레코드 수(100만)와 바이트(100MB, hwp5 컨테이너 상한과 같은 값)를 레코드를 더할 때마다 세고, 넘으면 조판하지 않는다. 4,096개마다 처리 시간 상한도 본다 |
| 행이 없는 표가 `rowCnt="65535"`만큼 0을 채움 | 행 수를 속성에서 읽었다 | 행 수는 실제 `hp:tr` 수만 쓴다 |
| `colCnt`·`colSpan`·`rowSpan`이 -1이면 65,535가 되어 조판이 멈춤 | 음수에 `& 0xFFFF`를 걸었다 | 열 수는 1 이상, 칸 주소는 격자 안, 병합 수는 1 이상이면서 격자 끝까지로 자른다. 표 영역(`cellzone`)도 격자 안으로 자른다 |
| 음수 개요 수준이 조판 전체를 깨뜨림 | 속성 비트에 `max(level, 0)`이 빠졌다 | 0 이상으로 자른다. `IdMappings`의 개수도 실제 내보낸 레코드 수로 맞췄다 |
| `version.xml`이나 쓰지 않는 바탕쪽 XML이 깨지면 문서 전체가 `CORRUPT`로 실패 | 조판 단계의 `ParseError`를 모두 올렸다 | `LIMIT_EXCEEDED`와 `TIMEOUT`만 올리고 그 밖은 흐름 보기와 `RENDER_DEGRADED`로 끝낸다 |

같은 종류를 더 찾으려고 숫자 속성을 0·음수·아주 큰 값으로 바꾼 입력 41가지를 만들어 돌렸고, 세 가지를 더 고쳤습니다. 셋 다 조판(hwp5와 함께 쓰는 코드)이 입력 크기의 제곱에 비례해 도는 곳이라, 조판은 고치지 않고 hwpx를 옮기는 단계에서 비용을 세어 상한을 넘으면 조판하지 않게 했습니다. 상한과 측정값은 `engines/limits.py`의 상수 주석에 있습니다.

| 입력 | 측정 | 수정 |
|---|---|---|
| 칸 하나가 N행을 병합하고 나머지 행이 빈 표 | N=8,000에서 0.81초, 32,000에서 11.8초(N²에 비례), 65,535는 20초 안에 끝나지 않음 | 칸마다 (병합한 행 수 - 1) × 표의 행 수를 더한 값이 10억(`HWPX_LAYOUT_MAX_ROW_SPAN_COST`)을 넘으면 조판하지 않는다 |
| 한 문단에 빈 표 5,000개 | 500개 0.23초, 5,000개 15.1초(개수²에 비례) | 문단마다 (컨트롤 수)²을 더한 값이 1,600만(`HWPX_LAYOUT_MAX_CONTROL_COST`)을 넘으면 조판하지 않는다 |
| 아주 큰 글자(4,000자가 4,096pt) | 쪽 깨짐 신호 계산이 20초 안에 끝나지 않음(500pt는 0.7초) | 20pt(`HWPX_LAYOUT_LARGE_LETTER_PT`)보다 큰 글자는 글자 환산 크기에서 (크기 ÷ 20pt)²자로 센다 |

고친 뒤 41가지는 모두 끝나고 가장 느린 것이 2.5초입니다. 자르기 규칙은 정상 문서를 바꾸지 않습니다. 189건의 표 492개는 퍼징 표본 한 건을 빼면 `rowCnt`가 실제 행 수와 같고 격자 밖 칸이 없으며, 고친 커밋으로 짝 44쌍과 189건을 다시 측정한 결과가 앞과 같습니다(11절).

쪽 크기가 0이거나 여백이 쪽보다 큰 입력은 글자마다 쪽이 하나씩 나와 빨리 끝나지만(4,192쪽 0.4초), 글이 많으면 쪽 수 상한(10만 쪽)에 닿아 hwp5와 같이 `LIMIT_EXCEEDED`로 끝납니다. 이 경우는 고치지 않았습니다.

## 11. 검토 수정 뒤 다시 한 측정

검토 지적을 고친 커밋 `6927e27`의 src로 3절·4절·5절의 측정을 다시 했습니다.

- 짝 44쌍: 쪽 수 일치 44쌍, 비율 44쌍 모두 1.0000, 쪽 SVG 일치 42쌍(`pairs/final-6927e27.txt`).
- hwpx 189건: 문서별 비교 결과가 `8222250` 측정과 같습니다(시간 필드 제외). 200이 188건(쪽 보기 187, 흐름 보기 1), 422가 1건, 가장 느린 문서가 1.3초입니다(`final-6927e27/hwpx/compare.json`).
- H1 548건: 546건 일치, 2건은 양쪽 모두 `ENCRYPTED`, 차이 0건(`final-6927e27/h1/compare.jsonl`).
- 전체 pytest(`6927e27`에 문서 변경을 더한 트리): 4571 passed, 28 skipped, 실패 0건(2,735.97초, `logs/full-6927e27.log`). 건너뛴 28건은 앞과 같은 `tests/hwp_core`의 기존 조건입니다.
- hwpx 쪽·엔진·짝·그림·import 규칙·메모리 상한 시험 278건 통과(`logs/fix-review1-touched.log`), `ruff check`·`ruff format --check`·`mypy src` 통과.
- 새 시험 18건은 고치기 전 코드에서 실패했습니다(`logs/red-review1.log`, 행 병합·컨트롤 비용 시험은 `red-review1-rowspan.log`·`red-review1-controls.log`). 표 격자 시험 세 건은 자르기를 되돌린 사본에서 단언 실패를 확인했습니다(`logs/red-review1-table.log`).

## 12. 확인하지 못한 것

- `text_loss_ratio`가 0이 아닌 12건 가운데 4건(`render-p35-font-native-bitmap`, `issue3307_outline_number`, `dangjik_dutylog`, `hy_ladder3`)은 같은 문서를 hwp5로 저장한 파일이 없어, 그려지지 않은 글이 hwp5 조판에서도 같은지 대조하지 못했습니다(4.2절 표). 세 건은 표 칸 글의 일부입니다.
- 짝 44쌍 가운데 쪽 SVG가 다른 두 쌍(`charshape`, `shapecontainer-2`)은 원본 파일의 값이 다른 것으로 판단했고, 한글 프로그램의 화면과는 대조하지 못했습니다.
- 색 순서 규칙(`appVersion` `10, 0, 0, 5060`)은 말뭉치의 미리보기 그림 대조로 정했습니다. 그 버전의 한글이 모든 색 속성을 뒤집어 적는지는 말뭉치에 있는 속성까지만 확인했습니다.
- 조판(hwp5와 함께 쓰는 `hwp_layout`)과 쪽 깨짐 신호 계산이 입력 크기의 제곱에 비례해 도는 곳은 지은 입력 41가지로 찾은 세 곳만 막았습니다. 다른 곳이 더 있는지는 확인하지 못했고, 같은 약점은 일부러 만든 hwp5 파일에도 있습니다(이 노드의 범위 밖).
- 조판 크기 기준(300만)의 시간과 메모리는 이 개발 기계 한 대에서, 글자만 있는 지은 문서로 측정했습니다. 표·그림이 많은 큰 문서와 더 느린 기계에서는 측정하지 못했습니다. 기준과 같은 크기의 문서가 서버 시간 상한의 43%(127.6초)를 씁니다.
- 컨테이너(운영 문서의 측정 구성)에서는 hwpx 큰 문서를 측정하지 못했습니다.
- hwpx 그림의 OCR과 `figures`는 넣지 않았습니다(hwp5는 있음).
