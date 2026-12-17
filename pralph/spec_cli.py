"""``pralph spec``: check, list, scaffold and age-check the specs in the repo."""

from __future__ import annotations

import json
from pathlib import Path

import click

from pralph import specs as specs_lib
from pralph.state import ProjectNotInitializedError, StateManager


def _directory(ctx: click.Context) -> tuple[Path, Path]:
    """(project dir, spec dir) for the invoked project."""
    project_dir = Path(ctx.obj["project_dir"]).resolve()
    configured = None  # specs need no backlog: an uninitialized project uses specs/
    if (project_dir / ".pralph" / "project.json").is_file():
        try:
            configured = StateManager(str(project_dir), readonly=True).get_config("spec_dir")
        except ProjectNotInitializedError:
            pass
    return project_dir, specs_lib.spec_dir(project_dir, configured)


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
