"""TBR-15 slice 2 — the ACP client surface.

ACP is a *client* protocol: this gateway calls out to a peer. Outbound calls
are the ones that leak, so the rules are about what can be reached.

* **Off by default** (D-15-A). No peers configured means no client.
* **A peer not in the config cannot be reached** (D-15-E). The peer name is
  the only thing a request body may carry; the URL comes from config. A body
  that names an unknown peer is a 404, never a fetch to a caller-supplied
  address. This is the whole point: an outbound client that takes a URL from
  a request body is an SSRF primitive with a protocol name.
* **A non-loopback, non-tailnet peer is refused at startup** (D-15-F). The
  same rule the listener follows, applied to where we dial out.
"""

from __future__ import annotations

import ipaddress
from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field


class AcpPeer(BaseModel):
    """One configured peer. The URL is config, never request input."""

    name: str
    base_url: str
    model_config = ConfigDict(extra="forbid", frozen=True)


class AcpSettings(BaseModel):
    """TBR-15 ACP config. Disabled by default (D-15-A)."""

    enabled: bool = False
    peers: list[AcpPeer] = Field(default_factory=list)
    timeout_seconds: float = Field(default=30.0, gt=0)
    model_config = ConfigDict(extra="forbid", frozen=True)


class UnknownPeerError(LookupError):
    """Raised when a request names a peer that is not configured."""


class InsecurePeerError(ValueError):
    """Raised at startup when a peer is neither loopback nor tailnet."""


def _is_private_host(host: str) -> bool:
    """Loopback, RFC1918, or a Tailscale CGNAT address (100.64.0.0/10)."""
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        # A hostname is not an address we can vouch for at startup.
        return host in {"localhost"}
    if addr.is_loopback or addr.is_private:
        return True
    return addr in ipaddress.ip_network("100.64.0.0/10")


def validate_peers(settings: AcpSettings) -> None:
    """Refuse a peer we would be dialling somewhere public (D-15-F)."""
    for peer in settings.peers:
        parsed = urlparse(peer.base_url)
        if parsed.scheme not in {"http", "https"}:
            raise InsecurePeerError(
                f"ACP peer {peer.name!r} must be http or https, not "
                f"{parsed.scheme or 'empty'!r}."
            )
        host = parsed.hostname or ""
        if not _is_private_host(host):
            raise InsecurePeerError(
                f"Refusing ACP peer {peer.name!r} at {peer.base_url!r}: peers "
                "must be loopback or a private tailnet address. A public peer "
                "is an outbound call this gateway does not make."
            )


class AcpClient:
    """Resolves a peer name to a configured URL. Never takes a URL."""

    def __init__(self, settings: AcpSettings) -> None:
        self.settings = settings
        self._peers = {peer.name: peer for peer in settings.peers}

    @property
    def enabled(self) -> bool:
        return self.settings.enabled

    def resolve(self, name: str) -> AcpPeer:
        """The configured peer, or ``UnknownPeerError``.

        A request body may name a peer; it may never supply an address.
        """
        peer = self._peers.get(name)
        if peer is None:
            raise UnknownPeerError(
                f"No ACP peer named {name!r} is configured. Peers are named in "
                "config; a request cannot introduce one."
            )
        return peer

    def status(self) -> dict[str, Any]:
        """Peer names only. A URL is config, not a reading."""
        return {
            "enabled": self.enabled,
            "peers": sorted(self._peers),
            "timeout_seconds": self.settings.timeout_seconds,
        }


__all__ = [
    "AcpClient",
    "AcpPeer",
    "AcpSettings",
    "InsecurePeerError",
    "UnknownPeerError",
    "validate_peers",
]
