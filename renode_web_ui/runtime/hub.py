"""In-process publish/subscribe used to fan out Monitor, log and UART traffic to
every connected browser tab."""

from __future__ import annotations

import asyncio
from collections import deque
from typing import Any


class Hub:
    def __init__(self, backlog: int = 2000):
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._backlog: dict[str, deque[dict[str, Any]]] = {}
        self._backlog_size = backlog

    def publish(self, channel: str, data: Any, **extra: Any) -> None:
        msg = {"channel": channel, "data": data, **extra}
        self._backlog.setdefault(channel, deque(maxlen=self._backlog_size)).append(msg)
        for q in list(self._subscribers):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:  # slow client: drop rather than block the simulation
                pass

    def subscribe(self, replay: bool = True) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=10000)
        if replay:
            for msgs in self._backlog.values():
                for m in msgs:
                    q.put_nowait(m)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(q)

    def clear(self, prefix: str = "") -> None:
        for ch in [c for c in self._backlog if c.startswith(prefix)]:
            del self._backlog[ch]
