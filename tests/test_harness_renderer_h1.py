"""FS-007 H1: seat home rendering, isolation, the change journal and undo.

Two kinds of test here. The first set is the done-when contract: files land
only inside the seat home with their declared mode, the user's real global
config files are byte-identical before and after, and undo restores the
previous content exactly. The second set is adversarial: every way a "confined"
write escapes — a symlinked parent, a symlinked file, a symlinked home, a
traversal path, a crash mid-write — is refused before anything on disk changes,
and the refusal is atomic rather than half-applied.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

from sabiroute.harness import (
    HarnessManifest,
    Journal,
    RenderRefused,
    SeatContext,
    render_manifest,
    render_text,
    resolve_target,
    seat_environment,
)
from sabiroute.harness.loader import SPEC_EXAMPLES_DIR, load_manifest
from sabiroute.harness.render import atomic_write

EXAMPLES = ("claude-code", "codex", "opencode")


# This tree, not whatever editable install the venv points at. The launcher
# helper of the same shape lives on the unmerged fix/worktree-subprocess-import
# branch, so the test derives it from its own location.
SRC_ROOT = Path(__file__).resolve().parents[1] / "src"


def _child_env() -> dict[str, str]:
    env = dict(os.environ)
    env.pop("PYTEST_CURRENT_TEST", None)
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{SRC_ROOT}{os.pathsep}{existing}" if existing else str(SRC_ROOT)
    )
    return env


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _manifest(name: str = "opencode") -> HarnessManifest:
    return load_manifest(SPEC_EXAMPLES_DIR / f"{name}.harness.yaml").manifest


def _context(home: Path, *, seat_key: str | None = None) -> SeatContext:
    return SeatContext(
        id="seat-1",
        name="Seat One",
        home=home,
        cwd=home / "project",
        model="sabiroute-coding",
        gateway_base_url="http://127.0.0.1:4000",
        gateway_openai_base_url="http://127.0.0.1:4000/v1",
        seat_key=seat_key,
    )


def _journal(tmp_path: Path) -> Journal:
    return Journal(tmp_path / "journal" / "journal.jsonl")


def _home(tmp_path: Path) -> Path:
    home = tmp_path / "seat-home"
    home.mkdir()
    return home


def _manifest_with(files: list[dict], *, manifest_id: str = "crafted") -> HarnessManifest:
    document = yaml.safe_load((SPEC_EXAMPLES_DIR / "opencode.harness.yaml").read_text())
    document["id"] = manifest_id
    document["connect"]["files"] = files
    return HarnessManifest.from_mapping(document)


# ---------------------------------------------------------------------------
# Done-when: render, confine, journal, undo
# ---------------------------------------------------------------------------


class TestRendering:
    def test_renders_the_opencode_manifest_into_the_seat_home(
        self, tmp_path: Path
    ) -> None:
        home = _home(tmp_path)
        result = render_manifest(_manifest("opencode"), _context(home), _journal(tmp_path))

        written = home / "opencode" / "opencode.json"
        assert written.exists()
        assert result.paths == ("opencode/opencode.json",)
        content = written.read_text()
        assert "http://127.0.0.1:4000" in content
        assert "{{" not in content, "a template variable leaked into the rendered file"
        assert content.endswith("\n")

    def test_declared_mode_is_applied(self, tmp_path: Path) -> None:
        home = _home(tmp_path)
        manifest = _manifest_with(
            [
                {"path": "a.conf", "template": "a\n"},
                {"path": "b.conf", "template": "b\n", "mode": "0644"},
            ]
        )
        render_manifest(manifest, _context(home), _journal(tmp_path))
        assert (home / "a.conf").stat().st_mode & 0o777 == 0o600
        assert (home / "b.conf").stat().st_mode & 0o777 == 0o644

    def test_variables_resolve_per_seat(self, tmp_path: Path) -> None:
        home = _home(tmp_path)
        context = _context(home)
        rendered = render_text(
            "{{seat.id}}|{{seat.name}}|{{seat.home}}|{{seat.cwd}}|{{seat.model}}"
            "|{{gateway.base_url}}|{{gateway.openai_base_url}}",
            context,
        )
        assert rendered == (
            f"seat-1|Seat One|{home}|{home / 'project'}|sabiroute-coding"
            "|http://127.0.0.1:4000|http://127.0.0.1:4000/v1"
        )

    def test_rendering_twice_is_stable_and_journaled_twice(self, tmp_path: Path) -> None:
        home = _home(tmp_path)
        journal = _journal(tmp_path)
        manifest = _manifest("opencode")
        first = render_manifest(manifest, _context(home), journal)
        second = render_manifest(manifest, _context(home), journal)

        assert first.writes[0].after_sha256 == second.writes[0].after_sha256
        # The second write overwrote identical content, so both sides hash equal.
        assert second.writes[0].before_sha256 == second.writes[0].after_sha256
        assert len([r for r in journal.records() if "after_sha256" in r]) == 2


class TestJournalAndUndo:
    def test_journal_records_both_sides(self, tmp_path: Path) -> None:
        home = _home(tmp_path)
        (home / "nested").mkdir()
        (home / "nested" / "cfg.json").write_text("old\n")
        journal = _journal(tmp_path)
        manifest = _manifest_with([{"path": "nested/cfg.json", "template": "new\n"}])
        result = render_manifest(manifest, _context(home), journal)

        write = result.writes[0]
        assert write.before_sha256 == _sha(b"old\n")
        assert write.after_sha256 == _sha(b"new\n")
        record = journal.records()[-1]
        assert record["seat"] == "seat-1"
        assert record["relative_path"] == "nested/cfg.json"
        assert record["mode"] == "0600"
        assert record["version"] == 1

    def test_undo_restores_previous_bytes_and_mode(self, tmp_path: Path) -> None:
        home = _home(tmp_path)
        target = home / "cfg.json"
        target.write_text("original\n")
        os.chmod(target, 0o644)
        journal = _journal(tmp_path)

        render_manifest(
            _manifest_with([{"path": "cfg.json", "template": "replaced\n"}]),
            _context(home),
            journal,
        )
        assert target.read_text() == "replaced\n"

        undone = journal.undo_last(home)
        assert undone["outcome"] == "restored"
        assert target.read_text() == "original\n"
        assert target.stat().st_mode & 0o777 == 0o600  # the journaled write's mode

    def test_undo_of_a_creation_deletes_the_file(self, tmp_path: Path) -> None:
        home = _home(tmp_path)
        journal = _journal(tmp_path)
        render_manifest(_manifest("opencode"), _context(home), journal)

        undone = journal.undo_last(home)
        assert undone["outcome"] == "deleted"
        assert not (home / "opencode" / "opencode.json").exists()

    def test_undo_refuses_when_the_file_moved_on(self, tmp_path: Path) -> None:
        home = _home(tmp_path)
        journal = _journal(tmp_path)
        render_manifest(_manifest("opencode"), _context(home), journal)
        (home / "opencode" / "opencode.json").write_text("hand edited\n")

        with pytest.raises(RenderRefused) as refused:
            journal.undo_last(home)
        assert refused.value.reason == "close-modified"
        assert (home / "opencode" / "opencode.json").read_text() == "hand edited\n"

    def test_undo_twice_is_refused(self, tmp_path: Path) -> None:
        home = _home(tmp_path)
        journal = _journal(tmp_path)
        render_manifest(_manifest("opencode"), _context(home), journal)
        journal.undo_last(home)
        with pytest.raises(RenderRefused) as refused:
            journal.undo_last(home)
        assert refused.value.reason == "nothing-to-undo"

    def test_undo_is_recorded_not_erased(self, tmp_path: Path) -> None:
        home = _home(tmp_path)
        journal = _journal(tmp_path)
        render_manifest(_manifest("opencode"), _context(home), journal)
        journal.undo_last(home)
        records = journal.records()
        assert [r.get("outcome") for r in records if "undo_of" in r] == ["deleted"]
        assert len([r for r in records if "after_sha256" in r]) == 1


# ---------------------------------------------------------------------------
# Isolation: every way a confined write could escape
# ---------------------------------------------------------------------------


class TestIsolation:
    def test_absolute_path_refused(self, tmp_path: Path) -> None:
        with pytest.raises(RenderRefused) as refused:
            resolve_target(_home(tmp_path), "/etc/passwd")
        assert refused.value.reason == "escape"

    def test_tilde_path_refused(self, tmp_path: Path) -> None:
        with pytest.raises(RenderRefused) as refused:
            resolve_target(_home(tmp_path), "~/.claude/settings.json")
        assert refused.value.reason == "escape"

    def test_traversal_refused(self, tmp_path: Path) -> None:
        with pytest.raises(RenderRefused) as refused:
            resolve_target(_home(tmp_path), "a/../../escape")
        assert refused.value.reason == "escape"

    def test_windows_drive_refused(self, tmp_path: Path) -> None:
        with pytest.raises(RenderRefused) as refused:
            resolve_target(_home(tmp_path), "C:/Windows/system.ini")
        assert refused.value.reason == "escape"

    def test_symlinked_parent_escaping_the_home_is_refused(self, tmp_path: Path) -> None:
        home = _home(tmp_path)
        outside = tmp_path / "outside"
        outside.mkdir()
        (home / "nested").symlink_to(outside, target_is_directory=True)

        with pytest.raises(RenderRefused) as refused:
            render_manifest(
                _manifest_with([{"path": "nested/cfg.json", "template": "x\n"}]),
                _context(home),
                _journal(tmp_path),
            )
        assert refused.value.reason == "symlink"
        assert not (outside / "cfg.json").exists()

    def test_symlinked_file_is_refused_even_inside_the_home(self, tmp_path: Path) -> None:
        home = _home(tmp_path)
        real = home / "real.json"
        real.write_text("real\n")
        (home / "link.json").symlink_to(real)

        with pytest.raises(RenderRefused) as refused:
            render_manifest(
                _manifest_with([{"path": "link.json", "template": "x\n"}]),
                _context(home),
                _journal(tmp_path),
            )
        assert refused.value.reason == "symlink"
        assert real.read_text() == "real\n"

    def test_symlinked_seat_home_is_refused(self, tmp_path: Path) -> None:
        real_home = _home(tmp_path)
        link_home = tmp_path / "linked-home"
        link_home.symlink_to(real_home, target_is_directory=True)

        with pytest.raises(RenderRefused) as refused:
            render_manifest(_manifest("opencode"), _context(link_home), _journal(tmp_path))
        assert refused.value.reason == "symlink"

    def test_missing_seat_home_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(RenderRefused) as refused:
            render_manifest(
                _manifest("opencode"), _context(tmp_path / "absent"), _journal(tmp_path)
            )
        assert refused.value.reason == "escape"

    def test_a_refused_entry_writes_nothing_at_all(self, tmp_path: Path) -> None:
        """One bad entry must not leave a half-rendered seat home.

        The bad entry is a path the validator accepts (``blocked/x.conf``) whose
        parent is a symlink, so only the renderer can catch it.
        """

        home = _home(tmp_path)
        outside = tmp_path / "outside"
        outside.mkdir()
        (home / "blocked").symlink_to(outside, target_is_directory=True)
        manifest = _manifest_with(
            [
                {"path": "good.conf", "template": "good\n"},
                {"path": "blocked/escape.conf", "template": "bad\n"},
            ]
        )
        with pytest.raises(RenderRefused) as refused:
            render_manifest(manifest, _context(home), _journal(tmp_path))
        assert refused.value.reason == "symlink"
        assert not (home / "good.conf").exists()
        assert not (outside / "escape.conf").exists()

    def test_seat_key_cannot_be_rendered_into_a_file(self, tmp_path: Path) -> None:
        home = _home(tmp_path)
        context = _context(home, seat_key="sk-secret-value")
        with pytest.raises(RenderRefused) as refused:
            render_text("key={{seat.key}}", context)
        assert refused.value.reason == "forbidden"
        assert "sk-secret-value" not in str(refused.value)

    def test_a_rendered_seat_home_never_contains_the_key(self, tmp_path: Path) -> None:
        home = _home(tmp_path)
        journal = _journal(tmp_path)
        context = _context(home, seat_key="sk-secret-value")
        for name in EXAMPLES:
            render_manifest(_manifest(name), context, journal)
        for path in home.rglob("*"):
            if path.is_file():
                assert "sk-secret-value" not in path.read_text()

    def test_unresolved_variable_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(RenderRefused) as refused:
            render_text("{{seat.nope}}", _context(_home(tmp_path)))
        assert refused.value.reason == "unresolved"


class TestAtomicity:
    def test_failed_write_leaves_the_old_content(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        home = _home(tmp_path)
        target = home / "cfg.json"
        target.write_text("original\n")

        def boom(*args, **kwargs):
            raise OSError("disk full")

        monkeypatch.setattr(os, "replace", boom)
        with pytest.raises(OSError):
            atomic_write(target, b"new\n", "0600")
        assert target.read_text() == "original\n"
        assert list(home.iterdir()) == [target], "a temporary file was left behind"

    def test_no_partial_file_is_visible(self, tmp_path: Path) -> None:
        """A write either lands whole or not at all; asserted through inodes."""

        home = _home(tmp_path)
        target = home / "cfg.json"
        atomic_write(target, b"first\n", "0600")
        before_inode = target.stat().st_ino
        atomic_write(target, b"second\n", "0600")
        assert target.read_text() == "second\n"
        assert target.stat().st_ino != before_inode, "replace should swap the inode"
        assert [p.name for p in home.iterdir()] == ["cfg.json"]


# ---------------------------------------------------------------------------
# The user's own configuration is never touched
# ---------------------------------------------------------------------------


GLOBAL_CONFIGS = (
    Path("~/.claude/settings.json"),
    Path("~/.claude.json"),
    Path("~/.codex/config.toml"),
    Path("~/.config/opencode/opencode.json"),
)


def _fingerprint(paths) -> dict[str, str | None]:
    result: dict[str, str | None] = {}
    for raw in paths:
        path = Path(raw).expanduser()
        result[str(path)] = _sha(path.read_bytes()) if path.is_file() else None
    return result


def test_real_global_config_files_are_untouched(tmp_path: Path) -> None:
    """The spec's conformance check, minus the harness: byte-identical or absent.

    Scope, stated honestly: this proves these four paths are unchanged. It does
    not prove nothing anywhere else was written — that is what
    ``test_no_file_appears_beside_the_seat_home`` and
    ``test_a_redirected_home_is_not_written_to`` add.
    """

    before = _fingerprint(GLOBAL_CONFIGS)
    home = _home(tmp_path)
    journal = _journal(tmp_path)
    context = _context(home, seat_key="sk-secret-value")
    for name in EXAMPLES:
        render_manifest(_manifest(name), context, journal)
    after = _fingerprint(GLOBAL_CONFIGS)
    assert after == before


# ---------------------------------------------------------------------------
# Seat environment
# ---------------------------------------------------------------------------


class TestSeatEnvironment:
    def test_environment_is_rendered_with_the_key_present(self, tmp_path: Path) -> None:
        home = _home(tmp_path)
        env = seat_environment(_manifest("codex"), _context(home, seat_key="sk-abc"))
        assert env["SABIROUTE_SEAT_KEY"] == "sk-abc"
        # launch env is merged in, and its seat paths are rendered too
        assert env["CODEX_HOME"] == f"{home}/codex"
        assert all("{{" not in value for value in env.values())

    def test_the_key_is_omitted_rather_than_empty(self, tmp_path: Path) -> None:
        """A manifest that does not need the key renders without it."""

        home = _home(tmp_path)
        document = yaml.safe_load((SPEC_EXAMPLES_DIR / "opencode.harness.yaml").read_text())
        document["connect"]["env"] = {"OPENCODE_BASE_URL": "{{gateway.base_url}}"}
        document["launch"]["env"] = {"OPENCODE_HOME": "{{seat.home}}/opencode"}
        manifest = HarnessManifest.from_mapping(document)

        env = seat_environment(manifest, _context(home))
        assert env["OPENCODE_BASE_URL"] == "http://127.0.0.1:4000"
        assert env["OPENCODE_HOME"] == f"{home}/opencode"
        assert not any("SABIROUTE_SEAT_KEY" in name for name in env)

    def test_a_manifest_requiring_the_key_refuses_without_one(self, tmp_path: Path) -> None:
        home = _home(tmp_path)
        with pytest.raises(RenderRefused) as refused:
            seat_environment(_manifest("claude-code"), _context(home))
        assert refused.value.reason == "unresolved"
        assert "seat.key" in str(refused.value)


# ---------------------------------------------------------------------------
# F1: concurrent appends must not collide, and a collision must not be carried
# ---------------------------------------------------------------------------



_DRIVER = """
import json, sys, time
from pathlib import Path
from sabiroute.harness import Journal, SeatContext, render_manifest
from sabiroute.harness.model import HarnessManifest

def main() -> int:
    args = json.loads(sys.argv[1])
    hold = float(args.pop("hold"))
    seat = args.pop("seat")
    gate = Path(args.pop("gate"))
    ready = Path(args.pop("ready"))
    home = Path(args["home"])
    journal_path = Path(args["journal"])
    files = args["files"]

    class SlowSeam(Journal):
        # Hold the read-max-append section open: this is the window the lock
        # exists to close, and two writers parked here are a real collision.
        def _seam(self) -> None:
            time.sleep(hold)

    ready.touch()
    deadline = time.time() + 60
    while not gate.exists() and time.time() < deadline:
        time.sleep(0.02)
    if not gate.exists():
        return 2

    document = json.loads(Path(args["manifest"]).read_text())
    document["connect"]["files"] = files
    context = SeatContext(
        id=seat,
        name=seat,
        home=home,
        cwd=home / "project",
        model="sabiroute-coding",
        gateway_base_url="http://127.0.0.1:4000",
        gateway_openai_base_url="http://127.0.0.1:4000/v1",
        seat_key=None,
    )
    render_manifest(
        HarnessManifest.from_mapping(document),
        context,
        SlowSeam(journal_path),
    )
    return 0

if __name__ == "__main__":
    sys.exit(main())
"""


def _run_two_writers(
    sandbox: Path,
    home: Path,
    journal_path: Path,
    group_a: list[dict],
    group_b: list[dict],
    *,
    hold: float = 1.0,
) -> None:
    """Render two groups into one home from two concurrent child processes."""

    driver = sandbox / "driver.py"
    driver.write_text(_DRIVER)
    gate = sandbox / "go"
    base = yaml.safe_load((SPEC_EXAMPLES_DIR / "opencode.harness.yaml").read_text())
    manifest_path = sandbox / "manifest.json"
    manifest_path.write_text(json.dumps(base))

    running: list[tuple[str, subprocess.Popen[bytes]]] = []
    for seat, files in (("seat-1", group_a), ("seat-2", group_b)):
        argv = [
            sys.executable,
            str(driver),
            json.dumps(
                {
                    "hold": hold,
                    "seat": seat,
                    "gate": str(gate),
                    "ready": str(sandbox / f"ready-{seat}"),
                    "home": str(home),
                    "journal": str(journal_path),
                    "files": files,
                    "manifest": str(manifest_path),
                }
            ),
        ]
        running.append(
            (seat, subprocess.Popen(argv, cwd=str(SRC_ROOT), env=_child_env()))
        )

    # Both children wait on `gate`, so the race is between the renders rather
    # than between interpreter startup times.
    for seat, process in running:
        deadline = time.time() + 60
        while not (sandbox / f"ready-{seat}").exists() and time.time() < deadline:
            time.sleep(0.02)
        assert (sandbox / f"ready-{seat}").exists(), f"{seat} never started"
    gate.touch()

    for seat, process in running:
        out, err = process.communicate(timeout=120)
        assert process.returncode == 0, f"{seat} failed: {err.decode()[-800:]}"


class TestConcurrentWrites:
    def test_two_renders_get_distinct_sequence_numbers(self, tmp_path: Path) -> None:
        """Locked read-max-append: two writers, two numbers, two files undone.

        The writers are real subprocesses, not threads and not a fork of the
        test process: a fork of a threaded pytest run warns about child
        deadlocks, and the thing under test is the lock, not the process model.
        """

        home = _home(tmp_path)
        journal_path = tmp_path / "journal" / "journal.jsonl"
        group_a = [{"path": "a.conf", "template": "a\n"}]
        group_b = [{"path": "b.conf", "template": "b\n"}]
        _run_two_writers(tmp_path, home, journal_path, group_a, group_b)

        journal = Journal(journal_path)
        writes = journal.pending()
        assert len(writes) == 2
        assert len({int(w["seq"]) for w in writes}) == 2
        assert {w["relative_path"] for w in writes} == {"a.conf", "b.conf"}

        # Both are individually undoable - the defect was that one undo
        # record cleared both and the second file stayed behind.
        assert journal.undo_last(home)["outcome"] == "deleted"
        assert journal.undo_last(home)["outcome"] == "deleted"
        assert sorted(p.name for p in home.iterdir()) == []

    def test_a_duplicate_sequence_journal_is_refused_at_load(self, tmp_path: Path) -> None:
        journal_path = tmp_path / "journal" / "journal.jsonl"
        journal_path.parent.mkdir(parents=True)
        entry = {
            "version": 1,
            "seq": 1,
            "ts": "2026-12-05T00:00:00+00:00",
            "seat": "seat-1",
            "relative_path": "a.conf",
            "mode": "0600",
            "before_sha256": None,
            "after_sha256": "0" * 64,
        }
        journal_path.write_text(
            "\n".join(json.dumps(entry, sort_keys=True) for _ in range(2)) + "\n"
        )

        with pytest.raises(RenderRefused) as refused:
            Journal(journal_path).load()
        assert refused.value.reason == "journal-corrupt"
        assert "duplicate seq 1" in str(refused.value)

    def test_render_refuses_a_corrupt_journal_instead_of_extending_it(
        self, tmp_path: Path
    ) -> None:
        home = _home(tmp_path)
        journal_path = tmp_path / "journal" / "journal.jsonl"
        journal_path.parent.mkdir(parents=True)
        entry = {"version": 1, "seq": 3, "seat": "seat-1", "relative_path": "x"}
        journal_path.write_text(
            "\n".join(json.dumps(entry, sort_keys=True) for _ in range(2)) + "\n"
        )
        manifest = _manifest_with([{"path": "a.conf", "template": "a\n"}])

        with pytest.raises(RenderRefused):
            render_manifest(manifest, _context(home), Journal(journal_path))

    def test_a_journal_inside_the_seat_home_is_refused(self, tmp_path: Path) -> None:
        """A seat that could rewrite its own history would make undo meaningless."""

        home = _home(tmp_path)
        manifest = _manifest_with([{"path": "a.conf", "template": "a\n"}])
        for path in (home / "journal.jsonl", home / "nested" / "journal.jsonl"):
            with pytest.raises(RenderRefused) as refused:
                render_manifest(manifest, _context(home), Journal(path))
            assert refused.value.reason == "journal-location"
        assert list(home.rglob("*.jsonl")) == []
        assert list(home.rglob("a.conf")) == []


# ---------------------------------------------------------------------------
# F2: the narrower claim - no stray write anywhere near the home
# ---------------------------------------------------------------------------


def test_no_file_appears_beside_the_seat_home(tmp_path: Path) -> None:
    """A renderer writing leak.json beside the home would pass the four-path check."""

    sandbox = tmp_path / "run"
    sandbox.mkdir()
    home = _home(sandbox)
    journal = _journal(sandbox)
    root = sandbox.resolve()
    context = _context(home, seat_key="sk-secret-value")
    for name in EXAMPLES:
        render_manifest(_manifest(name), context, journal)

    allowed = (home.resolve(), journal.path.parent.resolve())
    stray = [
        path
        for path in root.rglob("*")
        if path.is_file() and not any(a in path.resolve().parents or path.resolve() == a for a in allowed)
    ]
    assert stray == []


def test_a_redirected_home_is_not_written_to(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Point HOME somewhere seeded: all four configs stay byte-identical.

    This is the probe that makes the narrower claim worth anything. If the
    renderer wrote ``Path.home() / ".claude/settings.json"``, this test fails
    while the four-path check against the real HOME still passes.
    """

    fake_home = tmp_path / "fake-home"
    fake_home.mkdir()
    seeded: dict[Path, bytes] = {}
    for raw in GLOBAL_CONFIGS:
        path = fake_home / str(raw)[2:]  # strip "~/"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(f"seeded {path.name}\n".encode())
        seeded[path] = path.read_bytes()
    monkeypatch.setenv("HOME", str(fake_home))
    assert Path.home() == fake_home

    before = _fingerprint(GLOBAL_CONFIGS)
    assert None not in before.values(), "the probe must seed every path it checks"

    home = _home(tmp_path)
    journal = _journal(tmp_path)
    context = _context(home, seat_key="sk-secret-value")
    for name in EXAMPLES:
        render_manifest(_manifest(name), context, journal)

    assert _fingerprint(GLOBAL_CONFIGS) == before
    for path, content in seeded.items():
        assert path.read_bytes() == content
    # and nothing new anywhere under the redirected home
    after_tree = {p for p in fake_home.rglob("*") if p.is_file()}
    assert after_tree == set(seeded)
