"""``pralph spec``: check, list, render, scaffold and age-check the specs in the repo."""

from __future__ import annotations

import json
import webbrowser
from pathlib import Path

import click

from pralph import spec_page, specs as specs_lib
from pralph.state import ProjectNotInitializedError, StateManager


def _state(ctx: click.Context) -> StateManager | None:
    """The project's state, or None before ``pralph plan``: specs need no backlog."""
    project_dir = Path(ctx.obj["project_dir"]).resolve()
    if not (project_dir / ".pralph" / "project.json").is_file():
        return None
    try:
        return StateManager(str(project_dir), readonly=True)
    except ProjectNotInitializedError:
        return None


def _directory(ctx: click.Context) -> tuple[Path, Path]:
    """(project dir, spec dir) for the invoked project."""
    state = _state(ctx)
    if state is not None:
        return state.project_dir, state.spec_dir
    project_dir = Path(ctx.obj["project_dir"]).resolve()
    return project_dir, specs_lib.spec_dir(project_dir)


@click.group()
def spec() -> None:
    """Specs: requirements and decisions in specs/<name>.spec.yaml, checked against their tests."""


@spec.command("check")
@click.option("--json", "as_json", is_flag=True, help="Print the problems as JSON")
@click.pass_context
def check_cmd(ctx, as_json):
    """Fail when a spec breaks its rules: shape, ids, verifiers, parents, paths."""
    project_dir, directory = _directory(ctx)
    problems = specs_lib.check(project_dir, directory)
    if as_json:
        click.echo(json.dumps([{"label": p.label, "where": p.where, "message": p.message} for p in problems], indent=2))
    elif problems:
        for p in problems:
            click.echo(click.style(str(p), fg="red"))
    else:
        click.echo(click.style("Specs hold.", fg="green"))
    if problems:
        raise SystemExit(1)


@spec.command("list")
@click.argument("name", required=False)
@click.option("--all", "show_retired", is_flag=True, help="Include retired requirements")
@click.pass_context
def list_cmd(ctx, name, show_retired):
    """List the specs, or the requirements of one spec with the state of each."""
    project_dir, directory = _directory(ctx)
    specs, _ = specs_lib.load_specs(directory)
    if name is None:
        for s in specs:
            click.echo(f"{s.name}: {len(s.live_requirements())} requirements, {len(s.decisions)} decisions — {s.description}")
        return
    found = specs_lib.find_spec(specs, name)
    if found is None:
        raise click.ClickException(f"no spec named {name} in {directory}")
    for req in found.requirements:
        if req.live or show_retired:
            click.echo(f"[{specs_lib.requirement_state(project_dir, req)}] {specs_lib.format_requirement(req)}\n")


@spec.command("page")
@click.argument("name")
@click.option("--out", "out", type=click.Path(dir_okay=False, path_type=Path), help="File to write [default: .pralph/spec-pages/<name>.html]")
@click.option("--all", "show_retired", is_flag=True, help="Include retired requirements")
@click.option("--open", "open_it", is_flag=True, help="Open the page in the browser")
@click.pass_context
def page_cmd(ctx, name, out, show_retired, open_it):
    """Write one spec as a standalone HTML page: requirements with their state, decisions and prose."""
    project_dir, directory = _directory(ctx)
    specs, _ = specs_lib.load_specs(directory)
    found = specs_lib.find_spec(specs, name)
    if found is None:
        raise click.ClickException(f"no spec named {name} in {directory}")
    target = (out or project_dir / ".pralph" / "spec-pages" / f"{name}.html").resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(spec_page.render(project_dir, found, include_retired=show_retired))
    click.echo(f"Wrote {target}")
    if open_it:
        webbrowser.open(target.as_uri())


@spec.command("uncovered")
@click.pass_context
def uncovered_cmd(ctx):
    """List live requirements that no story cites in its requirements."""
    _, directory = _directory(ctx)
    state = _state(ctx)
    cited = {i for s in state.load_stories() for i in specs_lib.cited_ids(s.metadata)} if state else set()
    specs, _ = specs_lib.load_specs(directory)
    found = specs_lib.uncovered(specs, cited)
    if not found:
        click.echo("Every live requirement has a story.")
        return
    for _, req in found:
        click.echo(f"{req.id}: {req.then}")
    raise SystemExit(1)


@spec.command("stale")
@click.pass_context
def stale_cmd(ctx):
    """List the specs whose covered paths changed after the spec itself did."""
    project_dir, directory = _directory(ctx)
    specs, _ = specs_lib.load_specs(directory)
    found = specs_lib.stale(project_dir, specs)
    if not found:
        click.echo("No spec is stale.")
        return
    for item in found:
        click.echo(click.style(f"{item.spec.name}: {len(item.commits)} commits to its paths since the spec changed", fg="yellow"))
        for line in item.commits:
            click.echo(f"  {line}")


@spec.command("new")
@click.argument("name")
@click.pass_context
def new_cmd(ctx, name):
    """Write specs/<name>.spec.yaml and specs/<name>.md from a template."""
    _, directory = _directory(ctx)
    try:
        written = specs_lib.scaffold(directory, name)
    except ValueError as e:
        raise click.ClickException(str(e))
    for path in written:
        click.echo(f"Wrote {path}")
