"""Prompt sections that carry the project's specs into story extraction, implementation and review."""

SPEC_STORIES_SECTION = """\

## Specs

This project keeps its requirements in specs. A story implements one or more requirements and names
them in its JSON as `"requirements": ["<id>"]`. Use only ids listed below; never invent or renumber one.

Live requirements with no story yet (cover these first):

{{uncovered}}

- A requirement may need several stories, and a story may implement several requirements
- A story that fits no requirement is reported in "notes": the spec changes first, so do not invent scope
"""

SPEC_IMPLEMENT_SECTION = """\

## Specification

This story implements the requirements below. The spec files are the source of truth.

{{requirements}}

Rules:

1. Build what the `then` clauses say; they must hold when you are done
2. Code and spec must not disagree. If the spec is wrong or incomplete for this story, change it in the same commit
3. Never renumber or reuse an id. A requirement that no longer holds is set to `status: retired`
4. Every live requirement keeps a verifier in `verified_by`, and that file contains the id. Add or update the test that asserts the `then` clause, not one that only names the id
5. A requirement you add is `status: draft`; the owner confirms it
6. Run `pralph spec check` before you commit
"""

SPEC_REVIEW_SECTION = """\
## Specification Conformance

This story implements these requirements:

{{requirements}}

In addition to the criteria below, reject (`critical`) when:
- the change makes a `then` clause false and the spec was not updated
- a requirement was added or rewritten and no verifier asserts its `then` clause. A test that only names the id proves nothing, and "only", "exactly", "every" and "never" need an assertion that excludes the other cases

Reject (`major`) when:
- an id was renumbered or reused, or a requirement was deleted without being set to `retired` first
- a requirement was added as `confirmed` instead of `draft`
- a requirement promises several behaviours and should be split
- the change adds behaviour a reader of the spec would need and the spec does not describe it

Do not flag wording that keeps a requirement's meaning, or a refactor the spec does not describe.
"""
