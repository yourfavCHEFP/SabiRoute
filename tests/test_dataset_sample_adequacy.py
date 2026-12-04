"""The dataset-level sample-adequacy gate.

Phase 13.3 asks "is there enough data to review for training?". Before this
gate the answer was a judgement, because no floor was configured. These tests
pin the behaviour: the floors are explicit, each one can fail on its own, an
unmet floor adds a named blocker, and the export path cannot carry a dataset
past a floor it fails.

Events here are built to the same shape the integrity audit accepts, so a
verdict of "adequate" is reached on a genuinely clean dataset rather than on
rows the audit would otherwise quarantine.
"""
from __future__ import annotations

from typing import Any

import pytest

from sabiroute.intelligence import dataset as ds

BASE_DAY = "2026-01-01"


def _feature(
    request_id: str,
    at: str,
    deployments: tuple[str, ...],
) -> dict[str, Any]:
    return {
        "feature_schema_version": "1.1",
        "logical_request_id": request_id,
        "attempt_number": 1,
        "decision_timestamp": at,
        "request_type": "chat",
        "requested_alias": "research",
        "routing_policy_id": "research",
        "candidate_deployments": list(deployments),
        "capability_eligible_deployments": list(deployments),
        "health_eligible_deployments": list(deployments),
        "required_capabilities": ["chat"],
        "streaming": False,
        "tool_use": False,
        "response_format_category": "none",
        "multimodal": False,
        "estimated_input_tokens": 33,
        "request_size_bytes": 129,
        "requested_max_output_tokens": 128,
        "context_size_requirement": None,
        "routing_strategy": "measured",
        "routing_strategy_version": "deterministic-v1",
        "deterministic_score_context": [],
        "selection_propensity": None,
        "experiment_id": None,
        "historical_summary_as_of": at,
    }


def _outcome(
    request_id: str,
    at: str,
    deployment: str,
    *,
    outcome: str = "success",
) -> dict[str, Any]:
    day, _, clock = at.partition("T")
    prefix = f"{day}T{clock[:8]}"
    return {
        "request_id": request_id,
        "logical_request_id": request_id,
        "fallback_attempt": 1,
        "selected_deployment": deployment,
        "outcome": outcome,
        "attempt_schema_version": "1.1",
        "attempt_started_at": f"{prefix}.100000+00:00",
        "attempt_completed_at": f"{prefix}.500000+00:00",
        "outcome_recorded_at": f"{prefix}.501000+00:00",
    }


def _events(
    count: int,
    *,
    deployments: tuple[str, ...] = ("provider-a", "provider-b", "provider-c"),
    failure_every: int | None = None,
) -> list[dict[str, Any]]:
    """Build ``count`` clean logical requests, one per minute, in order."""
    events: list[dict[str, Any]] = []
    for index in range(count):
        request_id = f"req-{index:04d}"
        minute = index % 60
        hour = 1 + (index // 60)
        at = f"{BASE_DAY}T{hour:02d}:{minute:02d}:00.000000+00:00"
        deployment = deployments[index % len(deployments)]
        outcome = "success"
        if failure_every is not None and index % failure_every == 0:
            outcome = "failure"
        events.append(
            {
                "request_id": request_id,
                "feature_schema_version": "1.1",
                "pre_routing_features": [_feature(request_id, at, deployments)],
                "routing_decisions": [
                    _outcome(request_id, at, deployment, outcome=outcome)
                ],
            }
        )
    return events


def test_policy_rejects_non_positive_floors() -> None:
    with pytest.raises(ValueError, match="min_training_logical_requests"):
        ds.SampleAdequacyPolicy(min_training_logical_requests=0)
    with pytest.raises(ValueError, match="min_selected_deployments"):
        ds.SampleAdequacyPolicy(min_selected_deployments=-1)


def test_without_a_policy_no_floor_is_applied() -> None:
    result = ds.readiness_report(_events(4))
    adequacy = result["readiness"]["sample_adequacy"]
    assert adequacy["configured"] is False
    assert "adequate" not in adequacy
    assert "sample_adequacy_unmet" not in result["readiness"]["blockers"]
    assert result["readiness"]["minimum_sample_threshold_applied"] is False


def test_a_handful_of_rows_fails_the_volume_floors() -> None:
    result = ds.readiness_report(_events(4), adequacy_policy=ds.SampleAdequacyPolicy())
    adequacy = result["readiness"]["sample_adequacy"]
    assert adequacy["configured"] is True
    assert adequacy["adequate"] is False
    # Four requests spread over three deployments do satisfy the choice floor;
    # everything that depends on volume does not.
    assert set(adequacy["failed_checks"]) == {
        "training_logical_requests",
        "evaluation_logical_requests",
        "distinct_outcomes",
        "minority_outcome_attempts",
    }
    assert "sample_adequacy_unmet" in result["readiness"]["blockers"]
    assert result["readiness"]["status"] == "BLOCKED"


def test_a_sufficient_dataset_meets_the_floors() -> None:
    events = _events(300, failure_every=10)
    result = ds.readiness_report(events, adequacy_policy=ds.SampleAdequacyPolicy())
    adequacy = result["readiness"]["sample_adequacy"]
    assert adequacy["adequate"] is True, adequacy
    assert adequacy["failed_checks"] == []
    assert "sample_adequacy_unmet" not in result["readiness"]["blockers"]


def test_a_single_failure_does_not_count_as_the_rare_class() -> None:
    events = _events(300)
    events[0]["routing_decisions"][0]["outcome"] = "failure"
    result = ds.readiness_report(events, adequacy_policy=ds.SampleAdequacyPolicy())
    adequacy = result["readiness"]["sample_adequacy"]
    assert adequacy["checks"]["minority_outcome_attempts"]["observed"] == 1
    assert adequacy["checks"]["minority_outcome_attempts"]["passed"] is False
    assert adequacy["adequate"] is False


def test_one_selected_deployment_fails_the_choice_dimension() -> None:
    events = _events(300, deployments=("provider-a",), failure_every=10)
    result = ds.readiness_report(events, adequacy_policy=ds.SampleAdequacyPolicy())
    adequacy = result["readiness"]["sample_adequacy"]
    assert adequacy["checks"]["selected_deployments"]["observed"] == 1
    assert adequacy["failed_checks"] == ["selected_deployments"]


def test_a_custom_policy_can_lower_the_floors() -> None:
    policy = ds.SampleAdequacyPolicy(
        min_training_logical_requests=3,
        min_evaluation_logical_requests=1,
        min_minority_outcome_attempts=1,
        min_selected_deployments=2,
    )
    result = ds.readiness_report(_events(6, failure_every=3), adequacy_policy=policy)
    adequacy = result["readiness"]["sample_adequacy"]
    assert adequacy["policy"]["min_training_logical_requests"] == 3
    assert adequacy["checks"]["training_logical_requests"]["passed"] is True


def test_export_cannot_bypass_an_unmet_floor() -> None:
    with pytest.raises(ds.DatasetExportBlocked) as blocked:
        ds.training_candidate_export(
            _events(6, failure_every=3),
            adequacy_policy=ds.SampleAdequacyPolicy(),
        )
    assert "sample_adequacy_unmet" in blocked.value.readiness["blockers"]


def _adequacy_from_audit(audit: dict[str, Any], split: dict[str, int]) -> dict:
    return ds.evaluate_sample_adequacy(audit, split, ds.SampleAdequacyPolicy())


def _audit_with(
    *,
    outcomes: dict[str, int],
    categories: dict[str, int],
    deployments: int = 4,
) -> dict[str, Any]:
    """A minimal audit shaped like the real one, carrying only what the gate reads."""
    return {
        "success_failure_counts": outcomes,
        "failure_categories": categories,
        "deployment_selection_and_eligibility": {
            f"deployment-{index}": {"selected_attempts": 10}
            for index in range(deployments)
        },
    }


_SPLIT = {"training_logical_requests": 200, "evaluation_logical_requests": 60}


def test_five_failures_from_one_incident_do_not_satisfy_the_category_span() -> None:
    """The point of the amendment: a count floor alone can be met by one blip."""
    audit = _audit_with(
        outcomes={"success": 295, "failure": 5},
        categories={"timeout": 5},
    )
    adequacy = _adequacy_from_audit(audit, _SPLIT)
    assert adequacy["checks"]["minority_outcome_attempts"]["passed"] is True
    assert adequacy["checks"]["minority_failure_categories"]["passed"] is False
    assert adequacy["adequate"] is False
    assert adequacy["failed_checks"] == ["minority_failure_categories"]


def test_five_failures_across_two_categories_satisfy_the_span() -> None:
    audit = _audit_with(
        outcomes={"success": 295, "failure": 5},
        categories={"timeout": 3, "server": 2},
    )
    adequacy = _adequacy_from_audit(audit, _SPLIT)
    assert adequacy["checks"]["minority_failure_categories"] == {
        "required": 2,
        "observed": 2,
        "passed": True,
    }
    assert adequacy["adequate"] is True, adequacy


def test_category_span_is_not_applicable_when_the_audit_has_no_taxonomy() -> None:
    audit = _audit_with(outcomes={"success": 295, "failure": 5}, categories={})
    adequacy = _adequacy_from_audit(audit, _SPLIT)
    span = adequacy["checks"]["minority_failure_categories"]
    assert span["required"] == 0
    assert span["passed"] is True


def test_the_amended_defaults_are_five_and_two() -> None:
    policy = ds.SampleAdequacyPolicy()
    assert policy.min_minority_outcome_attempts == 5
    assert policy.min_minority_failure_categories == 2
