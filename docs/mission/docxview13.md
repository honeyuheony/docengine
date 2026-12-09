# mission-4 docxview13 노드: docx 쪽 보기와 Office 정답의 차이 줄이기

docx 쪽 보기는 LibreOffice로 docx를 PDF로 조판한 뒤, 그 PDF를 docengine PDF 엔진으로 읽어 쪽 모델(쪽마다 글자·그림·선의 위치)을 만든다. 출발 커밋 7fe9875에서 Office 정답 PDF가 있는 docx 37건 가운데 무결 문서는 24건, 쪽 수가 정답과 같은 문서는 29건이었다. 무결 문서는 그리기 성공, 쪽 수 일치, 글자 재현율 0.95 이상, 쪽 밖 넘침·그림 누락·정답에 없는 겹침 0을 모두 채운 문서다. 이 노드는 무결이 아닌 13건을 문서마다 원인으로 나누고, LibreOffice가 docx 표를 Word와 다르게 배치하는 원인 두 가지를 고쳤다.

결과는 docx 무결 24 → 26건, 쪽 수 일치 29 → 31건, TH-12 docx 글자 원점 일치 1,523,542 → 1,541,197/5,883,706, 쪽 나눔 일치 1,314/3,699 → 1,331/3,698이다(`data/bench/office-fix-822c381/report-ukgt.json`, 5.1절). 고친 두 원인은 다음과 같다.

1. Word는 떠 있는 표(글 둘러싸기를 켠 표)의 머리글 행을 쪽마다 반복하지 않는데, LibreOffice는 반복하면서 표를 한 쪽에 겹쳐 그렸다. LibreOffice에 넘기는 사본에서 그 표의 머리글 행 표시를 뺐다(govuk Customs 33/35 → 35/35쪽, 통과).
2. Word는 칸 간격이 없는 표의 입체 테두리(칸 테두리 `w:tcBorders`와 표 테두리 `w:tblBorders`의 `outset`·`inset`)를 한 줄 굵기로 세는데, LibreOffice는 두 줄로 그려 행마다 테두리 하나만큼 높았다. 그런 표의 입체 테두리를 실선으로 바꿨다(govuk Non_Preferential 79/78 → 78/78쪽, 통과).

무결이 아닌 나머지 11건은 줄·문단 간격 미세 차이 누적 4건, 위 여백 아래로 내려오는 빈 머리말 1건(UKGT), 한 쪽보다 긴 함께 두기 사슬 1건, 칸 밖 글 1건, LibreOffice의 Fontwork·차트 처리 2건, 채점 자료·기준 2건으로 나뉜다(3절). 다른 형식의 점수판과 parse-gold 값은 원래 흔들리는 두 문서를 빼고 바뀌지 않았다.

## 1. 측정 환경과 방법

| 항목 | 값 |
|---|---|
| 기계 | 개발 기계(CPU 12개, 메모리 27GB). 다른 작업자 셋과 같이 쓴다. 측정 중 1분 부하는 2~16이었다 |
| 환경 | `uv sync --all-extras --python 3.12 --locked`, `viewer`는 `npm ci && npm run build` |
| LibreOffice | Docker 이미지 `docengine-lo:26.2.6`(바꾸지 않았다) |
| 자료 | 주 checkout의 `data` 하위 항목을 이 worktree의 `data/`에 기호 링크로 이었다. 결과는 이 worktree의 실제 폴더 `data/bench`에만 썼다 |
| 측정 소스 | 측정할 커밋마다 `git archive <커밋> src corpus docs/spec tools tests`를 `data/bench/src-<커밋>`에 풀고 worktree의 `viewer`와 `data`를 기호 링크로 이었다. 그 `src`를 `PYTHONPATH` 맨 앞에 두고 bench를 돌렸다 |
| 임시 폴더 | 모든 시험·측정에 `TMPDIR=<worktree>/data/tmp`를 주었다 |

- 오피스 명령: `REA_HWP_CORPUS=<이 worktree의 data 폴더> uv run docengine bench --corpus o-office --engine docengine --jobs 3 --out data/bench/<출력>`(`data/bench/scripts/office.sh`). 단계마다 가용 메모리가 6GB 이상이 될 때까지 기다렸고, 시작·끝 시각과 부하를 `data/bench/<출력>.start`·`.end`에 남겼다.
- 원인을 보려고 조판 백엔드가 만든 PDF를 저장했다. 측정 전용 `sitecustomize.py`(`data/bench/scripts/savepdf`, 저장소 밖)를 `PYTHONPATH`에 함께 두어 `render_first_working`의 결과 PDF를 `data/bench/lo-pdf-<출력>/<원본 sha256 앞 16자>.docx.pdf`에 썼다. 결과를 저장하기만 하고 값을 바꾸지 않는다.
- 쪽 대조: 정답 PDF와 LibreOffice PDF의 글줄을 글(공백을 뺀 NFKC)로 짝짓고(`difflib`), 짝마다 쪽 번호와 세로 위치 차이를 셌다(`data/bench/scripts/linecmp.py`, `pagecmp.py`, `steps.py`). 문서마다 정답 쪽별로 짝지은 LibreOffice 쪽의 이동(+1이면 한 쪽 뒤)과 첫 줄·끝 줄의 세로 차이를 `data/bench/cause/base-7fe9875/<문서>.txt`에, 처음 크게 어긋난 구간에서 줄 사이 간격 차가 0.3pt를 넘는 곳을 `data/bench/cause/steps-<문서>.txt`에 남겼다.
- 실험: docx 사본의 XML을 고쳐(`data/bench/scripts/docxsub.py`) docengine LibreOffice 백엔드와 같은 프로필·글꼴·글꼴 대체 이름으로 조판했다(`data/bench/scripts/loconv.py`, 결과는 `data/bench/try`).

## 2. 출발 측정(7fe9875)

`data/bench/office-base-7fe9875`(08:33~08:54, 시작 부하 2.12, 끝 부하 16.37). 문서 112건의 채점 값을 together12 보고서와 비교하면(`data/bench/scripts/compare.py`) 셋만 다르다.

| 문서 | 차이(together12 → 출발 측정) | 판단 |
|---|---|---|
| `govuk__UKGT_1.27.docx` | 그리기는 223.4초에 끝났지만 채점이 900초 상한을 넘어 `unchecked`가 되었다 | 부하 때문이다. UKGT만 다시 잰 단독 실행 셋도 시간 상한에 걸려, together12(3437c6f)의 채점 기록으로 바꿨다(5.1절) |
| `numfmt.pptx` | 글자 원점 17 → 13/90, 글자 번호 대응표 8/19 → 12/34, 글 순서 49 → 45/76 | together12까지의 기록에 적힌 흔들리는 문서다(현재 날짜·시각 필드) |
| `customIndexedColors.xlsx` | 글 순서 16 → 15/39 | together12까지의 기록에 적힌 흔들리는 문서다 |

UKGT를 빼면 docx 무결 24/37, 쪽 수 일치 29/37, doc 무결 11/12, 쪽 수 12/12, pptx 무결 39/45로 together12와 같다.

## 3. 무결이 아닌 docx 13건의 원인

「쪽」은 LibreOffice 쪽 수/정답 쪽 수다. 실패 항목은 출발 측정 보고서(`data/bench/office-base-7fe9875/report.json`)의 `conditions`이고, UKGT는 together12의 채점 값이다(5.1절). 근거 파일은 모두 `data/bench/cause` 아래에 있다. 「간격 차」는 정답과 LibreOffice에서 같은 두 글줄 사이 거리의 차이(LibreOffice − 정답)다.

| 문서 | 실패 항목 | 원인 | 근거(같은 쪽끼리 맞댄 좌표) | 처리 |
|---|---|---|---|---|
| govuk Customs_Tariff_Quotas | 쪽 33/35, 겹침 | LibreOffice가 떠 있는 표의 머리글 행을 반복하며 표를 한 쪽에 몰아 그림 | `base-7fe9875/…Customs….txt`: 정답 25·27·34쪽은 LibreOffice 26쪽에, 35쪽은 27쪽에 몰려 있고(쪽 이동 +1·−1·−8·−8), 정답 26쪽과 28~33쪽은 짝지은 글줄이 없다. 4.1절 실험 | 고침(822c381), 통과 |
| govuk Non_Preferential | 쪽 79/78 | LibreOffice가 칸 간격 없는 표의 `outset` 칸 테두리를 두 줄로 그려 행마다 0.71~0.83pt 높음 | 9~10쪽 표 행마다 간격 차 +0.71~+0.83pt, 표 밖 문단은 0. 4.2절 | 고침(822c381), 통과 |
| govuk UKGT_1.27 | 쪽 1867/1839 | 빈 머리말(Calibri 11pt 빈 문단, 머리말 거리 36pt)이 위 여백(35.45pt) 아래로 내려온다. Word는 본문을 위 여백에서 시작했고 LibreOffice는 머리말 아래에서 시작했다 | 1~12쪽 가운데 9쪽을 뺀 11쪽에서 첫 글줄이 14.1~14.5pt 아래다(`scripts/topdiff.py`, 1~40쪽 중앙값 14.4pt). 9쪽(55.3pt)은 정답 8쪽 맨 아래의 「PART THREE – ANNEXES」를 LibreOffice가 9쪽 맨 위로 넘겨 첫 글줄이 서로 다른 줄이다. 머리말 참조 세 개를 뺀 사본은 첫 글줄 차가 0.1~0.5pt로 줄고 1,831쪽이 되었다(`try/ukgt-nohdr.pdf`) | 고치지 못함(아래) |
| oasis sarif-v2.1.0 | 쪽 231/229 | 줄·문단 간격 미세 차이 누적 | 1~19쪽에서 간격 차 합 굵은 Arial 10pt 줄 57곳 +7.05pt, Arial 10pt 줄 196곳 +4.79pt. 19쪽부터 30pt 넘게 어긋나고 190쪽 이후 한두 쪽 밀림(`steps-…sarif….txt`) | 고치지 못함 |
| oasis odata-v4.01-part2 | 쪽 54/55 | 줄·문단 간격 미세 차이 누적 | 1~14쪽에서 굵은 Arial 줄 15곳 +22.4pt, 글머리 기호 줄 +10.8pt. 13쪽 끝에서 LibreOffice가 4.1pt 위에 있어 「Example 13:」과 앞 글머리표 둘이 13쪽에 남고, 정답은 이 셋을 14쪽으로 넘겼다(Caption 스타일에는 keepNext가 없음) | 고치지 못함 |
| oasis taxii-v2.1 | 쪽 78/79 | 줄·문단 간격 미세 차이 누적 | 1~23쪽에서 Consolas 10pt 줄 27곳 +5.08pt, Arial 10→14pt 10곳 +1.68pt. 37쪽 끝에서 −22.8pt, 38쪽부터 한 쪽 앞섬 | 고치지 못함 |
| oasis stix-v2.1 | 쪽 312/313 | 줄·문단 간격 미세 차이 누적 | 1~45쪽에서 Arial 10→13pt 16곳 +2.67pt, Consolas 굵은 줄 23곳 +1.57pt 등. 75쪽부터 한 쪽 앞섬 | 고치지 못함 |
| poi bug65649 | 쪽 178/177 | 거의 모든 문단에 keepNext·keepLines가 붙어 함께 두기 사슬이 한 쪽보다 길다. 정답은 2쪽에 본문을 이어 놓았고 LibreOffice는 사슬 첫 문단을 3쪽으로 넘겼다 | 정답 2쪽 216pt의 「«Государственный заказчик»…」 줄이 LibreOffice 3쪽 104pt에 있다(`linecmp.py` 출력) | 고치지 못함 |
| govuk TN184 | 쪽 밖 넘침 1 | 칸 오른쪽을 넘는 줄을 Word는 잘랐고 LibreOffice는 그렸다(docxview6에서 확인, 조건 값이 같음) | docxview6 3절 | 고치지 못함 |
| govuk november14a | 겹침 1 | 채점 기준의 경계 사례: 두 PDF 모두 같은 두 글자가 0.2~0.6pt 겹친다(docxview6) | docxview6 3절 | 고치지 못함 |
| lo-core UnderlineTrailingSpace | 재현율 0.75 | 정답 PDF의 글자 층이 원문과 다르다(docxview6) | docxview6 3절 | 고치지 못함 |
| poi WordWithAttachments | 재현율 0.854, 그림 누락 | LibreOffice가 WordArt(Fontwork) 글을 도형 경로로 내보냄(docxview6) | docxview6 3절 | 고치지 못함 |
| poi chartex | 재현율 0.873 | 차트 날짜 형식·축 눈금·범례 차이(docxview6) | docxview6 3절 | 고치지 못함 |

원인별 문서 수(고칠 방법을 찾은 순서):

| 원인 | 문서 수 | 수정 여부 |
|---|---|---|
| 줄·문단 간격 미세 차이 누적(문서마다 글꼴·문단 종류가 다름) | 4(sarif, odata-part2, taxii, stix) | 아니오. 한 규칙으로 모이지 않았다 |
| 떠 있는 표의 머리글 행 반복 | 1(Customs) | 예 |
| 칸 간격 없는 표의 입체 테두리 | 1(Non_Preferential) | 예 |
| 위 여백 아래로 내려오는 빈 머리말 | 1(UKGT) | 아니오 |
| 한 쪽보다 긴 함께 두기 사슬 | 1(bug65649) | 아니오 |
| 칸 밖 글 잘라 내기 | 1(TN184) | 아니오 |
| LibreOffice의 Fontwork·차트 처리 | 2(WordWithAttachments, chartex) | 아니오 |
| 채점 자료·기준 | 2(UnderlineTrailingSpace, november14a) | 아니오 |

- 미세 차이 누적 네 문서는 줄 사이 간격 차를 글꼴·크기 쌍으로 묶어 합했지만, 문서마다 큰 몫을 차지하는 쌍이 달랐다(sarif는 굵은 Arial, taxii는 Consolas, stix는 Arial 10→13pt). 같은 규칙 하나가 둘 이상의 문서를 설명하는 쌍을 찾지 못했다.
- UKGT의 빈 머리말: 말뭉치 37건 가운데 머리말이 있으면서 머리말 거리가 위 여백보다 큰 문서는 UKGT뿐이다. poi bug65649의 가로 구역 넷(구역 3~6번째)도 머리말 거리(36pt)가 위 여백(28.35pt)보다 크지만 패키지에 머리말 부품이 없다. 그래서 Word가 본문을 내리지 않은 까닭이 「머리말이 비어서」인지 다른 조건인지 가를 문서가 없다. 머리말 참조를 빼는 방식은 앞 구역의 머리말을 물려받는 구역에서 다른 머리말을 보이게 할 수 있다. 머리말 참조를 뺀 사본도 1,831쪽으로 정답(1,839쪽)과 여덟 쪽 차이가 남는다. 근거 문서가 더 생기면 다시 연다.
- 한 쪽보다 긴 함께 두기 사슬: 사슬이 한 쪽보다 긴지는 조판해 봐야 알 수 있어 docx 단계에서 가를 수 없다.
- 위 표에 없는 원인 유형(LibreOffice 변환 옵션, docengine PDF 엔진 쪽 모델)에 해당하는 문서는 없었다.
- 쪽 첫 글줄 위치 차이(LibreOffice − 정답, `scripts/topdiff.py`의 1~40쪽 중앙값)가 +3pt를 넘는 문서는 UKGT(14.4pt), saut_page(24.1pt), cjklist30(10.5pt)다. saut_page는 위 여백과 머리말 거리가 모두 0이고 쓰이는 머리말이 없으며, cjklist30은 머리말이 없어 UKGT와 원인이 다르다. 두 문서는 무결이다. 반대로 LibreOffice의 첫 글줄이 3pt 넘게 위에 있는 문서는 FDO78292(−4.4pt)와 UnderlineTrailingSpace(−3.8pt)이고, 본문이 머리말 아래로 내려가는 UKGT와 방향이 반대다.

## 4. 고친 것(822c381)

고친 곳은 LibreOffice 백엔드가 docx를 LibreOffice에 넘기기 직전이다(`src/docengine/engines/render/docx_tables.py`, `LibreOfficeBackend.render`). 문서 모델은 원본으로 읽고, LibreOffice에 넘길 사본에서 아래 두 표 설정만 바꾼다. 원본 바이트에서 그 태그만 바꾸므로(파이썬 표준 라이브러리의 XML 파서 expat이 알려 준 바이트 위치) 이름공간 접두어와 `mc:Ignorable` 같은 나머지 표기는 그대로다. 읽지 못하는 패키지와 부품(UTF-8이 아닌 부품, DTD가 있는 부품)은 원본 그대로 넘긴다. doc은 LibreOffice가 docx로 바꾼 뒤 같은 docx 엔진을 거치므로 같은 규칙이 들어간다. Office 변환 노드나 상용 엔진 백엔드에는 원본을 넘긴다.

### 4.1 떠 있는 표의 머리글 행 반복

Word는 글 둘러싸기가 켜진 표(`w:tblPr/w:tblpPr`이 있는 떠 있는 표)에서 머리글 행 반복(`w:trPr/w:tblHeader`)을 적용하지 않는다. LibreOffice 26.2.6은 반복한다.

- 근거: govuk Customs 정답 PDF의 25~35쪽에 걸친 떠 있는 표에는 첫 쪽(25쪽)에만 머리글 행이 있고, 이어지는 쪽은 쪽 머리말 바로 아래에서 데이터 행이 시작한다. 출발 LibreOffice PDF는 이 표를 26쪽 한 쪽에 본문 표와 겹쳐 그렸다(겹침 실패, 33/35쪽).
- 실험(`data/bench/try`): 떠 있는 상태를 풀고 머리글 행 반복만 남기면 36쪽이 되고 쪽마다 머리글 행(약 89pt)이 더해진다. 떠 있는 상태는 두고 그 표의 `tblHeader`만 빼면 35쪽이 되고, 정답 35쪽 모두가 LibreOffice의 같은 쪽에 대응하며 쪽 끝 줄의 세로 차이가 2pt 안이다. 떠 있는 표를 본문 표로 바꾼 사본(머리글 행 반복도 뺌)도 35쪽이지만 31~35쪽에서 11~25pt 어긋나서 쓰지 않았다.
- 규칙: 떠 있는 표 자기 행의 `tblHeader`만 뺀다. 그 칸 안에 든 중첩 표의 머리글 행은 그대로 둔다.
- 말뭉치의 떠 있는 표는 넷(Customs, TN184, financial_close, november14a)이고 `tblHeader`가 있는 것은 Customs뿐이다.

### 4.2 칸 간격이 없는 표의 입체 테두리

Word는 칸 간격이 없는 표에서 입체 테두리(칸 테두리 `w:tcBorders`와 표 테두리 `w:tblBorders`의 `w:val="outset"`·`"inset"`)를 한 줄 굵기로 센다. LibreOffice 26.2.6은 이 테두리를 두 줄(0.75pt와 0.4pt)로 그리고 행마다 테두리 하나만큼 더 내려간다.

- 근거: govuk Non_Preferential 9쪽 표(칸 테두리 `outset` sz 6 = 0.75pt, 칸 위아래 여백 1.5pt, 문단 앞뒤 간격 3pt, 줄 간격 15.6pt)에서 세 줄 행의 정답 간격은 56.55pt = 글줄 46.8 + 문단 간격 6 + 칸 여백 3 + 테두리 0.75다. LibreOffice는 57.35pt로 행마다 0.71~0.83pt 더 내려가 쪽 끝에서 행이 다음 쪽으로 넘어갔다(79/78쪽). 정답 PDF는 이 테두리를 0.72pt 검은 선 하나로 그렸다.
- 실험: 이 문서의 `outset` 7,368개를 `single`로 바꾸면 78쪽이 되고 9쪽 행 위치 차이가 0.4pt 안으로 줄었다.
- 칸 간격을 적은 표는 그대로 둔다. poi bug59058의 `outset` 표(`w:tblCellSpacing w:w="0"`을 표와 행에 적음, 표 테두리도 `outset`)는 출발 LibreOffice의 행 간격(37.2pt)이 정답과 같았고, `single`로 바꾸면 행마다 0.75pt 짧아졌다. 그래서 칸 간격 요소가 있으면 값이 0이어도 Word가 두 테두리를 따로 센다고 보았다. 이 판단은 두 문서에서 끌어냈다.
- 칸 간격은 표 속성, 행 속성(`trPr`·`tblPrEx`), 표 스타일(상속 `basedOn`과 기본 표 스타일 포함)에서 찾는다. 문단 테두리(`w:pBdr`)의 입체 테두리는 바꾸지 않는다(TN184에 있다). 표 스타일 안에 적힌 입체 테두리도 바꾸지 않는다(bug65649의 쓰이지 않는 표 스타일에만 있다).
- 말뭉치에서 바뀌는 문서는 Non_Preferential뿐이다(다른 `outset`·`inset` 문서 셋은 칸 간격이 있거나, 문단 테두리이거나, 쓰이지 않는 스타일이다).

### 4.3 시험

| 시험 | 확인하는 것 | 고치기 전 결과 |
|---|---|---|
| `tests/unit/engines/test_docx_tables.py` 14건 | 떠 있는 표 머리글 행 빼기(중첩 표는 그대로, 끝 태그로 쓴 요소 포함), 칸 간격 없는 표의 입체 테두리 바꾸기, 칸 간격(직접·행·상속 스타일·기본 스타일)이 있는 표와 문단 테두리는 그대로, 고친 태그 밖 바이트와 다른 부품이 그대로, 읽지 못하는 입력·DTD 부품은 원본 그대로 | 모듈이 없던 코드라 고치기 전 실패 확인(RED)은 단언 실패가 아니라 import 실패였다. 대신 핵심 분기 네 곳을 하나씩 깨면(떠 있는 표 조건, 칸 간격 조건, 스타일 상속, 머리글 행 위치 기록) 각각 4·4·2·3건이 단언으로 실패했다 |
| `test_req_eng_041_libreoffice_receives_docx_with_word_table_layout` | 가짜 LibreOffice가 받은 docx에 떠 있는 표 `tblHeader`와 `outset`이 없다 | 백엔드 연결을 뺀 코드에서 `assert 'tblHeader' not in ...`로 실패 |
| `test_req_eng_041_libreoffice_draws_floating_table_header_row_once`(실제 LibreOffice) | 121행 떠 있는 표가 3쪽에 걸치고 머리글 행 글은 1쪽에만 있다 | `assert [0, 1, 2] == [0]`로 실패 |
| `test_req_eng_041_libreoffice_places_outset_rows_like_single_rows`(실제 LibreOffice) | 30행 `outset` 표의 마지막 행 위치가 `single` 표와 0.1pt 안에서 같다 | `assert 522.19... == 498.19... ± 0.1`로 실패 |

## 5. 재채점

### 5.1 오피스 112건

| 실행 | 커밋 | 시간 | 출력 |
|---|---|---|---|
| 출발 | 7fe9875 | 08:33~08:54(시작 부하 2.12) | `data/bench/office-base-7fe9875` |
| 수정 | 822c381 | 08:48~09:10(시작 부하 8.05, 끝 부하 13.88) | `data/bench/office-fix-822c381` |

두 실행 모두 UKGT(1,839쪽)는 그리기를 마쳤지만(출발 223.4초, 수정 261.6초), 부하 때문에 채점이 900초 상한을 넘어 `unchecked`로 남았다. UKGT만 단독으로 다시 잰 실행 셋도 부하 14~17에서 LibreOffice 시간 상한(종료 코드 124, `ukgt-solo-<커밋>`)이나 채점 상한(`ukgt-solo2-822c381`)에 걸렸다. 대신 다음 두 사실로 UKGT의 채점 값을 정했다.

- 바꾼 함수는 UKGT 입력을 그대로 돌려준다(떠 있는 표·입체 테두리가 없음). 출발 실행과 `ukgt-solo2-822c381`이 저장한 LibreOffice PDF는 1,867쪽 모두 쪽별 단어와 위치(소수 둘째 자리)가 같다.
- together12(3437c6f)는 UKGT를 채점했고(실패, 1,867/1,839쪽, 글자 원점 28,798/2,747,861, 쪽 나눔 291/1,867), 3437c6f와 7fe9875 사이의 소스 차이는 호환 계층 두 파일뿐이다.

그래서 두 보고서의 UKGT 기록을 together12의 기록으로 바꿔 `report.build_report`로 다시 만들었다(`data/bench/scripts/rebuild.py`, `report-ukgt.json`). 같은 스크립트로 바꿀 기록 없이 다시 만든 출발 보고서는 원래 보고서와 척도 값이 같고, UKGT를 바꾼 출발 보고서의 docx TH-12는 together12의 값과 같다. 아래 표는 `report-ukgt.json`의 값이다.

| 척도 | 몫 | 출발(7fe9875) | 수정(822c381) |
|---|---|---|---|
| 문서 통과 | 전체 | 85/112 | **87/112** |
| TH-05 | docx 무결 / 쪽 수 일치 | 24/37 / 29/37 | **26/37 / 31/37** |
| TH-05 | doc 무결 / 쪽 수 일치 | 11/12 / 12/12 | 같음 |
| TH-06 | pptx 무결 / ppt 무결 | 39/45 / 10/12 | 같음 |
| TH-07 | xlsx 인쇄 보기 무결 | 1/6 | 1/6 |
| TH-12 | docx 글자 원점 일치 | 1,523,542/5,883,706 | **1,541,197**/5,883,706 |
| TH-12 | docx 쪽 나눔 일치 | 1,314/3,699 | **1,331/3,698** |
| TH-12 | pptx 글자 원점 / 쪽 나눔 | 125/1,391 / 49/61 | 120/1,391 / 49/61 |
| TH-10 | 글자 재현 | 5,399,278/5,486,854 | 5,403,648/5,486,854 |
| TH-11 | 글줄 재현 | 1,525,004/6,159,627 | 1,542,654/6,159,627 |
| TH-13 / TH-14 / TH-15 | | 96.9533 / 0.013826 / 49/49(1.0) | 같음 |
| TH-42 | 글자 번호 대응표가 있는 글자 | 5,399,724/5,419,989 | 5,402,154/5,421,286 |
| TH-44 | 구절 적중 | 619/929 | 627/929 |

docx 문서별 변화(출발 → 수정, 두 실행의 보고서 비교 `data/bench/scripts/compare.py`):

| 문서 | 상태 | 쪽 | 글자 원점 일치 | 쪽 나눔 일치 | 글 순서 재현 | 구절 적중 |
|---|---|---|---|---|---|---|
| Customs_Tariff_Quotas | 실패 → **통과** | 33 → 35(정답 35) | 8,346 → 12,531 / 27,570 | 27 → 34 / 35 | 21,188 → 25,462 / 25,727 | 8 → 13 / 19 |
| Non_Preferential | 실패 → **통과** | 79 → 78(정답 78) | 11,226 → 24,696 / 107,459 | 25 → 35 / 79 → 78 | 102,621 → 102,715 / 103,056 | 6 → 10 / 20 |

- Customs는 겹침 조건도 풀렸다. 글자 번호 대응표가 있는 글자(TH-42)는 19,247/20,479에서 21,694/21,791로 늘었다. 쪽에 그린 표 글이 문서 모델의 표 칸과 이어지게 되었기 때문이다.
- Non_Preferential의 TH-42는 107,190/107,190에서 107,183/107,190으로 7자 줄었다. 쪽 경계가 바뀐 자리에서 쪽 글과 문서 글을 잇는 범위 맞추기가 일곱 글자를 놓쳤다. 쪽 수가 정답과 같아진 효과가 훨씬 크므로 고치지 않았다.
- 쪽 나눔 분모는 문서마다 정답과 LibreOffice 쪽 수 가운데 큰 값의 합이므로 Non_Preferential에서 1 줄었다.

docx가 아닌 형식에서 다른 문서는 둘이고, 모두 together12까지의 기록이 실행마다 흔들린다고 적은 문서다.

| 문서 | 바뀐 값 | 판단 |
|---|---|---|
| `numfmt.pptx` | 글자 원점 13 → 8/90, 글자 번호 대응표 12/34 → 2/19, 글 순서 45 → 47/76, 구절 적중 1 → 0/1 | 이번 변경은 `.docx`만 고치므로 pptx 입력은 같다. 두 실행이 저장한 LibreOffice PDF는 9쪽 모두 날짜·시각 필드 글만 다르다(「12/8/26」 → 「12/9/26」, 「23:44:54」 → 「00:00:28」 등). pptx 글자 원점(125 → 120/1,391)과 구절 적중 차이는 이 문서에서 왔다 |
| `customIndexedColors.xlsx` | 채점 값은 같고 `details`만 다름 | 흔들리는 문서다 |

doc 12건의 채점 값은 두 실행에서 모두 같다(doc을 docx로 바꾼 결과에 고칠 표 설정이 있었는지는 따로 보지 않았다).

### 5.2 parse-gold 369건

명령: `REA_HWP_CORPUS=<이 worktree의 data> DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> uv run docengine bench --corpus parse-gold --engine docengine --jobs 3 --out data/bench/pq-822c381`(822c381 사본, 09:16~09:31, 시작 부하 15.35). 정답 폴더는 together12와 같은 정답을 기호 링크로 이었고, `tools/fetch_corpus.py --verify --bundle parse-gold --root data`가 일치 369, 불일치 0, 없음 0이었다.

docx·pptx·xlsx·hwpx·이미지 다섯 형식과 이미지 두 묶음의 값, 문서 369건의 채점 값(처리 시간 제외)이 together12(3437c6f) 측정과 모두 같다. 3437c6f와 출발 커밋 7fe9875 사이의 소스 차이는 호환 계층 두 파일(`src/docparse/chunk/merge.py`, `src/docparse/render.py`)뿐이고 parse-gold는 엔진 출력을 재므로, 7fe9875를 따로 재지 않았다.

### 5.3 hwp·hwpx와 호환 계층

- hwp5·hwpx 쪽 보기는 rea-hwp 조판을 쓰고 LibreOffice 백엔드를 부르지 않는다. 조판 백엔드를 부르는 모듈은 docx·odf·pptx·xlsx 엔진과 doc·ppt·xls 변환 엔진뿐이고(`grep -rln "with_rendered_pages\|LibreOfficeBackend\|render_first_working" src/docengine`), 바꾼 함수는 확장자가 `.docx`일 때만 돈다. H1 548건을 822c381 사본으로 다시 쟀다(`REA_HWP_CORPUS=<말뭉치> uv run docengine bench --corpus h1 --engine docengine --jobs 1 --baseline <rea-hwp 0.2.13 H1 보고서 report.json> --out data/bench/h1-822c381`, 10:24~10:55, 시작 부하 11.19). 문서 548건의 채점 값(처리 시간·결과 파일 이름 제외)과 척도 판정이 together12(3437c6f)와 모두 같고, 문서 통과는 536/548이다.
- together12의 오피스 88건 호환 출력 덤프는 LibreOffice 명령 없이 돌았으므로 쪽 모델을 만들지 않고, 이번 변경과 무관하다.
- LibreOffice를 준 환경에서는 docx 호환 출력의 쪽 번호가 쪽 모델에서 온다. 바뀌는 두 문서를 두 커밋으로 `docparse.build_document`(`DOCPARSE_ENGINE_HEADINGS` 끔·켬)와 청크 세 가지(markdown 1,200, plain 800, plain 1,177)로 읽었다(`data/bench/scripts/compat_two.py`, `compat-two-<커밋>.jsonl`). Customs는 요소 8개와 청크가 모두 같다. Non_Preferential은 요소 390개 가운데 104개의 쪽 번호가 한 쪽 앞당겨졌고(마지막 쪽 79 → 78), 쪽 번호를 빼고 비교하면 요소와 청크 글·절 경로가 같다(`compat_nopage.py`). 엔진 제목 설정의 끔과 켬 모두 같은 방식으로 바뀌었다.

## 6. 시험(check)

시험 환경 변수: `REA_HWP_CORPUS=<말뭉치> DOCENGINE_TEST_LO_IMAGE=docengine-lo:26.2.6 DOCENGINE_TEST_LO_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' DOCPARSE_CONTRACT_JSON=<회사에서 받은 3차 추출 JSON, 저장소 밖> DOCENGINE_KATEX=<KaTeX 0.16.47의 katex.min.js> TMPDIR=<worktree>/data/tmp`.

| 검사 | 커밋 | 결과 | 출력 |
|---|---|---|---|
| 전체 pytest, Python 3.12(말뭉치·LibreOffice·계약 JSON·KaTeX 있음) | 822c381 | 3,119 통과, 실패 0, 건너뜀 0(49분 59초, 09:32~10:22, 부하 11.8~13.3) | `data/bench/pytest-822c381.out` |
| ruff | 822c381 | `ruff check src tests tools` 통과, `ruff format --check src tests tools` 365개 파일 그대로 | `data/bench/lint-822c381.out` |
| mypy | 822c381 | `mypy src` 152개 파일 문제 없음 | `data/bench/lint-822c381.out` |

- 명령: `<위 변수> uv run --python 3.12 pytest -q -rs -p no:cacheprovider`
- 시험 수는 together12의 3,102건에 이 노드가 더한 17건(단위 14, 백엔드 3)을 합한 3,119건이다. 경고 1건(starlette 시험 클라이언트의 `httpx` 사용 예고)은 together12와 같다.
- 새 실제 LibreOffice 시험 둘은 기존 파일 `tests/acceptance/test_req_eng_041_render_backend.py`의 `needs_real_libreoffice` 표시를 그대로 쓴다. 건너뛰기 표시를 새로 정의하지 않았다. LibreOffice 없이 검사할 수 있는 부분은 건너뛰기 없는 단위 시험(`tests/unit/engines/test_docx_tables.py`)에 두었고, 두 파일이 함께 쓰는 docx 만들기 도우미는 `tests/docx_table_fixture.py`다.
- 기존 시험의 단언·기대값·매개변수는 바꾸지 않았다.
- 검토 1라운드 반영 커밋(bafe1f3, 주석·독스트링만 고침)에서는 `ruff check src tests tools` 통과, `ruff format --check` 365개 파일 그대로, `mypy src` 152개 파일 문제 없음이었고, `tests/unit/engines/test_docx_tables.py`·`tests/acceptance/test_req_eng_041_render_backend.py`·`tests/acceptance/test_req_eng_040_docx.py` 100건이 통과했다(`data/bench/check-fix1.out`). 코드 동작이 그대로이므로 전체 pytest는 822c381 결과를 근거로 둔다.

## 7. 공개 저장소 점검

`git diff 7fe9875`의 모든 줄, 이 문서, `git log 7fe9875..HEAD`의 커밋 메시지를 검사했다. 이 기계 절대 경로(`/home/`), 홈 폴더 경로(`~/`), 사내 경로(`backend/`로 시작), 회사 대조 자료 폴더 이름(`company-20`), agent-w 이름, 사용자 계정 문자열은 검사 대상을 적은 이 절의 문장 한 줄 말고는 0줄이다. 깊은 상대 경로 없음. 회사 자료의 밑줄·점 식별자 가운데 이번에 더한 줄에 새로 나온 것도 0개다(indent12의 `internal_names.py` 사본). 이 노드는 회사 자료의 문장·값을 읽거나 옮기지 않았다(호환 출력 비교는 공개 표본 두 건으로 했다). 저장소에 새 바이너리 파일은 없다. 정답 PDF와 원본 docx는 측정에만 썼다.

## 8. 측정하지 못한 것

- H1은 together12(3437c6f)와 비교했고 7fe9875로 따로 재지 않았다. 두 커밋 사이 소스 차이는 호환 계층 두 파일뿐이다.
- UKGT는 이 노드의 두 커밋으로 채점하지 못했다. LibreOffice PDF가 같다는 것과 together12의 채점 값으로 대신했다(5.1절).
- doc 12건이 LibreOffice로 바꾼 docx에 고칠 표 설정이 있었는지는 보지 않았다. 채점 값이 두 실행에서 같다는 것만 확인했다.
- LibreOffice를 준 환경의 호환 출력은 바뀌는 두 문서만 비교했다. 나머지 35건은 LibreOffice 입력이 바뀌지 않으므로 비교하지 않았다.
- 뷰어 인수 시험(`npm run test:acceptance`)은 돌리지 않았다. 뷰어와 쪽 패키지 형식은 바꾸지 않았다.
- 칸 간격 판단(4.2절)과 떠 있는 표 판단(4.1절)은 말뭉치의 문서 두세 건에서 끌어낸 규칙이다. Word 문서를 이 기계에서 만들어 확인하지는 못했다.

## 9. 검토 1라운드 반영

검토(Gemini, fail)가 사실 오류로 짚은 일곱 곳을 근거 파일로 다시 확인했고, 일곱 곳 모두 검토 주장이 맞아 고쳤다. 틀린 검토 주장은 없었다.

| 번호 | 고친 곳 | 다시 확인한 근거 |
|---|---|---|
| 1 | 2절 UKGT 판단 | 5.1절대로 단독 실행 셋(`ukgt-solo-7fe9875`, `ukgt-solo-822c381`, `ukgt-solo2-822c381`)이 모두 상한에 걸렸고, 채점 값은 together12 기록으로 바꿨다 |
| 2 | 2절 차이 열의 방향 | `scripts/compare.py <together12 report.json> office-base-7fe9875/report.json`: `numfmt.pptx` origin 17 → 13, glyph_map 8/19 → 12/34, order_recall 49 → 45, `customIndexedColors.xlsx` order_recall 16 → 15 |
| 3 | 3절 UKGT 근거 | `topdiff.py`의 `tops()`로 1~12쪽을 다시 셌다. 9쪽만 55.3pt이고, 정답 8쪽 731.6pt의 「PART THREE – ANNEXES」가 LibreOffice 9쪽 91.4pt에 있다 |
| 4 | 3절 머리말 거리 조건 | docx 37건의 `w:sectPr/w:pgMar`를 셌다. 머리말 거리가 위 여백보다 큰 구역은 UKGT 둘(머리말 참조 있음)과 bug65649 넷(구역 3~6번째, 머리말 부품 없음)이다 |
| 5 | 4.1절, `docx_tables.py`·`test_docx_tables.py` 주석 | 정답 PDF의 떠 있는 표(왼쪽 63.1pt)는 25쪽 103.2pt에서 머리글 행(첫 칸 「(1)」 「Quota」 줄)과 함께 시작하고, 26~35쪽에는 머리글 행이 없다 |
| 6 | 3절 Customs 근거 | `base-7fe9875/…Customs….txt`의 쪽 이동이 정답 25쪽 +1, 27쪽 −1, 34·35쪽 −8이고 26쪽과 28~33쪽은 대응이 없다 |
| 7 | 1·4.2절과 README | `docx_tables.py`의 `_BORDER_GROUPS`가 `tcBorders`와 `tblBorders`를 함께 담는다 |

문체 권고 여덟 가지(8~15번)도 반영했다. 15번 가운데 `docx_tables.py` 주석·독스트링 세 곳은 5번 주석과 함께 bafe1f3에서 고쳤다. 8번은 부호를 밝히면서 반대 방향으로 3pt를 넘는 두 문서(FDO78292 −4.4pt, UnderlineTrailingSpace −3.8pt)를 함께 적었다. 13번의 용어는 저장소의 다른 기록 문서가 쓰는 「말뭉치」로 맞췄다. TH-42의 이름인 「글자 번호 대응표가 있는 글자」는 척도 이름이라 그대로 두고, 문서별 값의 「글자 대응」만 「글자 번호 대응표」로 바꿨다.
