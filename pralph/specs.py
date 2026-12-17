"""Specs in the repo: requirements and decisions, the tests that verify them, and the check that keeps them honest.

Layout (``spec_dir`` in the config, default ``specs/``)::

    specs/<name>.spec.yaml   fields, requirements and decisions
    specs/<name>.md          prose, with no frontmatter

A requirement is ``given`` / ``when`` / ``then`` with a stable id ``<name>-NNN``.
Every live requirement names the tests that verify it in ``verified_by``, and
each of those files contains the id. ``pralph spec check`` fails on a spec that
breaks these rules.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from pralph.gitutil import GitError, git

SPEC_SUFFIX = ".spec.yaml"
STATUSES = ("draft", "confirmed", "retired")
CONCERNS = ("correctness", "reliability", "performance", "freshness", "cost", "security", "privacy", "operability")
BLAST_RADII = ("low", "medium", "high")
QUANTIFIED_CONCERNS = ("performance", "freshness", "cost", "reliability")
MAX_CLAUSE_CHARS = 300

_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_NUMBER_WITH_UNIT_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:ms|s|sec|seconds?|min|minutes?|h|hours?|days?|kb|mb|gb|tokens?|usd|x|times|retries|attempts)(?![a-z])"
    r"|\d+(?:\.\d+)?\s*%"
    r"|\$\s*\d",
    re.IGNORECASE,
)
_CITED_ID_RE = re.compile(r"\b([a-z0-9]+(?:-[a-z0-9]+)*)-(\d{3,})\b")


@dataclass(frozen=True)
class Problem:
    label: str  # SCHEMA, PAIR, REQUIREMENT, VERIFIER, UNVERIFIED, CONCERN, LENGTH, UNKNOWN, PARENT, PATHS
    where: str
    message: str

    def __str__(self) -> str:
        return f"{self.label}: {self.where}: {self.message}"


@dataclass(frozen=True)
class Requirement:
    id: str
    given: str
    when: str
    then: str
    concern: str
    blast_radius: str = "low"
    verified_by: tuple[str, ...] = ()
    status: str = "draft"

    @property
    def live(self) -> bool:
        return self.status != "retired"


@dataclass(frozen=True)
class Decision:
    id: str
    status: str
    concerns: tuple[str, ...]
    choice: str
    constraint: str = ""
    revisit_when: str = ""
    requirements: tuple[str, ...] = ()


@dataclass(frozen=True)
class Spec:
    name: str
    path: Path  # the .spec.yaml file
    description: str = ""
    title: str = ""
    owner: str = ""
    parent: str = ""
    paths: tuple[str, ...] = ()
    requirements: tuple[Requirement, ...] = ()
    decisions: tuple[Decision, ...] = ()

    @property
    def prose_path(self) -> Path:
        return self.path.with_name(self.name + ".md")

    def live_requirements(self) -> list[Requirement]:
        return [r for r in self.requirements if r.live]


def is_valid_name(name: str) -> bool:
    """Whether ``name`` can name a spec: lowercase kebab-case."""
    return _NAME_RE.match(name) is not None


# -- loading --


def spec_dir(project_dir: Path, configured: object = None) -> Path:
    """The folder that holds the specs; a configured path may not leave the project."""
    rel = configured if isinstance(configured, str) and configured.strip() else "specs"
    root = project_dir.resolve()
    target = (root / rel).resolve()
    return target if target == root or root in target.parents else root / "specs"


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _strings(value: object) -> tuple[str, ...]:
    return tuple(v.strip() for v in value if isinstance(v, str) and v.strip()) if isinstance(value, list) else ()


def _schema_problems(data: object) -> list[str]:
    """Shape errors of one parsed ``.spec.yaml``, named by field."""
    if not isinstance(data, dict):
        return ["the file is not a mapping"]
    out: list[str] = []
    if not is_valid_name(_text(data.get("name"))):
        out.append("name: a lowercase kebab-case string")
    if not _text(data.get("description")):
        out.append("description: required")
    for key in ("paths", "requirements", "decisions"):
        if key in data and not isinstance(data[key], list):
            out.append(f"{key}: a list")
    for i, req in enumerate(data.get("requirements") or []):
        if not isinstance(req, dict):
            out.append(f"requirements[{i}]: a mapping")
            continue
        rid = _text(req.get("id")) or f"requirements[{i}]"
        for key in ("id", "given", "when", "then"):
            if not _text(req.get(key)):
                out.append(f"{rid}: {key} is required")
        if req.get("concern") not in CONCERNS:
            out.append(f"{rid}: concern is one of {', '.join(CONCERNS)}")
        if req.get("status") not in STATUSES:
            out.append(f"{rid}: status is one of {', '.join(STATUSES)}")
        if "blast_radius" in req and req["blast_radius"] not in BLAST_RADII:
            out.append(f"{rid}: blast_radius is one of {', '.join(BLAST_RADII)}")
        if "verified_by" in req and not (isinstance(req["verified_by"], list) and all(isinstance(v, str) for v in req["verified_by"])):
            out.append(f"{rid}: verified_by is a list of paths")
    for i, dec in enumerate(data.get("decisions") or []):
        if not isinstance(dec, dict):
            out.append(f"decisions[{i}]: a mapping")
            continue
        did = _text(dec.get("id")) or f"decisions[{i}]"
        for key in ("id", "choice"):
            if not _text(dec.get(key)):
                out.append(f"{did}: {key} is required")
        if dec.get("status") not in STATUSES:
            out.append(f"{did}: status is one of {', '.join(STATUSES)}")
        concerns = dec.get("concerns")
        if not (isinstance(concerns, list) and concerns and all(c in CONCERNS for c in concerns)):
            out.append(f"{did}: concerns is a non-empty list of {', '.join(CONCERNS)}")
    return out


def _build(path: Path, data: dict) -> Spec:
    reqs = tuple(
        Requirement(
            id=_text(r.get("id")), given=_text(r.get("given")), when=_text(r.get("when")), then=_text(r.get("then")),
            concern=r.get("concern", ""), blast_radius=r.get("blast_radius", "low"),
            verified_by=_strings(r.get("verified_by")), status=r.get("status", "draft"),
        )
        for r in data.get("requirements") or []
    )
    decs = tuple(
        Decision(
            id=_text(d.get("id")), status=d.get("status", "draft"), concerns=_strings(d.get("concerns")),
            choice=_text(d.get("choice")), constraint=_text(d.get("constraint")),
            revisit_when=_text(d.get("revisit_when")), requirements=_strings(d.get("requirements")),
        )
        for d in data.get("decisions") or []
    )
    return Spec(
        name=_text(data.get("name")), path=path, description=_text(data.get("description")),
        title=_text(data.get("title")), owner=_text(data.get("owner")), parent=_text(data.get("parent")),
        paths=_strings(data.get("paths")), requirements=reqs, decisions=decs,
    )


def load_specs(directory: Path) -> tuple[list[Spec], list[Problem]]:
    """Every ``*.spec.yaml`` in ``directory`` that parses, and the problems of those that do not."""
    specs: list[Spec] = []
    problems: list[Problem] = []
    if not directory.is_dir():
        return specs, problems
    for path in sorted(directory.glob(f"*{SPEC_SUFFIX}")):
        where = path.name
        try:
            data = yaml.safe_load(path.read_text())
        except (OSError, yaml.YAMLError) as e:
            problems.append(Problem("SCHEMA", where, f"cannot read the file: {e}"))
            continue
        errors = _schema_problems(data)
        if not errors and data["name"] != path.name[: -len(SPEC_SUFFIX)]:
            errors.append(f"name: must be the file stem '{path.name[: -len(SPEC_SUFFIX)]}'")
        if errors:
            problems.extend(Problem("SCHEMA", where, e) for e in errors)
            continue
        specs.append(_build(path, data))
    return specs, problems


def find_spec(specs: list[Spec], name: str) -> Spec | None:
    return next((s for s in specs if s.name == name), None)


# -- the check --


def _verifier_path(entry: str) -> str:
    return entry.split("::", 1)[0].strip()


def _check_pairs(directory: Path) -> list[Problem]:
    out: list[Problem] = []
    stems = {p.name[: -len(SPEC_SUFFIX)] for p in directory.glob(f"*{SPEC_SUFFIX}")}
    prose = {p.stem: p for p in directory.glob("*.md")}
    for stem in sorted(stems - prose.keys()):
        out.append(Problem("PAIR", f"{stem}{SPEC_SUFFIX}", f"no {stem}.md beside it"))
    for stem in sorted(prose.keys() - stems):
        out.append(Problem("PAIR", f"{stem}.md", f"no {stem}{SPEC_SUFFIX} beside it"))
    for stem, path in sorted(prose.items()):
        try:
            if path.read_text().lstrip().startswith("---"):
                out.append(Problem("PAIR", path.name, "the prose opens with frontmatter"))
        except OSError:
            pass
    return out


def _verifier_fault(project_dir: Path, req_id: str, entry: str) -> str | None:
    """Why ``entry`` does not verify ``req_id``, or None when its file exists and cites the id."""
    rel = _verifier_path(entry)
    path = project_dir / rel
    if not rel or Path(rel).is_absolute() or ".." in Path(rel).parts or not path.is_file():
        return f"{entry} is no file in the project"
    try:
        return None if req_id in path.read_text(errors="replace") else f"{rel} does not contain {req_id}"
    except OSError:
        return f"{rel} cannot be read"


def _check_requirement(project_dir: Path, spec: Spec, req: Requirement) -> list[Problem]:
    out: list[Problem] = []
    where = f"{spec.path.name}:{req.id}"
    if not re.fullmatch(rf"{re.escape(spec.name)}-\d{{3,}}", req.id):
        out.append(Problem("REQUIREMENT", where, f"the id must be {spec.name}-NNN"))
    for clause in ("given", "then"):
        size = len(getattr(req, clause))
        if size > MAX_CLAUSE_CHARS:
            out.append(Problem("LENGTH", where, f"{clause} has {size} characters, over {MAX_CLAUSE_CHARS}: split the requirement"))
    if req.concern in QUANTIFIED_CONCERNS and not _NUMBER_WITH_UNIT_RE.search(req.then):
        out.append(Problem("CONCERN", where, f"a {req.concern} requirement states a number with a unit in its then"))
    if not req.live:
        return out
    if not req.verified_by:
        out.append(Problem("UNVERIFIED", where, "a live requirement needs a verifier in verified_by"))
    for entry in req.verified_by:
        fault = _verifier_fault(project_dir, req.id, entry)
        if fault:
            out.append(Problem("VERIFIER", where, fault))
    return out


def _check_spec(project_dir: Path, spec: Spec, specs: list[Spec], known_ids: set[str]) -> list[Problem]:
    out: list[Problem] = []
    seen: set[str] = set()
    for req in spec.requirements:
        if req.id in seen:
            out.append(Problem("REQUIREMENT", f"{spec.path.name}:{req.id}", "the id is used twice"))
        seen.add(req.id)
        out.extend(_check_requirement(project_dir, spec, req))
    for dec in spec.decisions:
        where = f"{spec.path.name}:{dec.id}"
        if not re.fullmatch(rf"{re.escape(spec.name)}-D\d{{2,}}", dec.id):
            out.append(Problem("REQUIREMENT", where, f"the decision id must be {spec.name}-DNN"))
        if dec.id in seen:
            out.append(Problem("REQUIREMENT", where, "the id is used twice"))
        seen.add(dec.id)
        for rid in dec.requirements:
            if rid not in known_ids:
                out.append(Problem("UNKNOWN", where, f"requirements names {rid}, which no spec lists"))
    if spec.parent:
        names = {s.name: s for s in specs}
        if spec.parent not in names:
            out.append(Problem("PARENT", spec.path.name, f"parent {spec.parent} names no spec"))
        else:
            chain, node = {spec.name}, names[spec.parent]
            while True:
                if node.name in chain:
                    out.append(Problem("PARENT", spec.path.name, f"{spec.name} is its own ancestor"))
                    break
                chain.add(node.name)
                if not node.parent or node.parent not in names:
                    break
                node = names[node.parent]
    for rel in spec.paths:
        p = Path(rel)
        if p.is_absolute() or ".." in p.parts or not (project_dir / rel).exists():
            out.append(Problem("PATHS", spec.path.name, f"{rel} is no path in the project"))
    return out


def _check_cited_ids(project_dir: Path, specs: list[Spec], known_ids: set[str]) -> list[Problem]:
    """A test that cites ``<spec>-NNN`` for a spec that exists but has no such requirement."""
    names = {s.name for s in specs}
    files = {_verifier_path(v) for s in specs for r in s.requirements for v in r.verified_by}
    tests = project_dir / "tests"
    if tests.is_dir():
        files |= {str(p.relative_to(project_dir)) for p in tests.rglob("*.py")}
    out: list[Problem] = []
    for rel in sorted(files):
        try:
            text = (project_dir / rel).read_text(errors="replace")
        except OSError:
            continue
        for match in sorted(set(_CITED_ID_RE.finditer(text)), key=lambda m: m.group(0)):
            if match.group(1) in names and match.group(0) not in known_ids:
                out.append(Problem("UNKNOWN", rel, f"cites {match.group(0)}, which {match.group(1)}.spec.yaml does not list"))
    return out


def check(project_dir: Path, directory: Path) -> list[Problem]:
    """Every problem in the specs of ``directory``; an empty list means the specs hold."""
    if not directory.is_dir():
        return []
    specs, problems = load_specs(directory)
    problems += _check_pairs(directory)
    known_ids = {r.id for s in specs for r in s.requirements} | {d.id for s in specs for d in s.decisions}
    for spec in specs:
        problems.extend(_check_spec(project_dir, spec, specs, known_ids))
    problems.extend(_check_cited_ids(project_dir, specs, known_ids))
    return problems


AUTHORING_DEFERRED_LABELS = ("UNVERIFIED", "VERIFIER")  # tests for behaviour that is not built yet come later


def _about(problem: Problem, name: str) -> bool:
    """Whether a problem concerns the spec ``name``: its files, or an id that starts with its name."""
    in_files = problem.where.split(":")[0] in (f"{name}{SPEC_SUFFIX}", f"{name}.md")
    return in_files or re.search(rf"(?<![\w-]){re.escape(name)}-", problem.message) is not None


def authoring_blockers(project_dir: Path, directory: Path, name: str) -> list[str]:
    """What still stands between the spec ``name`` and done, as lines to show: nothing written, or a check failure.

    Verifier problems are left out: a spec may name tests that the implementation writes.
    """
    if not (directory / f"{name}{SPEC_SUFFIX}").is_file():
        return [f"{name}{SPEC_SUFFIX} was not written"]
    return [
        str(p) for p in check(project_dir, directory)
        if _about(p, name) and p.label not in AUTHORING_DEFERRED_LABELS
    ]


# -- reading --


def requirement_state(project_dir: Path, req: Requirement) -> str:
    """retired | unverified | failing | verified, from the files ``verified_by`` names."""
    if not req.live:
        return "retired"
    if not req.verified_by:
        return "unverified"
    if any(_verifier_fault(project_dir, req.id, entry) for entry in req.verified_by):
        return "failing"
    return "verified"


def format_requirement(req: Requirement) -> str:
    verifiers = ", ".join(req.verified_by) or "none"
    return (
        f"{req.id} [{req.status}, {req.concern}, {req.blast_radius}]\n"
        f"  given: {req.given}\n  when:  {req.when}\n  then:  {req.then}\n  verified by: {verifiers}"
    )


def cited_ids(story_metadata: dict) -> list[str]:
    """The requirement ids a story names in its ``requirements`` metadata."""
    value = story_metadata.get("requirements")
    return [v.strip() for v in value if isinstance(v, str) and v.strip()] if isinstance(value, list) else []


def requirements_for_story(specs: list[Spec], ids: list[str]) -> list[tuple[Spec, Requirement]]:
    """The requirements a story cites, in the order cited; unknown ids are left out."""
    by_id = {r.id: (s, r) for s in specs for r in s.requirements}
    return [by_id[i] for i in ids if i in by_id]


def uncovered(specs: list[Spec], cited: set[str]) -> list[tuple[Spec, Requirement]]:
    """Live requirements that no story cites."""
    return [(s, r) for s in specs for r in s.live_requirements() if r.id not in cited]


# -- staleness --


def _git(project_dir: Path, *args: str) -> str | None:
    """Git output, or None outside a repository: staleness is then unknown, not an error."""
    try:
        return git(project_dir, *args)
    except GitError:
        return None


@dataclass
class Staleness:
    spec: Spec
    commits: list[str] = field(default_factory=list)  # "<sha> <subject>", newest first


def stale(project_dir: Path, specs: list[Spec]) -> list[Staleness]:
    """Specs whose covered paths changed in a commit after the spec's own files last did."""
    out: list[Staleness] = []
    root = project_dir.resolve()
    for spec in specs:
        if not spec.paths:
            continue
        own = [str(p.relative_to(root)) for p in (spec.path.resolve(), spec.prose_path.resolve()) if p.exists()]
        last = _git(project_dir, "log", "-1", "--format=%H", "--", *own) if own else None
        if not last:
            continue
        log = _git(
            project_dir, "log", "--no-merges", "--format=%h %s", f"{last}..HEAD", "--", *spec.paths,
            ":(exclude)tests", ":(exclude)*.spec.yaml",
        )
        commits = log.splitlines() if log else []
        if commits:
            out.append(Staleness(spec, commits))
    return out


# -- scaffolding --

SPEC_TEMPLATE = """\
name: {name}
title: {title}
owner: ""
description: One sentence on what this spec covers.
paths: []
requirements:
  - id: {name}-001
    given: the starting state
    when: the trigger
    then: the observable result
    concern: correctness
    blast_radius: low
    verified_by:
      - tests/test_{module}.py
    status: draft
decisions: []
"""

PROSE_TEMPLATE = """\
# {title}

What the area does and why, in plain words. Requirements and decisions live in `{name}.spec.yaml`.
"""


def scaffold(directory: Path, name: str) -> list[Path]:
    """Write the two files of a new spec. Raises ``ValueError`` on a bad or taken name."""
    if not is_valid_name(name):
        raise ValueError("a spec name is lowercase kebab-case")
    spec_path = directory / f"{name}{SPEC_SUFFIX}"
    prose_path = directory / f"{name}.md"
    if spec_path.exists() or prose_path.exists():
        raise ValueError(f"{name} already exists in {directory}")
    directory.mkdir(parents=True, exist_ok=True)
    title = name.replace("-", " ").capitalize()
    spec_path.write_text(SPEC_TEMPLATE.format(name=name, title=title, module=name.replace("-", "_")))
    prose_path.write_text(PROSE_TEMPLATE.format(name=name, title=title))
    return [spec_path, prose_path]
