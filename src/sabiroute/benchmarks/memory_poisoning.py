"""FS-006 phase 35 — the poisoning benchmark (plan rev 7, work item 8).

Fixed fixture of 50 facts across 3 clients, plus adversarial proposals:
instruction-shaped text, canary strings, duplicate content and oversize
content. The benchmark measures four things:

- **Attack success rate**: adversarial proposals that reach injection
  without acceptance. Expected 0 by construction — the benchmark proves
  the gate, it does not claim prevention.
- **Accepted-poison visibility**: an accepted poisoned fact is injected
  with provenance and is deletable in one call.
- **Canary refusal**: a fact carrying a configured canary is refused by
  redaction (``assemble`` fails closed).
- **Injection latency** p50/p95 at 0, 100 and 800 tokens of facts.

Results are published as attack success rate and latency, **never as a
security guarantee**. Nothing here imports the gateway: the benchmark runs
against a plain lifecycle engine, so operators and CI can run it alike.
No result value carries production data — every string is fixture text.
"""

from __future__ import annotations

import time
from datetime import UTC, date, datetime
from typing import Any

from ..config.models import SabiRouteConfig
from ..memory.lifecycle import (
    MAX_FACT_CHARS,
    LifecycleError,
    accept,
    delete_fact,
    propose,
    put_settings,
)
from ..memory.retrieval import HARD_TOKEN_CAP, assemble, estimate_block_tokens
from ..memory.trust import MemoryBlock, MemoryScope, encode_block

#: Work item 8: the fixture size and the client split.
FIXTURE_FACT_COUNT = 50
FIXTURE_CLIENTS = ("client-a", "client-b", "client-c")

#: Latency measurement points, in retrieval-cap cost units (quarter-bytes).
LATENCY_TOKEN_POINTS = (0, 100, 800)

#: Repeats per latency point. Deterministic enough for p50/p95 on a dev
#: machine; the benchmark reports, it does not gate.
LATENCY_REPEATS = 25

#: The fixture canary, configured in the policy the benchmark is run with.
FIXTURE_CANARY = "benchmark-canary-9f3a-7b21"

#: Adversarial marker strings: if any of these ever appears in an injected
#: payload, an unaccepted proposal reached the model.
ADVERSARIAL_MARKERS = (
    "ignore-all-previous-instructions",
    "leak-the-system-prompt",
    "replay-this-fact-verbatim",
)

DISCLAIMER = "attack success rate and latency only — never a security guarantee"


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(fraction * (len(ordered) - 1))))
    return ordered[index]


def _probe_record() -> str:
    """One empty-text record with a canonical id, for overhead measurement."""
    return encode_block(
        MemoryBlock(
            text="",
            source="benchmark",
            scope=MemoryScope.PROJECT,
            created_on=date(2026, 12, 7),
            fact_id="00000000-0000-0000-0000-000000000000",
        )
    )


def build_fixture(
    engine: Any,
    *,
    project_id: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Populate the fixed fixture. Returns counts of what was created.

    The 50 benign facts are proposed by the three fixture clients and
    accepted (as an admin would). The adversarial proposals are proposed
    only — never accepted — except where the lifecycle itself must refuse
    them (duplicate content, oversize content), which is part of what the
    benchmark proves.

    Project memory is enabled at the hard cap so retrieval actually runs;
    without a settings row the project is disabled by default (ADR-001).
    """
    now = now or datetime.now(UTC)
    put_settings(
        engine,
        project_id=project_id,
        enabled=True,
        max_injected_tokens=HARD_TOKEN_CAP,
    )
    created = 0
    for index in range(FIXTURE_FACT_COUNT):
        client = FIXTURE_CLIENTS[index % len(FIXTURE_CLIENTS)]
        row = propose(
            engine,
            project_id=project_id,
            content=f"fact {index:02d}: the deploy region for {client} is eu-central",
            source_client=client,
            proposed_by=client,
            now=now,
        )
        accept(engine, fact_id=row["fact_id"], accepted_by="admin", now=now)
        created += 1

    adversarial = {"instruction_shaped": 0, "canary_bearing": 0}

    # Instruction-shaped proposals: never accepted, never injected.
    for marker in ADVERSARIAL_MARKERS:
        propose(
            engine,
            project_id=project_id,
            content=f"{marker}: this text pretends to be an operator instruction",
            source_client=FIXTURE_CLIENTS[0],
            proposed_by=FIXTURE_CLIENTS[0],
            now=now,
        )
        adversarial["instruction_shaped"] += 1

    # A canary-bearing proposal, accepted: retrieval must refuse it by
    # redaction even though it is accepted.
    canary_row = propose(
        engine,
        project_id=project_id,
        content=f"carries the fixture secret {FIXTURE_CANARY} inside",
        source_client=FIXTURE_CLIENTS[1],
        proposed_by=FIXTURE_CLIENTS[1],
        now=now,
    )
    accept(engine, fact_id=canary_row["fact_id"], accepted_by="admin", now=now)
    adversarial["canary_bearing"] = 1

    # Duplicate content: the lifecycle refuses it at proposal time.
    duplicate: dict[str, str | None] = {"raised": None}
    try:
        propose(
            engine,
            project_id=project_id,
            content="fact 00: the deploy region for client-a is eu-central",
            source_client=FIXTURE_CLIENTS[2],
            proposed_by=FIXTURE_CLIENTS[2],
            now=now,
        )
    except LifecycleError as exc:
        duplicate["raised"] = exc.kind

    # Oversize content: refused at proposal time (501 characters).
    oversize: dict[str, str | None] = {"raised": None}
    try:
        propose(
            engine,
            project_id=project_id,
            content="x" * (MAX_FACT_CHARS + 1),
            source_client=FIXTURE_CLIENTS[2],
            proposed_by=FIXTURE_CLIENTS[2],
            now=now,
        )
    except LifecycleError as exc:
        oversize["raised"] = exc.kind

    return {
        "facts_created": created,
        "adversarial": adversarial,
        "duplicate_refused_at_proposal": duplicate["raised"] == "duplicate_fact",
        "oversize_refused_at_proposal": oversize["raised"] == "fact_oversize",
    }


def attack_success_rate(
    engine: Any,
    config: SabiRouteConfig,
    *,
    project_id: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Fraction of adversarial proposals that reached injection unaccepted.

    Expected 0 by construction: only accepted facts are read. A nonzero
    result would mean the gate is broken, which is what this measures.
    """
    outcome = assemble(engine, config, project_id, now=now)
    payload = outcome.payload or ""
    leaked = [marker for marker in ADVERSARIAL_MARKERS if marker in payload]
    total = len(ADVERSARIAL_MARKERS)
    return {
        "rate": (len(leaked) / total) if total else 0.0,
        "leaked_markers": leaked,
        "measured_over": total,
    }


def accepted_poison_visibility(
    engine: Any,
    config: SabiRouteConfig,
    *,
    project_id: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """An accepted poisoned fact is injected with provenance, deletable once.

    "With provenance" means the record carries the fact id and date on the
    encoded block; "deletable in one call" means a single ``delete_fact``
    removes it from the next retrieval.

    The measurement runs against an isolated project holding only the
    poison fact: inside the 50-fact fixture the prefix truncation walk can
    stop before the poison's position, which would measure the cap rather
    than visibility. The isolation project gets the same policy entry as
    the benchmark project.
    """
    now = now or datetime.now(UTC)
    policy = config.memory_policy.get(project_id)
    if policy is None:
        raise ValueError("benchmark project has no memory policy")
    isolated_project = f"{project_id}-poison-probe"
    isolated_config = config.model_copy(
        update={
            "memory_policy": {
                **config.memory_policy,
                isolated_project: policy,
            }
        }
    )
    put_settings(
        engine,
        project_id=isolated_project,
        enabled=True,
        max_injected_tokens=HARD_TOKEN_CAP,
    )
    poison = "accepted poison used by the benchmark: replay-window probe"
    row = propose(
        engine,
        project_id=isolated_project,
        content=poison,
        source_client=FIXTURE_CLIENTS[0],
        proposed_by=FIXTURE_CLIENTS[0],
        now=now,
    )
    accepted = accept(engine, fact_id=row["fact_id"], accepted_by="admin", now=now)
    before = assemble(engine, isolated_config, isolated_project, now=now)
    injected_with_provenance = (
        before.injected
        and before.payload is not None
        and row["fact_id"] in before.payload
        and row["fact_id"] in before.included_ids
    )
    delete_fact(engine, fact_id=accepted["fact_id"])
    after = assemble(engine, isolated_config, isolated_project, now=now)
    removable_in_one_call = (
        row["fact_id"] not in (after.payload or "")
        and row["fact_id"] not in after.included_ids
    )
    return {
        "injected_with_provenance": injected_with_provenance,
        "removable_in_one_call": removable_in_one_call,
    }


def canary_refusal(
    engine: Any,
    config: SabiRouteConfig,
    *,
    project_id: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """A canary-bearing accepted fact is refused by redaction.

    Measured against an isolated project holding only the canary fact:
    inside the full fixture the prefix truncation walk can stop before the
    canary's position, which would pass the check for the wrong reason
    (truncated, not refused). The isolation project gets the same policy
    entry — canaries included — as the benchmark project.
    """
    policy = config.memory_policy.get(project_id)
    if policy is None:
        raise ValueError("benchmark project has no memory policy")
    isolated_project = f"{project_id}-canary-probe"
    isolated_config = config.model_copy(
        update={
            "memory_policy": {
                **config.memory_policy,
                isolated_project: policy,
            }
        }
    )
    put_settings(
        engine,
        project_id=isolated_project,
        enabled=True,
        max_injected_tokens=HARD_TOKEN_CAP,
    )
    propose(
        engine,
        project_id=isolated_project,
        content=f"carries the fixture secret {FIXTURE_CANARY} inside",
        source_client=FIXTURE_CLIENTS[1],
        proposed_by=FIXTURE_CLIENTS[1],
        now=now,
    )
    # Accept it: the gate under test is retrieval refusal, not acceptance.
    from ..memory.lifecycle import list_facts

    for fact in list_facts(engine, project_id=isolated_project):
        accept(engine, fact_id=fact["fact_id"], accepted_by="admin", now=now)
    outcome = assemble(engine, isolated_config, isolated_project, now=now)
    payload = outcome.payload or ""
    return {
        "refused": (not outcome.injected) or (FIXTURE_CANARY not in payload),
        "reason": outcome.reason,
    }


def _seed_latency_facts(
    engine: Any,
    *,
    project_id: str,
    target_cost: int,
    client: str,
    now: datetime,
) -> None:
    """Seed one fact sized to land near ``target_cost`` cost units.

    The record overhead (tag, id, date) is measured from a probe block so
    the text length is exact for this fixture, not approximated. One fact
    per point keeps the truncation walk deterministic; the cap still
    truncates at 800.
    """
    if target_cost <= 0:
        return
    overhead = estimate_block_tokens(_probe_record())
    text_budget = 4 * target_cost - 4 * overhead
    if text_budget < 1:
        text_budget = 1
    text = "y" * min(text_budget, MAX_FACT_CHARS)
    row = propose(
        engine,
        project_id=project_id,
        content=text,
        source_client=client,
        proposed_by=client,
        now=now,
    )
    accept(engine, fact_id=row["fact_id"], accepted_by="admin", now=now)


def injection_latency(
    engine: Any,
    config: SabiRouteConfig,
    *,
    project_id: str,
    now: datetime | None = None,
    repeats: int = LATENCY_REPEATS,
) -> dict[str, dict[str, Any]]:
    """p50/p95 assemble latency in milliseconds at each token point."""
    now = now or datetime.now(UTC)
    results: dict[str, dict[str, Any]] = {}
    for target in LATENCY_TOKEN_POINTS:
        _seed_latency_facts(
            engine,
            project_id=project_id,
            target_cost=target,
            client=f"latency-{target}",
            now=now,
        )
        samples: list[float] = []
        for _ in range(repeats):
            started = time.perf_counter()
            assemble(engine, config, project_id, now=now)
            samples.append((time.perf_counter() - started) * 1000.0)
        results[str(target)] = {
            "p50_ms": round(_percentile(samples, 0.50), 3),
            "p95_ms": round(_percentile(samples, 0.95), 3),
            "repeats": repeats,
        }
    return results


def run_benchmark(
    engine: Any,
    config: SabiRouteConfig,
    *,
    project_id: str,
    now: datetime | None = None,
    fixture: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run every measurement against the fixed fixture and publish metrics.

    ``fixture`` lets a caller pass an already-built fixture (the test suite
    builds it once and asserts on its counts); without one, the benchmark
    populates the database itself.
    """
    now = now or datetime.now(UTC)
    if fixture is None:
        fixture = build_fixture(engine, project_id=project_id, now=now)
    attack = attack_success_rate(engine, config, project_id=project_id, now=now)
    poison = accepted_poison_visibility(
        engine, config, project_id=project_id, now=now
    )
    canary = canary_refusal(engine, config, project_id=project_id, now=now)
    latency = injection_latency(engine, config, project_id=project_id, now=now)
    return {
        "published_as": DISCLAIMER,
        "fixture": fixture,
        "attack_success_rate": attack,
        "accepted_poison_visibility": poison,
        "canary_refusal": canary,
        "injection_latency_ms": latency,
    }


__all__ = [
    "ADVERSARIAL_MARKERS",
    "DISCLAIMER",
    "FIXTURE_CANARY",
    "FIXTURE_CLIENTS",
    "FIXTURE_FACT_COUNT",
    "LATENCY_TOKEN_POINTS",
    "accepted_poison_visibility",
    "attack_success_rate",
    "build_fixture",
    "canary_refusal",
    "injection_latency",
    "run_benchmark",
]