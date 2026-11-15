"""Per-server concurrency cap and request-rate spacing.

A call that cannot start within a short wait becomes a limit error instead of
queueing behind a talkative client.
"""

from __future__ import annotations

import asyncio
import time
from types import TracebackType


class LimitExceeded(Exception):
    """The local concurrency or request-rate budget could not be entered in time."""


class RateLimiter:
    """Allow at most `concurrency` in-flight calls and `rps` call starts per second."""

    def __init__(self, concurrency: int, rps: int, *, wait_timeout: float = 1.0) -> None:
        if concurrency < 1 or rps < 1:
            raise ValueError("concurrency and rps must be positive")
        if wait_timeout <= 0:
            raise ValueError("wait_timeout must be positive")
        self._sem = asyncio.Semaphore(concurrency)
        self._interval = 1.0 / rps
        self._wait = wait_timeout
        self._lock = asyncio.Lock()
        self._next = 0.0

    async def __aenter__(self) -> RateLimiter:
        try:
            await asyncio.wait_for(self._sem.acquire(), timeout=self._wait)
        except TimeoutError:
            raise LimitExceeded("concurrency limit exceeded") from None
        try:
            async with self._lock:
                now = time.monotonic()
                wait = self._next - now
                if wait > self._wait:
                    raise LimitExceeded("rate limit exceeded")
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
