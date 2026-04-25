from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
import random

import httpx

from .config import Config
from .models import FetchResult


@dataclass(slots=True)
class AsyncRateLimiter:
    requests_per_second: float
    _lock: asyncio.Lock = field(init=False)
    _next_allowed: float = field(init=False, default=0.0)

    def __post_init__(self) -> None:
        self._lock = asyncio.Lock()

    async def wait(self) -> None:
        if self.requests_per_second <= 0:
            return
        interval = 1.0 / self.requests_per_second
        async with self._lock:
            now = asyncio.get_running_loop().time()
            delay = max(0.0, self._next_allowed - now)
            if delay:
                await asyncio.sleep(delay)
                now = asyncio.get_running_loop().time()
            jitter = random.uniform(0.0, min(0.25, interval * 0.25))
            self._next_allowed = now + interval + jitter


class RunRepeatClient:
    def __init__(self, config: Config) -> None:
        self.config = config
        self._rate_limiter = AsyncRateLimiter(config.requests_per_second)
        self._client = httpx.AsyncClient(
            follow_redirects=True,
            timeout=config.request_timeout_seconds,
            headers={
                "User-Agent": config.user_agent,
                "Accept-Language": "en-US,en;q=0.9",
            },
        )

    async def __aenter__(self) -> "RunRepeatClient":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def get(self, url: str) -> FetchResult:
        for attempt in range(1, self.config.max_retries + 1):
            try:
                await self._rate_limiter.wait()
                response = await self._client.get(url)
                if response.status_code in {429, 500, 502, 503, 504}:
                    if attempt == self.config.max_retries:
                        response.raise_for_status()
                    await asyncio.sleep((2 ** attempt) + random.uniform(0.0, 0.5))
                    continue
                response.raise_for_status()
                return FetchResult(
                    url=url,
                    final_url=str(response.url),
                    status_code=response.status_code,
                    text=response.text,
                    fetched_at=datetime.now(timezone.utc),
                )
            except Exception:  # noqa: BLE001
                if attempt == self.config.max_retries:
                    raise
                await asyncio.sleep((2 ** attempt) + random.uniform(0.0, 0.5))
        raise RuntimeError(f"Exhausted retries for {url}")

    async def fetch_many(self, urls: list[str]) -> list[FetchResult]:
        semaphore = asyncio.Semaphore(self.config.max_concurrency)

        async def _fetch(url: str) -> FetchResult:
            async with semaphore:
                return await self.get(url)

        return await asyncio.gather(*[_fetch(url) for url in urls])
