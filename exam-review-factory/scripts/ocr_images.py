#!/usr/bin/env python3
"""Run OCR over images and write resumable reviewable Markdown."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
DEFAULT_WORKER_CANDIDATES = (1, 2, 4)
WORKER_THREAD_ENV = {
    "OMP_NUM_THREADS": "1",
    "OMP_WAIT_POLICY": "PASSIVE",
    "OPENBLAS_NUM_THREADS": "1",
    "MKL_NUM_THREADS": "1",
    "NUMEXPR_NUM_THREADS": "1",
}

EngineFactory = Callable[[], Callable[[str], Any]]


@dataclass(frozen=True)
class ImageJob:
    index: int
    image: Path
    size: int
    mtime_ns: int


@dataclass
class OcrLine:
    text: str
    confidence: float
    flags: list[str] = field(default_factory=list)


@dataclass
class PageResult:
    index: int
    image: str
    image_name: str
    size: int
    mtime_ns: int
    status: str
    rows: list[OcrLine] = field(default_factory=list)
    error: str | None = None
    elapsed_seconds: float = 0.0
    completed_at: str = ""


@dataclass
class BenchmarkOutcome:
    worker_count: int
    elapsed_seconds: float
    completed_count: int
    failed_count: int


_WORKER_ENGINE: Callable[[str], Any] | None = None


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_ocr_engine():
    try:
        from rapidocr_onnxruntime import RapidOCR

        return RapidOCR()
    except ImportError:
        try:
            from rapidocr import RapidOCR

            return RapidOCR()
        except ImportError as exc:
            raise SystemExit(
                "Missing RapidOCR. Install dependencies with: "
                "python -m pip install -r requirements.txt"
            ) from exc


def configure_worker_environment() -> None:
    for name, value in WORKER_THREAD_ENV.items():
        os.environ.setdefault(name, value)


def get_worker_engine():
    global _WORKER_ENGINE
    if _WORKER_ENGINE is None:
        configure_worker_environment()
        _WORKER_ENGINE = load_ocr_engine()
    return _WORKER_ENGINE


def iter_images(image_dir: Path) -> list[Path]:
    if image_dir.is_file() and image_dir.suffix.lower() in IMAGE_EXTENSIONS:
        return [image_dir]
    return sorted(
        path for path in image_dir.rglob("*") if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
    )


def build_jobs(images: Iterable[Path]) -> list[ImageJob]:
    jobs = []
    for index, image in enumerate(images, start=1):
        stat = image.stat()
        jobs.append(ImageJob(index=index, image=image, size=stat.st_size, mtime_ns=stat.st_mtime_ns))
    return jobs


def select_jobs(jobs: list[ImageJob], start_index: int | None, end_index: int | None, limit: int | None) -> list[ImageJob]:
    selected = jobs
    if start_index is not None:
        selected = [job for job in selected if job.index >= start_index]
    if end_index is not None:
        selected = [job for job in selected if job.index <= end_index]
    if limit is not None:
        selected = selected[:limit]
    return selected


def normalize_result(raw):
    if raw is None:
        return []
    if isinstance(raw, tuple) and raw:
        raw = raw[0]
    if not raw:
        return []

    rows = []
    for item in raw:
        if isinstance(item, dict):
            text = str(item.get("text") or item.get("rec_text") or "").strip()
            score = item.get("score") or item.get("confidence") or item.get("rec_score") or 0
        elif isinstance(item, (list, tuple)) and len(item) >= 3:
            text = str(item[1]).strip()
            score = item[2]
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            text = str(item[0]).strip()
            score = item[1]
        else:
            continue
        try:
            confidence = float(score)
        except (TypeError, ValueError):
            confidence = 0.0
        if text:
            rows.append((text, confidence))
    return rows


def is_suspicious_text(text: str) -> bool:
    compact = re.sub(r"\s+", "", text)
    if not compact:
        return True
    replacement_markers = compact.count("?") + compact.count("\ufffd")
    if replacement_markers and replacement_markers / max(len(compact), 1) >= 0.25:
        return True
    if re.search(r"(锛|紵|鈥|涓|绋|褰|鏂|瀛|iiiiii)", compact):
        return True
    if len(compact) >= 8:
        most_common = max(compact.count(char) for char in set(compact))
        if most_common / len(compact) >= 0.75:
            return True
    return False


def flag_rows(rows: list[tuple[str, float]], min_confidence: float) -> list[OcrLine]:
    flagged = []
    for text, confidence in rows:
        flags = []
        if confidence < min_confidence:
            flags.append("LOW_CONFIDENCE")
        if is_suspicious_text(text):
            flags.append("SUSPICIOUS_TEXT")
        flagged.append(OcrLine(text=text, confidence=confidence, flags=flags))
    return flagged


def safe_stem(path: Path) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", path.stem).strip("_")
    return name or "image"


def cache_paths(cache_dir: Path, job: ImageJob) -> tuple[Path, Path]:
    stem = f"{job.index:06d}-{safe_stem(job.image)}"
    return cache_dir / f"{stem}.json", cache_dir / f"{stem}.md"


def page_result_to_dict(result: PageResult) -> dict[str, Any]:
    payload = asdict(result)
    payload["rows"] = [asdict(row) for row in result.rows]
    return payload


def page_result_from_dict(payload: dict[str, Any]) -> PageResult:
    rows = [OcrLine(text=str(row["text"]), confidence=float(row["confidence"]), flags=list(row.get("flags", []))) for row in payload.get("rows", [])]
    return PageResult(
        index=int(payload["index"]),
        image=str(payload["image"]),
        image_name=str(payload.get("image_name") or Path(str(payload["image"])).name),
        size=int(payload.get("size", 0)),
        mtime_ns=int(payload.get("mtime_ns", 0)),
        status=str(payload["status"]),
        rows=rows,
        error=payload.get("error"),
        elapsed_seconds=float(payload.get("elapsed_seconds", 0)),
        completed_at=str(payload.get("completed_at") or ""),
    )


def load_cached_result(cache_dir: Path, job: ImageJob) -> PageResult | None:
    json_path, _ = cache_paths(cache_dir, job)
    if not json_path.exists():
        return None
    try:
        result = page_result_from_dict(json.loads(json_path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        return None
    if Path(result.image) != job.image or result.size != job.size or result.mtime_ns != job.mtime_ns:
        return None
    return result


def render_page_markdown(result: PageResult) -> str:
    lines = [
        f"## {result.image_name}",
        "",
        f"- Image: `{result.image}`",
        f"- Source index: {result.index}",
        f"- Status: {result.status}",
        f"- Elapsed seconds: {result.elapsed_seconds:.2f}",
        "",
    ]
    if result.status == "failed":
        lines.extend(["- OCR error:", f"  - {result.error}", ""])
        return "\n".join(lines).rstrip() + "\n"

    if not result.rows:
        lines.extend(["- OCR text: [No text detected.]", "- Needs Codex visual inspection: yes", ""])
        return "\n".join(lines).rstrip() + "\n"

    lines.extend(["### OCR Text", ""])
    for row in result.rows:
        marker = f" {' '.join(row.flags)}" if row.flags else ""
        lines.append(f"- [{row.confidence:.2f}{marker}] {row.text}")
    lines.extend(["", "### Codex Visual Notes", "", "- ", ""])
    return "\n".join(lines).rstrip() + "\n"


def write_page_cache(cache_dir: Path, result: PageResult) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    json_path, markdown_path = cache_paths(
        cache_dir,
        ImageJob(index=result.index, image=Path(result.image), size=result.size, mtime_ns=result.mtime_ns),
    )
    json_path.write_text(json.dumps(page_result_to_dict(result), ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(render_page_markdown(result), encoding="utf-8")


def summarize_results(results: list[PageResult]) -> dict[str, int | float]:
    completed = sum(1 for result in results if result.status == "completed")
    no_text = sum(1 for result in results if result.status == "no_text")
    failed = sum(1 for result in results if result.status == "failed")
    flagged_segments = sum(1 for result in results for row in result.rows if row.flags)
    elapsed = [result.elapsed_seconds for result in results if result.elapsed_seconds > 0]
    average_elapsed = sum(elapsed) / len(elapsed) if elapsed else 0.0
    return {
        "completed_pages": completed,
        "no_text_pages": no_text,
        "failed_pages": failed,
        "flagged_segments": flagged_segments,
        "average_elapsed_seconds": average_elapsed,
    }


def write_combined_markdown(output_path: Path, all_jobs: list[ImageJob], results_by_index: dict[int, PageResult]) -> None:
    ordered_results = [results_by_index[job.index] for job in all_jobs if job.index in results_by_index]
    summary = summarize_results(ordered_results)
    lines = ["# OCR And Image Notes", ""]
    for result in ordered_results:
        lines.append(render_page_markdown(result).rstrip())
        lines.append("")

    lines.extend(
        [
            "## Batch Summary",
            "",
            f"- Images selected: {len(all_jobs)}",
            f"- Pages processed or cached: {len(ordered_results)}",
            f"- Completed pages: {summary['completed_pages']}",
            f"- No-text pages: {summary['no_text_pages']}",
            f"- Failed pages: {summary['failed_pages']}",
            f"- Low-confidence or suspicious segments: {summary['flagged_segments']}",
            f"- Average page OCR seconds: {summary['average_elapsed_seconds']:.2f}",
            "- Rule: low-confidence OCR should be verified before it is used in an answer key.",
            "",
        ]
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines), encoding="utf-8")


def write_manifest(
    manifest_path: Path,
    *,
    image_dir: Path,
    output_path: Path,
    cache_dir: Path,
    all_image_count: int,
    selected_jobs: list[ImageJob],
    results_by_index: dict[int, PageResult],
    skipped_count: int,
    workers_requested: str,
    workers_selected: int,
    benchmark: list[BenchmarkOutcome],
    started_at: str,
) -> None:
    ordered_results = [results_by_index[job.index] for job in selected_jobs if job.index in results_by_index]
    summary = summarize_results(ordered_results)
    payload = {
        "image_dir": str(image_dir),
        "output": str(output_path),
        "cache_dir": str(cache_dir),
        "started_at": started_at,
        "updated_at": utc_now(),
        "all_image_count": all_image_count,
        "selected_image_count": len(selected_jobs),
        "processed_or_cached_count": len(ordered_results),
        "pending_count": len(selected_jobs) - len(ordered_results),
        "skipped_cached_count": skipped_count,
        "workers_requested": workers_requested,
        "workers_selected": workers_selected,
        "summary": summary,
        "benchmark": [asdict(outcome) for outcome in benchmark],
        "pages": [page_result_to_dict(result) for result in ordered_results],
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def ocr_job(job: ImageJob, min_confidence: float, engine_factory: EngineFactory | None = None) -> PageResult:
    started = time.monotonic()
    try:
        engine = engine_factory() if engine_factory else get_worker_engine()
        rows = flag_rows(normalize_result(engine(str(job.image))), min_confidence)
        status = "completed" if rows else "no_text"
        return PageResult(
            index=job.index,
            image=str(job.image),
            image_name=job.image.name,
            size=job.size,
            mtime_ns=job.mtime_ns,
            status=status,
            rows=rows,
            elapsed_seconds=time.monotonic() - started,
            completed_at=utc_now(),
        )
    except Exception as exc:  # noqa: BLE001 - keep batch OCR moving across bad images.
        return PageResult(
            index=job.index,
            image=str(job.image),
            image_name=job.image.name,
            size=job.size,
            mtime_ns=job.mtime_ns,
            status="failed",
            error=str(exc),
            elapsed_seconds=time.monotonic() - started,
            completed_at=utc_now(),
        )


def run_jobs(
    jobs: list[ImageJob],
    *,
    workers: int,
    min_confidence: float,
    engine_factory: EngineFactory | None = None,
) -> list[PageResult]:
    if not jobs:
        return []

    workers = max(1, min(workers, len(jobs)))
    if workers == 1:
        return [ocr_job(job, min_confidence, engine_factory) for job in jobs]

    executor_type = ThreadPoolExecutor if engine_factory else ProcessPoolExecutor
    with executor_type(max_workers=workers) as executor:
        futures = [executor.submit(ocr_job, job, min_confidence, engine_factory) for job in jobs]
        return [future.result() for future in as_completed(futures)]


def parse_workers(value: str, max_jobs: int) -> int | str:
    if value == "auto":
        return value
    try:
        workers = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("--workers must be 'auto' or a positive integer") from exc
    if workers < 1:
        raise argparse.ArgumentTypeError("--workers must be 'auto' or a positive integer")
    return min(workers, max(1, max_jobs))


def worker_candidates(max_jobs: int) -> list[int]:
    cpu_count = os.cpu_count() or 1
    candidates = {worker for worker in DEFAULT_WORKER_CANDIDATES if worker <= max_jobs and worker <= cpu_count}
    candidates.add(1)
    return sorted(candidates)


def choose_benchmark_winner(outcomes: list[BenchmarkOutcome]) -> int:
    successful = [
        outcome for outcome in outcomes if outcome.completed_count > 0 and outcome.failed_count == 0
    ]
    if not successful:
        return 1
    return min(successful, key=lambda outcome: outcome.elapsed_seconds).worker_count


def benchmark_workers(
    sample_jobs: list[ImageJob],
    *,
    min_confidence: float,
    engine_factory: EngineFactory | None,
) -> tuple[int, list[BenchmarkOutcome], list[PageResult]]:
    outcomes: list[BenchmarkOutcome] = []
    sample_results_by_worker: dict[int, list[PageResult]] = {}
    for worker_count in worker_candidates(len(sample_jobs)):
        started = time.monotonic()
        results = run_jobs(sample_jobs, workers=worker_count, min_confidence=min_confidence, engine_factory=engine_factory)
        elapsed = time.monotonic() - started
        failed = sum(1 for result in results if result.status == "failed")
        completed = sum(1 for result in results if result.status in {"completed", "no_text"})
        outcome = BenchmarkOutcome(
            worker_count=worker_count,
            elapsed_seconds=elapsed,
            completed_count=completed,
            failed_count=failed,
        )
        outcomes.append(outcome)
        sample_results_by_worker[worker_count] = results
        print(
            f"[benchmark] workers={worker_count} pages={len(sample_jobs)} "
            f"completed={completed} failed={failed} elapsed={elapsed:.2f}s",
            flush=True,
        )

    winner = choose_benchmark_winner(outcomes)
    return winner, outcomes, sample_results_by_worker.get(winner, [])


def default_cache_dir(output_path: Path) -> Path:
    return output_path.parent / "ocr-cache" / output_path.stem


def print_progress(result: PageResult, processed_count: int, total_count: int, cached: bool = False) -> None:
    cache_marker = " cached" if cached else ""
    flagged_count = sum(1 for row in result.rows if row.flags)
    print(
        f"[{processed_count}/{total_count}]{cache_marker} {result.image_name} "
        f"status={result.status} rows={len(result.rows)} flagged={flagged_count} "
        f"elapsed={result.elapsed_seconds:.2f}s",
        flush=True,
    )


def run_ocr_pipeline(
    *,
    image_dir: Path,
    output_path: Path,
    cache_dir: Path | None = None,
    min_confidence: float = 0.70,
    start_index: int | None = None,
    end_index: int | None = None,
    limit: int | None = None,
    resume: bool = True,
    workers: str = "auto",
    benchmark_pages: int = 3,
    engine_factory: EngineFactory | None = None,
) -> dict[str, Any]:
    image_dir = image_dir.expanduser().resolve()
    output_path = output_path.expanduser().resolve()
    cache_dir = (cache_dir or default_cache_dir(output_path)).expanduser().resolve()
    manifest_path = cache_dir / "manifest.json"
    started_at = utc_now()

    if not image_dir.exists():
        raise FileNotFoundError(f"Image path does not exist: {image_dir}")

    all_images = iter_images(image_dir)
    if not all_images:
        raise ValueError(f"No images found under: {image_dir}")

    all_jobs = build_jobs(all_images)
    selected_jobs = select_jobs(all_jobs, start_index, end_index, limit)
    if not selected_jobs:
        raise ValueError("No images selected after applying range filters.")

    cache_dir.mkdir(parents=True, exist_ok=True)
    results_by_index: dict[int, PageResult] = {}
    skipped_count = 0
    pending_jobs: list[ImageJob] = []
    for job in selected_jobs:
        cached_result = load_cached_result(cache_dir, job) if resume else None
        if cached_result:
            results_by_index[job.index] = cached_result
            skipped_count += 1
            print_progress(cached_result, len(results_by_index), len(selected_jobs), cached=True)
        else:
            pending_jobs.append(job)

    parsed_workers = parse_workers(workers, len(selected_jobs))
    selected_worker_count = 1
    benchmark: list[BenchmarkOutcome] = []

    if parsed_workers == "auto" and len(pending_jobs) > 1:
        sample_count = max(1, min(benchmark_pages, len(pending_jobs)))
        sample_jobs = pending_jobs[:sample_count]
        selected_worker_count, benchmark, sample_results = benchmark_workers(
            sample_jobs,
            min_confidence=min_confidence,
            engine_factory=engine_factory,
        )
        sample_indices = {result.index for result in sample_results if result.status != "failed"}
        if sample_indices:
            for result in sample_results:
                if result.status == "failed":
                    continue
                write_page_cache(cache_dir, result)
                results_by_index[result.index] = result
                print_progress(result, len(results_by_index), len(selected_jobs))
            pending_jobs = [job for job in pending_jobs if job.index not in sample_indices]
            write_combined_markdown(output_path, selected_jobs, results_by_index)
            write_manifest(
                manifest_path,
                image_dir=image_dir,
                output_path=output_path,
                cache_dir=cache_dir,
                all_image_count=len(all_jobs),
                selected_jobs=selected_jobs,
                results_by_index=results_by_index,
                skipped_count=skipped_count,
                workers_requested=workers,
                workers_selected=selected_worker_count,
                benchmark=benchmark,
                started_at=started_at,
            )
    elif parsed_workers == "auto":
        selected_worker_count = 1
    else:
        selected_worker_count = int(parsed_workers)

    for result in run_jobs(
        pending_jobs,
        workers=selected_worker_count,
        min_confidence=min_confidence,
        engine_factory=engine_factory,
    ):
        write_page_cache(cache_dir, result)
        results_by_index[result.index] = result
        print_progress(result, len(results_by_index), len(selected_jobs))
        write_combined_markdown(output_path, selected_jobs, results_by_index)
        write_manifest(
            manifest_path,
            image_dir=image_dir,
            output_path=output_path,
            cache_dir=cache_dir,
            all_image_count=len(all_jobs),
            selected_jobs=selected_jobs,
            results_by_index=results_by_index,
            skipped_count=skipped_count,
            workers_requested=workers,
            workers_selected=selected_worker_count,
            benchmark=benchmark,
            started_at=started_at,
        )

    write_combined_markdown(output_path, selected_jobs, results_by_index)
    write_manifest(
        manifest_path,
        image_dir=image_dir,
        output_path=output_path,
        cache_dir=cache_dir,
        all_image_count=len(all_jobs),
        selected_jobs=selected_jobs,
        results_by_index=results_by_index,
        skipped_count=skipped_count,
        workers_requested=workers,
        workers_selected=selected_worker_count,
        benchmark=benchmark,
        started_at=started_at,
    )
    print(f"Wrote {output_path}")
    print(f"Wrote {manifest_path}")
    return {
        "output": str(output_path),
        "cache_dir": str(cache_dir),
        "manifest": str(manifest_path),
        "selected_count": len(selected_jobs),
        "processed_or_cached_count": len(results_by_index),
        "workers_selected": selected_worker_count,
    }


def positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("value must be a positive integer") from exc
    if parsed < 1:
        raise argparse.ArgumentTypeError("value must be a positive integer")
    return parsed


def main() -> int:
    parser = argparse.ArgumentParser(description="OCR images and write Markdown notes.")
    parser.add_argument("--image-dir", required=True, help="Image file or image directory.")
    parser.add_argument("--out", required=True, help="Markdown output path.")
    parser.add_argument("--cache-dir", help="Directory for per-page OCR cache. Defaults beside --out.")
    parser.add_argument("--start-index", type=positive_int, help="1-based first image index to process after sorting.")
    parser.add_argument("--end-index", type=positive_int, help="1-based last image index to process after sorting.")
    parser.add_argument("--limit", type=positive_int, help="Maximum number of selected images to process.")
    parser.add_argument("--no-resume", action="store_true", help="Ignore existing per-page cache and rerun OCR.")
    parser.add_argument("--workers", default="auto", help="Worker count: 'auto' or a positive integer. Defaults to auto.")
    parser.add_argument("--benchmark-pages", type=positive_int, default=3, help="Pages to sample when --workers auto.")
    parser.add_argument("--min-confidence", type=float, default=0.70, help="Low-confidence threshold.")
    args = parser.parse_args()

    if args.start_index and args.end_index and args.start_index > args.end_index:
        print("--start-index must be less than or equal to --end-index", file=sys.stderr)
        return 2

    try:
        run_ocr_pipeline(
            image_dir=Path(args.image_dir),
            output_path=Path(args.out),
            cache_dir=Path(args.cache_dir) if args.cache_dir else None,
            min_confidence=args.min_confidence,
            start_index=args.start_index,
            end_index=args.end_index,
            limit=args.limit,
            resume=not args.no_resume,
            workers=args.workers,
            benchmark_pages=args.benchmark_pages,
        )
    except (FileNotFoundError, ValueError, argparse.ArgumentTypeError) as exc:
        print(exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
