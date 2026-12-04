#!/usr/bin/env python3
"""Phase 13 observation campaign: drive real, labelled routing traffic.

Phase 13 needs a dataset of labelled routing outcomes and has four logged
logical requests against floors of 150 training and 50 evaluation requests. The
capture path already exists: ``completions.py`` writes a ``pre_routing_features``
schema 1.1 snapshot and an ordered ``routing_decisions`` record for every served
request, and ``scripts/audit_routing_dataset.py`` reads them back. What was
missing was traffic.

This script is that traffic. It sends real completions through the running
gateway, one request at a time, and pins the deployment by naming its alias in
``model`` (``completions.py::_resolve_target`` treats a known alias as a
single-candidate policy). Naming the alias is what produces *selection* variety;
leaving it to a policy would let one healthy alias take every request and the
dataset would carry no variation to learn from.

What it does not do:

* no synthetic labelling. An outcome is whatever the provider did. A failure is
  recorded as a failure and never retried into a success, because a retried
  success is a different observation than the failure it replaced;
* no credentials printed. The admin key is read from ``SABIROUTE_ADMIN_KEY`` and
  the minted client key is held in memory only, so the log carries variable
  names and status codes;
* no budget escalation on failure. A 402 is an answer about the account, not a
  reason to try harder.

Usage:
    SABIROUTE_ADMIN_KEY=... python scripts/phase13_observation_campaign.py \\
        [--requests 240] [--delay 3.0] [--api-base http://127.0.0.1:18001] \\
        [--output /tmp/phase13_campaign.json]

Exit codes: 0 campaign completed, 3 environment or setup problem.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# The aliases that answered on 2026-12-04 (six of fourteen). The other eight are
# account-blocked and calling them spends budget to learn what is already known.
DEFAULT_ALIASES: tuple[str, ...] = (
    "sabiroute-groq",
    "sabiroute-cloudflare",
    "sabiroute-openrouter",
    "sabiroute-nvidia",
    "sabiroute-cohere",
    "sabiroute-pollinations",
)

PROMPTS: tuple[str, ...] = (
    "Reply with the single word: pong",
    "Name the capital city of Kenya in one word.",
    "Return the number 7 and nothing else.",
    "In one short sentence, say what an API gateway does.",
    "List two prime numbers, comma separated, nothing else.",
    "Answer with yes or no: is 17 a prime number?",
    "Write the lowercase word for the colour of the sky on a clear day.",
    "Give the sum of 19 and 23 as digits only.",
)

# The request type drives which capabilities the router requires, so varying it
# exercises different candidate sets rather than repeating one decision shape.
# Only the values the RequestType enum accepts are legal; an unknown value is a
# 422 from validation and would be logged as a provider failure it is not.
# ``coding_agent`` is deliberately absent: every deployment declares its coding
# capability unknown, so those requests 503 with no eligible candidate, which is
# a router refusal rather than a provider observation and would put a fabricated
# minority label in the dataset.
REQUEST_TYPES: tuple[str | None, ...] = (None, "chat")


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--requests", type=int, default=240)
    parser.add_argument("--delay", type=float, default=3.0)
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--api-base", default="http://127.0.0.1:18001")
    parser.add_argument("--project", default="phase13-observation-campaign")
    parser.add_argument("--output", default="/tmp/phase13_campaign.json")
    parser.add_argument("--max-tokens", type=int, default=32)
    return parser.parse_args(argv)


def _post(
    url: str, payload: dict[str, Any], key: str, timeout: float
) -> tuple[int, dict[str, Any] | str, float]:
    """One HTTP POST. Returns status, parsed body (or raw text), and latency."""

    body = json.dumps(payload).encode()
    request = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        },
    )
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode()
            latency = (time.monotonic() - started) * 1000.0
            try:
                return response.status, json.loads(raw), latency
            except json.JSONDecodeError:
                return response.status, raw, latency
    except urllib.error.HTTPError as error:
        raw = error.read().decode()
        latency = (time.monotonic() - started) * 1000.0
        try:
            return error.code, json.loads(raw), latency
        except json.JSONDecodeError:
            return error.code, raw, latency
    except (urllib.error.URLError, TimeoutError) as error:
        latency = (time.monotonic() - started) * 1000.0
        return 0, f"transport: {type(error).__name__}", latency


def _error_kind(body: dict[str, Any] | str) -> str | None:
    if not isinstance(body, dict):
        return "non_json_body"
    detail = body.get("detail")
    if isinstance(detail, dict):
        inner = detail.get("error")
        if isinstance(inner, dict):
            return str(inner.get("type") or "error")
        return "detail_object"
    if isinstance(detail, str):
        return detail[:80]
    return None


def _mint_client_key(api_base: str, admin_key: str, project: str) -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    status, body, _ = _post(
        f"{api_base}/admin/api-keys",
        {"project_id": project, "name": f"campaign-{stamp}"},
        admin_key,
        30.0,
    )
    if status != 201 or not isinstance(body, dict) or "api_key" not in body:
        raise SystemExit(
            f"could not mint a client key: HTTP {status}, error {_error_kind(body)}"
        )
    return str(body["api_key"])


def _readiness(api_base: str) -> str:
    try:
        with urllib.request.urlopen(f"{api_base}/health/ready", timeout=10) as response:
            body = json.loads(response.read().decode())
        return str(body.get("status", "unknown"))
    except (urllib.error.URLError, TimeoutError) as error:
        return f"unreachable: {type(error).__name__}"


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    admin_key = os.environ.get("SABIROUTE_ADMIN_KEY")
    if not admin_key:
        print("SABIROUTE_ADMIN_KEY is not set; it is required to mint a client key.")
        return 3

    ready = _readiness(args.api_base)
    if ready != "ready":
        print(f"gateway is not ready at {args.api_base}: {ready}")
        return 3

    client_key = _mint_client_key(args.api_base, admin_key, args.project)
    print(f"minted a client key for project {args.project}")

    records: list[dict[str, Any]] = []
    url = f"{args.api_base}/v1/chat/completions"
    started_at = datetime.now(UTC)
    for index in range(args.requests):
        alias = DEFAULT_ALIASES[index % len(DEFAULT_ALIASES)]
        prompt = PROMPTS[index % len(PROMPTS)]
        request_type = REQUEST_TYPES[index % len(REQUEST_TYPES)]
        payload: dict[str, Any] = {
            "model": alias,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": args.max_tokens,
        }
        if request_type is not None:
            payload["sabi_route_request_type"] = request_type
        status, body, latency = _post(url, payload, client_key, args.timeout)
        records.append(
            {
                "index": index,
                "alias": alias,
                "request_type": request_type,
                "status": status,
                "latency_ms": round(latency, 1),
                "outcome": "success" if status == 200 else "failure",
                "error": None if status == 200 else _error_kind(body),
            }
        )
        if (index + 1) % 10 == 0:
            successes = sum(1 for record in records if record["outcome"] == "success")
            print(
                f"  {index + 1}/{args.requests} sent, {successes} successes, "
                f"{len(records) - successes} failures"
            )
        if index + 1 < args.requests and args.delay > 0:
            time.sleep(args.delay)

    finished_at = datetime.now(UTC)
    by_alias: dict[str, dict[str, int]] = {}
    for record in records:
        tally = by_alias.setdefault(record["alias"], {"success": 0, "failure": 0})
        tally[record["outcome"]] += 1
    summary = {
        "campaign": "phase13-observation-campaign",
        "started_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "api_base": args.api_base,
        "requests": args.requests,
        "delay_seconds": args.delay,
        "outcomes": {
            "success": sum(1 for r in records if r["outcome"] == "success"),
            "failure": sum(1 for r in records if r["outcome"] == "failure"),
        },
        "by_alias": by_alias,
        "http_status": {
            code: sum(1 for r in records if r["status"] == code)
            for code in sorted({r["status"] for r in records})
        },
        "records": records,
    }
    output = Path(args.output)
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_text(json.dumps(summary, indent=2))
    temporary.replace(output)
    print(f"wrote {output}")
    print(f"outcomes: {summary['outcomes']}")
    for alias, tally in by_alias.items():
        print(f"  {alias}: {tally['success']} success, {tally['failure']} failure")
    return 0


if __name__ == "__main__":
    sys.exit(main())
