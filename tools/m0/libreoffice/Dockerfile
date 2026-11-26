# M0 측정용 LibreOffice 컨테이너 (docs/m0/libreoffice-docx.md)
# TDF 공식 deb(26.2 still 계열)를 쓴다. 데비안 bookworm 기본 판(7.4)은 지원이 끝난 판이라
# 요구사항 17절의 「LibreOffice 지원 판」 조건에 맞지 않는다.
FROM debian:bookworm-slim

ARG LO_VER=26.2.6
ENV DEBIAN_FRONTEND=noninteractive

# 글꼴: 한국어(Noto CJK, 나눔), MS 글꼴과 글자 폭이 같은 대체 글꼴(Liberation=Arial·Times·Courier,
# Carlito=Calibri, Caladea=Cambria), DejaVu. time은 최대 RSS를, poppler-utils는 PDF 쪽 수를 측정하는 데 쓴다.
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl time poppler-utils procps \
        libxinerama1 libdbus-1-3 libcairo2 libcups2 libsm6 libice6 libxrender1 libxext6 \
        libx11-xcb1 libnss3 libglib2.0-0 libxml2 fontconfig \
        fonts-noto-cjk fonts-nanum fonts-liberation2 fonts-crosextra-carlito \
        fonts-crosextra-caladea fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

# 미러가 큰 파일 전송을 중간에 끊는 일이 있어 HTTP/1.1과 이어받기 재시도를 쓴다.
# stable 경로에는 최신 몇 판만 남으므로, 판을 고정하려면 보관소(downloadarchive)의 old 경로를 쓴다.
RUN for i in 1 2 3 4 5 6; do \
        curl -fsSL --http1.1 -C - -o /tmp/lo.tgz \
          "https://downloadarchive.documentfoundation.org/libreoffice/old/${LO_VER}.3/deb/x86_64/LibreOffice_${LO_VER}.3_Linux_x86-64_deb.tar.gz" \
        && break; sleep 5; done \
    && sha256sum /tmp/lo.tgz \
    && mkdir /tmp/lo && tar -xzf /tmp/lo.tgz -C /tmp/lo --strip-components=1 \
    && dpkg -i /tmp/lo/DEBS/*.deb \
    && rm -rf /tmp/lo /tmp/lo.tgz \
    && ln -s /opt/libreoffice*/program/soffice /usr/local/bin/soffice \
    && fc-cache -f

RUN useradd -m lo
USER lo
WORKDIR /home/lo
