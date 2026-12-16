"""docengine 명령(REQ-API-020·021): 성공 0, 사용법 오류 2, 처리 실패 3. 실패하면 표준 오류에 {"code", "message"} JSON 한 줄."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from collections.abc import Callable, Sequence
from functools import partial
from pathlib import Path
from typing import Any


def _bench(args: argparse.Namespace) -> int:
    from docengine.bench import pipeline, report
    from docengine.bench.corpus import manifest_path

    manifest = manifest_path(args.corpus)
    if not manifest.is_file():
        print(f"평가 묶음 목록이 없다: {manifest}. --corpus에 corpus/manifest 아래 csv 이름을 준다.", file=sys.stderr)
        return 2
    root = os.environ.get("REA_HWP_CORPUS")
    if not root:
        print("REA_HWP_CORPUS에 평가 묶음 문서가 있는 폴더를 지정해야 한다.", file=sys.stderr)
        return 2
    from docengine.bench import structure_pipeline

    if structure_pipeline.is_structure_manifest(manifest):
        return _structure_bench(args, manifest, Path(root))
    check = [th.strip() for th in args.check_th.split(",") if th.strip()] if args.check_th else []
    baseline = None
    if args.baseline is not None:
        try:
            baseline = report.load_baseline(args.baseline)
        except (OSError, ValueError) as error:
            print(f"--baseline 보고서를 읽지 못했다: {error}", file=sys.stderr)
            return 2
    if args.engine == "rea-hwp" and not os.environ.get("REA_HWP_PYTHON"):
        from docengine.bench.rea_hwp_adapter import MISSING_PYTHON

        print(MISSING_PYTHON, file=sys.stderr)
        return 2
    built = pipeline.run_bench(
        manifest=manifest,
        root=Path(root),
        out=args.out,
        corpus=args.corpus,
        limit=args.limit,
        jobs=args.jobs,
        engine=args.engine,
        baseline=baseline,
    )
    counts = built["counts"]
    print(
        f"documents: {counts['documents']}  pass: {counts['pass']}  fail: {counts['fail']}  unchecked: {counts['unchecked']}"
    )
    for th in ("TH-01", "TH-10", "TH-11", "TH-13"):
        entry = built["thresholds"][th]
        print(f"{th}: {entry['status']} value={entry.get('value')} target={entry.get('target')}")
    print(f"report: {args.out / 'report.json'}, {args.out / 'report.html'}")
    failing = report.failing_thresholds(built, check)
    if failing:
        print("check-th not passed: " + ", ".join(failing), file=sys.stderr)
        return 1
    return 0


def _structure_bench(args: argparse.Namespace, manifest: Path, root: Path) -> int:
    """파싱 품질 묶음(docs/spec/parse-quality.md): 형식별 PQ 값을 출력한다. TH 판정은 하지 않는다."""
    from docengine.bench import structure_pipeline

    if args.engine != "docengine" or args.check_th or args.baseline is not None:
        print("파싱 품질 묶음은 --engine docengine만 받고 --check-th·--baseline을 쓰지 않는다.", file=sys.stderr)
        return 2
    built = structure_pipeline.run_structure_bench(
        manifest=manifest, root=root, out=args.out, corpus=args.corpus, limit=args.limit, jobs=args.jobs
    )
    for fmt, values in [*built["formats"].items(), *built["groups"].items()]:
        shown = "  ".join(f"{name}={values[name]['value']}" for name in ("PQ-01", "PQ-02", "PQ-03", "PQ-04", "PQ-05"))
        print(
            f"{fmt}: documents={values['documents']} error={values['error']} unchecked={values['unchecked']}  {shown}"
        )
    print(f"report: {args.out / 'report.json'}, {args.out / 'documents.csv'}")
    return 0


#: 하위 명령 10개(REQ-API-020).
SUBCOMMANDS = ("parse", "md", "chunks", "render", "package", "locate", "find", "breakage-report", "bench", "serve")
#: docengine bench의 비교 대상. docengine.bench.pipeline.ADAPTERS 키와 같아야 한다(점수판 묶음 없이 명령을 띄우려고 여기 둔다).
BENCH_ENGINES = ("docengine", "rea-hwp")
#: fetch-ocr-models의 받기·해시 대조·파일 쓰기 실패. 문서 처리 실패(3)와 구분한다.
FETCH_FAILED_EXIT = 1
#: 검토 화면은 원본 문서를 그대로 보이므로 이 기계 밖에서 열리지 않게 고정한다.
REVIEW_HOST = "127.0.0.1"


def _write(text: str, out: Path | None) -> None:
    _write_bytes(text.encode("utf-8"), out)


def _write_bytes(content: bytes, out: Path | None) -> None:
    if out is None:
        sys.stdout.flush()
        sys.stdout.buffer.write(content if content.endswith(b"\n") else content + b"\n")
        sys.stdout.buffer.flush()
    else:
        out.write_bytes(content)


def _converted(path: Path, password: str | None, finish: Callable[..., Any]) -> Any:
    """문서를 엔진 프로세스에서 읽고 같은 프로세스·메모리 상한 아래에서 finish(정본, 그림 표)로 출력까지 만든다."""
    from docengine.engines import EngineOptions, run

    stream = run(path.read_bytes(), path.name, EngineOptions(password=password), finish=finish, deliver_canonical=False)
    return stream.finished()


def _json_bytes(canonical: Any, images: Any) -> bytes:
    from docengine import api

    return api.to_json(canonical).encode("utf-8")


def _markdown_bytes(options: dict[str, Any], canonical: Any, images: Any) -> bytes:
    from docengine import api

    return api.to_markdown(canonical, **options).encode("utf-8")


def _chunks_bytes(options: dict[str, Any], canonical: Any, images: Any) -> bytes:
    from docengine import api

    return json.dumps(api.chunk(canonical, **options), ensure_ascii=False).encode("utf-8")


def _page_bytes(page: int, page_format: str, canonical: Any, images: Any) -> bytes:
    from docengine import api

    return api.render_page(canonical, page, page_format, images).encode("utf-8")


def _package_files(include_canonical: bool, key: bytes | None, canonical: Any, images: Any) -> list[tuple[str, bytes]]:
    from docengine import api
    from docengine.package import encrypt_package

    files = api.build_package(canonical, images, include_canonical=include_canonical)
    return encrypt_package(files, key) if key else files


def _parse(args: argparse.Namespace) -> int:
    _write_bytes(_converted(args.file, args.password, _json_bytes), args.out)
    return 0


def _md(args: argparse.Namespace) -> int:
    if args.command == "md":
        options = {
            "furniture": args.furniture,
            "anchors": args.anchors,
            "comments": args.comments,
            "table_style": args.table_style,
            "forms": args.forms,
        }
        _write_bytes(_converted(args.file, args.password, partial(_markdown_bytes, options)), None)
    else:
        options = {
            "ceiling": args.ceiling,
            "context_header": not args.no_context_header,
            "table_format": args.table_format,
            "source_name": args.file.name,
        }
        _write_bytes(_converted(args.file, args.password, partial(_chunks_bytes, options)), None)
    return 0


def _render(args: argparse.Namespace) -> int:
    render = partial(_page_bytes, args.page, args.format)
    if args.input.suffix == ".json":
        from docengine import api
        from docengine.engines import CappedCall

        canonical = api.load(args.input)
        content = CappedCall(render, (canonical, {}), canonical.metadata.format).result()
    else:
        content = _converted(args.input, args.password, render)
    _write_bytes(content, args.out)
    return 0


def _package(args: argparse.Namespace) -> int:
    from docengine.package import write_tar

    key = bytes.fromhex(args.key) if args.key else None
    files = _converted(args.file, args.password, partial(_package_files, not args.no_canonical, key))
    with args.out.open("wb") as stream:
        write_tar(files, stream)
    return 0


def _locate(args: argparse.Namespace) -> int:
    from docengine import api

    found = api.locate(api.load(args.canonical), args.element, args.start, args.end)
    _write(json.dumps([[page, list(box)] for page, box in found]), None)
    return 0


def _find(args: argparse.Namespace) -> int:
    from docengine import api

    _write(
        json.dumps([list(span) for span in api.find_text(api.load(args.canonical), args.phrase)], ensure_ascii=False),
        None,
    )
    return 0


def _breakage_report(args: argparse.Namespace) -> int:
    """폴더의 정본들에서 형식·엔진·신호·글꼴 이름·컨트롤 종류·경고 코드별 빈도를 낸다. 문서 글은 내보내지 않는다(REQ-VIEW-034)."""
    from docengine import api
    from docengine.model import TEXT_BLOCK_KINDS, GlyphRun, iter_all_elements, iter_draw_items
    from docengine.view.breakage import OVERLAP_MAX, TEXT_LOSS_MAX, document_broken

    formats: Counter[str] = Counter()
    engines: Counter[str] = Counter()
    fonts: Counter[str] = Counter()
    controls: Counter[str] = Counter()
    warnings: Counter[str] = Counter()
    signals: Counter[str] = Counter({"text_loss": 0, "overlap": 0, "overflow": 0, "missing_image": 0, "failed": 0})
    documents = broken = 0
    for path in sorted(args.folder.glob("*.json")):
        canonical = api.load(path)
        documents += 1
        formats[canonical.metadata.format.value if canonical.metadata.format else "unknown"] += 1
        engines.update(info.name for info in canonical.engine_log.engines)
        warnings.update(record.code.value for record in canonical.warnings)
        controls.update(e.kind.value for e in iter_all_elements(canonical.document) if e.kind not in TEXT_BLOCK_KINDS)
        for page in canonical.pages or ():
            fonts.update(item.font_name for item in iter_draw_items(page.items) if isinstance(item, GlyphRun))
        for page_signals in canonical.breakage:
            signals["text_loss"] += page_signals.text_loss_ratio > TEXT_LOSS_MAX
            signals["overlap"] += page_signals.overlap_ratio > OVERLAP_MAX
            signals["overflow"] += page_signals.overflow_count >= 1
            signals["missing_image"] += page_signals.missing_image_count >= 1
            signals["failed"] += page_signals.failed or page_signals.timed_out
        broken += document_broken(canonical.breakage)
    report = {
        "documents": documents,
        "broken_documents": broken,
        "formats": dict(formats),
        "engines": dict(engines),
        "signals": dict(signals),
        "fonts": dict(fonts.most_common()),
        "controls": dict(controls),
        "warnings": dict(warnings),
    }
    _write(json.dumps(report, ensure_ascii=False, sort_keys=True), None)
    return 0


def _serve(args: argparse.Namespace) -> int:
    import uvicorn

    from docengine.server import ServerConfig, create_app

    try:
        config = ServerConfig.from_cli_and_env(
            max_active=args.max_active,
            max_waiting=args.max_waiting,
            timeout_seconds=args.timeout_seconds,
            max_jobs_per_worker=args.max_jobs_per_worker,
            job_retention_seconds=args.job_retention_seconds,
            job_store_max_bytes=args.job_store_max_bytes,
            max_queued_jobs=args.max_queued_jobs,
            max_active_jobs=args.max_active_jobs,
            log_format=args.log_format,
        )
    except ValueError as error:
        print(f"변환 서버 설정이 잘못됐다: {error}", file=sys.stderr)
        return 2
    uvicorn.run(create_app(config), host=args.host, port=args.port)
    return 0


def _review(args: argparse.Namespace) -> int:
    """파일별 검토 화면을 띄운다. REQ-API-020의 하위 명령 10개 밖의 보조 명령이고 127.0.0.1에만 묶는다."""
    import uvicorn

    from docengine.review import VIEWER_APP, create_review_app

    if not args.folder.is_dir():
        print(f"검토할 폴더가 없다: {args.folder}", file=sys.stderr)
        return 2
    if not (VIEWER_APP / "index.html").is_file():
        print(
            f"기본 뷰어 화면 빌드 산출물 {VIEWER_APP}이 없다. viewer에서 npm ci && npm run build를 먼저 한다.",
            file=sys.stderr,
        )
        return 2
    try:
        app = create_review_app(args.folder, port=args.port)
    except ValueError as error:
        print(f"검토 화면을 띄우지 못했다: {error}", file=sys.stderr)
        return 2
    print(f"검토 화면: http://{REVIEW_HOST}:{args.port}/", flush=True)
    uvicorn.run(app, host=REVIEW_HOST, port=args.port)
    return 0


def _perf(args: argparse.Namespace) -> int:
    """성능·서버 지표(TH-51~58)를 측정한다. REQ-API-020의 하위 명령 10개 밖의 점수판 보조 명령이다."""
    from docengine.bench import perf, report
    from docengine.bench.corpus import manifest_path

    manifest = manifest_path(args.corpus)
    if not manifest.is_file():
        print(f"평가 묶음 목록이 없다: {manifest}. --corpus에 corpus/manifest 아래 csv 이름을 준다.", file=sys.stderr)
        return 2
    root = os.environ.get("REA_HWP_CORPUS")
    if not root:
        print("REA_HWP_CORPUS에 평가 묶음 문서가 있는 폴더를 지정해야 한다.", file=sys.stderr)
        return 2
    options = perf.PerfOptions(
        samples=args.samples,
        repeats=args.repeats,
        load_seconds=args.load_seconds,
        concurrency=args.concurrency,
        scale_seconds=args.scale_seconds,
        scale_jobs=args.scale_jobs,
        seed=args.seed,
        only=args.only or frozenset(perf.PERF_THRESHOLDS),
    )
    thresholds = report.load_thresholds(report.REQUIREMENTS)
    built = perf.run_perf(manifest, Path(root), args.out, args.corpus, options, thresholds)
    for line in perf.iter_summary(built):
        print(line)
    print(f"perf: {args.out / 'perf.json'}")
    for failure in built["failures"]:
        print(f"측정 단계 {failure['stage']} 실패: {failure['reason']}", file=sys.stderr)
    return 1 if built["failures"] else 0


def _fetch_ocr_models(args: argparse.Namespace) -> int:
    from docengine.engines.image import fetch_models, models

    folder: Path = args.folder.resolve()
    try:
        fetched = fetch_models.fetch_models(folder, models.OCR_MODELS)
    except fetch_models.FetchFailed as error:
        print(f"OCR 모델을 받지 못했다: {error}", file=sys.stderr)
        return FETCH_FAILED_EXIT
    for model in fetched:
        print(f"{'받음' if model.downloaded else '있음(해시 일치)'}: {model.path}")
    print(f"OCR을 켜려면 {models.MODEL_DIR_ENV}={folder} 를 준다")
    return 0


def _perf_only(text: str) -> frozenset[str]:
    from docengine.bench import perf

    try:
        return perf.parse_only(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="docengine")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("parse", "문서를 정본 JSON으로"),
        ("md", "공통 규격 md 출력"),
        ("chunks", "검색용 청크 JSON 출력"),
    ):
        sub = commands.add_parser(name, help=help_text)
        sub.add_argument("file", type=Path)
        sub.add_argument("--password")
        if name == "md":
            sub.add_argument("--furniture", action="store_true", help="머리말·꼬리말·쪽 번호를 넣는다")
            sub.add_argument("--anchors", action="store_true", help="블록마다 요소 id 주석을 단다")
            sub.add_argument("--comments", action="store_true", help="메모를 문서 끝 절에 쓴다")
            sub.add_argument("--table-style", choices=("auto", "flatten"), default="auto")
            sub.add_argument("--forms", choices=("table", "kv"), default="table")
        if name == "chunks":
            sub.add_argument("--ceiling", type=int, default=1200, help="청크 글자 상한")
            sub.add_argument("--no-context-header", action="store_true", help="문서 제목과 절 경로를 넣지 않는다")
            sub.add_argument("--table-format", choices=("md", "key_value"), default="md")
        if name == "parse":
            sub.add_argument("-o", "--out", type=Path)
    render = commands.add_parser("render", help="정본(.json)이나 문서의 한 쪽을 쪽 SVG·HTML로")
    render.add_argument("input", type=Path)
    render.add_argument("--page", type=int, required=True)
    render.add_argument("--format", choices=["svg", "html", "png"], default="svg")
    render.add_argument("--password")
    render.add_argument("-o", "--out", type=Path)
    package = commands.add_parser("package", help="문서를 뷰 패키지 tar로")
    package.add_argument("file", type=Path)
    package.add_argument("-o", "--out", type=Path, required=True)
    package.add_argument("--password")
    package.add_argument("--key", help="64자리 16진 AES-256 키. 주면 파일별로 암호화한다")
    package.add_argument("--no-canonical", action="store_true")
    locate = commands.add_parser("locate", help="요소 id·글자 범위의 쪽과 상자")
    locate.add_argument("canonical", type=Path)
    locate.add_argument("--element", required=True)
    locate.add_argument("--start", type=int)
    locate.add_argument("--end", type=int)
    find = commands.add_parser("find", help="구절을 찾아 (요소 id, 시작, 끝)")
    find.add_argument("canonical", type=Path)
    find.add_argument("phrase")
    report = commands.add_parser("breakage-report", help="정본 폴더의 깨짐 신호 집계(문서 글 없음)")
    report.add_argument("folder", type=Path)
    bench = commands.add_parser("bench", help="평가 묶음을 채점해 JSON·HTML 보고서를 낸다")
    bench.add_argument("--corpus", required=True, help="corpus/manifest/<이름>.csv의 이름(예: h1)")
    bench.add_argument(
        "--engine",
        required=True,
        choices=BENCH_ENGINES,
        help="채점할 엔진. rea-hwp는 REA_HWP_PYTHON에 준 외부 rea-hwp 가상환경의 python으로 돈다",
    )
    bench.add_argument("--out", required=True, type=Path)
    bench.add_argument("--limit", type=int, default=0, help="목록 앞에서부터 이 수만큼만 채점한다(0이면 전부)")
    bench.add_argument("--jobs", type=int, default=1)
    bench.add_argument("--check-th", default="", help="쉼표로 나눈 TH 목록. 하나라도 통과가 아니면 종료 코드 1")
    bench.add_argument("--baseline", type=Path, help="TH-82를 측정할 기준 report.json(같은 묶음의 rea-hwp 0.2.13 채점)")
    serve = commands.add_parser("serve", help="저장하지 않는 변환 서버를 띄운다")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument(
        "--max-active",
        type=int,
        default=None,
        help="동시 변환 작업자 수(환경 변수 DOCENGINE_SERVER_MAX_ACTIVE, 기본 2)",
    )
    serve.add_argument(
        "--max-waiting", type=int, default=None, help="대기열 상한(환경 변수 DOCENGINE_SERVER_MAX_WAITING, 기본 8)"
    )
    serve.add_argument(
        "--timeout-seconds",
        type=float,
        default=None,
        help="요청 처리 시간 상한 초(환경 변수 DOCENGINE_SERVER_TIMEOUT_SECONDS, 기본 300)",
    )
    serve.add_argument(
        "--max-jobs-per-worker",
        type=int,
        default=None,
        help="작업자 교체 기준 처리 건수(환경 변수 DOCENGINE_SERVER_MAX_JOBS_PER_WORKER, 기본 100)",
    )
    serve.add_argument(
        "--job-retention-seconds",
        type=float,
        default=None,
        help="비동기 작업 결과 메모리 보관 시간 초(환경 변수 DOCENGINE_SERVER_JOB_RETENTION_SECONDS, 기본 600)",
    )
    serve.add_argument(
        "--job-store-max-bytes",
        type=int,
        default=None,
        help="비동기 작업 메모리 보관 총량 상한 바이트(환경 변수 DOCENGINE_SERVER_JOB_STORE_MAX_BYTES, 기본 1GiB)",
    )
    serve.add_argument(
        "--max-queued-jobs",
        type=int,
        default=None,
        help="비동기 작업 대기열 상한(환경 변수 DOCENGINE_SERVER_MAX_QUEUED_JOBS, 기본 64)",
    )
    serve.add_argument(
        "--max-active-jobs",
        type=int,
        default=None,
        help="동시 실행 비동기 작업 수 상한(환경 변수 DOCENGINE_SERVER_MAX_ACTIVE_JOBS, 기본 max_active-1 또는 1)",
    )
    serve.add_argument(
        "--log-format",
        choices=("json", "text"),
        default=None,
        help="구조화 로그 형식(환경 변수 DOCENGINE_LOG_FORMAT, 기본 json)",
    )
    review = commands.add_parser("review", help="폴더 안 문서의 쪽 보기와 파싱 결과를 나란히 보는 검토 화면(127.0.0.1)")
    review.add_argument("folder", type=Path)
    review.add_argument("--port", type=int, default=8010)
    fetch = commands.add_parser(
        "fetch-ocr-models",
        help="OCR 모델 파일(검출·인식 모델과 문자 사전)을 고정한 URL에서 받아 SHA-256을 대조한다",
        description=(
            "이미지·그림 속 글을 읽는 PP-OCRv5 ONNX 모델 두 파일과 인식 문자 사전을 고정한 URL에서 받아 고정한 SHA-256과 대조한다. "
            "해시가 이미 맞는 파일은 다시 받지 않는다. 엔진은 실행 중에 모델을 받지 않으므로, 이 명령이 채운 폴더를 "
            "환경 변수 DOCENGINE_OCR_MODEL_DIR로 주어야 OCR이 켜진다. OCR을 돌리려면 image extras"
            "(docengine[image])도 설치되어 있어야 한다."
        ),
        epilog=(
            "종료 코드: 0 성공, 1 받기 실패(네트워크·연결 끊김), SHA-256 불일치, 폴더를 만들거나 쓰지 못함"
            "(어느 경우든 받다 만 파일은 남기지 않는다)."
        ),
    )
    fetch.add_argument(
        "folder", type=Path, help="모델을 둘 폴더(없으면 만든다). DOCENGINE_OCR_MODEL_DIR에 같은 값을 준다"
    )
    perf = commands.add_parser("perf", help="성능·서버 지표(TH-51~58)를 측정해 perf.json을 낸다")
    perf.add_argument("--corpus", default="h1", help="corpus/manifest/<이름>.csv의 이름")
    perf.add_argument("--out", required=True, type=Path)
    perf.add_argument("--samples", type=int, default=30, help="목록에서 무작위로 고를 문서 수(0이면 전부)")
    perf.add_argument("--repeats", type=int, default=5, help="문서마다 첫 쪽 표시·쪽 이동·쪽 보기 생성을 반복할 수")
    perf.add_argument("--load-seconds", type=float, default=1800.0, help="TH-55 부하 시간(초)")
    perf.add_argument("--concurrency", type=int, default=0, help="TH-55 동시 작업 수(0이면 코어 수·메모리로 정한다)")
    perf.add_argument("--scale-seconds", type=float, default=120.0, help="TH-57 서버 1개·3개 부하 시간(초, 각각)")
    perf.add_argument("--scale-jobs", type=int, default=1, help="TH-57 서버 프로세스 하나의 동시 처리 수")
    perf.add_argument("--seed", type=int, default=0)
    perf.add_argument("--only", type=_perf_only, help="측정할 지표만 쉼표로 고른다(예: TH-57,TH-55). 없으면 전부")
    return parser


_HANDLERS: dict[str, Callable[[argparse.Namespace], int]] = {
    "parse": _parse,
    "md": _md,
    "chunks": _md,
    "render": _render,
    "package": _package,
    "locate": _locate,
    "find": _find,
    "breakage-report": _breakage_report,
    "bench": _bench,
    "serve": _serve,
    "perf": _perf,
    "review": _review,
    "fetch-ocr-models": _fetch_ocr_models,
}


def main(argv: Sequence[str] | None = None) -> int:
    from docengine.errors import ParseError

    args = _parser().parse_args(argv)
    try:
        return _HANDLERS[args.command](args)
    except ParseError as error:
        print(json.dumps({"code": error.code.value, "message": error.message}, ensure_ascii=False), file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
