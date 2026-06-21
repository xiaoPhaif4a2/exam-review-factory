#!/usr/bin/env python3
"""Inspect PDF text-layer coverage without rendering page images."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable


SCANNED_TEXT_CHAR_THRESHOLD = 20
SCAN_RATIO_FOR_OCR = 0.20


@dataclass
class PageInspection:
    page_number: int
    text_char_count: int
    has_embedded_text: bool
    suspected_scan: bool


@dataclass
class PdfInspection:
    source: str
    source_name: str
    kind: str = "pdf"
    page_count: int = 0
    text_layer_pages: int = 0
    suspected_scan_pages: int = 0
    text_layer_coverage: float = 0.0
    suspected_scan_ratio: float = 0.0
    searchable_pdf_recommended: bool = False
    pages: list[PageInspection] = field(default_factory=list)
    error: str | None = None


def require_import(module_name: str, package_hint: str):
    try:
        return __import__(module_name)
    except ImportError as exc:
        raise SystemExit(
            f"Missing dependency '{package_hint}'. Install dependencies with: "
            "python -m pip install -r requirements.txt"
        ) from exc


def iter_pdfs(input_path: Path) -> Iterable[Path]:
    if input_path.is_file():
        if input_path.suffix.lower() == ".pdf":
            yield input_path
        return
    for path in sorted(input_path.rglob("*.pdf")):
        if path.is_file():
            yield path


def compact_len(text: str) -> int:
    return len(re.sub(r"\s+", "", text))


def inspect_pdf(path: Path) -> PdfInspection:
    fitz = require_import("fitz", "PyMuPDF")
    item = PdfInspection(source=str(path.resolve()), source_name=path.name)
    doc = fitz.open(path)
    try:
        for page_index, page in enumerate(doc, start=1):
            text_char_count = compact_len(page.get_text("text"))
            item.pages.append(
                PageInspection(
                    page_number=page_index,
                    text_char_count=text_char_count,
                    has_embedded_text=text_char_count > 0,
                    suspected_scan=text_char_count < SCANNED_TEXT_CHAR_THRESHOLD,
                )
            )
    finally:
        doc.close()

    item.page_count = len(item.pages)
    item.text_layer_pages = sum(1 for page in item.pages if page.has_embedded_text)
    item.suspected_scan_pages = sum(1 for page in item.pages if page.suspected_scan)
    item.text_layer_coverage = round(item.text_layer_pages / item.page_count, 4) if item.page_count else 0.0
    item.suspected_scan_ratio = round(item.suspected_scan_pages / item.page_count, 4) if item.page_count else 0.0
    item.searchable_pdf_recommended = bool(
        item.page_count and item.suspected_scan_pages / item.page_count >= SCAN_RATIO_FOR_OCR
    )
    return item


def build_payload(input_path: Path) -> dict:
    pdfs = list(iter_pdfs(input_path))
    inspections: list[PdfInspection] = []
    for pdf in pdfs:
        try:
            inspections.append(inspect_pdf(pdf))
        except Exception as exc:  # noqa: BLE001 - report per-PDF failures and continue.
            inspections.append(
                PdfInspection(
                    source=str(pdf.resolve()),
                    source_name=pdf.name,
                    error=str(exc),
                    searchable_pdf_recommended=False,
                )
            )

    recommended = sum(1 for item in inspections if item.searchable_pdf_recommended)
    return {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "input": str(input_path.resolve()),
        "summary": {
            "pdfs_seen": len(inspections),
            "searchable_pdf_recommended": recommended,
            "errors": sum(1 for item in inspections if item.error),
        },
        "pdfs": [
            {
                **{
                    key: value
                    for key, value in asdict(item).items()
                    if key != "pages"
                },
                "pages": [asdict(page) for page in item.pages],
            }
            for item in inspections
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect PDF embedded text-layer coverage.")
    parser.add_argument("--input", required=True, help="PDF file or directory containing PDFs.")
    parser.add_argument("--out", required=True, help="Diagnostics JSON output path.")
    args = parser.parse_args()

    input_path = Path(args.input).expanduser().resolve()
    output_path = Path(args.out).expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if not input_path.exists():
        print(f"Input does not exist: {input_path}", file=sys.stderr)
        return 2

    payload = build_payload(input_path)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {output_path}")
    if payload["summary"]["pdfs_seen"] == 0:
        print(f"No PDFs found under: {input_path}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
