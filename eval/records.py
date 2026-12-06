import hashlib
import json
import os
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any

FOLDER_TIME_FORMAT = "%Y-%m-%dT%H-%M-%SZ"


def git_output(arguments: list[str]) -> str:
    completed = subprocess.run(["git", *arguments], capture_output=True, text=True, check=True)
    return completed.stdout.strip()


def git_state() -> dict[str, Any]:
    try:
        commit = git_output(["rev-parse", "--short", "HEAD"])
        uncommitted_changes = bool(git_output(["status", "--porcelain"]))
    except (OSError, subprocess.CalledProcessError):
        return {"commit": None, "uncommitted_changes": None}
    return {"commit": commit, "uncommitted_changes": uncommitted_changes}


def machine_description() -> dict[str, Any]:
    return {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "cpu_count": os.cpu_count(),
        "python": platform.python_version(),
    }


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def print_progress(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def write_json(path: Path, document: dict[str, Any]) -> None:
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
