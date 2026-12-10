"""Synthetic corpus loading and deterministic assertions (FS-012 §1, §2.2).

Every refusal in this module happens at load time, before a single provider
call is made. That ordering is the point: a corpus that is not synthetic must
cost nothing to reject.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

#: The only assertion kinds this phase implements. There is deliberately no
#: ``llm_judge``: a model grader is a second unmeasured system (D-2).
ASSERTION_KINDS = frozenset(
    {"exact", "contains", "regex", "json_schema", "tool_call"}
)

#: Field names that only appear in captured traffic. Their presence anywhere in
#: a corpus file is a refusal, not a warning (D-1).
FORBIDDEN_FIELDS = ("captured", "replay", "transcript", "session")

#: Keys that mark a file as a decision-record export rather than a corpus.
DECISION_EXPORT_KEYS = ("routing_decisions", "decision_id", "logical_request_id")

#: ``<repo>/harness/eval/corpora`` -- the only tree a corpus may live in.
CORPORA_ROOT = Path(__file__).resolve().parents[3] / "harness" / "eval" / "corpora"

_CORPUS_SUFFIXES = (".yaml", ".yml", ".json")

#: JSON Schema keywords the built-in validator understands. A schema using
#: anything else is refused rather than silently under-validated.
_SUPPORTED_SCHEMA_KEYWORDS = frozenset(
    {
        "type",
        "required",
        "properties",
        "items",
        "enum",
        "const",
        "additionalProperties",
        "minimum",
        "maximum",
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
    }
)


class CorpusError(ValueError):
    """A corpus that must not be run, with the reason and the offending file."""

    def __init__(self, kind: str, detail: str) -> None:
        super().__init__(f"{kind}: {detail}")
        self.kind = kind
        self.detail = detail


@dataclass(frozen=True, slots=True)
class CorpusCase:
    """One prompt with a known-good answer."""

    case_id: str
    prompt: str
    assertion: dict[str, Any]
    tags: tuple[str, ...] = ()
    max_cost_usd: float | None = None
    source_file: str = ""


@dataclass(frozen=True, slots=True)
class Corpus:
    """A loaded, validated corpus pinned by the digest of its files."""

    name: str
    cases: tuple[CorpusCase, ...]
    sha256: str
    files: tuple[str, ...]


def _digest(files: list[tuple[str, bytes]]) -> str:
    """Digest the corpus as a set of (relative name, bytes) pairs.

    Sorted by name so the digest does not depend on directory iteration order,
    and includes the names so a rename is a change.
    """
    hasher = hashlib.sha256()
    for name, payload in sorted(files):
        hasher.update(name.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(payload)
        hasher.update(b"\0")
    return hasher.hexdigest()


def _walk_keys(value: Any) -> set[str]:
    """Every mapping key anywhere in a parsed document."""
    found: set[str] = set()
    if isinstance(value, dict):
        for key, item in value.items():
            found.add(str(key))
            found |= _walk_keys(item)
    elif isinstance(value, list):
        for item in value:
            found |= _walk_keys(item)
    return found


def _check_schema_keywords(schema: Any, where: str) -> None:
    if not isinstance(schema, dict):
        raise CorpusError("invalid_assertion", f"{where}: schema must be a mapping")
    unsupported = sorted(set(schema) - _SUPPORTED_SCHEMA_KEYWORDS)
    if unsupported:
        raise CorpusError(
            "unsupported_schema_keyword",
            f"{where}: {', '.join(unsupported)}",
        )
    properties = schema.get("properties")
    if isinstance(properties, dict):
        for name, sub in properties.items():
            _check_schema_keywords(sub, f"{where}.{name}")
    items = schema.get("items")
    if isinstance(items, dict):
        _check_schema_keywords(items, f"{where}[]")


def _check_assertion(assertion: Any, where: str) -> dict[str, Any]:
    if not isinstance(assertion, dict):
        raise CorpusError("invalid_assertion", f"{where}: assert must be a mapping")
    kind = assertion.get("kind")
    if kind not in ASSERTION_KINDS:
        raise CorpusError("unknown_assertion_kind", f"{where}: {kind!r}")
    if kind == "exact" and "value" not in assertion:
        raise CorpusError("invalid_assertion", f"{where}: exact needs value")
    if kind == "contains":
        values = assertion.get("values")
        if not isinstance(values, list) or not values:
            raise CorpusError("invalid_assertion", f"{where}: contains needs values")
    if kind == "regex":
        pattern = assertion.get("pattern")
        if not isinstance(pattern, str) or not pattern:
            raise CorpusError("invalid_assertion", f"{where}: regex needs pattern")
        try:
            re.compile(pattern)
        except re.error as exc:
            raise CorpusError(
                "invalid_assertion", f"{where}: bad regex ({exc})"
            ) from exc
    if kind == "json_schema":
        _check_schema_keywords(assertion.get("schema"), where)
    if kind == "tool_call":
        if not isinstance(assertion.get("name"), str) or not assertion["name"]:
            raise CorpusError("invalid_assertion", f"{where}: tool_call needs name")
    return dict(assertion)


def _load_document(path: Path) -> Any:
    raw = path.read_bytes()
    try:
        if path.suffix == ".json":
            return json.loads(raw.decode("utf-8"))
        return yaml.safe_load(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, yaml.YAMLError) as exc:
        raise CorpusError("invalid_corpus_file", f"{path.name}: {exc}") from exc


def _cases_from_document(document: Any, path: Path) -> list[CorpusCase]:
    if not isinstance(document, dict):
        raise CorpusError("invalid_corpus_file", f"{path.name}: not a mapping")

    keys = _walk_keys(document)
    forbidden = sorted(keys & set(FORBIDDEN_FIELDS))
    if forbidden:
        raise CorpusError(
            "non_synthetic_corpus",
            f"{path.name}: field {forbidden[0]!r} is captured-traffic data",
        )
    if keys & set(DECISION_EXPORT_KEYS):
        raise CorpusError(
            "non_synthetic_corpus",
            f"{path.name}: looks like a decision-record export",
        )

    # Provenance must be declared. An undeclared corpus is not a synthetic one.
    if document.get("source") != "synthetic":
        raise CorpusError(
            "non_synthetic_corpus",
            f"{path.name}: source is {document.get('source')!r}, not 'synthetic'",
        )

    raw_cases = document.get("cases")
    if not isinstance(raw_cases, list) or not raw_cases:
        raise CorpusError("invalid_corpus_file", f"{path.name}: no cases")

    cases: list[CorpusCase] = []
    for index, raw in enumerate(raw_cases):
        where = f"{path.name}[{index}]"
        if not isinstance(raw, dict):
            raise CorpusError("invalid_corpus_file", f"{where}: not a mapping")
        case_id = raw.get("id")
        prompt = raw.get("prompt")
        if not isinstance(case_id, str) or not case_id:
            raise CorpusError("invalid_corpus_file", f"{where}: missing id")
        if not isinstance(prompt, str) or not prompt.strip():
            raise CorpusError("invalid_corpus_file", f"{where}: missing prompt")
        tags = raw.get("tags") or []
        if not isinstance(tags, list):
            raise CorpusError("invalid_corpus_file", f"{where}: tags must be a list")
        max_cost = raw.get("max_cost_usd")
        if max_cost is not None and not isinstance(max_cost, (int, float)):
            raise CorpusError(
                "invalid_corpus_file", f"{where}: max_cost_usd must be a number"
            )
        cases.append(
            CorpusCase(
                case_id=case_id,
                prompt=prompt,
                assertion=_check_assertion(raw.get("assert"), where),
                tags=tuple(str(tag) for tag in tags),
                max_cost_usd=float(max_cost) if max_cost is not None else None,
                source_file=path.name,
            )
        )
    return cases


def load_corpus(name: str, root: Path | None = None) -> Corpus:
    """Load and validate ``<root>/<name>``, or raise :class:`CorpusError`.

    ``root`` exists for tests; the CLI never passes it, so the corpora tree is
    the only place a real run can read from.
    """
    base = (root or CORPORA_ROOT).resolve()
    target = (base / name).resolve()
    if target != base and base not in target.parents:
        raise CorpusError(
            "corpus_outside_root", f"{name!r} is outside {base.name}/"
        )
    if not target.is_dir():
        raise CorpusError("corpus_not_found", f"{name!r} is not a directory")

    paths = sorted(
        path
        for path in target.iterdir()
        if path.is_file() and path.suffix in _CORPUS_SUFFIXES
    )
    if not paths:
        raise CorpusError("corpus_empty", f"{name!r} has no corpus files")

    cases: list[CorpusCase] = []
    payloads: list[tuple[str, bytes]] = []
    seen: set[str] = set()
    for path in paths:
        payloads.append((path.name, path.read_bytes()))
        for case in _cases_from_document(_load_document(path), path):
            if case.case_id in seen:
                raise CorpusError(
                    "duplicate_case_id", f"{path.name}: {case.case_id!r}"
                )
            seen.add(case.case_id)
            cases.append(case)

    return Corpus(
        name=name,
        cases=tuple(cases),
        sha256=_digest(payloads),
        files=tuple(path.name for path in paths),
    )


def _validate(value: Any, schema: dict[str, Any], path: str) -> str | None:
    """Return a failure reason, or ``None`` when ``value`` satisfies ``schema``."""
    expected = schema.get("type")
    if expected is not None:
        checks = {
            "object": lambda v: isinstance(v, dict),
            "array": lambda v: isinstance(v, list),
            "string": lambda v: isinstance(v, str),
            "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
            "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
            "boolean": lambda v: isinstance(v, bool),
            "null": lambda v: v is None,
        }
        check = checks.get(expected)
        if check is None:
            return f"{path}: unsupported type {expected!r}"
        if not check(value):
            return f"{path}: expected {expected}"

    if "const" in schema and value != schema["const"]:
        return f"{path}: expected const {schema['const']!r}"
    if "enum" in schema and value not in schema["enum"]:
        return f"{path}: not one of {schema['enum']!r}"

    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            return f"{path}: shorter than {schema['minLength']}"
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            return f"{path}: longer than {schema['maxLength']}"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            return f"{path}: below minimum {schema['minimum']}"
        if "maximum" in schema and value > schema["maximum"]:
            return f"{path}: above maximum {schema['maximum']}"
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            return f"{path}: fewer than {schema['minItems']} items"
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            return f"{path}: more than {schema['maxItems']} items"
        items = schema.get("items")
        if isinstance(items, dict):
            for index, item in enumerate(value):
                reason = _validate(item, items, f"{path}[{index}]")
                if reason is not None:
                    return reason
    if isinstance(value, dict):
        for name in schema.get("required", []):
            if name not in value:
                return f"{path}: missing required {name!r}"
        properties = schema.get("properties") or {}
        for name, sub in properties.items():
            if name in value:
                reason = _validate(value[name], sub, f"{path}.{name}")
                if reason is not None:
                    return reason
        if schema.get("additionalProperties") is False:
            extra = sorted(set(value) - set(properties))
            if extra:
                return f"{path}: unexpected {extra[0]!r}"
    return None


def _find_tool_call(value: Any, name: str) -> dict[str, Any] | None:
    """Depth-first search for a tool call named ``name`` in a parsed response."""
    if isinstance(value, dict):
        if value.get("name") == name and "arguments" in value:
            return value
        function = value.get("function")
        if isinstance(function, dict) and function.get("name") == name:
            return function
        for item in value.values():
            found = _find_tool_call(item, name)
            if found is not None:
                return found
    elif isinstance(value, list):
        for item in value:
            found = _find_tool_call(item, name)
            if found is not None:
                return found
    return None


def _arguments_match(actual: Any, expected: Any) -> bool:
    if isinstance(actual, str):
        try:
            actual = json.loads(actual)
        except json.JSONDecodeError:
            # A leaf string that is not JSON is compared as a string, so
            # ``{"id": "A-1"}`` matches an argument serialised as ``"A-1"``.
            return bool(actual == expected)
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return False
        return all(
            key in actual and _arguments_match(actual[key], want)
            for key, want in expected.items()
        )
    return bool(actual == expected)


def evaluate_assertion(assertion: dict[str, Any], response: str) -> bool:
    """Apply one deterministic assertion to a response.

    A response that cannot be parsed is a failure of the case, not an error of
    the run: the route answered, and the answer did not satisfy the assertion.
    """
    kind = assertion.get("kind")
    if kind == "exact":
        return response.strip() == str(assertion["value"]).strip()
    if kind == "contains":
        return all(str(value) in response for value in assertion["values"])
    if kind == "regex":
        return re.search(str(assertion["pattern"]), response) is not None
    if kind == "json_schema":
        try:
            parsed = json.loads(response)
        except json.JSONDecodeError:
            return False
        return _validate(parsed, assertion["schema"], "$") is None
    if kind == "tool_call":
        try:
            parsed = json.loads(response)
        except json.JSONDecodeError:
            return False
        call = _find_tool_call(parsed, str(assertion["name"]))
        if call is None:
            return False
        expected = assertion.get("arguments")
        if expected is None:
            return True
        return _arguments_match(call.get("arguments"), expected)
    # Unreachable for a loaded corpus; kept so a hand-built assertion cannot
    # silently pass.
    raise CorpusError("unknown_assertion_kind", repr(kind))
