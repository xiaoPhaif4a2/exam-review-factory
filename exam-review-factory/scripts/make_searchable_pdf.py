#!/usr/bin/env python3
"""Create a cached searchable PDF with OCRmyPDF."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from searchable_pdf_tools import build_payload, default_tessdata_dir, default_venv_dir, runtime_environment


DEFAULT_LANGUAGE = "chi_sim+eng"


def safe_stem(path: Path) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", path.stem).strip("_")
    return name or "material"


def safe_cache_part(value: str) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("_")
    return name or "range"


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tail(text: str, limit: int = 4000) -> str:
    return text[-limit:] if len(text) > limit else text


def write_report(report_path: Path, payload: dict[str, Any]) -> None:
    report_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def build_command(
    ocrmypdf_path: str,
    input_pdf: Path,
    output_pdf: Path,
    sidecar_path: Path,
    language: str,
    output_type: str,
    pages: str | None,
    jobs: int | None,
    deskew: bool,
    rotate_pages: bool,
    skip_text: bool,
) -> list[str]:
    command = [ocrmypdf_path, "--language", language, "--output-type", output_type, "--sidecar", str(sidecar_path)]
    if skip_text:
        command.append("--skip-text")
    if deskew:
        command.append("--deskew")
    if rotate_pages:
        command.append("--rotate-pages")
    if pages:
        command.extend(["--pages", pages])
    if jobs is not None:
        command.extend(["--jobs", str(jobs)])
    command.extend([str(input_pdf), str(output_pdf)])
    return command


def main() -> int:
    parser = argparse.ArgumentParser(description="Create or reuse a searchable PDF cache with OCRmyPDF.")
    parser.add_argument("--input", required=True, help="Source PDF.")
    parser.add_argument("--out", required=True, help="Searchable PDF cache directory.")
    parser.add_argument("--language", default=DEFAULT_LANGUAGE, help="OCR language, e.g. chi_sim+eng.")
    parser.add_argument("--pages", help="Optional OCRmyPDF page range, e.g. 1-20,35-40.")
    parser.add_argument("--jobs", type=int, help="Optional OCRmyPDF worker count. Omit to let OCRmyPDF choose.")
    parser.add_argument("--output-type", default="pdf", choices=["pdf", "pdfa", "pdfa-1", "pdfa-2", "pdfa-3"])
    parser.add_argument("--force", action="store_true", help="Regenerate even when cache exists.")
    parser.add_argument("--no-deskew", action="store_true", help="Disable OCRmyPDF --deskew.")
    parser.add_argument("--no-rotate-pages", action="store_true", help="Disable OCRmyPDF --rotate-pages.")
    parser.add_argument("--no-skip-text", action="store_true", help="Disable OCRmyPDF --skip-text.")
    parser.add_argument("--ocrmypdf-path", help="Explicit OCRmyPDF executable path.")
    parser.add_argument("--venv-dir", default=str(default_venv_dir()), help="OCRmyPDF virtual environment directory.")
    parser.add_argument("--tessdata-dir", default=str(default_tessdata_dir()), help="User tessdata cache directory.")
    args = parser.parse_args()

    input_pdf = Path(args.input).expanduser().resolve()
    output_dir = Path(args.out).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    venv_dir = Path(args.venv_dir).expanduser().resolve()
    tessdata_dir = Path(args.tessdata_dir).expanduser().resolve()

    if not input_pdf.exists():
        print(f"Input does not exist: {input_pdf}", file=sys.stderr)
        return 2
    if input_pdf.suffix.lower() != ".pdf":
        print(f"Input must be a PDF: {input_pdf}", file=sys.stderr)
        return 2

    source_hash = file_sha256(input_pdf)
    cache_key = source_hash[:8]
    base_name = f"{safe_stem(input_pdf)}-{cache_key}"
    if args.pages:
        base_name = f"{base_name}-pages_{safe_cache_part(args.pages)}"
    output_pdf = output_dir / f"{base_name}.searchable.pdf"
    sidecar_path = output_dir / f"{base_name}.sidecar.txt"
    report_path = output_dir / f"{base_name}.searchable-report.json"

    common_report: dict[str, Any] = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source": str(input_pdf),
        "source_sha256": source_hash,
        "cache_key": cache_key,
        "output_pdf": str(output_pdf),
        "sidecar": str(sidecar_path),
        "report": str(report_path),
        "language": args.language,
        "pages": args.pages,
        "output_type": args.output_type,
        "deskew": not args.no_deskew,
        "rotate_pages": not args.no_rotate_pages,
        "skip_text": not args.no_skip_text,
        "jobs": args.jobs if args.jobs is not None else "auto",
    }

    dependency_payload = build_payload(venv_dir=venv_dir, tessdata_dir=tessdata_dir)
    common_report["dependencies"] = dependency_payload

    if output_pdf.exists() and sidecar_path.exists() and not args.force:
        payload = {
            **common_report,
            "status": "cache_hit",
            "cache_hit": True,
            "returncode": 0,
            "command": None,
            "elapsed_seconds": 0.0,
        }
        write_report(report_path, payload)
        print(f"Reused {output_pdf}")
        print(f"Wrote {report_path}")
        return 0

    ocrmypdf_path = args.ocrmypdf_path
    if ocrmypdf_path:
        explicit_path = Path(ocrmypdf_path).expanduser().resolve()
        if not explicit_path.exists():
            payload = {
                **common_report,
                "status": "tool_missing",
                "cache_hit": False,
                "returncode": None,
                "command": None,
                "elapsed_seconds": 0.0,
                "error": f"Explicit OCRmyPDF path does not exist: {explicit_path}",
            }
            write_report(report_path, payload)
            print(payload["error"], file=sys.stderr)
            print(f"Wrote {report_path}")
            return 3
        ocrmypdf_path = str(explicit_path)
    else:
        ocrmypdf_path = dependency_payload["tools"]["ocrmypdf"].get("path")

    if not ocrmypdf_path:
        payload = {
            **common_report,
            "status": "tool_missing",
            "cache_hit": False,
            "returncode": None,
            "command": None,
            "elapsed_seconds": 0.0,
            "error": (
                "ocrmypdf was not found on PATH or in the default OCRmyPDF venv. "
                "Run check_searchable_pdf_tools.py --offer-install for diagnostics and installation help."
            ),
        }
        write_report(report_path, payload)
        print(payload["error"], file=sys.stderr)
        print(f"Wrote {report_path}")
        return 3

    if args.force:
        for path in [output_pdf, sidecar_path]:
            if path.exists():
                path.unlink()

    command = build_command(
        ocrmypdf_path=ocrmypdf_path,
        input_pdf=input_pdf,
        output_pdf=output_pdf,
        sidecar_path=sidecar_path,
        language=args.language,
        output_type=args.output_type,
        pages=args.pages,
        jobs=args.jobs,
        deskew=not args.no_deskew,
        rotate_pages=not args.no_rotate_pages,
        skip_text=not args.no_skip_text,
    )

    started = time.perf_counter()
    completed = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=runtime_environment(dependency_payload),
        check=False,
    )
    elapsed = round(time.perf_counter() - started, 3)
    status = "created" if completed.returncode == 0 and output_pdf.exists() else "failed"
    payload = {
        **common_report,
        "status": status,
        "cache_hit": False,
        "returncode": completed.returncode,
        "command": command,
        "elapsed_seconds": elapsed,
        "stdout_tail": tail(completed.stdout),
        "stderr_tail": tail(completed.stderr),
    }
    write_report(report_path, payload)

    if status == "created":
        print(f"Wrote {output_pdf}")
        print(f"Wrote {sidecar_path}")
        print(f"Wrote {report_path}")
        return 0
    print(f"OCRmyPDF failed with exit code {completed.returncode}", file=sys.stderr)
    print(f"Wrote {report_path}")
    return completed.returncode or 1


if __name__ == "__main__":
    raise SystemExit(main())
