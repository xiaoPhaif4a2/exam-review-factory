#!/usr/bin/env python3
"""Check and optionally install OCRmyPDF tooling for searchable PDF generation."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from searchable_pdf_tools import (
    GHOSTSCRIPT_DOWNLOAD_URL,
    build_install_actions,
    build_payload,
    default_tessdata_dir,
    default_venv_dir,
    print_install_actions,
    run_install_actions,
)


def print_human(payload: dict[str, Any]) -> None:
    print("Searchable PDF tool check")
    print(f"- Platform: {payload['platform']}")
    print(f"- Available: {'yes' if payload['available'] else 'no'}")
    print(f"- OCRmyPDF venv: {payload['venv_dir']}")
    print(f"- User tessdata cache: {payload['tessdata_dir']}")
    for name, info in payload["tools"].items():
        print(f"- {name}: {'yes' if info['available'] else 'no'}")
        if info.get("path"):
            print(f"  - Path: {info['path']}")
        if info.get("version"):
            print(f"  - Version: {info['version']}")
        if info.get("error"):
            print(f"  - Error: {info['error']}")
    print(f"- Required languages: {', '.join(payload['languages_required'])}")
    print(f"- Available languages: {', '.join(payload['languages']['available']) or 'none'}")
    print(f"- Missing languages: {', '.join(payload['missing_languages']) or 'none'}")
    if payload["languages"].get("missing_support_files"):
        print(f"- Missing Tesseract support files: {', '.join(payload['languages']['missing_support_files'])}")
    if payload.get("tessdata_prefix"):
        print(f"- TESSDATA_PREFIX: {payload['tessdata_prefix']}")
    if not payload["available"]:
        print(f"- Install suggestion: {payload['install_suggestion']}")
        print(f"- Install policy: {payload['install_policy']}")
        if not payload["tools"]["ghostscript"]["available"]:
            print(f"- Ghostscript manual install: {GHOSTSCRIPT_DOWNLOAD_URL}")


def confirm_install() -> bool:
    answer = input("Install missing searchable PDF dependencies now? Type 'yes' to continue: ").strip().lower()
    return answer == "yes"


def main() -> int:
    parser = argparse.ArgumentParser(description="Check OCRmyPDF searchable-PDF tooling.")
    parser.add_argument("--json", action="store_true", help="Print JSON diagnostics.")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero when required tools are unavailable.")
    parser.add_argument("--offer-install", action="store_true", help="Offer to install missing dependencies after diagnostics.")
    parser.add_argument("--install", action="store_true", help="Show an install plan and install missing dependencies after confirmation.")
    parser.add_argument("--yes", action="store_true", help="Skip install confirmation. Only valid with --install or --offer-install.")
    parser.add_argument("--dry-run", action="store_true", help="Show install actions without executing them.")
    parser.add_argument("--venv-dir", default=str(default_venv_dir()), help="OCRmyPDF virtual environment directory.")
    parser.add_argument("--tessdata-dir", default=str(default_tessdata_dir()), help="User tessdata cache directory.")
    parser.add_argument("--tessdata-variant", default="fast", choices=["fast", "best"], help="Tesseract language data variant.")
    args = parser.parse_args()

    if args.yes and not (args.install or args.offer_install):
        parser.error("--yes requires --install or --offer-install")

    venv_dir = Path(args.venv_dir).expanduser().resolve()
    tessdata_dir = Path(args.tessdata_dir).expanduser().resolve()
    payload = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        **build_payload(venv_dir=venv_dir, tessdata_dir=tessdata_dir),
    }

    if args.json and not (args.install or args.offer_install):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print_human(payload)

    wants_install = args.install or (args.offer_install and not payload["available"])
    if not wants_install:
        return 1 if args.strict and not payload["available"] else 0

    actions = build_install_actions(payload, args.tessdata_variant)
    print()
    print_install_actions(actions)
    if not actions:
        return 0
    if not args.yes and not args.dry_run and not confirm_install():
        print("Install cancelled.")
        return 1 if args.strict and not payload["available"] else 0

    install_success = run_install_actions(actions, payload, dry_run=args.dry_run)
    if args.dry_run:
        return 0

    print()
    print("Rechecking searchable PDF tools...")
    post_payload = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        **build_payload(venv_dir=venv_dir, tessdata_dir=tessdata_dir),
    }
    print_human(post_payload)
    if not install_success or not post_payload["available"]:
        print()
        print("Searchable PDF tooling is still incomplete.")
        if not post_payload["tools"]["ghostscript"]["available"]:
            print(f"Install Ghostscript manually, then rerun this check: {GHOSTSCRIPT_DOWNLOAD_URL}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
