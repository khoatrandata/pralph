"""Tests for the removable-worktree check, against real git repositories."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from pralph.cli import main
from pralph.gitutil import GitError, git
from pralph.worktree_check import Worktree, linked_worktrees, why_kept


def run(cwd: Path, *args: str) -> str:
    return git(cwd, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args)


def commit(cwd: Path, name: str, text: str, message: str) -> None:
    (cwd / name).write_text(text)
    run(cwd, "add", name)
    run(cwd, "commit", "-q", "-m", message)


@pytest.fixture
def repo(tmp_path) -> Path:
    root = tmp_path / "main"
    root.mkdir()
    run(root, "init", "-q", "-b", "main")
    commit(root, "base.txt", "base\n", "base")
    return root


def add_worktree(repo: Path, branch: str) -> Worktree:
    path = repo.parent / branch
    run(repo, "worktree", "add", "-q", "-b", branch, str(path))
    found = {w.path: w for w in linked_worktrees(repo)}
    return found[path.resolve()]


def test_a_clean_worktree_with_no_new_commits_is_removable(repo):  # pralph-specs-028
    assert why_kept(add_worktree(repo, "feat")) == ""


def test_a_worktree_whose_commits_are_merged_is_removable(repo):  # pralph-specs-028
    wt = add_worktree(repo, "feat")
    commit(wt.path, "a.txt", "a\n", "add a")
    run(repo, "merge", "-q", "--ff-only", "feat")
    assert why_kept(wt) == ""


def test_uncommitted_changes_keep_a_worktree(repo):  # pralph-specs-028
    wt = add_worktree(repo, "feat")
    (wt.path / "base.txt").write_text("changed\n")
    assert "uncommitted or untracked" in why_kept(wt)


def test_untracked_files_keep_a_worktree(repo):  # pralph-specs-028
    wt = add_worktree(repo, "feat")
    (wt.path / "new.txt").write_text("x\n")
    assert "uncommitted or untracked" in why_kept(wt)


def test_ignored_build_output_does_not_keep_a_worktree(repo):  # pralph-specs-028
    commit(repo, ".gitignore", "build/\n", "ignore build")
    wt = add_worktree(repo, "feat")
    (wt.path / "build").mkdir()
    (wt.path / "build" / "out.bin").write_text("x\n")
    assert why_kept(wt) == ""


def test_a_commit_missing_from_the_checkout_keeps_a_worktree(repo):  # pralph-specs-028
    wt = add_worktree(repo, "feat")
    commit(wt.path, "a.txt", "a\n", "add a")
    assert why_kept(wt) == "it holds commits that are not in main"


def test_a_cherry_picked_commit_makes_a_worktree_removable(repo):  # pralph-specs-028
    wt = add_worktree(repo, "feat")
    commit(wt.path, "a.txt", "a\n", "add a")
    commit(repo, "other.txt", "o\n", "move main on")  # so the pick is not a fast-forward
    run(repo, "cherry-pick", "feat")
    assert why_kept(wt) == ""


def test_a_squash_merged_branch_is_removable(repo):  # pralph-specs-028
    wt = add_worktree(repo, "feat")
    commit(wt.path, "a.txt", "a1\n", "first")
    commit(wt.path, "a.txt", "a2\n", "second")
    commit(repo, "other.txt", "o\n", "move main on")
    run(repo, "merge", "-q", "--squash", "feat")
    run(repo, "commit", "-q", "-m", "squash feat")
    assert why_kept(wt) == ""


def test_a_squash_merged_branch_changed_since_is_kept(repo):  # pralph-specs-028
    wt = add_worktree(repo, "feat")
    commit(wt.path, "a.txt", "a1\n", "first")
    run(repo, "merge", "-q", "--squash", "feat")
    run(repo, "commit", "-q", "-m", "squash feat")
    commit(wt.path, "b.txt", "b\n", "work after the squash")
    assert why_kept(wt) == "it holds commits that are not in main"


@pytest.mark.parametrize("lock_args", [(), ("--reason", "busy building")])
def test_a_locked_worktree_is_kept_even_when_clean(repo, lock_args):  # pralph-specs-028
    wt = add_worktree(repo, "feat")
    run(repo, "worktree", "lock", *lock_args, str(wt.path))
    locked = {w.path: w for w in linked_worktrees(repo)}[wt.path]
    assert locked.locked and why_kept(locked) == "it is locked"


def test_linked_worktrees_leaves_out_the_main_checkout(repo):  # pralph-specs-029
    assert linked_worktrees(repo) == []
    add_worktree(repo, "one")
    add_worktree(repo, "two")
    assert sorted(w.path.name for w in linked_worktrees(repo)) == ["one", "two"]


def test_linked_worktrees_from_inside_a_worktree_leaves_out_that_worktree(repo):  # pralph-specs-029
    one = add_worktree(repo, "one")
    two = add_worktree(repo, "two")
    found = linked_worktrees(one.path)
    assert [w.path for w in found] == [two.path]
    assert found[0].repo == repo.resolve()


def test_a_sibling_is_judged_against_the_main_checkout_not_the_caller(repo):  # pralph-specs-029
    one = add_worktree(repo, "one")
    commit(one.path, "a.txt", "a\n", "work in one")
    sibling_path = repo.parent / "sibling"
    run(repo, "worktree", "add", "-q", "-b", "sibling", str(sibling_path), "one")  # clean, at one's HEAD
    sibling = {w.path: w for w in linked_worktrees(one.path)}[sibling_path.resolve()]
    assert why_kept(sibling) == "it holds commits that are not in main"


def test_linked_worktrees_of_a_non_repository_is_empty(tmp_path):  # pralph-specs-029
    assert linked_worktrees(tmp_path) == []


def test_a_worktree_that_git_cannot_read_is_kept_with_the_reason(repo, tmp_path):  # pralph-specs-028
    gone = Worktree(tmp_path / "missing", repo)
    assert why_kept(gone) == f"{tmp_path / 'missing'} is not a directory"


def test_git_raises_giterror_with_the_command_that_failed(tmp_path):
    with pytest.raises(GitError, match="git rev-parse HEAD failed: fatal: not a git repository"):
        git(tmp_path, "rev-parse", "HEAD")


def test_linked_worktrees_from_a_subfolder_of_a_worktree_leaves_out_that_worktree(repo):  # pralph-specs-029
    one = add_worktree(repo, "one")
    two = add_worktree(repo, "two")
    (one.path / "sub").mkdir()
    assert [w.path for w in linked_worktrees(one.path / "sub")] == [two.path]


def test_linked_worktrees_of_a_bare_repository_lists_them_all(tmp_path):  # pralph-specs-029
    bare = tmp_path / "bare.git"
    run(tmp_path, "init", "-q", "--bare", str(bare))
    seed = tmp_path / "seed"
    run(tmp_path, "init", "-q", str(seed))
    commit(seed, "base.txt", "x\n", "base")
    run(seed, "push", "-q", str(bare), "HEAD:refs/heads/main")
    one, two = tmp_path / "one", tmp_path / "two"
    run(bare, "worktree", "add", "-q", str(one), "main")
    run(bare, "worktree", "add", "-q", "-b", "two", str(two), "main")
    assert sorted(w.path.name for w in linked_worktrees(bare)) == ["one", "two"]


def test_the_worktrees_command_lists_each_worktree_with_its_verdict(repo):  # pralph-specs-031
    clean = add_worktree(repo, "clean")
    dirty = add_worktree(repo, "dirty")
    (dirty.path / "new.txt").write_text("x\n")
    result = CliRunner().invoke(main, ["--project-dir", str(repo), "worktrees"])
    verdicts = dict(line.split(": ", 1) for line in result.output.splitlines())
    assert result.exit_code == 0
    assert verdicts[str(clean.path)] == "removable"
    assert verdicts[str(dirty.path)] == "kept, it holds uncommitted or untracked files"


def test_the_worktrees_command_says_so_when_there_are_none(repo, tmp_path):  # pralph-specs-031
    for project in (repo, tmp_path / "not-a-repo"):
        project.mkdir(exist_ok=True)
        result = CliRunner().invoke(main, ["--project-dir", str(project), "worktrees"])
        assert result.exit_code == 0 and result.output.strip() == "No linked worktrees."
