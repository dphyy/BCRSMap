import asyncio
from email.utils import formatdate

import httpx
import pytest
from bcrsmap.models import ProviderError, now_ms
from bcrsmap.network import Network, cached, retry_delay
from bcrsmap.storage import Store


def test_sqlite_limits_are_shared_between_connections(tmp_path):
    a = Store(str(tmp_path / "test.sqlite"))
    b = Store(str(tmp_path / "test.sqlite"))
    now = now_ms()
    assert a.acquire("x", 1000, 1, 2, now, now + 11000)
    assert not b.acquire("x", 1000, 1, 2, now + 1001, now + 12000)
    a.release("x", now + 11000)
    assert b.acquire("x", 1000, 1, 2, now + 1001, now + 12000)
    b.release("x", now + 12000)
    assert not a.acquire("x", 1000, 1, 2, now + 3000, now + 14000)
    a.cooldown("y", now + 10000)
    assert not b.acquire("y", 1000, 1, 2, now, now + 11000)
    a.close()
    b.close()


def test_second_slot_release_does_not_free_the_first():
    store = Store()
    now = now_ms()
    assert store.acquire("x", 500, 2, 10, now, now + 11000)
    assert store.acquire("x", 500, 2, 10, now + 501, now + 12000)
    assert not store.acquire("x", 500, 2, 10, now + 1002, now + 13000)
    store.release("x", now + 12000)
    assert store.acquire("x", 500, 2, 10, now + 1002, now + 13000)
    assert store.state("x")["slot0"] == now + 11000


async def test_concurrent_cache_misses_are_deduplicated():
    store = Store()
    calls = 0

    async def loader():
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.02)
        return {"value": 1}

    values = await asyncio.gather(
        cached(store, "same", 1000, loader), cached(store, "same", 1000, loader)
    )
    assert values == [{"value": 1}, {"value": 1}]
    assert calls == 1


async def test_failed_refresh_is_not_cached_as_available_and_repeated_failure_is_suppressed():
    store = Store()
    store.set("x", {"available": True}, now_ms() - 1)
    calls = 0

    async def loader():
        nonlocal calls
        calls += 1
        raise ProviderError("unavailable", "Cannot refresh")

    for _ in range(2):
        with pytest.raises(ProviderError):
            await cached(store, "x", 1000, loader)
    assert calls == 1
    assert store.get("x") is None


def test_retry_after_seconds_and_dates():
    now = now_ms() // 1000 * 1000
    assert retry_delay("60", now) == 60000
    assert retry_delay(formatdate((now + 60000) / 1000, usegmt=True), now) == 60000
    assert retry_delay("invalid", now) == 30000


async def test_forbidden_does_not_retry():
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        return httpx.Response(403)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        network = Network(Store(), client)
        with pytest.raises(ProviderError, match="access"):
            await network.json("bcrs", "https://example.test")
    assert calls == 1


async def test_429_pauses_all_calls_to_provider():
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        return httpx.Response(429, headers={"retry-after": "60"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        store = Store()
        network = Network(store, client)
        for _ in range(2):
            with pytest.raises(ProviderError):
                await network.json("bcrs", "https://example.test")
        assert calls == 1
        assert store.state("bcrs")["cooldown"] > now_ms() + 59000


async def test_retries_count_against_request_budget():
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        return httpx.Response(503) if calls < 3 else httpx.Response(200, json={"ok": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        store = Store()
        assert await Network(store, client).json("onemap", "https://example.test") == {"ok": True}
        assert store.state("onemap")["count"] == 3


async def test_non_object_json_is_a_provider_error():
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=["unexpected"]))
    ) as client:
        with pytest.raises(ProviderError, match="invalid JSON"):
            await Network(Store(), client).json("bcrs", "https://example.test")


async def test_repeated_429_increases_shared_backoff():
    store = Store()
    store.set("backoff:bcrs", 2, now_ms() + 60000)
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(429))
    ) as client:
        with pytest.raises(ProviderError) as exc:
            await Network(store, client).json("bcrs", "https://example.test")
        assert exc.value.retry_after == 120000


async def test_cache_expires_at_observation_age_not_slow_loader_completion():
    store = Store()
    observed = now_ms() - 90000

    async def loader():
        return {"checked_at": observed}

    await cached(
        store,
        "observations",
        120000,
        loader,
        valid_until=lambda value: value["checked_at"] + 120000,
    )
    assert store.get("observations", observed + 119999)
    assert store.get("observations", observed + 120000) is None
    store.close()
