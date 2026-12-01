# Stage 2 — Advisor Assessment

**SabiRoute Dashboard Expansion, BrewKeg Integration & OmniRoute Adaptation**
Lens: the *what* and the *why* — is this worth building, for whom, in what order. Design detail → dev.design; feasibility → dev.build.
Status: Stage 2 of 5. Assessment only. No code, config, commit or migration changed. On `feat/sabiroute-routing-foundation`.
Evidence tags per `docs/planning/README.md`. Sources: Stage 1 investigation (2026-11-30), `console-v4.1-spec.md` (owner-approved 2026-11-28), planning README.

## 1. Is this the right thing now?

**For.** The emptiness is the problem, and the dashboard is how you *see* it. This branch has no dashboard at all — `web/` is SabiChat, a chat client [V: Stage 1 §2.1]. Zero of 14 aliases have runtime evidence; the one recorded test (2026-10-10) failed with `AUTHENTICATION_ERROR`, and config moved after it [V: §2.4]. A first-time self-hoster opens the product and cannot tell whether the gateway will ever answer a call. The observability surface is the product's face; today there is none.

**Against.** `BUILD_MAP.md:117` sequences the dashboard at Phase 15, "over verified telemetry", after Phase 02 provider evidence — which is absent [V: §2.5]. A *usage* dashboard over zero verified traffic renders a beautiful frame of zeros and unknowns. That is the concrete premature risk.

**Commit.** Build the dashboard now — but build the **honest first-run surface, not the usage dashboard.** The version worth building makes the emptiness *legible* (what is configured, what is actually verified, the one next step to a first call) instead of decorating around it. Usage analytics (daily stats, heatmap) stay Phase-15-gated; they are a different bet about what fills the frame.

## 2. Smallest version that is genuinely useful AND honest

One Home page that answers three questions truthfully on the first screen:

1. **"Can I make a call?"** — Quick Start: base URL, copyable curl, and a prerequisite checklist showing ✓/✗/**unknown** with the reason. With 0 verified providers it shows real ✗/unknown, not decoration [V: v4.1 §3].
2. **"What is my gateway made of?"** — the Obsidian topology of the 14 configured aliases, state-coloured from `/admin/health`, with `unknown` as a first-class state (today, most of them). This is the differentiator [W: OmniRoute advertises no such view — Stage 1 §1.2].
3. **"What has it actually done?"** — Recent Requests from a bounded in-memory deque (six fields, admin-auth, no content) [v4.1 §4]; its empty state is honest at zero traffic.

Plus the light/dark toggle. **Excluded from the floor:** daily stats, heatmap, activity roadmap (Phase-15 data); language switching (defer); restart/shutdown (a separate bet — §3). The floor holds because every panel renders truthfully with zero verified providers and zero traffic: nothing here requires a lie by omission.

## 3. Rank by value; cut and trap

Caveat: I was not given the directive's enumerated 11-item deliverable list; I rank the 11 candidate features enumerated in Stage 1 §4.1–4.2, the only 11-item list in my evidence. If the directive's numbering differs, this value order still applies to the corresponding features.

1. **Quick Start + status-honest checklist** — the entire first 30 seconds. [Adopt]
2. **Obsidian topology** — the map and the differentiator. [Adopt]
3. **Recent Requests** — explains *why* a route was chosen; cheap; honest empty state. [Adopt]
4. **Light/dark toggle** — near-free, real. [Adopt]
5. **Setup as a Home section** — placement of #1; already in v4.1. [Adopt]
6. **Sidebar shell / active-pill nav** — the frame; v4.1 already specifies a colour-blind-safe variant. [Adopt]
7. **Daily usage statistics** — valuable, but Phase-15-gated by data *and* by BUILD_MAP. [Adapt — after the aggregate endpoint]
8. **Activity heatmap** — same gate, plus a `created_at`-leading index the store lacks. [Adapt — later]
9. **Exit / restart + shutdown lifecycle** — real utility, but this is the one control that stops the product: three gates, two mutating endpoints. Its own reviewed slice, not Home polish. [Adapt — separate slice]
10. **Language switching** — no i18n framework; cross-cutting refactor of every string incl. server messages; against developer-first D-01. [Defer]
11. **Credit/balance display** — wrong product category (D-01, D-05). [Reject]

**Cut outright:** credit/balance (#11); the "22 strategies / 394 providers" reframe (out of scope).
**Trap that looks valuable:** **language switching** — reads as polish, is a repo-wide refactor with no framework. Second trap: **the activity heatmap** — reads as "the BrewKeg thing everyone wants," is blocked on an aggregate endpoint + index, so it silently becomes a beautifully-rendered empty grid. Third trap: **folding restart/shutdown into "Home polish"** — it is a remote-stop surface, not polish; keep it separately gated.

## 4. B1 — accept description-only BrewKeg [U], or insist on authenticated access?

**Recommendation: accept description-only, labelled [U], for framing only — no BrewKeg-derived feature enters approved scope on the strength of an unread screen.**

*Cost if we accept and are wrong:* we might adapt a *pattern* the real page does not use, or miss a layout idea. Low — the deciding question is already answered without the page: BrewKeg's frame is *credit/balance* for a paid reseller [I: Stage 1 §1.1], and SabiRoute has no balance (D-05). We copy only structure, which is cheap to change.

*Cost if we insist and are wrong:* we block the expansion on access to a screen whose *frame we already reject*, spending an owner round-trip to verify something we would not build. High relative to the yield.

Reading the page would refine a pattern we already adapt; it cannot settle a go/no-go we have already decided on category grounds.

## 5. Who is the first user, and what do they do in thirty seconds?

The first user is **the developer who just self-hosted SabiRoute** — developer/small-team per D-01 [V], arriving from the README or Quick Start with a gateway on localhost and no idea whether it will talk to a provider.

Their thirty seconds: open the console, see the base URL and the curl snippet, copy it, then read a checklist that tells them truthfully that **zero providers are verified** and *why*. Their next action is to fix the one ✗ — not to admire a chart. The page's first job: convert "is this alive?" into "here is the one thing to fix."

## 6. Outcome statement + the metric

**Outcome:** A first-time self-hoster opens one Home page and, in under a minute, sees the truth of their gateway — what is configured, what is actually verified, and the exact next step to a first successful call — instead of guessing or reading logs.

**Metric:** *time-to-first-successful-request for a new install*, measured console-open → first HTTP 200 through the gateway, **target under one minute**. If that number does not move, the dashboard is decoration however it looks.
