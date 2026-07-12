"""Rate limiting + exponenciální backoff — zvlášť pro každé API.

Každý trh dostane vlastní `RateLimiter` (token-bucket) a `retry_async` obalí
volání opakováním s exponenciálním nárůstem prodlevy a jitterem. Chrání to
před bany za překročení limitů a před přechodnými 429/5xx.
"""
from __future__ import annotations

import asyncio
import random
from typing import Awaitable, Callable, TypeVar

T = TypeVar("T")


class RateLimiter:
    """Jednoduchý asyncio token-bucket: max `rate` požadavků za `per` sekund."""

    def __init__(self, rate: int, per: float = 1.0):
        self.rate = max(1, rate)
        self.per = per
        self._tokens = float(self.rate)
        self._updated = asyncio.get_event_loop().time()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = asyncio.get_event_loop().time()
            elapsed = now - self._updated
            self._tokens = min(self.rate, self._tokens + elapsed * (self.rate / self.per))
            self._updated = now
            if self._tokens < 1:
                wait = (1 - self._tokens) * (self.per / self.rate)
                await asyncio.sleep(wait)
                self._tokens = 0
            else:
                self._tokens -= 1


async def retry_async(
    fn: Callable[[], Awaitable[T]],
    *,
    retries: int = 4,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
    retry_on: tuple[type[Exception], ...] = (Exception,),
) -> T:
    """Zavolá `fn` s exponenciálním backoffem (1s, 2s, 4s, … + jitter)."""
    attempt = 0
    while True:
        try:
            return await fn()
        except retry_on as exc:  # noqa: BLE001 — záměrně široké, řídí retry_on
            attempt += 1
            if attempt > retries:
                raise
            delay = min(max_delay, base_delay * (2 ** (attempt - 1)))
            delay += random.uniform(0, delay * 0.25)  # jitter proti thundering herd
            await asyncio.sleep(delay)
