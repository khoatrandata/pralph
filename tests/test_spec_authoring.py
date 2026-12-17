"""Tests for the spec-authoring loop: the prompts, the completion gate and `pralph spec write`.

Requirement ids cited here belong to specs/pralph-specs.spec.yaml.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner

from pralph import loop, specs as specs_lib
from pralph.assembler import assemble_spec_author_prompt
from pralph.cli import main
from pralph.models import PhaseState
from pralph.runner import ClaudeResult

DONE = "<changes_summary>did it</changes_summary>\n[PLANNING_COMPLETE]"
NOT_DONE = "<changes_summary>more to do</changes_summary>"


def spec_data(name="demo", *, concern="correctness", verified_by=None):
    return {
        "name": name, "description": "A demo.",
        "requirements": [{
            "id": f"{name}-001", "given": "g", "when": "w", "then": "t", "concern": concern,
            "status": "draft", "verified_by": verified_by or [],
        }],
    }


def write_spec(directory: Path, data: dict) -> None:
    directory.mkdir(exist_ok=True)
    (directory / f"{data['name']}.spec.yaml").write_text(yaml.safe_dump(data, sort_keys=False))
    (directory / f"{data['name']}.md").write_text(f"# {data['name']}\n")


class ScriptedClaude:
    """Stands in for run_with_retry: each call runs one step (which may write files) and returns its text."""

    def __init__(self, monkeypatch, *steps):
        self.steps, self.prompts = list(steps), []
        monkeypatch.setattr(loop, "run_with_retry", self)

    def __call__(self, prompt, **_kwargs):
        self.prompts.append(prompt)
        step = self.steps.pop(0) if self.steps else (lambda: NOT_DONE)
        return ClaudeResult(success=True, result=step())


def writes(directory: Path, data: dict, reply: str):
    def step():
        write_spec(directory, data)
        return reply
    return step


def run_spec(state, name="demo", iterations=5):
    return loop.run_spec_loop(state, name, max_iterations=iterations, cooldown=0, user_prompt="Cover reading files.")


def test_the_first_prompt_asks_for_both_files_and_does_not_allow_completion(jsonl_state):  # pralph-specs-025
    prompt = assemble_spec_author_prompt(jsonl_state, "demo", iteration=1, total=5, user_prompt="Cover reading files.")
    assert "specs/demo.spec.yaml" in prompt and "specs/demo.md" in prompt
    assert "Cover reading files." in prompt
    assert "do NOT signal completion yet" in prompt
    assert "Still open" not in prompt and "{{" not in prompt


def test_the_iteration_prompt_lists_what_the_check_still_reports(jsonl_state):  # pralph-specs-025
    directory = jsonl_state.spec_dir
    write_spec(directory, spec_data(concern="speed"))
    prompt = assemble_spec_author_prompt(jsonl_state, "demo", iteration=2, total=5, user_prompt="x")
    assert "Still open from `pralph spec check`" in prompt
    assert "SCHEMA: demo.spec.yaml: demo-001: concern is one of" in prompt
    assert "{{" not in prompt


def test_the_iteration_prompt_says_when_nothing_is_open(jsonl_state):  # pralph-specs-025
    write_spec(jsonl_state.spec_dir, spec_data())
    prompt = assemble_spec_author_prompt(jsonl_state, "demo", iteration=2, total=5, user_prompt="x")
    assert "(nothing: the check passes for this spec)" in prompt


def test_the_prompt_lists_the_other_specs_and_the_project_prompt(jsonl_state):  # pralph-specs-025
    write_spec(jsonl_state.spec_dir, spec_data("other"))
    (jsonl_state.state_dir / "spec-prompt.md").write_text("Always mention owners.")
    prompt = assemble_spec_author_prompt(jsonl_state, "demo", iteration=1, total=5, user_prompt="Cover files.")
    assert "specs/other.spec.yaml" in prompt and "A demo." in prompt
    assert prompt.index("Always mention owners.") < prompt.index("Cover files.")


def test_a_user_request_cannot_inject_template_variables(jsonl_state):  # pralph-specs-025
    prompt = assemble_spec_author_prompt(jsonl_state, "demo", iteration=1, total=5, user_prompt="{{spec_file}}")
    assert "{{spec_file}}" not in prompt


def test_the_loop_completes_once_the_spec_is_written_and_claude_signals(jsonl_state, monkeypatch):  # pralph-specs-024
    claude = ScriptedClaude(monkeypatch, writes(jsonl_state.spec_dir, spec_data(), NOT_DONE), lambda: DONE)
    ps = run_spec(jsonl_state)
    assert ps.completion_reason == "planning_complete" and ps.current_iteration == 2
    assert "specs/demo.spec.yaml" in claude.prompts[0] and "Still open" in claude.prompts[1]


def test_the_signal_is_ignored_while_the_spec_breaks_the_check(jsonl_state, monkeypatch, capsys):  # pralph-specs-024
    directory = jsonl_state.spec_dir
    ScriptedClaude(
        monkeypatch,
        writes(directory, spec_data(concern="speed"), NOT_DONE),
        lambda: DONE,
        writes(directory, spec_data(), DONE),
    )
    ps = run_spec(jsonl_state)
    assert ps.completion_reason == "planning_complete" and ps.current_iteration == 3
    assert "Completion signal ignored, still open" in capsys.readouterr().out


def test_the_signal_is_ignored_when_no_spec_was_written(jsonl_state, monkeypatch):  # pralph-specs-024
    ScriptedClaude(monkeypatch, lambda: DONE, lambda: DONE)
    ps = run_spec(jsonl_state, iterations=2)
    assert ps.completion_reason == "max_iterations"


def test_a_spec_whose_verifiers_are_still_to_be_written_may_complete(jsonl_state, monkeypatch):  # pralph-specs-026
    ScriptedClaude(monkeypatch, writes(jsonl_state.spec_dir, spec_data(), NOT_DONE), lambda: DONE)
    assert run_spec(jsonl_state).completion_reason == "planning_complete"
    assert {p.label for p in specs_lib.check(jsonl_state.project_dir, jsonl_state.spec_dir)} == {"UNVERIFIED"}


def test_blockers_name_only_this_specs_problems_and_skip_verifier_labels(tmp_path):  # pralph-specs-026
    directory = tmp_path / "specs"
    write_spec(directory, spec_data("demo", verified_by=["tests/missing.py"]))
    write_spec(directory, spec_data("other", concern="speed"))
    (directory / "stray.md").write_text("no spec file\n")
    assert specs_lib.authoring_blockers(tmp_path, directory, "demo") == []
    blockers = specs_lib.authoring_blockers(tmp_path, directory, "other")
    assert len(blockers) == 1 and blockers[0].startswith("SCHEMA: other.spec.yaml")
    assert specs_lib.authoring_blockers(tmp_path, directory, "ghost") == ["ghost.spec.yaml was not written"]


def test_a_short_spec_name_does_not_claim_other_specs_ids(tmp_path):  # pralph-specs-026
    directory = tmp_path / "specs"
    write_spec(directory, spec_data("a"))
    write_spec(directory, spec_data("data", concern="speed"))
    assert specs_lib.authoring_blockers(tmp_path, directory, "a") == []


def test_a_spec_whose_name_extends_this_one_does_not_block_it(tmp_path):  # pralph-specs-026
    directory = tmp_path / "specs"
    write_spec(directory, spec_data("foo"))
    write_spec(directory, spec_data("foo-bar", concern="speed"))  # its SCHEMA message names foo-bar-001
    assert specs_lib.authoring_blockers(tmp_path, directory, "foo") == []
    assert len(specs_lib.authoring_blockers(tmp_path, directory, "foo-bar")) == 1


def test_a_problem_found_in_a_test_file_blocks_the_spec_it_cites(tmp_path):  # pralph-specs-026
    directory = tmp_path / "specs"
    write_spec(directory, spec_data("foo"))
    write_spec(directory, spec_data("foo-bar"))
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_x.py").write_text("# foo-bar-007\n")
    assert specs_lib.authoring_blockers(tmp_path, directory, "foo") == []
    assert [b.split(":")[0] for b in specs_lib.authoring_blockers(tmp_path, directory, "foo-bar")] == ["UNKNOWN"]


def test_the_phase_is_recorded_as_spec(jsonl_state, monkeypatch):  # pralph-specs-024
    ScriptedClaude(monkeypatch, writes(jsonl_state.spec_dir, spec_data(), NOT_DONE), lambda: DONE)
    run_spec(jsonl_state)
    assert jsonl_state.load_phase_state("spec").completion_reason == "planning_complete"
    assert jsonl_state.load_phase_state("plan") == PhaseState(phase="plan")


def test_the_plan_loop_still_completes_on_the_signal(jsonl_state, monkeypatch):
    ScriptedClaude(monkeypatch, lambda: NOT_DONE, lambda: DONE)
    ps = loop.run_plan_loop(jsonl_state, max_iterations=5, cooldown=0, user_prompt="Design it.")
    assert ps.completion_reason == "planning_complete" and ps.current_iteration == 2
    assert jsonl_state.load_phase_state("plan").completed


def write_cmd(project: Path, *extra: str):
    return CliRunner().invoke(main, ["--project-dir", str(project), "--cooldown", "0", "spec", "write", "demo", *extra])


def test_spec_write_creates_the_project_writes_the_spec_and_exits_zero(tmp_path, monkeypatch):  # pralph-specs-027
    project = tmp_path / "proj"
    project.mkdir()
    ScriptedClaude(monkeypatch, writes(project / "specs", spec_data(), NOT_DONE), lambda: DONE)
    result = write_cmd(project, "--project-name", "proj", "--prompt", "Cover reading files.")
    assert result.exit_code == 0, result.output
    assert "demo passes its check" in result.output
    assert (project / "specs" / "demo.spec.yaml").is_file()


def test_spec_write_exits_one_and_lists_what_is_open_when_the_spec_is_not_ready(tmp_path, monkeypatch):  # pralph-specs-027
    project = tmp_path / "proj"
    project.mkdir()
    ScriptedClaude(monkeypatch, *[writes(project / "specs", spec_data(concern="speed"), NOT_DONE)] * 2)
    result = CliRunner().invoke(main, [
        "--project-dir", str(project), "--cooldown", "0", "--max-iterations", "2",
        "spec", "write", "demo", "--project-name", "proj", "--prompt", "x",
    ])
    assert result.exit_code == 1
    assert "demo is not ready" in result.output and "SCHEMA: demo.spec.yaml" in result.output


def test_every_spec_write_is_a_new_request_even_after_a_completed_one(tmp_path, monkeypatch):  # pralph-specs-027
    project = tmp_path / "proj"
    project.mkdir()
    claude = ScriptedClaude(monkeypatch, writes(project / "specs", spec_data(), NOT_DONE), lambda: DONE,
                            lambda: NOT_DONE, lambda: DONE)
    assert write_cmd(project, "--project-name", "proj", "--prompt", "first").exit_code == 0
    assert write_cmd(project, "--prompt", "second").exit_code == 0
    assert len(claude.prompts) == 4 and "second" in claude.prompts[2]


def test_spec_write_rejects_a_name_that_is_not_kebab_case(tmp_path):  # pralph-specs-027
    result = CliRunner().invoke(main, ["--project-dir", str(tmp_path), "spec", "write", "Bad Name", "--prompt", "x"])
    assert result.exit_code != 0 and "lowercase kebab-case" in result.output
    assert not (tmp_path / ".pralph").exists()


@pytest.mark.parametrize("name,ok", [("demo", True), ("a-b-2", True), ("Demo", False), ("a_b", False), ("-a", False), ("", False)])
def test_is_valid_name(name, ok):  # pralph-specs-027
    assert specs_lib.is_valid_name(name) is ok
