#!/usr/bin/env bash
# M0 CPU 모델 재측정을 메모리 한 작업분씩 차례로 돌린다. 25건마다 프로세스를 새로 띄워 메모리 누적을 끊는다.
set -u
TOOLS=$(cd "$(dirname "$0")" && pwd)
DATA=$(cd "$TOOLS/../../data" && pwd) || { echo "저장소 data 폴더가 없다. 자료 폴더를 data에 연결한다" >&2; exit 2; }
export LD_LIBRARY_PATH=$DATA/syslibs OMP_NUM_THREADS=3
cd "$DATA"

run_chunks() {  # $1 이름, $2 입력 목록 파일, 나머지: 명령
  local name=$1 list=$2; shift 2
  echo "== $name start $(date -Is)"
  xargs -a "$list" -d '\n' -n "${CHUNK:-25}" sh -c '/usr/bin/time -f "chunk rss_kb=%M wall=%e" "$@"' _ "$@"
  echo "== $name end $(date -Is)"
}

# 파일 이름에 공백이 있으므로 목록은 한 줄에 한 경로로 두고 xargs -d '\n'으로 넘긴다
ODL_LIST=${ODL_LIST:-runs/odl-inputs.txt}
OMNI_PP_LIST=${OMNI_PP_LIST:-runs/omni-inputs.txt}
OMNI_DOCLING_LIST=${OMNI_DOCLING_LIST:-runs/omni-inputs.txt}
[ -f runs/odl-inputs.txt ] || ls odl-bench/pdfs/*.pdf > runs/odl-inputs.txt
[ -f runs/omni-inputs.txt ] || sed "s#^#$DATA/omnidocbench-data/images/#" runs/omnidocbench-sample10/images.txt > runs/omni-inputs.txt

run_chunks odl-ppstructurev3 "$ODL_LIST" venv-paddle32/bin/python -I $TOOLS/ppstructure_md.py --threads 3 --skip-existing --out runs/odl-ppstructurev3
run_chunks omni-ppstructurev3 "$OMNI_PP_LIST" venv-paddle32/bin/python -I $TOOLS/ppstructure_md.py --threads 3 --skip-existing --out runs/omni-ppstructurev3
(cd odl-bench && run_chunks omni-docling "$DATA/$OMNI_DOCLING_LIST" uv run python -I $TOOLS/docling_md.py --skip-existing --out "$DATA/runs/omni-docling")
echo "== all done $(date -Is)"
