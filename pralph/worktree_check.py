"""Can a linked git worktree be removed without losing work?

A worktree is safe to remove when nothing would be lost with it:

- nothing in it is uncommitted or untracked (ignored files, i.e. build output,
  do not count and go with it), and
- every commit in it is in the checkout it belongs to: as it is, as a commit
  that makes the same change (applied or cherry-picked), or squashed so that
  merging it would change nothing.

A locked worktree (``git worktree lock``) is never safe.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pralph.gitutil import GitError, git, git_ok


@dataclass(frozen=True)
class Worktree:
    path: Path
    repo: Path  # the checkout it belongs to
    locked: bool = False


def _worktree_path(block: str) -> str:
    return next((line[len("worktree "):] for line in block.splitlines() if line.startswith("worktree ")), "")


def linked_worktrees(repo: Path) -> list[Worktree]:
    """The linked worktrees of the repository that ``repo`` is in, leaving out its main checkout and ``repo`` itself.

    ``repo`` may be the main checkout or any linked worktree; each result belongs to the main checkout.
    An empty list when ``repo`` is no repository.
    """
    try:
        listing = git(repo, "worktree", "list", "--porcelain")
    except GitError:
        return []
    blocks = listing.split("\n\n")
    main = Path(_worktree_path(blocks[0])).resolve()  # git lists the main checkout first, wherever it runs
    try:
        caller = Path(git(repo, "rev-parse", "--show-toplevel")).resolve()  # the worktree root, also from a subfolder
    except GitError:  # a bare repository has no work tree
        caller = Path(repo).resolve()
    found: list[Worktree] = []
    for block in blocks[1:]:
        path = _worktree_path(block)
        if path and Path(path).resolve() != caller:
            locked = any(line == "locked" or line.startswith("locked ") for line in block.splitlines())
            found.append(Worktree(Path(path).resolve(), main, locked))
    return found


def why_kept(worktree: Worktree) -> str:
    """'' if nothing is lost by removing the worktree, else what it still holds."""
    if worktree.locked:
        return "it is locked"
    try:
        if git(worktree.path, "status", "--porcelain"):
            return "it holds uncommitted or untracked files"
        head = git(worktree.path, "rev-parse", "HEAD")
        kept = git(worktree.repo, "rev-parse", "HEAD")
    except GitError as e:
        return str(e)
    if _contains(worktree.repo, kept, head):
        return ""
    return f"it holds commits that are not in {worktree.repo.name}"


def _contains(repo: Path, kept: str, head: str) -> bool:
    """Is everything that ``head`` brings already in ``kept``?"""
    if git_ok(repo, "merge-base", "--is-ancestor", head, kept):
        return True
    # Applied or cherry-picked: every commit has one in ``kept`` that makes the same change.
    try:
        if not any(line.startswith("+") for line in git(repo, "cherry", kept, head).splitlines()):
            return True
    except GitError:
        pass
    # Squashed, or changed further since: merging it would change nothing.
    try:
        merged = git(repo, "merge-tree", "--write-tree", kept, head).splitlines()[0]
        return merged == git(repo, "rev-parse", f"{kept}^{{tree}}")
    except (GitError, IndexError):
        return False
