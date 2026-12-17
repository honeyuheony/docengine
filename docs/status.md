# docengine 지금 수준(측정 기록 상세)

README의 「지금 수준」 표를 뒷받침하는 측정 해설이다. 모두 개발 기계(CPU 12개, 메모리 27GB)에서 측정한 값이고 합격 판정이 아니며, 평가 말뭉치가 없는 기계에서는 재현할 수 없다. 측정 명령과 원자료 위치는 각 항목이 가리키는 `docs/mission` 기록에 있다.

이 문서에 쓰는 이름과 건수는 다음과 같다.

| 이름 | 뜻 |
|---|---|
| H1 | 공개 한글 문서(hwp5·hwpx)로 만든 평가 묶음(548건) |
| 547건 | H1에서 16,384쪽 문서 하나를 뺀 수. markdown 본문 보존과 청크 측정은 이 문서를 빼고 한다 |
| 545건 | 호환 계층 측정 대상(암호 문서 2건 제외). 대상 목록은 [docs/mission/together14.md](mission/together14.md) 「호환 계층 끔·켬」에 있다 |
| ODL | opendataloader-bench(PDF 200건 평가 묶음) |
| OKF | docparse 0.4.0이 내는 문서 요소 형식 |

## 1. 측정 기준

- 아래 표는 2026-12-10에 개발 기계(CPU 12개, 메모리 27GB)에서 커밋 a8b4eb0으로 측정한 값이다.
- 0.0.2(합친 커밋 9ceee08)에서 2026-12-11에 다시 측정한 H1·오피스·ODL·parse-gold 채점 값과 호환 계층 출력은 이 값과 같다. 오피스는 실행 날짜를 글로 담는 문서 둘을 뺐다([docs/mission/release15.md](mission/release15.md)).
- hwp 5.0은 rea-hwp 0.2.22(커밋 b81523f)로 조판한 값이다. 19차부터는 같은 코드를 docengine 안(`engines/hwp/binary`·`engines/hwp_layout`)으로 옮겨 쓰며, 옮긴 뒤 hwp5·hwpx 출력 737건이 옮기기 전과 바이트까지 같았다([docs/mission/hwpcore19.md](mission/hwpcore19.md)).
- 자세한 표와 측정 명령은 [docs/mission/together14.md](mission/together14.md)에 있다.
- 그 전 측정은 [docs/mission/together13.md](mission/together13.md), [docs/mission/together12.md](mission/together12.md), [docs/mission/together11.md](mission/together11.md), [docs/mission/together10.md](mission/together10.md), [docs/mission/together9.md](mission/together9.md), [docs/mission/together8.md](mission/together8.md), [docs/mission/together7.md](mission/together7.md), [docs/mission/together6.md](mission/together6.md), [docs/mission/together5.md](mission/together5.md), [docs/mission/together4.md](mission/together4.md), [docs/mission/together3.md](mission/together3.md), [docs/mission/together2.md](mission/together2.md), [docs/mission/together.md](mission/together.md), [docs/mission/baseline.md](mission/baseline.md)에 있다.
- 오피스 pptx의 글자 원점처럼 실행할 때마다 값이 흔들리는 문서가 있는 항목은 together4.md·together5.md·together6.md·together7.md·together8.md·together9.md·together10.md·together11.md·together12.md·together13.md·together14.md에 그 사실과 함께 적었다.

| 항목 | 값 |
|---|---|
| hwp5 548건: 무결 문서 비율 | 97.8% |
| hwp5 548건: 가장 큰 문서(16,384쪽)의 그리기 시간 | 78~79초(단독 두 번), 처리 시간 상한 240초 |
| pdf, opendataloader-bench 200건: 종합 / 표 TEDS(표 구조 유사도) / 제목 F1 | 0.914 / 0.862 / 0.753 |
| docx 37건(Office 정답 PDF 대조): 무결 / 쪽 수 일치 | 26건 / 31건 |
| pptx 45건: 무결 | 41건 |
| xlsx 인쇄 보기 6건: 무결 | 3건 |
| hwp5 547건 markdown 본문 보존: 누락 / 초과 글자 | 40 / 448(약 388만 글자 중) |
| hwp5 547건 청크: 절 경로가 채워진 청크 | 8,281 / 10,350(80.0%) |

## 2. 0.0.2에서 더한 그림 OCR 기능

0.0.2는 그림 속 글(OCR)을 다루는 기능 넷을 더했다.

1. hwp5 정본의 그림 목록 `figures`(스키마 1.1)와 그림마다의 OCR 결과·건너뛴 사유
2. 그림 OCR 줄을 제목·문단·표로 나누는 `EngineOptions.picture_layout`과, 머리말·꼬리말 그림을 OCR하지 않는 `ocr_furniture_pictures`
3. 정본 하나로 OKF 문서·rea 서식·표 격자를 조립하는 `docparse.assemble.hwp_views`
4. OCR 모델을 받는 `docengine fetch-ocr-models`

새 선택지가 기본값이면 OCR 모델이 있든 없든 정본(`figures` 필드와 `schema_version`을 빼면)과 docparse 호환 출력이 0.0.1과 같다. 그림 레이아웃(`EngineOptions.picture_layout`)은 공개 hwp 그림 18개를 눈으로 판정한 표 27개 가운데 맞은 표가 4개뿐이라 기본값을 끔으로 두었다. 공개 API, wheel SHA-256, 측정값과 확인하지 못한 것은 [docs/release/0.0.2.md](release/0.0.2.md)에 있다.

## 3. 형식별 무결·점수 변화

- **xlsx 인쇄 보기**: 무결 3건 가운데 Tables.xlsx는 채점기의 무결 판정을 세분한 것만으로, 56644.xlsx는 엔진 변경(쪽 수)과 판정 세분이 함께 있어 무결로 바뀌었다. 세분한 판정에서는 정답 PDF에도 같은 자리에 있는 쪽 밖 넘침과, 폭이나 높이가 1pt 미만인 정답 비트맵을 실패로 세지 않는다([docs/mission/together13.md](mission/together13.md) 「오피스 정답 112건」).
- **pptx·ppt**: 무결 41건 가운데 tdf105739와 tdf169088은 채점기 판정 변경만으로 무결로 바뀌었다. 정답의 shading(그라데이션) 채우기를 그림 누락에서 빼고, 정답의 기호 글꼴 사설 영역(PUA) 글자를 출력과 같은 규칙으로 읽게 했다. 같은 묶음의 엔진 변경(pptx 첫 줄 기준선, Calibri Light 대체 글꼴)으로 바뀐 무결 판정은 없다. 엔진 변경은 글자 원점 일치(TH-12)를 pptx에서 446자(119 → 575/1,391자 가운데 판정 변경 4자와 날짜 필드 문서 6자를 뺀 몫), ppt에서 1,137자(563 → 1,700/2,274자) 올렸다. 판정 변경 목록은 `src/docengine/bench/metrics.py`의 `JUDGMENT_CHANGES`에, 엔진 변경 몫과 판정 변경 몫은 [docs/mission/together14.md](mission/together14.md) 「오피스 정답 112건」에 있다.
- **pdf 표 TEDS**: 0.821에서 올랐다. 칠한 머리 행만 있는 세 칸 표를 아래 행까지 읽고, 어느 칸의 경계도 아닌 격자선과 글 없는 좁은 열을 지우고, 가로선 표의 두 줄 머리 칸을 한 행으로 두었다([docs/mission/pdftable14.md](mission/pdftable14.md)).

## 4. parse-gold 파싱 품질

LLM·RAG용 파싱 출력의 품질은 공개 문서 369건으로 만든 정답 묶음 `parse-gold`로 측정한다(`docengine bench --corpus parse-gold`). 척도 정의는 [docs/spec/parse-quality.md](spec/parse-quality.md)에 있다. 정답 입력 자료는 저장소에 넣지 않고 [corpus/manifest/parse-gold.csv](../corpus/manifest/parse-gold.csv)에 출처와 라이선스만 적었다.

- **정답을 만든 방식**: 정답은 원본에 적힌 구조(개요 수준, 표 병합 표시)에서 docengine과 따로 만들었다. 그래서 docx·xlsx의 값이 1.0에 가까운 것은 원본 구조를 잃지 않는다는 뜻이고, 서식만으로 만든 제목이나 선 없는 표까지 찾는다는 뜻은 아니다.
- **hwpx**: 개요 제목이 없는 문서 136건 가운데 34건에 사람이 화면에서 표시한 겉모양 제목(글자 크기·굵기로 제목 구실을 하는 줄)을 정답에 더했다.
- **이미지**: OCR 모델이 있을 때의 값이다. 영어 30건(opendataloader-bench PDF를 그린 그림과 그 정답 markdown)과 한국어 26건(한글 문서를 한글 2022로 변환한 PDF 한 쪽을 그린 그림과, 그 PDF의 책갈피·글 층·선에서 만든 정답)을 따로 적는다.

| 형식(문서 수) | 제목 F1 | 표 칸 일치 | 글자 재현 | 읽는 차례 |
|---|---|---|---|---|
| docx(73) | 0.995 | 1.000 | 0.99999 | 1.000 |
| pptx(73, 매크로 포함 파일 1건 거부) | 0.952 | 1.000 | 0.942 | 0.996 |
| xlsx(24) | 정답 제목 없음 | 0.971 | 1.000 | 1.000 |
| hwpx(143) | 0.938 | 0.998 | 0.99989 | 1.000 |
| 이미지 영어(30) | 0.737 | 0.793 | 0.967 | 0.972 |
| 이미지 한국어(26) | 0.713 | 0.616 | 0.982 | 0.994 |

- **이미지 두 줄**: 영어 줄은 imgko13 작업이 커밋 1089f6d에서 올린 값이고, 합친 커밋 899083e·a8b4eb0과 0.0.7(06921cd)에서도 같다. 한국어 줄은 imgko21 작업의 커밋 cdb5121에서 측정한 값이고, 검토 지적을 고친 0472347에서도 같다(0.0.7은 0.515·0.439·0.971·0.993).
- **hwpx 제목 F1**: 기호 뒤 한 글자 월 머리, 별표로 가린 본문이 딸린 절, 굵은 「부칙」, 「유형 1.」 같은 이름 뒤 번호 줄을 제목으로 고르면서 0.878에서 올랐다([docs/mission/hwpxhead14.md](mission/hwpxhead14.md)).
- **이미지 한국어**: 1화소 회색 선으로 그은 표와 단계마다 들여쓴 개요 번호 줄(「가.」「1)」「(1)」)을 찾으면서 올랐고([docs/mission/imgko13.md](mission/imgko13.md)), 점선 칸 경계·옆선 없는 서식·빈 서식 표·겹줄로 나눈 서식 구역을 표로 읽고, 쪽 머리 띠·줄표 부제·문장 끝 줄·「귀하」 줄을 제목에서 빼면서 다시 올랐다([docs/mission/imgko21.md](mission/imgko21.md)). 남은 정답 밖 제목 29개 가운데 26개는 정답이 보지 않는 보도자료·서식의 화면 제목이다.

파일마다 쪽 보기와 이 파싱 출력을 눈으로 대조하려면 `docengine review <폴더>`(README 「검토 화면」, [api/README.md](api/README.md) 「검토 화면」)를 쓴다. 합친 커밋에서 hwp·hwpx·docx·pptx·xlsx·pdf·이미지 파일과 깨진 파일을 차례로 열어, 외부 요청과 화면 오류 없이 쪽 보기(쪽 모델이 없는 형식은 흐름 보기)와 markdown·청크·OKF·정본 탭이 나오는 것을 확인했다.

## 5. hwp5 본문 보존·청크·큰 문서

- **본문 보존**: 누락 40글자는 한 문서에서 나눈 표마다 되풀이한 머리글 행 글자다. 측정 스크립트를 이 기계에서 다시 만들면서 청크를 나누는 설정이 바뀌어 생긴 값이고, 같은 스크립트로 측정한 18f2f1f(네 번째 묶음)도 40이다.
- **markdown 각주**: 각주의 이어지는 줄은 4칸 들여쓰기로 내므로, 각주 확장이 없는 markdown 파서에서는 코드 블록으로 읽힌다.
- **청크 수**: 청크 수와 절 경로가 채워진 청크 수는 아래 6절의 약한 제목 규칙이 제목을 더한 39건에서 바뀌었고(together7의 10,249 / 8,100에서 10,349 / 8,279), hwpxhead14가 「부칙」과 「유형 1.」 제목을 더한 두 문서에서 다시 바뀌었다(10,350 / 8,281).
- **16,384쪽 문서**: 그리기 시간은 18f2f1f에서 같은 기계로 192초였다. 쪽마다 같은 그림을 다시 풀고 해시하던 일을 문서 한 건에 한 번으로 줄였다. 이 문서를 뷰 패키지까지 만드는 엔진 프로세스의 주소 공간 최댓값은 3,664MiB로 hwp5 상한(6,144MiB) 안이다. 다른 무거운 작업과 겹쳐 1분 평균 부하가 5~10일 때는 이 수정을 넣은 코드에서도 131초까지 늘어난 적이 있다.

## 6. hwp 제목 판정과 docparse 호환 계층

### 6.1 docengine 엔진의 hwp 제목 규칙

hwp 제목은 문단 모양의 개요 수준뿐 아니라 번호 체계(「1.」「가.」「제N장」 등), 문단 스타일 이름, 문서 제목 조건으로도 고른다.

- **강한 제목**: 기본값은 확신이 높은 강한 제목을 올린다. 본문과 같은 크기라도 굵게 쓴 번호 줄(「가. 과업목적」)은 같은 꼴이 둘 이상이면 올린다.
- **약한 제목**: 기호로 시작하는 줄(「□ …」)은 같은 기호·자리·단계에서 아래에 본문이 딸린 줄이 둘 이상일 때만 약한 제목으로 올린다. 기호 뒤 한글·영문이 한 글자여도 숫자와 합쳐 두 글자 이상이면 판정에 넣는다(「■ 3월」, [docs/mission/hwpxhead14.md](mission/hwpxhead14.md)). 글자 크기·굵기만으로 고른 번호 없는 줄은 올리지 않는다.
- **책 뒷부분 제목**: 참고문헌·색인·부칙처럼 이름이 정해진 뒷부분 제목 줄은 표 밖에서 본문 크기 이상으로 굵게 쓰면 올린다.
- **되풀이 서식**: 규제영향분석서처럼 같은 서식을 되풀이하는 문서에서는 같은 글로 되풀이되는 굵은 괄호 머리(「< 규제 개요 >」) 가운데, 바로 뒤에 본문이 있고 다음 번호 제목이 1로 다시 시작하는 줄도 올려 앞 서식의 번호 절을 거기서 닫는다.

알려진 한계는 다음과 같다.

- 새 번호 절이 상위 절 머리를 못 고르는 문서에서는 뒤 내용을 덮는다. 원본에서 그 위 절 머리가 새로 시작하는데 엔진이 그 머리(번호 없는 큰 줄, 굵지 않은 서식 머리, 「6 경고 및 표시」처럼 번호 체계로 읽지 못하는 줄, 목차로 잘못 본 별첨 상자 등)를 고르지 못하면, 새 절이 다음 제목 앞까지 이어진다.
- 표가 문단에 붙은 번호 절(「② 이해관계자 의견수렴」)은 본문 없는 목록 줄로 보고 지우므로, 앞 절(「① 대안의 비교」)이 그 표까지 덮는다.
- H1에서 제목이 바뀐 58건 가운데 경로가 바뀐 청크 1,469개 중 136개는 1c41354에서 맞던 경로 대신 이렇게 틀린 조상을 받는다([docs/mission/weakhead8.md](mission/weakhead8.md) 4.4절).
- 1절 표의 80.0%는 경로가 채워진 비율이지 맞은 비율이 아니다. 경로가 맞는지는 규칙을 다듬으며 읽은 표본 84건에서만 확인했다.

### 6.2 호환 계층의 기본 규칙

docparse 0.4.0 호환 계층은 기본값에서 docparse처럼 스타일 이름과 개조식 묶음으로만 제목을 정한다.

- **개조식 묶음 제목**: 유니코드 로마 숫자 장 줄을 표지로 보지 않고, 「o」 뒤에 공백이 오면 ○처럼 기호 머리로 보며, 제목이 하나도 없는 문서는 맨 바깥 단독 항목도 제목으로 올린다([docs/mission/head10.md](mission/head10.md)). 그런 문서에서는 제목처럼 읽히는 「1.」 줄이 첫머리 요약 문장 기호 줄(◇ 등)의 항목도 닫는다. 또 문서의 다른 제목 유무와 관계없이 올라간 항목 아래 하나뿐인 「o」·「ㅇ」 줄은 묶음 조건을 채우면 제목이 된다([docs/mission/head11.md](mission/head11.md)).
- **문단·표 칸 글**: hwp 5.0 문단·제목 글은 docparse처럼 공백 묶음을 빈칸 하나로 접고, 낱자를 띄운 말을 붙이며, 가로줄 글자만 있는 장식 줄을 내지 않는다([docs/mission/text10.md](mission/text10.md)). 표 칸 글도 낱자를 띄운 말을 붙이고, 표 격자는 장식 줄을 문단으로 남기며, 묶음 승격으로 올린 제목은 줄 머리 표지 글자를 `list_marker`로 남긴다([docs/mission/form11.md](mission/form11.md)).
- **청크 경계**: 호환 계층 청크도 docparse처럼 그 제목으로 나눈 절마다 끊고, 80자 미만 절만 이웃 절에 붙이며, 양식 머리말로 표시한 요소(`in_metadata`)를 넣지 않는다([docs/mission/chunk10.md](mission/chunk10.md)). 상한을 넘는 절은 제목처럼 읽히는 「1.」·「가.」 번호 줄마다 하위 절로 나누고, 80자 미만 하위 절만 이웃 하위 절에 붙인다. 이 규칙은 6차 대조 입찰 공고의 docparse 청크 경계에서 추론했다([docs/mission/chunk11.md](mission/chunk11.md)).
- **결과**: H1 545건(암호 문서 2건 제외)의 호환 계층 청크 가운데 절 경로가 채워진 청크는 7,981 / 9,891(80.69%)다.

### 6.3 엔진 제목 선택지와 표 칸 공백

- **`DOCPARSE_ENGINE_HEADINGS=1`**: docparse 제목은 그대로 두고, 엔진이 제목으로 본 줄을 주변 docparse 제목에 단계를 맞춰 더한다. 40자를 넘는 줄은 문장 끝이 없고 빼면 내용이 앞 형제 제목 아래로 넘어갈 때만 더한다.
- **켰을 때 결과**: 제목이 5,846개에서 6,786개로 늘고, 절 경로가 채워진 청크가 8,793 / 10,155(86.59%)가 된다. 더한 제목의 단계가 바로 뒤 docparse 제목보다 깊어 범위가 비는 경우는 0건이다. 단계 맞춤으로 더한 제목을 50개씩 두 번 뽑아 읽었을 때 틀린 제목은 2개와 3개였다([docs/mission/headopt8.md](mission/headopt8.md)).
- **껐을 때 불변**: 이 변수를 주지 않은 출력은 약한 제목 규칙을 넣은 뒤(ee367f3)까지 변수를 더하기 전 커밋(3eac41b)과 545건 모두 같았다(문서·청크·표 격자 출력의 문자열 표현(repr) SHA-256으로 비교). 0과 1 밖의 값을 주면 경고를 남기고 주지 않은 것과 같이 동작한다.
- **표 칸 공백**: 그 뒤 표 칸 줄마다 빈칸·U+00A0·U+3000 묶음을 빈칸 하나로 접고 앞뒤 빈칸을 없애게 했다(docparse가 칸 줄을 다듬는 규칙, 회사 3차 대조). 그래서 끔·켬 모두 202건에서 칸 글과 그 글에서 나온 문단 글·제목 글·절 경로·청크 경계가 바뀌었다. 바뀐 값은 빈칸만 다르고, 공백을 빼고 비교하면 문서와 표 격자 출력이 545건 모두 같다.

### 6.4 호환 계층의 판 표시·표 격자·들여쓰기

- **판 표시**: 호환 계층은 `importlib.metadata.version("docparse")`와 rea 서식의 `docparse_version`으로 docparse와 같은 `0.4.0`을 내고, docengine 판은 `docparse.engine_version()`으로 얻는다.
- **`read_table_grid`**: `HwpExtractor(visible_tables=False).extract_with_layout`을 거쳐 표 격자를 만들고, 표 서식의 빈 `style`에 경고를 남기지 않는다([docs/mission/table10.md](mission/table10.md)).
- **`read_hwp_view`**: 파일을 한 번 읽어 같은 추출기 메서드로 표 격자를 만들고, rea 서식은 쪽마다 docparse 모양 글 층(`<svg class="text-layer"`)을 담는다([docs/mission/view11.md](mission/view11.md)).
- **개조식 들여쓰기**: `render_text`와 plain 청크는 docparse처럼 개조식 항목을 깊이마다 빈칸 둘씩 들여쓰고, 이어지는 줄은 둘 더 들여쓴다. hwp 5.0 본문 개조식 줄의 `list_level`은 원문 줄 앞 공백으로 중첩한다. 개조식 제목 아래에 있는 줄이라도 제목 깊이는 더하지 않고 `list_level` − 1 단계만 들여쓴다. 회사 8차 대조에서 docparse가 양식 처리를 거친 요소로 낸 `render_text`와 맞대어 확인한 규칙이다([docs/mission/indent12.md](mission/indent12.md), [docs/compat/mapping.md](compat/mapping.md) 「개조식 들여쓰기」).
- **1×1 상자**: hwp 5.0 본문의 1×1 상자는 docparse처럼 개조식 표지로 시작하는 줄마다 문단으로 나눈다. 번호 줄에도 표지를 달고, 표지 없는 줄은 앞 항목의 이어지는 줄로 둔다. `render_text`와 plain 청크의 표 행은 칸 앞뒤 공백을 빈칸 하나로 남긴다([docs/mission/bid13.md](mission/bid13.md)).

## 7. 오피스 형식 쪽 보기의 조판 보정

오피스 형식의 쪽 보기는 LibreOffice 조판이 Office와 달라 생기는 차이가 크다. 그래서 LibreOffice에 넘기기 전에 아래 보정을 한다. 문서 모델은 늘 원본으로 읽는다.

- **공통 글꼴 대체**: LibreOffice로 조판할 때마다 저장소에 든 OFL(SIL Open Font License) 파생 글꼴 두 가지(Docengine Tall Sans, Docengine Narrow Mono)를 문서마다 만드는 임시 프로필에 넣고, 정답 PC에 없는 Humnst777 Lt BT와 LibreOffice에 같은 폭의 글꼴이 없는 Consolas를 이 글꼴로 바꿔 그린다. 이 글꼴 대체는 docx만이 아니라 LibreOffice를 거치는 모든 형식(pptx, 인쇄 영역이 있는 xlsx, odt·odp·ods, OOXML로 바꾼 doc·ppt·xls)에 똑같이 들어간다. `DOCENGINE_FONT_DIR`로 원본 글꼴 폴더를 주면 대체표와 파생 글꼴을 모두 쓰지 않는다.
- **docx(OOXML로 바꾼 doc 포함)**: Word와 다르게 배치되는 표 설정 두 가지를 Word의 배치에 맞게 고친 사본을 쓴다. 떠 있는 표(글 둘러싸기를 켠 표)의 머리글 행 반복은 Word처럼 빼고, 칸 간격이 없는 표의 입체 테두리(칸 테두리 `w:tcBorders`와 표 테두리 `w:tblBorders`의 `outset`·`inset`)는 Word처럼 한 줄 굵기로 세도록 실선으로 바꾼다([docs/mission/docxview13.md](mission/docxview13.md)).
- **pptx(OOXML로 바꾼 ppt 포함)**: 글 상자·표 칸·SmartArt 그리기 도형의 위·아래 여백을 같은 거리만큼 옮겨, 첫 줄 기준선을 PowerPoint 위치에 맞춘 사본을 쓴다. LibreOffice는 첫 줄 위를 글자 크기로 잡고, PowerPoint는 줄 높이(1.2×크기)를 글꼴의 usWin 값(Windows가 쓰는 글꼴 위·아래 높이) 비율로 나눠 잡는다(Calibri 18pt에서 1.15pt 차이). 줄 간격 90~100%이고 정답 PDF로 비율을 측정한 라틴 글꼴만 고친다([docs/mission/pptxview14.md](mission/pptxview14.md)). Calibri Light는 폭이 같은 공개 글꼴이 없어, 너비가 가장 가까운 Carlito로 바꿔 그린다(대체표 `reference_pc`의 `near_width`).
- **인쇄 영역이 있는 xlsx(OOXML로 바꾼 xls 포함)**: 조판 백엔드에 넘기는 사본에 한국어판 Excel이 인쇄할 때 쓰는 값을 적는다. 테마 글꼴(`scheme` minor·major)은 테마의 한글(`Hang`) 글꼴로 그리되 맑은 고딕은 숫자 폭이 같은 Liberation Sans로 적고, 기본 글꼴이 맑은 고딕 11pt이면 사용자 지정 높이가 아닌 행을 16.68pt 이상으로 고정하며, `paperSize`가 없는 시트는 A4로 인쇄한다. 격자 모델도 원본으로 만든다([docs/mission/xlsxview13.md](mission/xlsxview13.md)).

## 8. 변환 서버 동작

- **결과 공유 키**: 결과 보관·진행 중 요청을 공유하는 키에 비밀번호와 파일 이름을 넣어, 틀린 비밀번호나 다른 파일 이름의 요청이 남의 결과를 받지 않는다.
- **출력 실패 뒤 재변환**: 진행 중 변환을 기다리던 요청은 변환을 맡은 요청이 정본을 만든 뒤 그 요청의 출력(outputs) 단계에서 실패하면, 그 오류를 받지 않고 스스로 다시 변환한다. 그때만 같은 문서를 한 번 더 변환한다.
- **서명과 크기 상한**: 서명 비밀값을 주면 본문을 보내는 `POST /v1/convert`·`/v1/jobs`·`/v1/render`·`/v1/locate`에서 HMAC 서명이 맞지 않는 요청을 거절한다. 작업 조회·결과·삭제인 `GET`·`DELETE /v1/jobs/{job_id}*`에는 서명을 요구하지 않으며, 128비트 난수 `job_id` 자체가 보관 기간 동안의 접근 권한이다. 요청 크기 상한은 길이를 알리지 않은 본문에도 적용된다.
- **비동기 작업 보관**: 긴 문서를 비동기로 처리하는 `/v1/jobs`는 업로드 본문과 결과를 정해진 보관 시간·총량 상한 안에서 서버 프로세스 메모리에만 둔다. 서버·작업 계층은 디스크에 쓰지 않지만, LibreOffice 백엔드 형식은 `/v1/convert`와 같이 `TMPDIR`을 잠깐 썼다 지운다. 서버를 재시작하면 작업이 사라지고, 모르는 `job_id`에는 404를 돌려준다.
- **배정 순서**: 작업자 풀에서는 대화형 요청(`/v1/convert`·`/v1/render`)을 비동기 작업(`/v1/jobs`)보다 먼저 배정한다.
- **관측 규격**: 운영 지표(`/metrics`)와 `X-Request-Id` 구조화 로그(원본·파일 이름·암호·서명은 기록하지 않고, `job_id`는 기록함)의 규격은 [docs/api/README.md](api/README.md)와 [docs/spec/openapi.yaml](spec/openapi.yaml)에 있다.

## 9. 변환 서버 안정성 재측정

서버 안정성은 공개 말뭉치 37건을 실제 HTTP로 보내는 측정 도구 `tools/stress`로 측정한다. 열여섯 번째 묶음을 합친 커밋 220bec7에서 동시 1·4·8·16(기본·확장 설정 각 10분), 2시간 연속 처리, 깨진·악성 입력 54건을 다시 측정했다(2026-12-12~13, 같은 개발 기계). 출발 커밋 76b8d0d 값과 나란히 둔 표는 [docs/mission/together16.md](mission/together16.md) 「안정성 재측정」에 있다.

| 항목 | 76b8d0d | 220bec7 |
|---|---|---|
| 서버가 죽거나 503이 아닌 오류를 낸 요청 | - | 0건 |
| 요청이 끝나고 30초 뒤 좀비·`soffice`·LibreOffice 컨테이너 | - | 0개 |
| 서버를 끈 뒤 남은 프로세스 | - | 0개 |
| 서버 본체 메모리 최대 | 273~1,707MiB | 92~509MiB |
| 확장 설정 동시 16의 서버와 자손 프로세스 합 최대 | 4,735MiB | 2,089MiB |
| 2시간 연속 처리(9,959건)가 끝나고 30초 뒤 서버 메모리 | 742MiB | 163MiB |

- **악성 입력**: 54건 모두 서버가 죽지 않은 채 끝났다. 76b8d0d에서 통과하던 압축 폭탄·잘린 docx·20만 멤버 docx·12만 쪽 PDF·순환 PDF 등 11건이 0.63초 안에 422로 거절된다.
- **큰 문서 지연과 수정**: 220bec7에서는 작업자 풀의 메모리 할당자(allocator) 설정 때문에 OCR이 도는 큰 hwp가 16~19% 느렸다. 작업자 설정을 서버 본체와 나눈 뒤(pool16 수정) 출발 커밋과 번갈아 세 번씩 측정하니, 확장 설정 동시 4·8의 처리량은 11~12% 늘고 p95(요청 95%가 이 시간 안에 끝남)는 같거나 줄었으며, 큰 hwp 두 건의 처리 시간도 3~4% 줄었다(같은 기록 「큰 문서 지연」·「고친 커밋 재확인」).

## 10. 인터넷 없이 설치한 묶음의 확인 기록

`compat_digest.py`는 문서마다 `docparse.build_document`·`read_table_grid`·`chunk_document` 출력의 문자열 표현(repr) SHA-256과 바이트 수를 낸다. 같은 문서를 개발 checkout에서 `uv run python tools/compat_digest.py 문서.hwp`로 낸 값과 같으면, 설치한 호환 계층이 개발 환경과 같은 출력을 낸다.

| 묶음과 환경 | 결과 | 기록 |
|---|---|---|
| hwp 묶음 7.3MB(wheel 6개), 네트워크를 끊은 python:3.12 컨테이너(glibc 2.41) | pip 설치 1.2초 | [docs/mission/offline12.md](mission/offline12.md) |
| 선택 extras를 모두 넣은 묶음 60.0MB(wheel 23개), 같은 컨테이너 | pip 설치 4.0초 | 같은 기록 |
| glibc 2.28과 2.17 시스템 이미지 | 설치됨. 세 환경 모두 공개 hwp 두 건의 출력 해시가 개발 환경과 같음 | 같은 기록 |
| `--ocr-models` 묶음(extras hwp·image, wheel 12개 55.5MB와 모델 두 파일 18.3MB), 네트워크를 끊은 python:3.12-slim 컨테이너 | 묶음만으로 설치됨. 묶음의 `ocr-models`를 `DOCENGINE_OCR_MODEL_DIR`로 주자 직접 그린 PNG의 글을 읽음 | [docs/mission/fetch15.md](mission/fetch15.md) |
| 0.0.2 wheel로 만든 hwp 묶음과 `--ocr-models` 묶음, 네트워크를 끊은 glibc 2.28 시스템 이미지 | 공개 hwp 두 건의 출력 해시가 개발 환경과 같음. 빈 폴더에 `docengine fetch-ocr-models`를 실행하면 받다 만 파일 없이 종료 코드 1로 끝나고, 묶음의 모델 폴더에 실행하면 다시 받지 않고 해시 일치로 끝남 | [docs/release/0.0.2.md](release/0.0.2.md) |

검토 화면(`docengine review`)은 checkout의 `viewer` 빌드를 읽으므로 묶음 설치만으로는 쓸 수 없다. docparse 0.4.0을 쓰는 서비스에 이 묶음을 넣고 되돌리는 순서와 시범 운영 점검표는 [docs/pilot.md](pilot.md)에 있다.
