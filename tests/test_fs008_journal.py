"""FS-008 S1 §17: the journal table (5 tests) — content-free journaling,
undo by path, missing-backup refusal, 30-day prune, sha256 quarantine.
"""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

import pytest
from fs008_support import (
    MODEL,
    NOW,
    Harness,
    journal_for,
    make_harness,
    opencode_manifest,
    up_default,
)

from sabiroute.harness.supervisor import (
    QuarantineStore,
    SupervisorRefused,
    prune_journals,
    undo_path,
)
from sabiroute.evidence import CapabilityEvidence


def _seed_restorable(tmp_path: Path) -> Path:
    """Pre-existing seat-home content so the journal records a "before"."""

    home = (tmp_path / "demo" / ".sabiroute" / "seats" / "dev" / "opencode")
    home.mkdir(parents=True, exist_ok=True)
    target = home / "opencode.json"
    target.write_bytes(b'{"provider":{}}')
    return target


# ---------------------------------------------------------------------------
# §17 row 1: the journal never carries key plaintext or rendered secrets
# ---------------------------------------------------------------------------

def test_journal_content_free(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    row = up_default(h)
    plaintext = h.issuer.plaintexts[row.key_id]
    journal_path = h.daemon._journal_dir / f"{row.seat_id}.jsonl"
    text = journal_path.read_text(encoding="utf-8")
    # No plaintext key, no rendered config content, no secret values.
    assert plaintext not in text
    assert "sr_live_" not in text
    assert "apiKey" not in text
    # The supervisor store is held to the same rule (§13.3).
    store_text = (tmp_path / "state" / "supervisor" / "supervisor.json").read_text()
    assert plaintext not in store_text
    # Only hashes of content appear in the journal.
    record = json.loads(text.splitlines()[0])
    assert record["before_sha256"] is None
    assert len(record["after_sha256"]) == 64


# ---------------------------------------------------------------------------
# §17 row 2: undo restores bytes and revokes the seat key
# ---------------------------------------------------------------------------

def test_undo_restores_and_revokes(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    target = _seed_restorable(tmp_path)
    original = target.read_bytes()

    row = up_default(h)
    assert target.read_bytes() != original  # the render overwrote it

    events: list[tuple[str, dict]] = []
    outcome = undo_path(
        journal_for(h, row),
        target,
        seat_home=Path(row.seat_home),
        revoke=lambda: h.issuer.revoke(row.key_id, NOW) if row.key_id else False,
        on_event=lambda kind, detail: events.append((kind, detail)),
    )
    assert outcome.outcome == "restored"
    assert target.read_bytes() == original
    assert outcome.revoked_key is True
    assert row.key_id in h.issuer.revoked
    assert events and events[0][0] == "seat.undone"
    # Undo is itself a journal record; history is never rewritten.
    seqs = [r.get("undo_of") for r in journal_for(h, row).records()]
    assert 1 in seqs


# ---------------------------------------------------------------------------
# §17 row 3: a missing backup blob refuses — the entry is final
# ---------------------------------------------------------------------------

def test_undo_missing_backup_refuses(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    target = _seed_restorable(tmp_path)
    original = target.read_bytes()

    row = up_default(h)
    journal = journal_for(h, row)
    record = [r for r in journal.records() if "after_sha256" in r][-1]
    blob = journal.blob_dir / record["before_sha256"]
    assert blob.exists()
    blob.unlink()  # pruned, or the backup step failed

    with pytest.raises(SupervisorRefused) as refused:
        undo_path(journal, target, seat_home=Path(row.seat_home))
    assert refused.value.code == "undo_unavailable"
    # The refusal names both hashes and writes nothing.
    assert record["before_sha256"][:12] in refused.value.message
    assert record["after_sha256"][:12] in refused.value.message
    assert target.read_bytes() != original


# ---------------------------------------------------------------------------
# §17 row 4: prune keeps 30 days, sweeps blobs, and is crash-safe
# ---------------------------------------------------------------------------

def test_journal_prune_30d(tmp_path: Path) -> None:
    journal_dir = tmp_path / "state" / "journals"
    journal_dir.mkdir(parents=True)
    path = journal_dir / "seat-1.jsonl"
    blob_dir = journal_dir / "blobs"
    blob_dir.mkdir()

    old_digest = "a" * 64
    recent_digest = "b" * 64
    (blob_dir / old_digest).write_bytes(b"old content")
    (blob_dir / recent_digest).write_bytes(b"recent content")
    orphan = blob_dir / ("c" * 64)
    orphan.write_bytes(b"orphan left by a crash")

    lines = [
        {
            "ts": (NOW - timedelta(days=45)).isoformat(),
            "seq": 1,
            "relative_path": "old.json",
            "before_sha256": old_digest,
            "after_sha256": "d" * 64,
        },
        {
            "ts": (NOW - timedelta(days=1)).isoformat(),
            "seq": 2,
            "relative_path": "recent.json",
            "before_sha256": recent_digest,
            "after_sha256": "e" * 64,
        },
    ]
    path.write_text("".join(json.dumps(item) + "\n" for item in lines))

    report = prune_journals([path], retention_days=30, now=NOW)
    # Old row dropped; its blob and the crash orphan swept; recent blob kept.
    assert (report.journals, report.rows_removed, report.blobs_removed) == (1, 1, 2)
    remaining = [json.loads(line) for line in path.read_text().splitlines()]
    assert [item["seq"] for item in remaining] == [2]
    assert (blob_dir / recent_digest).exists()
    assert not (blob_dir / old_digest).exists()
    assert not orphan.exists()

    # Re-running is idempotent — a crash between row and blob sweeps is safe.
    again = prune_journals([path], retention_days=30, now=NOW)
    assert (again.rows_removed, again.blobs_removed) == (0, 0)


# ---------------------------------------------------------------------------
# §17 row 5: quarantine is keyed by manifest sha256 (3 gate failures / 24 h)
# ---------------------------------------------------------------------------

def test_manifest_quarantine_sha256(tmp_path: Path) -> None:
    store = QuarantineStore(tmp_path / "quarantine.json")
    assert store.record_gate_failure("sha-A", now=NOW) is False
    assert store.record_gate_failure("sha-A", now=NOW) is False
    assert store.is_quarantined("sha-A") is False
    assert store.record_gate_failure("sha-A", now=NOW) is True
    assert store.is_quarantined("sha-A") is True
    # A different manifest is unaffected.
    assert store.is_quarantined("sha-B") is False

    entry = store.unquarantine(
        "sha-A", reason="fixed upstream", cleared_by="owner", now=NOW
    )
    assert entry.cleared_by == "owner"
    assert store.is_quarantined("sha-A") is False

    # Daemon level: repeated gate refusals quarantine the sha, and the next
    # up refuses before creating anything.
    h = make_harness(tmp_path / "daemon", evidence=CapabilityEvidence())
    manifest = opencode_manifest()
    for _ in range(3):
        with pytest.raises(SupervisorRefused) as refused:
            h.daemon.up(
                name="dev",
                manifest=manifest,
                virtual_model=MODEL,
                known_models=frozenset({MODEL}),
            )
        assert refused.value.code == "unknown_capability"
    assert h.daemon.quarantine.is_quarantined(manifest.sha256)
    assert "manifest.quarantined" in [
        e["kind"] for e in h.daemon.store.events("dev")
    ]
    with pytest.raises(SupervisorRefused) as refused:
        h.daemon.up(
            name="dev",
            manifest=manifest,
            virtual_model=MODEL,
            known_models=frozenset({MODEL}),
        )
    assert refused.value.code == "manifest_quarantined"
    assert h.issuer.records == {}