"""Memory agent: remembers (or forgets) preferences the shopper states in chat.

"I wear size M" becomes a stored preference; "forget my sizes" removes it. The agent owns
that one capability and one tool pair (`remember_preference`, `forget_preference`). It does
not search, rank or touch the cart, and it writes only whitelisted keys through the same
validation as the Memory page. Anonymous users have no profile, so the agent tells them to
sign in instead of storing anything.
"""

from __future__ import annotations

from typing import Any

from agentic.memory import extract as memory_rules
from agentic.memory.store import MemoryToolError
from agentic.observability.trace import NodeTrace
from agentic.tools.registry import AgentDeps
from agentic.workflows.state import ShoppingState

NODE = "memory_update"
AGENT = "MemoryLayer"


def run(state: ShoppingState, deps: AgentDeps) -> dict[str, Any]:
    """Memory node: stated preferences -> stored preferences."""
    trace = NodeTrace(run_id=state.get("run_id", ""), node=NODE, agent=AGENT)
    user_id = state.get("user_id")
    message = state.get("message", "")
    read_request = memory_rules.extract_read_request(message)

    if read_request:
        if not user_id or deps.memory is None:
            return {
                "memory_outcome": {
                    "status": "sign_in",
                    "read": True,
                    "keys": list(read_request.keys),
                },
                "trace": trace.finish(message="signed-out preference read; sign-in required"),
            }
        try:
            preferences = deps.memory.get(user_id)
        except MemoryToolError:
            preferences = {}
        return {
            "memory_outcome": {
                "status": "read",
                "read": True,
                "keys": list(read_request.keys),
                "preferences": preferences,
            },
            "preferences": preferences,
            "trace": trace.finish(message="read requested stored preferences"),
        }

    statements = memory_rules.extract(message)

    if not user_id or deps.memory is None:
        return {
            "memory_outcome": {"status": "sign_in"},
            "trace": trace.finish(message="no signed-in user; nothing stored"),
        }
    if not statements:
        return {
            "memory_outcome": {"status": "nothing"},
            "trace": trace.finish(message="no preference recognised"),
        }

    saved: list[dict[str, Any]] = []
    forgotten: list[str] = []
    refused: list[str] = []
    for statement in statements:
        tool = "forget_preference" if statement.forget else "remember_preference"
        trace.add("tool_called", data={"tool": tool, "key": statement.key})
        try:
            if statement.forget:
                if deps.memory.forget(user_id, statement.key):
                    forgotten.append(statement.describe())
                continue
            stored = deps.memory.remember(user_id, statement.key, statement.value)
        except MemoryToolError as exc:
            refused.append(str(exc))
            trace.add("tool_failed", status="error", message=str(exc), data={"tool": tool})
            continue
        saved.append({"key": statement.key, "value": stored, "summary": statement.describe()})
        trace.add("tool_succeeded", data={"tool": tool, "key": statement.key})

    status = "saved" if saved else "forgot" if forgotten else "refused" if refused else "nothing"
    preferences = deps.memory.get(user_id) if saved or forgotten else None
    return {
        "memory_outcome": {
            "status": status,
            "saved": saved,
            "forgotten": forgotten,
            "refused": refused,
        },
        "preferences": preferences,
        "trace": trace.finish(message=f"memory {status}: {len(saved)} saved"),
    }
