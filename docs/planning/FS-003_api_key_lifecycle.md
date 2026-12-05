# FS-003: API-key lifecycle — list and allowlist

- **Status:** Accepted (2026-12-04, owner). Implementation may start.
- **Date / owner:** 4 December 2026 / SabiRoute owner
- **Existing phases:** 09 (authentication and API keys), 04 (virtual models), 11 (capability derivation), 15 (admin console), 18 (regression tests)
- **Base commit:** `9e09d8e` (`origin/main` head on 2026-12-04)
- **Scope source:** none. This resolves the open decision named in `artifacts/omniroute-reverse-engineering-2026-12-04.md` §6 and expands FS-001's M0 (`GET /v1/models`). Accepting it amends `SCOPE_v1.md` (see §Approval).
- **Effort:** estimate, not a measurement: about 5 ideal days.

## User and task

An operator issues keys to a small number of projects and needs two things they cannot do today without reaching the store by hand: see the keys they have issued, and restrict a key to the models it is allowed to use.

## Problem and verified evidence

**[Verified by inspection, `9e09d8e`]**
- `ApiKeyRecord` (`src/sabiroute/security/keys.py:20`) fields: `key_id`, `key_hash`, `project_id`, `name`, `created_at`, `revoked_at`, `metadata`, `lineage_id`. **There is no allowlist field.** Its docstring says it is "persistable, non-secret client key metadata and one-way digest" — a deliberate exclusion.
- `ApiKeyStore` protocol exposes `create`, `get`, `revoke`, `rotate`, `get_rate_limit` / `set_rate_limit`, `get_budget` / `set_budget`, usage and snapshot methods. **There is no `list_keys`.** Enumerating keys is currently not expressible through the store contract.
- Admin routes include `POST /admin/api-keys`, `/{id}/rotate`, `/{id}/revoke`, `GET|DELETE /{id}/rate-limit`, `GET /{id}/usage`, `GET|DELETE /{id}/budget`. There is **no** `GET /admin/api-keys`.
- Admin auth: admin endpoints are gated on `SABIROUTE_ADMIN_KEY`; client keys are refused. Issued plaintext is returned only at issuance (`src/sabiroute/security/keys.py` module docstring).
- `GET /v1/models` exists nowhere (`FS-001` §Problem). Its only sensible source of truth is the key's allowed set.
- Routing eligibility is computed in `routing/router.py` / `capabilities.py` from the request's requested model. It does **not** consult the key.

**[Inference]** Without an allowlist field, per-key model access is either impossible or would be bolted on as `metadata["allowed_models"]` — untyped, unvalidated, silently mutable, and invisible to routing. That is exactly the drift this document exists to prevent.

## Goals and non-goals

**Goals**
1. `GET /admin/api-keys` — paginated list of non-secret key metadata (no digest, no plaintext).
2. An explicit, typed `allowed_models: tuple[str, ...] | None` on `ApiKeyRecord` (`None` = all models; an unchanged key keeps its current behaviour).
3. Startup validation: every name in every allowlist resolves to a virtual model or combo in `config.yaml`; an unknown name is a **startup error**, not a runtime 404 an operator discovers later.
4. Routing enforcement in the **eligibility** step, not the scoring step: a request for a model outside the key's allowlist fails closed with a named failure class (`model_not_allowed`), before any LiteLLM call.
5. `GET /v1/models` returns exactly the caller's allowed models (or all, for `None`). This is FS-001's M0 made concrete.
6. Console view "Keys": list, per-key budget usage, rate-limit state — read-only.

**Non-goals (first release)**
- Console key creation, rotation or revocation. **The console stays read-only.** Those are already `POST`/`DELETE` admin endpoints and the console is pinned against mutating requests; adding a write path is a separate decision with its own security review.
- A full RBAC or tenant system. This is a per-key allowlist, not roles (SCOPE_v1 deferral: "Tenant RBAC, SSO, compliance pack").
- Backfilling allowlists from historical usage. Absence stays `None` = all models; it is not inferred.

## Design

**Schema** — an additive column, never a rewrite:

| Layer | Change |
|---|---|
| `ApiKeyRecord` | `allowed_models: tuple[str, ...] \| None = None` appended last (frozen dataclass; defaults keep every existing constructor call valid) |
| `InMemoryApiKeyStore` | stores the field as given |
| `PostgresApiKeyStore` | one additive migration to a nullable `text[]` column (`allowed_models`); `NULL` = no restriction. **An existing row is never filled in.** |
| Serialization | the digest stays out of every read path; `key_hash` is not in the list payload |

**Enforcement** — the router's capability step gains one predicate:

```
allowed = record.allowed_models
if allowed is not None and requested_model not in allowed:
    raise ModelNotAllowed(key_id=<id>, requested=<model>, allowed=<tuple>)
```

Classified as `client` in CLAUDE.md §7 terms (the *client* asked for something its key cannot have), HTTP 403 with `type: model_not_allowed`. A 403 is not a fallback trigger: no deployment is tried, because no deployment could satisfy it.

**Why eligibility, not scoring.** CLAUDE.md §6: "Order: capability eligibility → health eligibility → policy → routing score." An allowlist is a capability of the *requester*, not the deployment, so it belongs before health and before scoring. A request that reaches scoring and is then rejected has already paid the cost of selection for a request that can never succeed.

**Validation at startup.** `config/validation.py` already resolves virtual models and combos at load. A second pass cross-checks every allowlist name against that resolved set. An unknown name is a startup error naming the key, the model and the config file.

**Read surface.**
- `GET /admin/api-keys?limit=&offset=` → `{items: [{key_id, project_id, name, created_at, revoked_at, lineage_id, allowed_models}], count}`, paginated, no digest.
- `GET /v1/models` → `{object: "list", data: [{id, object: "model", owned_by: "sabiroute"}]}`, exactly the caller's allowed set. **Requires client-key auth** (not admin key), unlike the admin routes.

**Console view.** "Keys" group in the read-only console, same freshness contract as every other view; **no credential is named or embedded** — the existing secret test covers this.

## Tests

- `allowed_models=None` on a key → identical behaviour to today (regression: the entire existing suite is this test).
- Allowed model → routed; disallowed model → 403 `model_not_allowed`, and **LiteLLM was never called** (stub client asserts zero calls).
- YAML with an unknown allowlist name → startup error which names the file, the key and the model.
- Postgres migration: pre-existing row after migration has `NULL`; a `NULL` row can still authenticate and use every model.
- `GET /v1/models` with an allowlist returns exactly that set; with `None` returns the catalog; with no auth is 401; with an admin key is 403 (wrong credential class).
- `GET /admin/api-keys` never returns `key_hash` or plaintext (assertion on the literal field name, not just absence of substrings).
- Pagination: 5 keys, `limit=2` → 3 pages, stable ordering by `created_at`, `key_id`.
- Console: read-only, freshness-declared, freshness census and a11y census extended.

## Acceptance

Accepted when the owner fills the Approval block and changes the status line to `Accepted (YYYY-MM-DD, owner)`. Acceptance also amends `SCOPE_v1.md`. **No code, including the migration, ships before that line changes:** a schema migration is the hardest thing here to undo.

## Open questions for the owner

1. **`allowed_models=None` means "every model".** This makes accepting the document a no-op for every existing key. Should the default be the opposite (an explicit allowlist required for new keys, `None` grandfathered)? Default: `None` = all; the opposite turns a routine key refresh into a 403 an operator did not cause.
2. **Should a combo in the allowlist imply its deployments?** An allowlist names virtual models or combos, **not** raw deployments — deployments are an implementation detail and a key pinned to one is pinned past the router. Default: yes, virtual models and combos only.

   **AMENDED 2026-12-05 (owner):** a **raw deployment name is accepted**, which is the opposite of the default written here. The reason is empirical: `model_name` in `config.yaml` *is* the deployment name (`sabiroute-groq`, `sabiroute-openai`), and it is the string operators copy out of that file into an allowlist. Refusing it would turn the most likely correct action into a startup error, and the error would be correct-looking while rejecting the real catalogue. A combo still implies its deployments at resolution time; a deployment name pins that one deployment, which is a choice the operator is allowed to make knowingly.

   The resolution-time consequence is real and stated: an allowlist naming a **combo** stays valid when the combo's members change, while an allowlist naming a **deployment** does not follow the router. That is the trade the owner accepted.
3. **403 vs 404 for a disallowed model.** `404 model_not_found` hides the catalog from an unauthorized key; `403 model_not_allowed` tells the client the model exists but is not theirs. Default: **403**, because the client already authenticated and the failure is a policy decision, not a lookup miss.
4. **Does `GET /v1/models` belong here or in FS-001 M0?** Default: here — it is the allowlist's read surface and shipping it twice is how the two diverge.

## Approval

- [x] Open questions 1–4 answered or defaults accepted (`None` = all models; virtual models, combos **and raw deployment names** — 2026-12-05 amendment to Q2; 403 `model_not_allowed`; `/v1/models` ships here, not in FS-001 M0).
- [x] I accept that this document amends `SCOPE_v1.md`.
- [x] I accept a nullable additive column on `api_keys` with `NULL` meaning "all models", and no backfill.
- [x] I accept that eligibility enforcement lives before health and scoring.
- [x] I accept that the console remains read-only and key writes stay at the existing admin endpoints.

Approved by: SabiRoute owner  Date: 2026-12-04  Conditions: none

> **Recording note.** Entered by the agent on the owner's explicit instruction of 2026-12-04 ("Accept both"). The owner did not hand-type this block; the acceptance is the owner's.

## Implementation order (after acceptance)

1. `ApiKeyRecord` field + both stores + migration + regression tests. 2. Startup validation + tests. 3. Eligibility predicate + 403 + "LiteLLM never called" test. 4. `GET /admin/api-keys` + `GET /v1/models` + tests. 5. Console view + a11y/freshness tests. 6. Docs: `docs/admin-dashboard.md` key section, docs/authentication.md allowlist section, README phase 09 row note.

## Dependency on FS-002

None in either direction. FS-002 can ship first; it does not consult allowlists. FS-003 changes routing eligibility; a webhook delivered for a `request.failed` that was actually a `model_not_allowed` 403 is correct under FS-002's rule ("named failure category other than client" — a 403 is classified `client`, so it does **not** fire a webhook). No order constraint.

## Decision record

| # | Question | Decision (owner, 2026-12-05) | Where it is enforced |
|---|---|---|---|
| — | Stale allowlist row at boot: fail closed (503) or hard-exit the process? | **Fail closed, 503.** One bad row may not take the gateway down; the fault is logged at the startup boundary and key management refuses rather than serving grants it cannot verify. | `gateway.validate_key_allowlists`, `_key_store_unavailable` |
| 1 | `allowed_models=None` | **None = every model.** No backfill; a key refresh must not become an unrequested 403. | the column and both stores |
| 2 | Combo implies deployments? | **Amendment: raw deployment names are accepted.** See Q2 above. | `model_discovery.resolvable_models` |
| 3 | 403 vs 404 | **403 `model_not_allowed`**, echoing the caller's own allowlist. | `api/completions.py` eligibility step |
| 4 | `/v1/models` home | **Here, not FS-001 M0.** | `api/model_discovery.py` |
