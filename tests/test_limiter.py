import asyncio
import time

import pytest

from pvepilot.limiter import RateLimiter


@pytest.mark.asyncio
async def test_concurrency_cap() -> None:
    limiter = RateLimiter(concurrency=2, rps=1000)
    current = 0
    peak = 0

    async def work() -> None:
        nonlocal current, peak
        async with limiter:
            current += 1
            peak = max(peak, current)
            await asyncio.sleep(0.05)
            current -= 1

    await asyncio.gather(*(work() for _ in range(6)))
    assert peak <= 2
    assert peak == 2


@pytest.mark.asyncio
async def test_request_spacing() -> None:
    limiter = RateLimiter(concurrency=4, rps=20)
    started = time.monotonic()
    async with limiter:
        pass
    async with limiter:
        pass
    elapsed = time.monotonic() - started
    assert elapsed >= 0.04
