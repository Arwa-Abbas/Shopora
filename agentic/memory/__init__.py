"""Shopora's memory layer.

Memory is not an agent: it is state every agent can read. Short-term memory is the conversation
itself (recent messages and the products last shown, loaded per turn by the chat service).
Long-term memory is the shopper's saved preferences, loaded into every turn and changed only
through this layer.

- ``extract``: rule-based detection of "I wear size M" / "forget my size" in a message.
- ``store``: the read/write interface over the preferences table (``MemoryTools``).
- ``update``: the workflow step that applies what ``extract`` found (imported directly by the
  graph, not here, so the tool registry can import ``store`` without a cycle).
"""

from agentic.memory import extract
from agentic.memory.extract import Statement
from agentic.memory.store import MemoryToolError, MemoryTools, bind_memory_tools

__all__ = ["MemoryToolError", "MemoryTools", "Statement", "bind_memory_tools", "extract"]
