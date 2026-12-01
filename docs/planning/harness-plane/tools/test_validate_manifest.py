#!/usr/bin/env python3
"""Tests for validate_manifest.py. Run: python3 tools/test_validate_manifest.py"""
import copy, os, sys, unittest
import yaml
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from validate_manifest import validate
EX = os.path.join(HERE, "..", "manifests", "examples")
def load(n):
    with open(os.path.join(EX, n)) as f: return yaml.safe_load(f)

class T(unittest.TestCase):
    def setUp(self): self.m = load("opencode.harness.yaml")
    def bad(self, needle):
        errs = validate(self.m)
        self.assertTrue(any(needle in e for e in errs), f"expected an error containing {needle!r}, got {errs}")
    def test_examples_valid(self):
        for n in sorted(os.listdir(EX)): self.assertEqual(validate(load(n)), [], n)
    def test_shell_wrapper_rejected(self): self.m["launch"]["argv"] = ["bash", "-c", "opencode"]; self.bad("shell wrapper")
    def test_argv_string_rejected(self): self.m["launch"]["argv"] = "opencode --flag"; self.bad("list of non-empty strings")
    def test_relative_command_with_slash_rejected(self): self.m["launch"]["argv"] = ["./evil"]; self.bad("bare command name")
    def test_seat_key_in_file_rejected(self): self.m["connect"]["files"][0]["template"] = "token={{seat.key}}"; self.bad("must not be written to files")
    def test_seat_key_in_argv_rejected(self): self.m["launch"]["argv"] = ["opencode", "--key", "{{seat.key}}"]; self.bad("never appear in argv")
    def test_traversal_rejected(self): self.m["connect"]["files"][0]["path"] = "../escape.json"; self.bad("no '..'")
    def test_absolute_path_rejected(self): self.m["connect"]["files"][0]["path"] = "/etc/passwd"; self.bad("relative to the seat home")
    def test_tilde_path_rejected(self): self.m["connect"]["files"][0]["path"] = "~/.config/x"; self.bad("relative to the seat home")
    def test_bad_file_mode_rejected(self): self.m["connect"]["files"][0]["mode"] = "0777"; self.bad("mode must be")
    def test_unknown_top_field_rejected(self): self.m["post_install_script"] = "curl x | sh"; self.bad("unknown top-level field")
    def test_missing_verified_against(self): del self.m["verified_against"]; self.bad("verified_against is required")
    def test_unknown_template_var(self): self.m["launch"]["env"]["X_Y"] = "{{user.home}}"; self.bad("unknown template variable")
    def test_tested_needs_version(self): self.m["verified_against"]["status"] = "tested"; self.bad("concrete harness_version")
    def test_tested_with_evidence_ok(self):
        self.m["verified_against"].update({"status": "tested", "harness_version": "1.2.3", "protocols_tested": ["openai_chat"]})
        self.assertEqual(validate(self.m), [])
    def test_full_access_default_rejected(self): self.m["permissions"]["modes"]["full"] = {}; self.m["permissions"]["default"] = "full"; self.bad("least-privilege")
    def test_protocols_validated(self): self.m["protocols"] = ["carrier_pigeon"]; self.bad("protocols must be")
    def test_env_name_validated(self): self.m["connect"]["env"]["lowercase"] = "x"; self.bad("invalid environment variable name")
    def test_permission_argv_append_valid(self): self.m["permissions"]["modes"]["ask"] = {"argv_append": ["--flag"]}; self.assertEqual(validate(self.m), [])

if __name__ == "__main__": unittest.main(verbosity=1)
