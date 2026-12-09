"""FS-012 (phase 43) -- synthetic shadow evaluation.

The harness answers one question cheaply: *would a different route have done
better on cases whose answer we already know?* It is a CLI, never a request
path, and it only ever reads synthetic corpora.
"""

from .corpus import (
    ASSERTION_KINDS,
    CORPORA_ROOT,
    Corpus,
    CorpusCase,
    CorpusError,
    evaluate_assertion,
    load_corpus,
)
from .report import render_report, write_run
from .runner import CallResult, run

__all__ = [
    "ASSERTION_KINDS",
    "CORPORA_ROOT",
    "CallResult",
    "Corpus",
    "CorpusCase",
    "CorpusError",
    "evaluate_assertion",
    "load_corpus",
    "render_report",
    "write_run",
    "run",
]
