"""Git baseline and diff for the sandbox copy of the application."""

import subprocess
from pathlib import Path
from typing import Any

EXCLUDES = ["node_modules/", ".venv/", "__pycache__/", "dist/", ".pytest_cache/"]
PATCH_LIMIT = 1_000_000


def _git(app_dir: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-c", "core.quotepath=off", *args],
        cwd=app_dir, capture_output=True, text=True, errors="replace", check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def init_repo(app_dir: Path, base_commit_file: Path) -> str:
    """Create the baseline commit and store its SHA outside the repository."""
    if (app_dir / ".git").exists() and base_commit_file.exists():
        return base_commit_file.read_text().strip()
    _git(app_dir, "init", "-q")
    _git(app_dir, "config", "user.name", "Sandbox")
    _git(app_dir, "config", "user.email", "sandbox@localhost")
    exclude = app_dir / ".git" / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    with exclude.open("a") as f:
        f.write("\n".join(EXCLUDES) + "\n")
    _git(app_dir, "add", "-A")
    _git(app_dir, "commit", "-q", "-m", "Initial state")
    sha = _git(app_dir, "rev-parse", "HEAD").strip()
    base_commit_file.write_text(sha + "\n")
    return sha


def compute_diff(app_dir: Path, base_commit: str) -> dict[str, Any]:
    # Intent-to-add makes untracked files appear in `git diff`; it only touches the index.
    _git(app_dir, "add", "--intent-to-add", "-A")
    statuses = {}
    for line in _git(app_dir, "diff", "--no-renames", "--name-status", base_commit).splitlines():
        code, _, path = line.partition("\t")
        statuses[path] = {"A": "added", "D": "deleted"}.get(code[0], "modified")
    files = []
    total_added = total_removed = 0
    for line in _git(app_dir, "diff", "--no-renames", "--numstat", base_commit).splitlines():
        added, removed, path = line.split("\t", 2)
        binary = added == "-"
        a, r = (0, 0) if binary else (int(added), int(removed))
        total_added += a
        total_removed += r
        files.append({"path": path, "status": statuses.get(path, "modified"),
                      "added": a, "removed": r, "binary": binary})
    return {
        "base_commit": base_commit,
        "status": _git(app_dir, "status", "--porcelain"),
        "files": files,
        "added": total_added,
        "removed": total_removed,
        "patch": _git(app_dir, "diff", "--no-renames", base_commit)[:PATCH_LIMIT],
    }
