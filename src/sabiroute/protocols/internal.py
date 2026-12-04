"""A protocol-neutral internal request.

This module exists because the discovery report found that FS-001's design
assumed something the repository does not have. ``request_transform/canonical.py``
is a byte-canonicaliser over the ``messages`` list — it makes stable bytes for
hashing, and it models no fields at all. The fields that actually distinguish one
protocol from another (the system prompt, tool definitions, ``tool_choice``, the
stream flag, cache markers) live outside the ``messages`` list and therefore had
no home anywhere in the codebase.

So this is that home. One shape that every edge adapter translates *into* and
every downstream stage reads *from*.

Design rules, each of which a test pins:

* **Nothing is dropped silently.** A block type this model cannot represent raises
  at the edge with a protocol-native error. Silently discarding a block is the
  failure mode FS-001 names: "never silently dropped".
* **Cache markers are carried, not interpreted.** ``cache_control`` rides along on
  the block it was attached to. Interpreting it is the provider's job; losing it
  would be ours.
* **Tools are represented at this layer.** The parse layer was complete before
  M2, so M2 added behaviour (the route serves them) without reshaping.
* **Immutable.** Frozen and slotted, like ``EffectiveRequest``, so a stage cannot
  quietly mutate a request another stage is accounting for.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

Role = Literal["system", "user", "assistant", "tool"]
ToolChoiceMode = Literal["auto", "any", "none", "tool"]


@dataclass(frozen=True, slots=True)
class CacheControl:
    """A prompt-cache marker as the client sent it.

    Anthropic sends ``{"type": "ephemeral"}``. We carry ``type`` rather than
    modelling a provider's cache policy, because the marker's meaning belongs to
    the provider — our only obligation is not to lose it.
    """

    type: str = "ephemeral"


@dataclass(frozen=True, slots=True)
class TextBlock:
    text: str
    cache_control: CacheControl | None = None


@dataclass(frozen=True, slots=True)
class ToolUseBlock:
    """An assistant's request to call a tool."""

    id: str
    name: str
    input: Mapping[str, Any]
    cache_control: CacheControl | None = None


@dataclass(frozen=True, slots=True)
class ToolResultBlock:
    """A client's result for a previous ``ToolUseBlock``, linked by id."""

    tool_use_id: str
    text: str
    is_error: bool = False
    cache_control: CacheControl | None = None


ContentBlock = TextBlock | ToolUseBlock | ToolResultBlock


@dataclass(frozen=True, slots=True)
class InternalMessage:
    role: Role
    blocks: tuple[ContentBlock, ...]

    def text(self) -> str:
        """Concatenate this message's text blocks, in order.

        Text-only projection joins with a blank line, which is what every protocol
        this codebase targets does when a client sends multiple text parts.
        """
        return "\n\n".join(block.text for block in self.blocks if isinstance(block, TextBlock))


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    name: str
    input_schema: Mapping[str, Any]
    description: str | None = None


@dataclass(frozen=True, slots=True)
class ToolChoice:
    """How the client wants tools selected.

    ``mode="tool"`` means a specific tool was named, in ``name``.
    """

    mode: ToolChoiceMode = "auto"
    name: str | None = None


@dataclass(frozen=True, slots=True)
class InternalRequest:
    """One logical request, in the shape every protocol adapter produces.

    ``system`` is a first-class field, not a message, because that is the only
    representation that survives both a protocol with a top-level system prompt
    (Anthropic) and one that carries it as a leading message (OpenAI chat).
    """

    model: str
    messages: tuple[InternalMessage, ...]
    system: tuple[TextBlock, ...] = ()
    max_tokens: int | None = None
    temperature: float | None = None
    top_p: float | None = None
    stop: tuple[str, ...] = ()
    stream: bool = False
    tools: tuple[ToolDefinition, ...] = ()
    tool_choice: ToolChoice = ToolChoice()
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def requires_tools(self) -> bool:
        """True when serving this request needs tool support.

        M2 serves tools, so the route no longer refuses on this; the predicate
        stays because it answers a question a caller still has reason to ask
        (does this request depend on tool execution at all?).
        """
        if self.tools:
            return True
        return any(
            isinstance(block, (ToolUseBlock, ToolResultBlock))
            for message in self.messages
            for block in message.blocks
        )
