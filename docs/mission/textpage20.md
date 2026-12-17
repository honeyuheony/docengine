# mission-16 textpage20 노드: txt·html·md·csv 쪽 보기(LibreOffice 조판)

0.0.6까지 txt·html·md·csv는 흐름 보기(쪽을 나누지 않은 정적 HTML `flow.html`)만 냈다. 이 노드는 네 형식도 docx·pptx·xlsx와 같은 조판 경로(`docengine.engines.render.with_rendered_pages`: LibreOffice로 PDF를 만들고, PDF를 쪽 모델로 옮기고, 쪽 글자를 정본 요소와 잇는다)로 쪽 SVG와 글 층(`text/*.json`, 쪽 글자와 요소 id를 잇는 파일)을 내게 한다. 출발 커밋은 develop `95ad725`(0.0.6)이다.

| 커밋 | 종류 | 내용 |
|---|---|---|
| d95ef46 | feat | 네 형식을 조판 경로에 잇고, csv 패키지에 시트 흐름 보기를 함께 담는다. 조판 백엔드가 없을 때와 실패할 때의 규칙을 넣는다 |
| 9c46c21 | fix | html·md의 링크 요소가 부모 문단과 같은 단어를 다퉈 `LINK_UNRESOLVED`로 남던 문제 |
| f45a720 | fix | 서버 준비 점검(`/v1/ready`)이 네 형식 표본마다 LibreOffice를 부르던 문제 |
| 89d5606, 44c522e | docs | 이 기록, README 형식 표·「LibreOffice가 없거나 끈 경우」 절, `docs/api/README.md`의 해당 문장 |
| 460b682 | fix | 쪽 보기 시험이 조판 결과(쪽에 그려진 글자)가 아니라 정본 글로 만든 글 층을 보던 문제(검토 지적) |
| 0033fff, bb34d78 | fix | 링크 요소의 쪽 위치(anchors)가 비던 문제와, 그 고침이 링크에 glyph_map을 넣어 정본 불변식을 깨던 문제(검토 지적) |
| 21ada58 | fix | 링크 위치 시험이 기준 커밋에서 단언이 아닌 `IndexError`로 끝나던 문제 |
| 326d041 | docs | 이 기록의 검토 반영, `docs/spec/package.md`·`docs/ops/README.md`의 서명 예, 두 독스트링 |
| 8058f9d | merge | develop(hwpx 쪽 보기 047b8bb, perl 없는 기반 빌드)을 받고 겹친 문서의 서명·흐름 보기 대상을 합침(7절 끝 「develop 받기」) |
| (이 커밋) | docs | 이 기록에 develop 받기와 2라운드 변이 확인 |

결론은 다음과 같다. LibreOffice가 있으면 네 형식 모두 쪽 SVG·글 층을 내고 csv는 시트 흐름 보기도 함께 담는다. html의 스크립트·외부 주소는 변환 중 실행되거나 요청되지 않는다. LibreOffice가 없거나 `DOCENGINE_OFFICE_RENDERER=none`이면 표본 29건 모두 0.0.6과 패키지 바이트가 같다. LibreOffice가 있을 때도 정본 요소 글·청크 글·markdown 본문은 29건 모두 0.0.6과 같고, 바뀐 필드는 4절의 목록이다(지휘자 승인 letter-1469).

## 1. 형식별 조판 경로

엔진은 정본을 0.0.6과 똑같이 만든 뒤, 시도할 조판 백엔드가 있으면 아래 바이트를 LibreOffice에 넘긴다. 넘기는 바이트의 인코딩과 LibreOffice 입력 필터(`--infilter`)는 `engines/render/backends.py`의 `_INPUT_FILTERS`가 확장자로 정한다.

| 형식 | LibreOffice에 넘기는 바이트 | 입력 필터 | 패키지의 흐름 보기 | `view_signature` |
|---|---|---|---|---|
| txt | 엔진이 판별한 인코딩으로 푼 글을 UTF-8로 다시 쓴 바이트 | `Text (encoded):UTF8,,,,` | 빠짐 | `pm1:vo1:lo26.2` |
| html | html 트리를 허용 태그와 `colspan`·`rowspan`만 남겨 다시 쓴 UTF-8 html(`html_tree.layout_html`) | `HTML (StarWriter)` | 빠짐 | `pm1:vo1:lo26.2` |
| md | markdown-it 렌더링(원본 html은 `<pre>` 글로, 그림은 대체 글로, 인라인 html 태그는 버림)을 html과 같은 허용 태그로 다시 쓴 바이트. 확장자 `.html`로 보낸다 | `HTML (StarWriter)` | 빠짐 | `pm1:vo1:lo26.2` |
| csv | 읽은 레코드를 모든 필드를 따옴표로 감싼 쉼표 구분 UTF-8로 다시 쓴 바이트. 인쇄 보기(`print_view=True`)로 만든다 | `CSV:44,34,76,1,,0,true,false` | 함께 담음 | `pm1:vo1:fl2:lo26.2` |

- txt는 cp949 표본에서 인코딩이 LibreOffice까지 이어지는 것을 시험으로 본다. 시험은 쪽 모델에 실제로 그려진 글자(`GlyphRun`)에 한글 문구가 있는지 본다. 엔진이 원본 cp949 바이트를 그대로 넘기면 LibreOffice가 글자를 깨뜨려 그리고 시험이 실패한다(변이로 확인함). 글 층(`text/*.json`)은 정본 글로 만들어지므로 조판 결과 확인에 쓰지 않는다.
- csv 필터의 마지막 두 값(`true,false`)은 따옴표 필드를 글로 두고 수·날짜로 바꾸지 않는다는 뜻이다. LibreOffice 26.2.6에서 `007`·`=1+1`·`2024-01-02`가 원문 그대로 찍히는 것을 측정했다. 값으로 읽으면 각각 `7`·`2`·날짜 서식이 되어 원문 칸과 이을 수 없다.
- md 표현을 정본에 맞춘 이유는 쪽 글자와 정본 글을 단어 차례로 맞추기 때문이다. 정본은 md의 원본 html 블록을 포함 개체 글 그대로, 그림은 대체 글로 가진다.
- 흐름 보기 수록과 `view_signature`는 `package.includes_flow_view`가 정한다. 쪽이 있으면 흐름 보기를 빼고, 예외 형식 집합 `_FLOW_WITH_PAGES_FORMATS`(xlsx·ods)에 csv를 더했다(지휘자 승인 letter-1454). txt·html·md는 docx와 같은 규칙을 따른다.
- 빈 csv(레코드 0개)는 인쇄할 칸이 없어 조판하지 않는다.

## 2. LibreOffice가 없거나 끈 경우(계약 C2-2)

승인한 규칙(letter-1456)은 다음과 같다. 시도할 조판 백엔드가 하나도 없으면(`DOCENGINE_OFFICE_RENDERER=none`이거나 `soffice` 실행 파일이 없고, Office 변환 노드·상용 엔진 설정도 없음) 네 형식은 경고 없이 0.0.6과 같은 흐름 보기를 낸다. 백엔드가 있는데 실행이 실패하면(시간 초과·충돌·PDF 아님) 오피스 문서처럼 `RENDER_DEGRADED`를 남기고 흐름 보기를 낸다.

이유는 두 가지다. 첫째, 네 형식은 흐름 보기가 원본을 잃지 않는 본래 보기라서, docx의 흐름 보기 대체와 달리 줄어든 것이 없다. 둘째, 오피스와 같이 항상 경고를 남기면 LibreOffice 없는 배포와 파이썬 라이브러리 사용자의 모든 txt·md·html·csv 정본에 경고가 하나씩 늘어 `canonical.json` 바이트가 0.0.6과 달라지고, 경고를 실패 신호로 쓰는 호출 서비스가 영향을 받는다. 백엔드가 있는데 실패한 경우는 운영자가 쪽 보기를 기대한 상황이라 경고를 남긴다.

판정 함수는 `flow_document.flow_format_pages_wanted`(옵션이 막지 않고 `render.layout_backend_available`이 참일 때만 조판)다. 시험은 `test_req_eng_065_without_any_backend_keeps_flow_view_and_adds_no_warning`(두 설정 × 네 형식)과 `test_req_eng_065_failing_backend_keeps_flow_view_and_warns_render_degraded`(네 형식)다.

## 3. html의 스크립트·외부 주소(계약 C2-4)

LibreOffice 프로필의 기존 차단 설정(매크로 실행 금지, `BlockUntrustedRefererLinks`)만으로는 막히지 않는 요청이 있었다. 네트워크가 닿는 컨테이너(`--network host`)에서 docengine의 `LibreOfficeBackend`로 원본 html을 변환하면 `<link rel="stylesheet">`의 css를 `OPTIONS`·`HEAD`·`GET`으로 요청했다(그림 `src`는 막혔다). 기본 프로필이면 그림도 요청했다. 그래서 html·md는 LibreOffice에 넘기기 전에 다시 쓴다.

- 남기는 것: 블록·표·목록·인라인 서식 태그와 `colspan`·`rowspan` 속성, 글.
- 버리는 것: `script`·`style`·`template`·`noscript`·`iframe`·`object`·`svg`·`math`·`select`·`textarea`·`title` 요소와 그 안쪽, `img`·`link`·`embed`·`input`·`meta`·`base`·`source`·`track`·`area`·`param`, 모든 `src`·`href`·`style` 속성, `head` 전체. `form`은 태그만 벗기고 안쪽 글은 남긴다. 목록에 없는 태그도 태그만 벗긴다.

시험은 세 가지다.

| 시험 | 무엇을 보나 |
|---|---|
| `test_req_eng_065_libreoffice_fetches_stylesheet_of_raw_html_when_network_is_reachable` | 대조군. 이 시험의 HTTP 서버가 LibreOffice의 요청을 실제로 볼 수 있다는 것(원본 html이면 `GET /link.css`가 온다) |
| `test_req_eng_065_conversion_runs_no_script_and_requests_no_external_address[html·md]` | 같은 명령(`DOCENGINE_TEST_LO_COMMAND`의 `--network none`을 `--network host`로 바꿈)으로 엔진을 거치면 쪽은 나오고, 요청과 접속이 0건이고, `document.write` 글이 쪽에 없다 |
| `test_req_eng_065_html_converts_under_network_none_command` | 배포와 같은 `--network none` 명령으로도 변환이 끝나고 `RENDER_DEGRADED`가 없다 |

다시 쓰기를 빼고 원본 바이트를 넘기도록 잠시 바꾸면 둘째 시험이 `OPTIONS /link.css` 등 6건의 요청으로 실패하는 것을 확인한 뒤 되돌렸다.

## 4. 0.0.6 대비 비교(계약 C2-3)

표본은 형식마다 6~9건, 모두 29건이다. 저장소 `tests/acceptance`의 내장 표본 문자열을 파일로 옮긴 것, 저장소 공개 파일, 공개 말뭉치(CommonMark 명세, csv-spectrum, docling html 시험 자료, 한국어 위키백과 html 한 건, OmniDocBench README), 이 노드에서 만든 합성 파일(cp949 txt, 세미콜론·탭 csv, 스크립트가 든 html)이다. 측정은 `git archive`로 푼 사본 서버(포트 18212, LibreOffice는 `docengine-lo:26.2.6` 컨테이너 `--network none`)에 `outputs=package,chunks,markdown`으로 보냈다. 원자료와 스크립트는 저장소 밖 측정 폴더 `data/mission20/textpage20/`(`sample-list.tsv`, `fetch_packages.py`, `compare.py`, `compare-new-bb34d78-{lo,none}.json`)에 있다. 마지막 측정은 bb34d78 사본이고, 경고 목록과 markdown은 f45a720 사본과 29건 모두 같다.

| 조건 | 문서 | tar 바이트 같음 | 정본 요소 글(id·kind·text) 같음 | 청크 글 같음 | markdown 같음 |
|---|---|---|---|---|---|
| `DOCENGINE_OFFICE_RENDERER=none` | 29 | 29 | 29 | 29 | 29 |
| LibreOffice 있음 | 29 | 0 | 29 | 29 | 본문 29, 바이트 0(앞머리 한 줄) |

LibreOffice가 있을 때 바뀐 필드(승인 letter-1469):

- markdown: 앞머리(front matter)에 `page_count: N` 한 줄이 생긴다. 본문은 29건 모두 같다. docx처럼 `metadata.page_count`가 생겨서다.
- 정본: `metadata.page_count`, `pages`(쪽 모델), `breakage`, `engine_log.engines`에 `layout_backend` libreoffice 26.2.6.3, 요소의 `anchors`·`glyph_map`, `fonts`(7건), `warnings`(12건, 아래 표).
- 청크: `page_start`·`page_end`. 청크 글은 같다.
- `head.json`: `page_sizes`, `view_signature`(`pm1:vo1:fl2` → txt·html·md `pm1:vo1:lo26.2`, csv `pm1:vo1:fl2:lo26.2`).
- 패키지 항목: `pages/*.svg`·`text/*.json`이 더해진다. txt·html·md는 `flow.html`·`flow.css`가 빠지고 csv는 남는다.

문서별 쪽 수, 변환 시간(서버 응답까지 초, 95ad725 → f45a720 측정), 새 경고는 다음과 같다. 0.0.6에서는 29건 모두 경고가 없었다.

| 문서 | 쪽 | 시간(초) | 새 경고 |
|---|---|---|---|
| csv/comma_in_quotes.csv | 1 | 0.124 → 0.943 | 없음 |
| csv/hwpx_headings.csv | 14 | 0.219 → 1.649 | RENDER_DEGRADED 4 |
| csv/json.csv | 1 | 0.124 → 0.929 | 없음 |
| csv/korean-semicolon.csv | 1 | 0.028 → 0.78 | 없음 |
| csv/korean-tab-cp949.csv | 1 | 0.033 → 0.818 | 없음 |
| csv/location_coordinates.csv | 1 | 0.034 → 0.874 | 없음 |
| csv/quotes_and_newlines.csv | 1 | 0.034 → 0.855 | 없음 |
| csv/simple_crlf.csv | 1 | 0.032 → 0.845 | 없음 |
| csv/utf8.csv | 1 | 0.036 → 0.815 | 없음 |
| html/active-content.html | 1 | 0.034 → 0.996 | LINK_UNRESOLVED(그림) 1 |
| html/example_01.html | 1 | 0.035 → 0.989 | LINK_UNRESOLVED(그림) 1 |
| html/html_code_snippets.html | 1 | 0.035 → 0.982 | FONT_UNMAPPED 1, FONT_SUBSTITUTED 1 |
| html/html_rich_table_cells.html | 1 | 0.031 → 1.003 | LINK_UNRESOLVED(그림) 1 |
| html/hyperlink_03.html | 1 | 0.032 → 0.985 | 없음 |
| html/kowiki-c1f44d4d.html | 19 | 0.113 → 1.779 | LINK_UNRESOLVED(그림) 22 |
| html/table_02.html | 1 | 0.025 → 0.999 | 없음 |
| html/tests-062-sample.html | 1 | 0.035 → 0.983 | 없음 |
| md/csv-spectrum-readme.md | 1 | 0.043 → 0.968 | FONT_UNMAPPED 1, FONT_SUBSTITUTED 1 |
| md/docengine-CHANGELOG.md | 5 | 0.045 → 1.205 | FONT_UNMAPPED 1, FONT_SUBSTITUTED 1 |
| md/docengine-README.md | 13 | 0.097 → 1.696 | RENDER_DEGRADED 2, FONT_UNMAPPED 1, FONT_SUBSTITUTED 1, LINK_UNRESOLVED(표 칸) 1 |
| md/docengine-api-README.md | 12 | 0.09 → 1.722 | RENDER_DEGRADED 4, FONT_UNMAPPED 1, FONT_SUBSTITUTED 1, LINK_UNRESOLVED(표 칸) 7 |
| md/omnidocbench-README.md | 43 | 0.078 → 2.972 | FONT_UNMAPPED 1, FONT_SUBSTITUTED 1 |
| md/tests-063-sample.md | 1 | 0.029 → 0.969 | FONT_UNMAPPED 1, FONT_SUBSTITUTED 1 |
| txt/FONTLOG.txt | 2 | 0.026 → 0.986 | 없음 |
| txt/OFL.txt | 2 | 0.036 → 1.043 | 없음 |
| txt/cmark-gfm-spec-27d942c.txt | 160 | 0.13 → 6.587 | 없음 |
| txt/korean-cp949.txt | 1 | 0.034 → 0.9 | 없음 |
| txt/korean-utf8-crlf.txt | 1 | 0.027 → 0.884 | 없음 |
| txt/tests-063-sample.txt | 1 | 0.038 → 0.879 | 없음 |

변환 시간의 29건 합은 9c46c21 측정에서 1.7초에서 43.7초로 늘었다. LibreOffice 컨테이너를 한 번 띄우는 데 1초 가까이 든다. README에 「LibreOffice가 있으면 txt·html·md·csv도 조판 시간이 들고, 끄려면 `DOCENGINE_OFFICE_RENDERER=none`」을 적었다.

경고 원인은 다음과 같다.

| 경고 | 건수(문서) | 원인 |
|---|---|---|
| LINK_UNRESOLVED(그림) | 25(4) | html 엔진은 그림 바이트를 부르지 않고 다시 쓴 html에서도 `img`를 버리므로 쪽에 그림이 없다. 그리지 않은 사실이 맞으므로 경고를 그대로 둔다 |
| LINK_UNRESOLVED(표 칸) | 8(2) | md 표에 줄을 나눌 수 없는 긴 코드 글(예: `DOCENGINE_SERVER_JOB_RETENTION_SECONDS`)이 있어 표가 쪽 폭을 넘고, 오른쪽 열(api README 서버 옵션 표의 `뜻` 열 등)이 쪽 밖으로 밀려 그려지지 않는다. LibreOffice PDF 3쪽 그림으로 확인했다 |
| RENDER_DEGRADED | 10(3) | 위와 같이 쪽 밖으로 나간 글자를 PDF 엔진이 쪽 모델에서 뺐다는 경고(「쪽 상자 밖으로 완전히 나간 글자 N개를 쪽 모델에서 뺐다」)다. csv/hwpx_headings.csv는 긴 글 칸이 인쇄 쪽 오른쪽 끝을 넘는다 |
| FONT_UNMAPPED·FONT_SUBSTITUTED | 각 7(7) | html·md 엔진이 코드 글 run에 적는 글꼴 이름 `monospace`가 글꼴 대체표에 없다. LibreOffice는 코드 글을 Liberation Mono로 그린다 |

monospace 경고는 대체표에 항목을 더하면 없어지는지 한 번만 확인했다(코드는 바꾸지 않았다). 사본의 `fonts/substitution.json`에 `monospace`(분류 monospace, 일반 대체 Noto Sans Mono CJK KR)를 더하고 표본 세 건(tests-063-sample.md, docengine-CHANGELOG.md, html_code_snippets.html)을 변환했다. 폭 동일 대체(`metric_compatible`)를 Liberation Mono로 두면 두 경고가 모두 없어지고 글꼴 사용 기록이 `metric_compatible`이 된다. DejaVu Sans Mono로 두면 FONT_UNMAPPED만 없어지고 FONT_SUBSTITUTED는 남는다. LibreOffice가 실제로 쓴 글꼴이 Liberation Mono이기 때문이다.

## 5. 링크 요소(9c46c21·0033fff·bb34d78)

d95ef46으로 받은 표본에서 `LINK_UNRESOLVED`가 460건 나왔고, 그 가운데 390건이 링크 요소(`Kind.LINK`)였다(kowiki html 한 건에서 303건). 링크 요소 글은 부모 문단·목록 항목 글의 일부인데, 쪽 글 맞추기(`render/pages.py`의 `_Linker`)가 부모와 링크를 둘 다 글 묶음에 넣었다. 부모가 글자를 가져가면 링크는 남거나 먼 곳의 같은 단어에 붙었다. 고친 뒤에는 링크 요소를 글 묶음에 넣지 않고 글자는 부모가 잇는다. 표본의 `LINK_UNRESOLVED`는 460건에서 33건(그림 25, 표 칸 8)으로 줄었다. 시험은 목록 항목 전체가 링크인 html·md 두 건(`test_req_eng_065_link_inside_list_item_does_not_leave_link_unresolved`)이며 d95ef46에서 단언 실패, 9c46c21에서 통과한다.

링크 요소를 글 묶음에서 빼기만 하면 링크의 `anchors`가 비어 `locate(링크 id)`가 빈 목록을 돌려준다. 그래서 쪽 글 맞추기가 부모 글 안의 링크 위치(앞 링크 끝부터 찾는다)로 부모 `glyph_map` 구간을 잘라 링크의 글줄별 상자를 만든다. 링크에는 `glyph_map`을 두지 않는다. 정본 불변식은 `glyph_map`이 가리키는 글자 조각의 소유 요소가 그 요소 자신이어야 한다고 정하는데, 글자 조각의 소유 요소는 부모 문단 하나이기 때문이다. `locate`는 `glyph_map`이 없으면 `anchors`를 돌려준다. 표본 29건에서 글이 있는 링크 631개가 모두 위치를 얻었고(hyperlink_03 7/7, kowiki 501/501, docengine README 52/52), 불변식 문제는 0건이다. 시험 `test_req_eng_065_link_element_is_located_inside_its_paragraph`(html·md)는 링크 상자가 부모 문단 상자 안에서 더 좁은지, 링크 `glyph_map`이 비었는지, 불변식 문제가 없는지 본다.

`Kind.LINK`는 html·md 엔진만 만든다(저장소 전체 검색). 오피스 경로가 바뀌지 않는다는 것을 표본 14건(링크 관계가 든 docx 6건, 링크 없는 docx 2건, pptx 3건, xlsx 2건, odt 1건, 목록은 측정 폴더 `office-list.tsv`)을 95ad725와 9c46c21·bb34d78 사본 서버로 받아 확인했다. 두 번 모두 13건은 tar 바이트가 같다. xlsx/customIndexedColors.xlsx 한 건은 LibreOffice 기본 머리글이 변환 날짜·시각을 찍어 달랐고, `canonical.json` 차이는 그 머리글 글 한 줄(9c46c21은 `01:38:10` → `01:38:32`, bb34d78은 `01:38:10` → `03:15:08`)뿐이다. 같은 95ad725 코드로 1분 간격으로 두 번 변환해도 그 글이 `01:39:10`·`01:40:13`으로 달라지는 것을 확인했다. 링크가 든 odt는 측정 폴더 표본(500KB 아래)에서 찾지 못해 넣지 못했다.

## 6. 서버 준비 점검(f45a720)

`/v1/ready`는 서버 시작 때와 주기(기본 60초)마다 형식별 극소 표본을 실제로 변환한다. d95ef46·9c46c21에서는 txt·md·html·csv 표본도 조판해, 점검마다 LibreOffice 호출이 docx 1회에서 5회로 늘었다. f45a720은 `EngineOptions.flow_format_pages`(기본 참)를 두고 준비 점검만 거짓으로 넘긴다. 네 형식 표본은 엔진만 점검하고, 조판 경로는 docx 표본이 점검한다. 일반 변환 요청은 요청 필드로 `EngineOptions`를 만들어 이 값이 기본 참이므로 바뀌지 않는다.

측정은 같은 서버 설정(`--max-active 3`, 기본 주기)에서 LibreOffice 명령 앞에 호출마다 한 줄을 남기는 감싸기 스크립트를 두고 했다. 첫 점검 시간은 0.5초 간격으로 `/v1/ready`를 물어 잰 값이라 그 단위로 끊긴다.

| 코드 | 첫 점검까지(초) | 첫 점검의 형식별 시간(ms, txt·md·html·csv·docx) | 주기 점검마다 LibreOffice 호출 |
|---|---|---|---|
| 95ad725 | 3.08, 2.56, 2.56, 2.56, 2.56(평균 2.66) | 20·20·27·19·1009 | docx 1회 |
| 9c46c21 | 7.23 | 1103·1014·1054·944·1004 | csv·txt·html·md·docx 5회 |
| f45a720 | 3.07, 2.56, 2.56, 2.56(평균 2.69) | 10·11·11·12·864 | docx 1회 |

f45a720의 첫 점검 평균은 95ad725의 1.01배다. 시험은 `tests/unit/server/test_readiness.py`의 두 건이다. `test_readiness_calls_libreoffice_only_for_docx_among_probe_samples`는 9c46c21에서 단언 실패(호출 파일 `input.csv`·`input.txt`·`input.html`·`input.html`·`input.docx`), f45a720에서 통과한다. `test_readiness_text_format_probe_still_runs_its_engine`은 txt·md 표본이 여전히 엔진을 돌려 엔진 실패(`CORRUPT`)를 잡는다는 것을 본다.

## 7. 시험

- 새 시험 파일 `tests/acceptance/test_req_eng_065_text_pages.py`(28건). REQ-ENG-065는 `docs/spec/requirements.yaml`에 없어서 파일 이름은 지휘자 brief대로 두고, 모듈 설명에 가장 가까운 REQ-ENG-041·044·046·047·062를 적었다. 실제 LibreOffice가 필요한 시험은 `test_req_eng_041`과 같이 `DOCENGINE_TEST_LO_COMMAND`가 없으면 건너뛴다(지휘자 승인 letter-1456). 쪽 SVG 구조 시험은 그 값이 없으면 고정 PDF를 쓰는 가짜 soffice로 돈다.
- 쪽에 그려졌는지는 쪽 모델의 글자 조각(`GlyphRun`) 글을 공백 없이 이어 본다. 글 층(`text/*.json`)은 정본 글로 만들어 조판 결과를 보지 못하므로 글 층이 비지 않았다는 확인에만 쓴다. 쪽 SVG는 글자마다 `<text>`를 따로 내므로 글을 찾는 데 쓰지 않는다. 실제 LibreOffice로 도는 시험은 모두 `invariant_problems(canonical) == []`도 단언한다.
- 95ad725 사본(`PYTHONPATH`)에서 28건 가운데 19건이 단언 실패(쪽 없음, 그려진 글 없음, 이은 위치 없음, `RENDER_DEGRADED` 없음)하고 9건(백엔드 없음 8건, 대조군 1건)이 통과했다. 이 9건은 0.0.6에서도 맞아야 하는 동작이다. 목록 항목 링크 시험 2건은 d95ef46에서, 링크 위치 시험 2건은 44c522e·0033fff에서 단언 실패했다. 지금은 28건이 `DOCENGINE_TEST_LO_COMMAND`를 준 환경에서 건너뜀 0건으로 통과한다.
- 변이 확인: txt 엔진이 원본 cp949 바이트를 넘기게 바꾸면(`txt_engine.py`의 `text.encode("utf-8")`을 `data`로) cp949 시험이 깨진 그려진 글로 실패하고, 다시 쓴 html에 `SCRIPT-RAN` 문단을 그리게 바꾸면(`html_tree.layout_html`의 끝에 `<p>SCRIPT-RAN</p>`) html·md 외부 주소 시험 2건이 실패한다. 326d041의 `git archive` 사본 세 벌(원본·변이 둘)로 다시 돌려 원본 28건 통과, 변이마다 위 시험만 실패(1건·2건)하는 것을 확인했다(측정 폴더 `mut2-326d041/`). 다시 쓰기를 빼면 외부 주소 시험이 요청 6건으로 실패한다(3절). 셋 다 되돌린 뒤 통과한다.
- 바꾼 기존 시험 기대값은 하나다. `test_req_srv_043_office_renderer_signature.py`의 LibreOffice 켜짐 서버에서 md는 이제 쪽을 내므로, hwpx와 함께 묶여 있던 반복문에서 md를 떼어 docx와 같은 단언(쪽 있음, `flow.html` 없음, `pm1:vo1:lo26.2`)으로 바꿨다(지휘자 승인 letter-1458). hwpx 단언은 그대로 두었다. develop을 받은 뒤에도 이 시험의 극소 hwpx(`readiness._minimal_hwpx`)는 쪽 정의가 없어 조판하지 못하고 흐름 보기(`pm1:vo1:fl2`)로 끝나므로 단언이 맞고, 그 사실을 주석으로 적었다. 쪽 정의가 있는 hwpx의 `pm1:vo1`은 `test_req_eng_013_hwpx_pages.py`가 본다.

- 검토 반영 전 전체 pytest(89d5606, 시험 환경 변수와 실제 LibreOffice 명령을 줌)는 4546건 통과, 30건 건너뜀이다. 건너뛴 30건은 모두 이 노드 전부터 있던 조건(사용자 hwp 말뭉치 변수 없음, 한글 2022 설치 없음, 정의서 평문 파일 없음)이다. 계획의 공통 확인 명령 184건과 `ruff check`·`ruff format --check`·`mypy src`도 통과했다.

### develop 받기(8058f9d)

develop에 hwpx 쪽 보기(hwpxpage20, 047b8bb)와 perl 없는 기반 빌드(perlb20)가 병합되어 `git merge develop`으로 받았다. 충돌은 문서 세 파일(README의 서버 이미지 빌드 문단, `docs/ops/README.md`의 `view_signature` 예, `docs/spec/package.md`의 쪽 없는 정본 목록·흐름 보기 동봉 목록·서명 표)이었다. 두 노드의 사실을 합친 서명은 다음과 같다.

| 문서 | `view_signature` |
|---|---|
| `hwp5`·`hwpx`·`pdf`·이미지 | `pm1:vo1` |
| LibreOffice로 조판한 `docx`·`pptx`·`odt`·`odp`·`txt`·`html`·`md` | `pm1:vo1:lo26.2` |
| LibreOffice로 인쇄 쪽을 만든 `xlsx`·`ods`·`csv` | `pm1:vo1:fl2:lo26.2` |
| 조판하지 못한 `hwpx`, 인쇄 영역 없는 `xlsx`·`ods`·`xls`, 조판 백엔드가 없거나 조판이 실패한 `txt`·`html`·`md`·`csv` | `pm1:vo1:fl2` |

`docs/api/README.md`의 검토 화면 문장(쪽 모델이 없는 문서)에도 LibreOffice가 없을 때의 txt·html·md·csv를 더했다. 병합 결과에서 `test_req_eng_065`·`test_req_srv_043`·`tests/unit/server/test_readiness.py`·`test_req_eng_013_hwpx_pages.py`와 네 형식·문서를 읽는 시험을 합친 14개 파일 309건이 건너뜀 없이 통과했고, `ruff check`·`ruff format --check`·`mypy src`도 통과했다.

## 8. 한계와 확인하지 못한 것

- 글 층(`text/*.json`)은 문단·제목·목록 항목·캡션만 담는다(`TEXT_BLOCK_KINDS`). csv 칸은 xlsx처럼 글 층에 없고, 칸 요소의 `anchors`·`glyph_map`으로 쪽 글자와 이어진다.
- Calc 인쇄 쪽에는 LibreOffice 기본 머리글·바닥글(시트 이름 `input`, `Page 1`)이 찍힌다. 인쇄 보기라 이 글은 정본 요소와 잇지 않는다.
- html은 CSS를 버리고 그리므로 브라우저 모양과 다르다. 그림은 그리지 않는다. 줄을 나눌 수 없는 긴 글이 든 표는 쪽 폭을 넘어 오른쪽 열이 잘린다(4절).
- 네트워크 요청 시험은 docker의 `--network host`(Linux) 또는 docker 없이 직접 띄운 soffice를 가정한다. 다른 운영체제의 docker에서 host 네트워크가 꺼져 있으면 대조군 시험이 실패해 그 사실을 알린다. Linux에서만 실행했다.
- 링크가 블록을 감싸 문단의 형제로 붙는 경우(`<a href><p>…</p></a>`)는 부모 글 안에서 찾지 않으므로 그 링크는 위치를 얻지 못한다(경고는 남기지 않는다). 링크에는 `glyph_map`이 없어 `locate(링크 id, start, end)`의 글자 범위는 무시되고 링크 전체의 글줄 상자를 돌려준다.
- 표본의 가장 큰 txt는 216KB(160쪽)다. 검토자 측정으로 5,000행×5열 csv(198KB, 95쪽)는 LibreOffice 있음 13.95초, 20,000행×5열(818KB, 378쪽)은 57.48초였다(경고·불변식 문제 0건). 이 노드는 수 MB 크기 txt·csv의 조판 시간과 메모리를 측정하지 않았다. 조판은 `with_rendered_pages`의 기존 시간 예산 안에서 돌고, 넘기면 문서 모델만 내고 `RENDER_DEGRADED`를 남긴다.
