#!/usr/bin/env bash
# 오프라인 묶음으로 이미지를 network none 빌드 → 실행 → /v1/ready → 짧은 부하 → 정상 정지까지 검증한다.
# 사용법: deploy/verify.sh <오프라인 묶음 폴더> [이미지 태그]
set -euo pipefail

if [ "$#" -lt 1 ]; then
    echo "사용법: $0 <오프라인 묶음 폴더> [이미지 태그]" >&2
    exit 2
fi

BUNDLE_DIR="$(cd "$1" && pwd)"
IMAGE_TAG="${2:-docengine-server:verify-$(date +%Y%m%d-%H%M%S)}"
PORT="${DOCENGINE_VERIFY_PORT:-18164}"
MEMORY_LIMIT="${DOCENGINE_VERIFY_MEMORY:-4g}"
INCLUDE_LIBREOFFICE="${INCLUDE_LIBREOFFICE:-1}"
INCLUDE_OCR_MODELS="${INCLUDE_OCR_MODELS:-1}"
CONTAINER_NAME="docengine-verify-$$"

cleanup() {
    if docker ps -a --format '{{.Names}}' | grep -qx "${CONTAINER_NAME}"; then
        docker stop -t 30 "${CONTAINER_NAME}" >/dev/null 2>&1 || true
    fi
}
trap cleanup EXIT

echo "[1/5] 묶음 해시 확인: ${BUNDLE_DIR}"
(cd "${BUNDLE_DIR}" && sha256sum -c SHA256SUMS >/dev/null)
echo "      SHA256SUMS 통과"

echo "[2/5] 오프라인 이미지 빌드(--network none): ${IMAGE_TAG} (LO=${INCLUDE_LIBREOFFICE}, OCR=${INCLUDE_OCR_MODELS})"
docker build --network none \
    --build-arg "INCLUDE_LIBREOFFICE=${INCLUDE_LIBREOFFICE}" \
    --build-arg "INCLUDE_OCR_MODELS=${INCLUDE_OCR_MODELS}" \
    -t "${IMAGE_TAG}" \
    "${BUNDLE_DIR}"

echo "[3/5] 컨테이너 실행(--read-only, --memory ${MEMORY_LIMIT}, 포트 127.0.0.1:${PORT})"
docker run --rm -d \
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

echo "[4/5] /v1/ready 대기 및 짧은 동시 부하 확인"
python3 - "${PORT}" "${CONTAINER_NAME}" <<'PY'
import concurrent.futures
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

port = int(sys.argv[1])
container = sys.argv[2]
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
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.status, resp.read()


samples = [
    ("sample.txt", "문서 변환 검증 본문입니다.\n둘째 줄입니다.\n".encode("utf-8")),
    ("sample.csv", "항목,값\n가,100\n나,200\n".encode("utf-8")),
    ("sample.md", "# 제목\n\n본문 문단입니다.\n".encode("utf-8")),
    ("sample.html", "<html><body><h1>제목</h1><p>본문</p></body></html>".encode("utf-8")),
]

def run_convert(idx: int) -> int:
    name, data = samples[idx % len(samples)]
    status, body = post_multipart("/v1/convert", f"{idx}-{name}", data, "markdown")
    if status != 200 or not body.strip():
        raise RuntimeError(f"/v1/convert 실패: status={status}")
    return status

with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
    statuses = list(pool.map(run_convert, range(16)))
print(f"      /v1/convert 동시 4 짧은 부하: {len(statuses)}/16 성공")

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

echo "[5/5] 정상 정지(docker stop -t 30)"
docker stop -t 30 "${CONTAINER_NAME}" >/dev/null
echo "      검증 완료: ${IMAGE_TAG}"
