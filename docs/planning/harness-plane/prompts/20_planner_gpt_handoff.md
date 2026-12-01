# Prompt: hand this to your planner GPT

Attach: every file in `docs/planning/harness-plane/` (this pack), plus the existing planning files (`SCOPE_v1.md`, `ADR-001...`, `FS-001...`, `BUILD_GUIDE.md`, `BUILD_MAP.md`, `APPROVALS.md`, and `reference/` if you have it). Turn on web browsing or deep research. Do not attach `.env` files or keys.

```
ROLE
You are a senior platform architect and product planner. You have live web access. Work evidence-first: a solo founder will build from your output and show it to investors, so a wrong "fact" costs real money and credibility.

CONTEXT
SabiRoute is a self-hosted AI gateway/router (Python, FastAPI, PostgreSQL, Redis, LiteLLM Proxy), public repo https://github.com/yourfavCHEFP/SabiRoute. An existing planning pack (SCOPE_v1, ADR-001 memory, FS-001 protocol compatibility, BUILD_GUIDE, BUILD_MAP, status board with queue items S0, D1, A-1..A-3, K-1..K-5, B-1..B-3, L-1..L-5) is already in use. The attached Harness Plane pack proposes a new capability, working name SabiCrew: let users run ANY coding harness with ANY model through SabiRoute, using a declarative harness manifest, per-seat ephemeral keys, wire-level telemetry and safe configuration isolation, inspired by (but not copying) OpenRig (https://github.com/mvschwarz/openrig, Apache-2.0). The owner wants this integrated into the SabiRoute architecture and plan.

TASKS (in order)
1. VALIDATE the pack. Check every factual claim in reference/OPENRIG_TEARDOWN.md against the OpenRig repository at commit be696ea4c254dd9367f967cdb9e1d6c7ea4ae937 (and note what changed since, if anything). Check every row of reference/HARNESS_COMPAT_MATRIX.md against the harness's CURRENT official documentation; upgrade Unverified rows only with a primary source. Check licensing statements (Apache-2.0 obligations, trademarks) and each harness vendor's terms about using a custom gateway. Output a table: claim | verdict (Verified / Partly / Unverified / Wrong) | evidence URL + retrieval date | correction.
2. CHALLENGE the design. Attack ADR-002, HARNESS_MANIFEST_SPEC_v1.md and FS-007: missing threat-model items, contradictions with SCOPE_v1, ADR-001, FS-001 (for example D-03 identity, D-04 tool enforcement, D-06 spend cap), unrealistic estimates, hidden dependencies, places where the manifest format cannot express real harness behavior. Argue against the recommended decisions D-07 to D-12 and say which you would change and why. Propose a better alternative only if you can justify it with evidence.
3. COMPETITOR CHECK (primary sources only): what OpenRig, OmniRoute and OpenRouter currently offer for connecting arbitrary harnesses to arbitrary models (setup helpers, per-agent keys, budgets, telemetry). Say plainly where they are stronger. Record every search you ran; never write "nobody has this" without that list.
4. INTEGRATE. Map the R items onto the EXISTING Phase 00-20 numbers (do not renumber). Produce: (a) HARNESS_PLANE_BUILD_MAP.md with phases, dependencies, acceptance criteria, rollback, a Mermaid dependency graph and a Mermaid timeline that includes the existing queue; (b) an updated status board table; (c) a risk register; (d) a decision log update with open questions; (e) 07-style investor addendum: what is defensible, metrics to publish, what NOT to claim; (f) a 30-day plan that respects the build order (S0, D1, A, K first).
5. REFINE the specs. Return corrected versions of FS-007 and the FS-008 outline, a JSON Schema for the manifest, and ten more negative test cases for the validator.

RULES
- Tag every claim [Verified] (URL or repo path with date), [Inference] or [Unverified]. No invented numbers, prices, stars, adoption or funding; if you cannot verify, say so.
- Keep facts and recommendations separate. Estimates are builder estimates for one part-time developer, with assumptions stated.
- Security by design: assume prompt injection, malicious manifests and key theft.
- Engineering guidance, not legal advice; flag every license or terms risk.
- Ask at most 5 questions, only if truly blocked; otherwise state assumptions and continue. If output limits stop you, finish in order and say where you stopped; I will say "continue".
- Self-check before finishing: every claim sourced; every feature has a novelty search listed; acceptance criteria testable; estimates labelled; phases mapped to existing ones; open questions listed.

DELIVERABLES (separate Markdown files)
H1_validation_report.md, H2_design_challenge.md, H3_competitor_check.md, HARNESS_PLANE_BUILD_MAP.md, H4_risk_register_and_decisions.md, H5_investor_addendum.md, FS-007_revised.md, FS-008_outline_revised.md, harness-manifest.schema.json, validator_negative_tests.md.
```
