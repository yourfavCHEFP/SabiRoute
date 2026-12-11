"""P-2 slice 2 — the semantic layer: off by default, scoped, labelled, honest.

No test here calls a provider: the embedder is a plain function.
"""

from __future__ import annotations

import time

import pytest

from sabiroute.cache.semantic_cache import (
    SEMANTIC_HIT,
    SIMILARITY_HEADER,
    SemanticCache,
    SemanticCachePolicy,
    cosine_similarity,
    embed_for_lookup,
    scope_digest,
)
from sabiroute.config.models import ResponseCacheSettings, SemanticCacheSettings


def _cache(**overrides: object) -> SemanticCache:
    policy = SemanticCachePolicy(enabled=True, **overrides)  # type: ignore[arg-type]
    return SemanticCache(policy)


def _put(cache: SemanticCache, vector: list[float], *, tenant: str = "t1") -> None:
    cache.put(
        tenant_id=tenant,
        project_id=tenant,
        key_digest=f"key-{vector}",
        vector=vector,
        body={"choices": [{"message": {"content": "stored"}}]},
        deployment="dep",
        request_id="req-1",
    )


# --- policy defaults ------------------------------------------------------


def test_the_semantic_layer_is_off_by_default() -> None:
    assert SemanticCacheSettings().enabled is False
    assert ResponseCacheSettings().semantic.enabled is False


def test_enabling_the_exact_layer_does_not_enable_the_semantic_one() -> None:
    settings = ResponseCacheSettings(enabled=True)

    assert settings.semantic.enabled is False


def test_the_threshold_is_high_by_default() -> None:
    assert SemanticCacheSettings().threshold >= 0.95


def test_a_disabled_cache_never_stores_or_serves() -> None:
    cache = SemanticCache(SemanticCachePolicy(enabled=False))

    _put(cache, [1.0, 0.0])

    assert cache.lookup(tenant_id="t1", project_id="t1", vector=[1.0, 0.0]) is None
    assert cache.status()["entries"] == 0


# --- similarity -----------------------------------------------------------


def test_cosine_similarity_is_one_for_identical_vectors() -> None:
    assert cosine_similarity([1.0, 2.0], [1.0, 2.0]) == pytest.approx(1.0)


def test_cosine_similarity_is_zero_for_orthogonal_vectors() -> None:
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)


@pytest.mark.parametrize(
    ("a", "b"),
    [([0.0, 0.0], [1.0, 1.0]), ([1.0], [1.0, 2.0]), ([], [])],
)
def test_a_degenerate_vector_scores_zero(a: list[float], b: list[float]) -> None:
    assert cosine_similarity(a, b) == 0.0


# --- lookup ---------------------------------------------------------------


def test_a_near_identical_prompt_is_a_semantic_hit_with_its_score() -> None:
    cache = _cache()
    _put(cache, [1.0, 0.0, 0.0])

    hit = cache.lookup(tenant_id="t1", project_id="t1", vector=[0.999, 0.01, 0.0])

    assert hit is not None
    assert hit.similarity >= 0.97
    assert hit.entry.body["choices"][0]["message"]["content"] == "stored"


def test_a_distant_prompt_is_a_miss_and_is_counted() -> None:
    cache = _cache()
    _put(cache, [1.0, 0.0])

    hit = cache.lookup(tenant_id="t1", project_id="t1", vector=[0.0, 1.0])

    assert hit is None
    assert cache.status()["below_threshold"] == 1
    assert cache.status()["misses"] == 1


def test_an_empty_scope_is_a_miss() -> None:
    cache = _cache()

    assert cache.lookup(tenant_id="t1", project_id="t1", vector=[1.0]) is None


def test_no_cross_tenant_hit_is_possible() -> None:
    cache = _cache()
    _put(cache, [1.0, 0.0], tenant="tenant-a")

    hit = cache.lookup(tenant_id="tenant-b", project_id="tenant-b", vector=[1.0, 0.0])

    assert hit is None
    assert cache.status()["hits"] == 0


def test_scope_digest_separates_tenants() -> None:
    assert scope_digest("a", "a") != scope_digest("b", "b")
    assert scope_digest("a", "b") != scope_digest("ab", "")


def test_a_hit_increments_the_entry_hits() -> None:
    cache = _cache()
    _put(cache, [1.0, 0.0])

    cache.lookup(tenant_id="t1", project_id="t1", vector=[1.0, 0.0])

    assert cache.list_entries()[0]["hits"] == 1


def test_an_expired_entry_is_never_served() -> None:
    cache = _cache(ttl_seconds=0.001)
    _put(cache, [1.0, 0.0])

    time.sleep(0.01)

    assert cache.lookup(tenant_id="t1", project_id="t1", vector=[1.0, 0.0]) is None
    assert cache.status()["expirations"] == 1


def test_the_oldest_entry_is_evicted_at_the_cap() -> None:
    cache = _cache(max_entries=2)
    _put(cache, [1.0, 0.0])
    _put(cache, [0.0, 1.0])
    _put(cache, [0.0, 0.0, 1.0])

    assert cache.status()["entries"] == 2
    assert cache.status()["evictions"] == 1


# --- inspection -----------------------------------------------------------


def test_the_admin_surface_never_returns_a_body_or_a_vector() -> None:
    cache = _cache()
    _put(cache, [1.0, 0.0])

    row = cache.list_entries()[0]
    status = cache.status()

    assert set(row) == {"key", "deployment", "hits", "request_id", "age_seconds"}
    assert "vector" not in status
    assert "body" not in status


def test_clear_removes_every_scope() -> None:
    cache = _cache()
    _put(cache, [1.0, 0.0], tenant="a")
    _put(cache, [0.0, 1.0], tenant="b")

    assert cache.clear() == 2
    assert cache.status()["entries"] == 0


# --- embedder -------------------------------------------------------------


def test_embed_for_lookup_returns_the_vector() -> None:
    cache = _cache()

    assert embed_for_lookup(cache, lambda text: [1.0, 2.0], "hi") == (1.0, 2.0)


def test_a_missing_embedder_is_not_a_failure() -> None:
    cache = _cache()

    assert embed_for_lookup(cache, None, "hi") is None
    assert cache.status()["embed_failures"] == 0


def test_a_failing_embedder_is_counted_and_swallowed() -> None:
    cache = _cache()

    def broken(text: str) -> list[float]:
        raise RuntimeError("provider down")

    assert embed_for_lookup(cache, broken, "hi") is None
    assert cache.status()["embed_failures"] == 1


def test_an_empty_embedding_is_a_failure_not_a_match() -> None:
    cache = _cache()

    assert embed_for_lookup(cache, lambda text: [], "hi") is None
    assert cache.status()["embed_failures"] == 1


# --- labels ---------------------------------------------------------------


def test_the_hit_label_and_header_are_stable_strings() -> None:
    assert SEMANTIC_HIT == "semantic"
    assert SIMILARITY_HEADER == "x-sabiroute-cache-similarity"
