"""Edge protocol adapters, per FS-001.

Every adapter translates its protocol into ``InternalRequest`` (``internal.py``) and
produces an OpenAI chat-completions body via ``projection.py``. New routes therefore
re-enter the one existing request path instead of growing a second policy path.

Why this package exists at all is recorded in
``docs/planning/discovery/FS-001-discovery.md`` §A: the repository had no
protocol-neutral internal request, and FS-001's design assumed it did.
"""

from .anthropic_messages import parse_messages_request
from .errors import ProtocolError
from .internal import (
    CacheControl,
    InternalMessage,
    InternalRequest,
    TextBlock,
    ToolChoice,
    ToolDefinition,
    ToolResultBlock,
    ToolUseBlock,
)
from .projection import to_chat_completions_body

__all__ = [
    "CacheControl",
    "InternalMessage",
    "InternalRequest",
    "ProtocolError",
    "TextBlock",
    "ToolChoice",
    "ToolDefinition",
    "ToolResultBlock",
    "ToolUseBlock",
    "parse_messages_request",
    "to_chat_completions_body",
]
