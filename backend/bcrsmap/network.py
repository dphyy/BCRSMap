import asyncio
import random
import uuid
from collections import Counter
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any, Awaitable, Callable

import httpx

from .models import ProviderError, now_ms
from .storage import Store


def retry_delay(value: str | None, now: int) -> int:
    if value:
        try:
            return max(1000, int(float(value) * 1000))
        except (ValueError, OverflowError):
            try:
                return max(1000, int(parsedate_to_datetime(value).timestamp() * 1000) - now)
            except (ValueError, TypeError, OverflowError):
                pass
    return 30000


def provider_limits(provider):
    return (1000, 1, 500) if provider == "bcrs" else (500, 2, 300)


def check_provider_limit(store, provider, now):
    state = store.state(provider)
    if state.get("cooldown", 0) > now:
        raise ProviderError(
            "rate_limited",
            f"{provider.upper()} has requested a pause. Try again later.",
            state["cooldown"] - now,
        )
    day = datetime.fromtimestamp(now / 1000, UTC).date().isoformat()
    if state.get("day") == day and state["count"] >= provider_limits(provider)[2]:
        raise ProviderError(
            "budget",
            f"The planner’s daily {provider.upper()} request budget has been reached. It resets at 08:00 Singapore time.",
        )


class Network:
    def __init__(self, store: Store, client: httpx.AsyncClient):
        self.store = store
        self.client = client
        self.metrics: Counter = Counter()
        self.queued = 0

    async def json(self, provider: str, url: str, deadline: int | None = None, **kwargs):
        deadline = deadline or now_ms() + 20000
        interval, concurrency, budget = provider_limits(provider)
        if self.queued >= 30:
            raise ProviderError("busy", "Too many requests are queued. Please try again shortly.")
        self.queued += 1
        method = kwargs.pop("method", "GET")
        try:
            for attempt in range(3):
                while True:
                    now = now_ms()
                    if now >= deadline:
                        raise ProviderError(
                            "deadline", "The provider took too long. Please try again."
                        )
                    check_provider_limit(self.store, provider, now)
                    lease = now + 11000 + random.random()
                    if self.store.acquire(provider, interval, concurrency, budget, now, lease):
                        break
                    await asyncio.sleep(0.15)
                try:
                    self.metrics[f"{provider}.attempts"] += 1
                    async with asyncio.timeout(min(10, max(0.001, (deadline - now_ms()) / 1000))):
                        response = await self.client.request(method, url, **kwargs)
                    self.metrics[f"{provider}.http_{response.status_code}"] += 1
                    if response.status_code == 429:
                        delay = retry_delay(response.headers.get("retry-after"), now_ms())
                        strikes = self.store.get(f"backoff:{provider}") or 0
                        delay = max(delay, min(300000, 30000 * 2 ** min(strikes, 4)))
                        self.store.set(f"backoff:{provider}", strikes + 1, now_ms() + 3600000)
                        self.store.cooldown(provider, now_ms() + delay)
                        raise ProviderError(
                            "rate_limited",
                            "The provider requested a pause. Availability was not refreshed.",
                            delay,
                        )
                    if response.status_code in (401, 403):
                        raise ProviderError(
                            "unauthorized",
                            f"{provider.upper()} access is unavailable. Check the provider configuration.",
                        )
                    if response.status_code >= 500:
                        if attempt == 2:
                            raise ProviderError(
                                "unavailable", "The provider is temporarily unavailable."
                            )
                    elif not response.is_success:
                        raise ProviderError(
                            "invalid_request",
                            f"The provider could not process this request ({response.status_code}).",
                        )
                    else:
                        if (
                            "json" not in response.headers.get("content-type", "")
                            or len(response.content) > 5_000_000
                        ):
                            raise ProviderError(
                                "invalid_response", "The provider returned an unexpected response."
                            )
                        try:
                            data = response.json()
                            if not isinstance(data, dict):
                                raise ValueError("Expected a JSON object")
                            self.store.set(f"backoff:{provider}", 0, now_ms() + 3600000)
                            return data
                        except ValueError as exc:
                            raise ProviderError(
                                "invalid_response", "The provider returned invalid JSON."
                            ) from exc
                except (httpx.TransportError, TimeoutError) as exc:
                    if attempt == 2:
                        raise ProviderError(
                            "unavailable", "The provider could not be reached. Please try again."
                        ) from exc
                finally:
                    self.store.release(provider, lease)
                await asyncio.sleep(0.5 * 2**attempt + random.uniform(0, 0.25))
        finally:
            self.queued -= 1


async def cached(
    store: Store,
    key: str,
    ttl: int,
    loader: Callable[[], Awaitable],
    deadline: int | None = None,
    valid_until: Callable[[Any], int] | None = None,
):
    deadline = deadline or now_ms() + 20000
    hit = store.get(key)
    if hit is not None:
        return hit
    failure = store.get("failure:" + key)
    if failure:
        raise ProviderError(failure["code"], failure["message"])
    owner = str(uuid.uuid4())
    while now_ms() < deadline:
        if store.claim(key, owner, deadline + 1000, now_ms()):
            try:
                hit = store.get(key)
                if hit is not None:
                    return hit
                failure = store.get("failure:" + key)
                if failure:
                    raise ProviderError(failure["code"], failure["message"])
                value = await loader()
                expires = now_ms() + ttl
                if valid_until is not None:
                    expires = min(expires, valid_until(value))
                store.set(key, value, expires)
                return value
            except ProviderError as exc:
                store.set(
                    "failure:" + key,
                    {"code": exc.code, "message": exc.message},
                    now_ms() + max(30000, exc.retry_after or 0),
                )
                raise
            finally:
                store.unclaim(key, owner)
        await asyncio.sleep(0.15)
        hit = store.get(key)
        if hit is not None:
            return hit
    raise ProviderError("deadline", "A refresh is still in progress. Please try again.")
