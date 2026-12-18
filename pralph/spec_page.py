"""One spec as a self-contained HTML page, laid out like the data lake's spec pages.

The page has the same tokens, stat tiles, requirement cards (given, when, then, tests), decision cards, collapsible
concern groups and fold button, with the styles inline so the file opens anywhere and loads nothing from outside.
"""

from __future__ import annotations

import html
import re
from pathlib import Path

from pralph import specs as specs_lib

_CODE_SPAN = re.compile(r"`([^`]+)`")
_STATUS_BADGES = {"confirmed": "badge-success", "draft": "badge-warning"}
_BLAST_BADGES = {"low": "badge-info", "medium": "badge-warning", "high": "badge-error"}
_STATE_BADGES = {"verified": "badge-success", "failing": "badge-error", "unverified": "badge-warning", "retired": "badge-muted"}

_DARK = (
    "--ink:#ecedfc; --body:#acb6cb; --muted:#919fba; --faint:#7888a9; --accent:#91a2f3; --accent-soft:#0d1a4d; --on-accent:#071c55;"
    " --surface:#071c55; --raise:#04123c; --line:#1b3166; --ok-soft:#062b1c; --warn-soft:#33230a; --bad-soft:#3a1310; --info-soft:#0a2545;"
    " --ok-text:#6ce9a6; --warn-text:#fec84b; --bad-text:#fda29b; --info-text:#84caff;"
)

_STYLE = """
:root { --ink:#000244; --body:#304777; --muted:#475c88; --faint:#5f7299; --accent:#474cde; --accent-soft:#ecf0fe; --on-accent:#ffffff;
  --surface:#ffffff; --raise:#f7f8fb; --line:#e3e6ee; --ok:#12b76a; --ok-soft:#ecfdf3; --ok-text:#027a48; --warn:#f79009; --warn-soft:#fffaeb;
  --warn-text:#b54708; --bad:#f04438; --bad-soft:#fef3f2; --bad-text:#b42318; --info:#2e90fa; --info-soft:#eff8ff; --info-text:#175cd3;
  --sans:'Manrope',system-ui,-apple-system,'Segoe UI',sans-serif; --mono:ui-monospace,SFMono-Regular,Menlo,monospace; }
@media (prefers-color-scheme:dark) { :root { %(dark)s } }
body { font-family: var(--sans); background: var(--raise); color: var(--body); padding: clamp(16px, 4vw, 32px); min-height: 100vh; margin: 0; }
main { max-width: 960px; margin: 0 auto; }
h1 { font-size: 28px; font-weight: 700; letter-spacing: -0.02em; margin: 0 0 8px; color: var(--ink); }
h2 { font-size: 18px; font-weight: 600; color: var(--ink); margin: 32px 0 12px; }
.subtitle { font-size: 14px; color: var(--muted); margin-bottom: 12px; }
a { color: var(--accent); text-decoration: none; } a:hover { text-decoration: underline; }
a:focus-visible, summary:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
details.group { margin-bottom: 12px; }
details.group > summary { cursor: pointer; list-style: none; padding: 10px 16px; background: var(--surface); border: 1px solid var(--line); border-radius: 10px; font-size: 14px; font-weight: 600; color: var(--ink); display: flex; align-items: center; gap: 10px; }
details.group > summary::-webkit-details-marker { display: none; }
details.group > summary::before { content: "\\25B6"; font-size: 10px; color: var(--muted); transition: transform 0.15s; }
details.group[open] > summary::before { transform: rotate(90deg); }
.count { font-size: 12px; font-weight: 400; color: var(--muted); margin-left: auto; }
code { font-family: var(--mono); font-size: 11px; background: var(--raise); border: 1px solid var(--line); border-radius: 4px; padding: 1px 5px; }
.footer { text-align: center; margin-top: 48px; font-size: 12px; color: var(--faint); }
.lead { font-size: 13px; line-height: 1.6; color: var(--body); margin: 4px 0 12px; }
.info { padding: 10px 12px; border-radius: 6px; font-size: 12px; margin: 8px 0; color: var(--body); }
.info-blue { background: var(--info-soft); border-left: 3px solid var(--info); }
.info-yellow { background: var(--warn-soft); border-left: 3px solid var(--warn); }
.stat-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 8px; margin: 12px 0; }
.stat { background: var(--surface); border: 1px solid var(--line); border-radius: 8px; padding: 12px; text-align: center; }
.stat .num { font-size: 22px; font-weight: 700; color: var(--accent); line-height: 1; font-variant-numeric: tabular-nums; }
.stat .label { font-size: 10px; font-weight: 600; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; margin-top: 4px; display: block; }
.object-list { display: grid; gap: 12px; margin: 12px 0; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: 8px; padding: 12px; }
.card-title { font-size: 13px; line-height: 1.4; font-weight: 600; color: var(--ink); margin: 0 0 4px; }
.badge { display: inline-block; font-size: 9px; padding: 2px 6px; border-radius: 4px; font-weight: 600; margin-left: 4px; }
.badge-success { background: var(--ok-soft); color: var(--ok-text); } .badge-warning { background: var(--warn-soft); color: var(--warn-text); }
.badge-error { background: var(--bad-soft); color: var(--bad-text); } .badge-info { background: var(--info-soft); color: var(--info-text); }
.badge-muted { background: var(--raise); color: var(--muted); }
.split-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin: 8px 0; }
.split-card { border: 1px solid var(--line); border-radius: 10px; background: var(--surface); overflow: hidden; }
.split-card .head { padding: 6px 12px; background: var(--raise); border-bottom: 1px solid var(--line); font-size: 12px; font-weight: 600; color: var(--ink); }
.split-card .body { padding: 10px 12px; font-size: 12px; color: var(--body); line-height: 1.55; }
.spec-rows { background: var(--surface); border: 1px solid var(--line); border-radius: 8px; margin: 8px 0; }
.spec-row { display: flex; gap: 14px; align-items: baseline; padding: 8px 14px; border-bottom: 1px solid var(--line); }
.spec-row:last-child { border-bottom: none; }
.spec-label { font-size: 10px; font-weight: 600; color: var(--faint); text-transform: uppercase; letter-spacing: 0.05em; min-width: 80px; flex-shrink: 0; }
.spec-value { font-size: 12px; color: var(--body); line-height: 1.5; flex: 1; }
.meta-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); border: 1px solid var(--line); border-radius: 8px; overflow: hidden; background: var(--surface); margin: 8px 0 0; }
.meta-cell { padding: 10px 14px; border-right: 1px solid var(--line); display: flex; flex-direction: column; gap: 3px; }
.meta-cell:last-child { border-right: none; }
.meta-label { font-size: 9px; font-weight: 600; color: var(--faint); text-transform: uppercase; letter-spacing: 0.05em; }
.meta-primary { font-size: 13px; font-weight: 600; color: var(--ink); } .meta-note { font-size: 12px; color: var(--body); line-height: 1.5; }
@media (max-width: 768px) { .split-grid, .meta-grid { grid-template-columns: 1fr; } .meta-cell { border-right: none; border-bottom: 1px solid var(--line); } .meta-cell:last-child { border-bottom: none; } }
article.card { scroll-margin-top: 56px; }
.prose h2 { font-size: 15px; margin: 20px 0 8px; } .prose h3, .prose h4 { font-size: 13px; color: var(--ink); margin: 16px 0 6px; }
.prose p, .prose li { font-size: 13px; line-height: 1.6; } .prose ul { margin: 6px 0; padding-left: 20px; }
""" % {"dark": _DARK}


def _esc(text: object) -> str:
    return html.escape(str(text), quote=True)


def _inline(text: str) -> str:
    """Escaped text with its backtick spans as <code>; nothing in it is passed through as markup."""
    out, at = [], 0
    for m in _CODE_SPAN.finditer(text):
        out += [_esc(text[at:m.start()]), f"<code>{_esc(m.group(1))}</code>"]
        at = m.end()
    return "".join(out) + _esc(text[at:])


def _badge(kind: str, text: str) -> str:
    return f'<span class="badge {kind}">{_esc(text)}</span>'


def _prose(text: str) -> str:
    """The spec's .md as headings, bullet lists and paragraphs."""
    out: list[str] = []
    paragraph: list[str] = []
    bullets: list[str] = []

    def flush() -> None:
        if paragraph:
            out.append(f"<p>{_inline(' '.join(paragraph))}</p>")
            paragraph.clear()
        if bullets:
            out.append("<ul>" + "".join(f"<li>{_inline(b)}</li>" for b in bullets) + "</ul>")
            bullets.clear()

    for line in text.splitlines():
        stripped = line.strip()
        heading = re.match(r"(#{1,3})\s+(.*)", stripped)
        if heading:
            flush()
            level = len(heading.group(1)) + 1
            out.append(f"<h{level}>{_inline(heading.group(2))}</h{level}>")
        elif stripped.startswith("- "):
            if paragraph:
                flush()
            bullets.append(stripped[2:])
        elif stripped:
            if bullets:
                flush()
            paragraph.append(stripped)
        else:
            flush()
    flush()
    return "\n".join(out)


def _title(oid: str, badges: list[str]) -> str:
    return f'<h3 class="card-title"><a href="#{_esc(oid)}"><code>{_esc(oid)}</code></a>{"".join(badges)}</h3>'


def _row(label: str, value: str) -> str:
    return f'<div class="spec-row"><span class="spec-label">{_esc(label)}</span><span class="spec-value">{value}</span></div>'


def _cell(label: str, value: str, kind: str = "meta-note") -> str:
    return f'<div class="meta-cell"><span class="meta-label">{_esc(label)}</span><span class="{kind}">{value}</span></div>'


def _requirement(project_dir: Path, req: specs_lib.Requirement) -> str:
    state = specs_lib.requirement_state(project_dir, req)
    badges = [_badge(_STATUS_BADGES.get(req.status, "badge-muted"), req.status), _badge(_BLAST_BADGES.get(req.blast_radius, "badge-muted"), f"{req.blast_radius} blast radius"),
              _badge(_STATE_BADGES[state], state)]
    clauses = "".join(f'<div class="split-card"><div class="head">{label}</div><div class="body">{_inline(text)}</div></div>'
                      for label, text in (("Given", req.given), ("When", req.when), ("Then", req.then)))
    rows = "".join(_row("Test", f"<code>{_esc(v)}</code>") for v in req.verified_by)
    return (f'<article class="card" id="{_esc(req.id)}">\n{_title(req.id, badges)}\n<div class="split-grid">{clauses}</div>\n'
            + (f'<div class="spec-rows">{rows}</div>\n' if rows else "") + "</article>")


def _decision(dec: specs_lib.Decision, own_ids: set[str]) -> str:
    cells = [_cell("Favours", _esc(dec.concerns[0] if dec.concerns else "none"), "meta-primary"),
             _cell("Trades away", _esc(", ".join(dec.concerns[1:]) or "none"), "meta-primary")]
    cells += [_cell(label, _inline(text)) for label, text in (("Constraint", dec.constraint), ("Revisit when", dec.revisit_when)) if text]
    if dec.requirements:
        cells.append(_cell("Explains", ", ".join(f'<a href="#{_esc(r)}">{_esc(r)}</a>' if r in own_ids else _esc(r) for r in dec.requirements)))
    return (f'<article class="card" id="{_esc(dec.id)}">\n{_title(dec.id, [_badge(_STATUS_BADGES.get(dec.status, "badge-muted"), dec.status)])}\n'
            f'<p class="lead">{_inline(dec.choice)}</p>\n<div class="meta-grid">{"".join(cells)}</div>\n</article>')


def _group(kind: str, concern: str, items: list[str], count: int) -> str:
    return (f'<details class="group" id="{kind}-{_esc(concern)}" open><summary>{_esc(concern)} <span class="count">{count}</span></summary>\n'
            f'<div class="object-list">\n{chr(10).join(items)}\n</div>\n</details>')


def _by_concern(objects: list, concern_of) -> list[tuple[str, list]]:
    order = list(specs_lib.CONCERNS) + sorted({concern_of(o) for o in objects} - set(specs_lib.CONCERNS))
    return [(c, [o for o in objects if concern_of(o) == c]) for c in order if any(concern_of(o) == c for o in objects)]


def render(project_dir: Path, spec: specs_lib.Spec, *, include_retired: bool = True) -> str:
    """The HTML of ``spec``; the page runs no script and loads nothing from outside."""
    reqs = list(spec.requirements)
    shown = [r for r in reqs if include_retired or r.live]
    states = [specs_lib.requirement_state(project_dir, r) for r in reqs]
    live = spec.live_requirements()
    tiles = (("requirements", len(live)), ("decisions", sum(d.status != "retired" for d in spec.decisions)),
             ("confirmed", sum(r.status == "confirmed" for r in reqs)), ("draft", sum(r.status == "draft" for r in reqs)),
             ("retired", sum(r.status == "retired" for r in reqs)),
             ("high blast radius", sum(r.blast_radius == "high" for r in live)))
    stats = '<div class="stat-grid">' + "".join(
        f'<div class="stat"><div class="num">{n}</div><span class="label">{label}</span></div>' for label, n in tiles) + "</div>"
    held = {s: states.count(s) for s in ("verified", "failing", "unverified")}
    state_line = ", ".join(f"{n} {s}" for s, n in held.items() if n) or "no live requirement"
    tone = "info-yellow" if held["failing"] or held["unverified"] else "info-blue"
    own_ids = {r.id for r in reqs}

    body = ['<section id="spec-objects">']
    if shown:
        body.append("<h2>Requirements</h2>")
        body += [_group("requirements", c, [_requirement(project_dir, r) for r in rs], sum(r.live for r in rs))
                 for c, rs in _by_concern(shown, lambda r: r.concern or "no concern")]
    if spec.decisions:
        body.append("<h2>Decisions</h2>")
        body += [_group("decisions", c, [_decision(d, own_ids) for d in ds], sum(d.status != "retired" for d in ds))
                 for c, ds in _by_concern(list(spec.decisions), lambda d: (d.concerns or ["no concern"])[0])]
    rows = []
    if spec.parent:
        rows.append(_row("Part of", f"<code>{_esc(spec.parent)}</code>"))
    if spec.owner:
        rows.append(_row("Owner", _esc(spec.owner)))
    rows += [_row("Covers", f"<code>{_esc(p)}</code>") for p in spec.paths]
    if rows:
        body.append(f'<h2>Relationships</h2>\n<div class="spec-rows" id="spec-links">{"".join(rows)}</div>')
    try:
        prose = _prose(spec.prose_path.read_text())
    except OSError:
        prose = ""
    if prose:
        body.append(f'<h2>About</h2>\n<div class="prose">{prose}</div>')
    body.append("</section>")

    title = _esc(spec.title or spec.name.replace("-", " ").capitalize())
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline';\">\n"
        f"<title>{title} spec</title>\n<style>{_STYLE}</style>\n</head>\n<body>\n<main>\n"
        f'<h1>{title}</h1>\n<p class="subtitle">{_inline(spec.description)}</p>\n'
        f'{stats}\n<p class="info {tone}" id="spec-state">Verifiers: {_esc(state_line)}.</p>\n'
        + "\n".join(body) + "\n"
        f'<p class="footer">Rendered from <code>{_esc(spec.path.name)}</code> by <code>pralph spec page {_esc(spec.name)}</code>'
        f" · text in <code>{_esc(spec.prose_path.name)}</code></p>\n</main>\n</body>\n</html>\n"
    )
