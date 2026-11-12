# 오피스 정답 PDF 만들기

TH-05(docx·doc), TH-06(pptx·ppt), TH-07 인쇄 보기 몫(xlsx), TH-12(docx·pptx 글자 원점·쪽 나눔)는 Microsoft Office가 인쇄한 PDF를 정답으로 쓴다. 이 기계에는 Office가 없으므로, Office가 설치된 Windows PC에서 사람이 직접 일괄 변환한다.

사용권: 사람이 자기 PC에서 직접 시작한 일괄 작업은 attended 작업이다(docs/research/research-premises.md의 Microsoft 사용권 안내). 예약 작업, 서비스, 이 서버가 부르는 방식으로 돌리면 Unattended 사용권이 필요하므로(전제 P-04) 그렇게 쓰지 않는다.

## 순서

1. 이 기계에서 묶음을 만든다.

       .venv/bin/python tools/office_truth/bundle.py build

   `data/office-truth/office-truth-bundle.zip`이 생긴다. 표본 목록은 같은 폴더의 `samples.csv`다.
2. zip을 Windows PC로 옮겨 푼다. 그 폴더에서 PowerShell을 열고 실행한다.

       powershell -ExecutionPolicy Bypass -File export_pdf.ps1

   매크로는 강제로 끈 채 읽기 전용으로 연다. 문서 하나가 실패해도 다음 문서로 넘어간다. 결과는 `pdf` 폴더에 쌓이고, `pdf/export-log.csv`에 문서별 결과가, `pdf/environment.json`에 Office 판과 설치된 글꼴 목록이 남는다.
3. `pdf` 폴더를 통째로 이 기계의 `data/office-truth/returned/`로 옮긴다.
4. 받는다.

       .venv/bin/python tools/office_truth/bundle.py accept data/office-truth/returned

   정답 PDF가 `data/office-truth/pdf/`로, 표본과 정답의 짝이 `data/office-truth/accepted.csv`로 들어간다. 받지 못한 문서는 이름을 찍는다.

## 아직 하지 않은 것

- `export_pdf.ps1`은 PowerShell이 없는 리눅스에서 썼고 Windows에서 실행해 보지 않았다.
- 점수판은 오피스 형식의 정답 대조(TH-05·06·12)를 아직 채점하지 않는다. 정답이 들어온 뒤 `accepted.csv`를 평가 묶음 목록으로 옮기고 채점 경로를 만든다.
- 정답의 글꼴은 그 PC에 설치된 글꼴을 따른다. 맑은 고딕처럼 사용권이 정해지지 않은 글꼴은 이 기계에 들이지 않는다(전제 P-06).
