"""FS-009 (§1, §2, §8): conformance records and derived badges.

The rule under test throughout: a badge is derived from evidence and never
rounds up. A manifest claiming ``status: tested`` with no record is
``untested``, not ``verified``.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sabiroute.harness.badges import (
    BADGE_LOCAL,
    BADGE_STALE,
    BADGE_UNTESTED,
    BADGE_VERIFIED,
    ConformanceRecord,
    build_index,
    derive_badge,
    evidence_digest,
    load_records,
    parse_record,
    render_index,
)
from sabiroute.harness.loader import ManifestEntry
from sabiroute.harness.model import HarnessManifest

SHA = "a" * 64
OTHER_SHA = "b" * 64
VERSION = "0.4.2"


def _record(**overrides: object) -> ConformanceRecord:
    base: dict[str, object] = {
        "manifest_id": "opencode",
        "manifest_sha256": SHA,
        "harness_version": VERSION,
        "completed": True,
        "ran_at": "2026-12-08T10:00:00Z",
        "evidence_sha256": "c" * 64,
    }
    base.update(overrides)
    return ConformanceRecord(**base)  # type: ignore[arg-type]


def _badge(**overrides: object):  # noqa: ANN202
    base: dict[str, object] = {
        "manifest_id": "opencode",
        "name": "OpenCode",
        "manifest_sha256": SHA,
        "pinned_version": VERSION,
        "claimed_tested": True,
        "source": "builtin",
    }
    base.update(overrides)
    return derive_badge(**base)  # type: ignore[arg-type]


# --- §1 badge levels --------------------------------------------------------


def test_matching_record_is_verified() -> None:
    badge = _badge(records=[_record()])
    assert badge.badge == BADGE_VERIFIED
    assert badge.tested_at == "2026-12-08T10:00:00Z"


def test_manifest_edited_after_its_record_is_stale() -> None:
    badge = _badge(manifest_sha256=OTHER_SHA, records=[_record()])
    assert badge.badge == BADGE_STALE
    assert "manifest changed" in badge.detail


def test_claimed_tested_without_a_record_is_untested() -> None:
    """The badge never rounds up: a claim is not evidence."""

    badge = _badge(claimed_tested=True, records=[])
    assert badge.badge == BADGE_UNTESTED
    assert "claims tested but no conformance record" in badge.detail


def test_user_path_manifest_is_local() -> None:
    badge = _badge(source="user", records=[_record()])
    assert badge.badge == BADGE_LOCAL


def test_record_for_a_different_harness_version_is_stale() -> None:
    badge = _badge(records=[_record(harness_version="0.3.0")])
    assert badge.badge == BADGE_STALE
    assert "0.3.0" in badge.detail


def test_incomplete_run_is_stale() -> None:
    badge = _badge(records=[_record(completed=False)])
    assert badge.badge == BADGE_STALE
    assert "did not complete" in badge.detail


def test_newest_record_decides() -> None:
    older = _record(ran_at="2026-12-01T00:00:00Z", manifest_sha256=OTHER_SHA)
    newer = _record(ran_at="2026-12-08T00:00:00Z")
    badge = _badge(records=[older, newer])
    assert badge.badge == BADGE_VERIFIED
    assert [item.ran_at for item in badge.records] == [
        "2026-12-08T00:00:00Z",
        "2026-12-01T00:00:00Z",
    ]


# --- §2 records -------------------------------------------------------------


def test_evidence_digest_is_canonical() -> None:
    left = evidence_digest({"b": 1, "a": 2})
    right = evidence_digest({"a": 2, "b": 1})
    assert left == right
    assert len(left) == 64


def test_parse_record_round_trips() -> None:
    record = _record()
    assert parse_record(record.as_dict()) == record


@pytest.mark.parametrize(
    "document",
    [
        {"format": 2},
        {"format": 1},
        {"format": 1, "manifest_id": "x"},
    ],
)
def test_parse_record_refuses_malformed_documents(document: dict) -> None:
    with pytest.raises(ValueError):
        parse_record(document)


def test_load_records_groups_by_manifest(tmp_path: Path) -> None:
    target = tmp_path / "opencode" / f"{SHA}.json"
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps(_record().as_dict()), encoding="utf-8")
    by_manifest, problems = load_records(tmp_path)
    assert problems == []
    assert [item.manifest_id for item in by_manifest["opencode"]] == ["opencode"]


def test_malformed_record_is_reported_by_path(tmp_path: Path) -> None:
    target = tmp_path / "opencode" / "broken.json"
    target.parent.mkdir(parents=True)
    target.write_text("{not json", encoding="utf-8")
    by_manifest, problems = load_records(tmp_path)
    assert by_manifest == {}
    assert len(problems) == 1
    assert problems[0].path == str(target)


def test_missing_records_dir_is_empty_not_an_error(tmp_path: Path) -> None:
    by_manifest, problems = load_records(tmp_path / "absent")
    assert by_manifest == {}
    assert problems == []


# --- §3 index ---------------------------------------------------------------


def _entry(
    manifest_id: str, *, source: str = "builtin", sha: str = SHA
) -> ManifestEntry:
    manifest = HarnessManifest.from_mapping(
        {
            "format": 1,
            "id": manifest_id,
            "name": manifest_id.title(),
            "maintainer": "test",
            "verified_against": {
                "status": "tested",
                "date": "2026-12-01",
                "harness_version": VERSION,
                "protocols_tested": ["openai_chat"],
            },
            "protocols": ["openai_chat"],
            "connect": {"env": {}, "files": []},
            "launch": {"argv": [manifest_id]},
            "permissions": {"default": "ask", "modes": {"ask": {}}},
        }
    )
    return ManifestEntry(manifest=manifest, sha256=sha, path="<test>", source=source)


def test_index_sorts_strongest_badge_first(tmp_path: Path) -> None:
    target = tmp_path / "opencode" / f"{SHA}.json"
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps(_record().as_dict()), encoding="utf-8")

    index = build_index(
        [_entry("zeta"), _entry("opencode"), _entry("userone", source="user")],
        records_dir=tmp_path,
    )
    assert [badge.badge for badge in index.badges] == [
        BADGE_VERIFIED,
        BADGE_UNTESTED,
        BADGE_LOCAL,
    ]
    assert index.counts()[BADGE_VERIFIED] == 1


def test_index_json_has_stable_keys_and_no_secrets(tmp_path: Path) -> None:
    index = build_index([_entry("opencode")], records_dir=tmp_path)
    payload = index.as_dict()
    assert set(payload) == {"badges", "problems"}
    assert set(payload["badges"][0]) == {
        "id",
        "name",
        "badge",
        "harness_version",
        "tested_at",
        "source",
        "detail",
        "records",
    }
    assert "key" not in json.dumps(payload).lower()


def test_render_index_prints_a_row_per_manifest(tmp_path: Path) -> None:
    index = build_index([_entry("opencode")], records_dir=tmp_path)
    text = render_index(index)
    assert "BADGE" in text
    assert "opencode" in text
    assert BADGE_UNTESTED in text


def test_render_index_reports_unreadable_records(tmp_path: Path) -> None:
    target = tmp_path / "opencode" / "broken.json"
    target.parent.mkdir(parents=True)
    target.write_text("{not json", encoding="utf-8")
    index = build_index([_entry("opencode")], records_dir=tmp_path)
    assert "! unreadable record" in render_index(index)
    assert index.problems[0].path == str(target)
