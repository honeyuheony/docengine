# 변경 기록

판마다 바뀐 판 종류, 영향받는 형식·요소 종류, 점수판 차이를 적는다(REQ-VER-005).

## 0.0.4 / 스키마 1.1 그대로

- 변환 서버 OCR 옵션과 두 서명: `POST /v1/convert`와 `POST /v1/jobs`에 선택 불리언 폼 필드 `ocr_images`(기본 `true`), `ocr_furniture_pictures`(기본 `true`, hwp5 적용), `picture_layout`(기본 `false`, hwp5 적용)을 더하고 결과 공유 키에 반영했다. `docengine.model.versions`에 `parse_signature`·`view_signature`를 추가해 `GET /v1/health`와 서버가 내보내는 모든 패키지 `head.json`에 싣고, 릴리스 전 판 올리기 점검 규칙을 `docs/ops/README.md`에 더했다.
- 패키지 동봉 출력과 청크 옵션: `outputs`에 `package`와 `chunks`·`markdown` 조합(`package,chunks`, `package,markdown`, `package,chunks,markdown`)을 허용해 단일 tar에 `chunks.json`과 `markdown.md`를 함께 담는다. `outputs`에 `chunks`가 있을 때 `chunk_ceiling`·`chunk_context_header`·`chunk_table_format`을 받는다.
- 항목별 gzip·WebP 축소·바이트 색인: `outputs`에 `package`가 있을 때 `package_encoding`(`identity`·`gzip`, 서버 `head.json`에 늘 기록), `image_format`(`original`·`webp`)·`image_max_side`·`image_quality`, `include_index`(`complete.json`에 `entries`와 `page_images` 추가)를 지원한다. 정수 폼 값은 파이썬 정수 변환 자릿수 상한(4,300자리)을 넘는 입력도 `400 BAD_REQUEST`로 거절하며, WebP 축소는 주 프로세스 동시 실행 상한(`WEBP_MAX_CONCURRENT = 2`)에서 대기하다 시간 초과·연결 끊김·작업 취소 시 대기를 즉시 빠져나간다. `read_package`·`open_package`가 복호화·gzip 해제·해시·`entries` 오프셋을 함께 검증하며, 기본 뷰어(`viewer/`)는 `identity` 패키지만 연다.
- 영향 형식과 하위 호환: 스키마(`1.1`)·결과 판(`document_model 1`, `page_model 1`)·뷰 출력 판(`1`)과 엔진·docparse 호환 출력은 그대로다. 새 필드를 생략한 서버 요청의 패키지 tar는 `head.json`의 새 키 세 개(`parse_signature`·`view_signature`·`package_encoding`)와 그에 따른 `complete.json`의 `files["head.json"]` 해시, 그리고 원래 `image/webp`였던 그림이 있는 문서에서 그림 파일 이름(`.bin` → `.webp`)·그 그림을 참조하는 쪽 SVG(`pages/NNNN.svg`)의 `href`·`complete.json`의 `files` 키와 해당 SVG 해시가 바뀌는 경우를 빼면 0.0.3과 바이트가 같다. `GET /v1/health` 응답에도 `parse_signature`·`view_signature` 두 키가 추가된다.
- 점수판·검증 차이: 파싱 엔진·정본 스키마·`docparse` 호환 출력은 바뀌지 않아 기존 점수판 수치 변화는 없다. 상세 설명과 검증 기록 경로는 `docs/release/0.0.4.md`에 있다.

## 0.0.3 / 스키마 1.1 그대로

- OCR 모델 출처: RapidOCR의 ModelScope 변환본에서 PaddlePaddle 공식 허깅페이스 저장소(Apache-2.0, revision 커밋 고정)로 바꿨다. 파일은 검출 `PP-OCRv5_mobile_det.onnx`, 인식 `korean_PP-OCRv5_mobile_rec.onnx`, 인식 문자 사전 `korean_PP-OCRv5_mobile_rec.yml` 세 개이고, 바이트는 허깅페이스 원본 그대로다. 공식 ONNX에는 문자 사전 메타데이터가 없어 사전을 `inference.yml`의 `PostProcess.character_dict`에서 읽는다(`image` extras에 pyyaml 추가). 이전 모델 파일 이름으로는 OCR이 켜지지 않으니 `docengine fetch-ocr-models`로 다시 받는다.
- 영향 형식: 이미지와 그림 OCR이 도는 hwp5·pdf. OCR 엔진 판 표시(`EngineInfo.version`)의 해시가 `a4319856+92f0b778`로 바뀐다.
- 점수판 차이: 옛 모델과 같은 그림의 OCR 결과 비교는 `docs/release/0.0.3.md`에 있다.

## 스키마 1.1 / 결과 판 document_model 1, page_model 1

- 스키마: 선택 필드 `figures`(문서에 그린 래스터 그림 목록과 그림마다 OCR 결과)와 정의 `figure`·`figure_text`·`ocr_outcome`을 더했다. 나눠 저장한 문서 모델 파일(`document_part`)도 `figures`를 가진다. 필드 추가만 있어 1.0 정본을 `figures` 없이 그대로 읽는다. 결과 판은 그대로다.
- 영향 형식: hwp5(다른 형식은 `figures`가 비어 키가 없다).
- 엔진 선택지: `EngineOptions.picture_layout`(그림 OCR 줄을 제목·문단·표로 나눔, 기본 거짓)과 `ocr_furniture_pictures`(거짓이면 머리말·꼬리말 그림 OCR을 건너뛰고 `furniture_skipped`, 기본 참)를 더했다. 기본값의 출력은 그대로다. 스키마와 결과 판은 바뀌지 않는다.
- docparse 호환 계층: docengine 확장 `docparse.assemble.hwp_views`(정본 하나로 OKF 문서·rea 서식·표 격자를 원본 기록 한 번 읽기로 조립, rea 글 층에 그림 OCR 글)와 `rea_layout`의 `located` 인자를 더했다. `hwp_views`에서는 표 칸 안 그림 OCR 글이 칸 글 끝에 붙고 칸 안 1×1 상자 판정에서 빠진다. `build_document`·`read_table_grid`·`read_hwp_view` 출력은 모델이 있어도 그대로다(`docs/compat/mapping.md` 「칸 안 그림 OCR」·「hwp_views」).
- 점수판 차이: H1 548건 bench의 채점 값·결과 파일 차이 0건(1.0 마지막 코드 대비). `figures`는 채점에 쓰지 않는다. 정본 JSON은 H1 합계 0.85% 늘었다(`docs/mission/figures15.md`).

## 스키마 1.0 / 결과 판 document_model 1, page_model 1

- 스키마: 선택 필드 `fonts`(글꼴 사용 기록, REQ-FONT-004)를 더했다. 필드 추가만 있어 기존 정본을 그대로 읽는다.
- 영향 형식: docx, pptx, odt, odp(조판 백엔드를 쓴 문서만 `fonts`가 있다).
- 점수판 차이: h1 앞 12건에서 기존 값 차이 0건. `backend_comparison`·`font_breakdown` 키를 더했다.
