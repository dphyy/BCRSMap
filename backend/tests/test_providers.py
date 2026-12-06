import hashlib

import httpx
import pytest
from bcrsmap.config import Settings
from bcrsmap.demo import PLACES, machines
from bcrsmap.models import ProviderError, now_ms
from bcrsmap.network import Network
from bcrsmap.providers import Machines, parse_machines, parse_route
from bcrsmap.storage import Store


def test_missing_source_timestamp_is_preserved_as_unknown():
    raw = machines()[0].model_dump()
    raw["operating"]["source_updated_at"] = None
    parsed = parse_machines({"machines": [raw]}, now_ms())[0]
    assert parsed.operating.source_updated_at is None
    assert parsed.source == "live"


def test_feed_cannot_replace_missing_source_age_with_a_website_check():
    from bcrsmap.models import fresh

    now = now_ms()
    raw = machines()[0].model_dump()
    raw["capacity"].update(source_updated_at=None, basis="website", website_checked_at=now)
    parsed = parse_machines({"machines": [raw]}, now)[0]
    assert parsed.capacity.basis == "telemetry"
    assert parsed.capacity.website_checked_at is None
    assert not fresh(parsed.capacity, now)


def test_duplicate_ids_rejected():
    raw = machines()[0].model_dump()
    with pytest.raises(ProviderError):
        parse_machines({"machines": [raw, raw]}, now_ms())


def test_transit_initial_wait_is_included_and_modes_filtered():
    departure = now_ms()
    raw = {
        "plan": {
            "itineraries": [
                {
                    "endTime": departure + 600000,
                    "legs": [
                        {
                            "mode": "BUS",
                            "startTime": departure + 300000,
                            "endTime": departure + 600000,
                            "distance": 1000,
                            "from": {"lat": 1.3048, "lon": 103.8318, "name": "A"},
                            "to": {"lat": 1.2839, "lon": 103.8515, "name": "B"},
                            "routeShortName": "167",
                        }
                    ],
                }
            ]
        }
    }
    result = parse_route(raw, PLACES[0], PLACES[1], "bus", departure)
    assert result.arrival - result.departure == 600000
    with pytest.raises(ProviderError):
        parse_route(raw, PLACES[0], PLACES[1], "rail", departure)


def test_malformed_provider_response_is_rejected():
    with pytest.raises(ProviderError):
        parse_route(
            {"plan": {"itineraries": [{"oops": True}]}}, PLACES[0], PLACES[1], "mixed", now_ms()
        )


async def test_partial_feed_keeps_metadata_without_reusing_missing_observations():
    url = "https://feed.example.test/machines"
    key = "live:machines:" + hashlib.sha256(url.encode()).hexdigest()
    store = Store()
    first, second = machines()[:2]
    responses = [
        {"machines": [first.model_dump(), second.model_dump()]},
        {"machines": [first.model_copy(update={"name": "Updated name"}).model_dump()]},
    ]
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=responses.pop(0)))
    ) as client:
        feed = Machines(Settings(feed_url=url), store, Network(store, client))
        assert len(await feed.get()) == 2
        store.set(key, None, 0)  # Expire the snapshot without changing source ages.
        current = await feed.get()
        assert [machine.id for machine in current] == [first.id]
        metadata = store.get(key + ":metadata")
        assert metadata[first.id]["machine"]["name"] == "Updated name"
        assert second.id in metadata
        assert "capacity" not in metadata[second.id]["machine"]
        assert "operating" not in metadata[second.id]["machine"]
    store.close()


async def test_failed_feed_refresh_preserves_metadata_but_not_available_status():
    url = "https://feed.example.test/machines"
    key = "live:machines:" + hashlib.sha256(url.encode()).hexdigest()
    store = Store()
    replies = [
        httpx.Response(200, json={"machines": [machines()[0].model_dump()]}),
        httpx.Response(403),
    ]
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: replies.pop(0))
    ) as client:
        feed = Machines(Settings(feed_url=url), store, Network(store, client))
        await feed.get()
        original = store.get(key + ":metadata")
        store.set(key, None, 0)
        with pytest.raises(ProviderError):
            await feed.get()
        assert store.get(key + ":metadata") == original
        assert store.get(key) is None
    store.close()


async def test_completed_plan_keeps_its_catchable_baseline_even_after_cache_eviction():
    from bcrsmap import demo
    from bcrsmap.providers import OneMap

    provider = OneMap(Settings(), None)
    a, b = PLACES[:2]
    departure = now_ms()
    journey = await demo.route(a, b, "rail", departure, departure + 60000)
    provider.remember_route(a, b, "rail", journey, improved=True)
    cached = await provider.route(a, b, "rail", departure + 1000, departure + 60000)
    assert cached.arrival == journey.arrival
    assert cached.departure == departure + 1000


def test_late_start_for_access_walk_is_allowed_only_if_the_bus_is_catchable():
    a, b = [point.model_dump() for point in PLACES[:2]]
    for point in (a, b):
        point["lon"] = point.pop("lng")
    walk = dict(mode="WALK", startTime=1000, endTime=31000, distance=30, to=b)
    walk["from"] = a
    bus = {**walk, "mode": "BUS", "startTime": 40000, "endTime": 120000}
    raw = {"plan": {"itineraries": [{"endTime": 120000, "legs": [walk, bus]}]}}
    result = parse_route(raw, PLACES[0], PLACES[1], "bus", 10000)
    assert [(leg.departure, leg.arrival) for leg in result.legs] == [
        (10000, 40000),
        (40000, 120000),
    ]
    with pytest.raises(ProviderError, match="No route"):
        parse_route(raw, PLACES[0], PLACES[1], "bus", 10001)


async def test_shared_route_cache_omits_finder_names_from_transit_instructions():
    from unittest.mock import AsyncMock

    from bcrsmap.providers import OneMap
    from bcrsmap.website import machine_from_card

    start = PLACES[0]
    at = now_ms()
    card = dict(
        name="Finder-only entrance", address="Fixture address", checked_at=at, status="In Operation"
    )
    machine = machine_from_card(card, PLACES[1])
    raw_leg = {
        "from": {"lat": start.lat, "lon": start.lng},
        "to": {"lat": machine.lat, "lon": machine.lng},
        "mode": "BUS",
        "startTime": at + 60000,
        "endTime": at + 180000,
        "distance": 1000,
    }
    network = AsyncMock()
    network.json.return_value = {
        "plan": {"itineraries": [{"endTime": raw_leg["endTime"], "legs": [raw_leg]}]}
    }
    provider = OneMap(Settings(token="fixture"), network)
    for _ in range(2):
        result = await provider.route(start, machine, "bus", at, at + 60000)
        assert machine.name in result.legs[-1].instruction
    assert machine.name not in repr(provider._reads)
    assert not any(key[0] == "schedule" for key in provider._reads)
    network.json.assert_awaited_once()
