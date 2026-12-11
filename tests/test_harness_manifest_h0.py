
"""FS-007 H0: harness manifest model, validator, registry and schema.

The first block is a port of the reference validator's 19 tests
(``docs/planning/harness-plane/tools/test_validate_manifest.py``) so the same
fixtures read the same way in SabiRoute's own suite. The block after it is a
parity check that runs the *doc-side reference* against the same mutations and
fails if the two disagree, so "every reference rule is enforced" is measured
rather than asserted.

The rest covers what H0 adds beyond the reference: the built-in registry, user
``registry_paths``, the config block, the committed JSON Schema artifact, and
the boundary between what the schema accepts and what the validator refuses.
"""

from __future__ import annotations

# ruff: noqa: E402 -- imports below follow deliberate sys.path setup.
import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from sabiroute.config.models import HarnessPlaneSettings, SabiRouteConfig
from sabiroute.harness import (
    EXTRA_RULES,
    MANIFEST_SCHEMA,
    HarnessManifest,
    ManifestLoadError,
    ManifestRegistry,
    ManifestValidationError,
    load_registry,
    validate_manifest,
)
from sabiroute.harness.loader import (
    BUILTIN_REGISTRY_DIR,
    SPEC_EXAMPLES_DIR,
    ManifestEntry,
    load_manifest,
    read_manifest_document,
    registry_from_config,
)
from sabiroute.harness.schema import SCHEMA_ARTIFACT_PATH, export_schema

REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_NAMES = (
    "claude-code.harness.yaml",
    "codex.harness.yaml",
    "opencode.harness.yaml",
)


def load_example(name: str = "opencode.harness.yaml") -> dict:
    return yaml.safe_load((SPEC_EXAMPLES_DIR / name).read_text())


def load_reference_validator():
    """Import the doc-side reference validator by path, or skip."""

    path = REPO_ROOT / "docs/planning/harness-plane/tools/validate_manifest.py"
    if not path.exists():
        pytest.skip(f"reference validator not present at {path}")
    spec = importlib.util.spec_from_file_location("reference_validate_manifest", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# Ported from tools/test_validate_manifest.py (all 19 cases)
# ---------------------------------------------------------------------------


class TestReferenceRulesPorted:
    """The reference validator's own test cases, against the in-tree validator."""

    def setup_method(self) -> None:
        self.manifest = load_example("opencode.harness.yaml")
        self.manifest["verified_against"] = {
            "status": "untested",
            "harness_version": "unknown",
            "date": "2026-11-27",
        }

    def bad(self, needle: str) -> list[str]:
        errors = validate_manifest(self.manifest)
        assert any(needle in error for error in errors), (
            f"expected an error containing {needle!r}, got {errors}"
        )
        return errors

    def test_examples_valid(self) -> None:
        for name in EXAMPLE_NAMES:
            assert validate_manifest(load_example(name)) == [], name

    def test_shell_wrapper_rejected(self) -> None:
        self.manifest["launch"]["argv"] = ["bash", "-c", "opencode"]
        self.bad("shell wrapper")

    def test_argv_string_rejected(self) -> None:
        self.manifest["launch"]["argv"] = "opencode --flag"
        self.bad("list of non-empty strings")

    def test_relative_command_with_slash_rejected(self) -> None:
        self.manifest["launch"]["argv"] = ["./evil"]
        self.bad("bare command name")

    def test_seat_key_in_file_rejected(self) -> None:
        self.manifest["connect"]["files"][0]["template"] = "token={{seat.key}}"
        self.bad("must not be written to files")

    def test_seat_key_in_argv_rejected(self) -> None:
        self.manifest["launch"]["argv"] = ["opencode", "--key", "{{seat.key}}"]
        self.bad("never appear in argv")

    def test_traversal_rejected(self) -> None:
        self.manifest["connect"]["files"][0]["path"] = "../escape.json"
        self.bad("no '..'")

    def test_absolute_path_rejected(self) -> None:
        self.manifest["connect"]["files"][0]["path"] = "/etc/passwd"
        self.bad("relative to the seat home")

    def test_tilde_path_rejected(self) -> None:
        self.manifest["connect"]["files"][0]["path"] = "~/.config/x"
        self.bad("relative to the seat home")

    def test_bad_file_mode_rejected(self) -> None:
        self.manifest["connect"]["files"][0]["mode"] = "0777"
        self.bad("mode must be")

    def test_unknown_top_field_rejected(self) -> None:
        self.manifest["post_install_script"] = "curl x | sh"
        self.bad("unknown top-level field")

    def test_missing_verified_against(self) -> None:
        del self.manifest["verified_against"]
        self.bad("verified_against is required")

    def test_unknown_template_var(self) -> None:
        self.manifest["launch"]["env"]["X_Y"] = "{{user.home}}"
        self.bad("unknown template variable")

    def test_tested_needs_version(self) -> None:
        self.manifest["verified_against"]["status"] = "tested"
        self.bad("concrete harness_version")

    def test_tested_with_evidence_ok(self) -> None:
        self.manifest["verified_against"].update(
            {
                "status": "tested",
                "harness_version": "1.2.3",
                "protocols_tested": ["openai_chat"],
            }
        )
        assert validate_manifest(self.manifest) == []

    def test_full_access_default_rejected(self) -> None:
        self.manifest["permissions"]["modes"]["full"] = {}
        self.manifest["permissions"]["default"] = "full"
        self.bad("least-privilege")

    def test_protocols_validated(self) -> None:
        self.manifest["protocols"] = ["carrier_pigeon"]
        self.bad("protocols must be")

    def test_env_name_validated(self) -> None:
        self.manifest["connect"]["env"]["lowercase"] = "x"
        self.bad("invalid environment variable name")

    def test_permission_argv_append_valid(self) -> None:
        self.manifest["permissions"]["modes"]["ask"] = {"argv_append": ["--flag"]}
        assert validate_manifest(self.manifest) == []


# ---------------------------------------------------------------------------
# Parity with the doc-side reference validator
# ---------------------------------------------------------------------------


def _set_path(*keys: str):
    def apply(manifest: dict) -> None:
        target = manifest
        for key in keys[:-1]:
            target = target[key]
        target[keys[-1]] = "__MUTATED__"

    return apply


def _argv(value: object):
    def apply(manifest: dict) -> None:
        manifest["launch"]["argv"] = value

    return apply


def _file_field(field: str, value: object):
    def apply(manifest: dict) -> None:
        manifest["connect"]["files"][0][field] = value

    return apply


def _top_field(field: str, value: object):
    def apply(manifest: dict) -> None:
        manifest[field] = value

    return apply


#: Mutations both engines must judge identically (refused, or accepted).
MUTATIONS = (
    ("argv is a string", _argv("opencode --flag")),
    ("argv is empty", _argv([])),
    ("argv item is not a string", _argv(["opencode", 3])),
    ("shell wrapper", _argv(["bash", "-c", "opencode"])),
    ("shell by absolute path", _argv(["/bin/sh", "-c", "opencode"])),
    ("relative path", _argv(["./evil"])),
    ("seat.key in argv", _argv(["opencode", "--key", "{{seat.key}}"])),
    ("unknown argv variable", _argv(["opencode", "{{user.home}}"])),
    ("absolute file path", _file_field("path", "/etc/passwd")),
    ("tilde file path", _file_field("path", "~/.config/x")),
    ("traversal", _file_field("path", "../escape.json")),
    ("windows drive path", _file_field("path", "C:/Windows/x")),
    ("bad file mode", _file_field("mode", "0777")),
    ("seat.key in template", _file_field("template", "token={{seat.key}}")),
    ("unknown template var", _file_field("template", "{{user.home}}")),
    ("unknown top field", _top_field("post_install_script", "curl x | sh")),
    ("bad format", _top_field("format", 2)),
    ("bad id", _top_field("id", "Bad_ID")),
    ("empty name", _top_field("name", "  ")),
    ("missing maintainer", _set_path("maintainer")),
    ("bad protocol", _top_field("protocols", ["carrier_pigeon"])),
    ("empty protocols", _top_field("protocols", [])),
    ("tested without version", _set_path("verified_against", "status")),
    ("full access default", _set_path("permissions", "default")),
    ("invalid env name", _set_path("connect", "env", "lowercase")),
    ("requires unknown field", _set_path("requires", "nonsense")),
    ("bad min_context_tokens", _set_path("requires", "min_context_tokens")),
    ("connect unknown field", _set_path("connect", "nonsense")),
    ("launch unknown field", _set_path("launch", "nonsense")),
    ("bad ready kind", _set_path("ready", "kind")),
    ("bad guidance mode", _set_path("guidance", "mode")),
    ("bad connect model method", _set_path("connect", "model", "method")),
    ("limits not a list", _top_field("limits", "none")),
    ("install not a mapping", _top_field("install", "nope")),
)


def test_parity_with_reference_validator_on_mutations() -> None:
    """Every mutation either engine refuses, the other refuses too.

    This is the measured form of "enforces every rule the reference validator
    enforces": run both engines over the same mutations of a real example and
    fail on any disagreement in either direction.
    """

    reference = load_reference_validator()
    base = load_example("opencode.harness.yaml")
    disagreements: list[str] = []
    for name, mutate in MUTATIONS:
        document = copy.deepcopy(base)
        mutate(document)
        ours = validate_manifest(document)
        theirs = reference.validate(document)
        if bool(ours) != bool(theirs):
            disagreements.append(f"{name}: ours={ours} reference={theirs}")
    assert not disagreements, "\n".join(disagreements)


def test_parity_with_reference_validator_on_examples() -> None:
    """Both engines accept all three spec examples unchanged."""

    reference = load_reference_validator()
    for name in EXAMPLE_NAMES:
        document = load_example(name)
        assert reference.validate(document) == [], name
        assert validate_manifest(document) == [], name


def test_reference_tested_manifest_accepted_by_both() -> None:
    reference = load_reference_validator()
    document = load_example()
    document["verified_against"].update(
        {
            "status": "tested",
            "harness_version": "1.2.3",
            "protocols_tested": ["openai_chat"],
        }
    )
    assert reference.validate(document) == []
    assert validate_manifest(document) == []


# ---------------------------------------------------------------------------
# Rules this validator adds on top of the reference (documented in EXTRA_RULES)
# ---------------------------------------------------------------------------


class TestExtraRules:
    def setup_method(self) -> None:
        self.manifest = load_example("opencode.harness.yaml")
        self.manifest["verified_against"] = {
            "status": "untested",
            "harness_version": "unknown",
            "date": "2026-11-27",
        }

    def test_boolean_format_is_not_integer_one(self) -> None:
        self.manifest["format"] = True
        assert any("format must be 1" in e for e in validate_manifest(self.manifest))

    def test_homepage_must_be_a_url(self) -> None:
        self.manifest["homepage"] = "opencode.ai"
        assert any("http(s)" in e for e in validate_manifest(self.manifest))

    def test_verified_against_refuses_unknown_keys(self) -> None:
        self.manifest["verified_against"]["evidence_url"] = "https://x"
        assert any(
            "verified_against.evidence_url: unknown field" in e
            for e in validate_manifest(self.manifest)
        )

    def test_verified_against_date_must_be_iso(self) -> None:
        self.manifest["verified_against"]["date"] = "27 November 2026"
        assert any("ISO date" in e for e in validate_manifest(self.manifest))

    def test_protocols_tested_must_be_subset_of_protocols(self) -> None:
        self.manifest["protocols"] = ["openai_chat"]
        self.manifest["verified_against"].update(
            {
                "status": "tested",
                "harness_version": "1.2.3",
                "protocols_tested": ["anthropic_messages"],
            }
        )
        assert any("subset of protocols" in e for e in validate_manifest(self.manifest))

    def test_requires_flags_must_be_booleans(self) -> None:
        self.manifest["requires"]["tools"] = "yes"
        assert any(
            "requires.tools must be true or false" in e
            for e in validate_manifest(self.manifest)
        )

    def test_argv_append_string_is_refused(self) -> None:
        self.manifest["permissions"]["modes"]["ask"] = {"argv_append": "--flag"}
        assert any(
            "argv_append must be a list" in e for e in validate_manifest(self.manifest)
        )

    def test_resume_requires_tested_status(self) -> None:
        self.manifest["resume"] = {"kind": "session"}
        assert any(
            "resume may only be declared" in e for e in validate_manifest(self.manifest)
        )
        self.manifest["verified_against"].update(
            {
                "status": "tested",
                "harness_version": "1.2.3",
                "protocols_tested": ["openai_chat"],
            }
        )
        assert validate_manifest(self.manifest) == []

    def test_connect_files_must_be_a_list(self) -> None:
        self.manifest["connect"]["files"] = {"path": "x"}
        assert any(
            "connect.files must be a list" in e for e in validate_manifest(self.manifest)
        )

    def test_launch_cwd_must_be_a_string(self) -> None:
        self.manifest["launch"]["cwd"] = 7
        assert any(
            "launch.cwd must be a string" in e for e in validate_manifest(self.manifest)
        )

    def test_extra_rules_are_documented_and_really_extra(self) -> None:
        assert len(EXTRA_RULES) == 9
        # The reference validator accepts a boolean format; this module refuses.
        reference = load_reference_validator()
        document = load_example()
        document["format"] = True
        assert reference.validate(document) == []
        assert validate_manifest(document) != []


# ---------------------------------------------------------------------------
# Typed model
# ---------------------------------------------------------------------------


class TestModel:
    def test_from_mapping_reports_path_and_digest(self) -> None:
        document = load_example()
        document["launch"]["argv"] = ["bash", "-c", "opencode"]
        with pytest.raises(ManifestValidationError) as raised:
            HarnessManifest.from_mapping(
                document, source_path="/tmp/x.harness.yaml", sha256="ab" * 32
            )
        assert raised.value.path == "/tmp/x.harness.yaml"
        assert raised.value.sha256 == "ab" * 32
        assert any("shell wrapper" in e for e in raised.value.errors)
        assert "/tmp/x.harness.yaml" in str(raised.value)

    def test_all_errors_reported_in_one_pass(self) -> None:
        document = load_example()
        document["launch"]["argv"] = ["bash"]
        document["protocols"] = ["nope"]
        document["connect"]["files"][0]["path"] = "/etc/x"
        errors = validate_manifest(document)
        assert len(errors) >= 3

    def test_typed_fields(self) -> None:
        manifest = HarnessManifest.from_mapping(load_example("codex.harness.yaml"))
        assert manifest.id == "codex"
        assert manifest.protocols == ("openai_responses",)
        assert manifest.launch_argv == ("codex",)
        assert manifest.requires.tools is True
        assert manifest.requires.min_context_tokens == 100000
        assert manifest.connect_files[0].mode == "0600"
        assert manifest.connect_files[0].path == "codex/config.toml"
        assert manifest.permissions_default == "workspace_write"
        assert manifest.mode("workspace_write") is not None
        assert manifest.mode("nope") is None
        # R-2b: codex is now tested against openai_responses.
        assert manifest.verified_against.status == "tested"
        assert manifest.verified_against.is_tested is True
        assert manifest.verified_against.protocols_tested == ("openai_responses",)

    def test_manifest_is_frozen(self) -> None:
        manifest = HarnessManifest.from_mapping(load_example())
        with pytest.raises(FrozenInstanceError):
            manifest.id = "other"  # type: ignore[misc]

    def test_env_variables_merge_connect_and_launch(self) -> None:
        manifest = HarnessManifest.from_mapping(load_example("claude-code.harness.yaml"))
        env = manifest.env_variables()
        assert env["ANTHROPIC_BASE_URL"] == "{{gateway.base_url}}"
        assert env["CLAUDE_CONFIG_DIR"] == "{{seat.home}}/claude"

    def test_non_mapping_document_refused(self) -> None:
        assert validate_manifest(["not", "a", "mapping"]) == [
            "manifest must be a mapping"
        ]


# ---------------------------------------------------------------------------
# Built-in registry
# ---------------------------------------------------------------------------


class TestBuiltinRegistry:
    def test_all_three_examples_ship_in_package(self) -> None:
        shipped = sorted(p.name for p in BUILTIN_REGISTRY_DIR.glob("*.harness.yaml"))
        assert shipped == sorted(EXAMPLE_NAMES)

    def test_builtin_copies_are_byte_identical_to_the_spec_examples(self) -> None:
        """Drift guard: the built-in registry may not diverge from the docs."""

        for name in EXAMPLE_NAMES:
            assert (BUILTIN_REGISTRY_DIR / name).read_bytes() == (
                SPEC_EXAMPLES_DIR / name
            ).read_bytes(), name

    def test_builtin_registry_loads(self) -> None:
        registry = load_registry()
        assert registry.ids() == ("claude-code", "codex", "opencode")
        assert registry.rejected == []
        assert registry.builtin_dir == str(BUILTIN_REGISTRY_DIR)

    def test_builtin_entries_carry_digest_and_source(self) -> None:
        registry = load_registry()
        for entry in registry.entries.values():
            assert isinstance(entry, ManifestEntry)
            assert entry.source == "builtin"
            assert len(entry.sha256) == 64
            assert entry.sha256 == read_manifest_document(Path(entry.path))[1]

    def test_builtin_manifests_report_verified_status(self) -> None:
        # R-2b promoted claude-code and codex to `tested` against their own
        # protocols, so all three built-ins now carry runtime evidence.
        registry = load_registry()
        assert registry.status_counts() == {"tested": 3, "untested": 0}
        for manifest_id in ("opencode", "claude-code", "codex"):
            assert (
                registry.resolve(manifest_id).manifest.verified_against.status
                == "tested"
            )

    def test_default_registry_has_no_user_paths(self) -> None:
        assert load_registry().user_paths == ()

    def test_resolve_names_known_ids(self) -> None:
        registry = load_registry()
        assert registry.resolve("opencode").manifest.id == "opencode"
        with pytest.raises(ManifestLoadError) as raised:
            registry.resolve("nope")
        assert "unknown harness manifest id 'nope'" in str(raised.value)
        assert "opencode" in str(raised.value)

    def test_registry_is_a_mapping_like_view(self) -> None:
        registry: ManifestRegistry = load_registry()
        assert len(registry) == 3
        assert "codex" in registry
        assert registry.get("codex") is not None
        assert registry.get("missing") is None


# ---------------------------------------------------------------------------
# User registry paths (harness_plane.registry_paths)
# ---------------------------------------------------------------------------


def _write_user_manifest(directory: Path, manifest_id: str = "my-harness") -> Path:
    document = load_example("opencode.harness.yaml")
    document["id"] = manifest_id
    document["name"] = "My Harness"
    path = directory / f"{manifest_id}.harness.yaml"
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    return path


class TestUserRegistryPaths:
    def test_registry_path_directory_loads_alongside_builtins(
        self, tmp_path: Path
    ) -> None:
        path = _write_user_manifest(tmp_path)
        registry = load_registry([tmp_path])
        assert registry.ids() == ("claude-code", "codex", "my-harness", "opencode")
        entry = registry.resolve("my-harness")
        assert entry.source == "user"
        assert entry.path == str(path)
        assert registry.user_paths == (str(tmp_path),)

    def test_registry_path_may_be_a_single_file(self, tmp_path: Path) -> None:
        _write_user_manifest(tmp_path, "single-file")
        registry = load_registry([tmp_path / "single-file.harness.yaml"])
        assert registry.resolve("single-file").source == "user"

    def test_non_manifest_file_is_refused_as_a_registry_path(
        self, tmp_path: Path
    ) -> None:
        other = tmp_path / "notes.yaml"
        other.write_text("hello: world\n")
        with pytest.raises(ManifestLoadError) as raised:
            load_registry([other])
        assert "is not a harness manifest" in str(raised.value)

    def test_missing_registry_path_is_an_error(self, tmp_path: Path) -> None:
        with pytest.raises(ManifestLoadError) as raised:
            load_registry([tmp_path / "absent"])
        assert "registry path does not exist" in str(raised.value)

    def test_invalid_user_manifest_is_quarantined_not_fatal(
        self, tmp_path: Path
    ) -> None:
        good = _write_user_manifest(tmp_path, "good")
        bad = tmp_path / "bad.harness.yaml"
        bad.write_text(
            "format: 1\nid: bad\nname: Bad\nmaintainer: x\n"
            "verified_against: {status: untested, date: '2026-12-05'}\n"
            "protocols: [openai_chat]\n"
            "connect: {env: {}}\n"
            "launch: {argv: [bash, -c, ai]}\n"
            "permissions: {default: ask, modes: {ask: {}}}\n"
        )
        registry = load_registry([tmp_path])

        assert registry.resolve("good").path == str(good)
        assert len(registry.rejected) == 1
        rejected = registry.rejected[0]
        assert rejected.path == str(bad)
        assert rejected.sha256 == read_manifest_document(bad)[1]
        assert any("shell wrapper" in e for e in rejected.errors)

    def test_unparseable_manifest_is_quarantined(self, tmp_path: Path) -> None:
        broken = tmp_path / "broken.harness.yaml"
        broken.write_text("format: [unclosed\n")
        registry = load_registry([tmp_path])
        assert registry.ids() == ("claude-code", "codex", "opencode")
        assert len(registry.rejected) == 1
        assert "cannot parse manifest YAML" in registry.rejected[0].errors[0]
        # FS-007:84 quarantines by sha256, so a file that will not even parse
        # must still be identified by its own bytes. Computed here from the
        # file rather than compared to a constant, so deleting the digest on
        # the parse path fails this test instead of passing a non-empty check.
        assert registry.rejected[0].sha256 == hashlib.sha256(
            broken.read_bytes()
        ).hexdigest()

    def test_parse_error_from_load_manifest_carries_the_digest(
        self, tmp_path: Path
    ) -> None:
        broken = tmp_path / "broken.harness.yaml"
        broken.write_text("format: [unclosed\n")
        with pytest.raises(ManifestLoadError) as raised:
            load_manifest(broken)
        assert raised.value.sha256 == hashlib.sha256(broken.read_bytes()).hexdigest()

    def test_unreadable_bytes_carry_no_digest(self, tmp_path: Path) -> None:
        """Nothing was read, so there is nothing to name — None, not a fake."""

        with pytest.raises(ManifestLoadError) as raised:
            load_manifest(tmp_path / "absent.harness.yaml")
        assert raised.value.sha256 is None

    def test_duplicate_id_across_sources_is_an_error(self, tmp_path: Path) -> None:
        document = load_example("opencode.harness.yaml")
        (tmp_path / "mine.harness.yaml").write_text(yaml.safe_dump(document))
        with pytest.raises(ManifestLoadError) as raised:
            load_registry([tmp_path])
        assert "duplicate harness manifest id 'opencode'" in str(raised.value)

    def test_override_allowed_explicitly(self, tmp_path: Path) -> None:
        document = load_example("opencode.harness.yaml")
        document["name"] = "OpenCode (local pin)"
        path = tmp_path / "mine.harness.yaml"
        path.write_text(yaml.safe_dump(document))
        registry = load_registry([tmp_path], allow_override=True)
        entry = registry.resolve("opencode")
        assert entry.source == "user"
        assert entry.path == str(path)
        assert entry.manifest.name == "OpenCode (local pin)"

    def test_registry_from_config_accepts_mapping_and_typed_block(
        self, tmp_path: Path
    ) -> None:
        _write_user_manifest(tmp_path, "cfg-harness")
        from_mapping = registry_from_config({"registry_paths": [str(tmp_path)]})
        assert "cfg-harness" in from_mapping.ids()

        typed = registry_from_config(HarnessPlaneSettings(registry_paths=[str(tmp_path)]))
        assert "cfg-harness" in typed.ids()

    def test_registry_from_config_reads_the_whole_config_object(
        self, tmp_path: Path
    ) -> None:
        """A SabiRouteConfig carries the block one level down, not on itself."""

        _write_user_manifest(tmp_path, "whole-config")
        config = SabiRouteConfig.from_mapping(
            {"harness_plane": {"registry_paths": [str(tmp_path)]}}
        )
        registry = registry_from_config(config)
        assert "whole-config" in registry.ids()
        assert registry.user_paths == (str(tmp_path),)

    def test_registry_from_config_reads_a_whole_config_mapping(
        self, tmp_path: Path
    ) -> None:
        _write_user_manifest(tmp_path, "mapping-config")
        registry = registry_from_config(
            {"harness_plane": {"registry_paths": [str(tmp_path)]}}
        )
        assert "mapping-config" in registry.ids()

    def test_registry_from_config_refuses_an_object_it_cannot_read(
        self,
    ) -> None:
        """Silently returning built-in only would drop every user manifest."""

        with pytest.raises(ManifestLoadError) as raised:
            registry_from_config(object())
        assert "cannot read harness_plane.registry_paths from object" in str(
            raised.value
        )

    def test_registry_from_config_default_is_builtin_only(self) -> None:
        assert registry_from_config(None).ids() == (
            "claude-code",
            "codex",
            "opencode",
        )
        assert registry_from_config(HarnessPlaneSettings()).ids() == (
            "claude-code",
            "codex",
            "opencode",
        )

    def test_loading_an_entry_directly(self) -> None:
        source = SPEC_EXAMPLES_DIR / "codex.harness.yaml"
        entry = load_manifest(source)
        assert entry.source == "user"
        assert entry.id == "codex"
        assert entry.sha256 == read_manifest_document(source)[1]

    def test_load_manifest_refusal_names_the_file(self, tmp_path: Path) -> None:
        path = tmp_path / "bad.harness.yaml"
        document = load_example()
        document["launch"]["argv"] = ["bash"]
        path.write_text(yaml.safe_dump(document))
        with pytest.raises(ManifestValidationError) as raised:
            load_manifest(path)
        assert str(path) in str(raised.value)
        assert raised.value.sha256 == read_manifest_document(path)[1]


# ---------------------------------------------------------------------------
# Config block: harness_plane.enabled false, no behaviour change
# ---------------------------------------------------------------------------


class TestHarnessPlaneConfig:
    def test_defaults_are_off(self) -> None:
        settings = HarnessPlaneSettings()
        assert settings.enabled is False
        assert settings.registry_paths == []
        assert settings.seat_key_ttl_seconds == 43200
        assert settings.max_seats_per_project == 8

    def test_config_without_the_section_gets_the_defaults(self) -> None:
        config = SabiRouteConfig.from_mapping({"model_list": [], "litellm_settings": {}})
        assert config.harness_plane.enabled is False
        assert config.harness_plane.registry_paths == []

    def test_unknown_key_in_the_section_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            SabiRouteConfig.from_mapping(
                {"harness_plane": {"enabled": False, "registry_path": ["typo"]}}
            )

    def test_ttl_and_seat_cap_are_positive(self) -> None:
        with pytest.raises(ValidationError):
            HarnessPlaneSettings(seat_key_ttl_seconds=0)
        with pytest.raises(ValidationError):
            HarnessPlaneSettings(max_seats_per_project=0)

    def test_registry_paths_reject_empty_strings(self) -> None:
        with pytest.raises(ValidationError):
            HarnessPlaneSettings(registry_paths=["  "])

    def test_repository_config_loads_with_the_plane_off(self) -> None:
        from sabiroute.config.loader import load_config

        config = load_config(REPO_ROOT / "config" / "config.yaml")
        assert config.harness_plane.enabled is False

    def test_request_path_does_not_import_the_harness_plane(self) -> None:
        """Flag-off means absent: the gateway entry point never loads it."""

        probe = (
            "import sys, sabiroute.main; "
            "leaked = sorted(m for m in sys.modules if m.startswith('sabiroute.harness')); "
            "print(leaked); "
            "sys.exit(1 if leaked else 0)"
        )
        completed = subprocess.run(
            [sys.executable, "-c", probe],
            cwd=str(REPO_ROOT / "src"),
            capture_output=True,
            text=True,
            timeout=180,
        )
        assert completed.returncode == 0, completed.stdout + completed.stderr

    def test_harness_plane_adds_no_routes_or_commands(self) -> None:
        """H0 ships data and a loader, nothing a user can call.

        Once H2/H5 land, this test must be rewritten rather than deleted: it is
        the guard that "the flag is off" means "the surface is absent", not
        "the surface is present and hidden".

        Route enumeration walks into included routers on purpose. This FastAPI
        version keeps an included router as one entry in ``app.routes``, so a
        plain ``route.path`` scan sees nothing a router contributes — a seat
        router included there would be invisible to the guard.
        """

        from sabiroute.main import create_app

        def route_paths(app) -> set[str]:
            found: set[str] = set()
            for route in app.routes:
                path = getattr(route, "path", None)
                if path is not None:
                    found.add(path)
                included = getattr(route, "original_router", None)
                if included is not None:
                    found.update(r.path for r in included.routes)
            return found

        hits = sorted(
            p for p in route_paths(create_app()) if "harness" in p or "/seat" in p
        )
        assert hits == [], hits


# ---------------------------------------------------------------------------
# JSON Schema export
# ---------------------------------------------------------------------------


class TestSchemaExport:
    def test_artifact_matches_the_export(self) -> None:
        artifact = REPO_ROOT / SCHEMA_ARTIFACT_PATH
        assert artifact.exists(), f"missing schema artifact at {artifact}"
        assert artifact.read_text() == export_schema()

    def test_schema_identity_and_shape(self) -> None:
        assert (
            MANIFEST_SCHEMA["$schema"]
            == "https://json-schema.org/draft/2020-12/schema"
        )
        assert MANIFEST_SCHEMA["additionalProperties"] is False
        assert set(MANIFEST_SCHEMA["required"]) == {
            "format",
            "id",
            "name",
            "maintainer",
            "verified_against",
            "protocols",
            "connect",
            "launch",
            "permissions",
        }
        assert json.loads(export_schema()) == MANIFEST_SCHEMA

    def test_examples_validate_against_the_schema(self) -> None:
        jsonschema = pytest.importorskip("jsonschema")

        validator = jsonschema.Draft202012Validator(MANIFEST_SCHEMA)
        for name in EXAMPLE_NAMES:
            errors = sorted(
                validator.iter_errors(load_example(name)), key=lambda e: e.message
            )
            assert errors == [], (name, [e.message for e in errors])

    @pytest.mark.parametrize(
        "mutate",
        [
            pytest.param(
                lambda d: d.__setitem__("post_install", "x"), id="unknown-field"
            ),
            pytest.param(
                lambda d: d["launch"].__setitem__("argv", ["bash", "-c", "x"]),
                id="shell-wrapper",
            ),
            pytest.param(
                lambda d: d["connect"]["files"][0].__setitem__("path", "/etc/passwd"),
                id="absolute-path",
            ),
            pytest.param(
                lambda d: d["connect"]["files"][0].__setitem__("mode", "0777"),
                id="file-mode",
            ),
            pytest.param(
                lambda d: d["connect"]["files"][0].__setitem__(
                    "template", "k={{seat.key}}"
                ),
                id="seat-key-in-file",
            ),
            pytest.param(
                lambda d: d["launch"].__setitem__("argv", ["x", "{{seat.key}}"]),
                id="seat-key-in-argv",
            ),
            pytest.param(
                lambda d: d.__setitem__("protocols", ["carrier_pigeon"]),
                id="protocol",
            ),
            pytest.param(
                lambda d: d["permissions"].__setitem__("default", "yolo"),
                id="full-access",
            ),
            pytest.param(
                lambda d: d["launch"]["env"].__setitem__("X", "{{user.home}}"),
                id="unknown-var",
            ),
        ],
    )
    def test_schema_refuses_structural_violations(self, mutate) -> None:
        jsonschema = pytest.importorskip("jsonschema")

        document = load_example("opencode.harness.yaml")
        mutate(document)
        validator = jsonschema.Draft202012Validator(MANIFEST_SCHEMA)
        assert list(validator.iter_errors(document)), "schema accepted a bad manifest"
        assert validate_manifest(document) != []

    def test_schema_is_not_the_validator(self) -> None:
        """The documented boundary: schema-valid does not mean manifest-valid.

        If someone later claims the export is equivalent to the validator, this
        fails. Each case below passes the schema and is refused at load time.
        """

        jsonschema = pytest.importorskip("jsonschema")

        def dangling_default(document: dict) -> None:
            document["permissions"]["default"] = "not_declared"

        def tested_without_evidence(document: dict) -> None:
            document["verified_against"] = {
                "status": "untested",
                "harness_version": "unknown",
                "date": "2026-11-27",
            }
            document["verified_against"]["status"] = "tested"

        def relative_entry_point(document: dict) -> None:
            document["launch"]["argv"] = ["./evil"]

        validator = jsonschema.Draft202012Validator(MANIFEST_SCHEMA)
        for mutate in (
            dangling_default,
            tested_without_evidence,
            relative_entry_point,
        ):
            document = load_example("opencode.harness.yaml")
            mutate(document)
            assert not list(validator.iter_errors(document)), mutate.__name__
            assert validate_manifest(document) != [], mutate.__name__


def test_builtin_manifests_declare_prompt_argv() -> None:
    expected = {
        "claude-code.harness.yaml": ("-p",),
        "codex.harness.yaml": ("exec",),
        "opencode.harness.yaml": ("run",),
    }
    for name, prompt_argv in expected.items():
        manifest = HarnessManifest.from_mapping(load_example(name))
        assert manifest.launch_prompt_argv == prompt_argv


def test_prompt_argv_refuses_seat_key_and_empty() -> None:
    document = load_example("opencode.harness.yaml")
    document["launch"]["prompt_argv"] = ["{{seat.key}}"]
    errors = validate_manifest(document)
    assert any("seat.key" in error and "prompt_argv" in error for error in errors)

    document = load_example("opencode.harness.yaml")
    document["launch"]["prompt_argv"] = []
    errors = validate_manifest(document)
    assert any("prompt_argv" in error for error in errors)
