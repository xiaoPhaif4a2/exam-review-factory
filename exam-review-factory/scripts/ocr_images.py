#!/usr/bin/env python3
"""Run OCR over course-material images and write Markdown plus optional JSON."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}


def load_ocr_engine(engine: str):
    candidates = []
    if engine in {"auto", "rapidocr_onnxruntime"}:
        candidates.append(("rapidocr_onnxruntime", "rapidocr_onnxruntime"))
    if engine in {"auto", "rapidocr"}:
        candidates.append(("rapidocr", "rapidocr"))

    errors = []
    for module_name, engine_name in candidates:
        try:
            module = __import__(module_name, fromlist=["RapidOCR"])
            return module.RapidOCR(), engine_name
        except ImportError as exc:
            errors.append(f"{module_name}: {exc}")

    install = (
        "python -m pip install -r requirements-ocr.txt "
        "or python -m pip install rapidocr onnxruntime"
    )
    raise SystemExit("Missing OCR dependency. " + install + "\n" + "\n".join(errors))


def iter_images(image_dir: Path) -> list[Path]:
    if image_dir.is_file() and image_dir.suffix.lower() in IMAGE_EXTENSIONS:
        return [image_dir]
    return sorted(
        path for path in image_dir.rglob("*") if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
    )


def parse_page_number(image: Path) -> int | None:
    matches = re.findall(r"(?:page|p)[-_]?(\d+)", image.stem, flags=re.IGNORECASE)
    if matches:
        return int(matches[-1])
    trailing = re.findall(r"(\d+)$", image.stem)
    return int(trailing[-1]) if trailing else None


def parse_page_filter(raw: str | None) -> set[int] | None:
    if not raw:
        return None
    pages: set[int] = set()
    for chunk in raw.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "-" in chunk:
            start_raw, end_raw = chunk.split("-", 1)
            start = int(start_raw)
            end = int(end_raw)
            if end < start:
                raise SystemExit(f"Invalid page range: {chunk}")
            pages.update(range(start, end + 1))
        else:
            pages.add(int(chunk))
    return pages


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
            rows.append({"text": text, "confidence": confidence})
    return rows


def is_suspicious_text(text: str) -> bool:
    compact = re.sub(r"\s+", "", text)
    if not compact:
        return True
    replacement_markers = compact.count("?") + compact.count("\ufffd")
    if replacement_markers and replacement_markers / max(len(compact), 1) >= 0.25:
        return True
    if re.search(r"(閿泑绱祙閳娑搢缁媩瑜皘閺倈鐎泑iiiiii)", compact):
        return True
    if len(compact) >= 8:
        most_common = max(compact.count(char) for char in set(compact))
        if most_common / len(compact) >= 0.75:
            return True
    return False


def load_existing_results(json_path: Path | None) -> dict[str, dict[str, Any]]:
    if not json_path or not json_path.exists():
        return {}
    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    results = {}
    for item in data.get("images", []):
        image = item.get("image")
        if image:
            results[str(Path(image).resolve())] = item
    return results


def summarize_rows(rows: list[dict[str, Any]], min_confidence: float) -> dict[str, Any]:
    low_confidence_rows = []
    suspicious_rows = []
    confidences = []

    for row in rows:
        confidence = float(row.get("confidence", 0.0))
        text = str(row.get("text", ""))
        flags = []
        if confidence < min_confidence:
            flags.append("LOW_CONFIDENCE")
            low_confidence_rows.append({"text": text, "confidence": confidence})
        if is_suspicious_text(text):
            flags.append("SUSPICIOUS_TEXT")
            suspicious_rows.append({"text": text, "confidence": confidence})
        row["flags"] = flags
        confidences.append(confidence)

    average_confidence = round(sum(confidences) / len(confidences), 4) if confidences else 0.0
    return {
        "average_confidence": average_confidence,
        "low_confidence_rows": low_confidence_rows,
        "suspicious_rows": suspicious_rows,
        "needs_visual_inspection": bool(not rows or low_confidence_rows or suspicious_rows),
    }


def ocr_one(engine_obj, image: Path, min_confidence: float, engine_name: str) -> dict[str, Any]:
    page_number = parse_page_number(image)
    result: dict[str, Any] = {
        "image": str(image.resolve()),
        "image_name": image.name,
        "page_number": page_number,
        "engine": engine_name,
        "status": "ok",
        "rows": [],
        "ocr_text": "",
        "average_confidence": 0.0,
        "low_confidence_rows": [],
        "suspicious_rows": [],
        "needs_visual_inspection": True,
    }
    try:
        rows = normalize_result(engine_obj(str(image)))
    except Exception as exc:  # noqa: BLE001 - keep batch OCR moving across bad images.
        result["status"] = "error"
        result["error"] = str(exc)
        return result

    summary = summarize_rows(rows, min_confidence)
    result.update(summary)
    result["rows"] = rows
    result["ocr_text"] = "\n".join(row["text"] for row in rows)
    result["status"] = "ok" if rows else "no_text"
    return result


def write_markdown(results: list[dict[str, Any]], output_path: Path) -> None:
    lines = ["# OCR And Image Notes", ""]
    low_confidence_count = 0

    for result in results:
        lines.extend(
            [
                f"## {result.get('image_name')}",
                "",
                f"- Image: `{result.get('image')}`",
                f"- Page: {result.get('page_number') or 'unknown'}",
                f"- Engine: {result.get('engine')}",
                f"- Status: {result.get('status')}",
                f"- Average confidence: {result.get('average_confidence', 0.0):.2f}",
                "",
            ]
        )
        if result.get("error"):
            lines.extend(["- OCR error:", f"  - {result['error']}", ""])
            low_confidence_count += 1
            continue

        rows = result.get("rows", [])
        if not rows:
            lines.extend(["- OCR text: [No text detected.]", "- Needs Codex visual inspection: yes", ""])
            low_confidence_count += 1
            continue

        lines.append("### OCR Text")
        lines.append("")
        for row in rows:
            flags = row.get("flags", [])
            marker = f" {' '.join(flags)}" if flags else ""
            if flags:
                low_confidence_count += 1
            lines.append(f"- [{float(row.get('confidence', 0.0)):.2f}{marker}] {row.get('text')}")
        lines.extend(["", "### Codex Visual Notes", "", "- ", ""])

    lines.extend(
        [
            "## Batch Summary",
            "",
            f"- Images processed: {len(results)}",
            f"- Low-confidence, suspicious, or failed segments/pages: {low_confidence_count}",
            "- Rule: low-confidence OCR should be verified before it is used in an answer key.",
            "",
        ]
    )
    output_path.write_text("\n".join(lines), encoding="utf-8")


def write_json(
    results: list[dict[str, Any]],
    output_path: Path,
    image_dir: Path,
    engine_name: str,
    min_confidence: float,
) -> None:
    summary = {
        "images_processed": len(results),
        "ok_pages": sum(1 for item in results if item.get("status") == "ok"),
        "no_text_pages": sum(1 for item in results if item.get("status") == "no_text"),
        "error_pages": sum(1 for item in results if item.get("status") == "error"),
        "needs_visual_inspection_pages": sum(1 for item in results if item.get("needs_visual_inspection")),
    }
    payload = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "image_dir": str(image_dir.resolve()),
        "engine": engine_name,
        "min_confidence": min_confidence,
        "summary": summary,
        "images": results,
    }
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="OCR images and write Markdown notes plus optional JSON.")
    parser.add_argument("--image-dir", required=True, help="Image file or image directory.")
    parser.add_argument("--out", required=True, help="Markdown output path.")
    parser.add_argument("--json-out", help="Optional structured OCR JSON output path.")
    parser.add_argument("--engine", choices=["auto", "rapidocr", "rapidocr_onnxruntime"], default="auto")
    parser.add_argument("--page-filter", help="Comma-separated pages/ranges to OCR, e.g. 1,3-5,10.")
    parser.add_argument("--skip-existing", action="store_true", help="Reuse existing JSON records when possible.")
    parser.add_argument("--min-confidence", type=float, default=0.70, help="Low-confidence threshold.")
    parser.add_argument(
        "--checkpoint-every",
        type=int,
        default=1,
        help="Write current Markdown/JSON outputs after every N new OCR pages; use 0 to write only at the end.",
    )
    args = parser.parse_args()

    image_dir = Path(args.image_dir).expanduser().resolve()
    output_path = Path(args.out).expanduser().resolve()
    json_path = Path(args.json_out).expanduser().resolve() if args.json_out else None
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if json_path:
        json_path.parent.mkdir(parents=True, exist_ok=True)

    if not image_dir.exists():
        print(f"Image path does not exist: {image_dir}", file=sys.stderr)
        return 2

    page_filter = parse_page_filter(args.page_filter)
    images = iter_images(image_dir)
    if page_filter is not None:
        images = [image for image in images if parse_page_number(image) in page_filter]
    if not images:
        print(f"No images found under: {image_dir}", file=sys.stderr)
        return 2

    existing = load_existing_results(json_path) if args.skip_existing else {}
    pending = [image for image in images if str(image.resolve()) not in existing]

    engine_obj = None
    engine_name = "existing"
    if pending:
        engine_obj, engine_name = load_ocr_engine(args.engine)
    elif existing:
        engine_name = next(iter(existing.values())).get("engine", "existing")

    def checkpoint() -> None:
        write_markdown(results, output_path)
        if json_path:
            write_json(results, json_path, image_dir, engine_name, args.min_confidence)

    results = []
    new_results_since_checkpoint = 0
    total_images = len(images)
    for index, image in enumerate(images, start=1):
        key = str(image.resolve())
        if key in existing:
            reused = existing[key]
            reused["status"] = reused.get("status", "ok")
            results.append(reused)
            print(f"[{index}/{total_images}] reused {image.name}", flush=True)
            continue
        assert engine_obj is not None
        print(f"[{index}/{total_images}] OCR {image.name}", flush=True)
        result = ocr_one(engine_obj, image, args.min_confidence, engine_name)
        results.append(result)
        new_results_since_checkpoint += 1
        print(
            f"[{index}/{total_images}] {result.get('status')} "
            f"avg={float(result.get('average_confidence') or 0.0):.2f} {image.name}",
            flush=True,
        )
        if args.checkpoint_every > 0 and new_results_since_checkpoint >= args.checkpoint_every:
            checkpoint()
            new_results_since_checkpoint = 0

    checkpoint()

    print(f"Wrote {output_path}")
    if json_path:
        print(f"Wrote {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
