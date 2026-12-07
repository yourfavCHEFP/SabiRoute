"""TBR-13 — opt-in, redacted, bounded conversation store.

D-02 says memory stores only explicitly accepted facts and short redacted
summaries, never raw prompt text. D-13-A amends that for this slice only:
message text may be stored when the caller opts in per request, after
redaction, bounded, and with retention. Every rule below implements one of
those conditions.

* **Off by default** (D-13-B). Both ``conversations.enabled: true`` and the
  ``x-sabiroute-conversation`` header are required. With either absent nothing
  is written and the gateway output is byte-identical.
* **Redacted before storage** (D-13-C). Every turn passes
  ``security.redaction.redact_secrets``; a turn that still matches a secret
  pattern after redaction is stored as ``[redacted]`` with a flag.
* **Bounded** (D-13-D). 50 turns, 8 KiB per turn, 30-day retention. Exceeding
  a bound truncates oldest-first and records the truncation.
* **Metadata only on the admin surface** (D-13-E). No route returns message
  text.
* **Delete is real** (D-13-F). One transaction, verified by a follow-up 404.
* **No replay.** A stored conversation is never re-sent upstream.

Storage is in memory in this slice. The TBR-06 Postgres adapter is the
documented next step; it needs its own acceptance because it changes the
retention and deletion guarantees.
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ..security.redaction import redact_secrets

#: The header that opts one request into storage. Without it, nothing is kept.
CONVERSATION_HEADER = "x-sabiroute-conversation"

#: A turn that still matches this after redaction is stored as ``[redacted]``.
_RESIDUAL_SECRET = re.compile(
    r"(sr_live_[a-f0-9]{24}|sk-[A-Za-z0-9]{16,}|Bearer\s+\S+"
    r"|(?:api[_-]?key|password|secret)\s*[:=])",
    re.IGNORECASE,
)

REDACTED = "[redacted]"

class ConversationPolicy(BaseModel):
    """TBR-13 config. Disabled by default; enabling it is an explicit change."""

    enabled: bool = False
    max_turns_per_conversation: int = Field(default=50, ge=1, le=1000)
    max_bytes_per_turn: int = Field(default=8192, ge=1, le=1_048_576)
    retention_days: int = Field(default=30, ge=1, le=3650)
    model_config = ConfigDict(extra="forbid", frozen=True)

class ConversationStoreError(RuntimeError):
    """A store misuse (bad id, overflow); never carries message text."""

@dataclass
class Turn:
    """One stored message. ``text`` is already redacted."""

    role: str
    text: str
    redacted: bool
    truncated: bool
    stored_at: float

@dataclass
class Conversation:
    """One conversation's metadata and turns."""

    conversation_id: str
    tenant_id: str
    project_id: str
    title: str
    created_at: float
    updated_at: float
    turns: list[Turn] = field(default_factory=list)
    truncations: int = 0

def redact_turn(text: str) -> tuple[str, bool]:
    """Return ``(stored_text, was_redacted)``.

    D-13-C: the value is passed through the gateway's own redactor first. If a
    secret pattern still matches afterwards, the whole turn becomes
    ``[redacted]`` — a partial mask that leaves a fragment is not a redaction.
    """
    cleaned = redact_secrets(text)
    if _RESIDUAL_SECRET.search(cleaned):
        return REDACTED, True
    return cleaned, cleaned != text

class ConversationStore:
    """Tenant-keyed, bounded, in-memory conversation store."""

    def __init__(self, policy: ConversationPolicy) -> None:
        self.policy = policy
        self._lock = threading.Lock()
        self._conversations: dict[tuple[str, str], Conversation] = {}

    @property
    def enabled(self) -> bool:
        return self.policy.enabled

    def append(
        self,
        *,
        tenant_id: str,
        project_id: str,
        conversation_id: str,
        role: str,
        text: str,
        title: str = "",
    ) -> bool:
        """Store one turn. Returns whether anything was written.

        Nothing is written when the feature is disabled (D-13-B). The caller
        is responsible for the header check; this method is the second gate.
        """
        if not self.enabled:
            return False
        if not conversation_id.strip():
            raise ConversationStoreError("conversation_id must be non-empty")
        stored, was_redacted = redact_turn(text)
        truncated = False
        encoded = stored.encode("utf-8")
        if len(encoded) > self.policy.max_bytes_per_turn:
            stored = encoded[: self.policy.max_bytes_per_turn].decode(
                "utf-8", errors="ignore"
            )
            truncated = True
        now = time.monotonic()
        key = (tenant_id, conversation_id)
        with self._lock:
            conversation = self._conversations.get(key)
            if conversation is None:
                conversation = Conversation(
                    conversation_id=conversation_id,
                    tenant_id=tenant_id,
                    project_id=project_id,
                    title=title[:256],
                    created_at=now,
                    updated_at=now,
                )
                self._conversations[key] = conversation
            conversation.turns.append(
                Turn(
                    role=role,
                    text=stored,
                    redacted=was_redacted,
                    truncated=truncated,
                    stored_at=now,
                )
            )
            conversation.updated_at = now
            overflow = len(conversation.turns) - self.policy.max_turns_per_conversation
            if overflow > 0:
                del conversation.turns[:overflow]
                conversation.truncations += overflow
        return True

    def metadata(self, tenant_id: str, conversation_id: str) -> dict[str, Any] | None:
        """Metadata only — never message text (D-13-E)."""
        with self._lock:
            conversation = self._conversations.get((tenant_id, conversation_id))
            if conversation is None:
                return None
            return self._metadata(conversation)

    def list(self, tenant_id: str) -> list[dict[str, Any]]:
        """Every conversation for one tenant, metadata only."""
        with self._lock:
            return [
                self._metadata(conversation)
                for (owner, _), conversation in sorted(self._conversations.items())
                if owner == tenant_id
            ]

    def delete(self, tenant_id: str, conversation_id: str) -> bool:
        """Hard delete. Returns whether a row existed (D-13-F)."""
        with self._lock:
            return self._conversations.pop((tenant_id, conversation_id), None) is not None

    def sweep(self, now: float | None = None) -> int:
        """Drop conversations older than the retention window. Returns count."""
        cutoff = (now if now is not None else time.monotonic()) - (
            self.policy.retention_days * 86_400
        )
        with self._lock:
            stale = [
                key
                for key, conversation in self._conversations.items()
                if conversation.updated_at < cutoff
            ]
            for key in stale:
                del self._conversations[key]
        return len(stale)

    @staticmethod
    def _metadata(conversation: Conversation) -> dict[str, Any]:
        return {
            "conversation_id": conversation.conversation_id,
            "tenant_id": conversation.tenant_id,
            "project_id": conversation.project_id,
            "title": conversation.title,
            "turns": len(conversation.turns),
            "bytes": sum(len(turn.text.encode("utf-8")) for turn in conversation.turns),
            "truncations": conversation.truncations,
            "created_at": conversation.created_at,
            "updated_at": conversation.updated_at,
        }

__all__ = [
    "CONVERSATION_HEADER",
    "Conversation",
    "ConversationPolicy",
    "ConversationStore",
    "ConversationStoreError",
    "REDACTED",
    "Turn",
    "redact_turn",
]
