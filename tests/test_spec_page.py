"""Tests for pralph spec page: one spec as a standalone HTML page.

Requirement ids that these tests cite belong to specs/pralph-specs.spec.yaml.
"""

from __future__ import annotations

import webbrowser

from click.testing import CliRunner

from pralph import spec_page, specs as specs_lib
from pralph.cli import main
from tests.test_specs import req, write_spec, write_test


def page(root, *args):
    return CliRunner().invoke(main, ["--project-dir", str(root), "spec", "page", "demo", *args])


def built(root, *, retired=False) -> str:
    spec = specs_lib.load_specs(root / "specs")[0][0]
    return spec_page.render(root, spec, include_retired=retired)


def test_the_page_shows_each_requirement_with_its_state_and_a_count_per_state(tmp_path):  # pralph-specs-033
    write_test(tmp_path)
    write_spec(tmp_path, requirements=[req(), req("demo-002", verified_by=[]), req("demo-003", status="retired")],
               decisions=[{"id": "demo-D01", "status": "confirmed", "concerns": ["cost"], "choice": "Use a file", "constraint": "no db"}])
    text = built(tmp_path, retired=True)
    assert 'id="demo-001"' in text and '<span class="badge badge-success">verified</span>' in text
    assert 'id="demo-002"' in text and '<span class="badge badge-warning">unverified</span>' in text
    assert 'id="demo-003"' in text and '<span class="badge badge-muted">retired</span>' in text
    assert "Verifiers: 1 verified, 1 unverified." in text
    assert '<div class="num">1</div><span class="label">retired</span>' in text
    assert "Use a file" in text and "no db" in text
    assert "its text is returned" in text and "tests/test_demo.py" in text
    assert '<div class="head">Given</div>' in text and '<div class="head">Then</div>' in text


def test_retired_requirements_are_counted_but_listed_only_with_all(tmp_path):  # pralph-specs-033
    write_test(tmp_path)
    write_spec(tmp_path, requirements=[req(), req("demo-003", status="retired")])
    assert 'id="demo-003"' not in built(tmp_path)
    assert 'id="demo-003"' in built(tmp_path, retired=True)
    assert '<div class="num">1</div><span class="label">retired</span>' in built(tmp_path)


def test_nothing_from_the_spec_is_passed_through_as_markup(tmp_path):  # pralph-specs-034
    write_test(tmp_path)
    write_spec(tmp_path, requirements=[req(then="<script>alert(1)</script> and `<b>code</b>`")],
               extra={"description": "<img src=x onerror=alert(1)>"})
    (tmp_path / "specs" / "demo.md").write_text("# <i>Title</i>\n\n- <script>x</script> item\n\nplain `<u>` text\n")
    text = built(tmp_path)
    assert "<script" not in text and "<img" not in text and "<i>" not in text and "<u>" not in text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in text and "<code>&lt;b&gt;code&lt;/b&gt;</code>" in text
    assert "<h2>&lt;i&gt;Title&lt;/i&gt;</h2>" in text and "<li>&lt;script&gt;x&lt;/script&gt; item</li>" in text


def test_the_page_carries_the_prose_and_loads_nothing_from_outside(tmp_path):  # pralph-specs-034
    write_spec(tmp_path)
    (tmp_path / "specs" / "demo.md").write_text("# Overview\n\nWhat it does.\n\n- one\n- two\n")
    text = built(tmp_path)
    assert "<h2>Overview</h2>" in text and "<p>What it does.</p>" in text and "<li>one</li><li>two</li>" in text
    assert "Rendered from" in text
    assert "default-src 'none'" in text and "://" not in text and "<script" not in text and "<link" not in text


def test_spec_page_writes_the_file_and_names_it(tmp_path):  # pralph-specs-033
    write_spec(tmp_path, requirements=[req()])
    result = page(tmp_path)
    target = tmp_path.resolve() / ".pralph" / "spec-pages" / "demo.html"
    assert result.exit_code == 0 and f"Wrote {target}" in result.output
    assert 'id="demo-001"' in target.read_text()


def test_spec_page_out_writes_where_asked_and_all_lists_retired(tmp_path):  # pralph-specs-033
    write_spec(tmp_path, requirements=[req(status="retired")])
    out = tmp_path / "elsewhere" / "p.html"
    assert page(tmp_path, "--out", str(out)).exit_code == 0
    assert 'id="demo-001"' not in out.read_text()
    assert page(tmp_path, "--out", str(out), "--all").exit_code == 0
    assert 'id="demo-001"' in out.read_text()


def test_spec_page_opens_the_browser_only_when_asked(tmp_path, monkeypatch):  # pralph-specs-034
    opened: list[str] = []
    monkeypatch.setattr(webbrowser, "open", lambda url: opened.append(url) or True)
    write_spec(tmp_path)
    page(tmp_path)
    assert opened == []
    page(tmp_path, "--open")
    assert opened == [(tmp_path.resolve() / ".pralph" / "spec-pages" / "demo.html").as_uri()]


def test_spec_page_fails_on_an_unknown_spec(tmp_path):  # pralph-specs-033
    write_spec(tmp_path)
    result = CliRunner().invoke(main, ["--project-dir", str(tmp_path), "spec", "page", "ghost"])
    assert result.exit_code == 1 and "no spec named ghost" in result.output
    assert not (tmp_path / ".pralph" / "spec-pages").exists()
