#!/usr/bin/env python3
"""validate_manifest.py <manifest.yaml>...
Reference validator for HARNESS_MANIFEST_SPEC_v1.md. Needs PyYAML. Exit 0 = all valid, 1 = at least one invalid.
This is a spec-conformance tool, not a security boundary: SabiRoute must re-validate at load time."""
import os, re, sys
import yaml

PROTOCOLS = {"openai_chat", "anthropic_messages", "openai_responses"}
SHELLS = {"sh", "bash", "zsh", "dash", "fish", "ksh", "csh", "tcsh", "cmd", "cmd.exe", "powershell", "pwsh"}
TOP = {"format", "id", "name", "maintainer", "homepage", "verified_against", "install", "protocols", "requires",
       "connect", "launch", "ready", "permissions", "guidance", "resume", "on_budget_exhausted", "limits",
       "conformance"}
CONFORMANCE = {"config_path", "extra_env", "completion_event", "stream_required", "virtual_model"}
VARS = {"gateway.base_url", "gateway.openai_base_url", "seat.key", "seat.id", "seat.name", "seat.home", "seat.cwd", "seat.model"}
TEMPLATE = re.compile(r"\{\{\s*([a-zA-Z_.]+)\s*\}\}")
ID_RX = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
ENV_RX = re.compile(r"^[A-Z_][A-Z0-9_]*$")

def tvars(s):
    return TEMPLATE.findall(s) if isinstance(s, str) else []

def check_argv(path, argv, errs):
    if not isinstance(argv, list) or not argv or not all(isinstance(a, str) and a for a in argv):
        errs.append(f"{path}: must be a non-empty list of non-empty strings (no shell strings)"); return
    base = os.path.basename(argv[0]).lower()
    if base in SHELLS: errs.append(f"{path}: shell wrapper '{argv[0]}' is not allowed")
    if "/" in argv[0] and not argv[0].startswith("/"): errs.append(f"{path}: argv[0] must be a bare command name or an absolute path")
    for a in argv:
        for v in tvars(a):
            if v not in VARS: errs.append(f"{path}: unknown template variable '{v}'")
            if v == "seat.key": errs.append(f"{path}: seat.key must never appear in argv")

def check_env(path, env, errs, allow_key=True):
    if not isinstance(env, dict): errs.append(f"{path}: must be a mapping"); return
    for k, v in env.items():
        if not ENV_RX.match(str(k)): errs.append(f"{path}.{k}: invalid environment variable name")
        if not isinstance(v, str): errs.append(f"{path}.{k}: value must be a string"); continue
        for t in tvars(v):
            if t not in VARS: errs.append(f"{path}.{k}: unknown template variable '{t}'")
            if t == "seat.key" and not allow_key: errs.append(f"{path}.{k}: seat.key not allowed here")

def validate(doc):
    errs = []
    if not isinstance(doc, dict): return ["manifest must be a mapping"]
    for k in doc:
        if k not in TOP: errs.append(f"unknown top-level field '{k}'")
    if doc.get("format") != 1: errs.append("format must be 1")
    if not isinstance(doc.get("id"), str) or not ID_RX.match(doc.get("id", "")): errs.append("id must match ^[a-z0-9][a-z0-9-]{0,39}$")
    for k in ("name", "maintainer"):
        if not isinstance(doc.get(k), str) or not doc.get(k).strip(): errs.append(f"{k} is required")
    va = doc.get("verified_against")
    if not isinstance(va, dict): errs.append("verified_against is required")
    else:
        if va.get("status") not in ("tested", "untested"): errs.append("verified_against.status must be tested or untested")
        if not isinstance(va.get("date"), (str,)) and not hasattr(va.get("date"), "isoformat"): errs.append("verified_against.date is required")
        if va.get("status") == "tested":
            hv = va.get("harness_version")
            if not hv or str(hv).lower() == "unknown": errs.append("status tested requires a concrete harness_version")
            if not va.get("protocols_tested"): errs.append("status tested requires protocols_tested")
    pr = doc.get("protocols")
    if not isinstance(pr, list) or not pr or not set(pr) <= PROTOCOLS: errs.append(f"protocols must be a non-empty subset of {sorted(PROTOCOLS)}")
    inst = doc.get("install")
    if inst is not None:
        if not isinstance(inst, dict): errs.append("install must be a mapping")
        else:
            if "detect" in inst: check_argv("install.detect", inst["detect"], errs)
    rq = doc.get("requires", {})
    if not isinstance(rq, dict): errs.append("requires must be a mapping")
    else:
        for k in rq:
            if k not in ("tools", "streaming", "vision", "min_context_tokens"): errs.append(f"requires.{k}: unknown field")
        if "min_context_tokens" in rq and (not isinstance(rq["min_context_tokens"], int) or rq["min_context_tokens"] <= 0): errs.append("requires.min_context_tokens must be a positive integer")
    cn = doc.get("connect")
    if not isinstance(cn, dict): errs.append("connect is required")
    else:
        for k in cn:
            if k not in ("env", "files", "model"): errs.append(f"connect.{k}: unknown field")
        check_env("connect.env", cn.get("env", {}), errs, allow_key=True)
        for i, f in enumerate(cn.get("files", []) or []):
            p = f.get("path") if isinstance(f, dict) else None
            if not isinstance(p, str) or not p: errs.append(f"connect.files[{i}].path is required"); continue
            if p.startswith("/") or p.startswith("~") or ".." in p.replace("\\", "/").split("/") or re.match(r"^[A-Za-z]:", p):
                errs.append(f"connect.files[{i}].path must be relative to the seat home and contain no '..' (got '{p}')")
            if str(f.get("mode", "0600")) not in ("0600", "0644"): errs.append(f"connect.files[{i}].mode must be 0600 or 0644")
            tpl = f.get("template", "")
            for t in tvars(tpl):
                if t not in VARS: errs.append(f"connect.files[{i}].template: unknown template variable '{t}'")
                if t == "seat.key": errs.append(f"connect.files[{i}].template: seat.key must not be written to files; reference an environment variable instead")
        m = cn.get("model")
        if m is not None:
            if not isinstance(m, dict) or m.get("method") not in ("env", "flag", "config_file", "none"): errs.append("connect.model.method must be env, flag, config_file or none")
    ln = doc.get("launch")
    if not isinstance(ln, dict): errs.append("launch is required")
    else:
        for k in ln:
            if k not in ("argv", "cwd", "env", "prompt_argv"): errs.append(f"launch.{k}: unknown field")
        check_argv("launch.argv", ln.get("argv"), errs)
        if "prompt_argv" in ln:
            pa = ln["prompt_argv"]
            check_argv("launch.prompt_argv",
                       ["x"] + list(pa) if isinstance(pa, list) else pa, errs)
        check_env("launch.env", ln.get("env", {}), errs, allow_key=True)
    rd = doc.get("ready")
    if rd is not None and (not isinstance(rd, dict) or rd.get("kind") not in ("process", "stdout_regex", "none")): errs.append("ready.kind must be process, stdout_regex or none")
    pm = doc.get("permissions")
    if not isinstance(pm, dict) or "default" not in pm or not isinstance(pm.get("modes"), dict) or pm["default"] not in pm["modes"]: errs.append("permissions.default must name an entry in permissions.modes")
    else:
        for name, mode in pm["modes"].items():
            if not isinstance(mode, dict): errs.append(f"permissions.modes.{name} must be a mapping"); continue
            if "argv_append" in mode: check_argv(f"permissions.modes.{name}.argv_append", ["x"] + list(mode["argv_append"]), errs)
        if pm["default"] in ("full", "full_access", "yolo", "danger"): errs.append("permissions.default must be a least-privilege mode, not full access")
    g = doc.get("guidance")
    if g is not None and (not isinstance(g, dict) or g.get("mode", "none") not in ("none", "managed_block")): errs.append("guidance.mode must be none or managed_block")
    if doc.get("limits") is not None and not (isinstance(doc["limits"], list) and all(isinstance(x, str) for x in doc["limits"])): errs.append("limits must be a list of strings")
    cf = doc.get("conformance")
    if cf is not None:
        if not isinstance(cf, dict): errs.append("conformance must be a mapping")
        else:
            for k in cf:
                if k not in CONFORMANCE: errs.append(f"conformance.{k}: unknown field")
            cp = cf.get("config_path")
            if cp is not None:
                if not isinstance(cp, str) or not cp.strip(): errs.append("conformance.config_path must be a non-empty string")
                elif cp.startswith("/") or cp.startswith("~") or ".." in cp.replace("\\", "/").split("/") or re.match(r"^[A-Za-z]:", cp):
                    errs.append("conformance.config_path must be relative to the seat home and contain no '..'")
            check_env("conformance.extra_env", cf.get("extra_env", {}), errs, allow_key=True)
            ce = cf.get("completion_event")
            if ce is not None and (not isinstance(ce, str) or not ce.strip()): errs.append("conformance.completion_event must be a non-empty string")
            if "stream_required" in cf and not isinstance(cf["stream_required"], bool): errs.append("conformance.stream_required must be a boolean")
            vm = cf.get("virtual_model")
            if vm is not None and (not isinstance(vm, str) or not vm.strip()): errs.append("conformance.virtual_model must be a non-empty string")
    return errs

def main():
    if len(sys.argv) < 2: print(__doc__); return 2
    bad = 0
    for p in sys.argv[1:]:
        try: doc = yaml.safe_load(open(p))
        except Exception as e: print(f"INVALID {p}: cannot parse: {e}"); bad += 1; continue
        errs = validate(doc)
        if errs:
            bad += 1; print(f"INVALID {p}")
            for e in errs: print("  - " + e)
        else: print(f"valid   {p}")
    return 1 if bad else 0

if __name__ == "__main__": sys.exit(main())
