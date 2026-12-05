# FS-007: Per-protocol endpoint and alias management

- **Status:** **Accepted (2026-12-05, owner).** All four open questions answered with their defaults; the build follows the implementation order below.
- **Date / owner:** 5 December 2026 / SabiRoute owner
- **Tier:** B. Opens the row "Endpoint/alias management per protocol" in
  `artifacts/omniroute-reverse-engineering-2026-12-04.md` §3.
- **Effort:** 3.5 agent-days (estimate; the read surface is most of it)
- **Depends on:** FS-001 (approved 2026-12-02, in progress) for the protocol surfaces it manages; Tier A **A5 (protocol translator view)**, which is **built**. §3 states the gate as "follows FS-001; build after the translator (A5)" — both conditions are satisfied, which is why this spec exists rather than staying parked.

## Problem and verified evidence

Today there is **one alias namespace for every protocol**. A name resolves identically whether it arrived on `/v1/chat/completions`, `/v1/messages`, or `/v1/responses`:

- `_resolve_target` (`src/sabiroute/api/completions.py:164`) takes `(state, model)` only — no protocol. It tries a deployment alias, then a combo, then a policy (`completions.py:173`, `:186`, `:198`).
- The protocol routers are flag-gated and otherwise unparameterised: `messages_protocol_enabled()` and `responses_protocol_enabled()` gate `app.include_router(...)` (`src/sabiroute/main.py:250-264`).

So an operator cannot say "on the Anthropic surface, `sonnet` means this deployment". They can only add a name to the single shared namespace, where it applies to every protocol at once. OmniRoute exposes per-endpoint management (`endpoint`, `api-endpoints`, `api`, `api-manager/routing`); ours has the shared namespace only.

`GET /v1/models` (FS-003) advertises that shared namespace, which makes the gap visible to clients rather than merely internal.

## Goals and non-goals

**Goals**
1. A per-protocol alias declared in validated config, resolved **before** the shared namespace, so it never changes the meaning of an existing name on another protocol.
2. An honest read surface: `GET /admin/api-endpoints` listing every effective alias, the protocol it belongs to, what it resolves to, and whether it came from config or the shared namespace.
3. Startup validation: an unknown `protocol`, an alias pointing at an unresolvable name, and a duplicate within one protocol are startup errors naming the file and the entry.
4. The console gains a read-only **Endpoints** view.

**Non-goals**
- Writing endpoints through the console. The console stays read-only, pinned by existing tests; aliases are config-declared, exactly as combos and policies are.
- A general "API manager" with publish/unpublish. Two protocols and one mapping shape is the slice.
- Rewriting the shared namespace. It remains the fallback and keeps working unchanged for every existing caller.
- Any change to `GET /v1/models` semantics without the owner's answer to Q1 below.

## Design (proposed)

**Configuration** — a new `protocol_aliases:` section, validated at startup like every other section:

```yaml
protocol_aliases:
  messages:
    sonnet: sabiroute-kimi
    opus: sabiroute-gemini
  responses:
    sonnet: sabiroute-openai
```

**Resolution order** for a request on protocol P:

1. `protocol_aliases.P.<name>` if present and P is enabled.
2. The shared namespace, unchanged (deployment alias → combo → policy).

A per-protocol alias shadows the shared name **only on its own protocol**. That is the whole point and the property most worth testing: adding `messages.sonnet` must not change what `sonnet` means on `/v1/chat/completions`.

**Read surface** — `GET /admin/api-endpoints`: per entry, the protocol, the alias, the resolved target(s), the source (`config` or `shared`), and the flag state of the protocol. Declares freshness like every other console source.

**Validation at startup** — mirrors FS-003's allowlist rules: an unknown protocol key, an empty alias, a target that resolves to nothing, and a duplicate alias within one protocol each fail startup naming the file and entry. A protocol that is disabled may still carry aliases; they are listed as inert, not rejected, because a flag flip must not require a config edit.

## Acceptance

- A per-protocol alias resolves on its own protocol.
- The same name on a different protocol still resolves through the shared namespace, unchanged.
- A per-protocol alias never shadows a name on a protocol it does not belong to.
- An unknown protocol key, an unresolvable target, and an in-protocol duplicate each fail startup with the file and entry named.
- `GET /admin/api-endpoints` declares freshness and lists inert (disabled-protocol) entries as inert rather than hiding them.
- The console view renders, is reachable, appears in the a11y census, and sends no mutating request.
- Existing behaviour is untouched when `protocol_aliases` is absent: the whole current suite must pass with no change.

## Open questions for the owner

1. **Should a per-protocol alias appear in `GET /v1/models`?** Default: **shared namespace only in v1**; a per-protocol `/v1/models` is follow-on work once the aliasing exists.
2. **Does a per-protocol alias accept the same target forms as the shared namespace** (deployment, combo, policy)? Default: **yes, all three** — a narrower form would surprise an operator who already knows the shared rules.
3. **When a protocol flag is off, is its alias set inert or an error?** Default: **inert and listed**. A flag flip should not require a config edit, and the inventory must not hide configured intent.
4. **Should shadowing ever be a startup error?** Default: **no.** Shadowing is the feature. But it is worth the owner saying so, because a silent shadow is exactly the kind of change that surprises an operator debugging a routing difference.

## Approval

- [x] Open questions 1–4 answered or defaults accepted.
- [x] I accept that this document adds an `A7` row to `SCOPE_v1.md`'s additions table (numbering to be confirmed against the table at acceptance).
- [x] I accept that the console stays read-only and endpoint writes stay in config.
- [x] I accept that per-protocol aliases shadow the shared namespace on their own protocol only.

## Implementation order (after acceptance)

1. Config section, typed and validated at startup, with tests for each rejection. 2. Resolution step in `_resolve_target` with the shadowing property pinned by test. 3. `GET /admin/api-endpoints` + freshness. 4. Console **Endpoints** view + a11y census. 5. Docs: a section in `docs/deployment.md` and an alias row in the routing docs.
