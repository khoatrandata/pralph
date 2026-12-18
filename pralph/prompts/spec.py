"""Prompts for specs: the sections that carry them into story extraction, implementation and review, and the authoring prompts."""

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

_SPEC_FORMAT = """\
## Format

`{{spec_file}}` is YAML, and `{{prose_file}}` is plain markdown with no frontmatter:

- Top level: `name` (`{{name}}`), `title`, `owner`, `description` (one sentence), `paths` (the repo folders and files the spec covers; each must exist), `parent` (another spec's name, optional), `requirements`, `decisions`
- A requirement has `id`, `given`, `when`, `then`, `concern`, `blast_radius` (`low`, `medium`, `high`), `verified_by` and `status`
- `id` is `{{name}}-001`, `{{name}}-002` and so on. It is permanent: never renumber or reuse one. A requirement that no longer holds is set to `status: retired`, not deleted
- `concern` is one of `correctness`, `reliability`, `performance`, `freshness`, `cost`, `security`, `privacy`, `operability`. A `then` for performance, freshness, cost or reliability states a number with a unit
- `given`, `when` and `then` are plain words, each at most 300 characters. One behaviour per requirement: a `then` with two results is two requirements
- `status` is `draft` for everything you write; the owner confirms it later. Keep `confirmed` as it is
- `verified_by` lists test files that contain the requirement's id, such as `tests/test_x.py` or `tests/test_x.py::test_name`. For behaviour that already exists, name the test that asserts it and add the id to it as a comment. For behaviour that is not built yet, leave the list empty: the implementation adds the test
- A decision has `id` (`{{name}}-D01`), `status`, `concerns` (the first is the concern it favours), `choice`, `constraint`, `revisit_when` and optionally `requirements`
- Write requirements from the intended behaviour and from incidents. Use the code only to check them: a requirement copied from the code copies its bugs
"""

SPEC_AUTHOR_INITIAL_PROMPT = """\
You are writing a specification that lives in the repository. Stories are derived from it, and every
implementation is checked against it.

## Request

{{user_prompt}}

## Files to create

- `{{spec_file}}`: the requirements and decisions
- `{{prose_file}}`: a short plain-words description of the area and why it matters, with no frontmatter
{{other_specs}}
""" + _SPEC_FORMAT + """
## Instructions

1. Read the code and tests the request is about, so the spec fits what exists
2. Write `{{spec_file}}` and `{{prose_file}}`
3. Provide a brief summary of what you wrote in <changes_summary>...</changes_summary> tags

## Completion Signal

This is the first iteration: do NOT signal completion yet. There will be refinement iterations after this.
"""

SPEC_AUTHOR_ITERATION_PROMPT = """\
You are working on a specification that lives in the repository. This is iteration {{current}} of {{total}}.

## Request

{{user_prompt}}

If the request describes a change (a new behaviour, a changed rule, something to drop), make the spec say so.
Otherwise improve the spec's completeness and quality.

## Files

- `{{spec_file}}`: the requirements and decisions
- `{{prose_file}}`: the prose
{{other_specs}}
## Still open from `pralph spec check`

{{open_items}}
""" + _SPEC_FORMAT + """
## Instructions

1. Read the spec and the prose, then compare them with the request and with the code
2. Look for: parts of the request the spec does not cover, requirements that are vague or cannot be judged true or false, a `then` with several results, missing numbers on performance, freshness, cost or reliability requirements, and prose that no longer matches
3. Fix every item still open above
4. Use Edit to make targeted changes. Change the text of a requirement only when its meaning changes or it was unclear: do not reword for style
5. Provide a brief summary of what you changed in <changes_summary>...</changes_summary> tags

Do NOT print the files in your response. Edit them directly.

## Completion Signal

When the request is fully reflected in the spec and nothing is still open, output `[PLANNING_COMPLETE]` at the end of your response.
If there is something left to improve, make your changes and do NOT output the signal.
"""
