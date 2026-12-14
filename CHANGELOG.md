# 변경 기록

판마다 바뀐 판 종류, 영향받는 형식·요소 종류, 점수판 차이를 적는다(REQ-VER-005).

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
