#!/usr/bin/env python3
"""Shared tooling discovery and installation helpers for searchable PDFs."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any


REQUIRED_LANGUAGES = ["chi_sim", "eng"]
RUNTIME_LANGUAGES = ["chi_sim", "eng", "osd"]
TESSDATA_VARIANTS = {
    "fast": "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main",
    "best": "https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/main",
}
GHOSTSCRIPT_DOWNLOAD_URL = "https://ghostscript.com/releases/gsdnld.html"


@dataclass(frozen=True)
class CommandResult:
    returncode: int | None
    stdout: str
    stderr: str


def local_app_data() -> Path:
    if os.name == "nt":
        value = os.environ.get("LOCALAPPDATA")
        if value:
            return Path(value)
    return Path.home() / ".local" / "share"


def default_venv_dir() -> Path:
    return local_app_data() / "exam-review-factory" / "ocrmypdf-venv"


def default_tessdata_dir() -> Path:
    return local_app_data() / "exam-review-factory" / "tessdata"


def run_command(command: list[str], timeout: int = 120, env: dict[str, str] | None = None) -> CommandResult:
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            env=env,
        )
    except Exception as exc:  # noqa: BLE001 - diagnostics must not crash.
        return CommandResult(None, "", str(exc))
    return CommandResult(completed.returncode, completed.stdout.strip(), completed.stderr.strip())


def executable_name(name: str) -> str:
    return f"{name}.exe" if os.name == "nt" else name


def venv_scripts_dir(venv_dir: Path | None = None) -> Path:
    root = venv_dir or default_venv_dir()
    return root / ("Scripts" if os.name == "nt" else "bin")


def venv_python_path(venv_dir: Path | None = None) -> Path:
    return venv_scripts_dir(venv_dir) / executable_name("python")


def venv_ocrmypdf_path(venv_dir: Path | None = None) -> Path:
    return venv_scripts_dir(venv_dir) / executable_name("ocrmypdf")


def unique_existing_paths(paths: list[Path | str | None]) -> list[str]:
    seen: set[str] = set()
    found: list[str] = []
    for value in paths:
        if value is None:
            continue
        path = Path(value).expanduser()
        if path.exists():
            resolved = str(path.resolve())
            key = resolved.lower() if os.name == "nt" else resolved
            if key not in seen:
                seen.add(key)
                found.append(resolved)
    return found


def command_version_from_path(path: str | Path, display_command: str, args: list[str]) -> dict[str, Any]:
    command_path = str(Path(path))
    result = run_command([command_path, *args])
    output = result.stdout or result.stderr
    version = output.splitlines()[0] if output else None
    return {
        "command": display_command,
        "available": result.returncode == 0,
        "path": command_path,
        "version": version,
        "error": None if result.returncode == 0 else (result.stderr or result.stdout or f"exit code {result.returncode}"),
    }


def missing_tool(command: str, error: str = "not found") -> dict[str, Any]:
    return {"command": command, "available": False, "path": None, "version": None, "error": error}


def command_version(command: str, args: list[str], candidates: list[Path | str | None] | None = None) -> dict[str, Any]:
    paths: list[Path | str | None] = []
    path = shutil.which(command)
    if path:
        paths.append(path)
    paths.extend(candidates or [])
    failures: list[dict[str, Any]] = []
    for candidate in unique_existing_paths(paths):
        info = command_version_from_path(candidate, command, args)
        if info["available"]:
            return info
        failures.append(info)
    if failures:
        return failures[0]
    return missing_tool(command)


def find_ocrmypdf(venv_dir: Path | None = None) -> dict[str, Any]:
    return command_version("ocrmypdf", ["--version"], [venv_ocrmypdf_path(venv_dir)])


def windows_program_files() -> list[Path]:
    values = [os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")]
    return [Path(value) for value in values if value]


def tesseract_candidates() -> list[Path]:
    candidates: list[Path] = []
    if os.name == "nt":
        for root in windows_program_files():
            candidates.append(root / "Tesseract-OCR" / "tesseract.exe")
    return candidates


def find_tesseract() -> dict[str, Any]:
    return command_version("tesseract", ["--version"], tesseract_candidates())


def ghostscript_candidates() -> list[Path]:
    candidates: list[Path] = []
    if os.name == "nt":
        for root in windows_program_files():
            base = root / "gs"
            if base.exists():
                candidates.extend(sorted(base.glob("gs*/bin/gswin64c.exe"), reverse=True))
                candidates.extend(sorted(base.glob("gs*/bin/gswin32c.exe"), reverse=True))
    return candidates


def find_ghostscript() -> dict[str, Any]:
    for command in ["gswin64c", "gswin32c", "gs"]:
        info = command_version(command, ["--version"])
        if info["available"]:
            return info
    for candidate in unique_existing_paths(ghostscript_candidates()):
        return command_version_from_path(candidate, "gswin64c|gswin32c|gs", ["--version"])
    return missing_tool("gswin64c|gswin32c|gs")


def cached_languages(tessdata_dir: Path | None = None) -> list[str]:
    directory = tessdata_dir or default_tessdata_dir()
    if not directory.exists():
        return []
    return sorted(path.stem for path in directory.glob("*.traineddata"))


def tesseract_languages(tesseract_path: str | None, tessdata_dir: Path | None = None) -> dict[str, Any]:
    system_languages: list[str] = []
    error: str | None = None
    if tesseract_path:
        result = run_command([tesseract_path, "--list-langs"])
        if result.returncode == 0:
            for line in result.stdout.splitlines():
                value = line.strip()
                if value and not value.lower().startswith("list of available languages"):
                    system_languages.append(value)
        else:
            error = result.stderr or result.stdout or f"exit code {result.returncode}"
    else:
        error = "tesseract not found"

    cache_languages = cached_languages(tessdata_dir)
    combined = sorted(set(system_languages) | set(cache_languages))
    missing = [language for language in REQUIRED_LANGUAGES if language not in combined]
    system_has_runtime = all(language in system_languages for language in RUNTIME_LANGUAGES)
    cache_has_runtime = all(language in cache_languages for language in RUNTIME_LANGUAGES)
    cache_support_ready = cache_support_files_ready(tessdata_dir)
    runtime_ready = system_has_runtime or (cache_has_runtime and cache_support_ready)
    missing_runtime = [] if runtime_ready else [language for language in RUNTIME_LANGUAGES if language not in cache_languages]
    missing_support_files = [] if system_has_runtime or cache_support_ready else ["configs/hocr"]
    return {
        "available": combined,
        "system": system_languages,
        "cache": cache_languages,
        "missing": missing,
        "runtime_required": RUNTIME_LANGUAGES,
        "missing_runtime": missing_runtime,
        "missing_support_files": missing_support_files,
        "runtime_ready": runtime_ready,
        "system_runtime_ready": system_has_runtime,
        "cache_runtime_ready": cache_has_runtime and cache_support_ready,
        "cache_traineddata_ready": cache_has_runtime,
        "cache_support_files_ready": cache_support_ready,
        "error": None if tesseract_path and not error else error,
        "tessdata_prefix": str((tessdata_dir or default_tessdata_dir()).resolve())
        if cache_has_runtime and cache_support_ready
        else None,
    }


def build_payload(venv_dir: Path | None = None, tessdata_dir: Path | None = None) -> dict[str, Any]:
    selected_venv_dir = (venv_dir or default_venv_dir()).expanduser().resolve()
    selected_tessdata_dir = (tessdata_dir or default_tessdata_dir()).expanduser().resolve()
    ocrmypdf = find_ocrmypdf(selected_venv_dir)
    tesseract = find_tesseract()
    ghostscript = find_ghostscript()
    languages = tesseract_languages(tesseract.get("path"), selected_tessdata_dir)
    tools = {
        "ocrmypdf": ocrmypdf,
        "tesseract": tesseract,
        "ghostscript": ghostscript,
    }
    missing_commands = [name for name, info in tools.items() if not info["available"]]
    available = not missing_commands and not languages["missing"] and languages["runtime_ready"]
    return {
        "platform": platform.platform(),
        "platform_system": platform.system(),
        "available": available,
        "tools": tools,
        "languages_required": REQUIRED_LANGUAGES,
        "languages": languages,
        "missing_commands": missing_commands,
        "missing_languages": languages["missing"],
        "venv_dir": str(selected_venv_dir),
        "ocrmypdf_venv_path": str(venv_ocrmypdf_path(selected_venv_dir)),
        "tessdata_dir": str(selected_tessdata_dir),
        "tessdata_prefix": languages.get("tessdata_prefix"),
        "ghostscript_download_url": GHOSTSCRIPT_DOWNLOAD_URL,
        "install_policy": (
            "Default checks never install dependencies. Use --offer-install or --install and confirm before "
            "running best-effort installation steps."
        ),
        "install_suggestion": (
            "Run check_searchable_pdf_tools.py --offer-install for an interactive best-effort install. "
            "Ghostscript may still require manual installation from the official download page."
        ),
    }


def runtime_environment(payload: dict[str, Any]) -> dict[str, str]:
    env = os.environ.copy()
    path_parts: list[str] = []
    for name in ["tesseract", "ghostscript"]:
        tool_path = payload.get("tools", {}).get(name, {}).get("path")
        if tool_path:
            path_parts.append(str(Path(tool_path).parent))
    if path_parts:
        env["PATH"] = os.pathsep.join(path_parts + [env.get("PATH", "")])
    tessdata_prefix = payload.get("tessdata_prefix")
    if tessdata_prefix:
        env["TESSDATA_PREFIX"] = tessdata_prefix
    return env


def python312_command() -> list[str] | None:
    if os.name == "nt":
        launcher = shutil.which("py")
        if launcher:
            result = run_command([launcher, "-3.12", "--version"])
            if result.returncode == 0:
                return [launcher, "-3.12"]
    for command in ["python3.12", "python"]:
        path = shutil.which(command)
        if path:
            result = run_command([path, "--version"])
            version_output = result.stdout or result.stderr
            if result.returncode == 0 and "3.12" in version_output:
                return [path]
    return None


def install_command_available(command: str) -> bool:
    return shutil.which(command) is not None


def build_install_actions(payload: dict[str, Any], tessdata_variant: str) -> list[dict[str, Any]]:
    actions: list[dict[str, Any]] = []
    if not payload["tools"]["tesseract"]["available"]:
        if payload["platform_system"] == "Windows" and install_command_available("winget"):
            actions.append(
                {
                    "kind": "command",
                    "name": "Install Tesseract OCR with winget",
                    "command": [
                        "winget",
                        "install",
                        "--id",
                        "UB-Mannheim.TesseractOCR",
                        "--exact",
                        "--accept-source-agreements",
                        "--accept-package-agreements",
                    ],
                    "timeout": 1800,
                }
            )
        else:
            actions.append(
                {
                    "kind": "manual",
                    "name": "Install Tesseract OCR",
                    "message": "Install Tesseract OCR and ensure tesseract is available on PATH.",
                }
            )
    if not payload["tools"]["ocrmypdf"]["available"]:
        actions.append(
            {
                "kind": "venv",
                "name": "Install OCRmyPDF into isolated venv",
                "venv_dir": payload["venv_dir"],
                "timeout": 1800,
            }
        )
    if payload["missing_languages"] or not payload["languages"].get("runtime_ready"):
        actions.append(
            {
                "kind": "tessdata",
                "name": "Download required Tesseract language data",
                "languages": RUNTIME_LANGUAGES,
                "variant": tessdata_variant,
                "target": payload["tessdata_dir"],
            }
        )
    if not payload["tools"]["ghostscript"]["available"]:
        actions.append(
            {
                "kind": "manual",
                "name": "Install Ghostscript",
                "message": (
                    f"Ghostscript was not found. Install it from {GHOSTSCRIPT_DOWNLOAD_URL}, then rerun this check."
                ),
            }
        )
    return actions


def print_install_actions(actions: list[dict[str, Any]]) -> None:
    if not actions:
        print("No install actions are required.")
        return
    print("Install plan")
    for index, action in enumerate(actions, start=1):
        print(f"{index}. {action['name']}")
        if action["kind"] == "command":
            print(f"   Command: {' '.join(action['command'])}")
        elif action["kind"] == "venv":
            print(f"   Venv: {action['venv_dir']}")
            print("   Command: <python 3.12> -m venv <venv>; <venv python> -m pip install --upgrade pip ocrmypdf")
        elif action["kind"] == "tessdata":
            print(f"   Languages: {', '.join(action['languages'])}")
            print(f"   Variant: tessdata_{action['variant']}")
            print(f"   Fallback target: {action['target']}")
        elif action["kind"] == "manual":
            print(f"   Manual step: {action['message']}")


def ensure_ocrmypdf_venv(venv_dir: Path, timeout: int = 1800) -> tuple[bool, str]:
    python_cmd = python312_command()
    if python_cmd is None:
        return False, "Python 3.12 was not found. Install Python 3.12 or pass a prebuilt OCRmyPDF path."
    venv_dir.mkdir(parents=True, exist_ok=True)
    python_path = venv_python_path(venv_dir)
    if not python_path.exists():
        result = run_command([*python_cmd, "-m", "venv", str(venv_dir)], timeout=timeout)
        if result.returncode != 0:
            return False, result.stderr or result.stdout or "venv creation failed"
    result = run_command([str(python_path), "-m", "pip", "install", "--upgrade", "pip", "ocrmypdf"], timeout=timeout)
    if result.returncode != 0:
        return False, result.stderr or result.stdout or "pip install failed"
    return True, "installed"


def tesseract_tessdata_dir(tesseract_path: str | None) -> Path | None:
    if not tesseract_path:
        return None
    tesseract_dir = Path(tesseract_path).resolve().parent
    candidate = tesseract_dir / "tessdata"
    return candidate if candidate.exists() else None


def cache_support_files_ready(tessdata_dir: Path | None = None) -> bool:
    directory = tessdata_dir or default_tessdata_dir()
    return (directory / "configs" / "hocr").exists()


def can_write_directory(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError:
        return False
    return True


def download_language(language: str, target_dir: Path, variant: str, timeout: int = 120) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / f"{language}.traineddata"
    if target_path.exists() and target_path.stat().st_size > 0:
        return
    base_url = TESSDATA_VARIANTS[variant]
    url = f"{base_url}/{language}.traineddata"
    with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310 - fixed official tessdata URLs.
        data = response.read()
    target_path.write_bytes(data)


def ensure_languages(payload: dict[str, Any], variant: str) -> tuple[bool, str]:
    tesseract_path = payload["tools"]["tesseract"].get("path")
    system_tessdata = tesseract_tessdata_dir(tesseract_path)
    target_dir = Path(payload["tessdata_dir"])
    if system_tessdata and can_write_directory(system_tessdata):
        target_dir = system_tessdata
    try:
        for language in RUNTIME_LANGUAGES:
            download_language(language, target_dir, variant)
        system_tessdata = tesseract_tessdata_dir(tesseract_path)
        if system_tessdata and target_dir.resolve() != system_tessdata.resolve():
            sync_tessdata_support_files(system_tessdata, target_dir)
    except Exception as exc:  # noqa: BLE001 - installation diagnostics should stay readable.
        return False, str(exc)
    return True, f"downloaded to {target_dir}"


def sync_tessdata_support_files(source_dir: Path, target_dir: Path) -> None:
    for directory_name in ["configs", "tessconfigs", "script"]:
        source = source_dir / directory_name
        if source.exists():
            shutil.copytree(source, target_dir / directory_name, dirs_exist_ok=True)
    for file_name in ["pdf.ttf"]:
        source_file = source_dir / file_name
        if source_file.exists():
            shutil.copy2(source_file, target_dir / file_name)


def run_install_actions(
    actions: list[dict[str, Any]],
    payload: dict[str, Any],
    dry_run: bool,
) -> bool:
    success = True
    if dry_run:
        print("Dry run only; no install actions were executed.")
        return True
    for action in actions:
        print(f"Running: {action['name']}")
        if action["kind"] == "command":
            result = run_command(action["command"], timeout=action.get("timeout", 1800))
            if result.returncode != 0:
                success = False
                print(result.stderr or result.stdout or f"Command failed with exit code {result.returncode}", file=sys.stderr)
        elif action["kind"] == "venv":
            ok, message = ensure_ocrmypdf_venv(Path(action["venv_dir"]), timeout=action.get("timeout", 1800))
            if not ok:
                success = False
                print(message, file=sys.stderr)
            else:
                print(message)
        elif action["kind"] == "tessdata":
            ok, message = ensure_languages(payload, action["variant"])
            if not ok:
                success = False
                print(message, file=sys.stderr)
            else:
                print(message)
        elif action["kind"] == "manual":
            success = False
            print(action["message"])
    return success
