# mission-9 docxview6 노드: docx 쪽 보기 무결 문서 늘리기

docx 쪽 보기는 LibreOffice로 docx를 PDF로 조판한 뒤, 그 PDF를 docengine PDF 엔진으로 읽어 쪽 모델(쪽마다 글자·그림·선의 위치)을 만든다. 출발 커밋 4c3e531에서 Office 정답 PDF가 있는 docx 37건 가운데 무결 문서는 22건, 쪽 수가 정답과 같은 문서는 27건이었다. 무결 문서는 16.3절의 조건(그리기 성공, 쪽 수 일치, 글자 재현율 0.95 이상, 쪽 밖 넘침·그림 누락·겹침 0)을 모두 채운 문서다. 이 노드는 무결이 아닌 15건의 원인을 나누고, 고칠 수 있는 원인부터 고쳤다.

결과는 docx 무결 22 → 24건, 쪽 수 일치 27 → 29건이다(`data/bench/office-fffece7/report-solo.json`의 `thresholds.TH-05.parts`). 고친 원인은 둘이고, 둘 다 「정답 PC(한국어판 Windows 11, Word 16)가 그린 글꼴과 폭·줄 높이가 같은 글꼴을 LibreOffice에 주지 못했다」는 같은 종류다.

1. 정답 PC에 없는 Humnst777 Lt BT. Word는 이 글꼴을 Sans Serif Collection으로 그렸다. 그 글꼴은 라틴 글자 폭이 Noto Sans와 같고 줄 높이가 2.651em이다. LibreOffice는 Noto Sans(줄 높이 1.519em)로 그렸다. 줄 높이만 바꾼 파생 글꼴 Docengine Tall Sans를 넣어 Annex와 financial_close 두 문서가 무결이 되었다(56c429f).
2. 정답 PC에 있는 고정폭 글꼴 Consolas(모든 글자 폭 0.550em). LibreOffice에는 그 폭의 글꼴이 없어 비례 폭 Noto Sans로 그렸다. Liberation Mono를 가로로 줄인 Docengine Narrow Mono를 넣었다. stix는 328 → 312쪽(정답 313), taxii는 82 → 78쪽(정답 79)이 되어 글자 원점·쪽 나눔 일치가 크게 늘었지만, 쪽 수 일치까지는 가지 못했다(fffece7).

무결이 아닌 나머지 13건(stix·taxii 포함)은 LibreOffice 조판 차이 9건, 채점 자료·기준 문제 2건, LibreOffice의 차트·Fontwork 처리 2건으로 나뉜다. 이 노드의 범위(LibreOffice 소스는 고치지 않음)에서는 고칠 방법을 찾지 못했다. 문서별 이유와 근거는 6절에 있다.

## 1. 측정 환경과 방법

| 항목 | 값 |
|---|---|
| 기계 | 개발 기계(CPU 12개, 메모리 27GB). 다른 작업자 셋과 같이 쓴다. 오피스 측정 중 1분 부하는 4~13이었다 |
| 환경 | `uv sync --all-extras --python 3.12 --locked`, `viewer`는 `npm ci && npm run build` |
| LibreOffice | Docker 이미지 `docengine-lo:26.2.6`(바꾸지 않았다) |
| 자료 | 주 checkout의 `data` 하위 항목을 이 worktree의 `data/`에 기호 링크로 연결했다. 결과는 이 worktree의 실제 폴더 `data/bench`에만 썼다 |

- 측정할 커밋마다 `git archive <커밋> src corpus docs/spec`를 `data/bench/src-<커밋>`에 풀고 `viewer`를 기호 링크로 연결했다. 그 `src`를 `PYTHONPATH` 맨 앞에 두고 bench를 돌렸다. bench는 문서마다 새 프로세스를 띄워 소스를 다시 읽으므로, 작업 폴더를 고치는 동안 작업 폴더로 돌리면 측정이 섞인다. 실제로 첫 출발 측정(`data/bench/office-base-4c3e531`)은 도중에 작업 폴더를 고쳐 섞였으므로 쓰지 않고 다시 쟀다.
- 원인 분석에 쓰려고 조판 백엔드가 만든 PDF를 저장했다. 측정 전용 `sitecustomize.py`(저장소 밖)를 `PYTHONPATH`에 함께 두어 `render_first_working`의 결과 PDF를 `data/bench/lo-pdf-<커밋>`에 썼다. 이 파일은 결과를 저장하기만 하고 값을 바꾸지 않는다.
- 오피스 명령: `REA_HWP_CORPUS=<이 worktree의 data 폴더> uv run docengine bench --corpus o-office --engine docengine --jobs 3 --out data/bench/<출력>`

## 2. 출발 측정(4c3e531)

`data/bench/office-base2-4c3e531`(22:18~22:38, 19분 58초)에서 docx 무결 22/37, 쪽 수 일치 27/37로 together5와 같다. 112건의 문서별 채점 값(처리 시간과 결과 파일 이름 제외)을 together5 보고서와 비교하면 세 문서만 다르다.

| 문서 | 바뀐 값(together5 → 출발 측정) | 판단 |
|---|---|---|
| `numfmt.pptx` | 글 순서 53 → 52, 글자 원점 22 → 21 | together5가 표시한 흔들리는 문서다. 현재 날짜·시각 필드가 있어 변환마다 글이 달라진다 |
| `customIndexedColors.xlsx` | 글 순서 15 → 16 | together5가 표시한 흔들리는 문서다 |
| `56644.xlsx` | 글 순서 1712 → 1711, 재현율 0.97230 → 0.97121 | **날짜에 따라 달라지는 문서로 따로 표시한다.** 머리글에 인쇄 날짜가 들어가 1·2쪽의 「11/27/2026」(together5 측정일)이 「11/28/2026」으로 바뀌었다. 두 결과 파일에서 다른 글자는 이 한 글자뿐이다 |

docx 원점 일치(1,435,802/5,883,706)와 쪽 나눔 일치(1,205/3,717)도 together5와 같다.

## 3. docx 15건의 실패 원인

출발 측정 보고서(`data/bench/office-base2-4c3e531/report.json`)의 `conditions`·`details`와 저장한 LibreOffice PDF, 정답 PDF를 쪽마다 맞대어 나눴다. 「쪽」은 LibreOffice 쪽 수/정답 쪽 수다.

| 문서 | 실패 항목 | 원인 분류 | 근거 요약 | 처리 |
|---|---|---|---|---|
| govuk Annex_Examples | 쪽 78/109 | 조판 차이: 글꼴 대체 | 정답 글자의 대부분(45,400자)이 Sans Serif Collection이다. Humnst777 Lt BT 자리를 정답은 11pt에서 34.15pt 간격으로, LibreOffice는 Noto Sans로 좁게 놓았다 | 고침(56c429f) |
| govuk financial_close_data_form | 쪽 10/12 | 조판 차이: 글꼴 대체 | 표 칸 10pt 글줄 간격이 정답 26.4pt, LibreOffice 13.6pt다. 정답 글꼴은 Sans Serif Collection이다 | 고침(56c429f) |
| oasis stix-v2.1 | 쪽 328/313, 겹침 1 | 조판 차이: 글꼴 대체 + 표 행 높이 | 정답은 Consolas, LibreOffice는 Noto Sans로 코드를 그렸다. 바꾼 뒤 312/313이고 겹침은 0이 되었다. 남은 1쪽은 아래 표 행 높이 유형이다 | 일부 고침(fffece7) |
| oasis taxii-v2.1 | 쪽 82/79 | 조판 차이: 글꼴 대체 + 표 행 높이 | Consolas가 Noto Sans로 그려졌다. 바꾼 뒤 78/79이고, 22쪽부터 표가 든 쪽에서 쪽 끝 배치가 앞뒤로 밀린다 | 일부 고침(fffece7) |
| oasis odata-v4.01-part2 | 쪽 54/55 | 조판 차이: 줄·문단 간격 | 9쪽에서 LibreOffice가 코드 상자와 문단을 조금 좁게 놓아, 정답에서 다음 쪽으로 넘어간 코드 블록이 같은 쪽에 남는다. docx의 글꼴 표에는 Consolas가 있지만 두 커밋의 LibreOffice PDF 모두 Consolas 자리 글꼴(Noto Sans, Docengine Narrow Mono)이 없어 2번 수정의 영향이 없었다 | 고치지 못함 |
| oasis sarif-v2.1.0 | 쪽 231/229 | 조판 차이: 줄·문단 간격 | 목차 뒤 본문 쪽부터 쪽 끝 배치가 차츰 밀린다. Consolas 글자는 20자뿐이다 | 고치지 못함 |
| govuk Non_Preferential_Rules | 쪽 79/78 | 조판 차이: 표 행 높이 | 같은 Calibri/Carlito로 그렸는데, 10쪽 표에서 행마다 LibreOffice가 조금씩 아래로 내려가 쪽 끝에서 한 행이 다음 쪽으로 넘어간다 | 고치지 못함 |
| poi bug65649 | 쪽 178/177 | 조판 차이: 쪽 나눔 | 2쪽에서 정답은 머리글 아래에 본문을 이어 놓지만, LibreOffice는 본문을 3쪽으로 넘긴다 | 고치지 못함 |
| govuk UKGT_1.27 | 쪽 1867/1839 | 조판 차이: 긴 표 | 글꼴은 Times New Roman → Liberation Serif(폭 동일)로 맞다. 정답에서 Calibri로 그린 글자는 빈칸뿐이다. 긴 표의 행 높이 누적으로 28쪽이 늘었다 | 고치지 못함 |
| govuk Customs_Tariff_Quotas | 쪽 33/35, 겹침 1,752 | 조판 차이: 여러 쪽에 걸친 떠 있는 표 | docx에 떠 있는 표(`w:tblpPr`)가 하나 있다. LibreOffice는 26쪽에 그 표와 본문 표를 같은 자리에 겹쳐 그리고 남은 행을 한 쪽에 몰아 넣었다 | 고치지 못함 |
| govuk TN184 | 쪽 밖 넘침 1 | 조판 차이: 칸 밖 글 잘라 내기 | 「in addition」 줄이 원본에서 칸 오른쪽을 넘는다. 정답은 579.5pt에서 「in ad」로 잘랐고, LibreOffice는 597.4pt까지 그려 't'(594.5~597.1pt)가 쪽 경계 595.3pt에 걸쳤다 | 고치지 못함 |
| govuk november14a | 겹침 1 | 채점 기준의 경계 사례 | 두 PDF 모두 1쪽 (72,165)의 굵은 'A'와 다음 줄 'a'가 가로로 0.2~0.6pt 겹친다. 채점은 엔진 글자 상자를 정답 원점으로 옮겨 정답 쌍을 판정하는데, 옮긴 뒤 겹침이 0이 되어 「정답에는 없는 겹침」으로 셌다 | 고치지 못함 |
| lo-core UnderlineTrailingSpace | 재현율 0.75 | 채점 자료 문제 | 원문(`word/document.xml`)은 「下划线」인데 정답 PDF 글자 층이 「下划划」다. Word가 PDF로 내보낼 때 글자 대응(ToUnicode)을 잘못 썼다 | 고치지 못함 |
| poi WordWithAttachments | 재현율 0.854, 그림 누락 24 | LibreOffice 처리: Fontwork | 정답 PDF는 WordArt 글자를 글자마다 그림으로 그렸고, LibreOffice는 같은 글자를 도형 경로로 그렸다. 누락 그림 24개가 모두 1쪽 WordArt 자리(y 546~552pt)이고, 빠진 글자도 그 글이다 | 고치지 못함 |
| poi chartex | 재현율 0.873 | LibreOffice 처리: 차트 | 날짜 축이 정답 「2002-01-05」, LibreOffice 「1/5/2002」다. 방사형 차트의 축 눈금(정답 0~35, LibreOffice 0·20·40)과 주식 차트 범례(High·Low 빠짐)도 다르다 | 고치지 못함 |

원인별 문서 수(한 문서가 둘에 걸치면 둘 다 셈):

| 원인 | 문서 | 고침 |
|---|---|---|
| LibreOffice 조판 차이: 글꼴 대체(정답 PC의 글꼴과 폭·줄 높이가 같은 글꼴이 없음) | Annex, financial_close, stix, taxii | 넷 모두 글꼴을 고쳤고, 둘이 무결이 됨 |
| LibreOffice 조판 차이: 표 행 높이·줄 간격·쪽 나눔·떠 있는 표·칸 밖 글 | stix, taxii, odata-part2, sarif, Non_Preferential, bug65649, UKGT, Customs, TN184 | 0 |
| LibreOffice 처리: 차트·Fontwork | chartex, WordWithAttachments | 0 |
| 채점 자료·기준 | UnderlineTrailingSpace, november14a | 0 |
| LibreOffice 변환 옵션 | 해당 문서 없음 | - |
| docengine PDF 엔진 쪽 모델 | 해당 문서 없음 | - |

글꼴 확인: 이 기계의 사용자 글꼴 폴더 `docengine-lo`(42개 파일)는 이미지의 글꼴과 같은 묶음(Carlito·Caladea·Liberation·DejaVu·나눔·Noto CJK)이다. 이미지 안 LibreOffice 배포본에는 Noto Sans·Noto Serif·Liberation Sans Narrow 등이 더 있다. docx 정답 37건이 쓴 글꼴 가운데 폭이 같은 대체 글꼴이 없는 것은 Consolas(3건), Verdana·Segoe UI·Lucida Sans Unicode·Tahoma·Bookman Old Style·Calibri Light·Microsoft JhengHei·Leelawadee UI·Cambria Math·MS Shell Dlg 2, 그리고 정답 PC에 없는 글꼴의 대체로 쓴 Sans Serif Collection(2건)이다. 이 가운데 쪽 수에 닿은 것은 Sans Serif Collection과 Consolas였다. 나머지는 글자 수가 적거나(UKGT의 Verdana 36자, sarif의 Segoe UI 3자) 무결인 문서에 있다.

## 4. 고친 것

### 4.1 파생 글꼴을 LibreOffice 프로필로 넘기기(56c429f)

- `src/docengine/fonts/layout/`에 파생 글꼴을 두고, LibreOffice 백엔드가 문서마다 만드는 임시 프로필의 `user/fonts`에 복사한다(`LibreOfficeBackend._convert`). LibreOffice는 프로필의 `user/fonts`에 둔 글꼴도 읽는다. 컨테이너에도 작업 폴더가 같은 경로로 마운트되므로 이미지를 바꾸지 않아도 된다. 원본 글꼴 폴더(`DOCENGINE_FONT_DIR`)를 쓸 때는 바꾸기 표처럼 복사도 하지 않는다.
- 대체표(`substitution.json`)에 `reference_layout` 항목을 더했다. 이 값은 정답 PC가 그 글꼴 자리에 그린 글자 폭·줄 높이를 재현하는 파생 글꼴 이름이며, `layout_replacements`가 바꾸기 쌍으로 넣는다. Humnst777 Lt BT → Docengine Tall Sans.
- 적용 범위: 파생 글꼴 복사와 바꾸기 쌍(같은 폭 쌍, Humnst777 Lt BT → Docengine Tall Sans, Consolas → Docengine Narrow Mono)은 형식을 가리지 않고 `LibreOfficeBackend.render`를 거치는 모든 조판에 들어간다. 곧 docx만이 아니라 pptx, 인쇄 영역이 있는 xlsx, odt·odp·ods, LibreOffice로 OOXML로 바꾼 doc·ppt·xls의 쪽 보기에도 똑같이 적용된다. 문서 속 대체 이름(`altName`)으로 더하는 쌍만 docx에 한정된다. doc·ppt·xls를 OOXML로 바꾸는 단계(`convert_binary`)에는 넣지 않는다. 이 노드는 docx 외 형식의 효과를 따로 재지 않았고, 오피스 112건 재채점(5.1절)에서 docx가 아닌 문서는 흔들리는 두 문서 말고 값이 바뀌지 않았다는 것만 확인했다.
- 글꼴을 늘 복사하면 LibreOffice가 다른 글꼴의 대체로 이 글꼴을 고를 수 있다. Consolas를 Noto Sans로 대체하던 taxii를 글꼴만 넣고(바꾸기 쌍 없이) 조판해 보니, 82쪽 모두 쪽별 단어와 쓴 글꼴이 같았다. 오피스 112건 재채점(5절)에서도 다른 문서는 바뀌지 않았다.

Docengine Tall Sans를 고른 근거:

- 정답 PDF(financial_close)에 든 Sans Serif Collection 부분 글꼴을 fontTools로 읽었다. 라틴 글자 60개의 폭이 Noto Sans 2.015와 모두 같고, PANOSE도 같다(2,11,5,2,4,5,4,2,2,4). 세로 값만 hhea 1621/-1030(1000 단위, 2.651em)으로 다르다.
- Word가 Humnst777 Lt BT(PANOSE 2,11,4,2,3,5,4,2,2,4) 자리에 Sans Serif Collection을, Humnst777 BT(2,11,6,3,3,5,4,2,2,4) 자리에 Lucida Sans Unicode(2,11,6,2,3,5,4,2,2,4)를 쓴 것은 PANOSE가 가장 가까운 글꼴을 고른 결과로 설명된다. Humnst777 BT는 쓰인 글자가 적어(Annex 626자) 바꾸지 않았다.
- Word는 hhea 높이로 줄을 놓았다(11pt에서 34.15pt 간격 = 2.651em + 문단 간격). LibreOffice는 usWin 값을 쓴다. usWin을 Sans Serif Collection의 값(1645/1755)으로 둔 첫 시험 글꼴에서는 Annex가 125쪽으로 넘쳤고, usWin을 hhea와 같게 두자 109쪽이 되었다.

### 4.2 Consolas(fffece7)

- 정답 PDF(stix)에 든 Consolas 부분 글꼴의 모든 글자 폭이 1126(2048 단위)이고, 세로 값이 hhea 1521/-527/350, usWin 1884/514다.
- Liberation Mono 2.1.5(폭 1229)의 모든 글자 모양과 폭을 가로로 1126/1229배 줄이고 세로 값을 Consolas와 같게 한 Docengine Narrow Mono를 만들었다. 고정폭 글꼴은 모든 글자 폭이 같으므로, 이렇게 하면 Consolas와 폭이 같은 글꼴이 된다. 대체표에서 Consolas를 `metric_compatible: Docengine Narrow Mono`, `reference_pc: same_width`로 적었다.
- 줄인 글자와 맞지 않는 GPOS 표(결합 부호 위치)는 뺐다.

### 4.3 파생 글꼴 파일

- 만드는 도구는 `tools/make_layout_fonts.py`다(`uv run --with fonttools==4.69.1`). 원본은 `docengine-lo:26.2.6`의 LibreOffice 26.2.6.3 배포본에 든 Noto Sans 2.015와 Liberation Mono 2.1.5이고, 원본마다 sha256을 확인한다.
- 원본 이름·판·출처 주소, 바꾼 값과 이유, 새 이름을 `src/docengine/fonts/layout/FONTLOG.txt`와 `THIRD_PARTY.md`에 적었고, OFL 1.1 전문을 같은 폴더의 `OFL.txt`에 두었다.
- 예약 이름(Reserved Font Name): Liberation 계열은 Liberation·Arimo·Tinos·Cousine이다(이미지의 `fonts-liberation2` 저작권 파일). 새 이름은 넷 다 쓰지 않는다. Noto Sans에는 예약 이름이 없고(글꼴 이름표와 LibreOffice `LICENSE`), Noto는 Google의 상표라서 이름을 바꿨다.
- 크기: 글꼴 파일 여덟 개가 합계 1,430,400바이트다. `uv build --wheel`로 만든 휠은 487,618바이트(4c3e531)에서 1,298,266바이트(fffece7)로 커졌다(`data/bench/wheel-4c3e531`, `data/bench/wheel-fffece7`). 휠에 여덟 파일과 `OFL.txt`가 들어 있음을 확인했다.
- `THIRD_PARTY.md`의 방침을 「글꼴 파일은 저장소와 휠에 넣지 않는다」에서 「재배포가 허용된 OFL 글꼴의 조판용 파생 글꼴만 넣는다(REQ-FONT-002)」로 고쳤다. 지휘자의 승인을 받았다.

### 4.4 시험

| 시험 | 확인하는 것 | 고치기 전 결과 |
|---|---|---|
| `test_req_font_001_font_missing_on_reference_pc_gets_the_font_matching_its_office_drawing` | 바꾸기 쌍에 Humnst777 Lt BT → Docengine Tall Sans가 있고 Humnst777 BT는 없다 | 4c3e531 코드에서 `assert None == 'Docengine Tall Sans'`로 실패 |
| `test_req_font_001_layout_fonts_reach_libreoffice_profile` | 가짜 LibreOffice가 본 프로필 `user/fonts`의 파일 목록이 파생 글꼴 여덟 개다 | 4c3e531 코드에서 `assert [''] == [...]`로 실패 |
| `test_req_font_001_libreoffice_spaces_lines_like_office_for_humnst777_light`(실제 LibreOffice) | Humnst777 Lt BT 문서를 Docengine Tall Sans로 그리고 글줄 간격이 글자 크기의 2.65배다 | 4c3e531 코드에서 쓴 글꼴이 `{'NotoSerif-Regular'}`라서 실패 |
| `test_req_font_001_consolas_gets_a_monospace_font_of_the_same_width` | 바꾸기 쌍에 Consolas → Docengine Narrow Mono가 있다 | cb909c0 코드에서 `assert None == 'Docengine Narrow Mono'`로 실패 |
| `test_req_font_001_libreoffice_draws_consolas_at_its_width`(실제 LibreOffice) | Consolas 문서를 Docengine Narrow Mono로 그리고 줄의 평균 글자 폭이 1126/2048em ± 0.002다 | cb909c0 코드에서 쓴 글꼴이 `{'NotoSerif-Regular'}`라서 실패 |

- 56c429f는 `THIRD_PARTY.md`에 새 글꼴을 적지 않아 기존 시험 `test_req_font_002_repository_has_no_font_file_outside_third_party_list`를 실패시켰다. cb909c0에서 `THIRD_PARTY.md`를 고쳐 통과시켰다. 기존 시험의 단언은 바꾸지 않았다.
- fffece7에서 같은 노드가 56c429f에 만든 프로필 목록 시험의 기대 목록에 Narrow Mono 네 파일을 더했다.

## 5. 재채점

### 5.1 오피스 112건

| 실행 | 커밋 | 시간 | 출력 |
|---|---|---|---|
| 출발 | 4c3e531 | 22:18~22:38(19분 58초) | `data/bench/office-base2-4c3e531` |
| 1번 수정 | cb909c0(56c429f와 코드가 같고 `THIRD_PARTY.md`만 더함) | 22:39~22:53(13분 23초) | `data/bench/office-cb909c0` |
| 2번 수정 | fffece7 | 22:53~23:06(13분 8초) | `data/bench/office-fffece7` |

두 수정 실행 모두 UKGT(1,867쪽)가 LibreOffice 시간 상한에 걸렸다(종료 코드 124, 1분 부하 10~13). viewer5·together4와 같이 UKGT만 두 커밋으로 단독 채점했고(`data/bench/ukgt-solo-<커밋>`, 그리기 229.5초·239.6초), 두 단독 채점의 채점 값은 출발 측정의 UKGT와 같다. 아래 표의 두 수정 열은 UKGT 항목을 단독 채점 값으로 바꿔 `build_report`로 다시 만든 `report-solo.json`의 값이다. 같은 방법으로 출발 보고서를 다시 만든 `report-rebuilt.json`은 원래 보고서와 값이 같다. UKGT는 잉크 선별 10건에 들지 않는다.

| 척도 | 몫 | together5 | 출발(4c3e531) | 1번 수정(cb909c0) | 2번 수정(fffece7) |
|---|---|---|---|---|---|
| 문서 통과 | 전체 | 83/112 | 83/112 | 85/112 | 85/112 |
| TH-05 | docx 무결 / 쪽 수 일치 | 22/37 / 27/37 | 같음 | **24/37 / 29/37** | **24/37 / 29/37** |
| TH-05 | doc 무결 / 쪽 수 일치 | 11/12 / 12/12 | 같음 | 같음 | 같음 |
| TH-06 | pptx 무결 / ppt 무결 | 39/45 / 10/12 | 같음 | 같음 | 같음 |
| TH-07 | xlsx 인쇄 보기 무결 | 1/6 | 1/6 | 1/6 | 1/6 |
| TH-12 | docx 글자 원점 일치 | 1,435,802/5,883,706 | 같음 | 1,455,159 | 1,523,542 |
| TH-12 | docx 쪽 나눔 일치 | 1,205/3,717 | 같음 | 1,271/3,717 | 1,314/3,699 |
| TH-12 | pptx 글자 원점 / 쪽 나눔 | 134/1,391 / 47/61 | 133 / 47 | 129 / 47 | 129 / 47 |
| TH-10 | 글자 재현 | 5,386,309/5,486,854 | 5,386,308 | 5,388,989 | 5,399,285 |
| TH-11 | 글줄 재현 | 1,437,273/6,159,627 | 1,437,272 | 1,456,625 | 1,525,008 |
| TH-13 | 잉크 F1 | 96.8678 | 96.8678 | 96.9533 | 96.9533 |
| TH-14 | 쪽 SVG와 쪽 HTML 잉크 F1 차 | 0.0028 | 0.0028 | 0.0138 | 0.0138 |
| TH-15 | 복사 글이 맞은 쪽 | 47/47 | 47/47 | 49/49 | 49/49 |
| TH-42 | 글자 번호 대응표가 있는 글자 | 5,359,945/5,405,540 | 같음 | 5,359,939 | 5,359,665/5,405,542 |
| TH-44 | 구절 적중 | 607/929 | 607/929 | 611/929 | 618/929 |

docx 문서별 변화(출발 → 1번 → 2번, 「상태 쪽/정답 원점 쪽 나눔」):

| 문서 | 출발 | 1번 수정 | 2번 수정 |
|---|---|---|---|
| Annex_Examples | 실패 78/109, 원점 3,900, 쪽 나눔 37 | **통과** 109/109, 23,209, 100 | 같음 |
| financial_close_data_form | 실패 10/12, 240, 4 | **통과** 12/12, 288, 7 | 같음 |
| stix-v2.1 | 실패 328/313, 53,090, 73, 겹침 1 | 같음 | 실패 312/313, 104,931, 106, 겹침 0 |
| taxii-v2.1 | 실패 82/79, 34,246, 23 | 같음 | 실패 78/79, 50,789, 34 |
| sarif-v2.1.0 | 실패 231/229, 191,501, 141 | 같음 | 실패 231/229, 191,500, 140 |

- docx 쪽 나눔의 분모가 3,717에서 3,699로 준 것은 stix·taxii의 LibreOffice 쪽 수가 줄었기 때문이다. 분모는 문서마다 정답과 LibreOffice 쪽 수 가운데 큰 값의 합이다(docx 37건 모두 `page_break[1]`이 이 값과 같음). stix는 328에서 313(정답)으로, taxii는 82에서 79(정답)로 줄어 합이 18 줄었다.
- sarif는 Consolas 글자가 20자뿐인데, 그 줄의 폭이 바뀌어 쪽 나눔 하나와 원점 하나가 줄었다.
- TH-42가 280자 줄었다(99.157% → 99.152%). taxii가 254자, Annex가 18자, stix가 20자 줄었고 financial_close가 12자 늘었다. taxii를 두 코드로 변환해 대응표가 빠진 글자를 비교하니(632 → 898자), 목차 쪽 번호와 쪽 경계가 바뀐 곳에서 쪽 글과 문서 글을 잇는 범위 맞추기가 일부 구간을 놓쳤다. 글꼴 바꾸기가 쪽 배치를 바꾸면서 생긴 부작용이며, 쪽 수가 정답에 가까워진 득과 비교해 고치지 않았다.
- TH-13·TH-14·TH-15의 변화는 잉크 선별 10건에 든 financial_close가 무결이 되면서 생겼다(TH-15 분모 47 → 49).

docx가 아닌 형식: 세 보고서를 출발 측정과 문서별로 비교하면 다른 문서는 다음뿐이다. 모두 2절의 흔들리거나 날짜에 따라 달라지는 문서다. together5와 비교하면 이 둘에 `56644.xlsx`(날짜)가 더해진다.

| 문서 | 1번 수정 | 2번 수정 |
|---|---|---|
| `numfmt.pptx` | 글 순서 52 → 51, 글자 원점 21 → 17 | 같음(1번 수정과 같은 값) |
| `customIndexedColors.xlsx` | 출발과 같음 | 글 순서 16 → 15 |

xlsx 격자 보기 표시 문자열(TH-07 다른 몫)은 문서 모델의 표시 문자열을 재므로 LibreOffice를 거치지 않는다. 이번 변경은 LibreOffice 조판 경로만 바꾸므로 다시 재지 않았다.

### 5.2 H1 548건

명령: `REA_HWP_CORPUS=<말뭉치> uv run docengine bench --corpus h1 --engine docengine --jobs 1 --baseline <rea-hwp 0.2.13 H1 보고서 report.json> --out data/bench/h1-fffece7`(fffece7 소스, 23:42~00:09, 26분 58초, 시작 부하 4.32)

548건의 문서별 채점 값(처리 시간·결과 파일 이름 제외)이 together5의 H1 보고서와 모두 같다(다른 문서 0건). 문서 통과 536/548, TH-10 4,909,959/4,942,005, TH-11 5,700,070/5,755,217, TH-13 97.2495131, TH-14 0.054711, TH-15 65/65, TH-42 5,401,268/5,401,309, TH-44 5,252/5,299, TH-82 525/525로 together5와 같다. hwp5·hwpx 쪽 보기는 rea-hwp 조판을 쓰고 LibreOffice를 거치지 않으므로 예상과 맞는다.

## 6. 고치지 못한 원인

문서마다 고칠 수 없다고 판단한 이유다. 「LibreOffice 조판 차이」는 같은 글꼴(또는 폭이 같은 글꼴)을 주어도 LibreOffice와 Word의 행·줄·쪽 배치 규칙이 달라 생기는 차이이고, LibreOffice 소스를 고치지 않고는 손댈 곳을 찾지 못했다.

- odata-part2(54/55), sarif(231/229), Non_Preferential(79/78), bug65649(178/177), UKGT(1867/1839): 쪽별 첫 단어를 맞대면 처음 어긋나는 쪽 앞까지는 같은 글이 같은 쪽에 있다. 어긋나는 곳은 표 행 높이의 작은 누적(Non_Preferential 10쪽에서 쪽 끝 약 4pt), 코드 상자·문단 간격(odata 9쪽), 쪽 넘김 규칙(bug65649 2쪽)이다. 글꼴은 폭이 같은 대체 글꼴로 그려졌다(UKGT의 Verdana 36자 같은 예외는 쪽 수에 닿을 만큼 많지 않다).
- stix(312/313), taxii(78/79): Consolas를 고친 뒤 남은 1쪽은 위와 같은 표 행 높이 유형이다(taxii 22쪽부터 앞뒤로 밀림).
- Customs(33/35, 겹침 1,752): 떠 있는 표(`w:tblpPr`, `vertAnchor="text"`, `tblOverlap="never"`)를 LibreOffice가 여러 쪽에 걸쳐 배치하지 못하고 26쪽에 본문 표와 겹쳐 그린다. docx를 LibreOffice에 넘기기 전에 떠 있는 표를 본문 표로 바꾸는 방법이 있으나, 다른 문서의 떠 있는 표(글 옆에 놓인 표) 배치를 바꾸므로 이 노드에서 하지 않았다.
- TN184(넘침 1): 원본 줄이 칸 오른쪽을 넘는다. Word는 칸 경계에서 글을 잘랐고 LibreOffice는 자르지 않았다. 쪽 모델에서 쪽 경계에 걸친 글자를 빼면 넘침은 사라지지만, 화면에 일부 보이는 글자를 지우는 것이라 채점에 맞춘 고침이 되므로 하지 않았다.
- november14a(겹침 1): 두 PDF 모두 같은 두 글자가 겹친다. 채점의 정답 쌍 판정이 엔진 글자 상자 크기를 정답 원점으로 옮겨 쓰기 때문에, 0.2pt 겹침이 원점 차 0.54pt에 묻혀 사라졌다. 겹침 판정에 가로 허용 오차를 두면 풀리지만, H1의 판정도 함께 바뀌는 채점 기준 변경이라 이 노드에서 하지 않았다.
- UnderlineTrailingSpace(재현율 0.75): 정답 PDF의 글자 층이 원문과 다르다(「下划线」 → 「下划划」). docengine 쪽에서 고칠 것이 없다. 정답 자료를 바꾸거나 이 문서를 묶음에서 빼는 것은 이 노드의 범위 밖이다.
- WordWithAttachments(재현율 0.854, 그림 누락 24): LibreOffice는 Fontwork(WordArt) 글을 도형 경로로 PDF에 내보낸다. PDF 내보내기 필터에 Fontwork를 글로 내보내는 옵션을 찾지 못했다.
- chartex(재현율 0.873): 차트 날짜 형식은 정답 PC의 한국어 지역 설정(yyyy-mm-dd)을 따른 것으로 보인다. LibreOffice 지역 설정을 ko-KR로 바꾸면 날짜 글자(정답에만 있는 '-' 20개·'0' 20개 남짓)는 맞출 수 있지만, 방사형 축 눈금과 주식 차트 범례 차이가 남아 재현율이 약 0.93으로 계산되어 0.95에 못 미친다. 지역 설정은 다른 docx의 날짜·숫자 형식도 바꾸므로 하지 않았다.

## 7. 시험(check)

| 검사 | 커밋 | 결과 | 출력 |
|---|---|---|---|
| 전체 pytest(말뭉치·LibreOffice·계약 JSON·KaTeX 있음) | f79675f | 2,550 통과, 실패 1(`test_req_nfr_043_every_asset_in_package_is_listed_in_third_party`), 건너뜀 0(33분 18초) | `data/bench/pytest-f79675f.out` |
| 같은 시험 파일 두 개(REQ-NFR-040·043, REQ-FONT) | e739c94 | 61 통과, 건너뜀 2 | - |
| 전체 pytest(같은 조건) | 4deb6f3 | 2,551 통과, 실패 0, 건너뜀 0(32분 22초) | `data/bench/pytest-4deb6f3.out` |
| ruff·mypy | 4deb6f3 | 위와 같음 | - |
| ruff | f79675f | `ruff check src tests tools/make_layout_fonts.py` 통과, `ruff format --check` 307개 파일 그대로 | - |
| mypy | f79675f | `mypy src` 143개 파일 문제 없음 | - |

- 명령: `REA_HWP_CORPUS=<말뭉치> DOCENGINE_TEST_LO_IMAGE=docengine-lo:26.2.6 DOCENGINE_TEST_LO_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' DOCPARSE_CONTRACT_JSON=<회사에서 받은 3차 추출 JSON, 저장소 밖> DOCENGINE_KATEX=<KaTeX 0.16.47의 katex.min.js> uv run pytest -q -rs -p no:cacheprovider`
- 시험 수는 together5의 2,546건에 이 노드가 더한 5건을 합한 2,551건이다.
- f79675f의 실패 1건은 56c429f부터 있던 것이다. 파생 글꼴 행에 첫 파일만 전체 경로로 적었기 때문이며, e739c94에서 고쳤다. 기존 시험의 단언은 바꾸지 않았다.
- 경고 1건(starlette 시험 클라이언트의 `httpx` 사용 예고)은 together5와 같다.

## 8. 공개 저장소 점검

`git diff 4c3e531`의 모든 줄, 이 문서, `git log 4c3e531..HEAD`의 커밋 메시지를 검사했다. 이 기계 절대 경로(`/home/`), 홈 폴더 경로(`~/`), agent-w 내부 경로(`backend/`로 시작), 회사 대조 자료 폴더 이름, 사내 계정 문자열은 0줄이다. 깊은 상대 경로 없음. 이 노드는 회사 자료를 읽지 않았다. 저장소에 새로 든 바이너리는 OFL 파생 글꼴 여덟 개뿐이고, 정답 PDF에서 꺼낸 Microsoft 글꼴(Sans Serif Collection·Consolas·Lucida Sans Unicode)은 측정에만 쓰고 저장소와 `data/bench`에 두지 않았다.

## 9. 측정하지 못한 것

- UKGT는 두 수정 실행 모두 전체 실행 안에서 시간 상한에 걸려 단독 채점 값으로 바꿨다. 단독 채점은 부하가 낮아지기를 기다리지 않았다(시작 부하 7.3, 6.1).
- Docengine Tall Sans를 Humnst777 BT(정답은 Lucida Sans Unicode)에는 쓰지 않았다. Lucida Sans Unicode와 폭이 같은 자유 글꼴이 없고, 쓰인 글자가 적어 쪽 수에 닿지 않았다.
