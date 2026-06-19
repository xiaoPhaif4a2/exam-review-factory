#!/usr/bin/env python3
"""Run RapidOCR over a directory of images and write reviewable Markdown."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}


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


def iter_images(image_dir: Path) -> list[Path]:
    if image_dir.is_file() and image_dir.suffix.lower() in IMAGE_EXTENSIONS:
        return [image_dir]
    return sorted(
        path for path in image_dir.rglob("*") if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
    )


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


def main() -> int:
    parser = argparse.ArgumentParser(description="OCR images and write Markdown notes.")
    parser.add_argument("--image-dir", required=True, help="Image file or image directory.")
    parser.add_argument("--out", required=True, help="Markdown output path.")
    parser.add_argument("--min-confidence", type=float, default=0.70, help="Low-confidence threshold.")
    args = parser.parse_args()

    image_dir = Path(args.image_dir).expanduser().resolve()
    output_path = Path(args.out).expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if not image_dir.exists():
        print(f"Image path does not exist: {image_dir}", file=sys.stderr)
        return 2

    images = iter_images(image_dir)
    if not images:
        print(f"No images found under: {image_dir}", file=sys.stderr)
        return 2

    engine = load_ocr_engine()
    lines = ["# OCR And Image Notes", ""]
    low_confidence_count = 0

    for image in images:
        lines.extend([f"## {image.name}", "", f"- Image: `{image}`", ""])
        try:
            rows = normalize_result(engine(str(image)))
        except Exception as exc:  # noqa: BLE001 - keep batch OCR moving across bad images.
            lines.extend(["- OCR error:", f"  - {exc}", ""])
            low_confidence_count += 1
            continue

        if not rows:
            lines.extend(["- OCR text: [No text detected.]", "- Needs Codex visual inspection: yes", ""])
            low_confidence_count += 1
            continue

        lines.append("### OCR Text")
        lines.append("")
        for text, confidence in rows:
            flags = []
            if confidence < args.min_confidence:
                flags.append("LOW_CONFIDENCE")
            if is_suspicious_text(text):
                flags.append("SUSPICIOUS_TEXT")
            marker = f" {' '.join(flags)}" if flags else ""
            if flags:
                low_confidence_count += 1
            lines.append(f"- [{confidence:.2f}{marker}] {text}")
        lines.extend(["", "### Codex Visual Notes", "", "- ", ""])

    lines.extend(
        [
            "## Batch Summary",
            "",
            f"- Images processed: {len(images)}",
            f"- Low-confidence or failed segments/pages: {low_confidence_count}",
            "- Rule: low-confidence OCR should be verified before it is used in an answer key.",
            "",
        ]
    )
    output_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
