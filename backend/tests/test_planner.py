import pytest
from bcrsmap import demo
from bcrsmap.models import Hours, Journey, Leg, PlanRequest, ProviderError, now_ms
from bcrsmap.planner import plan


def request(**changes):
    return PlanRequest(origin=demo.PLACES[0], destination=demo.PLACES[1], **changes)


async def directory():
    return demo.machines()


async def test_return_stop_dwell_and_onward_departure_are_consistent():
    result = await plan(request(), demo.route, directory)
    assert result.options
    for option in result.options:
        i = next(i for i, leg in enumerate(option.legs) if leg.mode == "RETURN")
        assert option.legs[i].arrival - option.legs[i].departure == 180000
        assert option.legs[i + 1].departure >= option.legs[i].arrival
        assert option.extra_boardings == 0
        assert option.extra_minutes <= 10


@pytest.mark.parametrize(
    "mode,allowed_modes",
    [
        ("rail", {"WALK", "RETURN", "RAIL"}),
        ("bus", {"WALK", "RETURN", "BUS"}),
        ("walk", {"WALK", "RETURN"}),
    ],
)
async def test_transport_modes_are_enforced(mode, allowed_modes):
    result = await plan(request(mode=mode), demo.route, directory)
    for route in [result.baseline, *result.options]:
        assert all(leg.mode in allowed_modes for leg in route.legs)


async def test_returns_off_does_not_fetch_machines():
    async def forbidden():
        raise AssertionError("Directory must not be fetched")

    result = await plan(request(returns=False), demo.route, forbidden)
    assert not result.options
    assert result.baseline.legs


async def test_excluded_machine_is_not_recommended_again():
    first = await plan(request(), demo.route, directory)
    second = await plan(request(excluded=[first.options[0].id]), demo.route, directory)
    assert all(option.id != first.options[0].id for option in second.options)


async def test_feed_outage_returns_baseline_with_explanation():
    async def unavailable():
        raise ProviderError("unavailable", "Feed unavailable")

    result = await plan(request(), demo.route, unavailable)
    assert result.baseline.legs and not result.options
    assert "Feed unavailable" in result.notices
    assert result.availability_error


async def test_live_and_demo_data_cannot_mix():
    async def wrong(*args):
        result = await demo.route(*args)
        result.source = "live"
        return result

    with pytest.raises(ProviderError):
        await plan(request(), wrong, directory)


async def test_tight_budget_produces_honest_no_result():
    result = await plan(request(max_extra=1, dwell=10), demo.route, directory)
    assert not result.options
    assert "Exceeds your extra-time limit" in result.rejected


async def test_unknown_access_hours_are_rejected():
    async def closed():
        machines = demo.machines()
        for m in machines:
            m.hours = "unknown"
        return machines

    result = await plan(request(), demo.route, closed)
    assert not result.options


async def test_walking_barrier_prevents_return_recommendation():
    async def route(a, b, mode, departure, deadline):
        if mode == "walk":
            raise ProviderError("no_route", "No pedestrian access to this return point")
        return await demo.route(a, b, mode, departure, deadline)

    result = await plan(request(), route, directory)
    assert result.baseline.legs and not result.options
    assert "No pedestrian access to this return point" in result.rejected


@pytest.mark.parametrize("opens,closes,accepted", [(1, 60, True), (-60, 4, False)])
async def test_hours_are_checked_at_arrival_through_end_of_return(
    monkeypatch, opens, closes, accepted
):
    now = now_ms() // 60000 * 60000
    monkeypatch.setattr("bcrsmap.planner.now_ms", lambda: now)
    machine = demo.machines(now)[0]
    minute = int((now // 60000 + 480) % 1440)
    machine.hours = Hours(open=(minute + opens) % 1440, close=(minute + closes) % 1440)

    async def machines():
        return [machine]

    async def route(a, b, mode, departure, deadline):
        result = await demo.route(a, b, mode, departure, deadline)
        if mode == "walk":
            result.arrival = departure + 120000
            result.legs[-1].arrival = result.arrival
        return result

    result = await plan(request(departure=now), route, machines)
    assert bool(result.options) is accepted
    if not accepted:
        assert "Access hours do not cover your return" in result.rejected


async def test_old_operating_status_is_not_fixed_by_fresh_capacity():
    async def stale():
        machines = demo.machines()
        for m in machines:
            m.operating.source_updated_at = now_ms() - 180000
        return machines

    result = await plan(request(), demo.route, stale)
    assert not result.options


@pytest.mark.parametrize(
    "detours,travel,accepted",
    [
        ("endpoints", "RAIL", False),
        ("rail", "RAIL", True),
        ("rail", "BUS", False),
        ("any", "BUS", True),
    ],
)
async def test_intermediate_boardings_respect_stopover_preference(detours, travel, accepted):
    machine = demo.machines()[0].model_copy(update={"lat": 1.294, "lng": 103.842})

    async def machines():
        return [machine]

    async def route(a, b, mode, departure, deadline):
        minutes = 10 if a == demo.PLACES[0] and b == demo.PLACES[1] else 5
        arrival = departure + minutes * 60000
        return Journey(
            source="demo",
            departure=departure,
            arrival=arrival,
            legs=[
                Leg(
                    mode=travel,
                    origin=a,
                    destination=b,
                    departure=departure,
                    arrival=arrival,
                    distance=1000,
                    instruction="Fixture trip",
                    path=[(a.lat, a.lng), (b.lat, b.lng)],
                )
            ],
        )

    result = await plan(request(detours=detours, max_extra=30), route, machines)
    assert bool(result.options) is accepted
    if accepted:
        assert result.options[0].extra_boardings == 1
        assert result.options[0].extra_minutes == 3
