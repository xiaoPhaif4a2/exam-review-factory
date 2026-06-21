#!/usr/bin/env python3
"""Check whether OCR dependencies are available for exam-review-factory."""

from __future__ import annotations

import argparse
import importlib.util
import json
import platform
import sys
from datetime import datetime, timezone


ENGINES = [
    {
        "name": "rapidocr_onnxruntime",
        "module": "rapidocr_onnxruntime",
        "install": "python -m pip install rapidocr-onnxruntime onnxruntime",
    },
    {
        "name": "rapidocr",
        "module": "rapidocr",
        "install": "python -m pip install rapidocr onnxruntime",
    },
]


def check_engines() -> list[dict[str, object]]:
    results = []
    for engine in ENGINES:
        available = importlib.util.find_spec(engine["module"]) is not None
        results.append(
            {
                "name": engine["name"],
                "module": engine["module"],
                "available": available,
                "install": engine["install"],
            }
        )
    return results


def build_payload() -> dict[str, object]:
    engines = check_engines()
    available = [engine for engine in engines if engine["available"]]
    return {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "python": sys.version.replace("\n", " "),
        "python_executable": sys.executable,
        "platform": platform.platform(),
        "available": bool(available),
        "selected_engine": available[0]["name"] if available else None,
        "engines": engines,
        "requirements_file": "requirements-ocr.txt",
        "recommended_install": "python -m pip install -r requirements-ocr.txt",
    }


def print_human(payload: dict[str, object]) -> None:
    print("OCR dependency check")
    print(f"- Python: {payload['python']}")
    print(f"- Executable: {payload['python_executable']}")
    print(f"- Platform: {payload['platform']}")
    print(f"- OCR available: {'yes' if payload['available'] else 'no'}")
    if payload["selected_engine"]:
        print(f"- Selected engine: {payload['selected_engine']}")
    else:
        print("- Install: python -m pip install -r requirements-ocr.txt")
        for engine in payload["engines"]:
            print(f"  - {engine['name']}: {engine['install']}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Check OCR runtime availability.")
    parser.add_argument("--json", action="store_true", help="Write machine-readable diagnostics to stdout.")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero when no OCR engine is available.")
    args = parser.parse_args()

    payload = build_payload()
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print_human(payload)

    if args.strict and not payload["available"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
