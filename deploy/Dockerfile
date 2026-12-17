# docengine 변환 서버 오프라인 컨테이너 이미지.
# 원격 프론트엔드 조회를 막기 위해 # syntax= 지시어를 두지 않는다(docker build --network none 호환).
# 준비 단계: uv run python tools/build_offline_bundle.py --out <묶음> --server-image [--ocr-models]
# 오프라인 빌드: docker build --network none -t docengine-server:<태그> <묶음>
# perl을 뺀 기반 이미지: --build-arg BASE_IMAGE=<이미지>(묶음의 apt/perl/perl-base .deb를 .deb 설치 동안만 깐다)

ARG BASE_IMAGE=python:3.12-slim

FROM ${BASE_IMAGE} AS wheel-builder

RUN --mount=type=bind,target=/tmp/bundle,readonly \
    set -eu; \
    python3 -m venv /opt/venv; \
    /opt/venv/bin/pip install --no-cache-dir --no-index \
        --find-links /tmp/bundle/wheelhouse \
        --require-hashes -r /tmp/bundle/requirements.txt

FROM ${BASE_IMAGE} AS runtime

ARG INCLUDE_LIBREOFFICE=1
ARG INCLUDE_OCR_MODELS=1

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin" \
    HOME=/tmp \
    TMPDIR=/tmp \
    XDG_CACHE_HOME=/tmp/.cache \
    XDG_CONFIG_HOME=/tmp/.config \
    DOCENGINE_HOST=0.0.0.0 \
    DOCENGINE_PORT=8000

# .deb 설치와 perl-base 제거를 한 RUN에서 끝낸다. RUN을 나누면 perl 파일이 든 중간 층이 이미지에 남는다.
# - perl 없는 기반 이미지: 묶음의 perl-base를 먼저 깐다(x11-common·fontconfig-config 설치 스크립트가 debconf(perl)를 부른다).
# - tini: PID 1 init(SIGTERM 전달과 soffice 손자 좀비 회수).
# - 선택: LibreOffice 26.2.6.3(묶음의 libreoffice/DEBS, SHA256SUMS.txt와 대조) + 런타임 공유 라이브러리 + 글꼴 6종.
# - 마지막: 런타임에 쓰지 않는 perl-base 제거(취약점 검사 대응).
RUN --mount=type=bind,target=/tmp/bundle,readonly \
    set -eu; \
    case "${INCLUDE_LIBREOFFICE}" in \
        0|1) ;; \
        *) echo "INCLUDE_LIBREOFFICE는 0 또는 1이어야 한다: ${INCLUDE_LIBREOFFICE}" >&2; exit 1 ;; \
    esac; \
    if ! command -v perl >/dev/null 2>&1; then \
        set -- /tmp/bundle/apt/perl/perl-base_*.deb; \
        { [ "$#" -eq 1 ] && [ -f "$1" ]; } || { echo "apt/perl/perl-base_*.deb가 묶음에 하나 있어야 한다" >&2; exit 1; }; \
        dpkg -i /tmp/bundle/apt/perl/perl-base_*.deb; \
    fi; \
    ls /tmp/bundle/apt/init/*.deb >/dev/null 2>&1 || { echo "apt/init/*.deb가 묶음에 없다" >&2; exit 1; }; \
    mkdir -p /tmp/debs-init; \
    cp /tmp/bundle/apt/init/*.deb /tmp/debs-init/; \
    apt-get install -y --no-install-recommends -o APT::Sandbox::User=root /tmp/debs-init/*.deb; \
    rm -rf /tmp/debs-init /var/lib/apt/lists/* /var/cache/apt/archives/*.deb; \
    if [ "${INCLUDE_LIBREOFFICE}" = "1" ]; then \
        ls /tmp/bundle/apt/libreoffice/*.deb >/dev/null 2>&1 || { echo "apt/libreoffice/*.deb가 묶음에 없다" >&2; exit 1; }; \
        set -- /tmp/bundle/libreoffice/DEBS/*.deb; \
        [ -f "$1" ] || { echo "libreoffice/DEBS/*.deb가 묶음에 없다" >&2; exit 1; }; \
        listed="$(grep -c '  libreoffice/DEBS/[^/]*\.deb$' /tmp/bundle/SHA256SUMS.txt)"; \
        [ "${listed}" -eq "$#" ] || { echo "SHA256SUMS.txt의 libreoffice/DEBS 항목 ${listed}개와 .deb $#개가 다르다" >&2; exit 1; }; \
        (cd /tmp/bundle && grep '  libreoffice/DEBS/' SHA256SUMS.txt | sha256sum -c --quiet --strict -); \
        mkdir -p /tmp/debs-lo; \
        cp /tmp/bundle/apt/libreoffice/*.deb /tmp/debs-lo/; \
        apt-get install -y --no-install-recommends -o APT::Sandbox::User=root /tmp/debs-lo/*.deb; \
        dpkg -i /tmp/bundle/libreoffice/DEBS/*.deb; \
        rm -rf /tmp/debs-lo /var/lib/apt/lists/* /var/cache/apt/archives/*.deb; \
        ln -sf /opt/libreoffice*/program/soffice /usr/local/bin/soffice; \
        test -x /usr/local/bin/soffice; \
        fc-cache -f; \
    fi; \
    if command -v dpkg >/dev/null && dpkg -s perl-base >/dev/null 2>&1; then \
        dpkg --purge --force-remove-essential --force-depends perl-base; \
    fi

COPY --from=wheel-builder /opt/venv /opt/venv

# 선택: PP-OCRv5 ONNX 모델 오프라인 복사.
RUN --mount=type=bind,target=/tmp/bundle,readonly \
    set -eu; \
    if [ "${INCLUDE_OCR_MODELS}" = "1" ]; then \
        ls /tmp/bundle/ocr-models/*.onnx >/dev/null 2>&1 || { echo "ocr-models/*.onnx가 묶음에 없다" >&2; exit 1; }; \
        mkdir -p /opt/docengine/ocr-models; \
        ls /tmp/bundle/ocr-models/*.yml >/dev/null 2>&1 || { echo "ocr-models/*.yml(인식 문자 사전)이 묶음에 없다" >&2; exit 1; }; \
        cp /tmp/bundle/ocr-models/*.onnx /tmp/bundle/ocr-models/*.yml /opt/docengine/ocr-models/; \
        chmod 0644 /opt/docengine/ocr-models/*.onnx /opt/docengine/ocr-models/*.yml; \
    elif [ "${INCLUDE_OCR_MODELS}" != "0" ]; then \
        echo "INCLUDE_OCR_MODELS는 0 또는 1이어야 한다: ${INCLUDE_OCR_MODELS}" >&2; \
        exit 1; \
    fi

# 비루트 사용자(고정 UID/GID 10001)와 진입점·헬스체크 설치.
RUN --mount=type=bind,target=/tmp/bundle,readonly \
    set -eu; \
    groupadd --gid 10001 docengine; \
    useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin docengine; \
    install -m 0755 /tmp/bundle/entrypoint.sh /usr/local/bin/docengine-entrypoint; \
    install -m 0755 /tmp/bundle/healthcheck.py /usr/local/bin/docengine-healthcheck

# 완성 이미지: runtime 단계의 파일 시스템을 한 층으로 편다. 기반 이미지 층(원본 perl-base 파일이 든 층)은 이미지에 남지 않는다.
# FROM scratch는 기반 이미지의 Config를 물려받지 않으므로 python:3.12-slim(3.12.16)의 ENV와 runtime 단계의 ENV를 다시 적는다.
FROM scratch

COPY --from=runtime / /

ENV PATH="/opt/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin" \
    LANG=C.UTF-8 \
    GPG_KEY=7169605F62C751356D054A26A821E680E5FA6305 \
    PYTHON_VERSION=3.12.16 \
    PYTHON_SHA256=b5796915dc45ff745cfb4e990a7e7c93d6f546328a102ce31448d69ebc37575c \
    DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/tmp \
    TMPDIR=/tmp \
    XDG_CACHE_HOME=/tmp/.cache \
    XDG_CONFIG_HOME=/tmp/.config \
    DOCENGINE_HOST=0.0.0.0 \
    DOCENGINE_PORT=8000

USER 10001:10001
WORKDIR /tmp
EXPOSE 8000
STOPSIGNAL SIGTERM

HEALTHCHECK --interval=30s --timeout=5s --start-period=45s --retries=3 \
    CMD ["/opt/venv/bin/python", "/usr/local/bin/docengine-healthcheck"]

# -e 143: uvicorn이 SIGTERM 정상 종료(drain 완료) 뒤 재발생시키는 종료 코드 143을 0으로 매핑한다.
ENTRYPOINT ["/usr/bin/tini", "-e", "143", "--", "/usr/local/bin/docengine-entrypoint"]
