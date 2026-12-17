from __future__ import annotations

import json
from datetime import datetime

from pralph import specs as specs_lib
from pralph.models import PhaseState, Story
from pralph.prompts.compound import COMPOUND_CAPTURE_PROMPT, COMPOUND_RECALL_SECTION
from pralph.prompts.guardrails import CODE_GUARDRAILS, DEFAULT_GUARDRAILS, STORY_GUARDRAILS
from pralph.prompts.implement import (
    IMPLEMENTATION_IMPLEMENT_PROMPT,
    IMPLEMENTATION_PHASE1_ANALYZE_PROMPT,
    IMPLEMENTATION_PHASE1_IMPLEMENT_PROMPT,
)
from pralph.prompts.review import REVIEW_PROMPT
from pralph.prompts.plan import INITIAL_PLAN_PROMPT, ITERATION_PROMPT_TEMPLATE
from pralph.prompts.ideate import ADD_STORY_PROMPT, IDEATE_PROMPT, REFINE_PROMPT
from pralph.prompts.justloop import (
    JUSTLOOP_COMPLETION_PLAIN,
    JUSTLOOP_COMPLETION_PLAN_FILE,
    JUSTLOOP_PROMPT,
)
from pralph.prompts.spec import (
    SPEC_AUTHOR_INITIAL_PROMPT,
    SPEC_AUTHOR_ITERATION_PROMPT,
    SPEC_IMPLEMENT_SECTION,
    SPEC_REVIEW_SECTION,
    SPEC_STORIES_SECTION,
)
from pralph.prompts.stories import (
    PLANNING_EXTRACT_PROMPT,
    PLANNING_RESEARCH_PROMPT,
    WEBGEN_REQUIREMENTS_PROMPT,
)
from pralph.state import StateManager

# Size threshold for inlining design doc vs referencing by path
LARGE_DOC_THRESHOLD = 50_000


def _escape_template_vars(text: str) -> str:
    """Escape {{ in user content to prevent variable injection."""
    return text.replace("{{", "{\u200b{")


def _safe_sub(template: str, key: str, value: str) -> str:
    """Substitute {{key}} in template with value."""
    return template.replace("{{" + key + "}}", value)


def _build_crash_recovery_context(story: Story) -> str:
    """Build context block when retrying a story that was in_progress during a crash."""
    prev = story.metadata.get("previous_attempt")
    if not prev:
        return ""
    return (
        "\n## Crash Recovery Context\n\n"
        "**This story was previously in progress when the process crashed or was killed.**\n"
        "The previous implementation attempt may have left partial work. Before starting:\n\n"
        "1. Check `git status` and recent commits for any partial work from the previous attempt\n"
        "2. Review any partially modified files for incomplete changes\n"
        "3. Continue from where the previous attempt left off rather than starting over\n"
        "4. Fix any broken partial work rather than duplicating it\n"
        f"\nRecovered at: {prev.get('recovered_at', 'unknown')}\n"
    )


def _build_resume_context(ps: PhaseState | None) -> str:
    """Build a resume/context block from phase state."""
    if ps is None:
        return ""
    parts: list[str] = []
    if ps.current_iteration > 1:
        parts.append(f"This is a continuation. {ps.current_iteration - 1} iterations have already run.")
    if ps.last_error:
        parts.append(f"The previous iteration FAILED with: {ps.last_error}")
        parts.append("Please avoid the same failure. If it was a timeout, focus on making fewer/smaller changes this iteration.")
    if ps.last_summary:
        parts.append(f"Previous iteration summary: {ps.last_summary}")
    if not parts:
        return ""
    return "\n## Resume Context\n\n" + "\n".join(parts) + "\n"


# -- Spec sections --


def _story_requirements_text(state: StateManager, story: Story) -> str:
    """Text of the requirements a story cites; '' when it cites none."""
    ids = specs_lib.cited_ids(story.metadata)
    if not ids:
        return ""
    specs, _ = specs_lib.load_specs(state.spec_dir)
    found = specs_lib.requirements_for_story(specs, ids)
    parts = [specs_lib.format_requirement(req) for _, req in found]
    known = {req.id for _, req in found}
    missing = [i for i in ids if i not in known]
    if missing:
        parts.append(
            f"{', '.join(missing)}: named by this story but in no spec. If that makes the story obsolete, "
            "do not build it; say so."
        )
    return _escape_template_vars("\n\n".join(parts))


def _spec_implement_context(state: StateManager, story: Story) -> str:
    requirements = _story_requirements_text(state, story)
    return _safe_sub(SPEC_IMPLEMENT_SECTION, "requirements", requirements) if requirements else ""


def _spec_review_context(state: StateManager, story: Story) -> str:
    requirements = _story_requirements_text(state, story)
    return _safe_sub(SPEC_REVIEW_SECTION, "requirements", requirements) if requirements else ""


def _spec_stories_context(state: StateManager) -> str:
    """Instructions and the requirements no story cites yet; '' when the project has no live requirement."""
    specs, _ = specs_lib.load_specs(state.spec_dir)
    if not any(s.live_requirements() for s in specs):
        return ""
    cited = {i for s in state.load_stories() for i in specs_lib.cited_ids(s.metadata)}
    open_items = specs_lib.uncovered(specs, cited)
    listing = "\n".join(f"- {req.id}: {req.then}" for _, req in open_items) or "(none: every live requirement has a story)"
    return _safe_sub(SPEC_STORIES_SECTION, "uncovered", _escape_template_vars(listing))


def assemble_spec_author_prompt(
    state: StateManager,
    name: str,
    *,
    iteration: int,
    total: int,
    user_prompt: str,
    phase_state: PhaseState | None = None,
) -> str:
    """Build the prompt for one iteration of writing or amending specs/<name>.spec.yaml."""
    directory = state.spec_dir
    spec_path = directory / f"{name}{specs_lib.SPEC_SUFFIX}"
    prose_path = directory / f"{name}.md"
    others = [s for s in specs_lib.load_specs(directory)[0] if s.name != name]
    other_specs = ""
    if others:
        listed = "\n".join(f"  - `{s.path.relative_to(state.project_dir)}`: {s.description}" for s in others)
        other_specs = f"- Other specs in this repository (keep this one consistent with them, do not edit them):\n{listed}\n"

    request = "\n\n".join(p for p in [state.read_phase_prompt("spec"), user_prompt] if p) or f"Write the spec {name}."
    values = {
        "name": name,
        "spec_file": str(spec_path.relative_to(state.project_dir)),
        "prose_file": str(prose_path.relative_to(state.project_dir)),
        "other_specs": _escape_template_vars(other_specs),
        "user_prompt": _escape_template_vars(request),
        "current": str(iteration),
        "total": str(total),
    }
    if spec_path.is_file():
        open_lines = specs_lib.authoring_blockers(state.project_dir, directory, name)
        values["open_items"] = _escape_template_vars(
            "\n".join(f"- {line}" for line in open_lines) or "(nothing: the check passes for this spec)"
        )
        template = state.resolve_prompt_template("spec-author-iteration", SPEC_AUTHOR_ITERATION_PROMPT)
    else:
        template = state.resolve_prompt_template("spec-author-initial", SPEC_AUTHOR_INITIAL_PROMPT)
    for key, value in values.items():
        template = _safe_sub(template, key, value)
    return template + _build_resume_context(phase_state)


# -- Plan prompts --


def assemble_plan_prompt(
    state: StateManager,
    *,
    iteration: int,
    total: int,
    user_prompt: str,
    phase_state: PhaseState | None = None,
) -> str:
    """Build the prompt for a plan iteration."""
    design_doc_file = str(state.design_doc_path)
    guardrails_file = str(state.guardrails_path)
    research_notes_file = str(state.research_notes_path)
    resume = _build_resume_context(phase_state)

    # Combine project-level prompt with CLI --user-prompt
    project_prompt = state.read_phase_prompt("plan")
    combined_prompt = "\n\n".join(p for p in [project_prompt, user_prompt] if p) or "Create a comprehensive design document."

    # Build solutions recall section for plan awareness (local + global)
    solutions_recall = ""
    if state.has_solutions() or state.has_global_solutions():
        solutions_ctx = _build_solutions_context(state)
        if solutions_ctx:
            recall = _safe_sub(COMPOUND_RECALL_SECTION, "solutions_context", _escape_template_vars(solutions_ctx))
            solutions_recall = "\n" + recall

    if iteration == 1 and not state.has_design_doc():
        template = state.resolve_prompt_template("plan-initial", INITIAL_PLAN_PROMPT)
        return template.format(
            user_prompt=combined_prompt,
            design_doc_file=design_doc_file,
            guardrails_file=guardrails_file,
            research_notes_file=research_notes_file,
        ) + solutions_recall + resume

    template = state.resolve_prompt_template("plan-iteration", ITERATION_PROMPT_TEMPLATE)
    return template.format(
        current=iteration,
        total=total,
        user_prompt=combined_prompt,
        design_doc_file=design_doc_file,
        research_notes_file=research_notes_file,
    ) + solutions_recall + resume


# -- Stories prompts --


def assemble_stories_prompt(
    state: StateManager,
    *,
    mode: str = "extract",
    phase_state: PhaseState | None = None,
) -> str:
    """Build the prompt for a stories iteration."""
    resume = _build_resume_context(phase_state)
    if mode == "research":
        return _assemble_research_prompt(state) + resume
    if mode == "webgen":
        return _assemble_webgen_prompt(state) + resume
    return _assemble_extract_prompt(state) + resume


def _assemble_extract_prompt(state: StateManager) -> str:
    design_doc = state.read_design_doc()
    if len(design_doc) > LARGE_DOC_THRESHOLD:
        design_doc_content = f"(Design doc too large to inline — read it from: {state.design_doc_path})"
    else:
        design_doc_content = _escape_template_vars(design_doc)

    total = len(state.load_stories())
    existing = _escape_template_vars(state.format_existing_stories_context())
    cat_stats = state.format_category_stats()
    inputs_list = f"- {state.design_doc_path}"
    guardrails = state.guardrails_path
    if guardrails.exists():
        inputs_list += f"\n- {guardrails}"
    inputs_list += _spec_stories_context(state)

    prompt = state.resolve_prompt_template("stories-extract", PLANNING_EXTRACT_PROMPT)
    prompt = _safe_sub(prompt, "design_doc", design_doc_content)
    prompt = _safe_sub(prompt, "total_stories", str(total))
    prompt = _safe_sub(prompt, "existing_stories", existing)
    prompt = _safe_sub(prompt, "category_stats", cat_stats)
    prompt = _safe_sub(prompt, "inputs_list", inputs_list)
    return prompt


def _assemble_research_prompt(state: StateManager) -> str:
    return state.resolve_prompt_template("stories-research", PLANNING_RESEARCH_PROMPT)


def _assemble_webgen_prompt(state: StateManager) -> str:
    design_doc = state.read_design_doc()
    # Use first 5000 chars as summary for webgen
    summary = design_doc[:5000] if design_doc else "(no design doc)"
    summary = _escape_template_vars(summary)

    total = len(state.load_stories())
    existing = _escape_template_vars(state.format_existing_stories_context())
    cat_stats = state.format_category_stats()
    year = str(datetime.now().year)

    prompt = state.resolve_prompt_template("stories-webgen", WEBGEN_REQUIREMENTS_PROMPT)
    prompt = _safe_sub(prompt, "design_doc_summary", summary)
    prompt = _safe_sub(prompt, "total_stories", str(total))
    prompt = _safe_sub(prompt, "existing_stories", existing)
    prompt = _safe_sub(prompt, "category_stats", cat_stats)
    prompt = _safe_sub(prompt, "current_year", year)
    return prompt


# -- Add / Ideate prompts --


def assemble_add_prompt(
    state: StateManager,
    *,
    idea: str,
    is_next: bool,
) -> str:
    """Build the prompt for adding a single story from an idea."""
    design_doc = state.read_design_doc()
    if not design_doc:
        design_doc_content = "(no design document)"
    elif len(design_doc) > LARGE_DOC_THRESHOLD:
        design_doc_content = f"(Design doc too large to inline — read it from: {state.design_doc_path})"
    else:
        design_doc_content = _escape_template_vars(design_doc)

    if is_next:
        priority_mode = "Priority is forced to 1 — this story should be implemented next."
    else:
        priority_mode = "Claude picks the appropriate priority (1-5) based on the idea and existing backlog."

    total = len(state.load_stories())
    existing = _escape_template_vars(state.format_existing_stories_context())
    cat_stats = state.format_category_stats()

    prompt = state.resolve_prompt_template("add", ADD_STORY_PROMPT)
    prompt = _safe_sub(prompt, "user_idea", _escape_template_vars(idea))
    prompt = _safe_sub(prompt, "priority_mode", priority_mode)
    prompt = _safe_sub(prompt, "design_doc", design_doc_content)
    prompt = _safe_sub(prompt, "total_stories", str(total))
    prompt = _safe_sub(prompt, "existing_stories", existing)
    prompt = _safe_sub(prompt, "category_stats", cat_stats)
    return prompt


def assemble_ideate_prompt(
    state: StateManager,
    *,
    ideas_text: str,
    phase_state: PhaseState | None = None,
) -> str:
    """Build the prompt for batch ideation."""
    resume = _build_resume_context(phase_state)

    design_doc = state.read_design_doc()
    if not design_doc:
        design_doc_content = "(no design document)"
    elif len(design_doc) > LARGE_DOC_THRESHOLD:
        design_doc_content = f"(Design doc too large to inline — read it from: {state.design_doc_path})"
    else:
        design_doc_content = _escape_template_vars(design_doc)

    total = len(state.load_stories())
    existing = _escape_template_vars(state.format_existing_stories_context())
    cat_stats = state.format_category_stats()

    prompt = state.resolve_prompt_template("ideate", IDEATE_PROMPT)
    prompt = _safe_sub(prompt, "ideas_text", _escape_template_vars(ideas_text))
    prompt = _safe_sub(prompt, "design_doc", design_doc_content)
    prompt = _safe_sub(prompt, "total_stories", str(total))
    prompt = _safe_sub(prompt, "existing_stories", existing)
    prompt = _safe_sub(prompt, "category_stats", cat_stats)
    return prompt + resume


def assemble_refine_prompt(
    state: StateManager,
    *,
    instruction: str,
    original_stories: list["Story"],
) -> str:
    """Build the prompt for refining existing stories."""
    design_doc = state.read_design_doc()
    if not design_doc:
        design_doc_content = "(no design document)"
    elif len(design_doc) > LARGE_DOC_THRESHOLD:
        design_doc_content = f"(Design doc too large to inline — read it from: {state.design_doc_path})"
    else:
        design_doc_content = _escape_template_vars(design_doc)

    original_ids = [s.id for s in original_stories]
    original_json = json.dumps([s.to_dict() for s in original_stories], indent=2)

    total = len(state.load_stories())
    existing = _escape_template_vars(state.format_existing_stories_context())
    cat_stats = state.format_category_stats()

    prompt = state.resolve_prompt_template("refine", REFINE_PROMPT)
    prompt = _safe_sub(prompt, "refinement_instruction", _escape_template_vars(instruction))
    prompt = _safe_sub(prompt, "original_stories_json", _escape_template_vars(original_json))
    prompt = _safe_sub(prompt, "original_story_ids", ", ".join(original_ids))
    prompt = _safe_sub(prompt, "design_doc", design_doc_content)
    prompt = _safe_sub(prompt, "total_stories", str(total))
    prompt = _safe_sub(prompt, "existing_stories", existing)
    prompt = _safe_sub(prompt, "category_stats", cat_stats)
    return prompt


# -- Implement prompts --


def assemble_implement_prompt(
    state: StateManager,
    story: Story,
    phase_state: PhaseState | None = None,
    user_prompt: str = "",
) -> str:
    """Build the prompt for implementing a single story."""
    metadata = _escape_template_vars(json.dumps(story.to_dict(), indent=2))
    content = _escape_template_vars(story.content)
    title = _escape_template_vars(story.title)
    impl_summary = state.get_implemented_summary()
    resume = _build_resume_context(phase_state)

    prompt = state.resolve_prompt_template("implement", IMPLEMENTATION_IMPLEMENT_PROMPT)
    prompt = _safe_sub(prompt, "input_item.title", title)
    prompt = _safe_sub(prompt, "input_item.content", content)
    prompt = _safe_sub(prompt, "input_item.metadata", metadata)
    prompt = _safe_sub(prompt, "implemented_summary", impl_summary)

    # Crash recovery context (before resume)
    crash_context = _build_crash_recovery_context(story)

    # Project-level prompt (.pralph/implement-prompt.md) + CLI --user-prompt
    project_prompt = state.read_phase_prompt("implement")
    guidance_parts = [p for p in [project_prompt, user_prompt] if p]
    if guidance_parts:
        prompt += "\n## Project context\n\n" + "\n\n".join(guidance_parts) + "\n"

    prompt += _spec_implement_context(state, story)

    # Rework context: include reviewer feedback when retrying a rejected story
    rework_context = _build_rework_context(state, story)

    # Compound learning: inject relevant past solutions (local + global)
    solutions_recall = ""
    if state.has_solutions() or state.has_global_solutions():
        solutions_ctx = _build_solutions_context(state, story)
        if solutions_ctx:
            recall = _safe_sub(COMPOUND_RECALL_SECTION, "solutions_context", _escape_template_vars(solutions_ctx))
            solutions_recall = "\n" + recall

    return prompt + crash_context + rework_context + solutions_recall + resume


def _build_rework_context(state: StateManager, story: Story) -> str:
    """Build context block with reviewer feedback for stories in rework status."""
    from pralph.models import StoryStatus

    if story.status != StoryStatus.rework:
        return ""
    feedback = state.read_review_feedback(story.id)
    if not feedback:
        return ""
    return (
        "\n## Reviewer Feedback (Previous Attempt)\n\n"
        "**This story was previously implemented but rejected during review.**\n"
        "Address the following feedback before re-submitting:\n\n"
        f"{feedback}\n"
    )


def assemble_review_prompt(
    state: StateManager,
    story: Story,
) -> str:
    """Build the prompt for reviewing a story implementation."""
    title = _escape_template_vars(story.title)
    content = _escape_template_vars(story.content)

    ac_lines = story.acceptance_criteria
    if ac_lines:
        ac_text = "\n".join(f"- {ac}" for ac in ac_lines)
    else:
        ac_text = "(no explicit acceptance criteria)"
    ac_text = _escape_template_vars(ac_text)

    # Load project-specific review guidance if present
    review_prompt_path = state.state_dir / "review-prompt.md"
    if review_prompt_path.exists():
        guidance = review_prompt_path.read_text().strip()
        review_guidance = f"## Project Review Guidelines\n\n{_escape_template_vars(guidance)}"
    else:
        review_guidance = ""

    spec_review = _spec_review_context(state, story)
    if spec_review:
        review_guidance = "\n\n".join(p for p in [review_guidance, spec_review] if p)

    prompt = state.resolve_prompt_template("review", REVIEW_PROMPT)
    prompt = _safe_sub(prompt, "story_title", title)
    prompt = _safe_sub(prompt, "story_content", content)
    prompt = _safe_sub(prompt, "acceptance_criteria", ac_text)
    prompt = _safe_sub(prompt, "review_guidance", review_guidance)
    return prompt


def _compact_story(s: "Story") -> dict:
    """Return a compact dict with only the fields needed for categorization."""
    d: dict = {
        "id": s.id,
        "title": s.title,
        "category": s.category,
        "priority": s.priority,
        "complexity": s.complexity,
        "dependencies": s.dependencies,
    }
    # Include a truncated content preview — enough for categorization
    if s.content:
        d["content_preview"] = s.content[:300] + ("..." if len(s.content) > 300 else "")
    return d


# Threshold for inlining stories JSON vs referencing by file path
_STORIES_INLINE_THRESHOLD = 40_000


def assemble_phase1_analyze_prompt(
    state: StateManager,
) -> str:
    """Build the Phase 1 analysis prompt."""
    pending = state.get_pending_stories()
    compact = [_compact_story(s) for s in pending]
    stories_json = json.dumps(compact, indent=2)

    if len(stories_json) > _STORIES_INLINE_THRESHOLD:
        # Too large to inline — write to file and reference it
        stories_file = state.state_dir / "phase1-stories-input.json"
        stories_file.write_text(stories_json)
        stories_json = (
            f"(Stories too large to inline — {len(pending)} stories. "
            f"Read them from: {stories_file})"
        )

    stories_json = _escape_template_vars(stories_json)

    prompt = state.resolve_prompt_template("implement-phase1-analyze", IMPLEMENTATION_PHASE1_ANALYZE_PROMPT)
    prompt = _safe_sub(prompt, "stories_json", stories_json)
    return prompt


def assemble_phase1_implement_prompt(
    state: StateManager,
    story_ids: list[str],
    implementation_order: list[str],
    architecture_context: str = "",
) -> str:
    """Build the Phase 1 implementation prompt."""
    all_stories = {s.id: s for s in state.load_stories()}
    phase1_stories = [all_stories[sid].to_dict() for sid in story_ids if sid in all_stories]

    prompt = state.resolve_prompt_template("implement-phase1", IMPLEMENTATION_PHASE1_IMPLEMENT_PROMPT)
    prompt = _safe_sub(prompt, "phase1_stories_json", _escape_template_vars(json.dumps(phase1_stories, indent=2)))
    prompt = _safe_sub(prompt, "implementation_order", _escape_template_vars(json.dumps(implementation_order)))
    prompt = _safe_sub(prompt, "architecture_context", _escape_template_vars(architecture_context))
    return prompt


# -- Compound learning prompts --


def _build_solutions_context(state: StateManager, story: "Story | None" = None) -> str:
    """Build solutions context for injection into other prompts.

    Merges both project-local and global (domain-matched) solutions.
    With story: searches using story title/category, includes up to 3 full docs.
    Without story (plan phase): includes summary of all solutions.
    """
    has_local = state.has_solutions()
    has_global = state.has_global_solutions()

    if not has_local and not has_global:
        return ""

    if story is not None:
        # Search mode: find relevant solutions for this story
        query_parts = [story.title]
        if story.category:
            query_parts.append(story.category)
        query = " ".join(query_parts)
        matches = state.search_all_solutions(query, max_results=3)

        if not matches:
            return ""

        parts: list[str] = []
        for match in matches:
            title = match.get("title", "?")
            source = match.get("_source", "local")
            source_label = " (global)" if source == "global" else ""
            content = state.read_any_solution(match)
            if content:
                if len(content) > 2000:
                    content = content[:2000] + "\n\n(... truncated)"
                parts.append(f"### {title}{source_label}\n\n{content}")
            else:
                tags = ", ".join(match.get("tags", []))
                parts.append(f"### {title}{source_label}\n\nTags: {tags}")

        return "\n\n---\n\n".join(parts)
    else:
        # Summary mode: compact overview of all solutions (local + global)
        summaries: list[str] = []
        local_summary = state.get_solutions_summary()
        if local_summary:
            summaries.append(local_summary)
        global_summary = state.get_global_solutions_summary()
        if global_summary:
            if summaries:
                summaries.append("\n### Global learnings\n")
            summaries.append(global_summary)
        return "\n".join(summaries)


def assemble_compound_prompt(
    state: StateManager,
    story: "Story",
) -> str:
    """Build the prompt for compound learning capture after implementation."""
    impl_summary = state.get_implemented_summary()

    prompt = state.resolve_prompt_template("compound", COMPOUND_CAPTURE_PROMPT)
    prompt = _safe_sub(prompt, "story_id", _escape_template_vars(story.id))
    prompt = _safe_sub(prompt, "story_title", _escape_template_vars(story.title))
    prompt = _safe_sub(prompt, "implementation_summary", _escape_template_vars(impl_summary))
    return prompt


# -- Guardrails system prompt --


def build_guardrails_system_prompt(phase: str, state: StateManager) -> str:
    """Combine project guardrails + phase-appropriate guardrails for --append-system-prompt."""
    parts: list[str] = []

    # Project guardrails (if they exist)
    project_guardrails = state.read_guardrails()
    if project_guardrails:
        parts.append(project_guardrails)

    # Phase guardrails
    if phase == "plan":
        parts.append(DEFAULT_GUARDRAILS)
    elif phase == "stories":
        parts.append(STORY_GUARDRAILS)
    elif phase == "implement":
        parts.append(CODE_GUARDRAILS)
    else:
        parts.append(DEFAULT_GUARDRAILS)

    return "\n\n".join(parts)


# -- Justloop prompts --


def assemble_justloop_prompt(
    state: StateManager,
    *,
    user_prompt: str,
    phase_state: PhaseState | None = None,
    plan_file: str = "",
    step_context: str = "",
) -> str:
    """Build the prompt for a justloop iteration.

    Templates may use {{user_prompt}}, {{completion_section}} (the structured
    result instructions) and {{plan_file}}. A custom template without
    {{completion_section}} gets the section appended.
    """
    resume = _build_resume_context(phase_state)

    completion = JUSTLOOP_COMPLETION_PLAN_FILE if plan_file else JUSTLOOP_COMPLETION_PLAIN
    prompt = state.resolve_prompt_template("justloop", JUSTLOOP_PROMPT)
    if "{{completion_section}}" not in prompt:
        prompt = prompt.rstrip("\n") + "\n\n{{completion_section}}\n"
    prompt = _safe_sub(prompt, "completion_section", completion)
    prompt = _safe_sub(prompt, "plan_file", _escape_template_vars(plan_file))
    prompt = _safe_sub(prompt, "user_prompt", _escape_template_vars(user_prompt))
    if step_context:
        prompt += "\n## Step Context\n\n" + step_context + "\n"
    return prompt + resume
