"""Tests for the spec sections of the stories, implement and review prompts, and `pralph spec uncovered`.

Requirement ids cited here belong to specs/pralph-specs.spec.yaml.
"""

from __future__ import annotations

import yaml
from click.testing import CliRunner

from pralph import specs as specs_lib
from pralph.assembler import assemble_implement_prompt, assemble_review_prompt, assemble_stories_prompt
from pralph.cli import main
from pralph.models import Story


def write_spec(project, requirements, name="demo"):
    directory = project / "specs"
    directory.mkdir(exist_ok=True)
    reqs = [
        {"id": rid, "given": "g", "when": "w", "then": then, "concern": "correctness", "status": status,
         "verified_by": ["tests/test_demo.py"]}
        for rid, then, status in requirements
    ]
    (directory / f"{name}.spec.yaml").write_text(yaml.safe_dump({"name": name, "description": "d", "requirements": reqs}))
    (directory / f"{name}.md").write_text(f"# {name}\n")


def add_story(state, sid="S-001", requirements=None):
    meta = {"requirements": requirements} if requirements is not None else {}
    state.append_stories([Story(id=sid, title="Do it", content="Build it", metadata=meta)])
    return next(s for s in state.load_stories() if s.id == sid)


def test_a_story_that_cites_requirements_gets_their_text_and_the_rules_to_implement(jsonl_state):  # pralph-specs-018
    write_spec(jsonl_state.project_dir, [("demo-001", "the file is read back", "confirmed")])
    story = add_story(jsonl_state, requirements=["demo-001"])
    prompt = assemble_implement_prompt(jsonl_state, story)
    assert "## Specification" in prompt
    assert "demo-001" in prompt and "the file is read back" in prompt
    assert "Run `pralph spec check` before you commit" in prompt


def test_a_story_that_cites_nothing_gets_no_spec_section(jsonl_state):  # pralph-specs-018
    write_spec(jsonl_state.project_dir, [("demo-001", "then", "confirmed")])
    story = add_story(jsonl_state)
    assert "## Specification" not in assemble_implement_prompt(jsonl_state, story)
    assert "Specification Conformance" not in assemble_review_prompt(jsonl_state, story)


def test_the_review_prompt_carries_the_requirements_and_the_conformance_rules(jsonl_state):  # pralph-specs-019
    write_spec(jsonl_state.project_dir, [("demo-001", "the file is read back", "confirmed")])
    story = add_story(jsonl_state, requirements=["demo-001"])
    prompt = assemble_review_prompt(jsonl_state, story)
    assert "## Specification Conformance" in prompt
    assert "the file is read back" in prompt
    assert "no verifier asserts its `then` clause" in prompt
    assert "added as `confirmed` instead of `draft`" in prompt


def test_the_review_section_follows_the_project_review_guidelines(jsonl_state):  # pralph-specs-019
    write_spec(jsonl_state.project_dir, [("demo-001", "then", "confirmed")])
    (jsonl_state.state_dir / "review-prompt.md").write_text("Mind the naming.")
    story = add_story(jsonl_state, requirements=["demo-001"])
    prompt = assemble_review_prompt(jsonl_state, story)
    assert prompt.index("Mind the naming.") < prompt.index("## Specification Conformance")


def test_the_stories_prompt_lists_requirements_no_story_cites_yet(jsonl_state):  # pralph-specs-020
    write_spec(jsonl_state.project_dir, [
        ("demo-001", "covered thing", "confirmed"), ("demo-002", "open thing", "draft"), ("demo-003", "gone thing", "retired"),
    ])
    add_story(jsonl_state, requirements=["demo-001"])
    jsonl_state.design_doc_path.parent.mkdir(parents=True, exist_ok=True)
    jsonl_state.design_doc_path.write_text("design")
    prompt = assemble_stories_prompt(jsonl_state)
    assert "demo-002: open thing" in prompt
    assert "demo-001: covered thing" not in prompt and "gone thing" not in prompt
    assert '"requirements": ["<id>"]' in prompt


def test_the_stories_prompt_has_no_spec_section_without_live_requirements(jsonl_state):  # pralph-specs-020
    jsonl_state.design_doc_path.parent.mkdir(parents=True, exist_ok=True)
    jsonl_state.design_doc_path.write_text("design")
    assert "## Specs" not in assemble_stories_prompt(jsonl_state)
    write_spec(jsonl_state.project_dir, [("demo-001", "then", "retired")])
    assert "## Specs" not in assemble_stories_prompt(jsonl_state)


def test_a_cited_id_that_no_spec_has_is_named_in_the_prompt(jsonl_state):  # pralph-specs-021
    write_spec(jsonl_state.project_dir, [("demo-001", "then", "confirmed")])
    story = add_story(jsonl_state, requirements=["demo-001", "demo-099"])
    prompt = assemble_implement_prompt(jsonl_state, story)
    assert "demo-099: named by this story but in no spec" in prompt


def test_a_story_that_cites_only_unknown_ids_still_gets_the_note(jsonl_state):  # pralph-specs-021
    story = add_story(jsonl_state, requirements=["gone-001"])
    assert "gone-001: named by this story but in no spec" in assemble_implement_prompt(jsonl_state, story)


def test_spec_uncovered_lists_requirements_no_story_cites_and_exits_one(jsonl_state):  # pralph-specs-022
    write_spec(jsonl_state.project_dir, [("demo-001", "first", "confirmed"), ("demo-002", "second", "draft")])
    add_story(jsonl_state, requirements=["demo-001"])
    runner = CliRunner()
    args = ["--project-dir", str(jsonl_state.project_dir), "spec", "uncovered"]
    result = runner.invoke(main, args)
    assert result.exit_code == 1 and "demo-002: second" in result.output and "demo-001" not in result.output
    add_story(jsonl_state, "S-002", requirements=["demo-002"])
    result = runner.invoke(main, args)
    assert result.exit_code == 0 and "Every live requirement has a story" in result.output


def test_cited_ids_reads_only_a_list_of_strings():  # pralph-specs-023
    assert specs_lib.cited_ids({"requirements": ["a-001", " b-002 ", "", 7]}) == ["a-001", "b-002"]
    assert specs_lib.cited_ids({"requirements": "a-001"}) == []
    assert specs_lib.cited_ids({}) == []
