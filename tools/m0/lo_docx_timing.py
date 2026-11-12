"""LibreOffice docx→PDF 조판 시간 측정 (M0, TH-52·TH-54 근거, docs/m0/libreoffice-docx.md).
호스트에서 `run`으로 측정하고 컨테이너 안에서는 LibreOffice 번들 Python이 `uno-one`을 실행한다."""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import time
import zipfile

CONTAINER = "docengine-lo-timing"
PYBIN = "/opt/libreoffice26.2/program/python"
# -I는 래퍼가 설정한 PYTHONHOME까지 무시해 번들 Python이 뜨지 않으므로 -P -s로 경로만 막는다.
PYFLAGS = ("-P", "-s")
UNO_URL = "uno:socket,host=127.0.0.1,port=2002;urp;StarOffice.ComponentContext"
ACCEPT = "socket,host=127.0.0.1,port=2002;urp;StarOffice.ComponentContext"
PAGE1_FILTER = 'pdf:writer_pdf_Export:{"PageRange":{"type":"string","value":"1"}}'
# cold_*: soffice를 매번 새로 띄운다. res_*: UNO 소켓으로 상주 soffice에 붙는다. *_page1: PageRange=1만 내보낸다.
MODES = ("cold_full", "cold_page1", "res_full", "res_page1")


# ---------------------------------------------------------------- 컨테이너 안: UNO 변환 한 건
def uno_one(args: argparse.Namespace) -> int:
    import uno  # LibreOffice 번들 Python에만 있다
    from com.sun.star.beans import PropertyValue

    def pv(name, value):
        p = PropertyValue()
        p.Name = name
        p.Value = value
        return p

    out: dict = {"ok": False}
    local = uno.getComponentContext()
    resolver = local.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver", local)
    ctx = resolver.resolve(UNO_URL)
    desktop = ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)
    t0 = time.perf_counter()
    doc = desktop.loadComponentFromURL(
        uno.systemPathToFileUrl(args.inp), "_blank", 0, (pv("Hidden", True), pv("ReadOnly", True))
    )
    t1 = time.perf_counter()
    if doc is None:
        out["error"] = "loadComponentFromURL returned None"
        print(json.dumps(out))
        return 0
    props = [pv("FilterName", "writer_pdf_Export")]
    if args.page1:
        fd = uno.Any("[]com.sun.star.beans.PropertyValue", (pv("PageRange", "1"),))
        props.append(pv("FilterData", fd))
    try:
        uno.invoke(doc, "storeToURL", (uno.systemPathToFileUrl(args.outp), tuple(props)))
        t2 = time.perf_counter()
        out.update(ok=True, load_s=t1 - t0, store_s=t2 - t1, wall_s=t2 - t0)
    except Exception as e:  # noqa: BLE001 - 변환 실패 사유를 그대로 기록한다
        out["error"] = f"{type(e).__name__}: {e}"
    finally:
        try:
            doc.close(True)
        except Exception:  # noqa: BLE001, S110 - 이미 기록한 변환 결과를 닫기 실패가 덮지 않게 한다
            pass
    print(json.dumps(out))
    return 0


# ---------------------------------------------------------------- 호스트: docker 보조 함수
def dexec(cmd: list[str], timeout: float | None = None, detach: bool = False):
    base = ["docker", "exec"] + (["-d"] if detach else []) + [CONTAINER]
    return subprocess.run(base + cmd, capture_output=True, text=True, timeout=timeout, check=False)


def pdf_pages(path: str) -> int | None:
    r = dexec(["pdfinfo", path], timeout=60)
    m = re.search(r"^Pages:\s+(\d+)", r.stdout, re.MULTILINE)
    return int(m.group(1)) if m else None


def soffice_pid() -> str | None:
    r = dexec(["pgrep", "-f", "soffice.bin.*accept"], timeout=30)
    pids = r.stdout.split()
    return pids[0] if pids else None


def proc_mem(pid: str) -> dict:
    r = dexec(["cat", f"/proc/{pid}/status"], timeout=30)
    mem = {}
    for key in ("VmRSS", "VmHWM"):
        m = re.search(rf"^{key}:\s+(\d+) kB", r.stdout, re.MULTILINE)
        if m:
            mem[key.lower() + "_kb"] = int(m.group(1))
    return mem


def start_listener() -> float:
    """상주 soffice를 띄우고 UNO 연결이 될 때까지 걸린 시간을 돌려준다."""
    dexec(["pkill", "-9", "-f", "soffice"], timeout=30)
    t0 = time.monotonic()
    dexec(
        [
            "soffice",
            "-env:UserInstallation=file:///home/lo/profile_res",
            "--headless",
            "--invisible",
            "--norestore",
            "--nologo",
            f"--accept={ACCEPT}",
        ],
        detach=True,
    )
    probe = (
        "import uno;l=uno.getComponentContext();"
        "r=l.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver',l);"
        f"r.resolve('{UNO_URL}')"
    )
    for _ in range(240):
        r = dexec([PYBIN, *PYFLAGS, "-c", probe], timeout=30)
        if r.returncode == 0:
            return time.monotonic() - t0
        time.sleep(0.5)
    raise RuntimeError("상주 soffice에 연결하지 못했다: " + r.stderr[-500:])


def run_cold(doc: str, page1: bool, limit: int) -> dict:
    outdir = "/work/cold"
    dexec(["sh", "-c", f"rm -rf {outdir} && mkdir -p {outdir}"], timeout=60)
    conv = PAGE1_FILTER if page1 else "pdf"
    cmd = [
        "/usr/bin/time",
        "-f",
        "%e %M %x",
        "-o",
        "/work/time.txt",
        "timeout",
        "-k",
        "5",
        str(limit),
        "soffice",
        "-env:UserInstallation=file:///home/lo/profile_cold",
        "--headless",
        "--norestore",
        "--nologo",
        "--convert-to",
        conv,
        "--outdir",
        outdir,
        f"/in/{doc}",
    ]
    r = dexec(cmd, timeout=limit + 60)
    t = dexec(["cat", "/work/time.txt"], timeout=30).stdout.split()
    rec: dict = {"exit": r.returncode}
    if len(t) >= 3 and re.fullmatch(r"[\d.]+", t[0]):
        rec.update(wall_s=float(t[0]), maxrss_kb=int(t[1]))
    pdf = f"{outdir}/{os.path.splitext(doc)[0]}.pdf"
    pages = pdf_pages(pdf)
    if r.returncode == 124 or (len(t) >= 3 and t[-1] == "124"):
        rec["status"] = "timeout"
    elif pages is None:
        rec["status"] = "fail"
        rec["stderr"] = (r.stdout + r.stderr)[-400:]
    else:
        rec.update(status="ok", pages=pages)
    return rec


def run_res(doc: str, page1: bool, limit: int) -> dict:
    out = "/work/res.pdf"
    dexec(["rm", "-f", out], timeout=30)
    cmd = [PYBIN, *PYFLAGS, "/tools/lo_docx_timing.py", "uno-one", "--inp", f"/in/{doc}", "--outp", out]
    if page1:
        cmd.append("--page1")
    rec: dict = {}
    try:
        r = dexec(cmd, timeout=limit)
    except subprocess.TimeoutExpired:
        rec["status"] = "timeout"
        rec["restart_s"] = start_listener()
        return rec
    try:
        res = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        res = {"ok": False, "error": (r.stdout + r.stderr)[-400:]}
    pid = soffice_pid()
    if pid:
        rec.update(proc_mem(pid))
    if res.get("ok"):
        rec.update(wall_s=res["wall_s"], load_s=res["load_s"], store_s=res["store_s"])
        pages = pdf_pages(out)
        rec.update(status="ok" if pages else "fail", pages=pages)
    else:
        rec.update(status="fail", error=res.get("error"))
    if pid is None:  # 변환 중 soffice가 죽었으면 다시 띄운다
        rec["crashed"] = True
        rec["restart_s"] = start_listener()
    return rec


def docx_app_pages(path: str) -> int | None:
    """docProps/app.xml의 <Pages>(Word가 마지막으로 저장할 때 기록한 쪽 수)를 읽는다."""
    try:
        with zipfile.ZipFile(path) as z:
            info = z.getinfo("docProps/app.xml")
            if info.file_size > 1_000_000:
                return None
            m = re.search(rb"<(?:\w+:)?Pages>(\d+)<", z.read(info))
            return int(m.group(1)) if m else None
    except (KeyError, zipfile.BadZipFile, OSError):
        return None


def summarize(runs: list[dict]) -> dict:
    ok = [r for r in runs if r.get("status") == "ok" and "wall_s" in r]
    s: dict = {"n_ok": len(ok), "n": len(runs), "statuses": [r.get("status") for r in runs]}
    if ok:
        s["median_s"] = round(statistics.median(r["wall_s"] for r in ok), 3)
        pages = [r["pages"] for r in ok if r.get("pages")]
        if pages:
            s["pages"] = statistics.median(pages)
        rss = [r.get("maxrss_kb") or r.get("vmhwm_kb") for r in ok]
        rss = [x for x in rss if x]
        if rss:
            s["median_rss_kb"] = int(statistics.median(rss))
    return s


def run(args: argparse.Namespace) -> int:
    samples = os.path.abspath(args.samples)
    tools = os.path.dirname(os.path.abspath(__file__))
    docs = sorted(f for f in os.listdir(samples) if f.lower().endswith(".docx"))
    if args.only:
        docs = [d for d in docs if re.search(args.only, d)]
    subprocess.run(["docker", "rm", "-f", CONTAINER], capture_output=True, check=False)
    subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--name",
            CONTAINER,
            "--cpus",
            str(args.cpus),
            "--memory",
            args.memory,
            "--network",
            "none",
            "-v",
            f"{samples}:/in:ro",
            "-v",
            f"{tools}:/tools:ro",
            "--tmpfs",
            "/work:rw,size=2g,uid=1000,gid=1000",
            args.image,
            "sleep",
            "infinity",
        ],
        check=True,
        capture_output=True,
    )
    result: dict = {
        "image": args.image,
        "cpus": args.cpus,
        "memory": args.memory,
        "reps": args.reps,
        "limit_s": args.limit,
        "lo_version": dexec(["soffice", "--version"], timeout=120).stdout.strip(),
        "cgroup_cpu_max": dexec(["cat", "/sys/fs/cgroup/cpu.max"], timeout=30).stdout.strip(),
        "cgroup_memory_max": dexec(["cat", "/sys/fs/cgroup/memory.max"], timeout=30).stdout.strip(),
        "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "docs": [],
    }
    try:
        # 프로필을 처음 만드는 비용은 따로 기록하고, 이후 콜드 측정은 만들어 둔 프로필을 다시 쓴다.
        warm = docs[0]
        result["fresh_profile_cold"] = run_cold(warm, False, args.limit)
        result["listener_start_s"] = start_listener()
        run_res(warm, False, args.limit)  # 상주 프로세스의 첫 문서 비용을 측정에서 뺀다
        for i, doc in enumerate(docs, 1):
            entry: dict = {
                "file": doc,
                "bytes": os.path.getsize(os.path.join(samples, doc)),
                "docx_app_pages": docx_app_pages(os.path.join(samples, doc)),
                "runs": {m: [] for m in MODES},
            }
            for _ in range(args.reps):
                entry["runs"]["cold_full"].append(run_cold(doc, False, args.limit))
                entry["runs"]["cold_page1"].append(run_cold(doc, True, args.limit))
                entry["runs"]["res_full"].append(run_res(doc, False, args.limit))
                entry["runs"]["res_page1"].append(run_res(doc, True, args.limit))
            entry["summary"] = {m: summarize(entry["runs"][m]) for m in MODES}
            result["docs"].append(entry)
            sm = entry["summary"]
            print(
                f"[{i}/{len(docs)}] {doc} pages={sm['cold_full'].get('pages')} "
                + " ".join(f"{m}={sm[m].get('median_s')}" for m in MODES),
                flush=True,
            )
            with open(args.out, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=1)
        result["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
    finally:
        if not args.keep:
            subprocess.run(["docker", "rm", "-f", CONTAINER], capture_output=True, check=False)
    return 0


# ---------------------------------------------------------------- 요약 보고
def p95(xs: list[float]) -> float | None:
    """가장 가까운 순위 방식(nearest-rank)의 95백분위수."""
    if not xs:
        return None
    xs = sorted(xs)
    k = max(1, -(-95 * len(xs) // 100))  # ceil(0.95 n)
    return xs[k - 1]


def report(args: argparse.Namespace) -> int:
    with open(args.json, encoding="utf-8") as f:
        data = json.load(f)
    docs = data["docs"]

    def bucket(p):
        if p is None:
            return "unknown"
        return "1-10" if p <= 10 else "11-50" if p <= 50 else "51-99" if p <= 99 else ">=100"

    print(
        "| file | KiB | app.xml pages | PDF pages | cold_full | cold_page1 | res_full | res_page1 "
        "| cold maxRSS MiB | res VmRSS MiB | status |"
    )
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    counts = {"pass": 0, "fail": 0, "untestable": 0}
    for d in docs:
        s = d["summary"]
        sts = [x for m in MODES for x in s[m]["statuses"]]
        if all(x == "ok" for x in sts):
            st = "pass"
        elif any(x in ("fail", "timeout") for x in sts):
            st = "fail(" + ",".join(sorted({x for x in sts if x != "ok"})) + ")"
        else:
            st = "untestable"
        counts["pass" if st == "pass" else "fail" if st.startswith("fail") else "untestable"] += 1
        res_rss = [r.get("vmrss_kb") for r in d["runs"]["res_full"] if r.get("vmrss_kb")]
        print(
            f"| {d['file']} | {d['bytes'] // 1024} | {d['docx_app_pages']} | "
            f"{s['cold_full'].get('pages')} | "
            + " | ".join(str(s[m].get("median_s")) for m in MODES)
            + f" | {round(s['cold_full'].get('median_rss_kb', 0) / 1024)} | "
            f"{round(statistics.median(res_rss) / 1024) if res_rss else None} | {st} |"
        )
    print()
    print("documents:", counts)
    print()
    print("| bucket | n | " + " | ".join(f"{m} median / p95 / max" for m in MODES) + " |")
    print("|---|---|" + "---|" * len(MODES))
    groups: dict = {}
    for d in docs:
        groups.setdefault(bucket(d["summary"]["cold_full"].get("pages")), []).append(d)
    for b in ("1-10", "11-50", "51-99", ">=100", "unknown"):
        if b not in groups:
            continue
        cells = []
        for m in MODES:
            xs = [d["summary"][m]["median_s"] for d in groups[b] if "median_s" in d["summary"][m]]
            cells.append(f"{statistics.median(xs):.2f} / {p95(xs):.2f} / {max(xs):.2f}" if xs else "-")
        print(f"| {b} | {len(groups[b])} | " + " | ".join(cells) + " |")
    print()
    for m in MODES:
        xs = [d["summary"][m]["median_s"] for d in docs if "median_s" in d["summary"][m]]
        if xs:
            print(
                f"{m}: n={len(xs)} mean={statistics.mean(xs):.3f}s -> {3600 / statistics.mean(xs):.0f} docs/hour/core"
            )
    pm = [(d["docx_app_pages"], d["summary"]["cold_full"].get("pages")) for d in docs]
    pm = [(a, b) for a, b in pm if a is not None and b is not None]
    same = sum(1 for a, b in pm if a == b)
    print(f"\npage count app.xml vs PDF: {same}/{len(pm)} equal")
    print("fresh_profile_cold:", data.get("fresh_profile_cold"))
    print("listener_start_s:", data.get("listener_start_s"))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("run", help="호스트에서 전체 측정")
    a.add_argument("--samples", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--image", default="docengine-lo:26.2.6")
    a.add_argument("--cpus", default="1")
    a.add_argument("--memory", default="4g")
    a.add_argument("--reps", type=int, default=3)
    a.add_argument("--limit", type=int, default=300, help="한 번 변환의 상한(초), TH-52 상한과 같다")
    a.add_argument("--only", help="파일 이름 정규식(시험 실행용)")
    a.add_argument("--keep", action="store_true", help="끝난 뒤 컨테이너를 지우지 않는다")
    a.set_defaults(func=run)
    b = sub.add_parser("uno-one", help="컨테이너 안에서 상주 soffice로 한 건 변환")
    b.add_argument("--inp", required=True)
    b.add_argument("--outp", required=True)
    b.add_argument("--page1", action="store_true")
    b.set_defaults(func=uno_one)
    c = sub.add_parser("report", help="JSON 결과를 표로 요약")
    c.add_argument("json")
    c.set_defaults(func=report)
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
