# Stage 3 — Joint Agreement (dashboard expansion)

**Project:** SabiRoute dashboard expansion, BrewKeg integration, OmniRoute adaptation
**Stage:** 3 of 5 → mobilising into Stage 5
**Date:** 2026-11-30
**Branch:** `feat/sabiroute-routing-foundation` @ `33d1e5a`, 148 uncommitted paths preserved, untouched by this document.

**This document supersedes no prior artifact.** It records decisions that override two standing
positions — `BUILD_MAP.md`'s Phase-15 gate and Stage 1 §4.3's four-mode selector — and those
overrides are made through new owner decisions D-07 and D-08 in `docs/planning/SCOPE_v1.md`,
not by editing the documents themselves.

## Inputs

Three independent Stage 2 assessments, written blind, none having read another's output:

| Lens | Artifact | Size | Tags |
|---|---|---|---|
| build | `artifacts/dashboard-expansion/STAGE-2-ASSESSMENT-BUILD-2026-11-30.md` | 41,885 b | V=32 W=2 I=9 U=4 |
| design | `artifacts/dashboard-expansion/STAGE-2-ASSESSMENT-DESIGN-2026-11-30.md` | 37,268 b | V=14 W=17 I=21 U=3 |
| advisor | `artifacts/dashboard-expansion/STAGE-2-ASSESSMENT-ADVISOR-2026-11-30.md` | 7,054 b | U=2 |

Independence is evidenced, not asserted: both dev.build and dev.design recorded that the advisor's file appeared in the directory mid-session and that they saw the filename only and did not open it. dev.design logged `[U]` against "whether dev.build would find a daily-aggregate query cheap" rather than inventing a view.

## How this stage was resolved (honest deviation)

Stage 1 §6 assigned dispute resolution to `orch.lead`. **That did not happen.** The owner gave direct direction on both contested items in the same message that requested Stage 3, so Lead arbitration would have re-litigated a settled question. Recorded here as a deliberate deviation, not an oversight: **Stage 3 was resolved by operator recommendation + owner direction.** The Lead retains its Stage 5 coordination role.

Precedence: per `docs/planning/README.md`, `owner decisions > accepted ADR/FS > SCOPE_v1 > BUILD_MAP > BUILD_GUIDE`. The owner decisions below are therefore recorded in `SCOPE_v1.md` as D-07 and D-08, because each contradicts a standing document and would otherwise be silently overridden by a builder following BUILD_MAP.

---

## Decision 1 — The four topology modes: NOT BUILT

**Owner direction:** agrees with dev.design.

**Decision:** The Models / On / Auto / Off selector is **not shipped in any form.** Its replacement is dev.design's count-bearing map filter (`All routes (n)` / `Serving now (n)` / `Needs attention (n)`), sourced from `/admin/health` — no new endpoint — with a permanent visible caption stating that it filters what the map draws and does not start, stop or reroute traffic.

**Why dev.design's objection wins.** Three of the four words already carry other meanings in this product, and a caption cannot outrank a label. A control whose default reading is "I have changed my routing" is a defect regardless of its legend.

**Tradeoffs.**
- The original directive asked for four *user-selectable* modes. We are shipping one three-state filter instead. **Any acceptance criterion naming Models/On/Auto/Off must be amended** or it will fail at review.
- We lose the ability to express "show me only this model family" in one click. Mitigation: the filter is the count-bearing subset that maps to real user questions; per-alias filtering belongs on the Route detail page.
- We gain a control that cannot be mistaken for a mutation, and one definition of "needs attention" shared with the sidebar badge.

**Rejected alternative:** Stage 1 §4.3's "Off means hidden from the view". Rejected because it asks copy to outrank a label.

---

## Decision 2 — Build the full surface now; the Phase-15 gate is overruled

**Owner direction:** ignore the advisor's verdict; keep building; everything needed on the dashboard now.

**Decision:** The dashboard is built now on this branch, **including usage analytics** (daily statistics, activity-over-time, Recent Requests). The `BUILD_MAP` Phase-15 position — "dashboard *over verified telemetry*", sequenced after Phase 02 provider evidence and depending on Phases 07/10–12/17 — is **overridden by owner decision D-08**.

**What this costs, stated plainly.** The advisor was not wrong. Zero of 14 aliases have runtime evidence; the one recorded provider test failed with `AUTHENTICATION_ERROR` and config moved after it. A usage dashboard built now will render over an empty or near-empty ledger. The advisor's concrete fear — *"a beautiful frame of zeros and unknowns"* — is a real outcome of this decision.

**How the risk is contained rather than denied.** The owner's instruction is to build everything, not to lie about it. Therefore these are binding on Stage 5, not optional polish:
1. `unknown` is a first-class state everywhere, rendered as `unknown`, never as `0` or as a pass.
2. Quick Start shows a ✓/✗/**unknown** checklist with the reason, and with zero verified providers it shows real ✗/unknown.
3. Every panel carries an "as of" time and a `Stale` state.
4. **Every time-series carries its left edge** — the first day the ledger recorded — in a visible caption.

**Tradeoffs.**
- **Gained:** the observability surface exists and makes the emptiness legible now; the team stops building blind; the "no dashboard at all" finding of Stage 1 is closed.
- **Risked:** a dashboard built before provider verification can imply a correctness the gateway does not yet have. Contained by the four rules above and by read-only scope.
- **Deferred:** nothing on the surface, but the *data* behind analytics may be thin for weeks. Charts must say so.

**Security consequence.** BUILD_MAP sequences the dashboard after Phase 17 security hardening. Building now means it lands before that. Binding mitigation: **the dashboard is read-only in this slice — no mutating endpoints, no lifecycle controls, no writes.** The exit/restart/shutdown control is explicitly *not* in scope (dev.design's §3 treats it as its own reviewed slice; that stands).

---

## Decision 3 — Charts: labelled daily column strip, not a heatmap

**Owner direction:** operator's call.

**Decision:** Reject the calendar heatmap. Adopt dev.design's **labelled daily column strip**, with two amendments.

**Why not the heatmap.** Its encoding is colour-only, its values are hover-only, and its best visual case at near-zero traffic is an empty rectangle. Colour-only is inaccessible by construction; columns carry a *length* channel as well as colour, so they survive greyscale and colour-vision deficiency.

**Amendment 1 — the ≥7-day gate becomes a claim-gate, not a render-gate.** dev.design proposed rendering nothing until 7 days of history exist. The owner wants the full surface now, so:
- The **columns always render** from day one.
- The **trend/comparison sentence** ("+18% vs the previous 14 days") is withheld until ≥7 days, replaced by "Comparison needs 7 days of history — N so far."
- Reason for the split: dev.design's gate protected against claiming a trend from three points. We can render data honestly *and* refuse the claim; the two are separable.

**Amendment 2 — the left-edge caption is mandatory, not decorative.** Every time-series states its window and its first recorded day. A chart whose left edge is unknown is a lie about its own completeness.

**Rejected:** the advisor's "gate analytics to Phase 15". Overruled by D-08, but the honesty rules above are adopted from it.

**Tradeoffs.**
- We give up the GitHub-style "density at a glance" affordance that OmniRoute-derived designs imply. If the owner later wants calendar density, it is added as a *second* view over the same endpoint — the data contract does not change.
- Columns are marginally less novel; they are markedly more defensible in review and accessible without extra work.

---

## Recorded dissent

- **orch.advisor** — "build the honest first-run surface, *not* the usage dashboard; usage analytics stay Phase-15-gated." **Overruled by owner (D-08).** Its honesty rules are adopted as binding constraints. It was right about the risk; the owner has accepted that risk explicitly.
- **dev.design** — declines to draft semantics for the four-mode control. **Accepted** (D-07), and it is why the replacement spec in its §1.4 is used verbatim.
- **dev.build** — feasibility positions stand as written; its refusals to estimate are carried into Stage 5 as explicit open questions rather than being filled in by assumption.

## Consequences carried into Stage 5

1. Owner decisions **D-07** and **D-08** are recorded in `docs/planning/SCOPE_v1.md`.
2. The dashboard is **read-only** in this slice. No mutating endpoints, no lifecycle controls.
3. Four Stage 1 §4 rows are missing and now in scope: the map detail strip, the freshness/`Stale` contract, Home's unreachable state, and a Route detail page.
4. **Open owner questions unchanged:** B1 (BrewKeg authenticated access vs description-only `[U]`), B3 (spend cap for provider verification, D-06).
5. **Nothing is committed.** 148 pre-existing uncommitted paths are preserved; new work lands as further uncommitted changes for owner review.
