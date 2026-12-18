"""Running git for pralph: one place for the subprocess call and its errors."""

from __future__ import annotations

import subprocess
from pathlib import Path


class GitError(Exception):
    """A git command pralph needed failed; the message says which one and why."""


def git(cwd: Path, *args: str, timeout: int = 120) -> str:
    """Stdout of ``git <args>`` run in ``cwd``, stripped. Raises ``GitError`` on any failure."""
    if not Path(cwd).is_dir():
        raise GitError(f"{cwd} is not a directory")
    try:
        proc = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as e:
        raise GitError("git is not installed") from e
    except subprocess.TimeoutExpired as e:
        raise GitError(f"git {args[0]} timed out") from e
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip().splitlines()
        raise GitError(f"git {' '.join(args[:2])} failed: {detail[-1] if detail else proc.returncode}")
    return proc.stdout.strip()


def git_ok(cwd: Path, *args: str) -> bool:
    """Whether ``git <args>`` exits 0."""
    try:
        git(cwd, *args)
    except GitError:
        return False
    return True
