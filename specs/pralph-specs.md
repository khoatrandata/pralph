# Spec system

A spec is two files in `specs/`: `<name>.spec.yaml` holds the requirements and decisions, and `<name>.md` holds the prose.

A requirement is a given, a when and a then, with a stable id `<name>-NNN` that is never renumbered or reused. A live requirement names the test files that verify it, and each of those files contains the id.

`pralph spec check` fails on a spec that breaks these rules. `pralph spec list` shows each requirement with its state, `pralph spec stale` lists specs whose code changed after the spec did, and `pralph spec new <name>` writes a template.

Requirements are written from the intended behaviour and from incidents. The code only checks them, because a requirement copied from the code copies its bugs.

A story names the requirements it implements in a `requirements` list. The implement and review prompts then carry those requirements, and `pralph spec uncovered` lists the live ones that no story names.

`pralph spec write <name>` has Claude write or amend a spec. The loop ends when Claude signals completion and the spec passes its check, leaving out the verifier problems of tests that the implementation still has to write. Authoring does not write those tests: `spec check` reports `UNVERIFIED` and `VERIFIER` until they exist.
