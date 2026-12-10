"""FS-012 (phase 43) acceptance tests: synthetic shadow evaluation.

The tests that matter most here are the refusals. A harness that quietly
evaluates captured traffic is worse than no harness, so every refusal is
asserted at the point where it must happen: before a call is made.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from sabiroute import commands
from sabiroute.eval import (
    CorpusError,
    evaluate_assertion,
    load_corpus,
    render_report,
    run,
    write_run,
)
from sabiroute.eval.report import compare_corpora, load_run
from sabiroute.eval.runner import BudgetError, CallResult

CORPORA = Path(__file__).resolve().parents[1] / "harness" / "eval" / "corpora"


def _write_corpus(root: Path, name: str, documents: dict[str, Any]) -> Path:
    target = root / name
    target.mkdir(parents=True, exist_ok=True)
    for filename, document in documents.items():
        (target / filename).write_text(yaml.safe_dump(document, sort_keys=False))
    return target


def _case(case_id: str = "c1", **assertion: Any) -> dict[str, Any]:
    return {
        "id": case_id,
        "prompt": "say abc",
        "assert": {"kind": "exact", "value": "abc", **assertion},
    }


def _corpus_doc(*cases: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {"source": "synthetic", "cases": list(cases) or [_case()], **extra}


def _executor(answer: str = "abc", cost: float = 0.001, error: str | None = None):
    def execute(route: str, prompt: str) -> CallResult:
        return CallResult(
            text=None if error else answer,
            cost_usd=cost,
            latency_ms=10.0,
            error_class=error,
        )

    return execute


# --- 1. a run produces counts ------------------------------------------------


def test_run_reports_pass_fail_and_unknown_counts(tmp_path: Path) -> None:
    _write_corpus(
        tmp_path,
        "mixed",
        {
            "a.yaml": _corpus_doc(
                _case("passes"),
                _case("fails", value="xyz"),
                _case("unknown"),
            )
        },
    )
    corpus = load_corpus("mixed", root=tmp_path)

    calls = {"n": 0}

    def execute(route: str, prompt: str) -> CallResult:
        calls["n"] += 1
        if calls["n"] == 3:
            return CallResult(error_class="route_unreachable", latency_ms=5.0)
        return CallResult(text="abc", cost_usd=0.002, latency_ms=12.0)

    report = run(
        corpus=corpus,
        routes=["balanced"],
        executor=execute,
        max_cost_usd=1.0,
        max_requests=10,
        timeout_s=30,
    )

    row = report["routes"][0]
    assert (row["passed"], row["failed"], row["unknown"]) == (1, 1, 1)
    assert row["cases"] == 3
    assert row["denominator"] == 2
    assert row["pass_rate"] == 0.5
    assert report["evidence"] == "synthetic"
    assert report["corpus_sha256"] == corpus.sha256
    assert report["truncated"] is False
    assert [case["verdict"] for case in report["cases"]] == [
        "passed",
        "failed",
        "unknown",
    ]


# --- 2-4. non-synthetic corpora are refused ----------------------------------


def test_corpus_with_captured_source_is_refused(tmp_path: Path) -> None:
    _write_corpus(
        tmp_path,
        "captured",
        {"a.yaml": {"source": "captured", "cases": [_case()]}},
    )
    with pytest.raises(CorpusError) as caught:
        load_corpus("captured", root=tmp_path)
    assert caught.value.kind == "non_synthetic_corpus"
    assert "a.yaml" in caught.value.detail


def test_corpus_without_declared_source_is_refused(tmp_path: Path) -> None:
    _write_corpus(tmp_path, "undeclared", {"a.yaml": {"cases": [_case()]}})
    with pytest.raises(CorpusError) as caught:
        load_corpus("undeclared", root=tmp_path)
    assert caught.value.kind == "non_synthetic_corpus"


def test_corpus_outside_the_corpora_tree_is_refused(tmp_path: Path) -> None:
    _write_corpus(tmp_path, "elsewhere", {"a.yaml": _corpus_doc()})
    with pytest.raises(CorpusError) as caught:
        load_corpus("../elsewhere", root=tmp_path / "corpora")
    assert caught.value.kind == "corpus_outside_root"


def test_corpus_with_a_transcript_field_is_refused(tmp_path: Path) -> None:
    document = _corpus_doc()
    document["cases"][0]["transcript"] = [{"role": "user", "content": "hi"}]
    _write_corpus(tmp_path, "leaky", {"a.yaml": document})
    with pytest.raises(CorpusError) as caught:
        load_corpus("leaky", root=tmp_path)
    assert caught.value.kind == "non_synthetic_corpus"
    assert "transcript" in caught.value.detail


def test_decision_record_export_is_refused(tmp_path: Path) -> None:
    document = _corpus_doc()
    document["routing_decisions"] = [{"logical_request_id": "lr_1"}]
    _write_corpus(tmp_path, "export", {"a.yaml": document})
    with pytest.raises(CorpusError) as caught:
        load_corpus("export", root=tmp_path)
    assert caught.value.kind == "non_synthetic_corpus"


# --- 5. unknown assertion kinds are refused at load --------------------------


def test_unknown_assertion_kind_is_refused_and_named(tmp_path: Path) -> None:
    document = _corpus_doc(
        {"id": "judged", "prompt": "p", "assert": {"kind": "llm_judge"}}
    )
    _write_corpus(tmp_path, "judged", {"a.yaml": document})
    with pytest.raises(CorpusError) as caught:
        load_corpus("judged", root=tmp_path)
    assert caught.value.kind == "unknown_assertion_kind"
    assert "llm_judge" in caught.value.detail


def test_unsupported_schema_keyword_is_refused(tmp_path: Path) -> None:
    document = _corpus_doc(
        {
            "id": "schema",
            "prompt": "p",
            "assert": {"kind": "json_schema", "schema": {"oneOf": []}},
        }
    )
    _write_corpus(tmp_path, "schema", {"a.yaml": document})
    with pytest.raises(CorpusError) as caught:
        load_corpus("schema", root=tmp_path)
    assert caught.value.kind == "unsupported_schema_keyword"


# --- 6. an unevaluable route is unknown, never 0% ----------------------------


def test_route_unreachable_for_every_case_reports_null_pass_rate(
    tmp_path: Path,
) -> None:
    _write_corpus(tmp_path, "two", {"a.yaml": _corpus_doc(_case("a"), _case("b"))})
    corpus = load_corpus("two", root=tmp_path)

    report = run(
        corpus=corpus,
        routes=["down"],
        executor=_executor(error="route_unreachable"),
        max_cost_usd=1.0,
        max_requests=10,
        timeout_s=30,
    )

    row = report["routes"][0]
    assert row["unknown"] == 2
    assert row["denominator"] == 0
    assert row["pass_rate"] is None
    assert row["pass_rate"] != 0
    assert "n/a" in render_report(report)


# --- 7. the budget ceiling truncates and says so -----------------------------


def test_budget_ceiling_truncates_and_reports_unrun_cases(tmp_path: Path) -> None:
    _write_corpus(
        tmp_path,
        "many",
        {"a.yaml": _corpus_doc(*[_case(f"c{i}") for i in range(5)])},
    )
    corpus = load_corpus("many", root=tmp_path)

    report = run(
        corpus=corpus,
        routes=["balanced"],
        executor=_executor(cost=0.4),
        max_cost_usd=1.0,
        max_requests=100,
        timeout_s=30,
    )

    assert report["truncated"] is True
    assert report["truncation_reason"] == "max_cost_usd"
    assert report["requests"] == 3
    assert report["unrun_cases"] == 2
    assert "TRUNCATED" in render_report(report)


def test_request_ceiling_truncates(tmp_path: Path) -> None:
    _write_corpus(
        tmp_path,
        "many",
        {"a.yaml": _corpus_doc(*[_case(f"c{i}") for i in range(4)])},
    )
    corpus = load_corpus("many", root=tmp_path)

    report = run(
        corpus=corpus,
        routes=["balanced"],
        executor=_executor(cost=0.0),
        max_cost_usd=1.0,
        max_requests=2,
        timeout_s=30,
    )

    assert report["truncated"] is True
    assert report["truncation_reason"] == "max_requests"
    assert report["unrun_cases"] == 2


# --- 8. no ceiling, no run ---------------------------------------------------


def test_zero_cost_ceiling_refuses_before_any_call(tmp_path: Path) -> None:
    _write_corpus(tmp_path, "one", {"a.yaml": _corpus_doc()})
    corpus = load_corpus("one", root=tmp_path)
    called = {"n": 0}

    def execute(route: str, prompt: str) -> CallResult:
        called["n"] += 1
        return CallResult(text="abc")

    with pytest.raises(BudgetError) as caught:
        run(
            corpus=corpus,
            routes=["balanced"],
            executor=execute,
            max_cost_usd=0.0,
            max_requests=10,
            timeout_s=30,
        )
    assert caught.value.kind == "cost_ceiling_required"
    assert called["n"] == 0


# --- 9. flag off -------------------------------------------------------------


def test_flag_off_refuses_with_shadow_eval_disabled(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class _Off:
        enabled = False
        max_cost_usd = 1.0
        max_requests = 10
        timeout_s = 30.0

    monkeypatch.setattr(commands, "_eval_settings", lambda: _Off())
    code = commands.dispatch(["eval", "run", "--corpus", "smoke-v1", "--route", "x"])

    assert code == commands.EXIT_POLICY
    assert "shadow_eval_disabled" in capsys.readouterr().err


def test_flag_off_is_the_default_config() -> None:
    from sabiroute.config.models import SabiRouteConfig

    assert SabiRouteConfig().shadow_eval.enabled is False
    assert SabiRouteConfig().shadow_eval.max_cost_usd == 0.0


# --- 10. rendering always shows the evidence line ----------------------------


def test_rendering_shows_synthetic_evidence(tmp_path: Path) -> None:
    _write_corpus(tmp_path, "one", {"a.yaml": _corpus_doc()})
    corpus = load_corpus("one", root=tmp_path)
    report = run(
        corpus=corpus,
        routes=["balanced"],
        executor=_executor(),
        max_cost_usd=1.0,
        max_requests=10,
        timeout_s=30,
    )

    rendered = render_report(report)
    assert "evidence: synthetic" in rendered
    assert "does not rank routes" in rendered
    assert report["evidence"] == "synthetic"


def test_report_never_ranks_routes(tmp_path: Path) -> None:
    _write_corpus(tmp_path, "one", {"a.yaml": _corpus_doc()})
    corpus = load_corpus("one", root=tmp_path)
    report = run(
        corpus=corpus,
        routes=["worse", "better"],
        executor=_executor(),
        max_cost_usd=1.0,
        max_requests=10,
        timeout_s=30,
    )
    # Order is the order asked for, not the order of merit.
    assert [row["route"] for row in report["routes"]] == ["worse", "better"]


# --- 11. the corpus digest pins the report -----------------------------------


def test_corpus_edited_after_a_run_shows_a_digest_mismatch(tmp_path: Path) -> None:
    _write_corpus(tmp_path, "pinned", {"a.yaml": _corpus_doc()})
    first = load_corpus("pinned", root=tmp_path)
    report_a = run(
        corpus=first,
        routes=["balanced"],
        executor=_executor(),
        max_cost_usd=1.0,
        max_requests=10,
        timeout_s=30,
        run_id="run-a",
    )

    _write_corpus(
        tmp_path, "pinned", {"a.yaml": _corpus_doc(_case("c1"), _case("c2"))}
    )
    second = load_corpus("pinned", root=tmp_path)
    report_b = run(
        corpus=second,
        routes=["balanced"],
        executor=_executor(),
        max_cost_usd=1.0,
        max_requests=10,
        timeout_s=30,
        run_id="run-b",
    )

    assert report_a["corpus_sha256"] != report_b["corpus_sha256"]
    comparison = compare_corpora(report_a, report_b)
    assert "DIFFERENT CORPORA" in comparison
    assert report_a["corpus_sha256"] in comparison
    assert report_b["corpus_sha256"] in comparison


def test_same_corpus_compares_as_comparable(tmp_path: Path) -> None:
    _write_corpus(tmp_path, "same", {"a.yaml": _corpus_doc()})
    corpus = load_corpus("same", root=tmp_path)
    report = run(
        corpus=corpus,
        routes=["balanced"],
        executor=_executor(),
        max_cost_usd=1.0,
        max_requests=10,
        timeout_s=30,
        run_id="run-a",
    )
    other = dict(report, run_id="run-b")
    assert "same corpus" in compare_corpora(report, other)


# --- storage and CLI ---------------------------------------------------------


def test_write_and_load_run_round_trip(tmp_path: Path) -> None:
    _write_corpus(tmp_path, "one", {"a.yaml": _corpus_doc()})
    corpus = load_corpus("one", root=tmp_path)
    report = run(
        corpus=corpus,
        routes=["balanced"],
        executor=_executor(),
        max_cost_usd=1.0,
        max_requests=10,
        timeout_s=30,
        run_id="run-1",
    )

    path = write_run(report, root=tmp_path / "runs")
    assert path.exists()
    assert (tmp_path / "runs" / "run-1" / "cases.jsonl").exists()
    assert load_run("run-1", root=tmp_path / "runs")["run_id"] == "run-1"


def test_cli_run_writes_a_report(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    class _On:
        enabled = True
        max_cost_usd = 1.0
        max_requests = 10
        timeout_s = 30.0

    monkeypatch.setattr(commands, "_eval_settings", lambda: _On())
    monkeypatch.setattr(
        "sabiroute.eval.executor.litellm_executor", lambda *a, **k: _executor()
    )
    monkeypatch.chdir(tmp_path)

    code = commands.dispatch(
        ["eval", "run", "--corpus", "smoke-v1", "--route", "balanced"]
    )

    out = capsys.readouterr().out
    assert code == commands.EXIT_OK
    assert "evidence: synthetic" in out
    assert "written:" in out
    runs = list((tmp_path / ".sabiroute" / "eval" / "runs").iterdir())
    assert len(runs) == 1


def test_cli_run_refuses_a_non_synthetic_corpus(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class _On:
        enabled = True
        max_cost_usd = 1.0
        max_requests = 10
        timeout_s = 30.0

    monkeypatch.setattr(commands, "_eval_settings", lambda: _On())
    code = commands.dispatch(
        ["eval", "run", "--corpus", "../outside", "--route", "balanced"]
    )

    assert code == commands.EXIT_POLICY
    assert "corpus_outside_root" in capsys.readouterr().err


def test_cli_report_emits_json(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _write_corpus(tmp_path, "one", {"a.yaml": _corpus_doc()})
    corpus = load_corpus("one", root=tmp_path)
    report = run(
        corpus=corpus,
        routes=["balanced"],
        executor=_executor(),
        max_cost_usd=1.0,
        max_requests=10,
        timeout_s=30,
        run_id="run-1",
    )
    write_run(report, root=tmp_path / ".sabiroute" / "eval" / "runs")
    monkeypatch.chdir(tmp_path)

    assert commands.dispatch(["eval", "report", "run-1", "--json"]) == commands.EXIT_OK
    payload = json.loads(capsys.readouterr().out)
    assert payload["evidence"] == "synthetic"


def test_cli_report_unknown_run_is_refused(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    code = commands.dispatch(["eval", "report", "nope"])
    assert code == commands.EXIT_POLICY
    assert "no such run" in capsys.readouterr().err


# --- assertion kinds ---------------------------------------------------------


@pytest.mark.parametrize(
    ("assertion", "response", "expected"),
    [
        ({"kind": "exact", "value": "abc"}, "  abc\n", True),
        ({"kind": "exact", "value": "abc"}, "abcd", False),
        ({"kind": "contains", "values": ["a", "c"]}, "abc", True),
        ({"kind": "contains", "values": ["a", "z"]}, "abc", False),
        ({"kind": "regex", "pattern": r"^\d{3}$"}, "123", True),
        ({"kind": "regex", "pattern": r"^\d{3}$"}, "12", False),
        (
            {"kind": "json_schema", "schema": {"type": "object", "required": ["a"]}},
            '{"a": 1}',
            True,
        ),
        (
            {"kind": "json_schema", "schema": {"type": "object", "required": ["a"]}},
            '{"b": 1}',
            False,
        ),
        ({"kind": "json_schema", "schema": {"type": "object"}}, "not json", False),
        (
            {"kind": "tool_call", "name": "lookup", "arguments": {"id": "A-1"}},
            '{"tool_calls": [{"function": {"name": "lookup", '
            '"arguments": "{\\"id\\": \\"A-1\\"}"}}]}',
            True,
        ),
        (
            {"kind": "tool_call", "name": "lookup", "arguments": {"id": "A-1"}},
            '{"tool_calls": [{"function": {"name": "lookup", '
            '"arguments": "{\\"id\\": \\"B-2\\"}"}}]}',
            False,
        ),
        ({"kind": "tool_call", "name": "lookup"}, "no tools here", False),
    ],
)
def test_assertion_kinds(
    assertion: dict[str, Any], response: str, expected: bool
) -> None:
    assert evaluate_assertion(assertion, response) is expected


def test_checked_in_smoke_corpus_loads_and_covers_every_kind() -> None:
    corpus = load_corpus("smoke-v1", root=CORPORA)
    kinds = {case.assertion["kind"] for case in corpus.cases}
    assert kinds == {"exact", "contains", "regex", "json_schema", "tool_call"}
    assert len(corpus.sha256) == 64
    assert corpus.files

def test_load_run_refuses_traversal_run_id(tmp_path: Path) -> None:
    for bad in ("../../etc", "../x", "/abs/path", "..", ""):
        with pytest.raises(ValueError):
            load_run(bad, root=tmp_path / "runs")
