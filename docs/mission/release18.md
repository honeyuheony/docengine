# mission-13 release18 노드: 0.0.5 판·문서·휠·공개 점검

이 문서는 mission-13의 `release18` 노드(출발 커밋 `develop` `ea7409c`, 브랜치 `mission/release18`)에서 수행한 검토 정정 문서 반영, `0.0.5` 판 올리기, `CHANGELOG.md`·`docs/release/0.0.5.md`·`README.md` 작성과 갱신, `0.0.5` 휠 빌드와 내부 파일 확인, 기준 커밋 `120df55`(0.0.4) 대비 공개 점검, 공통 확인 명령 결과를 기록합니다.

## 1. 범위와 배경

`image18`·`style18`·`sig18`·`viewer18`·`fix18`·`corpus18`에서 구현·검증한 18차 변경(흐름 보기 그림과 `Element.image_ref`, `flow.css`와 시트 탭, `xlsx`·`ods` 쪽·시트 표 동봉, 문서별 `view_signature` 접미사, `/v1/health` 조판기 상태 키, `DOCENGINE_OFFICE_RENDERER=none`, 기본 뷰어 개선)을 `0.0.5` 릴리스로 배포할 수 있도록 판 정보, 클라이언트용 릴리스 문서, 배포 휠, 공개 저장소 적합성 점검을 마무리합니다.

- **맡은 범위**: `pyproject.toml`(판만), `uv.lock`(docengine 판 줄만), `CHANGELOG.md`, `README.md`, `docs/release/0.0.5.md`, `docs/mission/release18.md`, 그리고 검토에서 넘어온 정정(`docs/spec/package.md`, `docs/ops/README.md`, `docs/mission/sig18.md`, `docs/mission/viewer18.md`).
- **범위 밖**: 엔진·서버·패키지·뷰어 코드, 실서버·브라우저 인수 검증(`docs/mission/accept18.md`, 동시 진행 중이라 경로만 가리킴).

## 2. 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| `c1`: 판이 0.0.5로 오르고 CHANGELOG.md·docs/release/0.0.5.md·README.md가 18차 변경(흐름 보기 그림과 image_ref, flow.css·시트 탭, 문서별 view_signature, health 새 키, DOCENGINE_OFFICE_RENDERER, 0.0.4와 다른 곳)을 설명한다 | 통과 | `pyproject.toml`(`version = "0.0.5"`), `uv.lock`(docengine 판 한 줄 갱신), `CHANGELOG.md`, `docs/release/0.0.5.md`, `README.md` |
| `c2`: 휠을 빌드해 크기와 SHA-256을 docs/release/0.0.5.md에 기록했고, 공개 점검(내부 이름·절대 경로·회사 문장)이 18차 전체 diff에서 0건이다 | 통과 | `docs/release/0.0.5.md` 「휠」 절(`1,482,163`바이트, `0d073e7c…46b081ca`), `data/mission18/release18/public_check_report.json`, `data/mission18/release18/internal_names_report.txt` |
| `check`: 공통 확인 명령 7개 적합성 시험 파일 | 통과 | `data/mission18/release18/check.out`(`93 passed, 1 warning in 46.64s`) |

## 3. 단계별 수행 내역

### 3.1 검토 정정 문서 반영(`94a65da`)

- **`xls` 화면 서명 정정**: `src/docengine/package/__init__.py`의 `includes_flow_view`(`_FLOW_WITH_PAGES_FORMATS = {XLSX, ODS}`)와 `src/docengine/engines/render/converted.py`의 `ConvertedEngine.parse`(정본 `metadata.format`을 원본 `xls`로 유지)를 코드로 재확인했습니다. 인쇄 영역이 있어 쪽을 만든 `xls`는 `flow.html`을 담지 않아 `pm1:vo1:lo26.2`이므로, `docs/spec/package.md`와 `docs/ops/README.md`에서 `xls`를 `doc`·`ppt` 쪽으로 옮기고 부분 실패 행의 `flow.html` 보유 형식도 `xlsx`·`ods`로 고쳤습니다. 함께 `docs/spec/package.md`의 기본 뷰어 `identity` 제한 문구도 현재 사실(`identity`와 `gzip`·암호화 패키지 모두 지원)로 바로잡았습니다.
- **비공개 파일명 참조 제거**: `docs/mission/sig18.md`와 `docs/mission/viewer18.md`에서 저장소에 없는 내부 파일명 참조를 공개 독자가 이해할 수 있는 서술로 바꾸었습니다.
- **`README.md` 구버전 문구 정정**: 정본 스키마 표기(`1.1` → `1.2`)와 기본 뷰어(`viewer/`) 지원 설명(`identity`만 열음 → `identity`·`gzip`·암호화 패키지와 흐름 보기 그림·`flow.css` 지원)을 현재 사실로 맞추었습니다.

### 3.2 `0.0.5` 판 올리기와 `CHANGELOG.md`(`7e72171`)

- `pyproject.toml`의 `project.version`을 `"0.0.4"`에서 `"0.0.5"`로 올리고 `uv lock`을 실행했습니다. `git diff uv.lock`에서 `docengine` 패키지의 `version` 한 줄(`0.0.4` → `0.0.5`)만 바뀐 것을 확인했습니다.
- `CHANGELOG.md`에 `0.0.4` 항목과 같은 구성으로 `0.0.5 / 스키마 1.2` 항목을 추가했습니다(기존 `스키마 1.2` 절 유지). 흐름 보기 그림과 `Element.image_ref`, `flow.css`·시트 탭과 `FLOW_VIEW_VERSION = 2`, 문서별 `view_signature`·`/v1/health` 새 키·`DOCENGINE_OFFICE_RENDERER`, 기본 뷰어 개선, `0.0.4` 대비 하위 호환 범위를 정리했습니다.

### 3.3 `docs/release/0.0.5.md`와 `README.md`(`01770ca`)

- `docs/release/0.0.5.md`를 `docs/release/0.0.4.md`의 구성을 따라 클라이언트가 읽는 순서대로 작성했습니다. `docs/spec/openapi.yaml`, `docs/spec/package.md`, `docs/ops/README.md`, `src/docengine/package/__init__.py`, `src/docengine/model/versions.py`에서 모든 키·서명 규칙·환경 변수·예외를 대조했고, 계약 번호·노드 이름·사내 서비스 이름은 넣지 않았습니다.
  - 「호출하는 서비스의 뷰어 안내」 절에 `docs/mission/viewer18.md` 3절의 Chromium·Firefox 7종 조합 실측(`sandbox=""` `srcdoc`에서는 `blob:` 그림·`blob:` 스타일시트·인라인 `<style>`이 차단되고 `data:` 그림은 표시됨)을 근거로 `sandbox=""` 유지 방식(`data:` 그림 + 같은 출처 스타일)과 기본 뷰어 방식(`sandbox="allow-same-origin"` + `adoptedStyleSheets` + `blob:` 그림)을 정리했습니다.
  - 「검증」 절은 `docs/mission/corpus18.md`와 동시 진행 중인 `docs/mission/accept18.md`를 경로로만 가리켰습니다.
- `README.md`의 현재 판(`0.0.5`), 지원 형식(`xlsx`·`ods` 시트 탭 흐름 보기 동봉, `DOCENGINE_OFFICE_RENDERER=none`), 출력 네 가지(정본 `image_ref`, 패키지 `flow.html`·`flow.css`·흐름 보기 그림·`flow_images`·문서별 `view_signature`), 변환 서버와 배포(`/v1/health` 새 키, `0.0.5` 릴리스 노트 링크, 컨테이너 태그 `0.0.5`) 절을 갱신했습니다.

### 3.4 `0.0.5` 휠 빌드와 내용 확인(`b23897e`)

- 코드와 `README.md`가 확정된 커밋 `01770ca`를 `git archive 01770ca`로 별도 폴더(`data/mission18/release18/wheel-src-01770ca`)에 푼 뒤 `uv build --wheel --out-dir`로 `data/release/0.0.5/docengine-0.0.5-py3-none-any.whl`을 빌드했습니다(빌드 백엔드 `uv_build`).
- 빌드 결과를 `docs/release/0.0.5.md`의 「휠」 표에 기록했습니다(릴리스 노트는 휠에 포함되지 않으므로 이후 문서 커밋을 더해도 휠 해시는 변하지 않습니다).

| 항목 | 값 | 근거 |
|---|---|---|
| 기준 커밋 | `01770ca` | `git archive 01770ca` |
| 휠 파일 | `docengine-0.0.5-py3-none-any.whl` | `data/release/0.0.5/` |
| 휠 크기 | 1,482,163바이트 | `ls -la data/release/0.0.5/` |
| 휠 SHA-256 | `0d073e7c1cf613333f61541f0a0668214adf2a86d96d967b40f636bb46b081ca` | `sha256sum` 출력 |
| 휠 항목 수 / `src/` 누락 | 211개 항목 / `src/` 전체 177개·18차 변경 모듈 19개 중 누락 0건 | `python3 -m zipfile -l`(저장본: `data/mission18/release18/wheel_zipfile_list.txt`) |
| `viewer` 산출물 | 휠에 미포함(`pyproject.toml` `module-name = ["docengine", "docparse"]`, 0.0.4와 동일) | `zipfile` 목록 확인 |

- `120df55..01770ca`에서 바뀐 `src/` 모듈 19개(`engines/docx/blocks.py`, `engines/hwpx/{document,engine}.py`, `engines/odf/{blocks,engine}.py`, `engines/pptx/{engine,shapes}.py`, `engines/render/{__init__,backends,pages}.py`, `model/{__init__,types,versions}.py`, `package/__init__.py`, `server/{__init__,jobs,outputs,pool}.py`, `view/flow.py`)와 `docengine-0.0.5.dist-info/METADATA`가 모두 휠 안에 들어 있습니다.

### 3.5 공개 점검(`120df55..HEAD`)

- `public_check.py`와 `internal_names.py`를 `data/mission18/release18/`에 복사해 `REPO`를 이 worktree로 지정하고, 비교 대상 회사 자료 36개에 18차 요청서 원문 1개를 더해 총 37개 파일로 기준 커밋 `120df55`부터 이 문서(`git add -N` 포함)까지 점검했습니다.

| 점검 항목 | 원시 검출 | 실제 유출(판정) | 근거 |
|---|---|---|---|
| `public_check.py`: 절대 경로(`home`) | 2건 | 0건(이전 노드 커밋 메시지의 「절대 경로 미포함 확인」 검증 설명 문구 2줄이며 실제 절대 경로 없음) | `data/mission18/release18/public_check_report.json`(`home`) |
| `public_check.py`: 내부 백엔드 경로(`backend`)·깊은 상대 경로·호환 소스 줄 참조 | 각 0건 | 0건 | `public_check_report.json`(`backend`, `deep_relative`, `docparse_source`) |
| `public_check.py`: 32자 연속 문자열 겹침(`overlaps`) | 91건 | 0건(전부 공개 환경 변수·HTML/CSS·파이썬 타입 서명·저장소 파일 경로·실행 명령 등 공개 기술 문자열) | `public_check_report.json`(`overlaps` 전수 확인) |
| `public_check.py`: 16진 해시 겹침(`company_hex`) | 72건 | 0건(전부 공개 0.0.4 커밋 SHA `120df55` 66건과 0.0.3 공개 OCR 모델 SHA-256 앞 8자리 `92f0b778` 6건) | `public_check_report.json`(`company_hex` 전수 확인) |
| `internal_names.py`: 새로 들어온 회사 자료 식별자 | 7건 | 0건(전부 0.0.5 공개 API·파일명 7개: `DOCENGINE_OFFICE_RENDERER`, `Element.image_ref`, `element.image_ref`, `flow_images`, `image_ref`, `office_renderer`, `serialize.py`) | `data/mission18/release18/internal_names_report.txt` |
| `internal_names.py`: 새로 들어온 비공개(`_` 시작) 이름 | 0건 | 0건 | `internal_names_report.txt`(회사 자료 밑줄 시작 이름 61개 대비) |
| `git diff 120df55..HEAD`·커밋 메시지 내 사내 서비스 이름·요청서 파일명 | 0건 | 0건 | 정규식 스캔 |
| 릴리스 문서(`README.md`, `docs/release/0.0.5.md`, `CHANGELOG.md` 0.0.5 항목) 내 계약 번호·노드 이름 | 0건 | 0건 | 정규식 스캔(`CHANGELOG.md` 기존 스키마 1.2 절의 `docs/mission/image18.md` 링크 제외) |

- 참고로 저장소 전체 `git grep`에서는 `120df55` 이전부터 있던 과거 문서·호환 계층 파일에서 사내 서비스 이름(`git grep -i`, 54개 파일 286줄)과 절대 경로(21개 파일 72줄)가 검색되지만, 18차 변경 범위(`120df55..HEAD`)에서 새로 들어온 항목은 0건입니다.

### 3.6 공통 확인 명령(`check`)

- `uv sync --all-extras --python 3.12`로 환경을 맞춘 뒤 `TMPDIR=<worktree>/data/tmp`와 공통 환경 변수를 주고 7개 적합성 시험 파일을 실행했습니다.
- 실행 결과(`data/mission18/release18/check.out`): `93 passed, 1 warning in 46.64s`(경고 1건은 Starlette `TestClient`의 `httpx` 지원 중단 안내).

### 3.7 검토 라운드 1 지적 반영

- **`doc`·`ppt`·`xls` 쪽 조판 실패 서술 정정(serious)**: `docs/release/0.0.5.md`, `docs/spec/package.md`, `docs/ops/README.md`에서 `doc`·`ppt`·`xls`는 LibreOffice가 없거나 꺼졌거나 OOXML 변환 자체가 실패할 때만 `MISSING_COMPONENT` 오류로 끝나고, 변환 뒤 쪽 조판만 실패해 0쪽이 되면 다른 오피스 문서와 같이 `RENDER_DEGRADED` 흐름 보기(`flow.html`·`flow.css`, `pm1:vo1:fl2`)가 된다는 사실로 고쳤습니다.
- **기본 뷰어 복호화·`gzip` 구분(ordinary)**: `CHANGELOG.md`와 `docs/release/0.0.5.md`에서 AES-256-GCM 복호화는 기존 기능이고 0.0.5에서 새로 추가된 것이 `package_encoding=gzip` 해제와 `gzip`·암호화 병용 패키지 지원임을 분명히 적었습니다.
- **기타 정정(minor)**: `docs/release/0.0.5.md`에서 `naturalWidth=0`을 `blob:` 그림 괄호로 한정하고, 본 문서의 `company_hex` 건수(`72건`)와 `git grep -i` 사내 서비스 이름 건수(`54개 파일 286줄`)를 실제 출력과 일치시켰습니다.

## 4. 확인하지 못한 것

- 전체 `pytest`는 지시 범위 밖이므로 실행하지 않았습니다.
- `docs/mission/accept18.md`는 같은 시각 병렬로 진행 중이며 아직 `develop`에 병합되지 않았으므로 내용을 확인하지 않았고, `docs/release/0.0.5.md`의 「검증」 절에 경로만 적었습니다.
