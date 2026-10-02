from __future__ import annotations

import asyncio
from collections import defaultdict

CLOSE_SENTINEL = None
"""Put into every subscriber queue at shutdown. A socket loop that reads it
ends; without it the loop blocks on `queue.get()` forever, which is what
wedged uvicorn's reloader and would make `docker stop` wait out its grace
period (BUG-007)."""


def user_topic(user_id: str) -> str:
    """The topic of one user's app-level events (Phase 9, R14):
    `project.status` for that user's projects. It can never be a project
    id: `validate_segment` refuses `:` in a name."""
    return f"user:{user_id}"


class EventHub:
    """Fan-out of events to every client that watches a topic: a project id
    (canvas, file, run, Assistant, history and environment events) or a
    user topic (`user_topic`)."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue]] = defaultdict(set)
        self._seq: dict[str, int] = defaultdict(int)
        self.closed = False

    def subscribe(self, topic: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue()
        if self.closed:
            # A socket that arrives during shutdown is told to go away at
            # once, through the same path an open one takes.
            queue.put_nowait(CLOSE_SENTINEL)
            return queue
        self._subscribers[topic].add(queue)
        return queue

    def unsubscribe(self, topic: str, queue: asyncio.Queue) -> None:
        self._subscribers[topic].discard(queue)

    async def broadcast(self, topic: str, event_type: str, payload: dict, author: dict) -> None:
        if self.closed:
            return
        self._seq[topic] += 1
        event = {
            "type": event_type,
            "seq": self._seq[topic],
            "payload": payload,
            "author": author,
        }
        for queue in list(self._subscribers[topic]):
            queue.put_nowait(event)

    def close(self) -> None:
        """Wake every subscriber with the sentinel and refuse new ones.
        Synchronous and non-blocking (`put_nowait`), so a lifespan's
        `finally` can call it without suspending."""
        self.closed = True
        for queues in self._subscribers.values():
            for queue in list(queues):
                queue.put_nowait(CLOSE_SENTINEL)
        self._subscribers.clear()
