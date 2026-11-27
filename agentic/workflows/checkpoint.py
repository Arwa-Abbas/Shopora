"""The process-wide checkpointer that lets a cart approval span two HTTP requests.

A paused run lives here between the request that proposed a change and the request that
approves it. It is in-process memory by design for this stage: durable checkpoints would add
a database dependency for a window that is minutes long. The cost is stated plainly. If the
server restarts while a change is waiting, the run is gone, the approval endpoint answers
"nothing is waiting", and the pending change simply expires in the database unapplied. Safe,
but the user has to ask again.
"""

from __future__ import annotations

from functools import lru_cache

from langgraph.checkpoint.memory import MemorySaver


@lru_cache(maxsize=1)
def get_checkpointer() -> MemorySaver:
    return MemorySaver()
