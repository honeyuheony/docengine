#!/bin/sh
# 운영자가 값을 주지 않은 경우에만 내장 LibreOffice·OCR 모델 기본 경로를 채우고 서버를 exec한다.
set -eu

if [ -z "${DOCENGINE_SOFFICE_COMMAND+x}" ] && command -v soffice >/dev/null 2>&1; then
    export DOCENGINE_SOFFICE_COMMAND="timeout -k 5 {timeout} soffice"
fi

if [ -z "${DOCENGINE_OCR_MODEL_DIR+x}" ] && [ -d /opt/docengine/ocr-models ]; then
    export DOCENGINE_OCR_MODEL_DIR="/opt/docengine/ocr-models"
fi

if [ "$#" -eq 0 ]; then
    exec docengine serve --host "${DOCENGINE_HOST:-0.0.0.0}" --port "${DOCENGINE_PORT:-8000}"
fi

exec "$@"
