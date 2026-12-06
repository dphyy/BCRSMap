import asyncio

import pytest
from bcrsmap.demo import PLACES
from bcrsmap.models import Observation, availability_reason, fresh, now_ms
from bcrsmap.website import machine_from_card, website_hours, website_state


@pytest.mark.parametrize(
    "label,state",
    [
        ("In Operation", "available"),
        (" Filling   Fast ", "filling_fast"),
        ("Bin Full", "full"),
        ("Not In Operation", "unknown"),
        ("", "unknown"),
    ],
)
def test_website_labels_follow_owner_policy(label, state):
    assert website_state(label) == state


@pytest.mark.parametrize(
    "label,eligible", [("In Operation", True), ("Filling Fast", False), ("Bin Full", False)]
)
def test_website_status_is_used_without_inventing_fill_percentage(label, eligible):
    now = now_ms()
    machine = machine_from_card(
        {
            "name": "Fixture return point",
            "address": "Test address 123456",
            "status": label,
            "checked_at": now,
            "hours": "Mon - Sun: 24 Hrs",
            "access": "Previously cached finder instructions",
        },
        PLACES[0],
    )
    assert (availability_reason(machine, now) is None) is eligible
    assert machine.capacity.fill_percent is None
    assert machine.capacity.source_updated_at is None
    assert machine.capacity.website_checked_at == now
    assert machine.location_basis == "address"
    assert "Previously cached" not in machine.access


def test_cached_website_status_cannot_be_rejuvenated_by_fetch_time():
    now = now_ms()
    reading = Observation(
        status="available", basis="website", website_checked_at=now - 121000, fetched_at=now
    )
    assert not fresh(reading, now)
    reading.website_checked_at = now
    assert fresh(reading, now)
    reading.source_updated_at = now - 300000
    assert not fresh(reading, now)


def test_telemetry_still_requires_original_source_timestamp():
    assert not fresh(Observation(status="available", fetched_at=now_ms()), now_ms())


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Mon - Sun: 24 Hrs", "always"),
        ("School holidays only", "unknown"),
        ("Unknown", "unknown"),
        ("Mon - Sun: 25:00 - 26:00", "unknown"),
    ],
)
def test_unsupported_hours_are_not_treated_as_open(text, expected):
    assert website_hours(text) == expected


def test_daily_hours_support_12_and_24_hour_clocks():
    assert website_hours("Mon - Sun: 7:00 am - 11:00 pm") == website_hours(
        "Mon - Sun: 07:00 - 23:00"
    )


async def test_browser_request_slot_is_released_by_response_events():
    from types import SimpleNamespace

    from bcrsmap.storage import Store
    from bcrsmap.website import WebsiteMachines

    class Request:
        resource_type = "fetch"
        url = "https://returnright.sg/example-api"

    class Route:
        request = Request()
        continued = False

        async def continue_(self):
            self.continued = True

        async def abort(self):
            raise AssertionError("Unexpected abort")

    store = Store()
    collector = WebsiteMachines(store, None)
    route = Route()
    await collector._guard(route)
    assert route.continued
    assert store.state("bcrs")["slot0"] > now_ms()
    collector._response(
        SimpleNamespace(request=route.request, status=429, headers={"retry-after": "60"})
    )
    assert store.state("bcrs")["slot0"] == 0
    assert store.state("bcrs")["cooldown"] >= now_ms() + 59000
    assert not collector.pending
    store.close()


async def test_cached_cards_preserve_check_time_and_skip_unusable_machines():
    from unittest.mock import AsyncMock

    from bcrsmap.storage import Store
    from bcrsmap.website import WebsiteMachines

    checked = now_ms() - 30000
    card = {
        "name": "Fixture return point",
        "address": "Test address 123456",
        "status": "In Operation",
        "checked_at": checked,
        "hours": "Mon - Sun: 24 Hrs",
    }
    maps = AsyncMock()
    maps.nearby_postal.return_value = "123456"
    maps.search.return_value = [PLACES[0]]
    store = Store()
    collector = WebsiteMachines(store, maps)
    collector._collect = AsyncMock(
        return_value=[
            card,
            {**card, "name": "Full machine", "status": "Bin Full"},
            {**card, "name": "Almost full", "status": "Filling Fast"},
            {**card, "name": "Unlisted hours", "hours": "", "lat": "1.35", "lng": "103.9"},
            {**card, "name": "Unsupported schedule", "hours": "School holidays only"},
        ]
    )
    first = await collector.get(PLACES[:2])
    second = await collector.get(PLACES[:2])
    for result in (first, second):
        assert {m.name for m in result} == {"Fixture return point", "Unlisted hours"}
        with_pin = next(m for m in result if m.name == "Unlisted hours")
        assert (with_pin.lat, with_pin.lng, with_pin.location_basis) == (1.35, 103.9, "machine")
        assert with_pin.hours == "unlisted"
        assert all(
            m.capacity.website_checked_at == m.capacity.fetched_at == checked for m in result
        )
    collector._collect.assert_awaited_once_with(["123456"])
    assert maps.search.await_count == 2  # OneMap results are not persistently cached.
    store.close()


async def test_failed_collection_is_suppressed_without_reusing_available_status():
    from unittest.mock import AsyncMock

    from bcrsmap.models import ProviderError
    from bcrsmap.storage import Store
    from bcrsmap.website import WebsiteMachines

    maps = AsyncMock()
    maps.nearby_postal.return_value = "123456"
    store = Store()
    collector = WebsiteMachines(store, maps)
    collector._collect = AsyncMock(side_effect=ProviderError("unavailable", "Finder unavailable"))
    for _ in range(2):
        with pytest.raises(ProviderError):
            await collector.get(PLACES[:2])
    collector._collect.assert_awaited_once()
    maps.search.assert_not_awaited()
    store.close()


async def test_unrelated_browser_requests_do_not_consume_provider_slots():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from bcrsmap.storage import Store
    from bcrsmap.website import WebsiteMachines

    store = Store()
    collector = WebsiteMachines(store, None)
    route = SimpleNamespace(
        request=SimpleNamespace(resource_type="fetch", url="https://analytics.example/events"),
        abort=AsyncMock(),
        continue_=AsyncMock(),
    )
    await collector._guard(route)
    route.abort.assert_awaited_once()
    route.continue_.assert_not_awaited()
    assert not store.state("bcrs")
    assert not collector.pending
    store.close()


async def test_nearby_endpoints_share_one_machine_search():
    from unittest.mock import AsyncMock

    from bcrsmap.storage import Store
    from bcrsmap.website import WebsiteMachines

    maps = AsyncMock()
    maps.nearby_postal.return_value = "123456"
    store = Store()
    collector = WebsiteMachines(store, maps)
    collector._collect = AsyncMock(return_value=[])
    nearby = PLACES[0].model_copy(update={"lat": PLACES[0].lat + 0.001})
    assert await collector.get([PLACES[0], nearby]) == []
    assert maps.nearby_postal.await_count == 2
    collector._collect.assert_awaited_once_with(["123456"])
    store.close()


async def test_later_search_failure_preserves_only_completed_current_cards(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock

    from bcrsmap import website
    from bcrsmap.models import ProviderError
    from bcrsmap.storage import Store

    record = {
        "name": "Current machine",
        "address": "Address 123456",
        "status": "In Operation",
        "text": "Current machine In Operation",
    }
    page = AsyncMock()
    context = AsyncMock()
    context.on = Mock()
    context.new_page.return_value = page
    browser = AsyncMock()
    browser.new_context.return_value = context
    runtime = AsyncMock()
    runtime.__aenter__.return_value = SimpleNamespace(
        chromium=SimpleNamespace(launch=AsyncMock(return_value=browser))
    )
    monkeypatch.setattr(website, "async_playwright", lambda: runtime)
    store = Store()
    collector = website.WebsiteMachines(store, None)
    record.update(checked_at=now_ms(), hours="Mon - Sun: 24 Hrs")
    collector._read_area = AsyncMock(
        side_effect=[[record], ProviderError("unavailable", "Second search failed")]
    )
    cards = await collector._collect(["123456", "654321"])
    assert len(cards) == 1
    assert cards[0]["name"] == "Current machine"
    assert cards[0]["checked_at"] == record["checked_at"]
    assert cards[0]["hours"] == "Mon - Sun: 24 Hrs"
    assert page.close.await_count == 2
    browser.close.assert_awaited_once()
    assert store.claim("website-browser", "next", now_ms() + 1000, now_ms())
    store.close()


async def test_nearest_reuses_area_but_respects_a_newer_full_label():
    from unittest.mock import AsyncMock

    from bcrsmap.storage import Store
    from bcrsmap.website import WebsiteMachines, area_key, label_key

    now = now_ms()
    maps = AsyncMock()
    maps.nearby_postal.return_value = "123456"
    maps.search.return_value = [PLACES[0]]
    store = Store()
    lookup = WebsiteMachines(store, maps)
    lookup._collect = AsyncMock()
    card = {
        "name": "Point",
        "address": "Test 123456",
        "status": "In Operation",
        "hours": "24 Hrs",
        "checked_at": now - 30000,
    }
    store.set(area_key("123456"), [card], now + 90000)
    assert len(await lookup.get(PLACES[:1])) == 1
    store.set(label_key(card), {"status": "Bin Full", "checked_at": now}, now + 120000)
    assert await lookup.get(PLACES[:1]) == []
    lookup._collect.assert_not_awaited()
    store.close()


async def test_repeat_partial_search_keeps_the_combined_snapshot():
    from unittest.mock import AsyncMock

    from bcrsmap.storage import Store
    from bcrsmap.website import WebsiteMachines, area_key

    maps = AsyncMock()
    maps.nearby_postal.side_effect = ["123456", "654321"] * 2
    maps.search.return_value = [PLACES[0]]
    store = Store()
    machine = {
        "name": "First area",
        "address": "Address 123456",
        "status": "In Operation",
        "hours": "24 Hrs",
        "checked_at": now_ms(),
    }
    lookup = WebsiteMachines(store, maps)

    async def partial(queries):
        store.set(area_key(queries[0]), [machine], now_ms() + 120000)
        return [machine]

    lookup._collect = AsyncMock(side_effect=partial)
    for _ in range(2):
        result = await lookup.get(PLACES[:2])
        assert result[0].name == "First area"
    lookup._collect.assert_awaited_once_with(["123456", "654321"])
    store.close()


async def test_nearest_bypasses_both_journey_caches_and_fails_closed():
    from unittest.mock import AsyncMock

    from bcrsmap.models import ProviderError
    from bcrsmap.storage import Store
    from bcrsmap.website import WebsiteMachines, area_key

    maps = AsyncMock()
    maps.nearby_postal.return_value = "123456"
    maps.search.return_value = [PLACES[0]]
    store = Store()
    card = {
        "name": "Test machine",
        "address": "Address 123456",
        "hours": "24 Hrs",
        "checked_at": now_ms(),
        "status": "In Operation",
    }
    store.set(area_key("123456"), [card], now_ms() + 120000)
    lookup = WebsiteMachines(store, maps)
    lookup._collect = AsyncMock(
        side_effect=[
            [{**card, "status": "Bin Full"}],
            ProviderError("unavailable", "Finder unavailable"),
        ]
    )
    assert len(await lookup.get(PLACES[:1])) == 1
    assert await lookup.get(PLACES[:1], fresh=True) == []
    with pytest.raises(ProviderError, match="Finder unavailable"):
        await lookup.get(PLACES[:1], fresh=True)
    assert lookup._collect.await_count == 2
    store.close()


async def test_provisional_badges_require_the_matching_bin_check_and_settled_list():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock

    from bcrsmap.storage import Store
    from bcrsmap.website import WebsiteMachines, label_key

    def reply(data, *, ok=True):
        return SimpleNamespace(
            ok=ok,
            status=200 if ok else 503,
            json=AsyncMock(return_value={"status": "ok", "data": data}),
        )

    def card(name, postal):
        return {
            "name": name,
            "address": f"Test road, {postal}",
            "access": "",
            "status": "In Operation",
        }

    initial = [
        card(name, 100000 + i)
        for i, name in enumerate(
            [
                "Full bin",
                "Usable bin",
                "Failed check",
                "Empty reading",
                "Ambiguous",
                "No check",
                "Conflicting badge",
            ]
        )
    ]
    rows = [
        dict(id=i, locationName=c["name"], postalCode=str(100000 + i), rvmOpeningHours="24 Hrs")
        for i, c in enumerate(initial)
    ]
    rows.append({**rows[4], "id": 99})  # Two machines share the same identifying card text.
    readings = {
        0: reply([{"threshold_level": 100}]),
        1: reply([{"threshold_level": "50"}]),
        2: reply([], ok=False),
        3: reply([]),
        4: reply([{"threshold_level": 30}]),
        6: reply([{"threshold_level": 20}, {"threshold_level": "100"}]),
    }

    async def nearby():
        return reply(list(reversed(rows)))

    items = AsyncMock()
    page = AsyncMock()
    page.goto.return_value.ok = True
    pending = AsyncMock()
    pending.__aenter__.return_value = SimpleNamespace(value=nearby())
    page.expect_response = Mock(return_value=pending)
    frame = Mock()
    frame.get_by_role.return_value = AsyncMock()
    frame.locator.return_value = items
    page.frame_locator = Mock(return_value=frame)
    settled = False

    dispatch = None

    async def painted(_selector):
        nonlocal dispatch
        if dispatch is None:
            dispatch = asyncio.create_task(send_checks())
        return [
            {**c, "status": "Bin Full" if settled and i == 0 else c["status"]}
            for i, c in enumerate(initial)
        ]

    items.evaluate_all.side_effect = painted

    async def send_checks():
        await asyncio.sleep(0.01)
        gate = page.route.await_args.args[1]
        for identifier, response in readings.items():
            route = AsyncMock()
            route.request.url = (
                f"https://returnright.sg/px-api/locations/rvms/{identifier}/bin-status"
            )
            route.request.response.return_value = response
            await gate(route)
            if identifier == 4:
                route.abort.assert_awaited_once()
            else:
                route.fallback.assert_awaited_once()

    async def finish(_state, **kwargs):
        nonlocal settled
        # The page can already be idle when initial cards are painted.
        settled = dispatch.done()

    search = frame.get_by_role.return_value
    finder_frame = await (await search.element_handle()).owner_frame()
    finder_frame.wait_for_load_state.side_effect = finish
    page.wait_for_load_state.side_effect = AssertionError(
        "Unrelated parent traffic must not block the finder"
    )

    store = Store()
    try:
        result = await WebsiteMachines(store, None)._read_area(page, "123456")
        assert [r["name"] for r in result] == ["Usable bin"]
        assert [store.get(label_key(c))["status"] for c in initial] == [
            "Bin Full",
            "In Operation",
            "Unknown",
            "Unknown",
            "Unknown",
            "Unknown",
            "Unknown",
        ]
    finally:
        store.close()


async def test_missing_transfer_postal_and_later_timeout_preserve_verified_area():
    from unittest.mock import AsyncMock

    from bcrsmap.models import ProviderError
    from bcrsmap.storage import Store
    from bcrsmap.website import WebsiteMachines, area_key

    maps = AsyncMock()
    maps.nearby_postal.side_effect = ["123456", ProviderError("no_route", "No postal"), "654321"]
    store = Store()
    collector = WebsiteMachines(store, maps)
    card = {
        "name": "Origin machine",
        "address": "Test 123456",
        "status": "In Operation",
        "hours": "24 Hrs",
        "checked_at": now_ms(),
        "lat": 1.3,
        "lng": 103.8,
    }

    async def incomplete(queries):
        assert queries == ["123456", "654321"]
        store.set(area_key(queries[0]), [card], card["checked_at"] + 120000)
        raise TimeoutError()

    collector._collect = incomplete
    try:
        result = await collector.get(PLACES[:3])
        assert [m.name for m in result] == ["Origin machine"]
        assert result[0].capacity.website_checked_at == card["checked_at"]
    finally:
        store.close()


async def test_exhausted_finder_budget_stops_before_browser_launch(monkeypatch):
    from unittest.mock import Mock

    from bcrsmap import website
    from bcrsmap.models import ProviderError
    from bcrsmap.storage import Store

    store = Store()
    now = now_ms()
    assert store.acquire("bcrs", 1000, 1, 500, now, now + 1000)
    store.connection.execute("UPDATE provider_control SET count=500 WHERE key='bcrs'")
    browser = Mock()
    monkeypatch.setattr(website, "async_playwright", browser)
    try:
        with pytest.raises(ProviderError, match="daily BCRS request budget") as exc:
            await website.WebsiteMachines(store, None)._collect(["123456"])
        assert exc.value.code == "budget"
        browser.assert_not_called()
    finally:
        store.close()


def test_rendered_heading_spacing_and_postal_leading_zero_match_one_machine():
    from bcrsmap.website import match_locations

    card = {"name": "Sheng Siong 2 Handy Road, The Cathay", "address": "Fixture 012345"}
    row = {"locationName": "SHENG SIONG 2 HANDY ROAD,  THE CATHAY", "postalCode": 12345, "id": "75"}
    neighbour = {**row, "locationName": "Second machine in the building", "id": 76}
    assert match_locations([card], [row, neighbour]) == {(card["name"], card["address"]): row}
    assert not match_locations([card], [row, {**row, "id": 77}])


async def test_nearby_destination_with_different_postal_survives_origin_lookup_failure():
    from unittest.mock import AsyncMock

    from bcrsmap.models import ProviderError
    from bcrsmap.storage import Store
    from bcrsmap.website import WebsiteMachines, area_key

    origin = PLACES[0]
    destination = origin.model_copy(update={"lng": origin.lng + 0.001})
    maps = AsyncMock()
    maps.nearby_postal.side_effect = [
        ProviderError("deadline", "No origin postal in time"),
        "123456",
    ]
    store = Store()
    lookup = WebsiteMachines(store, maps)
    card = dict(
        name="Destination machine",
        address="123456",
        status="In Operation",
        hours="24 Hrs",
        checked_at=now_ms(),
        lat=destination.lat,
        lng=destination.lng,
    )
    store.set(area_key("123456"), [card], now_ms() + 120000)
    try:
        assert [m.name for m in await lookup.get([origin, destination])] == [card["name"]]
    finally:
        store.close()


async def test_new_endpoint_observation_is_used_after_cached_journey_failure():
    from unittest.mock import AsyncMock

    from bcrsmap.models import ProviderError
    from bcrsmap.storage import Store
    from bcrsmap.website import WebsiteMachines, area_key

    store = Store()
    maps = AsyncMock()
    maps.nearby_postal.side_effect = ["123456", "654321"] * 2
    lookup = WebsiteMachines(store, maps)
    lookup._collect = AsyncMock(side_effect=ProviderError("unavailable", "Finder unavailable"))
    try:
        with pytest.raises(ProviderError):
            await lookup.get(PLACES[:2])
        card = dict(
            name="Freshly verified",
            address="654321",
            status="In Operation",
            hours="24 Hrs",
            checked_at=now_ms(),
            lat=1.3,
            lng=103.8,
        )
        store.set(area_key("654321"), [card], now_ms() + 120000)
        assert [m.name for m in await lookup.get(PLACES[:2])] == [card["name"]]
        assert lookup._collect.await_count == 1
    finally:
        store.close()


@pytest.mark.parametrize(
    "day,hour,minute,allowed",
    [(5, 22, 30, True), (5, 22, 59, False), (7, 22, 30, False), (7, 21, 58, True)],
)
def test_marina_machine_weekly_hours_cover_the_entire_stop(day, hour, minute, allowed):
    from datetime import datetime, timedelta, timezone

    from bcrsmap.models import open_throughout

    card = dict(
        name="Marina machine",
        address="Test",
        status="In Operation",
        checked_at=now_ms(),
        hours="Mon - Thu: 10:00 AM - 10:00 PM, Fri - Sun & PH: 10:00 AM - 11:00 PM",
    )
    machine = machine_from_card(card, PLACES[0])
    arrival = datetime(2026, 12, day, hour, minute, tzinfo=timezone(timedelta(hours=8)))
    assert open_throughout(machine, int(arrival.timestamp() * 1000), 2) is allowed


def test_weekly_hours_require_unambiguous_days_and_times():
    assert website_hours("Mon - Fri: 09:00 - 17:00, Fri - Sun: 10:00 - 12:00") == "unknown"
    assert website_hours("Mon - Fri: 09:00 - 17:00, holidays by appointment") == "unknown"


def test_weekday_only_schedule_has_no_weekend_access():
    from datetime import datetime, timedelta, timezone

    from bcrsmap.models import open_throughout

    card = dict(
        name="Weekday machine",
        address="Test",
        status="In Operation",
        checked_at=now_ms(),
        hours="Mon - Fri: 24 Hrs",
    )
    machine = machine_from_card(card, PLACES[0])
    friday = datetime(2026, 12, 4, 12, tzinfo=timezone(timedelta(hours=8)))
    assert open_throughout(machine, int(friday.timestamp() * 1000), 2)
    assert not open_throughout(machine, int((friday + timedelta(days=1)).timestamp() * 1000), 2)
