"""Tests for the spec system: loading, the check, reading and scaffolding.

Requirement ids that these tests cite belong to specs/pralph-specs.spec.yaml.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner

from pralph import specs as specs_lib
from pralph.cli import main


def write_spec(root: Path, name: str = "demo", *, requirements=None, decisions=None, extra=None, prose=True) -> Path:
    directory = root / "specs"
    directory.mkdir(exist_ok=True)
    data = {
        "name": name,
        "description": "A demo spec.",
        "requirements": requirements if requirements is not None else [],
        "decisions": decisions or [],
        **(extra or {}),
    }
    path = directory / f"{name}.spec.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False))
    if prose:
        (directory / f"{name}.md").write_text(f"# {name}\n")
    return path


def req(rid="demo-001", **over):
    base = {
        "id": rid, "given": "a file", "when": "it is read", "then": "its text is returned",
        "concern": "correctness", "blast_radius": "low", "verified_by": ["tests/test_demo.py"], "status": "confirmed",
    }
    return {**base, **over}


def write_test(root: Path, text: str = "# demo-001\n") -> None:
    (root / "tests").mkdir(exist_ok=True)
    (root / "tests" / "test_demo.py").write_text(text)


def labels(root: Path) -> list[str]:
    return [p.label for p in specs_lib.check(root, root / "specs")]


def test_a_sound_spec_has_no_problems(tmp_path):  # pralph-specs-001
    write_test(tmp_path)
    write_spec(tmp_path, requirements=[req()])
    assert specs_lib.check(tmp_path, tmp_path / "specs") == []


def test_a_requirement_with_a_wrong_shape_fails_schema(tmp_path):  # pralph-specs-002
    write_test(tmp_path)
    write_spec(tmp_path, requirements=[req(concern="speed", status="done")])
    problems = specs_lib.check(tmp_path, tmp_path / "specs")
    assert {p.label for p in problems} == {"SCHEMA"}
    assert any("concern" in p.message for p in problems) and any("status" in p.message for p in problems)


def test_a_name_that_is_not_the_file_stem_fails_schema(tmp_path):  # pralph-specs-002
    path = write_spec(tmp_path, requirements=[])
    path.write_text(path.read_text().replace("name: demo", "name: other"))
    assert labels(tmp_path) == ["SCHEMA"]


def test_a_spec_and_its_prose_come_in_a_pair(tmp_path):  # pralph-specs-003
    write_spec(tmp_path, prose=False)
    (tmp_path / "specs" / "lonely.md").write_text("# lonely\n")
    problems = specs_lib.check(tmp_path, tmp_path / "specs")
    assert [p.label for p in problems] == ["PAIR", "PAIR"]
    assert any("no demo.md" in p.message for p in problems)
    assert any("no lonely.spec.yaml" in p.message for p in problems)


def test_prose_with_frontmatter_fails_pair(tmp_path):  # pralph-specs-003
    write_spec(tmp_path)
    (tmp_path / "specs" / "demo.md").write_text("---\nx: 1\n---\n")
    assert labels(tmp_path) == ["PAIR"]


def test_ids_carry_the_spec_name_and_are_unique(tmp_path):  # pralph-specs-004
    write_test(tmp_path, "# demo-001 other-002\n")
    write_spec(tmp_path, requirements=[req("other-002"), req("demo-001"), req("demo-001")])
    assert labels(tmp_path).count("REQUIREMENT") == 2


def test_a_live_requirement_without_a_verifier_is_unverified(tmp_path):  # pralph-specs-005
    write_spec(tmp_path, requirements=[req(verified_by=[])])
    assert labels(tmp_path) == ["UNVERIFIED"]


def test_a_retired_requirement_needs_no_verifier(tmp_path):  # pralph-specs-005
    write_spec(tmp_path, requirements=[req(verified_by=[], status="retired")])
    assert labels(tmp_path) == []


def test_a_verifier_must_exist_and_contain_the_id(tmp_path):  # pralph-specs-006
    write_test(tmp_path, "# nothing here\n")
    write_spec(tmp_path, requirements=[req(), req("demo-002", verified_by=["tests/missing.py::test_x"])])
    problems = specs_lib.check(tmp_path, tmp_path / "specs")
    assert [p.label for p in problems] == ["VERIFIER", "VERIFIER"]
    assert any("does not contain demo-001" in p.message for p in problems)
    assert any("no file in the project" in p.message for p in problems)


def test_a_verifier_may_name_a_test_with_double_colon(tmp_path):  # pralph-specs-006
    write_test(tmp_path)
    write_spec(tmp_path, requirements=[req(verified_by=["tests/test_demo.py::test_x"])])
    assert labels(tmp_path) == []


def test_a_verifier_may_not_leave_the_project(tmp_path):  # pralph-specs-006
    write_spec(tmp_path, requirements=[req(verified_by=["../outside.py"])])
    assert labels(tmp_path) == ["VERIFIER"]


@pytest.mark.parametrize("then,ok", [
    ("it answers within 200 ms", True), ("at most 5% of calls fail", True), ("a run costs under $5", True),
    ("it retries 3 times", True), ("it answers fast", False), ("it uses 5 msgs", False),
])
def test_a_performance_requirement_states_a_number_with_a_unit(tmp_path, then, ok):  # pralph-specs-007
    write_test(tmp_path)
    write_spec(tmp_path, requirements=[req(concern="performance", then=then)])
    assert labels(tmp_path) == ([] if ok else ["CONCERN"])


def test_a_clause_over_300_characters_fails_length(tmp_path):  # pralph-specs-008
    write_test(tmp_path)
    write_spec(tmp_path, requirements=[req(then="x" * 301)])
    assert labels(tmp_path) == ["LENGTH"]


def test_a_decision_may_only_name_known_requirements(tmp_path):  # pralph-specs-009
    write_test(tmp_path)
    decision = {"id": "demo-D01", "status": "draft", "concerns": ["cost"], "choice": "x", "requirements": ["demo-001", "demo-099"]}
    write_spec(tmp_path, requirements=[req()], decisions=[decision])
    problems = specs_lib.check(tmp_path, tmp_path / "specs")
    assert [(p.label, "demo-099" in p.message) for p in problems] == [("UNKNOWN", True)]


def test_a_decision_id_has_the_spec_name_and_a_d(tmp_path):  # pralph-specs-009
    decision = {"id": "demo-007", "status": "draft", "concerns": ["cost"], "choice": "x"}
    write_spec(tmp_path, decisions=[decision])
    assert labels(tmp_path) == ["REQUIREMENT"]


def test_a_test_that_cites_an_unlisted_id_fails_unknown(tmp_path):  # pralph-specs-010
    write_test(tmp_path, "# demo-001 and demo-042\n")
    write_spec(tmp_path, requirements=[req()])
    problems = specs_lib.check(tmp_path, tmp_path / "specs")
    assert [(p.label, "demo-042" in p.message) for p in problems] == [("UNKNOWN", True)]


def test_a_parent_must_exist_and_may_not_loop(tmp_path):  # pralph-specs-011
    write_spec(tmp_path, "a", extra={"parent": "b"})
    write_spec(tmp_path, "b", extra={"parent": "a"})
    write_spec(tmp_path, "c", extra={"parent": "nobody"})
    problems = [p for p in specs_lib.check(tmp_path, tmp_path / "specs") if p.label == "PARENT"]
    assert len(problems) == 3
    assert any("own ancestor" in p.message for p in problems) and any("nobody" in p.message for p in problems)


def test_paths_must_exist_inside_the_project(tmp_path):  # pralph-specs-012
    (tmp_path / "src").mkdir()
    write_spec(tmp_path, extra={"paths": ["src", "gone", "../x", "/abs"]})
    assert labels(tmp_path) == ["PATHS", "PATHS", "PATHS"]


def test_requirement_state_follows_the_verifier(tmp_path):  # pralph-specs-013
    write_test(tmp_path)
    write_spec(tmp_path, requirements=[req(), req("demo-002"), req("demo-003", verified_by=[]), req("demo-004", status="retired")])
    spec = specs_lib.load_specs(tmp_path / "specs")[0][0]
    states = [specs_lib.requirement_state(tmp_path, r) for r in spec.requirements]
    assert states == ["verified", "failing", "unverified", "retired"]


def test_requirements_for_story_keeps_the_cited_order_and_skips_unknown(tmp_path):  # pralph-specs-014
    write_spec(tmp_path, requirements=[req(), req("demo-002")])
    specs = specs_lib.load_specs(tmp_path / "specs")[0]
    found = specs_lib.requirements_for_story(specs, ["demo-002", "nope-001", "demo-001"])
    assert [r.id for _, r in found] == ["demo-002", "demo-001"]


def git(root: Path, *args: str) -> None:
    author = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    subprocess.run(["git", "-c", "commit.gpgsign=false", *args], cwd=root, check=True, capture_output=True, env={**os.environ, **author})


def test_a_spec_is_stale_when_its_paths_change_after_it(tmp_path):  # pralph-specs-015
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("1\n")
    write_spec(tmp_path, extra={"paths": ["src"]})
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "spec and code")
    specs = specs_lib.load_specs(tmp_path / "specs")[0]
    assert specs_lib.stale(tmp_path, specs) == []
    (tmp_path / "src" / "a.py").write_text("2\n")
    git(tmp_path, "commit", "-q", "-am", "change the code")
    found = specs_lib.stale(tmp_path, specs)
    assert [(s.spec.name, len(s.commits)) for s in found] == [("demo", 1)]
    assert "change the code" in found[0].commits[0]


def test_scaffold_writes_a_pair_that_checks_except_for_its_verifier(tmp_path):  # pralph-specs-016
    written = specs_lib.scaffold(tmp_path / "specs", "my-area")
    assert [p.name for p in written] == ["my-area.spec.yaml", "my-area.md"]
    assert labels(tmp_path) == ["VERIFIER"]
    with pytest.raises(ValueError):
        specs_lib.scaffold(tmp_path / "specs", "my-area")
    with pytest.raises(ValueError):
        specs_lib.scaffold(tmp_path / "specs", "Bad Name")


def test_spec_check_exits_non_zero_on_a_problem_and_zero_when_clean(tmp_path):  # pralph-specs-017
    write_spec(tmp_path, requirements=[req()])
    runner = CliRunner()
    bad = runner.invoke(main, ["--project-dir", str(tmp_path), "spec", "check"])
    assert bad.exit_code == 1 and "VERIFIER" in bad.output
    write_test(tmp_path)
    good = runner.invoke(main, ["--project-dir", str(tmp_path), "spec", "check"])
    assert good.exit_code == 0 and "Specs hold" in good.output


def test_a_verifier_must_cite_the_whole_id(tmp_path):  # pralph-specs-006
    write_test(tmp_path, "# demo-0012 and x-demo-001 and demo-001-extra\n")
    write_spec(tmp_path, requirements=[req()])
    problems = specs_lib.check(tmp_path, tmp_path / "specs")
    assert sorted(p.label for p in problems) == ["UNKNOWN", "VERIFIER"]  # demo-0012 is also a cited id the spec lacks
    assert any("does not contain demo-001" in p.message for p in problems)
    spec = specs_lib.load_specs(tmp_path / "specs")[0][0]
    assert specs_lib.requirement_state(tmp_path, spec.requirements[0]) == "failing"


@pytest.mark.parametrize("cited", ["# demo-001", "(demo-001)", "demo-001.", "'demo-001'", "demo-001\n"])
def test_a_whole_id_in_any_ordinary_context_counts(tmp_path, cited):  # pralph-specs-006
    write_test(tmp_path, f"{cited}\n")
    write_spec(tmp_path, requirements=[req()])
    assert labels(tmp_path) == []


@pytest.mark.parametrize("key", ["requirements", "decisions", "paths"])
def test_a_scalar_where_a_list_belongs_is_a_schema_problem_not_a_crash(tmp_path, key):  # pralph-specs-002
    path = write_spec(tmp_path)
    data = yaml.safe_load(path.read_text())
    data[key] = 5
    path.write_text(yaml.safe_dump(data))
    problems = specs_lib.check(tmp_path, tmp_path / "specs")
    assert [(p.label, p.message) for p in problems] == [("SCHEMA", f"{key}: a list")]


def test_an_id_cited_many_times_is_reported_once(tmp_path):  # pralph-specs-010
    write_test(tmp_path, "# demo-001\n# demo-042 demo-042 demo-042\n")
    write_spec(tmp_path, requirements=[req()])
    assert labels(tmp_path) == ["UNKNOWN"]


def test_a_parent_loop_above_a_spec_names_the_loop_not_the_spec(tmp_path):  # pralph-specs-011
    write_spec(tmp_path, "a", extra={"parent": "b"})
    write_spec(tmp_path, "b", extra={"parent": "c"})
    write_spec(tmp_path, "c", extra={"parent": "b"})
    messages = {p.where: p.message for p in specs_lib.check(tmp_path, tmp_path / "specs") if p.label == "PARENT"}
    assert messages["a.spec.yaml"] == "a has a parent chain that loops at b"
    assert messages["b.spec.yaml"] == "b is its own ancestor"
    assert messages["c.spec.yaml"] == "c is its own ancestor"


def test_prose_that_cannot_be_read_is_a_pair_problem(tmp_path):  # pralph-specs-003
    write_spec(tmp_path, prose=False)
    (tmp_path / "specs" / "demo.md").mkdir()  # a directory cannot be read as prose
    problems = specs_lib.check(tmp_path, tmp_path / "specs")
    assert [(p.label, p.where) for p in problems] == [("PAIR", "demo.md")]
    assert "cannot be read" in problems[0].message


@pytest.mark.parametrize("name", ["yes", "no", "on", "off", "null", "true", "123", "1e3"])
def test_scaffold_writes_names_that_yaml_would_read_as_other_types(tmp_path, name):  # pralph-specs-016
    specs_lib.scaffold(tmp_path / "specs", name)
    assert labels(tmp_path) == ["VERIFIER"]
    assert specs_lib.load_specs(tmp_path / "specs")[0][0].name == name


def test_state_spec_dir_follows_the_config_and_stays_inside_the_project(jsonl_state):  # pralph-specs-030
    config = jsonl_state.state_dir / "config.json"
    assert jsonl_state.spec_dir == jsonl_state.project_dir / "specs"
    config.write_text(json.dumps({"spec_dir": "docs/specs"}))
    assert jsonl_state.spec_dir == jsonl_state.project_dir / "docs" / "specs"
    for outside in ("../elsewhere", str(jsonl_state.project_dir.parent / "elsewhere"), "docs/../../x"):
        config.write_text(json.dumps({"spec_dir": outside}))
        assert jsonl_state.spec_dir == jsonl_state.project_dir / "specs", outside
    for unusable in ("", "  ", 7, None):
        config.write_text(json.dumps({"spec_dir": unusable}))
        assert jsonl_state.spec_dir == jsonl_state.project_dir / "specs", unusable


def test_an_id_followed_by_more_name_is_no_citation(tmp_path):  # pralph-specs-010
    write_test(tmp_path, "# demo-001 demo-042-extra x-demo-042\n")
    write_spec(tmp_path, requirements=[req()])
    assert labels(tmp_path) == []


def test_the_project_root_is_no_spec_folder(tmp_path):  # pralph-specs-030
    assert specs_lib.spec_dir(tmp_path, ".") == tmp_path.resolve() / "specs"
    assert specs_lib.spec_dir(tmp_path, "docs/..") == tmp_path.resolve() / "specs"


def test_spec_list_shows_each_spec_and_each_live_requirement_with_its_state(tmp_path):  # pralph-specs-032
    write_test(tmp_path)
    write_spec(tmp_path, requirements=[req(), req("demo-002", verified_by=[]), req("demo-003", status="retired")])
    runner = CliRunner()
    overview = runner.invoke(main, ["--project-dir", str(tmp_path), "spec", "list"])
    assert overview.output.strip() == "demo: 2 requirements, 0 decisions — A demo spec."
    live = runner.invoke(main, ["--project-dir", str(tmp_path), "spec", "list", "demo"]).output
    assert "[verified] demo-001" in live and "[unverified] demo-002" in live and "demo-003" not in live
    everything = runner.invoke(main, ["--project-dir", str(tmp_path), "spec", "list", "demo", "--all"]).output
    assert "[retired] demo-003" in everything
    unknown = runner.invoke(main, ["--project-dir", str(tmp_path), "spec", "list", "ghost"])
    assert unknown.exit_code == 1 and "no spec named ghost" in unknown.output


def test_spec_check_json_prints_every_problem_and_exits_one(tmp_path):  # pralph-specs-032
    write_spec(tmp_path, requirements=[req()])
    result = CliRunner().invoke(main, ["--project-dir", str(tmp_path), "spec", "check", "--json"])
    problems = json.loads(result.output)
    assert result.exit_code == 1
    assert [p["label"] for p in problems] == ["VERIFIER"]
    assert set(problems[0]) == {"label", "where", "message"}
