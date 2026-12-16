# 회사 기계에서 docparse 0.4.0과 대조하는 절차

이 문서는 docparse 0.4.0이 설치된 회사 기계에서 호환 계층 `docparse`(이 저장소의 `src/docparse/`)를 대조하는 순서를 적는다. 호환 계층은 사내 서비스 agent-w가 의존 판만 바꿔 docengine으로 넘어가게 하려고, docparse와 같은 import 경로로 설치되는 패키지다. 개발 기계에는 docparse 0.4.0과 agent-w 소스가 없다. 그래서 시그니처와 출력 형식은 아직 대조하지 못했고, 이 절차로 대조에 필요한 자료를 가져온다. 이름마다의 대응과 확인하지 못한 것은 `docs/compat/mapping.md`에 있다.

가져올 것은 두 가지다.

1. 추출 JSON: docparse 0.4.0의 부록 B 이름 30개에 대한 시그니처, 데이터 클래스·enum 필드, 상수(`OUTPUT_VERSION`, `REA_LAYOUT_FORMAT`)를 담은 파일 하나.
2. agent-w 시험 결과: agent-w backend 시험을 docparse 대신 호환 계층으로 돌린 결과(REQ-CMP-005). 맨 아래 양식으로 적는다.

이 절차는 회사 기계가 GitHub의 이 저장소와 파이썬 패키지 색인(PyPI)에 닿는다고 전제한다. 사내 문서의 글, 파일 경로, 고객 자료는 가져오지 않는다. 추출 스크립트는 허용한 모양만 내보내고, 어떤 객체의 repr·str도 JSON에 쓰지 않는다. 허용한 모양은 다음과 같다.

- 형 이름과 모듈 이름: 영문자·숫자·밑줄·점·줄표만으로 된 것. 그 밖의 문자가 있으면 `<생략>`으로 적는다.
- 값: `None`, 참·거짓, 정수, 유한한 실수, 그리고 32자 이하이면서 영문자·숫자·밑줄·점·줄표만으로 된 문자열. 그 밖의 값(긴 문자열, 경로, tuple·dict·데이터 클래스 인스턴스, 함수 등)은 `{"type": "tuple"}`처럼 형 이름만 적는다.
- dict 키: 위 문자열 조건을 통과한 것만 적고, 나머지는 `<키 생략>`과 개수만 적는다.
- 표본 출력의 문자열 값은 `"str"`로만 적는다. 예외는 `source_paragraph` 계열 값으로, 숫자를 `9`, 글자를 `a`로 바꾼 모양을 적는다. 모양은 32자 이하이고 `a`, `9`와 구분 부호 `:` `#` `_` `.` `-`만으로 되어 있을 때만 남긴다(예: `a9:99`). 경로 구분자나 공백이 든 모양은 `<생략>`으로 적는다.
- 표본 출력의 namedtuple은 형 이름과, 위 문자열 조건을 통과한 필드 이름별 모양을 적는다. 조건을 통과하지 못한 필드는 `<키 생략>`과 개수만 적는다.
- 마지막 방어선: JSON을 쓰기 직전에 모든 문자열과 키를 검사한다. 경로 구분자(`/`, `\`)가 든 문자열, 그리고 홈 폴더·사용자 이름·호스트 이름(그 첫 마디 포함)이 든 문자열과 키를 `<생략>`으로 바꾼다. 바꾼 개수는 표준 오류에 출력한다.

## 1. 저장소 내려받기와 환경 준비

```bash
git clone https://github.com/honeyuheony/docengine docengine
cd docengine
git switch main   # 호환 계층이 main에 합쳐지기 전이면 mission/compat-skeleton
uv sync --all-extras
uv run python tools/check_compat.py names
```

- hwp 읽기·조판 코드는 docengine 안에 있다(rea-hwp 0.2.22에서 옮김). `uv sync`는 `hwp` extras의 olefile·cryptography를 PyPI에서 받을 뿐 다른 git 저장소를 받지 않는다.
- docengine은 Python 3.12 이상이 필요하다. 판을 정하려면 `uv sync --all-extras --python 3.12`처럼 `--python`을 준다. 그러면 uv가 그 판으로 `.venv`를 다시 만들고, 그 뒤의 `uv run`은 같은 `.venv`를 쓴다.
- 마지막 명령은 `통과 31, 결함 0`과 종료 코드 0을 내야 한다. 호환 계층이 부록 B의 이름을 모두 제공한다는 뜻이다.

## 2. 추출 스크립트 실행

추출은 docparse 0.4.0이 설치된 파이썬으로 한다. docengine 가상환경(`uv run`)으로 돌리면 호환 계층 자신을 뽑게 되므로 쓰지 않는다. `tools/extract_docparse_contract.py`는 표준 라이브러리만 쓰고 Python 3.10 이상에서 돈다. 이 파일 하나만 그 환경으로 옮겨도 된다.

```bash
# agent-w나 docparse 0.4.0을 쓰는 가상환경의 파이썬
DOCPARSE_PY=/path/to/docparse-venv/bin/python
$DOCPARSE_PY -c "import importlib.metadata as m; print(m.version('docparse'))"   # 0.4.0이어야 한다
$DOCPARSE_PY -I tools/extract_docparse_contract.py --out docparse-0.4.0-contract.json
# 출력 구조까지 뽑으려면 hwp 표본 하나를 준다(공개 문서를 권한다)
$DOCPARSE_PY -I tools/extract_docparse_contract.py --out docparse-0.4.0-contract.json --sample /path/to/sample.hwp
```

- 스크립트는 `이름 30개, 없음 M개, 오류 E개`를 출력한다. `없음`은 import하거나 가져올 때 ImportError 계열이 났거나 이름이 없는 것이고, `오류`는 그 밖의 예외(RuntimeError 등)가 난 것이다. 0이 아니면 그 이름과 괄호 안의 오류 형을 양식에 적는다. 30개를 모두 읽지 못하면 JSON은 남기되 종료 코드 1로 끝난다(docparse가 없는 파이썬으로 실행했다는 뜻이다).
- 예상하지 못한 오류로 JSON을 쓰지 못하면 traceback 대신 「추출이 예상하지 못한 오류 …로 끝났습니다」와 오류 형 이름만 출력하고 종료 코드 3으로 끝난다. `--sample`로 준 파일이 없으면 종료 코드 2다.
- 스크립트가 오류로 끝나면 화면 출력을 그대로 붙여 오지 말고 오류 형 이름만 적어 온다. docparse가 내는 경고나 로그에는 사내 경로가 섞일 수 있다.
- `--sample`을 주었는데 docparse나 그 하위 모듈 일부가 없으면, 그 모듈의 호출만 건너뛰고 JSON의 `sample.missing_modules`에 모듈 이름과 오류 형을 적는다.
- import 실패, 모듈 `__getattr__`가 늦게 낸 오류, 시그니처 실패, 후보 호출 실패는 오류 형 이름만 적는다(파이썬 오류 문구에는 절대 경로가 들어가기 때문이다). 이름 항목은 `{"kind": "missing" 또는 "error", "error": "형 이름"}` 모양이 된다.
- 이름마다 `names` 항목에 종류(`function`, `class`, `dataclass`, `enum`, `exception`, `constant`, `missing`, `error`)를 적는다. 시그니처는 매개변수마다 `name`, `kind`, `annotation`, `has_default`, `default`로 적고 반환 형은 `return`에 적는다. 형은 `{"origin": "Union", "args": ["str", "int"]}`처럼 형 이름을 나눠 적는다. 데이터 클래스는 `fields`(이름·형·기본값 유무)를, enum은 `members`(이름과 허용 모양의 값)를 적는다.
- JSON의 `docparse_version`이 `"0.4.0"`인지 확인한다. `null`이면 docparse가 아닌 다른 패키지를 읽었다는 뜻이다.
- JSON의 `python` 값을 양식에 적는다. 3절의 대조는 문자열이 아니라 위 구조를 비교하므로 파이썬 판의 표기 차이에 덜 흔들리지만, 같은 부 판(예: 3.12)을 1절의 `--python`으로 고르면 더 확실하다.
- `--sample`을 주면 스크립트가 `source_kind_of`, `build_document`, `chunk_document`, `write_okf`, `render_text`, `read_table_grid`, `build_rea_layout`, `render_rea_page_html`, `read_hwp_view`, `extractor_for`, `read_grade_signals`, `read_table_shapes`를 불러 본다. 후보 인자는 docparse 0.4.0 계약 시그니처(예: `read_hwp_view(path, image_dir)`, `render_text(document.elements)`, `write_okf(chunks, out_dir)`, `render_rea_page_html(layout, image_url=…)`)를 먼저 쓰고, 옛 후보를 뒤에 둔다. `chunk_document(document, text_style='plain')`도 따로 부른다. 어떤 호출이 성공했는지는 `sample.calls`, 출력 구조는 `sample.shapes`에 적힌다. 반환값은 키 이름과 형으로만 적고, 글(평문 청크, `render_text`, `write_okf` 파일 본문)은 줄 수와 줄마다의 표지 문자(`|`, `#`, `*`, `-`, `>`, `$`, 탭)만 적는다. `write_okf` 파일은 수, 확장자, 머리말 키 이름만 적는다. 실패한 후보는 예외 형만 적는다.
- 예외 클래스는 클래스 속성 `code`를 허용 모양으로 적고(없으면 `{"absent": true}`), 데이터 클래스는 `frozen` 여부를 적는다.

반출 전에 JSON을 열어 확인한다. 스크립트가 이미 걸렀더라도 아래를 `grep -n`으로 한 번 더 찾아 하나도 없어야 한다. 표준 오류에 「값 N개를 <생략>으로 바꿨습니다」가 나왔다면 어느 자리가 `<생략>`이 되었는지도 본다.

- 표본 문서 제목이나 본문의 일부
- 경로 구분자 `/`와 `\`: 허용 모양에는 들어가지 않으므로 JSON 값과 키에 하나도 없어야 한다
- 회사 기계의 사용자 이름(`whoami` 결과)과 홈 폴더 이름
- 사내 호스트 이름과 도메인(`hostname` 결과, 사내 저장소·서버 주소)
- 사내 프로젝트·팀 이름처럼 영문자·숫자만으로 된 짧은 고유 이름: 허용 모양의 문자열 값으로 남을 수 있으므로 `"value":` 항목을 살펴본다
- 32자 이하 영문자·숫자·점·줄표 문자열은 값뿐 아니라 dict 키와 `module_all` 이름으로도 남는다. 사내 호스트 이름·사람 이름·프로젝트 이름이 키나 이름에 없는지 본다

## 3. 결과 JSON을 전달하는 방법

이 저장소는 공개 저장소다. 추출 JSON에는 docparse 0.4.0 내부 시그니처가 들어 있으므로 저장소에 커밋하거나 push하지 않는다. 사용자가 JSON 파일을 이 저장소의 작업 session에 직접 전달한다. 작업 session은 그 파일을 저장소 밖(예: session의 임시 폴더)에 두고 시그니처 차이를 본다.

```bash
uv run python tools/check_compat.py signatures --reference-json /저장소/밖/docparse-0.4.0-contract.json
```

- 종료 코드 0은 차이 없음, 1은 차이 있음, 2는 검사불가다. 출력 첫 줄은 `통과 N, 결함 M, 검사불가 K`이고, 차이가 난 이름마다 `이름 부분: 기준 … / 실제 …`를 출력한다. 부분은 `kind`, `parameters`(매개변수 이름·kind·has_default·형), `return`, `fields`, `members`(enum 구성원 이름)다. 기본값 자체는 비교하지 않는다.
- 기준에서 `missing`이나 `error`인 이름(docparse 0.4.0에서 읽지 못한 이름)은 검사불가로 세고 `기준에 없음:`으로 출력한다.
- check_compat은 `bases`(상위 클래스), `defined_in`(정의 모듈), 매개변수 기본값의 값, enum 구성원의 값, 클래스의 공개 `methods`, 예외의 `code`, 데이터 클래스의 `frozen`도 비교한다. 기준 JSON에 그 부분이 없으면(옛 형식) 그 부분은 비교하지 않는다.
- 출력 구조는 `uv run python tools/check_compat.py shapes --reference-json <회사 추출 JSON> --actual-json <호환 계층 추출 JSON>`으로 비교한다. 호환 계층 추출 JSON은 이 저장소에서 `uv run python -I tools/extract_docparse_contract.py --out <파일> --sample <공개 hwp>`로 뽑는다. 두 쪽 호출이 모두 성공한 항목만 「데이터 클래스.필드」 위치마다 비교하며, 표본 문서가 다르면 생기는 차이가 있으므로 출력을 읽고 판단한다.
- 지금 호환 계층은 계약을 확인하지 못한 이름을 `(*args, **kwargs)`로 두었으므로 차이가 많이 나는 것이 정상이다. 차이 목록이 다음 작업의 입력이다.
- `--reference-json`에는 파일 경로와 JSON 문자열을 모두 줄 수 있다. 어느 쪽이든 추출 JSON 모양(`names`가 있는 것)이어야 한다. 파일이 없거나 JSON이 깨졌거나 `names`가 없으면 「검사불가: 기준 계약을 읽지 못했습니다(이유)」를 출력하고 종료 코드 2로 끝난다.

## 4. 호환 계층으로 agent-w 시험 돌리기(REQ-CMP-005)

agent-w backend 시험을, docparse 0.4.0을 빼고 호환 계층을 넣은 환경에서 돌린다. agent-w 저장소는 바꾸지 않는다. docengine wheel은 Python 3.12 이상을 요구하므로(`Requires-Python >=3.12`) agent-w 가상환경도 3.12 이상이어야 한다.

```bash
# docengine 저장소에서 wheel을 만든다. docengine과 docparse 호환 계층이 한 wheel에 들어 있다.
uv build --wheel --out-dir dist

# agent-w의 backend 가상환경을 하나 복제하거나 새로 만든 뒤(원래 환경은 그대로 둔다)
pip uninstall -y docparse
pip install "dist/docengine-0.0.2-py3-none-any.whl[hwp]"   # hwp extras(olefile·cryptography)는 PyPI에서 받는다
python -c "import docparse, docengine; print(docparse.__file__)"   # 경로가 site-packages/docparse 아래여야 한다
pip show docparse || true   # 「not found」가 나와야 한다(docparse 배포물이 남아 있지 않다는 뜻)
python -c "import docparse, importlib.metadata as m; print(m.version('docparse'), docparse.engine_version())"   # 0.4.0과 docengine 판(docparse 판은 import 때 호환 계층이 등록한다)

# agent-w backend 시험(agent-w 저장소의 시험 명령을 그대로 쓴다)
cd /path/to/agent-w/backend
python -m pytest -q -rf 2>&1 | tee /tmp/agent-w-compat.txt
```

- docengine은 문서를 별도 작업 프로세스에서 읽는다. 리눅스·macOS에서는 그 프로세스가 호출한 스크립트를 다시 읽지 않으므로 `build_document`를 모듈 최상위에서 불러도 된다. Windows에서 돌리거나 스크립트에 정의한 함수·클래스를 엔진에 넘기면 호출을 `if __name__ == "__main__":` 아래에 둔다(저장소 README 「읽는 형식」 절의 엔진 프로세스 문단). agent-w 시험이 「엔진 프로세스가 시작하지 못하고」로 시작하는 `ENGINE_CRASH`로 실패하면 원인을 「spawn」으로 분류한다.
- 동작을 확인하지 못한 이름은 부르면 로거 `docparse.extractors.hwp.extract`에 WARNING을 남긴 뒤 `docparse._gap.CompatGapError`(「docparse 호환 계층은 …의 동작을 아직 정하지 않았습니다」)를 낸다. 이 오류로 실패한 시험은 따로 센다.
- 비교를 위해 같은 시험을 docparse 0.4.0 환경에서도 한 번 돌려, 원래부터 실패하던 시험을 뺀다.

## 5. 결과를 적어 올 양식

아래를 채워 가져온다. 시험 이름과 오류 형은 적되, 문서 글이나 사내 경로가 들어간 오류 메시지는 지운다.

```text
[환경]
- 날짜:
- docengine 커밋(git rev-parse --short HEAD):
- 추출에 쓴 파이썬 판(JSON의 python):
- docparse 판(JSON의 docparse_version):
- 추출 JSON: 작업 session에 직접 전달함(커밋하지 않음)
- --sample 사용 여부(공개 문서인지):

[추출]
- 스크립트 출력 한 줄(이름 30개, 없음 M개, 오류 E개):
- 없음·오류로 나온 이름과 오류 형:
- 스크립트가 오류로 끝났다면 종료 코드와 오류 형 이름(화면 출력은 붙이지 않음):
- 표준 오류의 「<생략>으로 바꿨습니다」 개수(없으면 0):
- 반출 전 확인(문서 글·경로 구분자·사용자 이름·호스트 이름·사내 고유 이름, 값·dict 키·module_all 이름): 모두 0건인지

[시그니처 대조] check_compat.py signatures 출력
- 종료 코드:
- 통과 / 결함 / 검사불가 수:

[agent-w backend 시험]
- docparse 0.4.0 환경: 통과 / 실패 / 오류 / 건너뜀
- 호환 계층 환경:      통과 / 실패 / 오류 / 건너뜀
- 호환 계층에서만 실패한 시험, 원인별 수:
  - CompatGapError(이름별 수):
  - TypeError 등 시그니처 차이:
  - 출력 값·형식 차이(기대값 비교 실패):
  - 그 밖:
- 실패한 시험 이름 목록(원인 표시):

[메모]
- 막힌 단계와 이유:
```
