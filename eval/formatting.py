from typing import Any


def percent(rate: float | None) -> str:
    return "n/a" if rate is None else f"{rate * 100:.1f}%"


def code_version_line(git: dict[str, Any]) -> str:
    uncommitted = " with uncommitted changes" if git.get("uncommitted_changes") else ""
    return f"- Code: commit {git.get('commit')}{uncommitted}"
