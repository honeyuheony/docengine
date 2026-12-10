# mission-5 pptxview14 노드: pptx 쪽 보기와 PowerPoint 정답의 차이 줄이기

pptx 쪽 보기는 LibreOffice로 pptx를 PDF로 조판한 뒤, 그 PDF를 docengine PDF 엔진으로 읽어 쪽 모델(쪽마다 글자·그림·선의 위치)을 만든다. ppt는 LibreOffice로 pptx로 바꾼 뒤 같은 길을 간다. 출발 커밋 f606b80에서 PowerPoint 정답 PDF가 있는 pptx 45건 가운데 무결 문서는 39건이었다. 무결 문서는 그리기 성공, 쪽 수 일치, 글자 재현율 0.95 이상, 쪽 밖 넘침·그림 누락·정답에 없는 겹침 0을 모두 채운 문서다. 정답 글자 가운데 출력 글자 원점이 1pt 안에 든 글자(TH-12 pptx 글자 원점)는 115/1,391자였다.

이 노드는 무결이 아닌 6건을 문서마다 원인으로 나누고(2절), 그와 따로 글자 원점을 계통적으로 끌어내리던 원인 하나를 찾아 고쳤다(3절). 고친 것은 넷이다(4절).

1. LibreOffice는 pptx 글 상자의 첫 줄 위를 글자 크기로 잡고, PowerPoint는 줄 높이 1.2×크기를 글꼴의 위·아래 비율로 나눠 잡는다. 그래서 Calibri 18pt 글은 1.15pt 아래에 그려졌다. LibreOffice에 넘기는 사본에서 글 상자 위·아래 여백을 그 차이만큼 옮겼다(fd86ef6).
2. 정답 PDF의 그라데이션(shading) 채우기를 채점기가 그림으로 세어, 같은 그라데이션을 벡터로 그린 출력을 그림 누락으로 판정했다. 판정을 고쳤다(5dd56d1).
3. 채점기가 출력 글자의 기호 글꼴 사설 영역 글자만 보통 글자로 바꾸고 정답 글자는 그대로 두어, Office 정답의 Symbol 글자와 짝짓지 못했다. 정답 글자도 같은 규칙으로 읽게 했다(f573f63).
4. LibreOffice가 Calibri Light를 너비가 22% 넓은 DejaVu Sans·Noto Sans로 그렸다. 너비가 가장 가까운 Carlito로 그리게 했다(bbbde64, 지휘자 승인 letter-339).

결과는 pptx 무결 39 → 41건, pptx 글자 원점 115 → 567/1,391자, ppt 글자 원점 563 → 1,700/2,274자, docx 글자 원점 1,541,197 → 1,554,828/5,883,706자다(5.1절). 무결이 늘어난 두 문서(tdf105739, tdf169088)는 모두 판정 변경 몫이고, 엔진 변경으로 판정이 바뀐 문서는 없다(5.2절). H1·parse-gold·ODL 점수판은 판정 변경으로 글자 원점이 오른 H1 두 문서를 빼고 f606b80과 같다(6절).

## 1. 측정 환경과 방법

| 항목 | 값 |
|---|---|
| 기계 | 개발 기계(CPU 12개, 메모리 27GB). 다른 작업자 셋과 같이 쓴다. 측정 시작 때 1분 부하는 4.8~12.9였다 |
| 환경 | `uv sync --all-extras --python 3.12 --locked`, `viewer`는 `npm ci && npm run build` |
| LibreOffice | Docker 이미지 `docengine-lo:26.2.6`(바꾸지 않았다) |
| 자료 | 주 checkout의 `data` 하위 항목을 이 worktree의 `data/`에 기호 링크로 이었다. 결과는 이 worktree의 실제 폴더 `data/bench`에만 썼다. parse-gold 정답 입력은 together7 worktree의 정답 입력 폴더를 기호 링크로 이었다 |
| 측정 소스 | 측정할 커밋마다 `git archive <커밋> src corpus docs/spec tools tests`를 `data/bench/src-<커밋>`에 풀고 worktree의 `viewer`와 `data`를 기호 링크로 이었다. 그 `src`를 `PYTHONPATH` 맨 앞에 두고 bench를 돌렸다 |
| 임시 폴더 | 모든 시험·측정에 `TMPDIR=<worktree>/data/tmp`를 주었다 |
| chromium | `DOCENGINE_CHROMIUM`을 주지 않았다(단계마다 시작 기록에 그 변수가 0개) |

- 오피스 명령: `REA_HWP_CORPUS=<이 worktree의 data 폴더> uv run docengine bench --corpus o-office --engine docengine --jobs 3 --out data/bench/<출력>`(`data/bench/scripts/office.sh`, `data/bench/queue1.sh`·`queue2.sh`). 단계마다 가용 메모리가 6GB 이상이 될 때까지 기다렸다. 조판 PDF는 docxview13의 측정 전용 `sitecustomize.py`로 `data/bench/lo-pdf-<출력>`에 저장했다.
- 직접 대조: 정답 PDF와 LibreOffice PDF의 글자를 쪽마다 글 차례로 짝짓고(`difflib`) 원점 차이를 셌다(`data/bench/scripts/origin_diff.py`). 45건을 docengine LibreOffice 백엔드로 직접 조판하는 스크립트는 `data/bench/scripts/conv_all.py`이고, 결과는 `data/bench/try/<이름>-all`, 문서별 원점 차이는 `data/bench/try/origin-<이름>.txt`에 있다.
- 실험: pptx 사본의 XML을 고쳐 같은 백엔드로 조판했다(`data/bench/scripts/mkpptx.py`, 결과는 `data/bench/try/exp1`·`exp2`).
- 글꼴 계측: 정답 PDF에 든 부분 글꼴의 OS/2 `usWinAscent`·`usWinDescent`(`data/bench/scripts/winmetrics.py`, 결과 `data/bench/try/winmetrics.txt`)와 글자 너비(`hmtx`)를 fontTools 4.69.1로 읽었다. 정답 PDF에서 꺼낸 Microsoft 글꼴은 측정에만 쓰고 저장하지 않았다.

## 2. 무결이 아닌 pptx 6건의 원인

실패 항목은 출발 측정 보고서(`data/bench/office-base-f606b80/report.json`)의 `conditions`와 `details`이다. 쪽 그림은 `data/bench/try/png/<문서>-p1.png`(왼쪽 정답, 오른쪽 LibreOffice)에 있다.

| 문서 | 실패 항목 | 원인 갈래 | 원인과 근거 | 처리 |
|---|---|---|---|---|
| numfmt | 재현율 0.684 | 필드 글 | 아홉 쪽마다 날짜·시각 필드(`a:fld type="datetime…"`) 하나뿐이다. PowerPoint와 LibreOffice 모두 변환 시각으로 값을 채우므로 정답(2026-11-10 01:12)과 값이 같을 수 없다. 표시 형식도 네 쪽이 다르다: `datetime`(정답 11/10/2026, LibreOffice 12/9/26), `datetime1` en-IN(10-11-2026, 09/12/2026), `datetime6`(November 26, December 9, 2026), `datetime5`(10-Nov-26, Dec 9, 2026) | 고치지 않음. 값은 변환 시각을 따르므로 같게 만들 수 없고, 형식만 맞춰도 월·요일 이름이 달라 0.95를 넘지 못한다 |
| tdf105739 | 그림 누락 1(0,0 960×540pt) | 채점 기준 | 정답의 슬라이드 배경은 비트맵이 아니라 축 방향 shading(`PatternType 2`)인데, MuPDF `get_image_info`가 이것을 화소 자료 없는(`size` 0) 960×540 그림으로 알린다. LibreOffice는 같은 그라데이션을 색 띠 다각형으로 그려 쪽 모델에 그림이 없다. 색은 PowerPoint가 선형 광량 공간에서 섞어 가운데가 (187,128,58), LibreOffice는 sRGB 값을 섞어 (125,88,40)이다 | 판정을 고침(5dd56d1), 무결. 색 차이는 고치지 않았다(8절) |
| smartart-composite-infer-right | 그림 누락 2 | 도형·그림 위치 | 빠른 스타일이 3차원(`quickstyle/3d3`, `bevelT`)이라 PowerPoint가 두 도형을 비트맵으로 내보냈다(1,707×935·247×749화소). LibreOffice는 평면 벡터로 그린다. 그리기 부품(`drawing1.xml`)이 빈 도형 트리라 LibreOffice가 SmartArt를 자기 배치로 다시 놓아 글이 139pt 아래에 있다 | 고치지 않음 |
| tdf145528_SmartArt_Matrix | 그림 누락 4 | 도형·그림 위치 | 그리기 부품의 네 도형에 `sp3d`·`bevelT`·`scene3d`가 있어 PowerPoint가 비트맵(790×475화소 넷)으로 내보냈다. LibreOffice는 평면 벡터로 그린다 | 고치지 않음 |
| tdf149785 | 그림 누락 1(228,96 46×11pt) | 글꼴 대체 | 정답은 표 칸 글을 글 효과 비트맵(2×2화소, 소프트 마스크)과 함께 그렸고, 출력 글자가 든 64개는 「글 비트맵」으로 빠진다. 남은 하나는 머리 칸 「Kaspersky Small Office Security 4」의 첫 줄 자리다. LibreOffice는 Franklin Gothic Medium을 Noto Sans로 바꿔 정답의 네 줄을 세 줄로 나누고, 가운데 맞춤이라 첫 줄이 반 줄 넘게 아래(기준선 110.47pt)에 있어 그 비트맵 안에 출력 글자가 없다 | 고치지 않음. LibreOffice 이미지에 너비 비율이 1% 안인 산세리프 글꼴이 없다(Carlito Bold 0.977, Liberation Sans 1.046, 정답 부분 글꼴 36자) |
| tdf169088 | 겹침 1('1'·'=') | 채점 기준(기호 글자) | MathType 수식 OLE의 WMF 미리보기 그림이다. 글자 원점은 정답과 0.1pt 안에서 같고, LibreOffice가 Symbol을 OpenSymbol로 바꿔 「=」(U+F03D) 상자가 6.55pt에서 9.49pt로 넓다. 정답에서도 두 상자는 0.65pt 맞닿는다. 채점기는 정답 위치로 옮겨도 겹치는 쌍은 세지 않는데, 출력 「=」는 `symbol_text`로 바꾼 글자이고 정답은 U+F03D 그대로라 짝을 찾지 못해 겹침으로 셌다(`overlap_unpaired` 1) | 판정을 고침(f573f63), 무결 |

원인 갈래별 문서 수(고칠 방법을 찾은 순서):

| 원인 갈래 | 문서 | 처리 |
|---|---|---|
| 채점 기준(정답 shading을 그림으로 셈) | 1(tdf105739) | 고침, 판정 변경 |
| 채점 기준(정답 기호 글자를 짝짓지 못함) | 1(tdf169088) | 고침, 판정 변경 |
| 도형·그림 위치(PowerPoint가 3차원 효과 도형을 비트맵으로 내보냄) | 2(SmartArt 둘) | 고치지 않음 |
| 글꼴 대체(표 글꼴 줄 나눔) | 1(tdf149785) | 고치지 않음 |
| 필드 글(날짜·시각) | 1(numfmt) | 고치지 않음 |

과제가 든 다른 원인 갈래(글상자 자동 맞춤·줄 간격, 표, 마스터·레이아웃 상속)에 해당하는 실패 문서는 없었다. 줄 간격과 상속은 무결 판정이 아니라 TH-12 글자 원점에서 드러났다(3절).

## 3. TH-12 pptx 글자 원점: 첫 줄 기준선

출발 측정에서 pptx 45건의 정답 글자 1,391자 가운데 원점이 1pt 안에 든 글자는 115자뿐이었다. 직접 대조(`data/bench/try/origin-base.txt`)에서 가로 위치가 1pt 안인 글자가 많은 문서(tdf104786 30/30, tdf113198 19/19, bnc910045 36/37, tdf125551 84/87)도 세로 위치는 모두 1pt 넘게 어긋났다. LibreOffice 글이 일정하게 아래에 있었다.

| 문서 | 글꼴·크기·줄 간격 | 세로 차이(LibreOffice − 정답) |
|---|---|---|
| tdf104786, tdf113198 | Calibri 18pt, 100% | +1.15, +1.13pt |
| bnc910045(표 칸) | Calibri 굵게 18pt, 100% | +1.17pt |
| tdf149314 | Calibri 28pt, 90% | +1.34pt |
| tdf158512 | Calibri 24pt·28pt, 90% | +1.13·+1.37pt |
| bnc584721_1_2 | Calibri 44pt, 100% | +2.75pt |
| tdf131554 | Arial 22pt·34pt, 100% | +0.56·+0.83pt |
| shape-text-glow-effect | Courier New 18pt, 100% | +2.09pt |

줄과 줄 사이 거리는 정답과 같았다(tdf158512 24pt 줄: 정답 25.94pt, LibreOffice 25.91pt). 첫 줄 위치만 다르다.

- LibreOffice: 실험(`data/bench/try/exp1`, 위 여백 0인 글 상자)에서 첫 기준선은 상자 위에서 글자 크기만큼 아래였다(10pt → 9.98, 44pt → 43.97pt). 가운데 맞춤에서는 기준선이 가운데에서 0.4×크기 아래였으므로 줄 높이는 1.2×크기다. 줄 간격 90%·80%에서 첫 기준선은 0.864·0.768×크기(20pt: 17.30·15.38pt)였다. 다섯 글꼴(Calibri, Arial, Courier New, Times New Roman, Courier)이 모두 같은 값이었다. editeng의 고정 칸 높이 규칙(위 = 글자 크기, 줄 높이 = 1.2×크기, 100% 미만은 위를 줄 높이×비율×0.8로 줄임)과 맞는다. 표 칸 글도 같았다(`data/bench/try/exp2`).
- PowerPoint: 줄 높이는 1.2×크기×줄 간격이고, 첫 줄 위는 1.2×크기×(usWinAscent/(usWinAscent+usWinDescent) + 줄 간격 − 1)이다. Calibri(1950/550)는 100%에서 0.936×크기이고, LibreOffice와의 차이는 0.064×크기다(18pt 1.15pt, 44pt 2.82pt). 90%에서 차이는 0.048×크기다(28pt 1.34pt). Arial(1854/434)은 0.028×크기(34pt 0.94pt), Courier New(1705/615)는 0.118×크기(18pt 2.12pt)다. 위 표의 실측과 0.15pt 안에서 맞는다(Calibri 12pt만 0.77 대 0.63pt).
- Calibri와 Carlito의 세로 계측값(hhea·OS/2)은 같다(`data/bench/scripts/fontmetrics.py`). 차이는 글꼴이 아니라 배치 규칙에서 온다.

줄 간격 100% 초과는 정답이 tdf134862 한 문서뿐이고 그 문서는 자동 맞춤으로 글을 줄였다. 그래서 PowerPoint 동작을 확인하지 못해 고치지 않았다. 굴림 15pt(tdf148665)는 이 모형과 0.4pt 달라 동아시아·복합 문자 글은 고치지 않았다.

## 4. 고친 것

### 4.1 pptx 첫 줄 기준선(fd86ef6)

`src/docengine/engines/render/pptx_text.py`가 LibreOffice에 넘기기 직전의 pptx 사본에서 글 상자 위·아래 여백을 같은 거리만큼 옮긴다(`LibreOfficeBackend.render`). 문서 모델은 원본으로 읽는다. 원본 바이트에서 `a:bodyPr`의 `tIns`·`bIns`와 표 칸 `a:tcPr`의 `marT`·`marB`만 바꾸고(파이썬 expat이 알려 준 바이트 위치) 나머지 표기는 그대로 둔다. 위·아래를 같은 거리만큼 옮기므로 글 영역 높이와 줄 나눔은 그대로이고, 위·가운데·아래 맞춤 모두 글이 같은 거리만큼 올라간다. 위 여백이 음수가 되어도 LibreOffice는 그대로 따른다(`data/bench/try/exp2`, −4pt에서 4pt 위).

- 옮길 거리: LibreOffice 첫 줄 위 − PowerPoint 첫 줄 위(3절 식). 대상은 슬라이드의 글 상자·자리 표시자, 표 칸, 슬라이드가 가리키는 SmartArt 그리기 부품(`diagramDrawing` 관계)의 도형이다.
- 상속: 자리 표시자는 마스터 `txStyles`(제목·본문·기타) → 마스터 자리 표시자 → 레이아웃 자리 표시자(같은 `idx` 먼저, 없으면 같은 종류) → 도형 `lstStyle` → 문단 속성 차례로 줄 간격·글자 크기·글꼴을 정한다. 본문 속성(여백·세로 쓰기·자동 맞춤)은 슬라이드 → 레이아웃 → 마스터 차례다. 자리 표시자가 아닌 글은 `presentation.xml`의 `defaultTextStyle`을 쓴다. 테마 글꼴(`+mn-lt`·`+mj-lt`)은 마스터의 테마로 푼다.
- 고치지 않는 글: 세로 쓰기, 글을 줄인 자동 맞춤(`fontScale`·`lnSpcReduction`), 고정 줄 간격(`spcPts`), 줄 간격 90% 미만·100% 초과, 위·아래 비율을 재지 않은 글꼴, 첫 문단 글자 크기·글꼴이 섞인 글, 동아시아·복합 문자가 든 글, 빈 글.
- 글꼴 비율 표는 오피스 정답 PDF에 든 부분 글꼴에서 잰 13가지다(Arial, Bookman Old Style, Calibri, Calibri Light, Cambria, Candara Light, Consolas, Courier New, Franklin Gothic Medium, Segoe UI Light, Tahoma, Times New Roman, Trebuchet MS).

### 4.2 정답 shading 판정(5dd56d1)

`src/docengine/bench/reference.py`가 정답 쪽의 `get_image_info` 항목 가운데 `size`가 0인 것을 `shading_images`로 따로 두고, `metrics._missing_images`가 그림 누락에서 뺀다. 채우기 자체의 차이는 잉크 F1(TH-14)이 본다. tiling pattern 무늬를 빼는 기존 판정과 같은 갈래다. 오피스 정답 112건에서 `size` 0 항목 38개는 모두 shading 자원이 있는 쪽에 있었고(WordWithAttachments 23, tdf125551 10, tdf152606 3, n862510_4 1, tdf105739 1), H1 정답 548건에는 없었다(`data/bench/scripts/shading_scan.py`, `data/bench/try/shading-h1.txt`).

### 4.3 정답 기호 글자 읽기(f573f63)

출력 쪽 글자는 `canonical_result.symbol_text`로 기호 글꼴 사설 영역(U+F020~F0FF)을 cp1252 글자로, 평면 15 사설 영역을 U+F000으로 바꾼다. 한글 정답 PDF는 이미 그런 글자를 내지만 Office 정답 PDF는 사설 영역 글자를 그대로 낸다. 정답 글자(쪽 글자와 가장자리 글자)도 같은 함수로 읽게 했다. 짝짓기·재현율·글 순서·쪽 나눔이 이 글자를 보게 된다.

### 4.4 Calibri Light 대체 글꼴(bbbde64)

대체표(`src/docengine/fonts/substitution.json`)의 `reference_pc`에 `near_width`를 더했다. 정답 PC에 있는 글꼴이지만 `metric_compatible`과 폭이 같지는 않고, LibreOffice 이미지에 있는 공개 글꼴 가운데 폭이 가장 가까운 경우다. 바꾸기 표에는 `same_width`와 똑같이 넣고, docx `altName`은 쓰지 않는다. 정의는 `docs/specs/office-truth-scoring/failures.md`의 `reference_pc` 표에 있다.

- 근거: 정답 PDF 세 문서(govuk Annex_Examples docx, lo-core tdf107111 docx, tdf115394 pptx)의 Calibri Light 179자 너비를 대체 후보와 비교했다. 너비 비율 중앙값은 Carlito 1.011(2% 안 74%), 바꾸기 전 LibreOffice가 쓰던 DejaVu Sans 1.222다. Carlito는 LibreOffice 이미지의 `/usr/share/fonts/truetype/crosextra`에 있고, 바꾼 뒤 조판 PDF의 글꼴 목록에 Carlito가 나온다(tdf115394, Annex).
- 기존 시험 `test_req_font_001_fonts_office_does_not_draw_at_same_width_are_left_to_libreoffice`의 목록에서 Calibri Light만 뺐다(지휘자 승인 letter-339). 다른 항목과 단언은 그대로다.
- 커밋 메시지의 「글꼴 시험 21건 통과」는 20건이 맞다. 이력을 고쳐 쓰지 않으므로 여기서 바로잡는다.

### 4.5 시험

| 시험 | 확인하는 것 | 고치기 전 결과 |
|---|---|---|
| `tests/unit/engines/test_pptx_text.py` 18건 | Calibri 18pt 글 상자 여백 31090/60350 EMU, 자리 표시자의 마스터 줄 간격·크기·테마 글꼴, 제목의 주 글꼴(Arial), 레이아웃이 마스터보다 먼저인 여백 상속, 표 칸 `marT`·`marB`, SmartArt 그리기 부품, 고치지 않는 글 여덟 가지, 고친 태그 밖 바이트·다른 부품 그대로, 읽지 못하는 입력 그대로 | 새 모듈이라 고치기 전 실패는 import 실패다. 대신 핵심 분기 일곱 곳(PowerPoint 줄 간격 항, 여백 상속 순서, 표 칸 분기, 그리기 부품, 100% 초과 허용, 섞인 크기 허용, 라틴 밖 글 허용)을 하나씩 깨면 각각 1건이 단언으로 실패했다 |
| `test_req_eng_041_libreoffice_receives_pptx_with_powerpoint_first_line` | 가짜 LibreOffice가 받은 pptx의 `bodyPr`이 `tIns="31090" bIns="60350"`이다 | 백엔드 연결을 뺀 코드에서 `assert None`(`re.search`)으로 실패 |
| `test_req_eng_041_libreoffice_places_first_line_like_powerpoint`(실제 LibreOffice) | Calibri 18pt 글 상자 첫 기준선이 120.448±0.1pt다 | `assert 121.52 == 120.448 ± 0.1`로 실패 |
| `test_read_reference_marks_shading_fill_as_shading_not_picture`, `test_integrity_shading_fill_is_not_a_missing_picture` | 축 방향 shading으로 칠한 쪽이 `shading_images`로 읽히고 그림 누락이 아니다 | 새 필드라 고치기 전 실패는 속성 오류였다. 정답 읽기 조건과 채점 분기를 깨면 각각 `assert frozenset() == frozenset({0})`, `assert False is True`로 실패했다 |
| `test_read_reference_reads_symbol_private_use_char_like_engine_output`, `test_integrity_overlap_pairs_symbol_glyph_with_office_reference_private_use_char` | ToUnicode가 U+F03D인 정답 「=」가 「=」로 읽히고, 정답에서도 맞닿은 쌍은 겹침으로 세지 않는다 | `assert ['', '1'] == ['=', '1']`, `assert 1 == 0`으로 실패 |
| `test_req_font_001_calibri_light_gets_nearest_width_carlito`, `..._near_width_and_same_width_fonts_are_replaced_but_missing_fonts_are_not`, `test_req_font_001_libreoffice_draws_calibri_light_with_carlito`(실제 LibreOffice) | 바꾸기 쌍에 Calibri Light → Carlito가 있고, 대체표 값별로 `same_width`·`near_width`는 바꾸며 `missing`은 바꾸지 않고, 실제 조판 PDF에 Carlito가 있다 | `assert None == 'Carlito'`, `assert 'Carlito' in {'NotoSerif-Regular'}`로 실패. 값별 시험은 `near_width`를 빼거나 `missing`을 넣으면 단언으로 실패했다 |

pptx 시험 문서는 `tests/pptx_text_fixture.py`가 만든다(마스터 글 스타일, 레이아웃 자리 표시자, 테마 글꼴, 표, SmartArt 그리기 부품).

## 5. 오피스 정답 112건

| 실행 | 커밋 | 시간(시작 부하) | 출력 |
|---|---|---|---|
| 출발 | f606b80 | 21:53~22:15(4.82) | `data/bench/office-base-f606b80` |
| 수정 1(첫 줄 기준선만) | fd86ef6 | 22:15~22:36(9.83) | `data/bench/office-fix1-fd86ef6` |
| 최종 | bbbde64 | 22:36~22:49 | `data/bench/office-final-bbbde64` |
| UKGT 단독 | bbbde64 | 12-10 00:12~00:29 | `data/bench/ukgt-solo-bbbde64` |

UKGT(1,839쪽)는 출발 실행에서 그리기를 마쳤지만 채점이 900초 상한을 넘어 `unchecked`였고, 최종 실행에서는 LibreOffice가 시간 상한(종료 코드 124)에 걸렸다. 둘 다 부하 때문이다. 출발 쪽은 together13 기록으로 바꿨다. f606b80은 899083e 뒤 문서만 바꾼 커밋이라 docx 엔진과 채점기가 together13과 같다. 최종 쪽은 단독 실행 기록으로 바꿨다. 바꾼 보고서는 docxview13의 `rebuild.py`로 다시 만든 `report-ukgt.json`이다. 최종 UKGT 단독 기록은 together13 기록과 글자 원점(28,798/2,747,861), 쪽 나눔(291/1,867), 판정(실패)이 같다. UKGT에는 Calibri Light가 테마와 글꼴 표에만 있다.

### 5.1 척도

| 척도 | 몫 | 출발(f606b80) | 최종(bbbde64) |
|---|---|---|---|
| 문서 통과 | 전체 | 89/112 | **91/112** |
| TH-06 | pptx 무결 / ppt 무결 | 39/45 / 10/12 | **41/45** / 10/12 |
| TH-05 | docx 무결 / 쪽 수 일치 | 26/37 / 31/37 | 26/37 / 31/37 |
| TH-05 | doc 무결 / 쪽 수 일치 | 11/12 / 12/12 | 같음 |
| TH-07 | xlsx 인쇄 보기 무결 | 3/6 | 3/6 |
| TH-12 | pptx 글자 원점 / 쪽 나눔 | 115/1,391 / 46/61 | **567/1,391** / 46/61 |
| TH-12 | ppt 글자 원점 / 쪽 나눔 | 563/2,274 / 39/42 | **1,700/2,274** / **40/42** |
| TH-12 | docx 글자 원점 / 쪽 나눔 | 1,541,197/5,883,706 / 1,331/3,698 | **1,554,828** / **1,333/3,698** |
| TH-10 | 글자 재현 | 0.9855848 | 0.9856200 |
| TH-11 | 글자 원점 일치 | 0.2511897 | 0.2536607 |
| TH-13 / TH-14 / TH-15 | | 96.95313 / 0.012999 / 1.0 | 96.95369 / 0.012999 / 1.0 |
| TH-16 / TH-17 | | 0.04464 / 0.13043(3/23) | 0.04464 / 0.09524(2/21) |
| TH-42 / TH-44 | | 0.99646893 / 0.67492 | 0.99647059 / 0.68211 |

보고서의 TH-12 값 하나는 형식별 값 가운데 가장 낮은 것이라(출발 pptx 0.0827, 최종 docx 0.2643) 형식별로 나눠 적었다. 척도 값은 `data/bench/office-table.out`, 문서별 차이는 `data/bench/cmp-base-fix1.out`·`cmp-base-final.out`(`data/bench/scripts/office_cmp.py`)에 있다.

### 5.2 판정 변경 몫과 엔진 변경 몫

출발과 최종 결과 파일을 출발 채점기(f606b80)와 최종 채점기(bbbde64)로 다시 채점했다(`data/bench/scripts/rescore.py`, xlsxview13의 재채점 스크립트 사본, `data/bench/rescore-office-{base,final}-by-{f606b80,bbbde64}.jsonl`).

| 결과 \ 채점기 | f606b80 | bbbde64 |
|---|---|---|
| 출발 결과 | pptx 무결 39 | 41(tdf105739, tdf169088) |
| 최종 결과 | 39 | 41(같은 두 문서) |

같은 채점기로 매기면 출발과 최종의 판정이 다른 문서는 0건이다. 무결이 늘어난 두 문서는 모두 판정 변경 몫이다. 다른 형식의 판정은 어느 채점기에서도 바뀌지 않았다.

### 5.3 문서 단위 변화

pptx(무결 판정 둘 밖은 글자 원점):

| 문서 | 출발 | 수정 1 | 최종 | 원인 |
|---|---|---|---|---|
| tdf158512 | 1/185 | 140 | 140 | 첫 줄 기준선 |
| tdf125551(SmartArt) | 0/87 | 84 | 84 | 첫 줄 기준선(그리기 부품) |
| tdf149551_SmartArt_Pyramid | 0/159 | 56 | 56 | 첫 줄 기준선(그리기 부품, Courier New 10pt). 남은 103자는 가로 위치 차이다 |
| bnc910045 | 0/37 | 37 | 37 | 첫 줄 기준선(표 칸) |
| tdf104786 / tdf113198 / tdf149314 / bnc584721_1_2 | 0/30·0/19·0/22·0/5 | 모두 | 모두 | 첫 줄 기준선 |
| tdf115394 | 0/114 | 5 | 29 | 첫 줄 기준선 5, Calibri Light → Carlito 24. 구절 적중 14/20 → 3 → 20/20 |
| tdf100926 | 0/60 | 14 | 14 | 첫 줄 기준선. 남은 46자는 가로 위치 차이다 |
| layout-clrmap-override | 4/109 | 15 | 15 | 첫 줄 기준선. 남은 94자는 글꼴 결정 차이다(8절) |
| tdf169088 | 7/10 | 7 | 10 | 판정 변경(기호 글자 짝짓기), 글자 재현 분모 7 → 8 |
| tdf106638 | 2/41 | 2 | 3 | 판정 변경(Wingdings 글자 짝짓기). 글 순서 39/39 → 40/40, 구절 20/20 → 19/19(검사불가 1) |
| numfmt | 3/90 | 7 | 5 | 흔들리는 문서(날짜·시각 필드). 글 순서 45 → 46 → 43/76, 재현율 0.684 → 0.671 → 0.645 |

- tdf115394의 구절 적중이 수정 1에서 14 → 3으로 내려간 것은, 가로로 39pt 어긋나 있던 구절 상자가 2.13pt 위로 옮겨지며 두 상자의 겹침 비율(IoU)이 0.5 문턱 아래로 내려갔기 때문이다. Calibri Light를 Carlito로 그리자 가로 위치가 맞아 20/20이 되었다.
- 판정이 바뀐 두 문서 밖의 pptx 판정은 같다.

ppt(글자 원점):

| 문서 | 출발 | 최종 | 원인 |
|---|---|---|---|
| tdf168736-2 | 45/1,088 | 1,088 | 첫 줄 기준선 |
| ppt-indentation-bullets | 0/620 | 85 | 첫 줄 기준선. 남은 글자는 들여쓰기 가로 차이다 |
| tdf136911 | 0/6 | 6 | 첫 줄 기준선 |
| tdf49856 | 29/39 | 35 | 첫 줄 기준선 +6(수정 1에서 35). 쪽 나눔 0/1 → 1/1과 글 순서 35/35 → 36/36은 판정 변경(기호 글자) 몫이다 |
| tdf166030 | 12/12 | 10 | 내려감. 첫 줄 「aaa」는 정답과 같은 107.69pt가 되었고, 본문 글자는 정답과의 차이가 0.38에서 0.08pt로 줄었다. 그러나 LibreOffice는 글머리표 「•」를 본문 기준선보다 0.96pt 위에 그려, 출발에서 0.58pt 차이로 1pt 안이던 글머리표 둘이 0.45pt 올라가며 1.04pt가 되었다 |
| hanging-indent | 4/22 | 3 | 내려감. tdf166030과 같은 글머리표 하나다 |

docx·xlsx:

- govuk Annex_Examples(Calibri Light 제목): 글자 원점 23,209 → 36,840/53,791, 쪽 나눔 100 → 102/109, 글 순서 45,311 → 45,507/46,037, 글자 번호 대응표 41,794 → 41,803/41,902, 구절 2 → 3/20. 쪽 수는 109쪽 그대로다. docx 합계 증가(+13,631자)는 모두 이 문서다.
- lo-core tdf107111(Calibri Light)은 채점 값이 같다.
- `customIndexedColors.xlsx`의 글 순서 16 → 15/39는 together11·12·13 기록이 실행마다 흔들린다고 적은 문서다.
- 그 밖의 docx·doc·xlsx 문서는 채점 값이 같고, 기록 키 `shading_images`가 새로 생겼다. 그 값이 0이 아닌 문서는 WordWithAttachments(23, 그림 누락 24 → 1, 판정은 실패 그대로), n862510_4(1, 글 비트맵 1 → 0), tdf125551(10), tdf152606(3), tdf105739(1)다.

척도 증감을 문서로 나누면 이렇다. TH-10 +0.0000352는 Annex의 글자 재현과 판정 변경으로 늘어난 기호 글자, numfmt 흔들림의 합이다. TH-11 +0.0024710은 Annex +13,631자, pptx +452자, ppt +1,137자의 합이다. TH-13 +0.00056은 수정 1에서 생긴 값이다(pptx 첫 줄 기준선). TH-17이 0.130에서 0.095로 내려간 것은 검출이 나빠져서가 아니다. 깨짐 신호를 낸 tdf169088이 판정 변경으로 무결이 되어 참 양성에서 거짓 양성이 되었고, 실패 문서가 23에서 21로 줄었다(참 양성 3 → 2).

## 6. 다른 형식과 호환 계층

### 6.1 H1 548건(hwp5·hwpx)

명령: `REA_HWP_CORPUS=<말뭉치> PYTHONPATH=<bbbde64 사본>/src uv run docengine bench --corpus h1 --engine docengine --jobs 1 --baseline <rea-hwp 0.2.13 H1 보고서> --out data/bench/h1-final-bbbde64`(23:30~23:59). 이 노드는 hwp 엔진을 바꾸지 않았다.

- 결과 파일 548개(그리기 시간과 엔진 표시를 뺌)가 together13(899083e) 결과와 모두 같다(`data/bench/h1-compare.out`: `result_diff 0`, `data/bench/scripts/h1_cmp.py`). 문서 통과는 536/548로 같다.
- 채점 값이 다른 문서는 둘이다. hwpjs distribution 글자 원점 3,897 → 3,898/4,037, rhwp 2017년기준 시장구조조사 295,906 → 295,918/301,617이다. 두 정답 PDF에 사설 영역 글자(U+F0A7 1자, 평면 15 글자 12자)가 있어, 기호 글자 판정 변경으로 짝이 맞게 된 몫이다. 판정은 같다.
- together13 H1 결과를 f606b80 채점기와 f573f63 채점기로 다시 채점한 판정(`data/bench/rescore-h1-*.jsonl`)도 548건 모두 같다.
- big_file(16,384쪽) 그리기는 94.2초였다(together13 79.9초). 이 실행의 1분 부하가 더 높았고, 결과 파일은 같다.

### 6.2 parse-gold(PQ-01~05)

`tools/parse_gold build --root data`(35초)는 읽지 못한 문서 없이 정답을 썼고 `corpus/manifest/parse-gold.csv`는 그대로였다. `tools/fetch_corpus.py --verify --bundle parse-gold --root data`는 일치 369, 불일치 0, 없음 0이었다. 명령: `REA_HWP_CORPUS=<이 worktree의 data> DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> PYTHONPATH=<bbbde64 사본>/src uv run docengine bench --corpus parse-gold --engine docengine --jobs 3 --out data/bench/pq-final2-bbbde64`(12-10 00:01~00:11). 문서 369건의 채점 값(처리 시간 제외)이 together13(`pq-together13-899083e`)과 모두 같다. 첫 실행(`pq-final-bbbde64`)은 정답 폴더를 만들기 전에 돌아 모두 검사불가였으므로 쓰지 않았다.

### 6.3 ODL 200건(PDF)

명령: `ODL_CODE=<bbbde64 사본> DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> uv run python data/bench/scripts/odl_run.py run --out data/bench/odl-final-bbbde64`(together13 측정 스크립트 사본). 종합 0.909546, TEDS 0.821198, NID 0.946549, MHS 0.829622, 제목 F1 0.753117(193/208/151)로 together13과 같다. 실행 기록의 `DOCENGINE` 줄이 사본의 `docengine`을 가리킨다.

### 6.4 호환 계층

호환 계층(`src/docparse`)은 바꾸지 않았다. together13의 호환 측정(회사 표본 13건, H1 545건, 오피스 88건 덤프)은 LibreOffice 명령 없이 돌아 쪽 모델을 만들지 않으므로, 이 노드의 변경(LibreOffice 입력 사본, 바꾸기 표, 채점기)이 닿지 않는다. hwp 엔진 출력은 6.1절대로 같다.

LibreOffice를 준 환경에서는 docx·pptx 호환 출력의 쪽 번호가 쪽 모델에서 온다. 쪽 나눔이 바뀐 Annex와 첫 줄 수정이 큰 pptx·ppt 넷, tdf107111을 출발·최종 사본에서 docxview13의 `compat_two.py`로 덤프해 맞댔다(`data/bench/compat-{f606b80,bbbde64}.jsonl`). 결과는 6.5절에 적는다.

### 6.5 LibreOffice를 준 환경의 호환 출력

| 문서 | 요소 | 쪽 번호가 바뀐 요소(끔) | 청크 수(markdown 1,200자·plain 800자·plain 1,177자) |
|---|---|---|---|
| govuk Annex_Examples | 678 | 9 | 82·96·83 그대로, 청크 내용의 쪽 번호만 다름 |
| lo-core tdf107111, tdf115394, tdf149551, tdf158512, tdf168736-2.ppt | 4·5·3·2·81 | 0 | 끔·켬 요소와 청크 세 가지가 바이트까지 같음 |

Annex는 Calibri Light 제목이 좁아져 글 흐름이 바뀌며 쪽 경계가 움직였다(쪽 나눔 일치 100 → 102/109). 바뀐 요소 9개의 글을 정답 PDF에서 찾으면(`data/bench/scripts/compat_pages.py`, `data/bench/annex-pages-*.json`), 3개는 정답 쪽으로 왔고(85 → 84쪽 「ERROR: Other Current…」, 96 → 95쪽 「To resolve:」, 98 → 101쪽 「Q: Our account codes…」), 3개는 정답 쪽에서 멀어졌으며(정답 84쪽 「How to resolve Validation 900V0161」 83 → 82, 정답 97쪽 「Save your changes.」 97 → 96, 정답 98쪽 「Please follow steps below」 98 → 96), 3개는 같은 글이 여러 쪽에 있거나 정답과의 거리가 같아 가를 수 없었다. 끔과 켬의 요소 글과 순서는 같고 쪽 번호만 다르다. 호환 계층 코드는 바뀌지 않았고, 회사 표본 13건과 H1 545건은 hwp 형식이라 이 변화가 닿지 않는다.

## 7. 시험

시험 환경 변수는 together13과 같다: `REA_HWP_CORPUS=<말뭉치> DOCENGINE_TEST_LO_IMAGE=docengine-lo:26.2.6 DOCENGINE_TEST_LO_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' DOCPARSE_CONTRACT_JSON=<회사에서 받은 3차 추출 JSON, 저장소 밖> DOCENGINE_KATEX=<KaTeX 0.16.47의 katex.min.js> TMPDIR=<worktree>/data/tmp`. 작업 폴더는 7a0398f였고 `git status`에 변경이 없었다(`data/bench/queue4.sh`).

| 검사 | 결과 | 명령 |
|---|---|---|
| 전체 pytest, Python 3.12(말뭉치·LibreOffice·계약 JSON·KaTeX 있음) | 3,214 통과, 실패 0, 건너뜀 0(36분 13초) | `<위 변수> uv run --python 3.12 pytest -q -rs -p no:cacheprovider` |
| 뷰어 인수 시험 | 20 통과, 실패 0 | `REA_HWP_CORPUS=<말뭉치> npm --prefix viewer run test:acceptance` |
| ruff | `ruff check src tests tools` 통과, `ruff format --check src tests tools` 372개 파일 그대로 | `uv run ruff check src tests tools`, `uv run ruff format --check src tests tools` |
| mypy | 154개 파일 문제 없음 | `uv run mypy src` |

- 시험 수는 together13의 3,187건에 이 노드가 더한 27건(4.5절: 단위 18, 백엔드 수용 2, 정답 읽기·채점 4, 글꼴 3)을 더한 수다. 새 건너뛰기 표시는 없고, 실제 LibreOffice 시험 2건은 기존 `needs_real_libreoffice` 표시를 쓴다.
- 경고 1건은 together13과 같은 starlette 시험 클라이언트의 `httpx` 사용 예고다.
- 출력은 `data/bench/pytest-a.out`, `viewer-acceptance.out`, `lint.out`이다.

## 8. 고치지 않은 원인과 다시 열 조건

- 글꼴을 어느 층에서도 정하지 않은 글(layout-clrmap-override): `presentation.xml`에 `defaultTextStyle`이 없고 글자 속성에도 글꼴이 없다. PowerPoint는 테마 부 글꼴(Calibri)로, LibreOffice는 자기 기본 글꼴(Liberation Sans)로 그려 가로 위치가 3.24pt 어긋난다. PowerPoint가 저장한 파일에는 `defaultTextStyle`이 있으므로 손으로 만든 시험 파일에만 있는 경우라 고치지 않았다. 같은 경우가 실제 문서에서 나오면 다시 연다.
- 그라데이션 색(tdf105739): PowerPoint는 선형 광량 공간에서 섞는다(가운데 (187,128,58)). LibreOffice는 sRGB 값을 섞는다((125,88,40)). 사본에 중간 정지점을 넣으면 가깝게 만들 수 있지만, 무결 판정과 글자 척도에 닿지 않아 이번 범위에서 뺐다. 잉크 F1(TH-14) 대상 문서에 그라데이션이 들어오면 다시 연다.
- LibreOffice 글머리표 세로 위치: 글머리표를 본문 기준선보다 0.96pt 위에 그린다(tdf166030, hanging-indent). 글머리표 글꼴·크기별로 정답 근거를 더 모아야 해서 고치지 않았다.
- 날짜 필드 형식(numfmt): LibreOffice의 `datetime`·`datetime1`·`datetime5`·`datetime6` 형식 대응이 PowerPoint와 다르다. 값이 변환 시각을 따라 무결이 될 수 없는 문서라 고치지 않았다.
- 3차원 효과 SmartArt 두 문서와 Franklin Gothic Medium 표(tdf149785): 2절 표대로다. 3차원 효과는 LibreOffice가 drawingML bevel을 그리지 않는 한 그림 누락이 남는다.
- 줄 간격 100% 초과, 동아시아·복합 문자 글: 3절대로 PowerPoint 근거가 없다. 그런 정답이 생기면 다시 연다.
