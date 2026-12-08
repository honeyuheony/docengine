# mission-3 chromium12 노드: 고정 판 대신 설치된 chromium 찾기

점수판과 시험은 playwright의 chromium 머리 없는 판(headless shell, 화면 없이 도는 chromium) 1243의 경로를 코드에 고정해 썼다. 2026-12-07에 저장소 밖 다른 playwright 설치가 개발 기계에서 1243을 지운 뒤로, `DOCENGINE_CHROMIUM`을 주지 않으면 브라우저 시험 일부는 건너뛰고 일부는 실패했으며, 뷰어 인수 시험 20건이 모두 실패했고 H1 bench의 잉크 채점(TH-14)도 깨졌다(`docs/mission/together11.md` 「측정 환경」). 이 노드는 고정 경로를 없애고, 파이썬 점수판·시험과 뷰어 인수 시험(JS)이 같은 규칙으로 실행 파일을 고르게 했다. 출발 커밋은 907be60이고, 패키지와 의존성은 바꾸지 않았다. 측정 출력은 저장소에 넣지 않는 `data/bench/chromium12/`에 있다.

1라운드 검토(Gemini)는 실패였다. 리눅스 arm64의 실행 파일 위치를 playwright-core 1.64.1 브라우저 목록(registry)과 다르게 적었고, 실행 권한 없는 파일과 유니코드 숫자 폴더를 잘못 다뤘으며, 뷰어 시험이 모듈을 읽을 때 uv를 불렀다. 37a5296에서 넷을 고쳤고, 아래 절은 고친 뒤의 내용이다. 무엇이 틀렸고 어떻게 확인했는지는 「1라운드 검토 반영」에 있다.

## 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| c1: 고정 판 경로를 쓰던 곳이 모두 환경 변수, 설치된 가장 높은 판, 없음 순서의 같은 규칙을 쓰고 규칙마다 시험이 있다 | 고정 경로를 쓰던 파이썬 네 곳이 `docengine.bench.chromium.chromium_executable()`을 부르고, 뷰어 인수 시험(JS)은 `python -m docengine.bench.chromium`이 찍는 경로를 받는다. 규칙 시험 25건이 있고, 규칙을 하나씩 일부러 깬 변이 17개를 모두 시험이 잡았다 | 아래 「고친 곳」「규칙」「시험」 |
| c2: DOCENGINE_CHROMIUM 없이 전체 pytest와 뷰어 인수 시험이 통과하고 ruff·mypy가 통과한다 | 37a5296에서 전체 pytest 3,067 통과·실패 0·건너뜀 0, 뷰어 인수 시험 20 통과, ruff·mypy 통과 | `data/bench/chromium12/pytest-full-r1.txt`, `viewer-acceptance-r1.txt` |

## 고친 곳

`grep -rn "1243\|chromium_headless_shell\|ms-playwright"`와 `DOCENGINE_CHROMIUM` 검색으로 찾은 곳이다.

| 위치 | 전 | 후 |
|---|---|---|
| `src/docengine/bench/browser.py` | `DEFAULT_CHROMIUM`(1243 고정)과 `os.environ.get("DOCENGINE_CHROMIUM", …)` | `chromium_executable()` |
| `src/docengine/bench/perf.py` `chromium_path` | 위 상수를 가져와 같은 식 | `chromium_executable()`. `docs/specs/night-a05/check_stream.py`는 이 함수를 그대로 쓴다 |
| `tests/external_inputs.py` `missing_browser` | 위 상수와 `or` 식 | `chromium_executable()`. 실행 파일이 없을 때의 건너뜀 사유 문구는 그대로다 |
| `tests/unit/test_review_browser.py` | 위 상수와 `or` 식 | `chromium_executable()` |
| `viewer/tests/viewer.test.mjs` | `DOCENGINE_CHROMIUM ?? <1243 경로>` | `before()`에서 `viewer/tests/chromium.mjs`의 `chromiumExecutable()`을 부른다. 이 함수는 `DOCENGINE_CHROMIUM`이 있으면 그 값을, 없으면 `uv run python -m docengine.bench.chromium`의 출력을 쓴다 |
| `README.md` 시험 절 | playwright chromium이 없으면 건너뛴다는 말만 있었다 | 고르는 규칙, 없을 때의 처리, 받는 명령을 적었다 |

`HANDOFF.md`와 지난 기록(`docs/mission/together11.md` 등)의 1243 언급은 그때 사실을 적은 글이라 고치지 않았다. 뷰어 인수 시험의 Firefox 경로(`firefox-1555`, `DOCENGINE_FIREFOX`)도 고정 판이지만 이 노드의 범위(chromium) 밖이라 그대로 두었다.

## 규칙

`src/docengine/bench/chromium.py`가 아래 차례로 고른다. 표준 라이브러리만 쓰므로 playwright·pymupdf를 import하지 않고 부를 수 있다.

1. `DOCENGINE_CHROMIUM`이 비어 있지 않으면 그 경로를 쓴다. 빈 문자열은 주지 않은 것으로 본다. 전에는 파이썬 두 곳이 빈 문자열을 현재 폴더 경로로, 뷰어 시험이 빈 경로로 받아 서로 달랐다.
2. playwright 브라우저 폴더에서 `chromium_headless_shell-<판 번호>` 폴더를 판 번호(정수) 내림차순으로 보고, 실행할 수 있는 파일이 있는 첫 판을 쓴다.
   - 판 번호는 ASCII 숫자만 받는다. `str.isdigit()`는 `²`나 아라비아·인도 숫자 `١٣٠٠`도 참으로 보므로, 전에는 `²`에서 `int()`가 `ValueError`를 냈고 `١٣٠٠`은 판 1300으로 읽었다.
   - 실행할 수 있는지는 `os.access(…, os.X_OK)`로 본다. 윈도에는 실행 권한 비트가 없어 파일이 있는지만 본다. 전에는 파일이 있는지만 봐서 실행 권한 없는 상위 판의 파일을 골랐다.
   - 브라우저 폴더는 playwright-core 1.64.1 브라우저 목록과 같게 정한다. `PLAYWRIGHT_BROWSERS_PATH`가 있으면 그 폴더, 없으면 리눅스는 `$XDG_CACHE_HOME` 또는 `~/.cache`, macOS는 `~/Library/Caches`, 윈도는 `%LOCALAPPDATA%` 또는 `~/AppData/Local` 아래 `ms-playwright`다.
   - 판 폴더 안 실행 파일 위치는 같은 목록의 chromium-headless-shell 플랫폼 표를 옮겼다. 설치된 `viewer/node_modules/playwright-core/lib/coreBundle.js` 34177~34184행과 저장소 가상환경의 playwright 드라이버에 든 같은 파일의 같은 행이 같고, 다섯 줄을 한 줄씩 맞대 확인했다.

     | 플랫폼 | 판 폴더 안 위치 |
     |---|---|
     | linux-x64 | `chrome-headless-shell-linux64/chrome-headless-shell` |
     | linux-arm64 | `chrome-headless-shell-linux-arm64/chrome-headless-shell` |
     | mac-x64 | `chrome-headless-shell-mac-x64/chrome-headless-shell` |
     | mac-arm64 | `chrome-headless-shell-mac-arm64/chrome-headless-shell` |
     | win-x64 | `chrome-headless-shell-win64/chrome-headless-shell.exe` |

   - 화면이 있는 `chromium-<판>` 폴더는 고르지 않는다.
3. 둘 다 없으면 찾아본 위치를 드러내는 없는 경로(`<브라우저 폴더>/chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell`)를 돌려준다. 호출하는 쪽은 전처럼 `is_file()`이 거짓인 경로로 처리한다. `browser` 표시가 있는 파이썬 브라우저 시험은 그 경로를 사유에 넣어 건너뛰고, perf는 뷰어 측정(TH-51)을 검사불가로 남기는 사유를 적으며, 점수판의 `Browser`는 playwright 브라우저 실행(launch) 오류를 내서 잉크 채점 문서가 검사불가가 된다. `PLAYWRIGHT_BROWSERS_PATH=0`(playwright 패키지 안에 브라우저를 둔 설치)은 그 위치를 찾지 않고 3으로 간다.

뷰어 인수 시험은 모듈을 읽을 때가 아니라 `before()`에서 브라우저를 띄우기 직전에 경로를 정한다. `DOCENGINE_CHROMIUM`이 비어 있지 않으면 uv를 부르지 않는다. uv가 없거나 `uv run`이 실패하거나 아무것도 찍지 않으면 `chromium-not-found (…: <원인>)`이라는 없는 경로를 쓰므로, 파이썬 규칙이 찾지 못했을 때처럼 launch가 그 경로와 원인을 담아 실패한다. 뷰어 인수 시험은 전처럼 건너뛰지 않는다.

개발 기계에서 `DOCENGINE_CHROMIUM` 없이 고른 경로는 `chromium_headless_shell-1248`의 실행 파일이다(`uv run python -m docengine.bench.chromium`). 이 판은 저장소 가상환경의 playwright 1.64.1이 받는 판이며, `uv run playwright install --dry-run chromium`의 설치 위치에 `chromium_headless_shell-1248`이 나온다.

## 시험

시험 파일 `tests/bench/test_chromium.py`에 25건(매개변수 포함)이 있다. 0662bf9에서 16건을 넣었고 37a5296에서 리눅스 arm64 배치를 바로잡고 9건을 더했다. 판 폴더는 시험의 임시 폴더에 가짜로 만들고, 실행 파일은 따로 정하지 않으면 권한 0755로 만든다. 기존 시험의 단언·기댓값·매개변수는 바꾸지 않았고, 건너뛰기 표시도 새로 넣지 않았다. 뷰어 쪽 네 건은 이 저장소의 관례대로 `viewer_npm` 표시를 달아 node와 `viewer/node_modules`가 없을 때만 건너뛴다.

| 시험 | 확인하는 규칙 |
|---|---|
| `test_environment_variable_wins_over_installed_versions` | 설치된 판이 있어도 `DOCENGINE_CHROMIUM`을 쓴다 |
| `test_empty_environment_variable_falls_back_to_installed_version` | 빈 `DOCENGINE_CHROMIUM`은 설치된 판으로 넘어간다 |
| `test_highest_version_with_executable_is_chosen` | 999·1243·1248(실행 파일 있음), 1300(실행 파일 없음), `beta`, 화면 있는 `chromium-1400` 가운데 1248을 고른다 |
| `test_executable_layout_of_every_playwright_platform_is_found` 5건 | 위 플랫폼 표의 다섯 배치를 각각 찾는다 |
| `test_higher_version_without_execute_permission_is_skipped` | 1250의 권한 0644 파일보다 1248의 실행 파일을 고른다 |
| `test_windows_executable_needs_no_permission_bit` | 윈도에서는 권한 0644인 `.exe`도 고른다 |
| `test_non_ascii_digit_folder_is_not_a_version` 2건 | `²`·`١٣٠٠` 폴더를 판으로 보지 않고 1248을 고른다 |
| `test_nothing_installed_gives_missing_path_naming_the_searched_folder` | 실행 파일이 없는 판만 있으면 찾아본 위치를 담은 없는 경로를 돌려준다 |
| `test_missing_browsers_folder_gives_missing_path` | 브라우저 폴더 자체가 없을 때도 같다 |
| `test_browsers_inside_playwright_package_are_not_searched` | `PLAYWRIGHT_BROWSERS_PATH=0`이면 찾지 않는다 |
| `test_default_browsers_folder_follows_platform_variable` 2건 | 리눅스 `XDG_CACHE_HOME`, 윈도 `LOCALAPPDATA` |
| `test_default_browsers_folder_under_home` 3건 | 변수가 없을 때 리눅스·macOS·윈도의 홈 아래 폴더 |
| `test_module_command_prints_the_same_path_for_the_viewer_test` | `python -m docengine.bench.chromium`이 함수와 같은 경로를 찍는다 |
| `test_viewer_test_module_loads_without_uv` | node만 있고 uv가 없는 PATH에서 `viewer.test.mjs`를 읽어도 실패하지 않는다(시험 이름 필터로 시험은 돌리지 않는다) |
| `test_viewer_uses_environment_variable_without_calling_uv` | uv가 없어도 `DOCENGINE_CHROMIUM`을 그대로 돌려준다 |
| `test_viewer_without_uv_gets_a_missing_path` | uv가 없으면 `chromium-not-found`로 시작하는 없는 경로를 돌려준다 |
| `test_viewer_asks_the_python_rule_through_uv` | uv가 있으면 가짜 브라우저 폴더에서 파이썬 규칙과 같은 1248을 받는다 |

새 모듈이 없던 출발 커밋에서는 처음 16건이 import 단계에서 멈추므로, 규칙이 옳은 값을 가려내는지는 변이로 확인했다. 아래 앞 아홉 줄은 0662bf9 때 `chromium.py`를 한 곳씩 바꿔 돌린 결과이고, 뒤 여덟 줄은 37a5296 때 `chromium.py`·`chromium.mjs`·`viewer.test.mjs`를 한 곳씩 바꿔 돌린 결과다(`data/bench/chromium12/mutations-round1.txt`). 변이마다 시험을 돌리고 원래 파일로 되돌렸다.

| 변이 | 실패한 시험 |
|---|---|
| 환경 변수를 무시 | `test_environment_variable_wins_over_installed_versions` |
| 판 번호를 문자열로 비교 | `test_highest_version_with_executable_is_chosen`(999를 고름) |
| 가장 낮은 판을 고름 | `test_highest_version_with_executable_is_chosen` |
| 실행 파일이 있는지 보지 않음 | 가장 높은 판 1건, 플랫폼 배치 4건, 없을 때 1건 |
| 리눅스 arm64 배치를 뺌(0662bf9 때의 틀린 배치 `chrome-linux/headless_shell`) | 그 배치 1건 |
| 빈 환경 변수를 설정으로 봄 | `test_empty_environment_variable_falls_back_to_installed_version` |
| `PLAYWRIGHT_BROWSERS_PATH=0`을 경로로 봄 | `test_browsers_inside_playwright_package_are_not_searched` |
| `XDG_CACHE_HOME`을 무시 | 플랫폼 변수 시험의 리눅스 1건 |
| 모듈 명령이 다른 경로를 찍음 | `test_module_command_prints_the_same_path_for_the_viewer_test` |
| 리눅스 arm64 배치를 뺌(37a5296의 바른 배치) | 플랫폼 배치 `linux-arm64` 1건 |
| 실행 권한을 보지 않음 | `test_higher_version_without_execute_permission_is_skipped` |
| 윈도에서도 실행 권한을 봄 | `test_windows_executable_needs_no_permission_bit` |
| ASCII 검사를 뺌 | `test_non_ascii_digit_folder_is_not_a_version` 2건 |
| JS가 `DOCENGINE_CHROMIUM`을 무시 | `test_viewer_uses_environment_variable_without_calling_uv` |
| JS가 uv 실패를 그대로 올림 | `test_viewer_without_uv_gets_a_missing_path` |
| JS가 다른 모듈(`docengine.bench.perf`)을 부름 | `test_viewer_asks_the_python_rule_through_uv` |
| 뷰어 시험 모듈 최상위에서 uv를 부름(6509587 방식) | `test_viewer_test_module_loads_without_uv` |

0662bf9 때 처음 돌린 변이 묶음에서는 문자열 비교 변이가 환경 변수 시험까지 실패하게 한 것처럼 보였다. 바로 앞 변이와 소스 크기가 같고 고친 시각이 같은 1초 안이어서, 파이썬이 앞 변이의 바이트코드 캐시를 다시 썼기 때문이다. 그 변이만 다시 돌려 위 표의 결과를 얻었다. 37a5296 때는 `PYTHONDONTWRITEBYTECODE=1`로 돌려 이 문제를 피했다.

실제 설치로도 확인했다. 출발 커밋 907be60의 `git archive` 사본을 `PYTHONPATH`로 돌리면 `DOCENGINE_CHROMIUM` 없이 `tests/bench/test_browser.py` 2건이 1243 실행 파일이 없다는 사유로 건너뛰고 `tests/acceptance/test_req_view_012_text_layer_boxes.py` 1건이 launch 오류로 실패했다(1 failed, 2 skipped). 같은 시험에 `test_browser_launch_failure.py`를 더해 0662bf9 코드로 돌리면 4건이 통과한다.

## 1라운드 검토 반영

검토 원문의 지적과 반영 결과다. 고치기 전 6509587 코드에 새 시험을 얹어 돌리면 25건 가운데 8건이 실패했다(`data/bench/chromium12/new-tests-at-6509587.txt`). 37a5296에서는 25건이 모두 통과한다.

| 지적 | 6509587에서 새 시험의 결과 | 37a5296 |
|---|---|---|
| linux-arm64 위치가 registry와 다름(`chrome-linux/headless_shell`이라고 적었으나 실제는 `chrome-headless-shell-linux-arm64/chrome-headless-shell`) | `linux-arm64` 배치 시험이 찾아본 위치의 없는 경로를 받아 실패 | 표를 registry와 한 줄씩 맞춤. 나머지 네 플랫폼은 원래 맞았다 |
| 실행 권한 없는 상위 판의 파일을 고름 | 0644 시험이 1250을 받아 실패 | `os.access(…, os.X_OK)`, 윈도는 파일만 |
| 유니코드 숫자 폴더 | `²`는 `ValueError`, `١٣٠٠`은 그 폴더를 골라 실패 | ASCII 숫자만 판으로 봄 |
| 뷰어 시험이 모듈 최상위에서 uv를 부름 | uv 없는 PATH에서 모듈 읽기가 `spawnSync uv ENOENT`로 실패, 뷰어 쪽 나머지 세 건은 `chromium.mjs`가 없어 실패 | `before()`에서 `chromiumExecutable()`을 부름 |

6509587의 기록과 0662bf9 커밋 메시지는 linux-arm64 위치를 registry와 같다고 적었는데, 사실이 아니었다. registry 표를 읽고 옮긴 것이 아니라 다른 브라우저 항목과 섞어 적었고, 가짜 폴더 시험도 같은 틀린 위치로 만들어 잡지 못했다. 이제 시험의 매개변수는 registry 표를 차례대로 옮긴 것이다. 또 37a5296의 커밋 메시지는 「새 시험 9건이 6509587에서 실패」라고 적었으나, 늘어난 시험은 9건이고 6509587에서 실패한 것은 8건이다. 늘어난 `linux-x64` 배치 시험과 윈도 권한 시험은 6509587에서도 통과한다(윈도 권한 시험은 실행 권한을 보게 된 뒤의 윈도 분기를 지킨다). 이력은 고쳐 쓰지 않았다.

uv가 없는 PATH에서 뷰어 시험 가운데 브라우저를 쓰지 않는 두 건(REQ-VIEW-041, TH-18)만 골라 돌리면, 모듈은 읽히고 두 시험이 각각 실행되지만 둘 다 `before()`의 `tests/make_fixture.py` 호출(`uv run python`)에서 `hookFailed`로 실패한다(`data/bench/chromium12/viewer-load-without-uv.txt`). 이 호출은 907be60부터 있던 것이라 이 노드에서 바꾸지 않았다. 6509587에서는 모듈 읽기 단계에서 시험 파일 전체가 실패했으므로, 실패하는 시점이 907be60 때와 같아졌다.

## 검증

`DOCENGINE_CHROMIUM`과 `PLAYWRIGHT_BROWSERS_PATH`를 빼고(`env -u`) 37a5296에서 돌렸다. 나머지 변수는 together11과 같다(말뭉치, LibreOffice 이미지·명령, 계약 JSON, KaTeX, worktree 안의 `TMPDIR`). 뷰어는 먼저 `npm ci && npm run build`로 빌드했다.

| 검사 | 결과 | 명령·출력 |
|---|---|---|
| 전체 pytest | 3,067 통과, 실패 0, 건너뜀 0(33분 24초). 0662bf9의 3,058건에 새 규칙 시험 9건이 더해진 수이며, 브라우저 표시가 있는 시험도 건너뛰지 않았다 | `uv run pytest -q -rs -p no:cacheprovider`, `data/bench/chromium12/pytest-full-r1.txt` |
| 뷰어 인수 시험 | 20 통과, 실패 0, 건너뜀 0 | `npm --prefix viewer run test:acceptance`, `data/bench/chromium12/viewer-acceptance-r1.txt` |
| uv 없는 PATH의 뷰어 시험 모듈 읽기 | 모듈이 읽히고 두 시험이 각각 실행됨(위 절의 `hookFailed`) | `node --test --test-name-pattern='REQ-VIEW-041\|TH-18'`, `data/bench/chromium12/viewer-load-without-uv.txt` |
| ruff | `ruff check src tests` 통과, `ruff format --check src tests` 327개 파일 그대로 | |
| mypy | `mypy src` 151개 파일 문제 없음, `mypy tests/bench/test_chromium.py tests/external_inputs.py` 문제 없음 | |

0662bf9 때의 전체 pytest(3,058 통과·실패 0·건너뜀 0)와 뷰어 인수 시험 20 통과는 `data/bench/chromium12/pytest-full.txt`, `viewer-acceptance.txt`에 있다.

## 범위 밖 영향

- 고르는 판이 기계마다 달라진다. 가장 높은 판이 그 기계의 playwright와 맞지 않으면 브라우저 실행(launch)이 실패할 수 있으며, 그때는 `DOCENGINE_CHROMIUM`으로 판을 정한다.
- 뷰어 인수 시험은 `DOCENGINE_CHROMIUM`이 없을 때 `before()`에서 `uv run python`을 한 번 더 부른다. 이 시험은 전부터 시험 패키지를 `uv run python`으로 만들었으므로 새 의존성은 없다.
- 점수판 측정값은 바뀌지 않는다. 바뀌는 것은 어느 실행 파일을 띄우는지뿐이며, 개발 기계에서는 together11이 `DOCENGINE_CHROMIUM`으로 준 1248과 같은 실행 파일을 고른다.

## 확인하지 못한 것

- `DOCENGINE_CHROMIUM` 없이 H1 bench 전체(TH-14 잉크)를 돌리지 않았다. TH-14가 쓰는 `Browser`는 위 브라우저 시험으로 확인했다.
- 리눅스 arm64·macOS·윈도에서는 돌려 보지 않았다. 그 플랫폼의 폴더와 배치는 playwright-core 1.64.1 브라우저 목록(registry) 코드와 가짜 폴더 시험으로만 확인했다. 윈도의 실행 권한 처리도 `sys.platform`을 바꾼 시험으로만 확인했다.
