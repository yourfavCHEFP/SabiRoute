# Prompt: Slice A, evidence and explainability (features 1 to 4)

Two parts. Use Part 1 now. Use Part 2 only after the specs it produces are marked Accepted in `APPROVALS.md`.

## Part 1: write the specs (no code)
```
ROLE
You are a careful engineer and technical writer in the SabiRoute repository. Follow CLAUDE.md. This is Slice A from docs/planning/SCOPE_v1.md: features 1 (capability evidence and provider-contract registry), 4 (explainable route-decision record), 3 (cost provenance and budget reconciliation), 2 (fallback failure drills and circuit-breaker state). Read docs/planning/README.md, SCOPE_v1.md, BUILD_GUIDE.md (feature spec template), BUILD_MAP.md (phases 02, 05 to 07, 10 to 12, 14), and ONLY the sections for these four features in docs/planning/reference/03_feature_catalog.md.

TASK
Write specs using the BUILD_GUIDE feature spec template, saved as:
- docs/planning/FS-002_capability_evidence_and_route_decision_record.md (features 1 and 4 together)
- docs/planning/FS-003_cost_provenance.md (feature 3)
- docs/planning/FS-004_failure_drills.md (feature 2)
Each spec must include: base commit (run `git rev-parse HEAD`), existing phase numbers, verified evidence with file:line, goals and non-goals, design, data model changes (migrations, nullable columns, defaults), API and config surface, security and privacy, acceptance tests, a benchmark plan with fixtures, failure modes and rollback, dependencies, estimate with assumptions, open questions with safe defaults, and an Approval block. Status: Proposed.

RULES
- No code and no schema changes in this step. You may read any file; you may create only the three spec files.
- Tag claims [Verified], [Inference], [Unverified]. Unknown prices or capabilities stay unknown; never turn unknown into zero or true.
- Stay inside Phase mapping; do not renumber phases. Do not touch memory (ADR-001) or protocol work (FS-001).
- Do not edit status lines or APPROVALS.md.

REPORT
List the three files, the biggest open questions, and any conflict you found between documents and the code. Then STOP for owner approval.
```

## Part 2: implement (only after specs are Accepted)
```
ROLE
Implement Slice A exactly as specified in the Accepted documents FS-002, FS-003 and FS-004. Follow CLAUDE.md and docs/planning/README.md (precedence and stop conditions).

AUTHORIZATION (owner edits)
- Branch: feat/slice-a-evidence. Commit by explicit path, one logical change per commit, tests with the code they cover. No push, merge or force-push.

ORDER
1. FS-002 (capability evidence and route-decision record).
2. FS-003 (cost provenance).
3. FS-004 (failure drills).

METHOD
- Preflight: clean tracked tree (otherwise stop), record the baseline test result.
- Test first for each acceptance criterion. Migrations additive and reversible. Defaults unchanged unless the spec says otherwise.
- Run the full test suite after each feature. Run the benchmark plan from the spec on synthetic fixtures only; no live provider calls unless the owner has set a spend cap in this prompt.
- After each feature: update only the status board row in docs/planning/README.md to "In review", and write the report below.

STOP AND ASK if a change would alter a public API, stored data, authentication behavior, or if a spec assumption proves wrong.

REPORT PER FEATURE
What changed (files), evidence (test names and results), benchmark output with fixture hash, limitations, and exact review commands. No claim of superiority, savings or prevention without the published benchmark protocol.
```
