#!/usr/bin/env python3
"""Extract text and images from course materials for exam review."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
SUPPORTED_EXTENSIONS = IMAGE_EXTENSIONS | {".pdf", ".docx", ".pptx", ".txt", ".md"}


@dataclass
class ExtractedItem:
    source: str
    kind: str
    text: str = ""
    images: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def safe_stem(path: Path) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", path.stem).strip("_")
    return name or "material"


def require_import(module_name: str, package_hint: str):
    try:
        return __import__(module_name)
    except ImportError as exc:
        raise SystemExit(
            f"Missing dependency '{package_hint}'. Install dependencies with: "
            "python -m pip install -r requirements.txt"
        ) from exc


def iter_inputs(input_path: Path) -> Iterable[Path]:
    if input_path.is_file():
        if input_path.suffix.lower() in SUPPORTED_EXTENSIONS:
            yield input_path
        return

    for path in sorted(input_path.rglob("*")):
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS:
            yield path


def copy_image(path: Path, images_dir: Path, prefix: str) -> str:
    suffix = path.suffix.lower() or ".png"
    destination = images_dir / f"{prefix}{suffix}"
    counter = 2
    while destination.exists():
        destination = images_dir / f"{prefix}-{counter}{suffix}"
        counter += 1
    shutil.copy2(path, destination)
    return destination.as_posix()


def extract_plain_text(path: Path) -> ExtractedItem:
    text = path.read_text(encoding="utf-8", errors="replace")
    return ExtractedItem(source=str(path), kind=path.suffix.lower().lstrip("."), text=text)


def extract_pdf(path: Path, images_dir: Path) -> ExtractedItem:
    fitz = require_import("fitz", "PyMuPDF")
    item = ExtractedItem(source=str(path), kind="pdf")
    doc = fitz.open(path)
    try:
        for page_index, page in enumerate(doc, start=1):
            item.text += f"\n\n## {path.name} - page {page_index}\n\n"
            page_text = page.get_text("text").strip()
            item.text += page_text if page_text else "[No embedded text detected on this page.]"

            pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
            image_path = images_dir / f"{safe_stem(path)}-page-{page_index:03d}.png"
            pix.save(image_path)
            item.images.append(image_path.as_posix())
    finally:
        doc.close()
    return item


def extract_docx(path: Path, images_dir: Path) -> ExtractedItem:
    docx = require_import("docx", "python-docx")
    doc = docx.Document(path)
    item = ExtractedItem(source=str(path), kind="docx")

    paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    item.text += "\n\n".join(paragraphs)

    for table_index, table in enumerate(doc.tables, start=1):
        item.text += f"\n\n### Table {table_index}\n\n"
        for row in table.rows:
            cells = [cell.text.replace("\n", " ").strip() for cell in row.cells]
            item.text += "| " + " | ".join(cells) + " |\n"

    with zipfile.ZipFile(path) as archive:
        media_names = [name for name in archive.namelist() if name.startswith("word/media/")]
        for index, media_name in enumerate(media_names, start=1):
            suffix = Path(media_name).suffix.lower() or ".bin"
            image_path = images_dir / f"{safe_stem(path)}-image-{index:03d}{suffix}"
            image_path.write_bytes(archive.read(media_name))
            item.images.append(image_path.as_posix())

    return item


def shape_text(shape) -> str:
    chunks: list[str] = []
    if hasattr(shape, "text") and shape.text and shape.text.strip():
        chunks.append(shape.text.strip())
    if getattr(shape, "has_table", False):
        table = shape.table
        for row in table.rows:
            cells = [cell.text.replace("\n", " ").strip() for cell in row.cells]
            chunks.append("| " + " | ".join(cells) + " |")
    return "\n".join(chunks)


def extract_pptx(path: Path, images_dir: Path) -> ExtractedItem:
    pptx = require_import("pptx", "python-pptx")
    Presentation = pptx.Presentation
    presentation = Presentation(path)
    item = ExtractedItem(source=str(path), kind="pptx")

    for slide_index, slide in enumerate(presentation.slides, start=1):
        item.text += f"\n\n## {path.name} - slide {slide_index}\n\n"
        for shape_index, shape in enumerate(slide.shapes, start=1):
            text = shape_text(shape)
            if text:
                item.text += text + "\n\n"
            if getattr(shape, "shape_type", None) == 13 and hasattr(shape, "image"):
                image = shape.image
                suffix = f".{image.ext}" if image.ext else ".bin"
                image_path = images_dir / (
                    f"{safe_stem(path)}-slide-{slide_index:03d}-image-{shape_index:03d}{suffix}"
                )
                image_path.write_bytes(image.blob)
                item.images.append(image_path.as_posix())

    item.warnings.append(
        "PPTX extraction reads text boxes, tables, and embedded images. "
        "For full slide layout, export the deck to PDF or slide images."
    )
    return item


def extract_image(path: Path, images_dir: Path) -> ExtractedItem:
    copied = copy_image(path, images_dir, safe_stem(path))
    return ExtractedItem(
        source=str(path),
        kind="image",
        text="[Image copied for OCR and visual inspection.]",
        images=[copied],
    )


def extract_one(path: Path, images_dir: Path) -> ExtractedItem:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return extract_pdf(path, images_dir)
    if suffix == ".docx":
        return extract_docx(path, images_dir)
    if suffix == ".pptx":
        return extract_pptx(path, images_dir)
    if suffix in {".txt", ".md"}:
        return extract_plain_text(path)
    if suffix in IMAGE_EXTENSIONS:
        return extract_image(path, images_dir)
    return ExtractedItem(source=str(path), kind="unsupported", warnings=[f"Unsupported file type: {suffix}"])


def write_materials_markdown(items: list[ExtractedItem], output_path: Path) -> None:
    lines = ["# Extracted Course Materials", ""]
    for item in items:
        lines.extend([f"## {Path(item.source).name}", "", f"- Type: {item.kind}", f"- Source: `{item.source}`"])
        if item.images:
            lines.append("- Extracted images:")
            lines.extend([f"  - `{image}`" for image in item.images])
        if item.warnings:
            lines.append("- Warnings:")
            lines.extend([f"  - {warning}" for warning in item.warnings])
        lines.extend(["", "### Text", "", item.text.strip() or "[No text extracted.]", ""])
    output_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract text and images from exam review materials.")
    parser.add_argument("--input", required=True, help="Input file or directory.")
    parser.add_argument("--out", required=True, help="Output directory.")
    args = parser.parse_args()

    input_path = Path(args.input).expanduser().resolve()
    output_dir = Path(args.out).expanduser().resolve()
    images_dir = output_dir / "images"
    output_dir.mkdir(parents=True, exist_ok=True)
    images_dir.mkdir(parents=True, exist_ok=True)

    if not input_path.exists():
        print(f"Input does not exist: {input_path}", file=sys.stderr)
        return 2

    files = list(iter_inputs(input_path))
    if not files:
        print(f"No supported files found under: {input_path}", file=sys.stderr)
        return 2

    items = [extract_one(path, images_dir) for path in files]
    write_materials_markdown(items, output_dir / "materials.md")
    manifest = {
        "input": str(input_path),
        "materials": [
            {
                "source": item.source,
                "kind": item.kind,
                "images": item.images,
                "warnings": item.warnings,
            }
            for item in items
        ],
    }
    (output_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {output_dir / 'materials.md'}")
    print(f"Wrote {output_dir / 'manifest.json'}")
    print(f"Images: {images_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
