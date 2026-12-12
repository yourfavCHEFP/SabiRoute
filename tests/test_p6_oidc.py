"""P-6 slice 2 (phase 54) — OIDC login and the local admin fallback.

Per ``docs/planning/parking-lot/P-6_tenant_rbac_sso.md`` §2 and §4:

* OIDC login works against a test IdP; local fallback works.
* A token is verified, not decoded: signature, ``iss``, ``aud``, ``exp``.
* An unmapped group yields no role, never a default one.
* A provider that is unreachable falls back to the local admin key only.

The test IdP is a locally generated RSA key: no network, no fixture token.
"""

from __future__ import annotations

import base64
import json
import time
from typing import Any

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from sabiroute.security.oidc import (
    OidcError,
    OidcSettings,
    check_claims,
    login,
    role_for_groups,
    split_token,
    token_digest,
    verify_token,
)
from sabiroute.security.permissions import AdminRole

_ISSUER = "https://idp.test"
_AUDIENCE = "sabiroute"
_KID = "test-key-1"


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


@pytest.fixture(scope="module")
def key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="module")
def jwks(key: rsa.RSAPrivateKey) -> dict[str, Any]:
    numbers = key.public_key().public_numbers()
    return {
        "keys": [
            {
                "kid": _KID,
                "kty": "RSA",
                "alg": "RS256",
                "n": _b64url(numbers.n.to_bytes(256, "big")),
                "e": _b64url(numbers.e.to_bytes(3, "big")),
            }
        ]
    }


def _token(
    key: rsa.RSAPrivateKey,
    *,
    claims: dict[str, Any] | None = None,
    header: dict[str, Any] | None = None,
) -> str:
    now = int(time.time())
    body = {
        "iss": _ISSUER,
        "aud": _AUDIENCE,
        "sub": "user-1",
        "exp": now + 300,
        "groups": ["sabiroute-operators"],
    }
    body.update(claims or {})
    head = {"alg": "RS256", "kid": _KID, "typ": "JWT"}
    head.update(header or {})
    signing_input = (
        f"{_b64url(json.dumps(head).encode())}.{_b64url(json.dumps(body).encode())}"
    )
    signature = key.sign(
        signing_input.encode("ascii"), padding.PKCS1v15(), hashes.SHA256()
    )
    return f"{signing_input}.{_b64url(signature)}"


def _settings(**overrides: Any) -> OidcSettings:
    base: dict[str, Any] = {
        "enabled": True,
        "issuer": _ISSUER,
        "audience": _AUDIENCE,
        "group_roles": {
            "sabiroute-viewers": AdminRole.VIEWER,
            "sabiroute-operators": AdminRole.OPERATOR,
            "sabiroute-admins": AdminRole.ADMIN,
        },
    }
    base.update(overrides)
    return OidcSettings(**base)


# --- defaults -------------------------------------------------------------


def test_oidc_is_off_by_default() -> None:
    assert OidcSettings().enabled is False


def test_a_disabled_provider_grants_nothing_without_the_local_key() -> None:
    with pytest.raises(OidcError) as excinfo:
        login(None, OidcSettings(), fetch_jwks=None, local_admin=lambda: False)

    assert excinfo.value.kind == "unauthorized"


def test_a_disabled_provider_still_honours_the_local_admin_key() -> None:
    identity = login(None, OidcSettings(), fetch_jwks=None, local_admin=lambda: True)

    assert identity.role is AdminRole.ADMIN
    assert identity.issuer == "local"


# --- verification ---------------------------------------------------------


def test_a_valid_token_yields_the_mapped_role(
    key: rsa.RSAPrivateKey, jwks: dict[str, Any]
) -> None:
    identity = verify_token(_token(key), _settings(), jwks=jwks)

    assert identity.subject == "user-1"
    assert identity.role is AdminRole.OPERATOR
    assert identity.groups == ("sabiroute-operators",)


def test_the_highest_mapped_group_wins(
    key: rsa.RSAPrivateKey, jwks: dict[str, Any]
) -> None:
    token = _token(key, claims={"groups": ["sabiroute-viewers", "sabiroute-admins"]})

    assert verify_token(token, _settings(), jwks=jwks).role is AdminRole.ADMIN


def test_an_unmapped_group_yields_no_role(
    key: rsa.RSAPrivateKey, jwks: dict[str, Any]
) -> None:
    token = _token(key, claims={"groups": ["some-other-team"]})

    with pytest.raises(OidcError) as excinfo:
        verify_token(token, _settings(), jwks=jwks)

    assert excinfo.value.kind == "no_role"


def test_a_token_with_no_groups_claim_yields_no_role(
    key: rsa.RSAPrivateKey, jwks: dict[str, Any]
) -> None:
    token = _token(key, claims={"groups": []})

    with pytest.raises(OidcError) as excinfo:
        verify_token(token, _settings(), jwks=jwks)

    assert excinfo.value.kind == "no_role"


def test_a_tampered_payload_is_refused(
    key: rsa.RSAPrivateKey, jwks: dict[str, Any]
) -> None:
    token = _token(key)
    header, _, _, signature = split_token(token)
    forged = _b64url(
        json.dumps(
            {
                "iss": _ISSUER,
                "aud": _AUDIENCE,
                "sub": "attacker",
                "exp": int(time.time()) + 300,
                "groups": ["sabiroute-admins"],
            }
        ).encode()
    )
    head = _b64url(json.dumps(header).encode())

    with pytest.raises(OidcError) as excinfo:
        verify_token(f"{head}.{forged}.{signature}", _settings(), jwks=jwks)

    assert excinfo.value.kind == "bad_signature"


def test_alg_none_is_refused(key: rsa.RSAPrivateKey, jwks: dict[str, Any]) -> None:
    token = _token(key, header={"alg": "none"})

    with pytest.raises(OidcError) as excinfo:
        verify_token(token, _settings(), jwks=jwks)

    assert excinfo.value.kind == "unsupported_algorithm"


def test_an_unknown_kid_is_refused(key: rsa.RSAPrivateKey, jwks: dict[str, Any]) -> None:
    token = _token(key, header={"kid": "not-in-jwks"})

    with pytest.raises(OidcError) as excinfo:
        verify_token(token, _settings(), jwks=jwks)

    assert excinfo.value.kind == "unknown_key"


def test_an_empty_jwks_is_refused(key: rsa.RSAPrivateKey) -> None:
    with pytest.raises(OidcError) as excinfo:
        verify_token(_token(key), _settings(), jwks={"keys": []})

    assert excinfo.value.kind == "no_keys"


@pytest.mark.parametrize("token", ["", "a.b", "not-a-token", "a.b.c.d"])
def test_a_malformed_token_is_refused(token: str, jwks: dict[str, Any]) -> None:
    with pytest.raises(OidcError) as excinfo:
        verify_token(token, _settings(), jwks=jwks)

    assert excinfo.value.kind == "malformed_token"


# --- claims ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("claims", "kind"),
    [
        ({"iss": "https://evil.test"}, "bad_issuer"),
        ({"aud": "someone-else"}, "bad_audience"),
        ({"sub": ""}, "missing_subject"),
        ({"exp": None}, "missing_expiry"),
        ({"exp": int(time.time()) - 3600}, "expired"),
        ({"nbf": int(time.time()) + 3600}, "not_yet_valid"),
    ],
)
def test_a_bad_claim_is_refused_with_its_kind(
    claims: dict[str, Any], kind: str
) -> None:
    base = {
        "iss": _ISSUER,
        "aud": _AUDIENCE,
        "sub": "user-1",
        "exp": int(time.time()) + 300,
    }
    base.update(claims)

    with pytest.raises(OidcError) as excinfo:
        check_claims(base, _settings())

    assert excinfo.value.kind == kind


def test_an_audience_list_is_accepted() -> None:
    check_claims(
        {
            "iss": _ISSUER,
            "aud": ["other", _AUDIENCE],
            "sub": "user-1",
            "exp": int(time.time()) + 300,
        },
        _settings(),
    )


def test_leeway_tolerates_a_slightly_expired_token() -> None:
    check_claims(
        {
            "iss": _ISSUER,
            "aud": _AUDIENCE,
            "sub": "user-1",
            "exp": int(time.time()) - 5,
        },
        _settings(leeway_seconds=30),
    )


# --- fallback -------------------------------------------------------------


def test_an_unreachable_provider_falls_back_to_the_local_key(
    key: rsa.RSAPrivateKey,
) -> None:
    def unreachable() -> dict[str, Any]:
        raise OSError("connection refused")

    identity = login(
        _token(key),
        _settings(),
        fetch_jwks=unreachable,
        local_admin=lambda: True,
    )

    assert identity.role is AdminRole.ADMIN
    assert identity.issuer == "local"


def test_an_unreachable_provider_without_the_local_key_is_refused(
    key: rsa.RSAPrivateKey,
) -> None:
    def unreachable() -> dict[str, Any]:
        raise OSError("connection refused")

    with pytest.raises(OidcError) as excinfo:
        login(
            _token(key),
            _settings(),
            fetch_jwks=unreachable,
            local_admin=lambda: False,
        )

    assert excinfo.value.kind == "provider_unavailable:OSError"


def test_a_rejected_token_falls_back_to_the_local_key(
    key: rsa.RSAPrivateKey, jwks: dict[str, Any]
) -> None:
    token = _token(key, claims={"groups": ["unmapped"]})

    identity = login(
        token, _settings(), fetch_jwks=lambda: jwks, local_admin=lambda: True
    )

    assert identity.role is AdminRole.ADMIN


def test_a_rejected_token_without_the_local_key_names_the_provider_refusal(
    key: rsa.RSAPrivateKey, jwks: dict[str, Any]
) -> None:
    token = _token(key, claims={"groups": ["unmapped"]})

    with pytest.raises(OidcError) as excinfo:
        login(token, _settings(), fetch_jwks=lambda: jwks, local_admin=lambda: False)

    assert excinfo.value.kind == "no_role"


def test_a_valid_token_wins_over_the_local_key(
    key: rsa.RSAPrivateKey, jwks: dict[str, Any]
) -> None:
    identity = login(
        _token(key), _settings(), fetch_jwks=lambda: jwks, local_admin=lambda: True
    )

    assert identity.role is AdminRole.OPERATOR
    assert identity.issuer == _ISSUER


# --- no leakage -----------------------------------------------------------


def test_the_identity_never_carries_the_token(
    key: rsa.RSAPrivateKey, jwks: dict[str, Any]
) -> None:
    token = _token(key)

    payload = verify_token(token, _settings(), jwks=jwks).as_dict()

    assert set(payload) == {"subject", "role", "issuer", "groups"}
    assert token not in json.dumps(payload)


def test_the_audit_digest_is_short_and_not_the_token(
    key: rsa.RSAPrivateKey,
) -> None:
    token = _token(key)

    digest = token_digest(token)

    assert len(digest) == 16
    assert digest not in token


def test_role_for_groups_returns_none_for_an_empty_mapping() -> None:
    assert role_for_groups(["anything"], _settings(group_roles={})) is None
