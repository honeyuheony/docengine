"""변환 서버 안정성 측정 도구 진입점: uv run python tools/stress/run.py <load|soak|hostile|all> --out <폴더>."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from docengine.bench import perf
from docengine.bench.corpus import REPO_ROOT
from stress.hostile import generate_hostile_suite, run_hostile_suite
from stress.inputs import DEFAULT_FORMAT_COUNTS, InputSample, collect_corpus_samples, write_inputs_csv
from stress.monitor import DEFAULT_LO_IMAGE
from stress.server import ManagedServerConfig, build_server_env
from stress.workload import parse_profile, run_jobs_suite, run_load_suite, run_soak_suite


def _add_common_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--out", type=Path, required=True, help="결과를 저장할 폴더")
    parser.add_argument("--url", default=None, help="이미 떠 있는 서버 URL(지정하면 서버를 직접 띄우지 않음)")
    parser.add_argument("--server-pid", type=int, default=None, help="--url 사용 시 RSS를 잴 서버 PID(선택)")
    parser.add_argument("--port", type=int, default=18160, help="직접 띄우는 서버 포트(기본 18160)")
    parser.add_argument("--seed", type=int, default=16, help="표본 선택·순서 고정 시드")
    parser.add_argument("--hwp-corpus", type=Path, default=None, help="HWP·HWPX 말뭉치 폴더(기본 REA_HWP_CORPUS)")
    parser.add_argument("--data-root", type=Path, default=None, help="오피스·PDF·이미지 데이터 폴더(기본 data/)")
    parser.add_argument("--settle-seconds", type=float, default=30.0, help="끝난 뒤 잔류 프로세스 확인 대기 시간(초)")
    parser.add_argument("--docker-image", default=DEFAULT_LO_IMAGE, help="LibreOffice Docker 이미지 이름")
    parser.add_argument("--timeout-seconds", type=float, default=None, help="서버 ServerConfig.timeout_seconds 재정의")
    parser.add_argument(
        "--http-timeout", type=float, default=perf.HTTP_TIMEOUT_SECONDS, help="클라이언트 HTTP 대기 상한(초)"
    )
    parser.add_argument("--soffice-command", default=None, help="DOCENGINE_SOFFICE_COMMAND 재정의")
    parser.add_argument("--ocr-model-dir", type=Path, default=None, help="DOCENGINE_OCR_MODEL_DIR 재정의")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="stress", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    load_p = sub.add_parser("load", help="동시 부하(1·4·8·16) × 서버 설정 2종 측정")
    _add_common_args(load_p)
    load_p.add_argument("--minutes", type=float, default=10.0, help="단계당 측정 시간(분)")
    load_p.add_argument("--concurrency", default="1,4,8,16", help="쉼표로 구분한 동시 요청 수 목록")
    load_p.add_argument("--profiles", default="default,expanded", help="쉼표로 구분한 서버 설정 목록(default,expanded)")
    load_p.add_argument(
        "--unique-filenames", action="store_true", help="요청마다 다른 파일 이름을 써 InFlight 결과 공유를 끈다"
    )

    soak_p = sub.add_parser("soak", help="동시 4 장시간 연속 처리 측정")
    _add_common_args(soak_p)
    soak_p.add_argument("--minutes", type=float, default=120.0, help="연속 측정 시간(분, 기본 120)")
    soak_p.add_argument("--concurrency", type=int, default=4, help="동시 요청 수(기본 4)")
    soak_p.add_argument("--max-active", type=int, default=4, help="서버 max_active(기본 4)")
    soak_p.add_argument("--max-waiting", type=int, default=32, help="서버 max_waiting(기본 32)")
    soak_p.add_argument("--bucket-minutes", type=float, default=10.0, help="추이 표 구간 길이(분, 기본 10)")
    soak_p.add_argument(
        "--unique-filenames", action="store_true", help="요청마다 다른 파일 이름을 써 InFlight 결과 공유를 끈다"
    )

    hostile_p = sub.add_parser("hostile", help="깨진·악성 입력 묶음 생성 및 측정")
    _add_common_args(hostile_p)
    hostile_p.add_argument("--max-active", type=int, default=None, help="서버 max_active(미지정 시 기본값)")
    hostile_p.add_argument("--max-waiting", type=int, default=None, help="서버 max_waiting(미지정 시 기본값)")
    hostile_p.add_argument("--only", default="", help="쉼표로 고른 악성 입력 이름(또는 접두어)만 실행")
    hostile_p.add_argument("--no-canary", action="store_true", help="사이사이 정상 문서 확인 생략")

    jobs_p = sub.add_parser("jobs", help="B-11 재현: 큰 문서는 /v1/jobs, 작은 hwpx·pdf는 /v1/convert 동시 측정")
    _add_common_args(jobs_p)
    jobs_p.add_argument("--minutes", type=float, default=10.0, help="측정 시간(분, 기본 10)")
    jobs_p.add_argument("--job-concurrency", type=int, default=4, help="/v1/jobs 큰 문서 동시 제출 수(기본 4)")
    jobs_p.add_argument("--interactive-concurrency", type=int, default=4, help="/v1/convert 작은 문서 동시 수(기본 4)")
    jobs_p.add_argument("--max-active", type=int, default=4, help="서버 max_active(기본 4)")
    jobs_p.add_argument("--max-waiting", type=int, default=32, help="서버 max_waiting(기본 32)")
    jobs_p.add_argument(
        "--unique-filenames", action="store_true", help="요청마다 다른 파일 이름을 써 InFlight 결과 공유를 끈다"
    )

    all_p = sub.add_parser("all", help="load, soak, hostile 전체를 차례로 실행")
    _add_common_args(all_p)
    all_p.add_argument("--minutes", type=float, default=10.0, help="load 단계당 시간(분)")
    all_p.add_argument("--soak-minutes", type=float, default=120.0, help="soak 시간(분)")
    all_p.add_argument("--concurrency", default="1,4,8,16", help="load 동시 요청 수 목록")
    all_p.add_argument("--profiles", default="default,expanded", help="load 서버 설정 목록")
    all_p.add_argument("--soak-concurrency", type=int, default=4, help="soak 동시 요청 수")
    all_p.add_argument("--soak-max-active", type=int, default=4, help="soak 서버 max_active")
    all_p.add_argument("--soak-max-waiting", type=int, default=32, help="soak 서버 max_waiting")
    all_p.add_argument("--bucket-minutes", type=float, default=10.0, help="soak 추이 구간(분)")
    all_p.add_argument(
        "--unique-filenames", action="store_true", help="요청마다 다른 파일 이름을 써 InFlight 결과 공유를 끈다"
    )
    return parser


def _parse_concurrencies(raw: str) -> list[int]:
    values = [int(part.strip()) for part in raw.split(",") if part.strip()]
    if not values or any(v <= 0 for v in values):
        raise ValueError(f"동시 수는 양의 정수여야 한다: {raw!r}")
    return values


def _pick_canaries(samples: Sequence[InputSample]) -> list[InputSample]:
    """형식별로 가장 작은 정상 문서를 카나리(회복 확인용)로 고른다."""
    by_fmt: dict[str, InputSample] = {}
    for sample in sorted(samples, key=lambda s: s.size_bytes):
        if sample.format in ("hwp", "hwpx", "docx", "pdf"):
            by_fmt.setdefault(sample.format, sample)
    return [by_fmt[fmt] for fmt in ("hwp", "hwpx", "pdf", "docx") if fmt in by_fmt]


def _resolve_roots(args: argparse.Namespace) -> tuple[Path | None, Path]:
    hwp_env = os.environ.get("REA_HWP_CORPUS")
    hwp_corpus = args.hwp_corpus or (Path(hwp_env) if hwp_env else None)
    tool_data = Path(__file__).resolve().parents[2] / "data"
    default_data = tool_data if tool_data.is_dir() else (REPO_ROOT / "data")
    data_root = args.data_root or default_data
    return hwp_corpus, data_root


def _run_hostile(
    args: argparse.Namespace,
    samples: Sequence[InputSample],
    hwp_corpus: Path | None,
    server_env: dict[str, str],
    out_dir: Path,
    files_dir: Path,
) -> dict[str, Any]:
    cases = generate_hostile_suite(files_dir, corpus_samples=samples, hwp_corpus=hwp_corpus, seed=args.seed)
    only_raw = getattr(args, "only", "")
    if only_raw:
        filters = [part.strip() for part in only_raw.split(",") if part.strip()]
        cases = [c for c in cases if any(c.name == f or c.name.startswith(f) for f in filters)]
        if not cases:
            raise ValueError(f"--only 조건 {filters}에 맞는 악성 입력이 없다")
    canaries = [] if getattr(args, "no_canary", False) else _pick_canaries(samples)
    cfg = ManagedServerConfig(
        port=args.port,
        max_active=getattr(args, "max_active", None),
        max_waiting=getattr(args, "max_waiting", None),
        timeout_seconds=args.timeout_seconds,
    )
    return run_hostile_suite(
        cases=cases,
        canaries=canaries,
        out_dir=out_dir,
        port=args.port,
        url=args.url,
        server_pid=args.server_pid,
        server_config=cfg,
        server_env=server_env,
        http_timeout=args.http_timeout,
        settle_seconds=args.settle_seconds,
        docker_image=args.docker_image,
    )


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    hwp_corpus, data_root = _resolve_roots(args)
    samples = collect_corpus_samples(
        hwp_corpus=hwp_corpus,
        data_root=data_root,
        counts=DEFAULT_FORMAT_COUNTS,
        seed=args.seed,
    )
    args.out.mkdir(parents=True, exist_ok=True)
    write_inputs_csv(samples, args.out / "inputs.csv")
    server_env = build_server_env(
        data_root=data_root,
        soffice_command=args.soffice_command,
        ocr_model_dir=args.ocr_model_dir,
    )

    if args.command == "load":
        run_load_suite(
            samples=samples,
            out_dir=args.out,
            concurrencies=_parse_concurrencies(args.concurrency),
            profiles=[parse_profile(tok) for tok in args.profiles.split(",") if tok.strip()],
            minutes=args.minutes,
            port=args.port,
            url=args.url,
            server_pid=args.server_pid,
            server_env=server_env,
            timeout_seconds=args.timeout_seconds,
            http_timeout=args.http_timeout,
            settle_seconds=args.settle_seconds,
            docker_image=args.docker_image,
            unique_filenames=args.unique_filenames,
        )
        return 0

    if args.command == "soak":
        run_soak_suite(
            samples=samples,
            out_dir=args.out,
            concurrency=args.concurrency,
            minutes=args.minutes,
            max_active=args.max_active,
            max_waiting=args.max_waiting,
            port=args.port,
            url=args.url,
            server_pid=args.server_pid,
            server_env=server_env,
            timeout_seconds=args.timeout_seconds,
            http_timeout=args.http_timeout,
            settle_seconds=args.settle_seconds,
            docker_image=args.docker_image,
            bucket_minutes=args.bucket_minutes,
            unique_filenames=args.unique_filenames,
        )
        return 0

    if args.command == "hostile":
        _run_hostile(args, samples, hwp_corpus, server_env, args.out, args.out / "hostile")
        return 0

    if args.command == "jobs":
        run_jobs_suite(
            samples=samples,
            out_dir=args.out,
            minutes=args.minutes,
            job_concurrency=args.job_concurrency,
            interactive_concurrency=args.interactive_concurrency,
            max_active=args.max_active,
            max_waiting=args.max_waiting,
            port=args.port,
            url=args.url,
            server_pid=args.server_pid,
            server_env=server_env,
            timeout_seconds=args.timeout_seconds,
            http_timeout=args.http_timeout,
            settle_seconds=args.settle_seconds,
            docker_image=args.docker_image,
            unique_filenames=args.unique_filenames,
        )
        return 0

    if args.command == "all":
        load_res = run_load_suite(
            samples=samples,
            out_dir=args.out / "load",
            concurrencies=_parse_concurrencies(args.concurrency),
            profiles=[parse_profile(tok) for tok in args.profiles.split(",") if tok.strip()],
            minutes=args.minutes,
            port=args.port,
            url=args.url,
            server_pid=args.server_pid,
            server_env=server_env,
            timeout_seconds=args.timeout_seconds,
            http_timeout=args.http_timeout,
            settle_seconds=args.settle_seconds,
            docker_image=args.docker_image,
            unique_filenames=args.unique_filenames,
        )
        soak_res = run_soak_suite(
            samples=samples,
            out_dir=args.out / "soak",
            concurrency=args.soak_concurrency,
            minutes=args.soak_minutes,
            max_active=args.soak_max_active,
            max_waiting=args.soak_max_waiting,
            port=args.port,
            url=args.url,
            server_pid=args.server_pid,
            server_env=server_env,
            timeout_seconds=args.timeout_seconds,
            http_timeout=args.http_timeout,
            settle_seconds=args.settle_seconds,
            docker_image=args.docker_image,
            bucket_minutes=args.bucket_minutes,
            unique_filenames=args.unique_filenames,
        )
        hostile_res = _run_hostile(
            args, samples, hwp_corpus, server_env, args.out / "hostile_run", args.out / "hostile"
        )
        combined: dict[str, Any] = {
            "kind": "all",
            "machine": perf.machine_info(),
            "load": load_res,
            "soak": soak_res,
            "hostile": hostile_res,
        }
        (args.out / "summary.json").write_text(json.dumps(combined, ensure_ascii=False, indent=2), encoding="utf-8")
        md_parts = [
            (args.out / "load" / "summary.md").read_text(encoding="utf-8"),
            (args.out / "soak" / "summary.md").read_text(encoding="utf-8"),
            (args.out / "hostile_run" / "summary.md").read_text(encoding="utf-8"),
        ]
        (args.out / "summary.md").write_text("\n---\n\n".join(md_parts), encoding="utf-8")
        return 0

    raise AssertionError(f"처리하지 않은 하위 명령: {args.command}")


if __name__ == "__main__":
    sys.exit(main())
