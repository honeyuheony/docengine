# mission-16 bundle20 노드: 사내 반입 검사에 맞춘 오프라인 서버 묶음 구성

이 문서는 mission-16의 `bundle20` 노드(출발 커밋 `develop` `047b8bb`, 브랜치 `mission/bundle20`)에서 한 일과 실측 결과를 정리합니다. 작업 중 develop에 txt·html·md·csv 쪽 보기(textpage20, `ae7322c`)가 병합되어 병합 커밋 `a76151b`로 받았고, 최종 검증은 그 커밋으로 만든 묶음으로 했습니다(7절). 서버 이미지용 오프라인 묶음(`tools/build_offline_bundle.py --server-image`)이 사내 반입 검사를 통과하도록 묶음 구성 세 곳을 고치고, 새 묶음으로 두 기반 이미지에서 서버 이미지를 다시 검증했습니다.

## 1. 배경: 사내 반입 검사 결과와 요구 세 가지

perlb20 노드는 perl을 지운 기반 이미지로도 빌드할 수 있도록 묶음에 Debian 13 `perl-base` `.deb`를 넣었습니다. 운영자가 그 묶음을 사내 반입 검사에 넣은 결과는 다음과 같습니다.

- 패키지 취약점 검사(본검사, 96패키지)에서 perl-base `.deb`(5.40.1-6+deb13u1)는 검출 0건으로 통과했습니다.
- 본검사를 막은 것은 Debian 13 `libxml2_2.12.7+dfsg+really2.9.14-2.1+deb13u3` 하나였습니다(CRITICAL 1건 CVE-2026-6653, HIGH 6건).
- 사전 검사는 확장자 없는 파일을 분류할 수 없는 파일로 보고 HIGH로 막았습니다. 지적받은 파일은 해시 목록 `SHA256SUMS`와 LibreOffice 공식 tarball 안 `readmes/README_en-US`였습니다.

여기서 나온 요구와 이번 노드의 처리는 아래 표와 같습니다.

| 요구 | 처리 | 커밋 |
|---|---|---|
| C6-1: 런타임 `.deb` 목록에서 `libxml2`를 뺀다 | `LIBREOFFICE_APT_PACKAGES`에서 빼고, apt가 다른 패키지의 의존으로 `libxml2` `.deb`를 끌어오면 묶음을 만들지 않고 실패하게 함 | `d44915c` |
| C6-2: 해시 목록 이름을 `SHA256SUMS.txt`로 바꾼다 | 도구·`deploy/verify.sh`·`INSTALL.md` 안내·README·운영 문서·시험을 함께 바꿈 | `0e7fc27` |
| C6-3: LibreOffice tarball 대신 해시 확인한 `DEBS/*.deb`만 담는다 | tarball은 묶음 밖 임시 폴더에 받아 고정 SHA-256과 대조하고 `<최상위>/DEBS/*.deb`만 `libreoffice/DEBS/`로 꺼냄. Dockerfile은 그 `.deb`를 `SHA256SUMS.txt`와 다시 대조하고 설치 | `7124ae6`(구조), `2363f07` |
| C6-4: 확장자 없는 파일은 최상위 `Dockerfile` 하나뿐 | 도구가 묶음을 다 만든 뒤 검사해 어기면 종료 코드 1, 시험으로 지킴 | `df7fbb9` |

`Dockerfile`을 예외로 둔 것은 운영자 판단(2026-12-17, 빌드 파일은 반입 정책에서 논외)입니다. `.whl`·`.deb` 같은 압축 파일 안은 검사 범위가 아닙니다. wheel 안 `METADATA`·`WHEEL`·`RECORD`와 `.deb` 안 설치 파일은 각 규격이 정한 이름이라 바꿀 수 없고, 이번 반입 검사에서 `.whl`·`.deb`가 든 묶음이 본검사를 통과했으며 확장자 없는 파일로 지적받은 것이 위 두 파일뿐이었기 때문입니다.

## 2. 결과 요약

| 끝선 | 결과 | 근거 |
|---|---|---|
| `c1`: 계약 C6-1·C6-2·C6-3: bundle에서 libxml2가 빠지고 체크섬 파일이 SHA256SUMS.txt이며 LibreOffice는 해시 확인한 DEBS/*.deb만 libreoffice/DEBS/에 담기고, 완성 bundle 폴더의 확장자 없는 파일이 Dockerfile 하나뿐이라는 시험이 통과한다 | 통과 | 3절, 4절(전후 목록), 8절(시험 81건 통과) |
| `c2`: 계약 C6-4: 새 bundle로 perl 없는 기반과 python:3.12-slim 두 경우 --network none --no-cache 빌드, verify.sh(hwp5·hwpx·docx·txt 변환), 모든 층 perl 검사가 통과하고 이미지 안 시스템 libxml2.so.2를 쓰는 파일이 0개다 | 통과 | 5절(ldd 전수 0개), 7절(두 기반 빌드·verify.sh·층 검사, `a76151b` 묶음) |

## 3. 바꾼 것

### 3.1 시스템 libxml2 제외(C6-1)

`libxml2`가 목록에 들어온 경위를 `git log -L`과 `git show`로 확인했습니다.

- `LIBREOFFICE_APT_PACKAGES`는 커밋 `cb5febf`(2026-12-12, 「오프라인 서버 컨테이너 이미지 정의와 묶음 준비 옵션 추가」)에서 처음 생겼고, 그때부터 `libxml2`가 들어 있었습니다. 상수 주석과 글꼴 목록 주석이 `tools/m0/libreoffice/Dockerfile`을 출처로 적고 있습니다.
- `tools/m0/libreoffice/Dockerfile`은 측정용 LibreOffice 컨테이너이고, `libxml2`가 든 `apt-get install` 줄은 공개 저장소 시작 커밋 `6acb5a2`(2026-11-12)부터 그대로입니다. 그 줄에 `libxml2`를 넣은 이유를 적은 기록은 찾지 못했습니다. LibreOffice를 Debian에 설치할 때 흔히 쓰는 의존 목록을 옮긴 것으로 보입니다.
- LibreOffice 26.2.6.3 배포본은 자체 `program/libxml2.so.16`을 내장하고, 실제 이미지에서 시스템 `libxml2.so.2`를 찾는 파일은 없었습니다(5절). 그래서 목록에서 빼도 쓰는 곳이 없습니다.

목록에서 빼기만 하면 다른 런타임 패키지가 의존으로 `libxml2`를 끌어올 때 모르고 지나칩니다. 그래서 `download_libreoffice_runtime_debs`가 받은 `.deb` 가운데 패키지 이름이 정확히 `libxml2`인 것이 있으면 `BundleFailed`(종료 코드 1)로 끝나게 했습니다. 실제 묶음에서는 `apt/libreoffice/` `.deb`가 52개에서 51개로 줄었고 `libxml2` `.deb`는 의존으로도 들어오지 않았습니다. 직접 지정 런타임 라이브러리 목록을 적은 `THIRD_PARTY.md`도 12개로 고쳤습니다.

### 3.2 해시 목록 이름(C6-2)

`HASH_LIST_NAME`을 `SHA256SUMS.txt`로 바꿨습니다. `grep -rn "SHA256SUMS"`로 찾은, 이 이름을 읽는 곳은 다음과 같고 모두 고쳤습니다.

- `tools/build_offline_bundle.py`(목록 쓰기와 `INSTALL.md` 안내)
- `deploy/verify.sh`(1단계 해시 대조)
- `README.md`, `docs/ops/README.md`, `docs/pilot.md`(설치·반입 안내)
- `tests/acceptance/test_deploy_container_config.py`(verify.sh를 가짜 `docker`로 돌리는 시험의 묶음 준비)

`deploy/Dockerfile`과 `deploy/check_image_layers.py`는 이 이름을 읽지 않았고, `bundle.json`에도 이 이름을 적은 필드가 없었습니다. C6-3 뒤로는 Dockerfile이 `SHA256SUMS.txt`를 읽습니다(3.3절). 지난 기록(`docs/mission/*`, `docs/release/*`)의 `SHA256SUMS` 18곳은 그때의 사실이므로 고치지 않았습니다.

### 3.3 LibreOffice `.deb`만 담기(C6-3)

- 구조 변경 `7124ae6`에서 tarball 받기·재시도·SHA-256 대조를 `fetch_libreoffice_tarball`로 떼어 냈습니다.
- `stage_libreoffice_debs`는 tarball을 묶음 밖 임시 폴더(`tempfile`)에 받아 고정 SHA-256(`fd0e8f8f…303e0bc`)과 대조합니다. 다르면 묶음에 아무것도 남기지 않고 실패합니다. 같으면 `<최상위>/DEBS/*.deb`에 해당하는 일반 파일만 `libreoffice/DEBS/<파일 이름>`으로 꺼냅니다. 파일 이름만 쓰므로 tar 항목 경로가 묶음 밖을 가리켜도 묶음 밖에 쓰지 않습니다. `.deb`가 하나도 없으면 실패합니다.
- `bundle.json`의 `server_image.libreoffice`에는 출처 기록 `source_tarball`(`name`, `sha256`, `bytes`, `origin`)과 꺼낸 `.deb` 목록 `libreoffice_debs`(`file`, `sha256`, `bytes`)를 적습니다. 꺼낸 `.deb`의 해시는 `SHA256SUMS.txt`에도 들어갑니다. 실제 묶음의 값은 `LibreOffice_26.2.6.3_Linux_x86-64_deb.tar.gz`, SHA-256 `fd0e8f8f2408dd2e5b90286e60f3f97cf566ba441cd48cfc5bcc68067303e0bc`, 217,285,735바이트, `.deb` 42개입니다.
- `deploy/Dockerfile`은 `ARG LIBREOFFICE_TARBALL`·`ARG LIBREOFFICE_SHA256`과 tar 풀기를 지웠습니다. 대신 `libreoffice/DEBS/*.deb`의 수가 `SHA256SUMS.txt`의 `libreoffice/DEBS/` 줄 수와 같은지 보고, 그 줄들을 `sha256sum -c --strict`로 대조한 뒤 `dpkg -i /tmp/bundle/libreoffice/DEBS/*.deb`로 설치합니다. 전에는 Dockerfile에 tarball 해시를 고정해 두고 빌드 때 대조했습니다. 지금은 원본 tarball의 고정 해시를 묶음을 만들 때 대조하고, 빌드 때는 묶음 안 해시 목록과 대조합니다. 빌드 때 대조는 반입 중 손상을 잡지만, 해시 목록까지 함께 바꾼 묶음은 잡지 못합니다. 이는 apt `.deb`(전부터 빌드 때 대조하지 않음)와 같은 수준입니다.
- 이 대조 셸 조각은 가짜 묶음으로 정상·`.deb` 변조·목록에 없는 `.deb` 세 경우를 돌려 종료 코드 0·1·1을 확인했습니다.

### 3.4 확장자 없는 파일 검사(C6-4)

`build_bundle`은 해시 목록까지 쓴 뒤 `files_without_extension`으로 묶음 폴더의 모든 파일 이름을 봅니다. 이름에 확장자가 없는 파일이 최상위 `Dockerfile` 말고 하나라도 있으면 그 경로를 적어 `BundleFailed`로 끝납니다. 하위 폴더의 `Dockerfile`, 점으로 시작하는 이름(`.hidden`)도 확장자 없는 파일로 셉니다.

### 3.5 verify.sh의 hwpx·txt 변환 확인(커밋 `ef9ea04`)

- hwpx: 서버의 준비 확인용 최소 hwpx(`readiness._minimal_hwpx`)는 쪽 정의(`hp:pagePr`)가 없어 쪽 보기 대신 `RENDER_DEGRADED`와 흐름 보기로 끝납니다. 그래서 verify.sh 안에서 A4 쪽 정의와 한 문단을 가진 hwpx를 만들고, 패키지 변환이 쪽 1개 이상이며 `RENDER_DEGRADED`가 없는지 봅니다.
- txt: 패키지 변환이 완성(`complete.json`)되고 `RENDER_DEGRADED`가 없는지, markdown 출력에 본문 둘째 줄이 있는지 봅니다. develop에서 받은 txt 쪽 보기 규칙에 따라 LibreOffice를 넣은 이미지는 쪽 1개 이상, 뺀 이미지는 경고 없는 흐름 보기(쪽 0개)여야 합니다(커밋 `fa8a9b3`). 처음 넣은 확인(`ef9ea04`)은 txt 쪽 보기가 병합되기 전이라 쪽 수를 보지 않았습니다.
- 동시 부하 표본에 hwpx를 더해 14건으로 늘렸습니다.

### 3.6 perlb20 검토 minor 세 건

| 지적 | 처리 |
|---|---|
| `check_image_layers.py`: `manifest.json`의 `Layers`가 비면 층 0/0개로 통과(종료 0)하고, 없는 `--deb`·깨진 tar·JSON은 파이썬 예외(종료 1)로 끝남 | 층이 없는 manifest, 읽지 못한 `.deb`·ar 머리, tar로 읽히지 않는 `docker save` 출력, JSON이 아니거나 `Layers`가 없는 manifest를 모두 종료 코드 2와 원인 메시지로 끝냄(커밋 `5dd42f1`, 시험 5건) |
| `docs/ops/README.md`: perl-base `.deb`가 반입 검사에 걸리면 「원본 `python:3.12-slim`을 반입해 같은 묶음으로 빌드」한다는 문장은 같은 묶음에 `.deb`가 그대로 있어 모순 | `--server-image` 묶음에는 기반과 관계없이 perl-base `.deb`가 늘 들어가므로 그때는 완성 이미지를 반입한다고 고치고, 2026-12-17 검사에서 그 `.deb`가 통과했다는 사실을 적음. `README.md`의 같은 문장도 고침 |
| `docs/mission/perlb20.md` 5.2절의 「항목 26,719개가 같고」 | 지난 기록이라 고치지 않고 여기에 정정합니다: 두 기반 모두 항목 26,719개 가운데 26,685개는 모든 열이 같고, 나머지 디렉터리 34개는 크기와 링크 수만 다릅니다 |

## 4. 확장자 없는 파일 전후 목록

검사 스크립트는 묶음 폴더를 순회해 확장자 없는 파일 이름을 셉니다(전에는 tarball 안까지 함께 봤습니다).

| 묶음 | 폴더의 파일 수 | 확장자 없는 파일 |
|---|---:|---|
| 전: perlb20 `bundle-acd309c` | 89(tarball 안 파일 43개를 더하면 132) | `Dockerfile`, `SHA256SUMS`, tarball 안 `LibreOffice_26.2.6.3_Linux_x86-64_deb/readmes/README_en-US` |
| 후: 이번 `bundle-df7fbb9`(커밋 `df7fbb9`로 만듦) | 129 | `Dockerfile` |

전 묶음의 wheel 23개 안에는 `METADATA`·`WHEEL`·`RECORD`·`LICENSE` 등 확장자 없는 항목이 89개 있고, `.deb` 안에도 `usr/bin/tini` 같은 파일이 있습니다. 1절의 이유로 검사 범위 밖입니다.

## 5. 시스템 libxml2 의존 전수 확인(ldd)

완성 이미지 안의 모든 일반 파일(`/proc`·`/sys`·`/dev` 제외, 기호 링크 제외) 가운데 ELF 머리를 가진 파일마다 컨테이너 안에서 `ldd`를 돌렸습니다(원자료 `ldd_survey.py`, `ldd/*.json`). 읽지 못한 파일 13개는 `/etc/shadow`·잠금 파일 같은 비ELF 파일입니다.

| 이미지 | ELF 파일 | LibreOffice(`/opt/libreoffice26.2`) | `/opt/venv` | `/usr/lib` | `/usr/local` | 그 밖(`/usr/bin` 등) | 시스템 `libxml2.so.2`를 찾는 파일 | `libxml2`가 나오는 파일 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| 전: `perlb20-noperl-lo1`(시스템 libxml2 설치됨) | 1,130 | 268 | 56 | 447 | 82 | 277 | 0 | 121개, 모두 `libxml2.so.16 => /opt/libreoffice26.2/program/libxml2.so.16` |
| 후: `bundle20-noperl-lo1` | 1,129 | 268 | 56 | 446 | 82 | 277 | 0 | 같은 121개, 같은 줄 |
| 후: `bundle20-slim-lo1` | 1,129 | 268 | 56 | 446 | 82 | 277 | 0 | 같은 121개, 같은 줄 |

- 전후 ELF 집합의 차이는 `/usr/lib/x86_64-linux-gnu/libxml2.so.2.9.14` 하나(빠짐)뿐이고, 두 기반의 ELF 집합은 같습니다.
- 의존을 찾지 못하는 파일 17개는 전후가 똑같습니다. LibreOffice의 GTK·Qt·KDE 화면 플러그인, GStreamer·Java·Firebird 연결 모듈, 파이썬 `_tkinter`·`_crypt` 같은, 머리 없는(headless) 변환에 쓰지 않는 모듈입니다. 그 가운데 `libxml2.so.2`를 찾는 것은 없습니다.
- libxml2를 자체로 묶은 파일: 이름에 `libxml2`가 든 ELF는 `/opt/libreoffice26.2/program/libxml2.so.16` 하나입니다. libxml2 공개 함수 이름(`xmlReadMemory`, `xmlParseMemory`, `xmlSAX2StartElementNs`)이 든 ELF 4개도 모두 LibreOffice 안(내장 `libxml2.so.16`과 그것을 링크한 3개)입니다. 묶음 wheel에는 `lxml`이 없고, `/opt/venv`의 파이썬 확장 모듈 56개 가운데 libxml2를 묶거나 링크한 것은 없습니다.

## 6. LibreOffice 변환 확인(docx·pptx·xlsx·odt, txt·html·md·csv)

표본 8종을 이미지 안에서 `--network none`, `--tmpfs /tmp`로 돌렸습니다(원자료 `lo_convert_check.py`, `lo-samples/`, `lo-convert-*/lo-convert.json`, `lo-convert-compare.txt`). 각 표본마다 (가) `soffice --headless --convert-to pdf`를 직접 부르고, (나) `docengine package`로 패키지를 만들어 `canonical.json`과 쪽 SVG의 SHA-256을 남겼습니다. 비교 기준은 시스템 libxml2가 깔린 perlb20 이미지입니다.

| 표본 | `soffice` 직접 변환(세 이미지 같음) | `docengine package` 쪽 수·경고 | 세 이미지의 `canonical.json`·쪽 SVG |
|---|---|---|---|
| docx | rc 0, PDF 29,433바이트, 1쪽 | 1쪽, `LINK_UNRESOLVED` | 같음 |
| pptx | rc 0, 15,223바이트, 1쪽 | 1쪽 | 같음 |
| xlsx | rc 0, 21,660바이트, 1쪽 | 0쪽 | 같음 |
| odt | rc 0, 13,034바이트, 1쪽 | 1쪽 | 같음 |
| txt | rc 0, 18,061바이트, 1쪽 | 0쪽(흐름 보기) | 같음 |
| html | rc 0, 797,176바이트, 19쪽 | 0쪽(흐름 보기) | 같음 |
| md | rc 0, 28,147바이트, 1쪽 | 0쪽(흐름 보기) | 같음 |
| csv | rc 0, 15,704바이트, 1쪽 | 0쪽(흐름 보기) | 같음 |

위 표는 textpage20을 받기 전 묶음(`bundle-df7fbb9`)으로 만든 이미지의 결과라 txt·html·md·csv가 흐름 보기입니다. xlsx 표본의 0쪽도 perlb20 이미지와 같은 결과입니다. 두 결과 모두 libxml2 제거와 관계없습니다.

develop을 받은 뒤의 묶음(`bundle-a76151b`)으로 만든 두 이미지(`bundle20m-noperl-lo1`, `bundle20m-slim-lo1`)에서 같은 8종을 다시 돌렸습니다(원자료 `lo-convert-bundle20m-*`, `lo-convert-compare-m.txt`). `soffice` 직접 변환은 8종 모두 rc 0이고, `docengine package`는 txt·md·csv 1쪽, html 19쪽(그림을 그리지 않은 `LINK_UNRESOLVED` 22건), docx·pptx·odt 1쪽, xlsx 0쪽이며 `RENDER_DEGRADED`는 없습니다. 두 기반의 `canonical.json`·쪽 SVG 해시는 서로 같고, docx·pptx·odt·xlsx의 `canonical.json`은 앞 이미지와도 같습니다.

처음에는 `soffice`를 `-env:UserInstallation` 없이 불렀고, 세 이미지 모두(perlb20 이미지 포함) 「User installation could not be completed」로 rc 77이 나왔습니다. docengine처럼 프로필 폴더를 지정하면 정상입니다. 원인은 확인하지 못했지만 libxml2를 빼기 전 이미지에서도 같으므로 이번 변경과 관계없습니다.

## 7. 두 기반의 빌드·verify.sh·층 검사

최종 검증은 develop을 받은 병합 커밋 `a76151b`로 만든 묶음 `bundle-a76151b`(파일 129개, 확장자 없는 파일 `Dockerfile` 하나, `libxml2` `.deb` 없음)로 이 기계(Linux 7.0.0 x86_64, Docker Engine 29.10.1)에서 했습니다. 묶음의 `Dockerfile`·`entrypoint.sh`·`healthcheck.py`는 마지막 커밋의 `deploy/` 파일과 바이트가 같고, `a76151b` 뒤의 커밋은 저장소에서 돌리는 `deploy/verify.sh`와 문서만 바꿨습니다. verify.sh는 커밋 `fa8a9b3`과 같은 내용으로 돌렸습니다(실행 전 SHA-256 기록 `verify-m-script-sha256.txt`). 검증 포트는 18218입니다.

| 항목 | perl 없는 기반 | 원본 `python:3.12-slim` |
|---|---|---|
| 완성 이미지 태그 | `docengine-server:bundle20m-noperl-lo1` | `docengine-server:bundle20m-slim-lo1` |
| `--network none --no-cache` 빌드 | rc 0, 61초 | rc 0, 58초 |
| 캐시를 쓴 단계 | 기반 이미지 `FROM`뿐 | 기반 이미지 `FROM`뿐 |
| perl-base 설치·제거 | `Setting up perl-base` 뒤 같은 `RUN`에서 `Removing perl-base` | 설치 건너뜀, 같은 `RUN`에서 `Removing perl-base` |
| `deploy/verify.sh` | rc 0 | rc 0 |
| 모든 층 perl 검사 | 층 2/2개, perl-base 경로 625개와 dpkg 기록 경로 모두 없음 | 같음 |
| 변환 확인 | hwp5 1쪽, docx 1쪽(`degraded=False`), hwpx 1쪽, txt 1쪽(경고 없음) | 같음 |
| 동시 부하·작업·정지 | 14/14 성공, `/v1/jobs` 왕복, `/metrics`, `OOMKilled=false`, `ExitCode=0` | 같음 |
| ELF `ldd` 전수 | 1,129개, 시스템 `libxml2.so.2`를 찾는 파일 0개 | 같음 |
| 이미지 크기(`.Size`) | 1,851,915,568바이트 | 1,851,922,161바이트 |

원자료: `bundle-a76151b`, `build-m-*-lo1.log`, `verify-m-*-lo1.log`, `ldd/ldd-bundle20m-*.json`, `image-sizes.txt`.

아래 표는 develop을 받기 전 묶음 `bundle-df7fbb9`(커밋 `df7fbb9`)로 같은 순서를 돌린 앞선 결과입니다. 4·5·6·9절의 전후 비교는 이 묶음과 이미지로 했습니다.

| 항목 | perl 없는 기반 | 원본 `python:3.12-slim` |
|---|---|---|
| 기반 이미지 | `docengine-base:py312-slim-noperl-20261216`(`sha256:40dbf5f9…`) | `python:3.12-slim`(`sha256:5b5fe805…`) |
| 완성 이미지 태그 | `docengine-server:bundle20-noperl-lo1` | `docengine-server:bundle20-slim-lo1` |
| `--network none --no-cache` 빌드 | rc 0, 58초 | rc 0, 56초 |
| 캐시를 쓴 단계 | 기반 이미지 `FROM`뿐 | 기반 이미지 `FROM`뿐 |
| perl-base 설치·제거 | `Setting up perl-base (5.40.1-6+deb13u1)` 뒤 같은 `RUN`에서 `Removing perl-base` | 설치 건너뜀, 같은 `RUN`에서 `Removing perl-base` |
| `deploy/verify.sh` | rc 0 | rc 0 |
| 해시 목록 대조 | `SHA256SUMS.txt` 통과 | 같음 |
| 컨테이너 안 `perl`·`perl-base` | 없음 | 없음 |
| 모든 층 perl 검사 | 층 2/2개, perl-base 경로 625개와 dpkg 기록 경로 모두 없음 | 같음 |
| 변환 확인 | hwp5 1쪽, docx 1쪽(`degraded=False`), hwpx 1쪽, txt 0쪽(경고 없음, txt 쪽 보기 병합 전) | 같음 |
| 동시 부하·작업·정지 | 14/14 성공, `/v1/jobs` 왕복, `/metrics`, `OOMKilled=false`, `ExitCode=0` | 같음 |
| 이미지 크기(`.Size`) | 1,851,898,408바이트(perlb20 1,854,213,479) | 1,851,896,369바이트(perlb20 1,854,208,856) |

원자료: `build-noperl-lo1.log`, `build-slim-lo1.log`, `verify-noperl-lo1.log`, `verify-slim-lo1.log`, `image-sizes.txt`. 이미지는 libxml2를 빼서 약 2.3 MB 줄었습니다.

verify.sh는 두 번 잘못 돌렸습니다. 첫 실행은 verify.sh 안 파이썬에 `import zipfile`이 빠져 hwpx 단계에서 멈췄고(고친 뒤 커밋), 둘째 실행은 verify.sh 사본을 다른 폴더에서 돌려 옆에 있어야 할 `check_image_layers.py`를 찾지 못했습니다(rc 2). 앞선 결과 표는 저장소의 `deploy/verify.sh`(커밋 `ef9ea04`와 같은 내용, 실행 전 SHA-256 기록)로 돌린 셋째 실행입니다. 앞의 두 로그도 `verify-*-try1-zipfile.log`, `verify-*-try2-copy.log`로 남겼습니다.

`INCLUDE_LIBREOFFICE=0` 이미지는 이번에 다시 빌드하지 않았습니다. 바뀐 곳(LibreOffice `.deb` 담기·설치, 런타임 `.deb` 목록)이 모두 `INCLUDE_LIBREOFFICE=1` 분기 안에 있기 때문입니다.

## 8. 시험

| 시험 | 확인하는 것 | 고치기 전 결과 |
|---|---|---|
| `test_build_offline_bundle.py` libxml2 3건 | 목록에 `libxml2` 없음, 의존으로 끌려온 `libxml2` `.deb`에서 실패, 이름이 `libxml2`로 시작하기만 하는 패키지는 통과 | 단언 실패 1건, 함수 없음 2건. 통과 뒤 검사 제거·접두어 비교 변이마다 1건 실패 |
| `test_build_offline_bundle.py` 해시 목록 이름 1건, `test_deploy_container_config.py` verify.sh 2건(묶음 준비를 `SHA256SUMS.txt`로) | 목록 파일 이름, verify.sh가 새 이름으로 대조 | 단언 실패 3건(`'SHA256SUMS' == 'SHA256SUMS.txt'`, verify.sh 종료 코드 1 ≠ 7) |
| `test_build_offline_bundle.py` LibreOffice 6건 | 대조한 tarball의 `.deb`만 담김, 출처 기록, `.deb`가 해시 목록에 들어감, 해시가 다르면 아무것도 남지 않음, URL 받기, `.deb` 없는 tarball 실패 | 함수 없음. 통과 뒤 모든 파일을 꺼내는 변이에서 2건 실패 |
| `test_deploy_container_config.py` LibreOffice 2건 | Dockerfile이 tarball 없이 `libreoffice/DEBS/*.deb`로 설치, 설치 전에 `SHA256SUMS.txt`와 대조 | 상수 없음. 통과 뒤 대조를 설치 뒤로 옮긴 변이에서 1건 실패 |
| `test_build_offline_bundle.py` 확장자 3건 | 가짜 받기로 `build_bundle`을 끝까지 돌린 완성 묶음의 확장자 없는 파일이 `Dockerfile`뿐, 남은 `README_en-US`로 실패, 최상위 `Dockerfile`만 허용 | `DID NOT RAISE` 1건, 함수 없음 1건, 완성 묶음 시험은 이미 고친 구성을 지키는 시험이라 처음부터 통과. 해시 목록 이름을 되돌린 변이와 하위 폴더 `Dockerfile`을 허용한 변이에서 각각 실패 |
| `test_check_image_layers.py` 5건 | 층 없는 manifest, 없는 `.deb`, tar가 아닌 입력, JSON이 아닌 manifest, 깨진 ar 머리가 모두 종료 코드 2 | 종료 코드 단언 실패 5건(0 또는 1 ≠ 2) |

세 시험 파일 81건이 통과합니다. verify.sh에 더한 hwpx·txt 확인은 이미지가 있어야 도는 검증이라 단위 시험 대신 7절의 실제 실행으로 확인했습니다.

계약이 바꾸라고 정한 기존 기대값(C6-2·C6-3)은 아래와 같습니다.

- `test_deploy_container_config.py`: `ARG LIBREOFFICE_SHA256=…`가 Dockerfile에 있어야 한다는 단언을 지웠습니다(Dockerfile이 tarball을 다루지 않음). verify.sh 시험의 가짜 묶음이 쓰는 해시 목록 이름을 `SHA256SUMS.txt`로 바꿨습니다.
- `test_build_offline_bundle.py`: `stage_libreoffice_tarball` 시험 3건(로컬 파일 대조, 해시 불일치, URL 받기)을 같은 경우를 다루는 `stage_libreoffice_debs` 시험으로 바꿨습니다.

## 9. 묶음 파일 목록과 크기 변화

| 폴더·파일 | 전(`bundle-acd309c`) | 후(`bundle-df7fbb9`) |
|---|---|---|
| `libreoffice/` | tarball 1개, 217,285,735바이트 | `DEBS/*.deb` 42개, 217,219,400바이트 |
| `apt/libreoffice/` | 52개, 83,534,408바이트 | 51개, 82,834,684바이트(`libxml2` 빠짐) |
| `apt/init/`, `apt/perl/` | 1개씩 | 같음 |
| `wheelhouse/` | 23개, 60,893,934바이트 | 23개, 60,932,331바이트(docengine wheel만 다름) |
| `ocr-models/` | 3개 | 같음 |
| 해시 목록 | `SHA256SUMS`, 88줄 | `SHA256SUMS.txt`, 128줄 |
| `bundle.json` | 19,555바이트 | 28,572바이트(`.deb` 42개 목록과 출처 기록) |
| 합계 | 89개, 382,046,083바이트 | 129개, 381,332,719바이트 |

이름이 같고 내용이 달라진 파일은 `Dockerfile`, `INSTALL.md`, `bundle.json`, docengine wheel입니다(원자료 `files-before.tsv`, `files-after.tsv`, `bundle-compare.txt`).

## 10. 남은 위험과 확인하지 못한 것

- **사내 재검사**: 새 묶음(libxml2 제외, `SHA256SUMS.txt`, `.deb`만 담기)과 완성 이미지가 사내 반입 검사 전체를 통과하는지는 확인하지 못했습니다. 운영자가 사내에서 확인해야 합니다.
- **tarball 받기 경로**: 실제 묶음은 이미 받아 둔 tarball을 `--libreoffice-tarball`로 넘겨 만들었습니다. 공식 보관소에서 받는 경로는 시험(로컬 `file://` 주소)으로만 확인했습니다.
- **`INCLUDE_LIBREOFFICE=0`**: 이번에 다시 빌드하지 않았습니다(7절).
- **빌드 때 해시 대조의 한계**: Dockerfile은 `.deb`를 묶음 안 `SHA256SUMS.txt`와 대조하므로, 해시 목록까지 함께 바꾼 묶음은 잡지 못합니다(3.3절).

원자료(묶음, 빌드 로그, verify.sh 출력, ldd·변환 확인 스크립트와 결과, 전후 파일 목록)는 주 checkout의 `data/mission20/bundle20/`에 있습니다.
