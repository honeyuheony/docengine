# mission-5 guard5 노드: 변환 프로세스 메모리 상한과 hwpx 다시 켜기

## 출발점과 결론

출발 커밋은 18f2f1f다(네 번째 묶음까지 합친 커밋). 그때 README에는 두 한계가 있었다. 하나는 hwpx를 엔진으로 등록하지 않았다는 것이다. 12KB hwpx 하나(구역 항목 이름의 4,300자리 수가 빈 문단 30만 개의 요소 id마다 복사되는 입력)가 메모리를 3GiB 가까이 썼기 때문이다. 다른 하나는 등록된 형식에도 1KB 안팎의 입력 하나로 문서 하나의 처리가 2GiB를 넘는 길이 남아 있다는 것이다. 지난 두 노드(table-guard, review-fixes)는 형식과 경로마다 복제되는 양을 세는 상한으로 막으려 했고, 검토할 때마다 센 곳 밖에서 새 길이 나왔다.

이 노드는 세는 대신 프로세스 메모리를 운영체제 상한으로 묶었다. 결과는 다음과 같다.

- 엔진 프로세스가 시작할 때 주소 공간 상한(`RLIMIT_AS`)을 건다. 기본 2,048MiB, hwp5 6,144MiB, docx 3,584MiB이고, `DOCENGINE_MEMORY_LIMIT_MIB`로 모든 형식의 값을 바꾼다.
- 명령줄과 변환 서버는 정본 JSON·markdown·청크·뷰 패키지 끝 파일을 정본을 만든 그 엔진 프로세스 안에서 만든다. 그래서 출력 단계에서 넘치는 입력도 같은 상한에 걸리고, 그때는 정본이 명령줄·서버 프로세스로 오지 않는다.
- 폭탄 입력 9가지(README의 7개 형식, md는 두 모양, hwpx)가 명령줄과 서버에서 모두 상한 안에서 `LIMIT_EXCEEDED`로 끝났다. 명령줄 프로세스의 최대 RSS는 72MiB 이하, 서버 프로세스는 17건을 모두 받은 뒤 108MiB였고 서버는 매번 다음 요청을 받았다.
- hwpx를 다시 등록했다.

파이썬 판: 이 문서의 측정(폭탄, 정상 문서 메모리, H1·오피스·md 재측정, 출력 바이트·시간 비교)은 이 worktree의 가상환경이 Python 3.13.18이던 때 출발 커밋과 이 노드를 같은 판으로 비교한 값이다. together4와 이 기계의 07eacd6 재확인은 3.12.16이었다. 3.13에서는 docparse 계약 시험 2건이 형 이름 표기 차이로 실패하므로, 끝선(이 노드의 완료 조건) `check`의 전체 pytest는 가상환경을 3.12.16으로 다시 만든 뒤 돌렸다(아래 「검사」).

## 방법 고르기

### 고른 것: 자식 프로세스의 `RLIMIT_AS`

엔진은 이미 문서마다 spawn으로 띄운 별도 프로세스(`engines/worker.py`의 `EngineRun`)에서 돈다. 그 프로세스가 엔진을 부르기 전에 `resource.setrlimit(RLIMIT_AS, (상한, 상한))`을 건다. 상한을 넘는 할당은 실패하고 파이썬은 `MemoryError`를 올린다. 프로세스는 그 오류를 `LIMIT_EXCEEDED`와 「변환 프로세스 메모리가 상한 N MiB를 넘었다」로 바꿔 부모에게 보내고 끝난다. 부모(명령줄·서버)는 상한을 받지 않으므로 살아서 정해진 오류를 낸다.

고른 이유는 셋이다.

- 리눅스에서 확실히 지켜진다. 커널이 할당을 거절하므로 엔진 코드가 어디서 메모리를 쓰든 걸린다. 형식·경로를 세는 방식과 달리 새 길이 상한을 비켜 가지 못한다.
- 추가 권한이나 설정이 필요 없다. cgroup v2(`memory.max`)는 systemd 위임이나 컨테이너 설정이 있어야 프로세스마다 만들 수 있어, 배포 환경마다 동작이 달라진다.
- 상한이 프로세스 하나에 걸리므로 동시 변환 수와 상관없이 변환 하나의 메모리가 정해진다.

알려진 한계도 셋이다.

- 주소 공간은 실제 메모리(RSS)보다 크다. 그래서 상한을 RSS 기준보다 넉넉히 잡아야 하고, 주소 공간을 미리 크게 잡는 라이브러리가 상한 아래에서 실패할 수 있다. numpy가 쓰는 OpenBLAS는 import할 때 코어마다 버퍼를 잡아(12코어 559MiB) 상한 아래에서 처음 import하면 exit(1)로 끝났다. 그래서 엔진·출력 프로세스는 OpenBLAS를 한 스레드로 시작한다(아래 「검토 뒤 고친 것」 5번). 한 스레드여도 상한을 기본보다 훨씬 낮추면(측정: 180·200MiB의 hwp 한 문서) BLAS 계산이 버퍼를 잡지 못해 OpenBLAS가 할당 실패 문구를 찍고 exit(1)하므로, 엔진 프로세스는 `ENGINE_CRASH`로 끝난다. 기본 상한에서는 나지 않는다. 이 끝남을 `LIMIT_EXCEEDED`로 분류했다가 처리 시간 상한 퇴보 때문에 되돌렸다(아래 「3라운드 검토 뒤 되돌린 것」).
- macOS는 `RLIMIT_AS`를 지키지 않고 Windows에는 `resource` 모듈이 없다. 리눅스가 아니면 상한을 걸지 않는다(`_cap_address_space`).
- 바깥에서 더 낮은 한도(`ulimit -v`)를 걸었으면 그 값을 따른다. hard 한도는 올릴 수 없기 때문이다.

### 호출자가 미리 잡은 주소 공간은 빼고 센다

spawn 자식은 부모의 주 모듈을 다시 import한다. 점수판 러너(`docengine.bench.docengine_runner`)는 `pymupdf`를 import하는데, 이 import 하나가 주소 공간을 약 3,100MiB(약 3.0GiB) 잡는다(실제 RSS는 151MiB, import 뒤에도 VmSize가 3,102MiB로 남는다. 3라운드 뒤 다시 측정한 값은 `data/bench/guard5-revert/pymupdf-vmsize.txt`의 VmSize 3,100MiB·VmRSS 150MiB다). 그래서 첫 오피스 채점(`office-guard5-a439f5a`)에서는 엔진 자식이 약 3,100MiB로 시작해, 혼자 돌리면 VmPeak 274MiB인 StructuredRefs-lots-with-lookups.xlsx까지 정상 문서 9건이 상한에 걸렸다(통과 83 → 80).

그래서 상한을 걸 때 지금 주소 공간이 평소 시작 크기(128MiB)를 넘으면 넘는 몫을 상한에 더한다. 엔진을 부르기 직전 spawn 자식의 주소 공간은 81MiB였다(측정함). 이 보정은 호출자가 미리 잡은 주소 공간을 변환 프로세스가 나중에 실제로 쓰면 그만큼 상한을 넘을 수 있다는 한계가 있다. 엔진은 pymupdf를 쓰지 않으므로 점수판에서는 그 몫이 쓰이지 않는다고 추론한다. 명령줄과 서버는 주 모듈이 `docengine.cli`라 이 보정이 0이다.

### 출력 생성도 상한 안으로

고치기 전 측정에서 폭탄 대부분은 엔진이 아니라 부모 쪽 뒤 처리에서 2GiB를 넘었다. 아래 「고치기 전」 표처럼 docx 폭탄은 엔진 프로세스가 1,335MiB로 끝났는데 부모의 `to_json`이 5억 자 JSON을 만들며 부모 최대 RSS가 4,511MiB였다. 그래서 엔진에만 상한을 걸면 끝선을 채우지 못한다.

처음에는 출력을 따로 띄운 두 번째 자식(`CappedCall`)에서 만들었다. 이 방식은 부모가 정본을 받아 다시 pickle해 넘기고 결과까지 받아, docx 폭탄에서 명령줄 부모가 3,574MiB까지 올랐다(상한 5,800MiB로 측정). 그래서 `run(..., finish=...)`을 더해, 정본을 만든 엔진 프로세스가 같은 상한 아래에서 출력까지 만들게 했다.

- 엔진 프로세스는 정본을 만든 뒤 `("parsed",)`를 보내고, `finish(정본, 그림 표)`의 결과를 보낸 다음 정본을 보낸다. 출력 단계에서 상한을 넘으면 정본을 보내기 전에 끝나므로 부모는 정본을 받지 않는다.
- 출력 단계는 처리 시간 상한(240초)을 새로 받는다. 고치기 전에는 부모의 뒤 처리에 시간 상한이 없었는데, 엔진의 240초 안에 넣었더니 govuk__UKGT_1.27.docx의 package가 시간 상한에 걸렸기 때문이다.
- 결과가 바이트면 pickle 없이 `send_bytes`로 보낸다. 부모가 같은 바이트를 두 번 쥐지 않게 하려는 것이다.
- `MemoryError`를 받은 `except` 블록 안에서는 큰 객체를 쥔 traceback이 아직 살아 있어 새 할당이 다시 실패한다. 실제로 md 한 열 폭탄에서 오류 문구를 만들다 다시 `MemoryError`가 나 종료 코드 1(`ENGINE_CRASH`)로 끝났다. 그래서 문구를 작업 전에 미리 만들어 두고, 블록 밖에서 보낸다.

호출하는 곳은 다음과 같다.

| 호출 | 고치기 전 | 고친 뒤 |
|---|---|---|
| 명령줄 parse·md·chunks·render·package | 부모가 정본을 받아 출력을 만든다 | 엔진 프로세스가 출력까지 만들고 부모는 결과 바이트만 받는다(`deliver_canonical=False`) |
| 명령줄 render(정본 JSON 입력) | 부모가 그린다 | `CappedCall`이 같은 상한 아래에서 그린다 |
| 서버 outputs=canonical·markdown·chunks(새 변환) | 서버 프로세스 스레드에서 만든다 | 엔진 프로세스가 응답 본문까지 만든다 |
| 서버 outputs=package(새 변환) | 쪽 SVG와 끝 파일을 서버에서 만든다 | 쪽 SVG는 서버에서, 끝 파일(글 층·흐름 보기·색인·정본 JSON)은 엔진 프로세스에서 만든다. 완결 목록은 서버가 해시로 만든다 |
| 서버의 보관·공유 결과 | 서버에서 만든다 | `CappedCall`(같은 상한을 건 별도 프로세스)이 만든다 |
| 파이썬 API(`api.parse` 뒤 `api.to_json` 등) | 호출자 프로세스 | 그대로. 엔진만 상한을 받는다 |

뷰 패키지 끝 파일을 바꿔 끼우려고 `package.stream_files`에 `tail` 인자(기본값 `tail_files`)를 더했다. 기본값으로 부르는 호출자의 출력은 바꾸지 않았다(아래 「출력 바이트 비교」).

### LibreOffice

오피스 형식의 쪽 보기는 엔진 프로세스 안에서 LibreOffice를 부르므로 상한을 물려받는다.

- docker 명령 틀(점수판과 시험이 쓰는 방식)이면 상한을 받는 것은 docker 클라이언트다. `ulimit -v`(KiB)를 바꿔 `docker run ... true`를 돌려 보니 1,200,000·1,600,000에서 실패했고(각 1번), 1,700,000에서 3번 중 1번, 1,800,000에서 3번 모두, 1,900,000에서 3번 중 1번, 2,000,000에서 3번 모두, 2,097,152(2,048MiB)·2,359,296·2,621,440에서 10번씩 모두 됐다. 2,000,000KiB(1,953MiB) 아래에서는 결과가 흔들리므로 LibreOffice를 부르는 형식의 상한은 2,048MiB보다 낮추지 않는다.
- 컨테이너 안의 soffice는 `RLIMIT_AS`를 받지 않는다. 그래서 명령 틀의 `{memory_mib}` 자리표시에 그리는 파일 형식의 상한(MiB)을 채우고, docker 틀은 그 값을 `--memory`·`--memory-swap`으로 넘긴다. 점수판 기본 틀(`bench/docengine_adapter.py`)이 이렇게 적혀 있다. 컨테이너 상한은 주소 공간이 아니라 cgroup 메모리를 센다. 측정값은 아래 「검토 뒤 고친 것」 1번에 있다.
- 직접 띄운 soffice는 엔진 프로세스의 상한을 물려받는다. 이 기계에는 soffice가 없어, 자기 `RLIMIT_AS`를 적는 가짜 soffice로 상속을 확인했다(시험 `test_directly_run_soffice_inherits_the_conversion_process_address_space_limit`). 컨테이너 안에서 `ulimit -v 2097152`를 걸고 직접 돌려 보니 govuk 두 문서(46쪽, 1,867쪽)를 모두 PDF로 바꿨으므로, 직접 부르는 배치에서도 2,048MiB 아래에서 정상 문서가 돈다고 추론한다.

## 상한 값

상한은 `engines/limits.py`의 `memory_limit_bytes(형식)`이 정한다. 기본값은 TH-61(문서 하나를 처리하는 프로세스의 최대 RSS 2GiB)이다. 주소 공간은 RSS보다 크므로 이 상한 아래면 RSS도 2GiB 아래다. 정상 문서가 이 값을 넘는 형식만 측정값으로 올렸다.

| 형식 | 상한(MiB) | 정상 문서의 엔진 프로세스 VmPeak(MiB, 이 기계) | 근거 |
|---|---|---|---|
| hwp5 | 6,144 | big_file(16,384쪽) 4,174(정본 JSON·뷰 패키지까지), kr_156489570 910 | 최댓값의 약 1.5배 |
| docx | 3,584 | govuk__UKGT_1.27.docx(1,867쪽) 정본 JSON까지 2,592, 뷰 패키지까지 3,090 | 여유 16%. 폭탄(정본 JSON까지 4,078)과 정상 최댓값 사이의 값이다 |
| 그림 | 3,072 | OCR 켬: A3 600dpi png 1,438, A2 600dpi png 2,276, 화소 상한(1억 5천만)에 닿는 10000×15000 png 2,297(VmHWM 2,001). OpenBLAS 12스레드면 A2 2,626 | 화소 상한 그림의 1.34배 |
| 그 밖의 모든 형식 | 2,048 | pdf(ODL 최대 파일) 660, A2 600dpi 스캔 pdf 한 쪽(OCR 켬) 1,053, xlsx(StructuredRefs) 274, pptx(tdf106638) 81. LibreOffice 형식은 상한이 1,953MiB 아래이면 docker 클라이언트의 시작이 흔들린다(위 「LibreOffice」) | TH-61 |

VmPeak는 `/proc/<pid>/status`를 20ms마다 읽은 최댓값이다. 프로세스가 끝나기 직전의 값을 놓칠 수 있다.

docx 상한의 여유는 좁다. govuk 문서의 뷰 패키지가 3,090MiB이고 폭탄은 4,078MiB다. govuk보다 큰 정상 docx는 상한에 걸릴 수 있고, 그러면 `DOCENGINE_MEMORY_LIMIT_MIB`로 올려야 한다. 이 사실은 limits.py 주석과 README에도 적었다.

## 폭탄 입력 9가지(c1)

`tests/acceptance/memory_bombs.py`가 기록(table-guard.md의 「막지 못한 길」, review-fixes.md의 셋째 검토)의 모양대로 입력을 만든다. 원래 재현 파일은 이 기계에 없어 모양 설명으로 다시 만들었고, 크기는 기록과 비슷하다(docx 1,050B, 기록 1,162B).

### 고치기 전(18f2f1f)

출발 커밋 사본(`git archive 18f2f1f`)으로 `ulimit -v 6000000` 셸에서 하나씩 측정했다. 엔진 프로세스로 parse한 뒤 부모에서 `to_json`·`to_markdown`·`chunk`를 차례로 불렀다. 「부모」는 parse와 세 출력을 모두 만든 부모의 최대 RSS다.

| 모양 | 파일 | 엔진 VmHWM | 부모 최대 RSS | 결과 |
|---|---|---|---|---|
| docx: 칸 없는 행 1,200개 × `gridAfter=1000` | 1,050B | 1,335MiB | 4,511MiB | 모두 OK, 정본 JSON 5.07억 자 |
| odt: 600행 × covered 칸 1,000개 | 697B | 695MiB | 2,279MiB | 모두 OK, 정본 JSON 2.53억 자 |
| pptx: `gridCol` 1,000개 × 빈 행 900개 | 1,608B | 871MiB | 3,756MiB | 모두 OK, 정본 JSON 3.80억 자 |
| ods: 이름 1,000자 시트의 도형 안 표 500행 × covered 680개 | 754B | 1,028MiB | 2,177MiB | 모두 OK, 정본 JSON 8.21억 자 |
| xlsx: 숫자 칸 10만 개가 3,000자 숫자 서식 하나를 씀 | 253KB | 808MiB | 1,743MiB | 모두 OK, 정본 JSON 9.53억 자 |
| md: 한 열 표 100만 행 | 6.0MB | 2,793MiB | 3,772MiB | 모두 OK |
| md: 이모지 머리글 1,180자, 데이터 행 20만 | 1.2MB | 598MiB | 1,366MiB(청크 목록까지) | 모두 OK. 명령줄 chunks의 JSON 직렬화까지 하면 2GiB를 넘는다(아래) |
| html: 첫 행 `colspan=1000`, 빈 행 499개, 이모지 문단 | 4.6KB | 517MiB | 2,341MiB | 모두 OK, 정본 JSON 2.19억 자 |
| hwpx: 구역 번호 4,300자리 × 빈 문단 30만 개 | 12KB | - | - | 등록하지 않아 `MISSING_COMPONENT` |

xlsx는 부모 RSS가 1,743MiB로 TH-61 안이다. 기록의 측정(주소 공간 2.05GiB 상한에서 json `MemoryError`)은 주소 공간 기준이었다. md 머리글 모양과 hwpx는 중간 설계(출력을 두 번째 자식에서 만들던 때, 상한 5,800MiB)로 측정한 값이 있다. md 머리글 모양의 명령줄 chunks는 출력 프로세스 VmHWM 4,751MiB였고, hwpx parse는 엔진 2,714MiB 뒤 출력 프로세스가 5,800MiB 상한에 걸렸다.

### 고친 뒤 명령줄

`ulimit -v 6000000` 셸에서 `docengine parse <폭탄> -o <파일>`(md 머리글 모양은 `docengine chunks`)을 하나씩 돌렸다. 「명령줄」은 명령줄 프로세스, 「엔진」은 엔진 프로세스의 값이다.

| 모양 | 상한 | 종료 코드·오류 | 엔진 VmPeak / VmHWM | 명령줄 VmPeak / VmHWM | 시간 |
|---|---|---|---|---|---|
| docx | 3,584 | 3, LIMIT_EXCEEDED | 3,062 / 2,974 | 81 / 55 | 45.3초 |
| odt | 2,048 | 3, LIMIT_EXCEEDED | 1,562 / 1,515 | 81 / 55 | 30.5초 |
| pptx | 2,048 | 3, LIMIT_EXCEEDED | 2,046 / 1,993 | 81 / 55 | 40.4초 |
| ods | 2,048 | 3, LIMIT_EXCEEDED | 1,936 / 1,857 | 81 / 55 | 19.8초 |
| xlsx | 2,048 | 3, LIMIT_EXCEEDED | 1,649 / 1,558 | 81 / 56 | 142.7초 |
| md 한 열 | 2,048 | 3, LIMIT_EXCEEDED | 2,047 / 1,989 | 99 / 72 | 16.5초 |
| md 머리글(chunks) | 2,048 | 3, LIMIT_EXCEEDED | 1,971 / 1,942 | 88 / 60 | 10.3초 |
| html | 2,048 | 3, LIMIT_EXCEEDED | 1,905 / 1,875 | 81 / 55 | 19.9초 |
| hwpx | 2,048 | 3, LIMIT_EXCEEDED | 2,034 / 2,005 | 81 / 55 | 56.4초 |

엔진 VmPeak가 상한보다 낮게 찍힌 것은 20ms 간격으로 읽어 마지막 할당 시도를 놓쳤기 때문이다. 상한을 넘으려는 할당은 실패하므로 실제 주소 공간은 상한을 넘지 않는다.

같은 입력이 상한을 올리면 얼마를 쓰는지도 쟀다(`DOCENGINE_MEMORY_LIMIT_MIB=5800`, 엔진 프로세스가 출력까지 만드는 지금 설계). odt 2,100MiB, ods 2,268MiB, xlsx 2,304MiB, pptx 3,208MiB를 쓰고 끝났다. odt는 상한 2,048MiB와 52MiB 차이다. 같은 모양을 조금 작게 만들면 상한 안에서 끝나고, 그때도 메모리는 상한으로 묶인다.

### 고친 뒤 변환 서버

이 worktree에서 `ulimit -v 6000000` 셸로 `docengine serve --port 18765`를 띄우고, 폭탄마다 `outputs=package`(기본 출력)와 `outputs=canonical,chunks`를 보냈다(md 머리글 모양은 `outputs=chunks`만). 요청마다 응답, 서버 프로세스 생존, `/v1/health`, 서버 프로세스의 VmHWM을 확인했고 끝나면 서버를 내렸다(종료 신호 15, 포트 해제 확인).

| 모양 | package | canonical,chunks | 서버 VmHWM(요청 뒤) |
|---|---|---|---|
| docx | 422 LIMIT_EXCEEDED(45.7초) | 422 LIMIT_EXCEEDED(46.3초) | 65MiB |
| html | 422 LIMIT_EXCEEDED(21.4초) | 422 LIMIT_EXCEEDED(21.0초) | 65MiB |
| hwpx | 422 LIMIT_EXCEEDED(58.1초) | 422 LIMIT_EXCEEDED(61.4초) | 65MiB |
| md 머리글 | - | 422 LIMIT_EXCEEDED(chunks, 12.4초) | 72MiB |
| md 한 열 | 422 LIMIT_EXCEEDED(19.4초) | 422 LIMIT_EXCEEDED(21.2초) | 108MiB |
| ods | 422 LIMIT_EXCEEDED(18.1초) | 422 LIMIT_EXCEEDED(21.0초) | 108MiB |
| odt | 422 LIMIT_EXCEEDED(29.9초) | 422 LIMIT_EXCEEDED(28.7초) | 108MiB |
| pptx | 422 LIMIT_EXCEEDED(38.6초) | 422 LIMIT_EXCEEDED(37.9초) | 108MiB |
| xlsx | 422 LIMIT_EXCEEDED(157.4초) | 422 LIMIT_EXCEEDED(159.2초) | 108MiB |

17건 모두 서버가 살아 있었고 바로 다음 `/v1/health`가 200이었다. 흐름 형식이라 첫 쪽이 없으므로 package도 상태 코드 422로 끝났다. 첫 쪽을 보낸 뒤 넘치는 경우는 기존 규칙대로 패키지 끝 `error.json`으로 알린다. 이 실행의 측정 스크립트는 서버의 주 스레드 자식만 보아, 스레드 풀이 띄운 엔진 프로세스의 VmPeak를 잡지 못했다. 엔진 프로세스 값은 명령줄 표와 같은 코드 경로의 값으로 대신한다.

고치기 전 서버는 table-guard 기록의 두 번째 검토에서 docx 폭탄으로 서버 VmHWM 2,099MB, md 청크 입력으로 2,052MB까지 찼다(단위는 table-guard 기록에 적힌 그대로다).

### 시험

`tests/acceptance/test_req_eng_004_memory_limit.py`가 명령줄 9건과 서버 11건을 시험한다. 명령줄 시험은 바깥 주소 공간 한도(약 5.7GiB)를 건 프로세스에서 `cli.main`을 부르고, 종료 코드 3·`LIMIT_EXCEEDED`·자식 최대 RSS ≤ 형식 상한·명령줄 최대 RSS < 2,048MiB를 단언한다. 서버 시험은 같은 한도를 건 `docengine serve`에 폭탄을 보내고, `LIMIT_EXCEEDED`(422 응답이나 패키지 끝 `error.json`)·서버 생존·다음 health 200·서버 VmHWM < 2,048MiB를 단언한다. 서버 사례는 package 8건(청크만 커지는 md 머리글 모양 제외)과 canonical,chunks 3건(docx·html·md 머리글)이다. 모양마다 둘 다 보내면 xlsx 하나가 2분 넘게 걸려 시험 시간이 두 배가 되기 때문이다.

상한 값 읽기·잘못된 환경 변수 거절·엔진과 출력 프로세스의 상한 초과는 단위 시험으로 둔다. 상한 걸기를 끈 사본에서 엔진·출력 상한 시험 2건이 `DID NOT RAISE`로 실패하는 것을 확인했다.

## hwpx 다시 켜기(c2의 hwpx 부분)

`engines/__init__.py`에서 `HwpxEngine`을 기본 등록부에 넣었다. hwpx 조판 엔진은 없으므로 쪽 보기 없이 문서 모델과 흐름 보기를 낸다(`RENDER_DEGRADED` 경고). hwpx 읽기 코드는 hwp 패키지의 문단 글 규칙(`plain_paragraph_text`)을 쓰고 그 패키지가 rea-hwp를 import하므로, hwp5와 같이 `[hwp]` 설치 묶음이 있을 때만 등록한다. 처음에는 조건 없이 등록해, rea-hwp가 없는 환경에서 등록부 import가 실패하는 것을 전체 pytest(`test_req_eng_064_registered_without_rea_hwp`)가 잡았다.

H1 548건은 모두 hwp5다(목록의 format 열 548건이 모두 hwp, 파일 서명으로도 ZIP 0건, together4 report.json도 hwp 548건). 그래서 「H1의 hwpx 문서」는 0건이고, 지휘자 승인에 따라 이 기계의 hwpx 전부인 hwpjs 시험 자료 46건과 저장소의 hwpx 시험으로 대신 확인했다. review-fixes가 쓴 rhwp 표본 579건은 이 기계에 없다.

| 확인 | 결과 |
|---|---|
| hwpjs hwpx 46건을 기본 상한으로 `api.parse` | 읽음 45건, 암호 문서 1건(`password-12345.hwpx`, ENCRYPTED), LIMIT_EXCEEDED 0건 |
| 읽은 45건의 본문 글자 수 | 출발 코드에서 시험 전용 등록부로 읽은 값과 45건 모두 같다. 7건은 글자가 0개이고, 같은 이름의 hwp5 쌍 7건도 모두 글자가 0개다(글 없는 시험 자료) |
| hwpx 시험(`test_req_eng_013_hwpx_engine.py`) | 11건 통과. 바꾼 시험 1건은 등록·형식·첫 문단 글과 명령줄 폭탄의 LIMIT_EXCEEDED를 단언한다 |

## 재측정(c2)

### H1 548건(hwp5)

명령: `REA_HWP_CORPUS=<H1 말뭉치 폴더> uv run docengine bench --corpus h1 --engine docengine --jobs 1 --baseline data/bench/h1-rea-hwp-0.2.13/report.json --out data/bench/h1-guard5-a439f5a`(04:38~05:05, 26분 50초, 시작 부하 11.4, 끝 부하 6.7)

| 척도 | together4(27f075d) | 이 노드(a439f5a) |
|---|---|---|
| 문서 통과 | 536/548 | 536/548(실패 12, 검사불가 0) |
| TH-01 | 97.810% | 97.810% |
| TH-10 | 99.352% | 99.352% |
| TH-11 | 99.041% | 99.041% |
| TH-13 | 97.2495127412256 | 97.2495127412256 |
| TH-42 | 99.99924% | 99.99924% |
| TH-44 | 99.113% | 99.113% |

문서 548건의 채점 값을 처리 시간 필드(`seconds`, `render_seconds`)와 결과 파일 이름을 빼고 비교하니 together4와 다른 문서가 0건이다. 이 기계에서 07eacd6(src는 출발 커밋과 같다)으로 돈 H1 실행(`h1-finish4-07eacd6`)과도 0건이다. big_file은 그리기 201.0초로 처리 시간 상한(240초)에 걸리지 않고 통과했다. 점수판은 문서마다 러너 프로세스에서 `api.parse`를 부르므로, 이 경로에서 바뀐 것은 엔진 프로세스의 상한 설정뿐이다.

### 오피스 정답 112건

명령: `REA_HWP_CORPUS=data DOCENGINE_SOFFICE_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' uv run docengine bench --corpus o-office --engine docengine --jobs 3 --out data/bench/office-guard5-r2`(19분 40초, f51308f의 보정을 넣은 작업 트리). 같은 명령을 출발 커밋 사본(`PYTHONPATH`로 18f2f1f의 src를 앞에 둠)으로도 돌렸다(`office-base-18f2f1f`, 20분 24초).

첫 실행(`office-guard5-a439f5a`, 6분 15초)은 정상 문서 9건이 메모리 상한에 걸려 통과 80/112였다. 원인은 위 「호출자가 미리 잡은 주소 공간은 빼고 센다」에 적었고, 보정 뒤 다시 채점했다.

| 척도 | together4 | 출발 커밋(이 기계) | 이 노드 |
|---|---|---|---|
| 문서 통과 | 83/112 | 83/112 | 83/112 |
| 상한에 걸린 문서 | - | - | 0 |
| TH-10 글자 재현 | 0.9816749 | 0.9759731 | 0.9816757 |
| TH-11 글줄 재현 | 0.2333404 | 0.4128284 | 0.2333375 |
| TH-12 pptx 글자 원점 | 0.1086 | 0.0956 | 0.0956 |
| TH-13 / TH-42 | 96.8538 / 0.991565 | 같음 | 같음 |
| TH-14 쪽 SVG·HTML 잉크 F1 차(브라우저) | 0.002616 | 0.002802 | 0.002802 |
| TH-44 | 0.65339 | 0.66777 | 0.65339 |

처리 시간 필드를 빼고 문서별로 비교하면 이 노드와 together4가 다른 문서는 두 건이고, 둘 다 together.md~together4.md에서 실행마다 흔들린다고 적은 문서다. 출발 커밋도 이 기계에서 같은 문서가 흔들렸다.

| 문서 | together4 | 출발 커밋(이 기계) | 이 노드 |
|---|---|---|---|
| `numfmt.pptx` 글자 재현 / 글 순서 / 글자 원점 | 0.816 / 51 / 39 | 0.763 / 52 / 21 | 0.789 / 55 / 21 |
| `customIndexedColors.xlsx` 글자 재현 | 0.487 | 0.487 | 0.462(39글자 중 1글자 차) |

출발 커밋 실행은 `govuk__UKGT_1.27.docx`의 채점이 900초를 넘어 검사불가가 되어, TH-10·TH-11·TH-44가 together4와 달랐다. 이 노드 실행의 그 문서 값은 together4와 같다. TH-14는 브라우저로 그리는 척도라 글꼴이 바뀐 이 기계에서 together4와 다르며, 출발 커밋과 이 노드는 같다. TH-18(뷰어 묶음 크기)은 이 노드 실행 때 이 worktree에 뷰어를 빌드하지 않아 측정되지 않았다(출발 커밋 실행은 사본에 뷰어가 없어 측정되지 않았다). 엔진 코드와 상관없는 척도다.

### md 본문 보존(REQ-PAR-033)

together4가 쓴 `understand_all.py`는 예전 기계의 임시 폴더에 있어 이 기계에 없다. 기록(baseline.md·together.md·md-fidelity.md)의 설명대로 다시 만들었다. H1 547건(big_file 제외)을 `api.chunk(context_header=False)`로 나누고, `tests/acceptance/test_req_par_030_chunks.py`의 판정 도우미(`letters_in_markdown`, `body_letters`, `typed_dash_markers`, `allowed_extra_letters`)로 청크 글자와 본문 글자를 비교한다. 청크 수는 기본 설정(`api.chunk(정본)`)으로도 센다. 같은 스크립트를 출발 커밋 사본과 이 노드 코드로 돌렸다.

| 척도 | together4 | 출발 커밋(18f2f1f, 다시 만든 스크립트) | 이 노드 |
|---|---|---|---|
| 비교한 글자 | 3,877,643 | 3,877,643 | 3,877,643 |
| 누락 | 0 | 40 | 40 |
| 초과(중복) | 448 | 448 | 448 |
| 불일치 문서 | 23 | 23 | 23 |
| 청크(기본 설정) / 1,200자 초과 / 스키마 오류 / 상자 없는 청크 | 10,248 / 0 / 0 / 0 | 10,248 / 0 / 0 / 0 | 10,248 / 0 / 0 / 0 |

다시 만든 스크립트는 together4와 누락 하나가 다르다. 다른 문서는 aift 한 건(누락 40, together4는 0)이고 나머지 22건의 문서별 값은 같다. aift의 40글자는 나눈 표에서 되풀이한 머리글 행 글자로, `allowed_extra_letters`가 허용 글자로 더하는 몫이다(md-fidelity.md 「측정의 한계」). 원래 스크립트가 청크를 어떤 설정으로 나눴는지 기록에 없어 이 차이를 없애지 못했다. 이 노드의 판정은 같은 스크립트로 잰 출발 커밋과 이 노드의 비교로 한다. 두 실행의 문서별 기록 파일(md-bad JSON)은 바이트까지 같고, 합계도 모두 같다.

## 출력 바이트 비교

출력 생성을 엔진 프로세스로 옮겼으므로 명령줄과 서버의 출력이 바뀌지 않았는지 출발 커밋 사본과 바이트로 비교했다. 문서마다 출발 커밋과 이 노드(f51308f)를 번갈아 돌렸다. 정본 JSON은 실행마다 달라지는 `engine_log.timings`만 비우고 비교했고, 나머지는 바이트 그대로 비교했다. 오피스 문서는 위 LibreOffice docker 명령 틀로 쪽 보기까지 그렸다.

| 문서 | 명령줄 parse·md·chunks·package | 서버 package·canonical·markdown·chunks |
|---|---|---|
| H1 `kr_156489570_196686770.hwp`(87쪽, 16MB) | 4건 같음 | 4건 같음 |
| H1 `2017년기준 시장구조조사.hwp`(정본 JSON 94MB) | 4건 같음 | 4건 같음 |
| docx `govuk__Encouraging_employers_to_advertise_jobs_as_flexible.docx`(46쪽) | 4건 같음 | 4건 같음 |
| docx `govuk__UKGT_1.27.docx`(1,867쪽, 패키지 668MB) | 4건 같음 | 4건 같음 |
| H1 `sample_hwp__big_file.hwp`(16,384쪽) | parse 1건 같음 | 측정하지 않음(한 번에 4분이 걸려 생략) |

서버 비교는 같은 서버에 같은 문서를 네 번 보냈는데, 요청마다 새로 변환했다(엔진 프로세스가 출력까지 만드는 길). 보관 결과를 다시 쓰는 길(`CappedCall`)은 서버 시험(`test_req_srv_023_streaming.py`의 시험 대역 엔진, `test_req_srv_025_result_keys.py`)으로 확인했고 이 비교에는 들지 않았다.

## 처리 시간

| 측정 | 출발 커밋 | 이 노드 | 비고 |
|---|---|---|---|
| H1 548건 전체(점수판) | 1,407초(07eacd6, 이 기계의 이전 실행) | 1,609초 | 부하와 파이썬 판이 달라 비교할 수 없다(07eacd6 실행은 3.12, 이 노드 실행은 3.13이고 시작 부하 11.4, 끝 6.7). 점수판 경로에서 바뀐 것은 상한 설정 한 번뿐이다 |
| big_file 명령줄 parse | 217.0초 | 211.3초 | 번갈아 측정(부하 3~6) |
| govuk__UKGT_1.27.docx 명령줄 parse / package | 193.8초 / 211.8초 | 193.3초 / 203.7초 | 번갈아 측정 |
| 시장구조조사 명령줄 parse / package | 52.5초 / 54.1초 | 48.0초 / 51.5초 | 번갈아 측정 |
| 오피스 112건 전체(점수판) | 1,223초 | 1,180초 | 같은 시간대에 이어서 측정 |

번갈아 측정한 명령줄은 이 노드가 같거나 조금 빠르다. 명령줄 프로세스가 정본을 받아 다시 출력을 만들던 일이 없어졌기 때문으로 추론한다. 프로세스를 하나 더 띄우는 비용은 새로 변환하는 경로에는 없고(엔진 프로세스 하나가 출력까지 만든다), 보관 결과를 다시 쓰는 서버 요청과 정본 JSON을 입력으로 받는 명령줄 render에만 생긴다. 작은 문서에서 spawn 한 번은 0.2~0.3초였다(README 크기의 md).

big_file은 이 노드에서도 그리기만 200~240초가 걸려 엔진 처리 시간 상한(240초)에 가깝다. 이 노드 측정 중 부하가 9~11이던 때 명령줄 chunks가 두 번 시간 상한에 걸렸다(출발 커밋은 같은 조건에서 재지 않았다). 두 번째는 출력 단계에 시간 상한을 새로 준 뒤였고 시작부터 242초에 끝났으므로, 그리기(parse) 단계에서 걸렸다고 추론한다. 부하가 3~6일 때 같은 문서의 parse는 211초에 끝났다.

## 검사

| 검사 | 결과 | 명령 |
|---|---|---|
| 전체 pytest(말뭉치·LibreOffice·계약 JSON·KaTeX 있음, Python 3.12.16, 87f897b) | 2,485 통과, 실패 0, 건너뜀 0(38분 37초) | `REA_HWP_CORPUS=<H1 말뭉치 폴더> DOCENGINE_TEST_LO_IMAGE=docengine-lo:26.2.6 DOCENGINE_TEST_LO_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' DOCPARSE_CONTRACT_JSON=<회사에서 받은 3차 추출 JSON, 저장소 밖> DOCENGINE_KATEX=<katex.min.js> uv run --python 3.12 pytest -q -rs` |
| 같은 실행, 435fc4d | 2,484 통과, 실패 1(`test_req_eng_064_registered_without_rea_hwp`, 720970d에서 고침) | 같은 명령 |
| 전체 pytest(검토 뒤 고친 것, b55a7a3, 같은 환경 변수, `DOCENGINE_TEST_LO_COMMAND`는 새 docker 틀) | 2,495 통과, 실패 0, 건너뜀 0(32분 1초). 더한 시험 10건이 늘었다 | 위 명령의 `DOCENGINE_TEST_LO_COMMAND`에 `--memory {memory_mib}m --memory-swap {memory_mib}m`을 더함. 출력은 `data/bench/guard5-fix/pytest-full.out` |
| LibreOffice 시험(`test_req_font_001_*`, `test_req_eng_041_render_backend.py`)을 예전 틀로 | 72건 통과 | `DOCENGINE_TEST_LO_COMMAND`에 `{memory_mib}` 없는 예전 틀을 주고 세 파일만 돌림 |
| ruff | `ruff check src` 통과 | `uv run ruff check src` |
| ruff(b55a7a3) | `ruff check src` 통과 | `uv run ruff check src` |
| 전체 pytest(OpenBLAS 분류를 되돌린 뒤, 8b689fe, 같은 환경 변수와 새 docker 틀) | 2,495 통과, 실패 0, 건너뜀 0(31분 8초). ae7e07e의 2,497건에서 되돌린 시험 2건이 빠졌다 | 위 명령에 `-p no:cacheprovider`. 출력은 `data/bench/guard5-revert/pytest-full.out`, 커밋은 같은 폴더의 `pytest-sha.txt` |
| 엔진·상한 관련 시험(8b689fe와 같은 코드) | 114 통과(12분 48초) | `test_req_eng_004_limits.py`·`test_req_eng_004_memory_limit.py`·`test_req_eng_004_table_grids.py`·`test_req_eng_006_process_crash.py`·`test_req_eng_007_*`·`test_req_srv_023_streaming.py`. 출력은 `data/bench/guard5-revert/pytest-engine.out` |
| ruff(8b689fe) | `ruff check src tests` 통과 | `uv run ruff check src tests` |
| mypy | 143개 파일 문제 없음 | `uv run mypy src` |

출력은 `data/bench/guard5/pytest-full-87f897b.out`에 있다. 전체 pytest 전에 `viewer`에서 `npm ci && npm run build`를 했다.

## 바꾼 시험

| 시험 | 전 | 후 | 근거 |
|---|---|---|---|
| `test_req_eng_013_hwpx_engine.py::test_d3_hwpx_is_not_registered_so_parse_is_missing_component` → `test_d3_hwpx_is_registered_so_parse_reads_it` | hwpx가 `missing_formats()`에 있고 `api.parse`가 MISSING_COMPONENT | hwpx가 `registered_formats()`에 있고 `api.parse`의 형식이 HWPX, 첫 문단 글이 「머리 문단」. 명령줄로 hwpx 폭탄을 돌리면 종료 코드 3·LIMIT_EXCEEDED | 이 노드의 할 일이 hwpx 재등록이다(지휘자 승인, letter-806) |
| `test_req_mod_002_canonical_input.py`의 `RAW_INPUTS` | 항목 없음 | `("stream_files", "tail")` 한 줄. 단언은 그대로 | 서버가 끝 파일을 상한을 건 프로세스에서 만들도록 `tail` 인자를 더했다(지휘자 승인, letter-808) |
| 새 시험 `test_req_eng_004_memory_limit.py`(e233289에서 28건: 단위 8, 명령줄 9, 서버 11) | - | 위 「시험」 절 | 끝선 c1 |
| 같은 파일에 더한 시험 10건(e23a575에서 38건. 2라운드에 29c3575가 더한 2건은 cf4440b에서 되돌려, 지금도 `pytest --collect-only` 기준 38건이다) | - | 아래 「검토 뒤 고친 것」의 시험 표 | 검토 결함 1~5 |
| 같은 파일 `test_cli_bomb_ends_with_limit_exceeded_within_the_memory_limit` | stderr 마지막 줄을 읽은 뒤 종료 코드를 단언 | 종료 코드를 먼저 단언하고 stderr 끝을 실패 문구로 붙임. 단언 내용은 그대로 | 상한이 깨지면 IndexError로 실패해 이유가 보이지 않았다(검토 결함 6) |

같은 파일의 나머지 hwpx 시험(이름에 `unregistered`가 남은 셋)은 단언과 이름을 바꾸지 않았다. 시험 전용 등록부로 엔진만 부르는 시험이라 지금도 뜻이 맞는다.

## 고친 범위 밖에서 달라진 것

- `src/docengine/package/__init__.py`: `stream_files`의 끝 파일 생성을 `tail_files`로 옮기고 `tail` 인자를 더했다(구조 변경 커밋 740b4b9). 끝 파일을 한꺼번에 만든 뒤 내보내므로, 끝 파일이 모두 만들어질 때까지 첫 끝 파일이 늦게 나간다.
- `src/docengine/cli.py`: parse·md·chunks·render·package가 엔진 프로세스 안에서 출력을 만든다. `--key`의 16진 검사가 parse보다 먼저 일어난다.
- 처리 시간: 명령줄·서버의 출력 단계는 처리 시간 상한 240초를 새로 받는다. 고치기 전에는 이 단계에 시간 상한이 없었다.
- 서버: 엔진 프로세스가 변환을 맡은 요청의 출력까지 만든다. 그 출력 단계가 실패하면 같은 파일을 다른 outputs로 기다리던 요청은 그 오류 대신 스스로 다시 변환한다(아래 「검토 뒤 고친 것」 4번). 그 경우에만 같은 문서를 한 번 더 변환한다.
- `src/docparse` 호환 계층은 고치지 않았다. 호환 계층은 `api.parse`로 엔진을 부르므로 엔진에 상한이 걸린 것 말고는 같은 경로다.

## 검토 뒤 고친 것

검토(e233289)가 결함 여섯 가지를 찾았다. 고치기 전 동작은 e233289의 `src`를 따로 풀어 `PYTHONPATH`로 앞에 두고 같은 입력으로 돌려 확인했다. 측정 파일은 `data/bench/guard5-fix/`(git이 무시하는 폴더)에 있다. 측정 기계는 12코어다.

### 1. docker로 띄운 LibreOffice의 메모리(f26dcdb)

- 원인: 컨테이너 안 soffice는 엔진 프로세스의 `RLIMIT_AS`를 받지 않는다. 검토 측정에서 1,050바이트 docx 폭탄으로 soffice.bin이 VmHWM 8,653MiB(VmPeak 9,040MiB)까지 썼고, 바깥 `ulimit -v`도 받지 않았다.
- 수정: `LibreOfficeBackend.command_line`이 `{memory_mib}` 자리표시에 그리는 파일 형식의 상한(`memory_limit_bytes`, 환경 변수 우선)을 MiB로 채운다. 점수판 기본 틀과 `render/backends.py`의 예시는 `--memory {memory_mib}m --memory-swap {memory_mib}m`을 넘긴다. `--memory-swap`을 같은 값으로 두어 스왑으로 넘치지 않게 한다. 자리표시가 없는 기존 틀은 그대로 돈다.
- 측정(새 기본 틀, 바깥 `ulimit -v 8000000`): 컨테이너 cgroup의 `memory.peak`를 컨테이너가 도는 동안 읽었다.

| 입력 | 결과 | 컨테이너 memory.peak / memory.max(MiB) | soffice.bin VmHWM(MiB) | 시간 |
|---|---|---|---|---|
| docx 폭탄(docx_grid_after) | LIMIT_EXCEEDED | 3,575 / 3,584 | 3,658 | 52.4초(검토 측정 고치기 전 144초) |
| pptx 폭탄(pptx_grid_columns) | LIMIT_EXCEEDED | 1,063 / 2,048 | 1,142 | 126.2초 |
| govuk__UKGT_1.27.docx package(1,867쪽) | 성공, RENDER_DEGRADED 0건, 조판 libreoffice 26.2.6.3 | 1,239 / 3,584 | 1,343 | 201.9초 |

VmHWM이 `memory.max`보다 조금 큰 것은 다른 cgroup이 먼저 읽어 들인 공유 라이브러리 쪽이 VmHWM에는 들고 이 cgroup에는 매겨지지 않기 때문이다. 컨테이너 상한만 50MiB로 고정한 틀로 정상 docx(govuk__CX_723.docx)를 돌리면 docker가 종료 코드 137로 끝나고, 문서 모델은 그대로 남은 채 `RENDER_DEGRADED`가 붙었다.

### 2. 그림 형식 상한(82db711)

- 원인: 그림도 기본값 2,048MiB를 썼다. 앞서 적은 그림 OCR 1,231MiB는 정상 최댓값이 아니었다.
- 측정(OCR 켬, package, 상한 7,000MiB로 넉넉히 두고 엔진 프로세스 VmPeak/VmHWM, MiB): 그림은 show_pdf_types_1.png(6362×8410)를 Lanczos로 키워 만들었다.

| 그림 | OpenBLAS 1스레드(고친 뒤 기본) | OpenBLAS 12스레드(고치기 전과 같은 값) |
|---|---|---|
| 6362×8410 png(원본) | 1,536 / 1,086 | 1,975 / 1,086 |
| 7016×9275 png(검토 사례) | 1,652 / 1,209 | 2,093 / 1,209 |
| A3 600dpi 7016×9933 png | 1,437 / 1,152 | 측정하지 않음 |
| A3 600dpi jpg | 1,420 / 1,135 | 측정하지 않음 |
| A2 600dpi 9933×14043 png | 2,214 / 1,900(parse 2,276) | 2,626 / 1,899 |
| A2 600dpi jpg | 2,158 / 1,872 | 측정하지 않음 |
| 10000×15000 png(화소 상한 1억 5천만에 닿음) | 2,297 / 2,001 | 측정하지 않음 |
| 10000×15000 jpg | 2,267 / 1,972 | 측정하지 않음 |

- OCR 모델이 없으면 그림 형식은 `MISSING_COMPONENT`로 0.6~0.7초에 끝나고 엔진 VmPeak는 251MiB 이하였다(`data/bench/guard5-fix/big.log`의 `.off` 줄 `s`·`top`). 같은 A3·A2 jpg를 한 쪽에 담은 스캔 pdf는 OCR 켬 872·1,053MiB, 끔 228·237MiB였다.
- 수정: 그림 형식 상한을 3,072MiB로 따로 둔다. 화소 상한에 닿는 그림 2,297MiB의 1.34배이고, 운영자가 OpenBLAS를 12스레드로 정한 A2(2,626MiB)도 들어간다. 화소 상한 그림의 VmHWM 2,001MiB는 TH-61(2GiB) 경계다. 그림의 메모리는 화소 상한이 먼저 막으므로 이 상한은 그 뒤를 받치는 값이다.
- 확인: 7016×9275, A2 600dpi, 10000×15000 png가 기본 상한에서 e233289는 `LIMIT_EXCEEDED`, 고친 뒤 성공이다.

### 3. XML 파서의 메모리 부족(9bc3c33)

- 원인: `engines/ooxml.py`의 `parse_part`가 `expat.ExpatError`를 모두 「XML이 깨졌다」(CORRUPT)로 바꿨다. 이름이 큰 요소 하나를 둔 바른 XML이 상한에 닿으면 expat이 `XML_ERROR_NO_MEMORY`를 내고 CORRUPT로 나갔다.
- 수정: `XML_ERROR_NO_MEMORY`만 `MemoryError`로 올린다. 엔진·출력 프로세스는 이미 `MemoryError`를 메모리 상한 `LIMIT_EXCEEDED`로 보고한다. `parse_part`를 쓰는 docx·pptx·xlsx·odt·ods·odp·hwpx가 모두 이 길을 탄다.
- 확인(이름 600MiB 요소 docx, 612KB): 상한 256·300·1,024·2,048MiB에서 e233289는 CORRUPT였고 고친 뒤에는 LIMIT_EXCEEDED였다. 기본 상한(docx 3,584MiB)에서 600·900MiB 입력은 고친 뒤 늘 `LIMIT_EXCEEDED`였고, 고치기 전 커밋(e233289)은 실행에 따라 CORRUPT 또는 `LIMIT_EXCEEDED`였다. 이 작업의 측정(`data/bench/guard5-fix/expat-before.txt`)에서는 `LIMIT_EXCEEDED`, 2라운드 검토의 측정(바깥 ulimit 있음·없음)에서는 6번 실행이 모두 CORRUPT였다. 어느 할당이 먼저 실패하느냐에 따라 갈린다.

### 4. 공유 변환의 출력 단계 실패(b0130ed)

- 원인: 엔진 프로세스가 변환을 맡은 요청(A)의 출력까지 만든다. A의 출력이 실패하면 서버가 그 오류로 진행 중 공유를 끝내, 같은 파일을 다른 outputs로 기다리던 요청(B)도 그 오류를 받았다.
- 수정: `EngineRun.in_output_stage`가 엔진이 정본을 다 만들고 출력 단계에 들어갔는지 기억한다. 서버는 그 뒤의 실패면 기다리던 요청에 `_ConversionAbandoned`를 넘기고, 기다리던 요청은 기존 규칙대로 스스로 다시 변환한다. 정본 단계의 실패(손상, 암호, 엔진 상한 초과)는 지금처럼 함께 받는다.
- 비용: A의 출력 단계가 실패했을 때만 B가 같은 문서를 한 번 더 변환한다. 공유 키에 outputs를 넣는 방법은 outputs가 다른 요청마다 늘 중복 변환하므로 고르지 않았다.
- 확인(md 머리글 폭탄, `docengine serve`, A=chunks, 1초 뒤 B=markdown): e233289는 A 422, B 422(서버 VmHWM 69MiB)였다. 고친 뒤에는 A 422, B 200(14.9초, 서버 VmHWM 524MiB)이었다. 서버 VmHWM이 오른 것은 B가 실제로 변환해 성공한 정본을 서버로 받기 때문이고, B 혼자 보낼 때와 같은 경로다.

### 5. 상한 아래 numpy import(b6c12c3)

- 원인: numpy 휠의 OpenBLAS는 import할 때 코어 수만큼 스레드 버퍼를 잡는다. `import numpy`만으로 주소 공간이 1·6·12코어(taskset)에서 119·319·559MiB였다. 상한을 건 뒤 처음 import하면 「Memory allocation still failed after 10 retries, giving up.」을 찍고 exit(1)로 끝나 ENGINE_CRASH가 됐다.
- 수정: 엔진·출력 프로세스가 상한을 걸기 전에, numpy를 아직 import하지 않았고 `OPENBLAS_NUM_THREADS`·`GOTO_NUM_THREADS`·`OMP_NUM_THREADS`가 모두 없으면 `OPENBLAS_NUM_THREADS=1`을 정한다. 이미 import했으면 그 주소 공간은 이미 상한에 더해진다. 1스레드면 코어 수와 상관없이 119MiB다.
- 확인(e233289 → 고친 뒤):

| 입력 | 상한 160MiB | 200 | 300 | 450 |
|---|---|---|---|---|
| hwp-multi-001.hwp | 성공 → 성공 | ENGINE_CRASH → LIMIT_EXCEEDED | ENGINE_CRASH → 성공 | ENGINE_CRASH → 성공 |
| 3-11월 시험지 hwp(2022 재저장) | LIMIT_EXCEEDED → LIMIT_EXCEEDED | 측정하지 않음 | ENGINE_CRASH → LIMIT_EXCEEDED | ENGINE_CRASH → 성공 |
| oasis__taxii-v2.1-os.docx.pdf | ENGINE_CRASH(1) → ENGINE_CRASH(SIGABRT) | 측정하지 않음 | ENGINE_CRASH → 성공 | ENGINE_CRASH → 성공 |

- OCR 시간: 그림 3건(6362×8410 png, PPT_1001115_eng_page_003.png, show_pdf_types_2.png)을 1스레드와 12스레드로 3번씩 번갈아 돌렸다. 7.2~7.5초 대 7.3~7.5초, 1.3~1.4초 대 1.3초, 9.8~9.9초 대 9.8~9.9초로 차이가 측정 흔들림 안이다. 정본은 timings를 비우면 같았다. OCR 모델(onnxruntime)은 스레드 수를 따로 2로 정하므로 OpenBLAS 스레드 수를 쓰지 않는다. 엔진 VmPeak는 249~441MiB 줄었다.

### 6. 명령줄 폭탄 시험의 단언 순서(7d27063)

종료 코드를 먼저 단언하고 stderr 끝을 실패 문구로 붙였다. 기존 단언은 그대로 두었다. 시험 수는 e233289에서 28건(단위 8, 명령줄 9, 서버 11)이었다.

### 고친 뒤 폭탄 9가지 재측정

바깥에 `ulimit -v 8000000`을 건 셸에서 LibreOffice를 새 docker 틀로 켜고 하나씩 돌렸다(f26dcdb의 작업 트리). 서버는 포트 18971에 띄우고 끝난 뒤 내렸다. 프로세스 메모리는 50ms마다 `/proc/<pid>/status`와 컨테이너 cgroup의 `memory.peak`를 읽은 최댓값이다(MiB).

| 모양 | 명령줄 결과(시간) | 명령줄 엔진 VmPeak | 서버 package | 서버 canonical,chunks | 서버 엔진 VmPeak 최댓값 | 컨테이너 memory.peak / max |
|---|---|---|---|---|---|---|
| docx_grid_after | LIMIT_EXCEEDED(53.6초) | 3,045 | 422 LIMIT_EXCEEDED | 422 LIMIT_EXCEEDED | 3,063 | 3,584 / 3,584 |
| html_filler_cells | LIMIT_EXCEEDED(16.6초) | 1,907 | 422 | 422 | 1,926 | LibreOffice 안 씀 |
| hwpx_long_section_number | LIMIT_EXCEEDED(49.9초) | 2,033 | 422 | 422 | 2,032 | LibreOffice 안 씀 |
| md_long_header_rows(명령줄 chunks) | LIMIT_EXCEEDED(8.9초) | 1,968 | 보내지 않음(package는 청크를 만들지 않음) | 422 | 2,036 | LibreOffice 안 씀 |
| md_one_column_rows | LIMIT_EXCEEDED(16.6초) | 2,047 | 422 | 422 | 2,047 | LibreOffice 안 씀 |
| ods_frame_table | LIMIT_EXCEEDED(12.9초) | 1,926 | 422 | 422 | 2,047 | 엔진이 조판 전에 끝남 |
| odt_covered_cells | LIMIT_EXCEEDED(20.6초) | 1,568 | 422 | 422 | 1,562 | 83~85 / 2,048 |
| pptx_grid_columns | LIMIT_EXCEEDED(125.7초) | 2,035 | 422 | 422 | 2,038 | 1,061~1,067 / 2,048 |
| xlsx_long_number_format | LIMIT_EXCEEDED(112.6초) | 1,643 | 422 | 422 | 2,047 | LibreOffice 안 씀 |

- 명령줄 9건 모두 종료 코드 3·`LIMIT_EXCEEDED`, 명령줄 프로세스 VmHWM은 69MiB 이하였다.
- 서버 17건 모두 422 `LIMIT_EXCEEDED`였고, 매번 서버가 살아 있었고 다음 `/v1/health`가 200이었다. 서버 VmPeak 222MiB, VmHWM 98MiB였다.
- docx 폭탄의 컨테이너는 `memory.peak`가 상한 3,584MiB에 닿아 docker가 soffice를 끝냈다. soffice.bin VmHWM은 3,662~3,669MiB로, 고치기 전 검토 측정 8,653MiB에서 줄었다.
- md·ods 사례 두 줄(`bombs.log` 17·19행, 서버 md_one_column_rows·ods_frame_table package)에서 `memory.max`가 숫자가 아닌(상한 없는) 컨테이너 soffice가 잡혔다. md는 LibreOffice를 부르지 않으므로, 같은 시각 이 기계에서 다른 세션이 예전 틀로 띄운 컨테이너로 본다(추론함). 표에서는 뺐다.

### 고친 뒤 회귀 확인(b55a7a3)

| 항목 | 결과 | 명령·비교 |
|---|---|---|
| H1 548건 | 536/548, together4와 문서별로 다른 문서 0건. big_file 그리기 211.8초로 통과(27분 39초) | `REA_HWP_CORPUS=<H1 말뭉치 폴더> uv run docengine bench --corpus h1 --engine docengine --jobs 1 --out data/bench/h1-guard5fix-b55a7a3`. 처리 시간 필드와 결과 파일 이름을 빼고 문서마다 비교했다 |
| 오피스 112건 | 83/112, together4와 다른 문서는 numfmt.pptx·customIndexedColors.xlsx 두 건(실행마다 흔들리는 문서)뿐이다. 상한에 걸린 문서 0건(20분 37초) | 새 docker 틀(`--memory {memory_mib}m --memory-swap {memory_mib}m`)을 `DOCENGINE_SOFFICE_COMMAND`로 주고 `--corpus o-office --jobs 3` |
| 출력 바이트(표본 10건: hwp 3, hwpx, docx, pptx, xlsx, pdf, png(OCR 켬), md) | 80건 모두 같다. 원시 바이트까지 같은 것 70건, 정본을 담은 출력(명령줄 parse·서버 canonical) 10건은 `engine_log.timings`만 다르다. 종료 코드·응답 코드도 모두 같다 | 명령줄 parse·md·chunks·package와 서버 package·canonical·markdown·chunks를 e233289 사본(예전 틀)과 이 작업 트리(새 틀)로 만들어 비교했다. 오피스 문서는 LibreOffice로 쪽 보기까지 그렸다 |

### 더한 시험(f14b567, cd7ba41, 0eebf84, fd1bfce)

| 시험 | 결함 | e233289(또는 고치기 직전)에서 |
|---|---|---|
| `test_xml_parser_out_of_memory_in_a_shared_part_reader_ends_with_limit_exceeded` | 3 | CORRUPT ≠ LIMIT_EXCEEDED 단언 실패 |
| `test_docx_whose_xml_parser_runs_out_of_memory_ends_with_limit_exceeded` | 3 | 같음 |
| `test_waiter_with_other_outputs_does_not_take_the_output_failure_of_the_shared_conversion` | 4 | `{'markdown': 422} != {'markdown': 200}` 단언 실패 |
| `test_engine_that_first_imports_numpy_under_the_memory_limit_does_not_crash` | 5 | 0eebf84판은 `'ENGINE_CRASH: 엔진 프로세스가 종료 코드 1로 끝났다' != '499500'` 단언 실패(12코어). fd1bfce가 시험 모듈 머리에 numpy를 들이는 import를 더한 뒤로는 e233289에서도 통과했다. d9ad5e9에서 고쳤다(아래 「2라운드 검토 뒤 고친 것」 A) |
| `test_soffice_command_template_fills_the_format_memory_limit`(docx·pptx 2건) | 1 | `(None, None) == ('3584m', '3584m')` 등 단언 실패 |
| `test_soffice_command_template_memory_limit_follows_the_environment` | 1 | `(None, None) == ('700m', None)` 단언 실패 |
| `test_benchmark_docker_soffice_command_limits_container_memory` | 1 | `(None, None) == ('3584m', '3584m')` 단언 실패 |
| `test_directly_run_soffice_inherits_the_conversion_process_address_space_limit` | 1 | 처음부터 통과(상속은 원래 됐다). 상한 걸기를 끈 변이에서 `assert 700MiB <= -1`로 실패하는 것을 확인했다 |
| `test_a2_600dpi_scan_image_converts_within_the_default_memory_limit` | 2 | LIMIT_EXCEEDED 단언 실패. 그림 상한만 2,048MiB로 되돌린 변이에서도 실패한다 |

A2 그림 시험은 OCR 모델이 있을 때만 돈다(`test_req_eng_030_ocr.py`의 `needs_models`를 그대로 쓴다).

fd1bfce 커밋 메시지는 「e233289 코드에서 자리표시·기본 틀 시험 5건이 단언 실패」라고 적었지만 틀 시험은 4건이다(docx·pptx 틀, 환경 변수, 점수판 틀). 폭탄 시험 20건을 뺀 18건을 fd1bfce의 시험 파일로 다시 돌린 값은 다음과 같다(`data/bench/guard5-fix2/fd1bfce-e233289.out`·`fd1bfce-fd1bfce-src.out`의 요약 줄). e233289 src에서는 8건이 실패했고, 그 가운데 fd1bfce가 더한 시험은 틀 4건과 A2 그림 1건이다(나머지 3건은 결함 3·4 시험). fd1bfce 자신의 src에서는 틀 4건만 실패했다. 틀을 고친 f26dcdb가 fd1bfce 뒤에 있고, 그림 상한을 고친 82db711은 앞에 있기 때문이다. 폭탄 시험 20건은 fd1bfce에서 돌리지 않았다.

## 2라운드 검토 뒤 고친 것

2라운드 검토(e23a575)는 결함 1~4·6이 해소됐다고 확인했고, 결함 5(OpenBLAS)에 관한 두 가지를 지적했다.

### A. numpy 시험이 퇴보를 잡지 못함(d9ad5e9)

- 원인: spawn 자식은 엔진 클래스를 풀려고 그 클래스를 정의한 모듈을 import한다. `NumpyImportingEngine`이 있던 시험 모듈은 fd1bfce부터 머리에서 `test_req_eng_030_ocr`를 import했고, 그 모듈이 numpy를 import한다. 그래서 상한과 `_limit_blas_threads` 전에 numpy가 이미 들어와, 시험이 고치기 전 코드에서도 통과했다.
- 수정: 엔진을 numpy를 들이지 않는 도우미 모듈 `tests/acceptance/numpy_engines.py`로 옮겼다. 엔진의 `parse`는 numpy를 import하기 전에 `sys.modules`에 numpy가 있으면 실패한다. 다른 모듈이 다시 numpy를 미리 들여도 시험이 조용히 통과하지 않는다.
- 확인(`data/bench/guard5-fix2/` 아래 사본으로 각 1번). 앞 네 조건의 출력은 `numpy-test-conditions.out`에 있고, 다섯째 조건의 출력은 파일로 남기지 않았다. 셋째 조건의 「최종 src」는 B의 분류를 넣은 ae7e07e이고, 분류를 되돌린 뒤 같은 변형은 ENGINE_CRASH로 단언 실패한다(아래 「3라운드 검토 뒤 되돌린 것」):

| 조건 | 결과 |
|---|---|
| e233289 src를 `PYTHONPATH`로 줌 | 단언 실패 `'ENGINE_CRASH: 엔진 프로세스가 종료 코드 1로 끝났다' == '499500'` |
| e23a575 src에서 `OPENBLAS_NUM_THREADS=1` 설정만 지운 변형 | 같은 단언 실패 |
| 최종 src(B의 분류 포함)에서 같은 설정만 지운 변형 | 단언 실패 `'LIMIT_EXCEEDED: 변환 프로세스 메모리가 상한 300MiB를 넘었다. …' == '499500'` |
| 최종 코드 | 통과 |
| 도우미 머리에 `import numpy`를 잠시 넣음 | 단언 실패 `RuntimeError: 상한을 걸기 전에 numpy가 이미 import됐다` |

### B. 상한 아래 OpenBLAS 버퍼 할당 실패(a3d5e5f, 시험 29c3575, cf4440b에서 되돌림)

이 분류는 3라운드 검토가 처리 시간 상한 퇴보를 재현해 cf4440b에서 되돌렸다(아래 「3라운드 검토 뒤 되돌린 것」). 이 절은 분류를 넣었을 때의 기록이다.


- 원인: OpenBLAS를 한 스레드로 두어도 상한을 180·200MiB로 낮추면 `3-11월_실전_통합_2022.hwp`의 BLAS 계산이 버퍼를 잡지 못한다. OpenBLAS는 「OpenBLAS error: Memory allocation still failed after 10 retries, giving up.」을 stderr에 찍고 C의 `exit(1)`을 부른다. 파이썬 `MemoryError`를 거치지 않으므로 엔진 프로세스는 보고 없이 끝나고 ENGINE_CRASH가 됐다. 기본 상한에서는 나지 않았다.
- 고른 길: 엔진 프로세스의 stderr를 호출자가 받아 그 문구를 알아보는 분류를 넣었다. 리눅스에서는 엔진 프로세스가 시작할 때 fd 2를 호출자에게 가는 통로로 바꾼다. 호출자는 엔진 메시지를 기다리는 동안 그 통로에 온 것을 곧바로 자기 stderr(fd 2)로 넘기고 끝 4KiB를 보관한다. 엔진이 보고 없이 끝났을 때 종료 코드가 1이고 보관한 끝부분에 OpenBLAS의 할당 실패 문구가 있을 때만 메모리 상한 `LIMIT_EXCEEDED`로 본다.
- 이유: 그 문구는 OpenBLAS가 버퍼 할당을 다시 시도하다 포기할 때 찍는 문구다(문구 내용과 측정한 hwp·BLAS 곱셈 두 경우로 확인했고, OpenBLAS 소스는 읽지 않았다). 두 경우 모두 문구 바로 뒤에 종료 코드 1로 끝났다. 엔진은 상한(`RLIMIT_AS`)을 건 프로세스에서 돌므로, 종료 코드 1과 이 문구가 함께 있으면 상한 아래에서 메모리가 모자랐다고 볼 근거가 있다. 종료 코드 1만으로는 가르지 않는다. 엔진 프로세스 안에서 그 문구를 알아차리는 길은 `exit(1)`이 파이썬으로 돌아오지 않아 쓸 수 없다.
- 비용: 엔진의 stderr는 호출자가 엔진 메시지를 기다릴 때 넘어간다. 호출자가 쪽을 늦게 받아 가면 엔진의 stderr 쓰기도 통로 버퍼(64KiB)가 찬 뒤에는 기다린다. 처리 시간 상한에 미치는 영향은 이때 측정하지 않았고, 3라운드 검토가 상한이 지켜지지 않는 경우를 재현했다.
- 확인: `3-11월_실전_통합_2022.hwp`를 바깥에 `ulimit -v 8000000`을 건 셸에서 `DOCENGINE_MEMORY_LIMIT_MIB`를 바꿔 `docengine parse`로 2번씩 돌렸다(`data/bench/guard5-fix2/lowlimit/rows.json`의 `code`·`openblas_line`). 고치기 전은 d9ad5e9 src(e23a575와 src가 같다)를 `PYTHONPATH`로 준 것이다.

| 상한 | 고치기 전 | 고친 뒤 | OpenBLAS 문구 |
|---|---|---|---|
| 180MiB | ENGINE_CRASH(종료 코드 1) 2/2 | LIMIT_EXCEEDED 2/2 | 두 쪽 모두 stderr에 나옴 |
| 200MiB | ENGINE_CRASH(종료 코드 1) 2/2 | LIMIT_EXCEEDED 2/2 | 두 쪽 모두 stderr에 나옴 |
| 220MiB | LIMIT_EXCEEDED 2/2 | LIMIT_EXCEEDED 2/2 | 없음 |

- 시험: `test_engine_ended_by_openblas_running_out_of_memory_under_the_limit_ends_with_limit_exceeded`는 상한 400MiB에서 메모리를 8MiB만 남기고 512×512 곱셈을 부르는 실제 엔진을 돌린다. 분류를 넣기 전 코드에서 `(ENGINE_CRASH, False) != (LIMIT_EXCEEDED, True)`로 단언 실패했다. `test_engine_process_stderr_reaches_the_callers_stderr`는 통로로 옮긴 뒤에도 엔진 stderr가 호출자 stderr에 나오는지 본다. 종료 코드 1이지만 문구가 없는 경우가 ENGINE_CRASH로 남는 것은 기존 `test_req_eng_006_pages_before_crash_are_delivered_then_crash`가 본다.
- 범위: 출력 생성 프로세스(`CappedCall`)는 stderr를 받지 않는다. 출력 생성 경로에서 numpy를 import하는 모듈은 코드 검색으로 찾지 못했다(numpy를 import하는 모듈은 `engines/image`의 `decode`·`ocr`·`page_tables`뿐이고, 엔진만 부른다).

### C·D. 기록 바로잡기

- 결함 3의 기본 상한 결과를 「고치기 전 커밋(e233289)은 실행에 따라 CORRUPT 또는 `LIMIT_EXCEEDED`」로 고쳤다(위 3번).
- fd1bfce 단독 실패 수를 측정 범위와 함께 고쳤다(위 「더한 시험」 끝).

## 3라운드 검토 뒤 되돌린 것(cf4440b)

3라운드 검토(ae7e07e)가 위 B의 stderr 중계에서 처리 시간 상한이 지켜지지 않는 퇴보를 재현했다. 지휘자는 분류를 되돌리고, 그 분류가 고치려던 경우를 한계로 남기기로 정했다. 중계를 다시 만드는 일은 후속 과제다.

- 퇴보: 엔진이나 엔진이 띄운 프로그램이 stderr에 계속 쓰고 호출자 stderr가 그보다 느리면, 호출자가 엔진 메시지를 기다리는 반복(`_wait_for_message`)이 상한 시각을 넘긴 뒤에도 통로에 남은 stderr를 넘기느라 돌아오지 않았다. 호출자는 자기 stderr에 막힌 채로 쓰므로 통로에는 늘 데이터가 남는다. 엔진이 끝난 뒤 남은 stderr를 비우는 `drain`도 쓰는 쪽을 쥔 자식이 계속 쓰면 끝나지 않을 수 있었다.
- 판단: 분류가 고치려던 경우(상한 180·200MiB의 hwp 한 문서에서 OpenBLAS가 exit(1)해 `ENGINE_CRASH`가 됨)는 기본 상한에서 나지 않는다. 시간 상한이 지켜지지 않는 문제는 기본 메모리 상한에서도 난다(아래 재현은 메모리 상한을 기본값으로 두고 돌렸다).
- 수정: 29c3575(시험)와 a3d5e5f(분류·중계)를 되돌렸다. a3d5e5f에 함께 들어 있던 `_limit_blas_threads` 독스트링 수정은 남겼다. cf4440b에서 `git diff e23a575 -- src/docengine/engines/worker.py`에 남은 차이는 그 독스트링 한 줄이다. 그 뒤 문서 커밋에서 같은 파일 주석의 단위와 문구만 고쳤다.

재현: 검토의 실험 엔진(`moderate-spew-forever`는 200바이트 줄을 0.2ms마다, `self-spew-forever`는 64KiB 덩어리를 쉬지 않고 stderr에 쓴다. `child-spew-forever`는 자식 `yes`가 stderr에 쓰고 엔진은 멈춘다)을 시간 상한 3초로 돌리고, 호출자 stderr는 4KiB를 10ms마다 읽는(약 400KB/s) 느린 소비자 파이프로 두었다. 바깥 시한은 40초다. 엔진마다 2번씩 돌렸다(`data/bench/guard5-revert/results.jsonl`의 `rc`·`run_one.seconds`·`run_one.outcome`, 스크립트는 같은 폴더의 `measure.py`와 `rev/`).

| src | 결과(엔진 3가지 × 2번) | 걸린 시간 |
|---|---|---|
| ae7e07e(분류·중계 있음) | 6건 모두 바깥 시한 40초까지 끝나지 않음(rc 124) | 40.0초 이상 |
| e23a575(분류 넣기 전) | 6건 모두 `LIMIT_EXCEEDED`(처리 시간이 상한 3.0초를 넘었다) | 4.11초 |
| cf4440b(되돌림) | 6건 모두 `LIMIT_EXCEEDED`(처리 시간이 상한 3.0초를 넘었다) | 4.11초 |

검토는 같은 재현에서 ae7e07e가 40초까지 끝나지 않았고 e23a575가 4.39초에 끝났다고 보고했다. 이 표의 4.11초는 결과를 받을 때까지의 시간이고, 프로세스를 띄우는 시간까지 넣은 바깥 측정은 4.36~4.45초였다(`wall_seconds`).

numpy 시험(`test_engine_that_first_imports_numpy_under_the_memory_limit_does_not_crash`)을 되돌린 코드로 다시 확인했다(`data/bench/guard5-revert/numpy/`의 `e233289.out`·`noblas.out`·`final.out`).

| 조건 | 결과 |
|---|---|
| e233289 src를 `PYTHONPATH`로 줌 | 단언 실패 `'ENGINE_CRASH... 종료 코드 1로 끝났다' == '499500'` |
| cf4440b src에서 `OPENBLAS_NUM_THREADS=1` 설정만 지운 변형 | 같은 단언 실패 |
| cf4440b src | 통과 |

## 남은 한계

- 리눅스에서만 지켜진다. macOS·Windows에서는 컨테이너 메모리 상한이 따로 필요하다.
- 파이썬 API는 엔진만 묶는다. `api.parse`가 돌려준 정본으로 호출자가 `api.to_json`·`api.chunk`를 부르면 호출자 프로세스에서 상한 없이 돈다.
- 서버는 결과 보관을 위해 변환에 성공한 정본을 서버 프로세스로 받는다. 상한 아래에서 큰 정본을 만드는 입력(예: 출력 단계가 작은 outputs=markdown)은 서버 프로세스 메모리를 그 정본 크기만큼 쓴다. 상한은 프로세스마다 걸리므로 동시 요청 수만큼 곱해진다.
- `/v1/render`·`/v1/locate`는 요청에 실린 정본 JSON을 서버 프로세스에서 읽고 그린다. 이 노드는 문서 변환 경로만 묶었고 이 두 처리기는 바꾸지 않았다.
- rea-hwp(Rust) 안에서 할당이 실패하면 파이썬 `MemoryError`가 아니라 프로세스 중단(SIGABRT)이 될 수 있다(추론, 측정하지 않음). 그때는 `ENGINE_CRASH`로 끝난다.
- docx 상한의 여유가 16%다(위 「상한 값」).
- docker 클라이언트는 주소 공간 상한이 1,953MiB(2,000,000KiB) 아래이면 시작이 흔들리므로 LibreOffice 형식의 상한은 2,048MiB 밑으로 내릴 수 없다. 상한 200MiB에서는 docker 클라이언트(Go 런타임)가 시작하지 못하고 쪽 보기가 RENDER_DEGRADED로 끝났다(측정함).
- docker 명령 틀에 `{memory_mib}`를 넘기지 않으면 컨테이너 안 soffice는 묶이지 않는다. 운영자가 따로 정한 틀은 이 사실을 확인해야 한다. 컨테이너 상한은 엔진 프로세스 상한과 따로 걸리므로 LibreOffice를 쓰는 변환 하나는 형식 상한의 두 배까지 쓸 수 있다.
- 상한을 수백 MiB로 낮추면 네이티브 코드가 할당에 실패해 abort하거나 exit(1)한다. 기본보다 훨씬 낮은 상한(측정: 180·200MiB의 hwp 한 문서, `3-11월_실전_통합_2022.hwp`)에서는 OpenBLAS가 버퍼를 잡지 못하고 exit(1)해 `ENGINE_CRASH`로 끝난다. 기본 상한에서는 나지 않는다. taxii pdf는 상한 160·200MiB에서 SIGABRT, 250MiB에서 「cannot allocate memory for thread-local data」(glibc)로 ENGINE_CRASH였다(측정함). 기본 상한에서는 나지 않았다.
- 운영자가 `OPENBLAS_NUM_THREADS`·`GOTO_NUM_THREADS`·`OMP_NUM_THREADS`를 크게 정하면 그 값을 따르므로 numpy import가 그만큼 주소 공간을 더 쓴다. 12코어보다 많은 기계는 측정하지 못했다(이 기계의 OpenBLAS는 스레드 수를 코어 수 12에서 멈춘다).
