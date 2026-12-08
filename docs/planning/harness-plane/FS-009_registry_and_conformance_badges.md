# FS-009: Community harness registry and conformance badges

- **Status:** Accepted (2026-12-08, owner) — see `docs/planning/APPROVALS.md`
- **Date:** 2026-12-08
- **Phase:** 39 (R-6)
- **Depends on:** phase 30 conformance runner (`harness/conformance.py`, merged
  #70), phase 17 manifest registry (`harness/loader.py`), FS-007 H0–H6
- **Precedent:** FS-007 (manifest format), FS-008 (seat supervisor)

## Why this exists

FS-007 shipped a manifest format and a conformance runner, but nothing joins
them into a public claim. Today a manifest says `verified_against: {status:
tested, ...}` and a reader has to take that on trust: there is no record of
*which* runner produced it, against *which* harness version, with *what*
result, and no way to tell a manifest tested last week from one tested against
a binary that no longer exists.

A registry with badges fixes that, and it is the piece that makes the "one way
for any CLI to plug in" claim checkable by someone who is not us.

## Goals

1. A registry index that lists manifests with their provenance, so a user can
   find a harness without reading the repository.
2. A **badge** that is a claim with evidence behind it, and that degrades
   honestly when the evidence is stale, partial or absent.
3. A submission path a third party can follow without our involvement.

## Non-goals

- Hosting or distributing harness binaries. The registry points; it does not
  ship.
- Ranking or recommending harnesses. A badge states what was tested, never
  that one harness is better than another.
- A hosted service. The registry is a file in the repository plus a generated
  index; no server, no accounts.

## 1. Badge levels

A badge is derived, never hand-written. Four levels:

| Level | Meaning | Derivation |
|---|---|---|
| `verified` | The conformance runner completed against the pinned harness version and every assertion passed | `verified_against.status == "tested"` **and** a conformance record exists whose `harness_version` equals the manifest's pinned version **and** whose `manifest_sha256` equals the manifest's current sha256 |
| `stale` | A record exists, but the manifest changed since, or the recorded harness version is not the pinned one | a record exists and either hash or version differs |
| `untested` | No conformance record exists | no record |
| `local` | The manifest is not in the registry (a user path) | source is `user` |

**The badge never rounds up.** A manifest with `status: tested` but no
conformance record is `untested`, not `verified`: the claim and the evidence
are separate things, and only the evidence earns the badge. This is the same
rule FS-007 H4 already applies to `verified_against` itself.

## 2. Conformance record

One JSON file per run, written by the runner's caller (never by the runner,
which stays free of storage):

```json
{
  "format": 1,
  "manifest_id": "opencode",
  "manifest_sha256": "…64 hex…",
  "harness_version": "0.4.2",
  "protocols_tested": ["openai"],
  "completed": true,
  "ran_at": "2026-12-08T10:00:00Z",
  "runner": "sabiroute-conformance/1",
  "evidence_sha256": "…64 hex…"
}
```

- `evidence_sha256` is the digest of the redacted `ConformanceEvidence`
  document, so a record can be checked against the evidence it cites.
- Records live under `harness/conformance-records/<manifest_id>/<sha256>.json`.
  A record is content-addressed by the manifest it tested, so a manifest edit
  cannot inherit an old record's badge.
- Records carry no key, no provider secret and no harness output beyond what
  `ConformanceEvidence` already redacts.

## 3. Registry index

`sabiroute harness registry` prints the index; `--json` emits it as data.

| Column | Source |
|---|---|
| `id` | manifest id |
| `name` | manifest name |
| `badge` | §1 derivation |
| `harness_version` | pinned version, or `—` |
| `tested_at` | record `ran_at`, or `—` |
| `source` | `builtin` or `user` |

The index is generated from the registry and the records at call time. It is
never a checked-in artifact that can drift from the manifests it describes.

## 4. Submission path

A third party submits a manifest by opening a pull request that adds one
`*.harness.yaml` file. The review checklist is mechanical:

1. The manifest validates against the JSON Schema (already enforced by H0).
2. The conformance runner completes against the pinned version, and the
   record is committed alongside.
3. The manifest carries no key material and no shell syntax in `launch`.

A submission without a conformance record is accepted as `untested` — it is
not refused, because an untested manifest is still useful and refusing it
would push people to overstate. It simply does not earn the badge.

## 5. Failure modes

| Failure | Outcome |
|---|---|
| Record exists but evidence digest does not match | Badge `stale`; the mismatch is printed, never hidden |
| Record names a harness version the manifest no longer pins | Badge `stale` |
| Two records for one manifest sha256 | The newest `ran_at` wins; both are listed under `--json` |
| Record is malformed JSON | Badge `untested`; the parse error is reported by path |
| Registry index requested with the harness plane off | Refused `harness_plane_disabled`, like every other seat verb |

## 6. Configuration

No new configuration. The registry reads `harness_plane.registry_paths` as it
already does, and records are read from the package directory plus any
`--records-dir` the caller passes.

## 7. Rollback and flag-off behavior

The badge surface is a read-only command. With `harness_plane.enabled: false`
it refuses like every other harness verb, and no record is read or written.
Removing the feature removes one module and one verb; no data migration.

## 8. Acceptance tests

| # | Test | Expected |
|---|---|---|
| 1 | Manifest with matching record | badge `verified` |
| 2 | Manifest edited after its record | badge `stale` |
| 3 | Manifest with `status: tested` and no record | badge `untested` (never rounds up) |
| 4 | Manifest from a user path | badge `local` |
| 5 | Record whose evidence digest does not match | badge `stale`, mismatch printed |
| 6 | Malformed record | badge `untested`, parse error reported by path |
| 7 | `--json` output | stable key order, no secrets |
| 8 | Flag off | `harness_plane_disabled`, exit 2 |
| 9 | Two records for one sha256 | newest wins, both listed |
| 10 | Full suite | no regression |

## 9. Build slice

One slice, phase 39. Estimated 4 days: badge derivation and record reading
(2), the registry verb and index rendering (1), tests and the acceptance table
(1).

## 10. Decisions taken in this spec (owner-overturnable)

- **D-1:** A badge is derived from evidence, never hand-written, and never
  rounds up.
- **D-2:** Records are content-addressed by manifest sha256, so an edit cannot
  inherit a badge.
- **D-3:** An untested submission is accepted, not refused; it simply carries
  no badge.
- **D-4:** The index is generated at call time, never a checked-in artifact.

## Approval

Accepted 2026-12-08 by the SabiRoute owner. The owner's verbatim reply:
"I ACCEPT phase 39/40 scope, append my signature and start working". Recorded in
`docs/planning/APPROVALS.md`; D-1 to D-4 accepted at their stated values and
overturnable by the owner at any time.
