#!/usr/bin/env bash
# 오프라인 묶음으로 이미지를 network none 빌드 → 실행 → /v1/ready → 짧은 부하 → 정상 정지까지 검증한다.
# 사용법: [BASE_IMAGE=<기반 이미지>] deploy/verify.sh <오프라인 묶음 폴더> [이미지 태그]
# BASE_IMAGE를 비워 두면 Dockerfile의 기본 기반 이미지(python:3.12-slim)로 빌드한다.
set -euo pipefail

if [ "$#" -lt 1 ]; then
    echo "사용법: $0 <오프라인 묶음 폴더> [이미지 태그]" >&2
    exit 2
fi

BUNDLE_DIR="$(cd "$1" && pwd)"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IMAGE_TAG="${2:-docengine-server:verify-$(date +%Y%m%d-%H%M%S)}"
PORT="${DOCENGINE_VERIFY_PORT:-18164}"
MEMORY_LIMIT="${DOCENGINE_VERIFY_MEMORY:-4g}"
INCLUDE_LIBREOFFICE="${INCLUDE_LIBREOFFICE:-1}"
INCLUDE_OCR_MODELS="${INCLUDE_OCR_MODELS:-1}"
BASE_IMAGE="${BASE_IMAGE:-}"
CONTAINER_NAME="docengine-verify-$$"

cleanup() {
    if docker ps -a --format '{{.Names}}' | grep -qx "${CONTAINER_NAME}"; then
        docker stop -t 30 "${CONTAINER_NAME}" >/dev/null 2>&1 || true
        docker rm -f "${CONTAINER_NAME}" >/dev/null 2>&1 || true
    fi
}
trap cleanup EXIT

echo "[1/5] 묶음 해시 확인: ${BUNDLE_DIR}"
(cd "${BUNDLE_DIR}" && sha256sum -c SHA256SUMS.txt >/dev/null)
echo "      SHA256SUMS.txt 통과"

echo "[2/5] 오프라인 이미지 빌드(--network none): ${IMAGE_TAG} (LO=${INCLUDE_LIBREOFFICE}, OCR=${INCLUDE_OCR_MODELS}, BASE_IMAGE=${BASE_IMAGE:-Dockerfile 기본값})"
build_args=(--build-arg "INCLUDE_LIBREOFFICE=${INCLUDE_LIBREOFFICE}" --build-arg "INCLUDE_OCR_MODELS=${INCLUDE_OCR_MODELS}")
if [ -n "${BASE_IMAGE}" ]; then
    build_args+=(--build-arg "BASE_IMAGE=${BASE_IMAGE}")
fi
docker build --network none "${build_args[@]}" -t "${IMAGE_TAG}" "${BUNDLE_DIR}"
if docker run --rm --network none --entrypoint sh "${IMAGE_TAG}" \
    -c 'command -v perl >/dev/null 2>&1 || dpkg -s perl-base >/dev/null 2>&1'; then
    echo "이미지에 perl 또는 perl-base가 남아 있다: ${IMAGE_TAG}" >&2
    exit 1
fi
echo "      이미지 안 perl·perl-base 없음"
perl_debs=("${BUNDLE_DIR}"/apt/perl/perl-base_*.deb)
if [ "${#perl_debs[@]}" -ne 1 ] || [ ! -f "${perl_debs[0]}" ]; then
    echo "묶음에 apt/perl/perl-base_*.deb가 하나 있어야 층 검사를 할 수 있다: ${BUNDLE_DIR}" >&2
    exit 1
fi
echo "      docker save로 모든 층 tar 검사(${perl_debs[0]##*/}의 파일 목록과 dpkg 기록)"
docker save "${IMAGE_TAG}" | python3 -I "${SCRIPT_DIR}/check_image_layers.py" --deb "${perl_debs[0]}" | sed 's/^/      /'

echo "[3/5] 컨테이너 실행(--read-only, --memory ${MEMORY_LIMIT}, 포트 127.0.0.1:${PORT})"
docker run -d \
    --name "${CONTAINER_NAME}" \
    --memory "${MEMORY_LIMIT}" \
    --memory-swap "${MEMORY_LIMIT}" \
    --read-only \
    --tmpfs /tmp:rw,nosuid,size=1g \
    --security-opt no-new-privileges:true \
    -p "127.0.0.1:${PORT}:8000" \
    -e DOCENGINE_SERVER_MAX_ACTIVE=2 \
    -e DOCENGINE_SERVER_MAX_WAITING=8 \
    -e DOCENGINE_SERVER_DRAIN_SECONDS=20 \
    "${IMAGE_TAG}" >/dev/null

echo "[4/5] /v1/ready 대기, hwp5·hwpx·docx·txt 변환, 짧은 동시 부하 확인"
python3 - "${PORT}" "${CONTAINER_NAME}" "${INCLUDE_LIBREOFFICE}" <<'PY'
import base64
import concurrent.futures
import io
import json
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
import uuid
import zipfile

port = int(sys.argv[1])
container = sys.argv[2]
include_lo = sys.argv[3] == "1"
base = f"http://127.0.0.1:{port}"

deadline = time.monotonic() + 90.0
ready_body = None
while time.monotonic() < deadline:
    try:
        with urllib.request.urlopen(f"{base}/v1/ready", timeout=3) as resp:
            if resp.status == 200:
                ready_body = json.loads(resp.read().decode("utf-8"))
                break
    except (urllib.error.URLError, OSError):
        pass
    time.sleep(1.0)

if ready_body is None:
    raise SystemExit("90초 안에 /v1/ready가 200이 되지 않았다")
print(f"      /v1/ready 200: workers={ready_body.get('workers')}, formats={sorted((ready_body.get('formats') or {}).keys())}")

hc = subprocess.run(
    ["docker", "exec", container, "/opt/venv/bin/python", "/usr/local/bin/docengine-healthcheck"],
    check=False,
    capture_output=True,
    text=True,
)
if hc.returncode != 0:
    raise SystemExit(f"컨테이너 healthcheck 명령이 실패했다: rc={hc.returncode} {hc.stderr}")
print("      컨테이너 healthcheck(/v1/ready) 통과")

probe_raw = subprocess.check_output(
    [
        "docker", "exec", container, "/opt/venv/bin/python", "-c",
        "import base64, json; from docengine.server.readiness import _minimal_hwp5, _minimal_docx; "
        "print(json.dumps({'hwp': base64.b64encode(_minimal_hwp5()).decode(), 'docx': base64.b64encode(_minimal_docx()).decode()}))",
    ],
    text=True,
)
probes = json.loads(probe_raw)
hwp_bytes = base64.b64decode(probes["hwp"])
docx_bytes = base64.b64decode(probes["docx"])


def verify_hwpx() -> bytes:
    """쪽 정의(hp:pagePr)가 있는 한 문단 hwpx. readiness의 최소 hwpx는 쪽 정의가 없어 흐름 보기로 끝난다."""
    hh, hc, hs, hp = (f"http://www.hancom.co.kr/hwpml/2011/{part}" for part in ("head", "core", "section", "paragraph"))
    per = 'hangul="{0}" latin="{0}" hanja="{0}" japanese="{0}" other="{0}" symbol="{0}" user="{0}"'
    langs = ("HANGUL", "LATIN", "HANJA", "JAPANESE", "OTHER", "SYMBOL", "USER")
    fonts = "".join(f'<hh:fontface lang="{l}" fontCnt="1"><hh:font id="0" face="바탕" type="TTF"/></hh:fontface>' for l in langs)
    border = "".join(f'<hh:{s} type="NONE" width="0.1 mm" color="#000000"/>' for s in ("leftBorder", "rightBorder", "topBorder", "bottomBorder", "diagonal"))
    header = (
        f'<hh:head xmlns:hh="{hh}" xmlns:hc="{hc}" xmlns:hp="{hp}" version="1.2" secCnt="1"><hh:refList>'
        f'<hh:fontfaces itemCnt="7">{fonts}</hh:fontfaces>'
        f'<hh:borderFills itemCnt="1"><hh:borderFill id="1">{border}</hh:borderFill></hh:borderFills>'
        f'<hh:charProperties itemCnt="1"><hh:charPr id="0" height="1000" textColor="#000000" shadeColor="none" borderFillIDRef="1">'
        f'<hh:fontRef {per.format(0)}/><hh:ratio {per.format(100)}/><hh:spacing {per.format(0)}/>'
        f'<hh:relSz {per.format(100)}/><hh:offset {per.format(0)}/></hh:charPr></hh:charProperties>'
        '<hh:tabProperties itemCnt="1"><hh:tabPr id="0" autoTabLeft="0" autoTabRight="0"/></hh:tabProperties>'
        '<hh:paraProperties itemCnt="1"><hh:paraPr id="0" tabPrIDRef="0"><hh:align horizontal="LEFT" vertical="BASELINE"/>'
        '<hh:heading type="NONE" idRef="0" level="0"/><hh:margin><hc:intent value="0"/><hc:left value="0"/>'
        '<hc:right value="0"/><hc:prev value="0"/><hc:next value="0"/></hh:margin><hh:lineSpacing type="PERCENT" value="160"/>'
        '<hh:border borderFillIDRef="1" offsetLeft="0" offsetRight="0" offsetTop="0" offsetBottom="0"/></hh:paraPr></hh:paraProperties>'
        '<hh:styles itemCnt="1"><hh:style id="0" type="PARA" name="바탕글" engName="Normal" paraPrIDRef="0" charPrIDRef="0" '
        'nextStyleIDRef="0" langID="1042"/></hh:styles></hh:refList></hh:head>'
    )
    section = (
        f'<hs:sec xmlns:hs="{hs}" xmlns:hp="{hp}" xmlns:hc="{hc}"><hp:p id="0" paraPrIDRef="0" styleIDRef="0"><hp:run charPrIDRef="0">'
        '<hp:secPr textDirection="HORIZONTAL" spaceColumns="1134" tabStop="8000" outlineShapeIDRef="0">'
        '<hp:pagePr landscape="WIDELY" width="59528" height="84188" gutterType="LEFT_ONLY">'
        '<hp:margin header="4252" footer="4252" gutter="0" left="8504" right="8504" top="5668" bottom="4252"/></hp:pagePr></hp:secPr>'
        '<hp:ctrl><hp:colPr type="NEWSPAPER" layout="LEFT" colCount="1" sameSz="1" sameGap="0"/></hp:ctrl>'
        "<hp:t>검증 문단입니다.</hp:t></hp:run></hp:p></hs:sec>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(zipfile.ZipInfo("mimetype"), "application/hwp+zip", compress_type=zipfile.ZIP_STORED)
        archive.writestr("Contents/content.hpf", "<opf:package xmlns:opf='http://www.idpf.org/2007/opf/'/>")
        archive.writestr("Contents/header.xml", header)
        archive.writestr("Contents/section0.xml", section)
    return buffer.getvalue()



hwpx_bytes = verify_hwpx()
txt_bytes = "문서 변환 검증 본문입니다.\n둘째 줄입니다.\n".encode("utf-8")


def post_multipart(path: str, filename: str, payload: bytes, outputs: str = "markdown") -> tuple[int, bytes]:
    boundary = f"----verify-{uuid.uuid4().hex}"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n"
    ).encode("utf-8") + payload + (
        f"\r\n--{boundary}\r\n"
        f'Content-Disposition: form-data; name="outputs"\r\n\r\n'
        f"{outputs}\r\n--{boundary}--\r\n"
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{base}{path}",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.status, resp.read()


def inspect_tar(raw: bytes) -> dict:
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:*") as tf:
        canonical = json.loads(tf.extractfile("canonical.json").read().decode("utf-8"))
        has_complete = "complete.json" in tf.getnames()
    return {
        "complete": has_complete,
        "pages": len(canonical.get("pages") or []),
        "warnings": [w.get("code") for w in canonical.get("warnings", [])],
    }


hwp_status, hwp_tar = post_multipart("/v1/convert", "verify.hwp", hwp_bytes, "package")
hwp_info = inspect_tar(hwp_tar)
if hwp_status != 200 or not hwp_info["complete"] or hwp_info["pages"] < 1:
    raise SystemExit(f"hwp 변환 실패: status={hwp_status}, info={hwp_info}")
print(f"      /v1/convert hwp5 경로 통과 (pages={hwp_info['pages']})")

docx_status, docx_tar = post_multipart("/v1/convert", "verify.docx", docx_bytes, "package")
docx_info = inspect_tar(docx_tar)
degraded = "RENDER_DEGRADED" in docx_info["warnings"]
if docx_status != 200 or not docx_info["complete"]:
    raise SystemExit(f"docx 변환 실패: status={docx_status}, info={docx_info}")
if include_lo and (docx_info["pages"] < 1 or degraded):
    raise SystemExit(f"LibreOffice 포함 이미지에서 docx 쪽 보기 실패: info={docx_info}")
if not include_lo and not degraded:
    raise SystemExit(f"LibreOffice 제외 이미지에서 RENDER_DEGRADED 미기록: info={docx_info}")
print(f"      /v1/convert docx 경로 통과 (LO={include_lo}, pages={docx_info['pages']}, degraded={degraded})")

hwpx_status, hwpx_tar = post_multipart("/v1/convert", "verify.hwpx", hwpx_bytes, "package")
hwpx_info = inspect_tar(hwpx_tar)
if hwpx_status != 200 or not hwpx_info["complete"] or hwpx_info["pages"] < 1 or "RENDER_DEGRADED" in hwpx_info["warnings"]:
    raise SystemExit(f"hwpx 쪽 보기 변환 실패: status={hwpx_status}, info={hwpx_info}")
print(f"      /v1/convert hwpx 경로 통과 (pages={hwpx_info['pages']})")

txt_status, txt_tar = post_multipart("/v1/convert", "verify.txt", txt_bytes, "package")
txt_info = inspect_tar(txt_tar)
if txt_status != 200 or not txt_info["complete"] or "RENDER_DEGRADED" in txt_info["warnings"]:
    raise SystemExit(f"txt 변환 실패: status={txt_status}, info={txt_info}")
# LibreOffice가 없으면 txt·html·md·csv는 경고 없는 흐름 보기, 있으면 LibreOffice 조판 쪽 보기를 낸다.
if include_lo and txt_info["pages"] < 1:
    raise SystemExit(f"LibreOffice 포함 이미지에서 txt 쪽 보기 실패: info={txt_info}")
if not include_lo and txt_info["pages"] != 0:
    raise SystemExit(f"LibreOffice 제외 이미지에서 txt가 흐름 보기가 아니다: info={txt_info}")
txt_md_status, txt_md = post_multipart("/v1/convert", "verify.txt", txt_bytes, "markdown")
if txt_md_status != 200 or "둘째 줄입니다." not in txt_md.decode("utf-8"):
    raise SystemExit(f"txt markdown에 본문이 없다: status={txt_md_status}")
print(f"      /v1/convert txt 경로 통과 (pages={txt_info['pages']}, warnings={txt_info['warnings']})")


samples = [
    ("sample.txt", txt_bytes),
    ("sample.csv", "항목,값\n가,100\n나,200\n".encode("utf-8")),
    ("sample.md", "# 제목\n\n본문 문단입니다.\n".encode("utf-8")),
    ("sample.html", "<html><body><h1>제목</h1><p>본문</p></body></html>".encode("utf-8")),
    ("sample.hwp", hwp_bytes),
    ("sample.hwpx", hwpx_bytes),
    ("sample.docx", docx_bytes),
]

def run_convert(idx: int) -> int:
    name, data = samples[idx % len(samples)]
    status, body = post_multipart("/v1/convert", f"{idx}-{name}", data, "markdown")
    if status != 200 or not body.strip():
        raise RuntimeError(f"/v1/convert 실패: {name} status={status}")
    return status

with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
    statuses = list(pool.map(run_convert, range(14)))
print(f"      /v1/convert 동시 4 짧은 부하(hwp·hwpx·docx 포함): {len(statuses)}/14 성공")

status, job_raw = post_multipart("/v1/jobs", "job-sample.md", b"# job\n\nasync check\n", "markdown")
if status != 202:
    raise SystemExit(f"POST /v1/jobs 실패: status={status}")
job_id = json.loads(job_raw.decode("utf-8"))["job_id"]
for _ in range(30):
    with urllib.request.urlopen(f"{base}/v1/jobs/{job_id}", timeout=5) as resp:
        info = json.loads(resp.read().decode("utf-8"))
    if info["status"] == "succeeded":
        break
    if info["status"] in ("failed", "cancelled", "expired", "deleted"):
        raise SystemExit(f"작업 실패: {info}")
    time.sleep(0.2)
else:
    raise SystemExit("작업이 제한 시간 안에 끝나지 않았다")

with urllib.request.urlopen(f"{base}/v1/jobs/{job_id}/result", timeout=5) as resp:
    result_text = resp.read().decode("utf-8")
if resp.status != 200 or "async check" not in result_text:
    raise SystemExit(f"작업 결과 오류: status={resp.status}")
print(f"      /v1/jobs 왕복 확인 통과 (job_id={job_id})")

with urllib.request.urlopen(f"{base}/metrics", timeout=5) as resp:
    metrics_text = resp.read().decode("utf-8")
if "docengine_ready 1" not in metrics_text:
    raise SystemExit("/metrics에 docengine_ready 1이 없다")
print("      /metrics 확인 통과")
PY

oom_killed="$(docker inspect -f '{{.State.OOMKilled}}' "${CONTAINER_NAME}")"
echo "      OOMKilled=${oom_killed}"
if [ "${oom_killed}" != "false" ]; then
    echo "OOMKilled가 false가 아니다: ${oom_killed}" >&2
    exit 1
fi

echo "[5/5] 정상 정지(docker stop -t 30) 및 컨테이너 종료 코드 확인"
docker stop -t 30 "${CONTAINER_NAME}" >/dev/null
exit_code="$(docker inspect -f '{{.State.ExitCode}}' "${CONTAINER_NAME}")"
echo "      컨테이너 ExitCode=${exit_code}"
if [ "${exit_code}" != "0" ]; then
    echo "정상 정지 뒤 컨테이너 ExitCode가 0이 아니다: ${exit_code}" >&2
    exit 1
fi
docker rm "${CONTAINER_NAME}" >/dev/null
echo "      검증 완료: ${IMAGE_TAG}"
