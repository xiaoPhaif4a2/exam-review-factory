#!/usr/bin/env python3
"""Merge OCR text into extracted course materials where PDF text is missing."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


MISSING_TEXT_MARKER = "[No embedded text detected on this page.]"
MIN_TEXT_CHARS_FOR_PDF_TEXT = 20


def compact_len(text: str) -> int:
    cleaned = text.replace(MISSING_TEXT_MARKER, "")
    return len(re.sub(r"\s+", "", cleaned))


def parse_page_sections(materials_text: str) -> list[dict[str, Any]]:
    headers = list(re.finditer(r"^## .+ - page (?P<page>\d+)\s*$", materials_text, re.MULTILINE))
    sections: list[dict[str, Any]] = []
    for index, match in enumerate(headers):
        start = match.start()
        content_start = match.end()
        end = headers[index + 1].start() if index + 1 < len(headers) else len(materials_text)
        sections.append(
            {
                "page_number": int(match.group("page")),
                "start": start,
                "content_start": content_start,
                "end": end,
                "header": match.group(0),
                "content": materials_text[content_start:end],
            }
        )
    return sections


def load_ocr_by_page(ocr_json: Path) -> dict[int, dict[str, Any]]:
    payload = json.loads(ocr_json.read_text(encoding="utf-8"))
    by_page: dict[int, dict[str, Any]] = {}
    for item in payload.get("images", []):
        page_number = item.get("page_number")
        if page_number is None:
            continue
        by_page[int(page_number)] = item
    return by_page


def load_manifest_pages(manifest_path: Path) -> dict[int, dict[str, Any]]:
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    pages: dict[int, dict[str, Any]] = {}
    for material in payload.get("materials", []):
        for page in material.get("pages", []):
            page_number = page.get("page_number")
            if page_number is not None:
                pages[int(page_number)] = page
    return pages


def should_insert_ocr(section: dict[str, Any], manifest_page: dict[str, Any] | None) -> bool:
    content = section["content"]
    if MISSING_TEXT_MARKER in content:
        return True
    if manifest_page is not None:
        return int(manifest_page.get("text_char_count", 0)) < MIN_TEXT_CHARS_FOR_PDF_TEXT
    return compact_len(content) < MIN_TEXT_CHARS_FOR_PDF_TEXT


def format_ocr_insert(ocr_item: dict[str, Any]) -> str:
    text = str(ocr_item.get("ocr_text") or "").strip()
    image = ocr_item.get("image", "")
    average = float(ocr_item.get("average_confidence") or 0.0)
    low_count = len(ocr_item.get("low_confidence_rows") or [])
    suspicious_count = len(ocr_item.get("suspicious_rows") or [])
    if not text:
        return "\n\n[OCR attempted but no text was detected on this page.]\n"
    return (
        "\n\n"
        f"[OCR text inserted from `{image}`; average confidence: {average:.2f}; "
        f"low-confidence segments: {low_count}; suspicious segments: {suspicious_count}.]\n\n"
        f"{text}\n"
    )


def confidence_status(
    inserted: bool,
    has_pdf_text: bool,
    ocr_item: dict[str, Any] | None,
) -> str:
    if inserted:
        return "ocr_inserted"
    if has_pdf_text and ocr_item:
        return "pdf_text_kept_ocr_available"
    if has_pdf_text:
        return "pdf_text"
    if ocr_item:
        return "ocr_available_not_inserted"
    return "missing_text_no_ocr"


def write_confidence_report(
    output_path: Path,
    rows: list[dict[str, Any]],
    summary: dict[str, int],
) -> None:
    lines = [
        "# OCR Confidence Report",
        "",
        "## Summary",
        "",
        f"- Pages seen: {summary['pages_seen']}",
        f"- OCR inserted pages: {summary['ocr_inserted_pages']}",
        f"- PDF text kept pages: {summary['pdf_text_pages']}",
        f"- Missing text without OCR pages: {summary['missing_text_no_ocr_pages']}",
        "",
        "## Page Status",
        "",
        "| Page | Status | PDF text chars | OCR average | Low confidence | Suspicious | Image |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        image = row.get("image") or ""
        lines.append(
            "| {page} | {status} | {text_chars} | {average:.2f} | {low} | {suspicious} | `{image}` |".format(
                page=row["page_number"],
                status=row["status"],
                text_chars=row["pdf_text_chars"],
                average=row["ocr_average"],
                low=row["low_confidence_count"],
                suspicious=row["suspicious_count"],
                image=image,
            )
        )
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def merge_materials(materials_path: Path, manifest_path: Path, ocr_json: Path, output_dir: Path) -> None:
    materials_text = materials_path.read_text(encoding="utf-8")
    sections = parse_page_sections(materials_text)
    if not sections:
        raise SystemExit("No page sections found in materials.md; cannot merge OCR by page.")

    manifest_pages = load_manifest_pages(manifest_path)
    ocr_by_page = load_ocr_by_page(ocr_json)

    chunks: list[str] = []
    cursor = 0
    report_rows: list[dict[str, Any]] = []
    summary = {
        "pages_seen": len(sections),
        "ocr_inserted_pages": 0,
        "pdf_text_pages": 0,
        "missing_text_no_ocr_pages": 0,
    }

    for section in sections:
        chunks.append(materials_text[cursor : section["content_start"]])
        manifest_page = manifest_pages.get(section["page_number"])
        ocr_item = ocr_by_page.get(section["page_number"])
        has_pdf_text = not should_insert_ocr(section, manifest_page)
        inserted = False

        if not has_pdf_text and ocr_item and str(ocr_item.get("ocr_text") or "").strip():
            chunks.append(format_ocr_insert(ocr_item))
            inserted = True
            summary["ocr_inserted_pages"] += 1
        else:
            chunks.append(section["content"])
            if has_pdf_text:
                summary["pdf_text_pages"] += 1
            elif not ocr_item:
                summary["missing_text_no_ocr_pages"] += 1

        pdf_text_chars = (
            int(manifest_page.get("text_char_count", 0))
            if manifest_page is not None
            else compact_len(section["content"])
        )
        report_rows.append(
            {
                "page_number": section["page_number"],
                "status": confidence_status(inserted, has_pdf_text, ocr_item),
                "pdf_text_chars": pdf_text_chars,
                "ocr_average": float((ocr_item or {}).get("average_confidence") or 0.0),
                "low_confidence_count": len((ocr_item or {}).get("low_confidence_rows") or []),
                "suspicious_count": len((ocr_item or {}).get("suspicious_rows") or []),
                "image": (ocr_item or manifest_page or {}).get("image", ""),
            }
        )
        cursor = section["end"]

    chunks.append(materials_text[cursor:])
    output_dir.mkdir(parents=True, exist_ok=True)
    enriched_path = output_dir / "materials.enriched.md"
    confidence_path = output_dir / "ocr-confidence.md"
    enriched_path.write_text("".join(chunks), encoding="utf-8")
    write_confidence_report(confidence_path, report_rows, summary)
    print(f"Wrote {enriched_path}")
    print(f"Wrote {confidence_path}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Merge OCR text into missing-text material pages.")
    parser.add_argument("--materials", required=True, help="Path to materials.md.")
    parser.add_argument("--manifest", required=True, help="Path to manifest.json.")
    parser.add_argument("--ocr-json", required=True, help="Path to OCR JSON produced by ocr_images.py.")
    parser.add_argument("--out", required=True, help="Output directory for enriched materials and confidence report.")
    args = parser.parse_args()

    materials_path = Path(args.materials).expanduser().resolve()
    manifest_path = Path(args.manifest).expanduser().resolve()
    ocr_json = Path(args.ocr_json).expanduser().resolve()
    output_dir = Path(args.out).expanduser().resolve()

    for path in [materials_path, manifest_path, ocr_json]:
        if not path.exists():
            print(f"Input does not exist: {path}", file=sys.stderr)
            return 2

    merge_materials(materials_path, manifest_path, ocr_json, output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
