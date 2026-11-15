"""Per-server concurrency cap and request-rate spacing."""

from __future__ import annotations

import asyncio
import time
from types import TracebackType


class RateLimiter:
    """Allow at most `concurrency` in-flight calls and `rps` call starts per second."""

    def __init__(self, concurrency: int, rps: int) -> None:
        if concurrency < 1 or rps < 1:
            raise ValueError("concurrency and rps must be positive")
        self._sem = asyncio.Semaphore(concurrency)
        self._interval = 1.0 / rps
        self._lock = asyncio.Lock()
        self._next = 0.0

    async def __aenter__(self) -> RateLimiter:
        await self._sem.acquire()
        try:
            async with self._lock:
                now = time.monotonic()
                wait = self._next - now
                if wait > 0:
                    await asyncio.sleep(wait)
                    now = time.monotonic()
                self._next = now + self._interval
        except BaseException:
            self._sem.release()
            raise
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._sem.release()
