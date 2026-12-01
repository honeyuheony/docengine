# mission-11 tocchunk7 노드: 목차 줄의 쪽 오연결과 목차 청크 쪽 범위

docx·pptx·xlsx·odf 쪽 보기는 LibreOffice로 조판한 PDF를 쪽 모델(쪽마다 글자·그림·선의 위치)로 옮긴 뒤, 쪽의 단어를 문서 모델 요소의 글과 맞춰 요소마다 쪽 자리(anchor, 그 요소가 그려진 쪽과 상자)와 글자 대응표(glyph_map)를 붙인다. 이 일을 하는 곳이 `src/docengine/engines/render/pages.py`의 `_Linker`다(이하 「쪽 글 잇기」). 청크의 쪽 범위(`page_start`·`page_end`)는 청크에 든 요소들의 anchor 쪽 가운데 가장 작은 값과 가장 큰 값이다.

6차 docxview6 검토에서 `oasis__taxii-v2.1-os.docx`의 목차 줄 「1.6.3 Endpoints 12」가 53쪽 본문에 이어져, 목차 청크의 쪽 범위가 4~53쪽으로 넓어졌다는 지적이 있었다. 이 노드는 그 원인을 쪽 글 잇기에서 찾아 세 커밋으로 규칙 둘을 고쳤다.

1. 차례 맞추기가 앞 쪽에서 이미 쓴 문서 글과도 맞췄다. 그래서 같은 문단이 두 번 나오는 문서에서 이 쪽의 단어를 잇지 못하고 먼 자리로 보냈다. 이미 쓴 단어를 차례 맞추기에서 뺐다(e243904). 이 규칙이 한 글자만 쓴 단어까지 빼 문단을 가르는 것을 찾아, 모든 글자를 쓴 단어만 빼도록 좁혔다(1cd00c9).
2. 조판한 목차 줄은 점선 리더가 제목 끝 단어와 쪽 번호를 「Endpoints....12」처럼 한 단어로 붙인다. 그래서 목차 줄이 목차 쪽에 거의 이어지지 않고 빈 자리로 남아, 본문 쪽의 같은 단어가 그 자리를 가져갔다. 쪽 단어를 리더에서 끊었다(acb9c7f). 이 커밋은 리더를 버려 기입란처럼 문서 글 자체에 든 점선의 글자 대응을 잃었으므로, 리더를 따로 한 단어로 남기도록 고쳤다(1e69f3d, 3.1절).

taxii 목차 청크는 4~5쪽으로 돌아왔다. 오피스 112건의 TH-42 분자(배치된 문단·캡션 글자 가운데 글자 대응표가 있는 글자 수)는 5,359,665에서 5,399,719로 40,054글자 늘었다. 앞뒤 요소와 4쪽 넘게 어긋난 anchor는 docx에서 784에서 641로, xlsx를 같은 열 기준으로 세면 183에서 142로 줄었다. 문서 끝 목록처럼 같은 긴 단어가 있는 먼 요소로 가는 연결은 남았다(6절). H1과 ODL 값은 together6과 같다.

## 1. 측정 환경과 방법

| 항목 | 값 |
|---|---|
| 기계 | 개발 기계(CPU 12개, 메모리 27GB). 다른 작업자 셋과 같이 쓴다. 측정 중 1분 부하는 4~11이었다 |
| 환경 | `uv sync --all-extras --python 3.12 --locked`, `viewer`는 `npm ci && npm run build` |
| LibreOffice | Docker 이미지 `docengine-lo:26.2.6`(바꾸지 않았다) |
| 자료 | 주 checkout의 `data` 하위 항목을 이 worktree의 `data/`에 기호 링크로 연결했다. 결과는 이 worktree의 실제 폴더 `data/bench`에만 썼다 |
| 측정 소스 | 커밋마다 `git archive <커밋> src corpus docs/spec tools`를 `data/bench/src-<커밋>`에 풀고 `PYTHONPATH`로 앞세웠다. 기준은 3eac41b(together6을 기록한 커밋)다. 3eac41b의 `src`는 together6이 측정한 eee4365와 검토 화면 문구만 다르다 |

### 1.1 먼 anchor와 청크 쪽 범위 측정

bench 결과 파일에는 anchor가 남지 않는다. 그래서 측정 스크립트 `anchors.py`(저장소에 넣지 않음, `data/bench/tocchunk7/`)를 따로 썼다. 오피스 목록 112건을 `docengine.api.parse`로 읽고, 본문 요소를 문서 차례로 순회하며 anchor가 있는 요소마다 쪽 집합을 얻는다. 같은 스크립트가 `api.chunk`의 청크 쪽 범위와, bench와 같은 함수(`glyph_map_coverage`)로 센 TH-42 분자·분모를 함께 적는다.

- 먼 anchor: 요소의 anchor 쪽 하나가, 문서 차례에서 바로 앞과 바로 뒤에 있는 anchor 있는 요소의 쪽 모두와 4쪽 넘게 떨어지면 하나로 센다. 머리글·바닥글(`furniture`)은 모든 쪽에 나오므로 뺐다. 이 정의가 검토의 정의와 같은지는 확인하지 못했다. 검토가 적은 값(taxii 8, Annex 5, financial_close 3)과 이 정의로 센 3eac41b 값(5, 4, 2)이 다르다. 그래서 아래 비교는 모두 이 정의 하나로 기준과 수정 코드를 측정했다.
- xlsx 인쇄 보기는 인쇄 쪽이 열 묶음으로 나뉜다. 그래서 문서 차례(행 우선)에서 이웃한 칸이 멀리 떨어진 쪽에 정상으로 놓인다. xlsx는 같은 열의 위아래 칸을 이웃으로 삼는 측정(`xlsx_order.py`)을 따로 했다.
- LibreOffice가 만든 PDF는 처음 실행 때 `data/bench/tocchunk7/pdf-cache`에 저장하고 다음 실행부터 다시 썼다. 엔진은 spawn 자식 프로세스에서 돌므로, 스크립트가 자식에서 다시 import될 때 `pages.render_first_working`을 캐시를 읽는 함수로 바꾼다. 캐시로 측정한 TH-42 분자 합(3eac41b 코드의 taxii 110,262/111,161, 1cd00c9 코드의 합 5,399,719/5,419,989)이 bench 보고서 값과 같다.
- `tdf173869.ppt`는 ppt를 pptx로 바꾸는 단계가 실패한다(bench에서도 together6과 같이 그리기 실패). 이 문서는 검사불가 1건으로 셌다.

## 2. 원인

### 2.1 taxii 53쪽에서 일어난 일

추적 스크립트(`trace.py`, `trace_blocks.py`, `trace_global.py`)로 3eac41b 코드에서 b65(목차 줄 「1.6.3 Endpoints\t12」)에 이어진 쪽 단어를 찾았다. 53쪽의 「Endpoint」 하나가 문서 글 8066번째 글자, 곧 b65 「Endpoints」의 앞 여덟 글자에 이어졌다.

쪽 글 잇기는 쪽마다 세 단계로 단어를 맞춘다.

1. 차례 맞추기: 쪽 단어 목록과 문서 단어 목록을 `difflib.SequenceMatcher`로 맞춘다. 문서 쪽은 지난 쪽이 끝난 자리(`word_cursor`)보다 1,000단어 앞부터 본다. 맞은 블록 가운데 빈 자리(아직 다른 쪽 글자에 이어지지 않은 글자)인 단어만 잇는다. 8단어보다 짧은 블록은 지난 블록에서 멀면 버린다.
2. 이웃 찾기: 남은 단어를 앞뒤로 이은 단어 자리 근처(±800글자)에서 찾는다.
3. 문서 전체 찾기: 그래도 남은 단어 가운데 8글자 이상인 것을 문서 글 전체에서 찾아 첫 빈 자리에 잇는다.

taxii 53쪽의 「this Endpoint supports filtering as defined in section …」 문단은 앞 절(b550·b551)에도 같은 글로 있다. 차례 맞추기는 길이가 같은 일치가 둘이면 앞의 것을 고르므로, 앞 쪽이 이미 쓴 b550·b551 사본과 맞췄다(53쪽 블록 `doc 12234 size 8 b550`, `doc 12277 size 34 b551`). 쓴 자리라 이 단어들은 잇지 못했다. 이웃 찾기는 다음에 이은 단어 자리(앞 사본)까지를 범위로 잡아 실제 문단(b569·b570)에 닿지 못했다. 남은 8글자 이상 단어는 문서 전체 찾기로 갔고, 「Endpoint」의 첫 빈 자리는 목차 줄 b65의 「Endpoints」였다. 목차 줄은 목차 쪽에서 쓰이지 않아 빈 자리였다(2.2절).

4c3e531에서 b65에 anchor가 없었던 것은 조판이 달라 그 쪽의 단어가 이 경로를 타지 않았기 때문이다. 파생 글꼴(docxview6)은 쪽 경계를 옮겨 이 경로를 드러냈을 뿐이고 원인이 아니다.

### 2.2 목차 줄이 목차 쪽에 이어지지 않는 이유

taxii 5쪽의 조판 글은 `1.6.3 Endpoints.......12`처럼 점선 리더가 제목 끝 단어와 쪽 번호 사이를 공백 없이 채운다. 쪽 단어는 공백으로 나누므로 「Endpoints.......12」가 한 단어가 되고, 문서 글(「Endpoints」, 탭, 「12」)의 어느 단어와도 같지 않다. 그래서 목차 줄마다 앞 단어(「1.6.3」 등) 몇 개만 이어지거나 아무것도 이어지지 않고, 목차 줄의 제목 글은 빈 자리로 남는다. 본문 쪽에서 같은 제목 단어가 문서 전체 찾기로 가면 이 빈 자리를 가져간다. e243904만 넣었을 때 Annex에서 이 꼴이 새로 드러났다(목차 줄 `How to resolve Validation 899N0034......24`가 34쪽을 얻어 청크 b30이 1~2쪽에서 1~34쪽으로 넓어짐). 3eac41b에서도 kmip(목차 청크 4~226쪽), odata part1(4~90쪽), mqtt(10~119쪽)가 같은 꼴이다.

### 2.3 한 글자만 쓴 단어

e243904는 첫 글자를 쓴 단어를 모두 차례 맞추기에서 뺐다. 그 뒤 `govuk__MSF_5623_A_…`의 TH-42 분자가 4,758에서 4,744로 줄었다. 1쪽의 쪽 번호 「1」이 이웃 찾기로 2쪽 문단 b26 「1st」의 첫 글자를 가져가자, 「1st」가 빠져 84단어 블록이 앞 4단어(「For ships constructed before」)와 뒤로 갈라졌다. 1쪽이 각주(문서 글 끝에 있음)까지 맞춰 커서가 멀리 가 있었으므로, 짧은 앞 조각은 1단계의 거리 조건에 걸려 버려졌다. 모든 글자를 쓴 단어만 빼면 이 블록은 3eac41b처럼 한 덩어리로 맞는다.

## 3. 고친 규칙

| 커밋 | 규칙 | 그것 없이는 실패하는 시험 |
|---|---|---|
| e243904 | `_TextPool.free_words`: 쓴 문서 단어를 빈 문자열로 바꾼 목록을 `take`에서 갱신하고, 차례 맞추기는 `words` 대신 이 목록과 한다. 빈 문자열은 쪽 단어(공백 아닌 글자 하나 이상)와 맞지 않는다 | `test_req_link_009_repeated_passage_links_to_unused_copy_not_earlier_used_copy` |
| acb9c7f | `_PAGE_TOKEN`: 쪽 단어를 점 넷 이상 또는 말줄임표(…) 둘 이상인 리더에서 끊는다. 점 셋(말줄임)은 단어에 남긴다. 문서 글의 단어 나누기는 그대로다. 이 커밋은 리더를 버렸고 1e69f3d가 고쳤다 | `test_req_link_009_contents_line_with_dot_leader_links_title_and_page_number`, 말줄임표 리더는 `..._with_ellipsis_leader_...`, 점 셋은 `test_req_link_009_three_dots_stay_inside_the_word_and_four_dots_split_it`(f471d3c) |
| 1cd00c9 | `_TextPool.take`가 모든 글자를 쓴 단어만 `free_words`에서 뺀다. 쓴 범위가 단어 가운데에서 시작해도 그 단어를 본다 | `test_req_link_009_word_with_one_used_letter_still_holds_its_passage_together`, 단어 가운데 시작은 `test_req_link_009_take_from_middle_of_word_frees_that_word_once_all_letters_are_used`(f471d3c) |
| 1e69f3d | 리더를 버리지 않고 따로 한 쪽 단어로 남긴다. 리더 단어는 차례 맞추기와 이웃 찾기로만 잇고, 반복 글 찾기와 문서 전체 찾기에서는 뺀다 | `test_req_link_009_dots_written_in_document_text_keep_their_glyph_map`(네 꼴), `test_req_link_009_contents_leader_does_not_take_dots_of_distant_form_blank` |

시험은 모두 `tests/acceptance/test_req_eng_041_render_backend.py`에 있고, 쪽 글 잇기 시험은 가짜 LibreOffice 명령이 미리 만든 PDF를 돌려준다. 시험마다 바로 앞 코드나 그 규칙만 되돌린 코드에서 단언이 실패하는 것을 실행해 확인했다.

- 반복 문단 시험: 문서는 [목차 줄 「Endpoints 12」, 1쪽 글 셋(가운데가 반복 문단), 쪽에 그리지 않는 200단어 문단, 반복 문단]이고 2쪽은 반복 문단만 그린다. 3eac41b 코드에서는 목차 줄이 2쪽 anchor를 얻어 `assert (Anchor(page=2, ...),) == ()`로 실패한다. e243904부터는 뒤 사본이 2쪽 anchor와 모든 단어의 글자 대응을 얻는다.
- 리더 시험: 쪽은 `How to resolve Validation 899N0034......24`를 그리고 문서 글은 `How to resolve Validation 899N0034 24`다. e243904 코드에서는 글자 대응이 앞 네 단어뿐이라(`[(0, 3), (4, 6), (7, 14), (15, 25)]`) 실패하고, acb9c7f부터는 여섯 단어가 모두 이어진다.
- 한 글자 시험: MSF의 꼴을 줄였다. 1쪽은 [앞 문단, 「Page 1 of 3」, 뒤쪽 문단]을, 2쪽은 [「1st」가 든 문단, 끝 문단]을 그린다. acb9c7f 코드에서는 「For」·「ships」·「before」의 글자 대응이 빠져 실패한다. 3eac41b와 1cd00c9에서는 통과한다.

리더 기준은 처음에 점 셋으로 잡았다가 점 넷으로 좁혔다. 점 셋은 문장과 예제 코드(taxii의 `...` 등)의 말줄임이므로, 버리면 그 글자의 글자 대응이 빠져 TH-42가 준다. LibreOffice가 그린 목차 리더는 점이 수십 개다.

### 3.1 문서 글에 든 점선(1e69f3d)

acb9c7f는 리더를 버렸다. 그래서 문서 글 자체에 점선이 든 요소의 점이 쪽에 이어지지 않았다. 기입란(「Name of applicant ........................」), 손으로 친 목차 줄(「Introduction ........ 3」), 「....」 말줄임이 그런 요소다. 1라운드 검토가 시험 도우미(`_docx`·`_pdf`·`_fake_soffice`)로 같은 글의 문서와 쪽을 만들어 재현했다. 오피스 112건에는 이런 요소가 1개(49156.xlsx, anchor 없음)뿐이라 bench 값에는 드러나지 않았다.

1e69f3d는 리더에서 단어를 끊되 리더를 버리지 않고 따로 한 쪽 단어로 남긴다. 문서 글에 같은 점선이 있으면 차례 맞추기가 그 단어와 맞춘다. LibreOffice가 탭 자리에 그린 리더처럼 문서 글에 없는 리더는 남은 단어가 된다. 점 여덟 개 이상인 리더는 8글자 이상이라 문서 전체 찾기 대상이 되어, 먼 기입란의 점을 가져갈 수 있다. 그래서 리더 단어는 이웃 찾기까지만 하고 반복 글 찾기와 문서 전체 찾기에서는 뺀다.

검토의 재현 스크립트(`data/bench/tocchunk7/form_probe.py`)로 센, 글자 대응이 있는 글자 수/공백 아닌 글자 수는 다음과 같다(`form-probe-<커밋>.out`).

| 요소 | 3eac41b | 1cd00c9 | 1e69f3d |
|---|---|---|---|
| Name of applicant ........................ | 39/39 | 15/39 | 39/39 |
| Date ........ Signature ........ | 29/29 | 13/29 | 29/29 |
| values a, b, c, ... and so on .... more | 30/30 | 26/30 | 30/30 |
| Introduction ........ 3 | 21/21 | 13/21 | 21/21 |
| Scope and purpose ........ 5 | 24/24 | 16/24 | 24/24 |

- 네 꼴 시험(`test_req_link_009_dots_written_in_document_text_keep_their_glyph_map`의 매개변수 넷)은 3eac41b에서 통과하고 acb9c7f·1cd00c9에서 단언이 실패하며(기입란은 `[(0, 4), (5, 7), (8, 17)]`, 점선 단어가 빠짐) 1e69f3d에서 통과한다.
- 먼 기입란 시험: 1쪽 목차 줄은 `Introduction........3`을 그리고 문서 글은 `Introduction 3`이다. 2쪽은 343단어 문단과 기입란 `Name ........`을 그린다. 1e69f3d에서 리더 찾기 제한만 뺀 사본에서는 1쪽 리더가 문서 전체 찾기로 기입란의 점을 가져가 기입란이 `[1, 2]`쪽 anchor를 얻어 실패한다. acb9c7f·1cd00c9에서는 2쪽 기입란의 점이 버려져 실패하고, 3eac41b에서는 통과한다.
- 1라운드 검토가 되돌려도 시험이 잡지 못한다고 지적한 세부 규칙 셋에 시험을 더했다(f471d3c). 1e69f3d 코드에서 규칙 하나씩만 되돌린 사본으로 확인했다. `take`의 단어 찾기를 `bisect_left`로 바꾸면 `test_req_link_009_take_from_middle_of_word_frees_that_word_once_all_letters_are_used`가, 리더 기준을 점 셋으로 바꾸면 `test_req_link_009_three_dots_stay_inside_the_word_and_four_dots_split_it`가, 말줄임표 리더(`…{2,}`)를 빼면 이 시험과 `test_req_link_009_contents_line_with_ellipsis_leader_links_title_and_page_number`가 단언 실패한다. 세 시험은 1cd00c9 코드에서도 통과한다.

### 3.2 넣지 않은 규칙

문서 전체 찾기가 첫 빈 자리 대신 지난 단어 자리에서 앞뒤로 가장 가까운 빈 자리를 고르는 규칙을 두 번 시험했다.

- 첫 시도(3eac41b 위): taxii의 b65 연결은 없어졌지만, 차례 맞추기가 틀린 채로 가까운 뒤쪽 자리(b575·b576)를 가져가 다음 쪽 글이 다시 밀렸다. taxii 글자 대응이 110,262에서 110,251로 줄고 새 먼 anchor(b721, 58쪽)가 생겼다. 원인이 차례 맞추기(2.1절)에 있다는 것을 이 시도에서 찾았다.
- 두 번째 시도(acb9c7f 위): 오피스 112건에서 글자 대응이 365글자 줄고 먼 anchor가 47건 늘었다(UKGT 353 → 397, stix 10 → 28, Customs 34 → 19). odata part1의 남은 먼 연결도 줄지 않았다.

## 4. 결과

비교는 3eac41b(기준)와 1cd00c9다. 1e69f3d(이 노드의 마지막 코드)는 오피스 112건에서 1cd00c9와 같은 값을 냈다. 캐시 측정으로 센 먼 anchor(3,705), TH-42 분자·분모, 청크 쪽 범위가 111건 모두 같고 바뀐 청크는 0개다(`data/bench/tocchunk7/compare-1cd00c9-1e69f3d.out`, 검사불가는 `tdf173869.ppt` 1건). 상자 판정 값(4.2.1절)과 bench 값(4.4절)도 같다. 그래서 아래 4.1~4.3절의 1cd00c9 값은 1e69f3d의 값이기도 하다.

### 4.1 taxii 목차 청크

| 청크 | 3eac41b | 1cd00c9 |
|---|---|---|
| b53(목차 제목과 5쪽 목차) | 4~53쪽 | 4~5쪽 |
| b98(6쪽 목차) | 6~8쪽 | 6쪽 |

LibreOffice 조판에서 목차는 4쪽 아래(제목)와 5·6쪽에 있다(리더가 든 줄이 5쪽 44개, 6쪽 36개). taxii의 먼 anchor는 5에서 2로 줄었고, 남은 둘은 6절의 「Appendix」다. 근거는 `data/bench/tocchunk7/office-base-3eac41b.jsonl`과 `office-fix-1cd00c9.jsonl`의 taxii 줄(`chunks`, `far`)이다.

### 4.2 먼 anchor(오피스 112건, 1.1절 정의)

| 형식 | 문서 | 3eac41b | 1cd00c9 | anchor 있는 요소(3eac41b → 1cd00c9) |
|---|---:|---:|---:|---|
| docx | 37 | 784 | 641 | 158,707 → 159,595 |
| doc | 12 | 0 | 0 | 30 → 30 |
| pptx | 45 | 0 | 0 | 138 → 138 |
| ppt | 12(검사불가 1) | 0 | 0 | 141 → 141 |
| xlsx, 문서 차례 이웃 | 6 | 2,519 | 3,064 | 25,247 → 29,446 |
| xlsx, 같은 열 위아래 칸 이웃 | 6 | 183 | 142 | 위와 같음 |

- docx 문서별(3eac41b → 1cd00c9): 줄어든 문서는 UKGT 464 → 338, kmip 14 → 11, stix 14 → 10, taxii 5 → 2, odata part2 5 → 2, odata part1 17 → 15, Customs 33 → 31, Annex 4 → 3, mqtt 75 → 74다. 는 문서는 bug65649 53 → 55 하나다. 나머지 다섯 건(Encouraging 66, MSC 9, sarif 20, bug59058 3, financial_close 2)은 같다(`data/bench/tocchunk7/far-by-doc-1cd00c9.out`).
- 문서 차례 이웃 정의로 112건 전체를 더하면 3,303에서 3,705로 는다. 는 몫은 모두 `StructuredRefs-lots-with-lookups.xlsx`(2,484 → 3,029)다. 이 문서는 anchor 있는 칸이 16,437에서 20,636으로 늘었다. 같은 열에서 행 번호가 커질 때 쪽이 줄어드는 칸은 778에서 582로, 여러 쪽에 걸친 칸은 368에서 344로, 같은 열 기준 먼 칸은 165에서 124로 줄었다(`xlsx-order.out`, `xlsx-order-1cd00c9.out`). 1라운드 검토가 anchor 상자 안의 PDF 단어로 anchor 쪽마다 맞고 틀림을 따로 판정했다(4.2.1절). 이 문서에서 틀린 anchor 때문에 넓어진 청크는 5개에서 1개로 줄고, 맞는 anchor 쪽은 16,646개에서 20,734개로 늘었으며, 새로 이은 칸 8,783개 가운데 8,740개는 맞는 쪽을, 43개는 틀린 쪽을 가리켰다. 그러나 틀린 anchor 쪽도 306개에서 336개로 늘었고, 3eac41b에서 맞는 쪽을 가리키던 칸 4,507개가 anchor를 잃었다. 그래서 문서 차례 정의로 센 증가는 대부분 새로 이은 칸이 행 우선 차례의 이웃과 다른 열 묶음 쪽에 놓인 탓이지만, 틀린 연결이 조금 늘고 맞던 연결 일부가 빠진 몫도 섞여 있다. `Tables.xlsx`는 거꾸로 가는 칸이 9에서 13으로, 여러 쪽 칸이 16에서 19로 조금 늘었다.

#### 4.2.1 상자 판정

1.1절의 먼 anchor는 이웃 요소의 쪽과 비교한 값이라, 이웃이 틀렸거나 xlsx처럼 차례와 쪽이 따로 노는 문서에서는 맞는 연결도 먼 anchor로 센다. 1라운드 검토는 이 기준과 상관없이 보려고, 요소의 anchor 쪽마다 그 쪽의 anchor 상자 안에 든 PDF 단어를 모아 요소 글과 맞는지로 맞고 틀림을 판정했다. 청크의 쪽 범위가 맞는 anchor 쪽만으로 잡은 범위보다 넓으면 「틀린 anchor 때문에 넓어진 청크」로 셌다. 스크립트는 `data/bench/tocchunk7/review1/bin/measure_boxes.py`(요소 anchor·상자와 청크 쪽 범위를 적음)와 `box_all.py`(판정)다.

| 오피스 112건(검사불가 1) | 3eac41b | 1cd00c9 | 1e69f3d |
|---|---:|---:|---:|
| 맞는 anchor 쪽 | 188,795 | 194,184 | 194,184 |
| 틀린 anchor 쪽 | 2,260 | 1,693 | 1,693 |
| 틀린 anchor 때문에 넓어진 청크 | 271 | 235 | 235 |

- 3eac41b → 1cd00c9는 검토의 측정이다(`review1/box-all.out`). 1cd00c9 → 1e69f3d는 이 worktree의 PDF 캐시로 두 커밋을 다시 측정했다(`box-1cd00c9-1e69f3d.out`, `mball2-1cd00c9`, `mball2-1e69f3d`). 다시 측정한 1cd00c9 값이 검토 값과 같다.
- 3eac41b → 1cd00c9에서 나빠진 문서는 bug65649(틀린 쪽 70 → 83, 넓어진 청크 21 → 22), Annex(넓어진 청크 5 → 6, 틀린 쪽 112 → 115), Customs(틀린 쪽 177 → 181), Tables.xlsx(틀린 쪽 10 → 12), StructuredRefs(틀린 쪽 306 → 336, 4.2절)다.

### 4.3 청크 쪽 범위가 바뀐 문서

오피스 112건 가운데 15건(docx 13, xlsx 2)에서 청크 쪽 범위가 바뀌었다. 청크 단위로는 좁아짐 399, 넓어짐 163, 같은 폭으로 옮겨짐 15다(`data/bench/tocchunk7/chunk-changes-3eac41b-1cd00c9.out`). 쪽 범위가 5쪽 넘게 걸친 docx 청크는 611에서 523으로 줄었다(`chunk-span-over4-1cd00c9.out`).

| 문서 | 청크 수 | 좁아짐 / 넓어짐 / 옮겨짐 | 크게 좁아진 예 |
|---|---:|---|---|
| taxii | 165 | 13 / 4 / 0 | b53 4~53 → 4~5 |
| kmip | 599 | 7 / 6 / 0 | b95 4~226 → 4~5 |
| mqtt | 395 | 5 / 3 / 0 | b346 10~119 → 10~11 |
| odata part1 | 322 | 4 / 2 / 0 | b60 4~90 → 4 |
| odata part2 | 167 | 6 / 1 / 0 | b93 4~44 → 4~5 |
| sarif | 632 | 5 / 1 / 0 | b56 4~15 → 4 |
| stix | 709 | 8 / 0 / 0 | b3443 128~198 → 197~198 |
| Customs | 58 | 5 / 0 / 0 | b32/tbl0#4 26~30 → 28~30 |
| Annex | 73 | 2 / 4 / 0 | b59 2~4 → 2~3 |
| UKGT | 4,737 | 302 / 57 / 1 | b5542/tbl0#28 1129~1733 → 1129~1130 |
| bug65649 | 660 | 1 / 9 / 0 | b483 8~126 → 8~125 |
| Non_Preferential | 160 | 0 / 1 / 0 | - |
| Encouraging | 80 | 0 / 1 / 0 | - |
| StructuredRefs.xlsx | 379 | 38 / 70 / 14 | - |
| Tables.xlsx | 53 | 3 / 4 / 0 | - |

넓어짐 163 가운데 4쪽 넘게 넓어진 청크는 93개다. UKGT 20, StructuredRefs 68, kmip b3134(237~238 → 229~238), odata part1 b2308(73 → 51~73), odata part2 b1510(49~50 → 44~50), bug65649 둘(b747/tbl0#12 133~146 → 128~146, #15 147 → 127~147)이다. docx의 이 연결은 문서 전체 찾기가 목차 대신 다른 먼 빈 자리를 고른 것이다(6절).

### 4.4 오피스 bench(TH-42 등)

명령: `REA_HWP_CORPUS=<이 worktree의 data 폴더> uv run docengine bench --corpus o-office --engine docengine --jobs 3 --out data/bench/office-tocchunk7-1cd00c9`(22:56~23:16, 시작 부하 5.5). 이 실행에서는 UKGT(1,867쪽)가 시간 상한에 걸리지 않고 그려져(245.5초) 단독 채점 없이 보고서를 그대로 썼다.

| 척도 | together6(eee4365) | 이 노드(1cd00c9) |
|---|---|---|
| 문서 통과 | 85/112 | 85/112 |
| TH-05 docx 무결 / 쪽 수 일치 | 24/37 / 29/37 | 같음 |
| TH-10 글자 재현 | 5,399,281/5,486,854 | 5,399,285/5,486,854 |
| TH-11 글줄 재현 | 1,525,010/6,159,627 | 1,525,012/6,159,627 |
| TH-12 pptx 글자 원점 | 131/1,391 | 133/1,391 |
| TH-13·14·15·44, 잉크 값(`ink`) | 96.9533, 0.0138, 49/49, 618/929 | 같음 |
| TH-42 | 5,359,665/5,405,542(99.152%) | **5,399,719/5,419,989(99.626%)** |

- 112건의 문서별 채점 값(처리 시간과 결과 파일 이름 제외)이 together6과 다른 문서는 18건이다(`data/bench/tocchunk7/office-1cd00c9-vs-together6.out`). 16건은 쪽 글 잇기가 바뀐 docx이고, 이 가운데 15건은 `glyph_map`(TH-42 분자·분모)만 다르다. TH-42 분자가 준 문서는 Encouraging(50,850 → 50,801) 하나다. 이 문서는 그림 속 글이 많아 3eac41b에서도 한 문단의 anchor가 여러 쪽에 흩어져 있고(먼 anchor 66), 요소 17개의 이음이 쪽 사이에서 조금씩 옮겨 다녀 합이 −49가 되었다.
- Customs는 `glyph_map`과 함께 겹침 수(`details.overlap` 1,752 → 1,793)가 바뀌었다. 겹침은 줄이 다른 글자 상자끼리 센다. 조각을 요소 경계에서 나누는 곳이 달라져 줄 구분이 바뀐 것이다. 문서 판정과 조건(`conditions`)은 그대로다.
- 나머지 둘은 together6이 흔들리는 문서로 표시한 `numfmt.pptx`(현재 날짜 필드, 글자 원점 19 → 21, 글 순서 48 → 51)와 `customIndexedColors.xlsx`(글 순서 14 → 15)다. TH-10·11·12의 차이는 이 두 문서에서 왔다.
- acb9c7f로도 같은 bench를 돌렸다(`data/bench/office-tocchunk7-acb9c7f`, UKGT만 단독 채점해 다시 만든 `report-solo.json`). TH-42는 5,399,341/5,419,984였다.
- 1e69f3d로 같은 bench를 다시 돌렸다(`data/bench/office-tocchunk7-1e69f3d`, 01:41~01:59, 시작 부하 0.17, UKGT 그리기 208.3초로 단독 채점 없음). 문서 통과 85/112와 TH-42 5,399,719/5,419,989(99.626%)가 1cd00c9와 같다. 문서별 채점 값이 1cd00c9와 다른 문서는 흔들리는 `numfmt.pptx`와 `customIndexedColors.xlsx` 두 건뿐이다(`data/bench/tocchunk7/office-1cd00c9-vs-1e69f3d.out`). TH-10(5,399,285 → 5,399,286), TH-11(1,525,012 → 1,525,009), TH-12 pptx 글자 원점(133 → 130)의 차이는 이 두 문서에서 왔다. TH-05·13·14·15·44와 잉크 값은 같다.

### 4.5 H1 548건(hwp5·hwpx)

명령: `REA_HWP_CORPUS=<말뭉치> uv run docengine bench --corpus h1 --engine docengine --jobs 1 --baseline <rea-hwp 0.2.13 H1 보고서 report.json> --out data/bench/h1-tocchunk7-acb9c7f`(22:29~22:55, 시작 부하 7.4). 측정 소스는 acb9c7f다.

문서 통과 536/548(실패 12, 검사불가 0)이다. 문서 548건의 채점 값, 결과 파일 548개(그리기 시간과 엔진 표시 제외), 임계값 판정 전체(`thresholds`), 잉크 값이 together6과 모두 같다(`data/bench/tocchunk7/h1-compare.out`, together6의 비교 스크립트 사본 `compare_bench.py`). big_file은 이 실행 안에서 그리기 91.7초였다.

쪽 글 잇기(`with_rendered_pages`, 그 안의 `_Linker`)를 부르는 곳은 docx·pptx·xlsx·odf 엔진뿐이다. `docengine/engines/__init__.py`가 `docengine.engines.render`를 import하므로 hwp를 읽을 때도 이 모듈은 적재되지만, hwp·hwpx·pdf 엔진은 `with_rendered_pages`를 부르지 않는다. 1라운드 검토가 이것을 실행으로 확인했다. 실행 중 덮어쓰기(`sitecustomize.py`)로 `_Linker.__init__`가 예외를 내게 막고 1cd00c9로 548건을 읽었더니, 546건을 읽었고(2건은 암호 문서) `_Linker`를 만든 문서는 0건이었다. 같은 덮어쓰기로 docx를 읽으면 막힌 `_Linker`가 불려 예외가 났다(검토 보고의 양성 대조). 548건 결과는 `data/bench/tocchunk7/review1/h1-linker.out`, 스크립트는 `review1/bin/h1_linker.py`와 `review1/mut/sitecustomize.py`다.

1e69f3d로 H1을 다시 측정했다(`data/bench/h1-tocchunk7-1e69f3d`, 02:01~02:23, 시작 부하 1.03, 전체 pytest와 함께 돎). 문서 통과 536/548이고, 문서 548건의 채점 값과 결과 파일, 잉크 값이 acb9c7f 측정과 모두 같다(`data/bench/tocchunk7/h1-acb9c7f-vs-1e69f3d.out`). 임계값 판정에서는 TH-18(뷰어 묶음 gzip 크기)만 「측정 안 됨」으로 달랐다. 이번 archive 사본에 `viewer/dist`를 넣지 않았기 때문이다. 같은 `measure_viewer_bundle`을 이 worktree의 뷰어 빌드로 따로 돌린 값은 [1,135, 5,955]바이트로 together6과 같다(`th18-1e69f3d.out`, 1cd00c9와 1e69f3d 사이에 `viewer` 변경 없음). 오피스 bench(4.4절)의 TH-18도 같은 이유로 「측정 안 됨」이다. big_file은 그리기 80.5초였다.

### 4.6 ODL 200건(PDF)

명령: `ODL_CODE=<측정 사본> DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> uv run python data/bench/tocchunk7/odl_run.py run --out data/bench/odl-tocchunk7-1cd00c9`(변환 66.0초). `odl_run.py`는 together6이 쓴 사본에서 자료 경로 한 줄만 바꿨고, 평가기 가상환경은 together6 worktree의 것을 썼다. 실행 기록의 `DOCENGINE` 줄이 측정 사본의 `docengine`을 가리킨다.

| 척도 | together6 | 이 노드 |
|---|---|---|
| 종합 | 0.904385 | 0.904385 |
| 표 TEDS / TEDS-S | 0.821198 / 0.830575 | 같음 |
| NID | 0.946488 | 같음 |
| 제목 MHS | 0.810500 | 같음 |
| 제목 F1(찾음 / 맞음 / 정답) | 0.692683(217 / 142 / 193) | 같음 |

문서 200건, 읽지 못함 0이다. 예측 markdown 200개가 together6과 바이트까지 같고(`diff -rq`), `odl.json`은 변환 시간(`convert_seconds`)만 다르다. acb9c7f로 측정한 결과(`data/bench/odl-tocchunk7-acb9c7f`)도 같다. 1e69f3d로 다시 측정한 결과(`data/bench/odl-tocchunk7-1e69f3d`, 변환 52.4초)도 예측 markdown 200개가 1cd00c9와 바이트까지 같고 종합 점수는 0.904385다.

## 5. 시험

시험은 1e69f3d(기록 문서만 고친 작업 트리)에서 돌렸다. 시험은 `docs/mission`을 읽지 않는다.

| 검사 | 결과 | 명령 |
|---|---|---|
| 전체 pytest(말뭉치·LibreOffice·계약 JSON·KaTeX 있음) | 2,665 통과, 실패 0, 건너뜀 0(31분 22초, 02:01~02:32, H1 bench와 함께 돎) | `REA_HWP_CORPUS=<말뭉치> DOCENGINE_TEST_LO_IMAGE=docengine-lo:26.2.6 DOCENGINE_TEST_LO_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' DOCPARSE_CONTRACT_JSON=<회사에서 받은 3차 추출 JSON, 저장소 밖> DOCENGINE_KATEX=<KaTeX 0.16.47의 katex.min.js> uv run pytest -q -rs -p no:cacheprovider` |
| ruff | `ruff check src tests` 통과, `ruff format --check src tests` 315개 파일 그대로 | `uv run ruff check src tests`, `uv run ruff format --check src tests` |
| mypy | 147개 파일 문제 없음 | `uv run mypy src` |

- 시험 수는 together6의 2,654건에 이 노드의 시험 11건(e243904·acb9c7f·1cd00c9의 3건, f471d3c의 3건, 1e69f3d의 매개변수 시험 4건과 먼 기입란 시험 1건)을 더한 값이다. 1cd00c9에서는 2,657건이 통과했다(35분 36초). 경고 1건(starlette 시험 클라이언트의 `httpx` 사용 예고)은 together6에도 있었다.
- 기존 시험의 단언·기대값·매개변수는 바꾸지 않았다.
- 출력은 `data/bench/tocchunk7/pytest-b-1e69f3d.out`, `lint-1e69f3d.out`(1cd00c9 때는 `pytest-a-1cd00c9.out`, `lint-1cd00c9.out`)에 있다. `pytest-b.sh`를 만들 때 치환을 빠뜨려 이 실행의 시작·끝 시각 한 줄씩이 `pytest-a.start`·`pytest-a.end` 끝에도 덧붙었다. 앞 줄은 1cd00c9 실행 기록 그대로다.
- 말뭉치 없는 전체 pytest와 뷰어 인수 시험은 돌리지 않았다. 이 노드는 뷰어와 말뭉치 건너뛰기 조건을 바꾸지 않았다.

## 6. 남은 것

- 문서 전체 찾기(3단계)는 여전히 첫 빈 자리를 고른다. 그래서 문서 끝의 적합성 목록·개정 이력 표처럼 같은 긴 단어(「(section」, 「Appendix」, 「11.2.6.3)」)가 있는 요소가 본문 쪽을 얻는다. taxii의 남은 둘은 66·67쪽의 「Appendix」가 개정 이력 표 b1080으로 간 것이다. 쪽에 그린 「Appendix A.」의 「Appendix」는 문서 모델 글에 없는 목록 번호 글이라 이어질 곳이 없다. odata part1의 남은 15건 대부분은 문서 끝 적합성 목록(b2667~b2815)이다. 가까운 빈 자리를 고르는 규칙은 값이 나빠져 넣지 않았다(3.2절).
- UKGT의 먼 anchor 338건과 4쪽 넘게 넓어진 청크 20개는 큰 표(`b5542`~`b5948`)에서 같은 품목 글이 되풀이되는 곳이다. 원인을 문서별로 나누지 않았다.
- 먼 anchor 정의가 검토의 정의와 같은지 확인하지 못했다(1.1절).
- Encouraging의 TH-42 분자 감소(−49)는 요소별 차이만 보았고, 쪽마다 어느 단계에서 이음이 옮겨 갔는지는 추적하지 않았다.
- README 「지금 수준」은 고치지 않았다.

## 7. 측정 자료

모두 이 worktree의 `data/bench` 아래에 있고 저장소에는 넣지 않았다.

| 파일 | 내용 |
|---|---|
| `tocchunk7/anchors.py`, `office-base-3eac41b.jsonl`, `office-fix-1cd00c9.jsonl` | 1.1절 측정 스크립트와 112건 결과 |
| `tocchunk7/compare.py`, `compare-3eac41b-1cd00c9.out`, `far-by-doc-1cd00c9.out` | 문서별 먼 anchor·TH-42·청크 범위 비교 |
| `tocchunk7/chunk_changes.py`, `chunk-changes-3eac41b-1cd00c9.out`, `chunk-span-over4-1cd00c9.out` | 4.3절 |
| `tocchunk7/xlsx_order.py`, `xlsx-order.out`, `xlsx-order-1cd00c9.out` | xlsx 같은 열 기준 측정 |
| `tocchunk7/trace.py`, `trace_blocks.py`, `trace_global.py`, `find_text.py`, `coverage_dump.py`, `show_test_case.py` | 2절 추적 |
| `tocchunk7/office-fix-e243904.jsonl`, `office-fix-acb9c7f.jsonl`, `office-fix3-wt.jsonl`, `compare-fix2-fix3.out`, `compare-acb9c7f-fix4.out` | 중간 커밋 측정과 넣지 않은 규칙의 측정 |
| `office-tocchunk7-1cd00c9`, `tocchunk7/office-1cd00c9-vs-together6.out` | 4.4절 |
| `office-tocchunk7-acb9c7f/report-solo.json`, `ukgt-solo-acb9c7f`, `tocchunk7/rebuild.py` | acb9c7f bench와 UKGT 단독 채점 |
| `h1-tocchunk7-acb9c7f`, `tocchunk7/h1-compare.out`, `odl-tocchunk7-1cd00c9`, `odl-tocchunk7-acb9c7f` | 4.5·4.6절 |
| `tocchunk7/form_probe.py`, `form-probe-3eac41b.out`, `form-probe-1cd00c9.out`, `form-probe-1e69f3d.out` | 3.1절 재현(스크립트는 검토의 사본) |
| `tocchunk7/office-fix-1e69f3d.jsonl`, `office-fix-1e69f3d-docppt.jsonl`, `office-fix-1e69f3d-merged.jsonl`, `compare-1cd00c9-1e69f3d.out` | 1e69f3d 캐시 측정. 첫 실행은 변환 명령 환경 변수가 없어 doc·ppt 24건이 빠졌고, 그 문서들을 다시 잰 줄로 바꾼 것이 `merged`다 |
| `tocchunk7/review1/`(`bin/`, `mut/`, `box-all.out`, `h1-linker.out`), `mball2-1cd00c9`, `mball2-1e69f3d`, `box-1cd00c9-1e69f3d.out` | 4.2.1절 상자 판정과 4.5절 H1 확인(1라운드 검토의 스크립트와 결과 사본) |
| `office-tocchunk7-1e69f3d`, `tocchunk7/office-1cd00c9-vs-1e69f3d.out`, `h1-tocchunk7-1e69f3d`, `tocchunk7/h1-acb9c7f-vs-1e69f3d.out`, `tocchunk7/th18-1e69f3d.out`, `odl-tocchunk7-1e69f3d` | 4.4~4.6절의 1e69f3d 측정 |
| `pytest-b.sh`, `tocchunk7/pytest-b-1e69f3d.out`, `lint-1e69f3d.out` | 5절 |
