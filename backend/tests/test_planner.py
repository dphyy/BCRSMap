import pytest
from bcrsmap import demo
from bcrsmap.models import Hours, Journey, Leg, PlanRequest, ProviderError, now_ms
from bcrsmap.planner import plan


def request(**changes):
    return PlanRequest(source="demo", origin=demo.PLACES[0], destination=demo.PLACES[1], **changes)


async def directory():
    return demo.machines()


@pytest.mark.parametrize("dwell,minutes", [(None, 2), (2, 2), (3, 3), (5, 5), (10, 10)])
async def test_return_stop_dwell_and_onward_departure_are_consistent(dwell, minutes):
    result = await plan(request(dwell=dwell), demo.route, directory)
    assert result.options
    for option in result.options:
        i = next(i for i, leg in enumerate(option.legs) if leg.mode == "RETURN")
        assert option.legs[i].arrival - option.legs[i].departure == minutes * 60000
        assert option.legs[i + 1].departure >= option.legs[i].arrival
        assert option.extra_boardings == 0
        assert option.extra_minutes >= 0


async def test_flexible_default_ranks_earliest_arrival_before_an_earlier_return_stop():
    req = request(mode="walk")
    assert req.dwell is None and req.detours == "transfers"
    early, late = demo.machines()[::2][:2]

    async def machines():
        return [early, late]

    async def walk(origin, destination, mode, departure, deadline):
        journey = await demo.route(origin, destination, mode, departure, deadline)
        minutes = {
            (req.origin.name, early.name): 1,
            (early.name, req.destination.name): 20,
            (req.origin.name, late.name): 19,
            (late.name, req.destination.name): 1,
        }.get((origin.name, destination.name), 20)
        journey.arrival = journey.legs[0].arrival = departure + minutes * 60000
        return journey

    flexible = await plan(req, walk, machines)
    fixed = await plan(req.model_copy(update={"dwell": 2}), walk, machines)
    assert [o.id for o in flexible.options] == [late.id, early.id]
    assert flexible.options[0].arrival < flexible.options[1].arrival
    assert fixed.options[0].id == early.id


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

    result = await plan(request(departure=now, dwell=3), route, machines)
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
        assert result.options[0].extra_minutes == 2


def test_same_boarding_point_offers_bishan_connection_only_when_catchable():
    from bcrsmap.comparison import depart_again, fastest_connection

    origin, boarding_stop, bishan, marina, kent = demo.PLACES[:5]

    def leg(mode, a, b, start, end):
        return Leg(
            mode=mode,
            origin=a,
            destination=b,
            departure=start,
            arrival=end,
            distance=100,
            instruction=b.name,
            path=[],
        )

    access = leg("WALK", origin, boarding_stop, 0, 10)
    slow = Journey(
        source="live",
        departure=0,
        arrival=74,
        legs=[
            access,
            leg("RAIL", boarding_stop, marina, 12, 52),
            leg("RAIL", marina, kent, 55, 74),
        ],
    )
    fast = Journey(
        source="live",
        departure=0,
        arrival=68,
        legs=[leg("RAIL", boarding_stop, bishan, 11, 32), leg("RAIL", bishan, kent, 36, 68)],
    )
    best = fastest_connection(slow, [fast])
    assert best.arrival == 68 and best.legs[1].destination == bishan
    assert depart_again(best, 1).arrival == 68
    assert depart_again(best, 2) is None
    late = slow.model_copy(
        update={"legs": [access.model_copy(update={"arrival": 12}), *slow.legs[1:]]}
    )
    assert fastest_connection(late, [fast]).arrival == 74


async def test_nearest_uses_walking_distance_and_skips_full_machines():
    a, b, full = demo.machines()[:3]
    for m in (a, b, full):
        m.operating.status = m.capacity.status = "available"
        m.capacity.fill_percent = 5
        m.hours = "always"
    full.capacity.status = "full"

    async def machines():
        return [a, b, full]

    async def walk(origin, dest, mode, departure, deadline):
        assert mode == "walk" and dest.id != full.id
        result = await demo.route(origin, dest, mode, departure, deadline)
        result.legs[0].distance = 800 if dest.id == a.id else 400
        return result

    result = await plan(request(nearest=True), walk, machines)
    assert [o.machine.id for o in result.options] == [b.id, a.id]


@pytest.mark.parametrize(
    "incoming,outgoing", [("BUS", "RAIL"), ("RAIL", "BUS"), ("RAIL", "RAIL"), ("BUS", "BUS")]
)
async def test_machine_at_existing_transfer_keeps_the_catchable_connection(incoming, outgoing):
    a, b, change = demo.PLACES[:3]
    machine = demo.machines()[0].model_copy(
        update={"lat": change.lat, "lng": change.lng, "hours": "always"}
    )
    now = now_ms()

    def leg(mode, start, end, t1, t2):
        return Leg(
            mode=mode,
            origin=start,
            destination=end,
            departure=t1,
            arrival=t2,
            distance=150,
            instruction=end.name,
            path=[(start.lat, start.lng), (end.lat, end.lng)],
        )

    async def router(start, end, mode, departure, deadline):
        if mode == "walk":
            legs = [leg("WALK", start, end, departure, departure + 60000)]
        else:
            legs = [
                leg(incoming, a, change, now, now + 600000),
                leg(outgoing, change, b, now + 1200000, now + 1800000),
            ]
        return Journey(legs=legs, departure=departure, arrival=legs[-1].arrival, source="demo")

    async def nearby(points):
        assert change in points
        return [machine]

    result = await plan(
        request(detours="transfers", departure=now), router, directory, nearby=nearby
    )
    assert result.options[0].extra_boardings == 0
    assert [leg.mode for leg in result.options[0].legs] == [
        incoming,
        "WALK",
        "RETURN",
        "WALK",
        outgoing,
    ]
    assert result.options[0].arrival == result.baseline.arrival


async def test_walk_to_first_station_has_priority_over_closer_destination_machines():
    a, b = demo.PLACES[:2]
    station = a.model_copy(update={"name": "First station", "lng": a.lng + 0.01})
    sample = demo.machines()[0]
    early = sample.model_copy(update={"id": "walkway", "lat": a.lat, "lng": a.lng + 0.005})
    late = [
        sample.model_copy(update={"id": str(i), "lat": b.lat, "lng": b.lng + i * 0.0001})
        for i in range(4)
    ]
    now = now_ms()

    async def nearby(points):
        assert points[:2] == [a, b] and station in points
        return [*late, early]

    async def router(start, end, mode, departure, deadline):
        def leg(kind, origin, dest, t1, t2):
            return Leg(
                mode=kind,
                origin=origin,
                destination=dest,
                departure=departure + t1 * 60000,
                arrival=departure + t2 * 60000,
                instruction=dest.name,
                distance=300,
                path=[(origin.lat, origin.lng), (dest.lat, dest.lng)],
            )

        legs = (
            [leg("WALK", start, end, 0, 2)]
            if mode == "walk"
            else [leg("WALK", start, station, 0, 10), leg("RAIL", station, end, 15, 45)]
        )
        return Journey(legs=legs, departure=departure, arrival=legs[-1].arrival, source="demo")

    result = await plan(request(departure=now), router, directory, nearby=nearby)
    best, *other = result.options
    assert other
    assert best.id == early.id
    assert best.arrival == result.baseline.arrival
    assert [leg.mode for leg in best.legs] == ["WALK", "RETURN", "WALK", "RAIL"]


async def test_nearest_drops_machine_reported_full_while_routing():
    available = demo.machines()[0]
    latest = {available.id: True}

    async def machines():
        return [available]

    async def walk(*args):
        latest[available.id] = False
        return await demo.route(*args)

    with pytest.raises(ProviderError, match="No nearby available machine"):
        await plan(request(nearest=True), walk, machines, label_allows=lambda m: latest[m.id])


async def test_nearest_compares_the_entire_finder_list_and_distinguishes_unlisted_hours():
    from bcrsmap.models import Point, eligibility
    from bcrsmap.website import machine_from_card

    origin = demo.PLACES[0]
    now = now_ms()

    def machine(i, name, hours, label="In Operation"):
        pin = Point(name=name, lat=origin.lat, lng=origin.lng + 0.0004 * i)
        return machine_from_card(
            dict(
                name=name, address="Shared block 123456", status=label, hours=hours, checked_at=now
            ),
            pin,
            address_estimate=False,
        )

    missing = machine(0, "Shared block", "")
    same_block_full = machine(0, "Supermarket", "", "Bin Full")
    near = [machine(i, f"Walkway {i}", "24 Hrs") for i in range(1, 5)]
    shortcut = machine(5, "Across the bridge", "24 Hrs")
    closed = machine(1, "Closed shop", "00:00 - 00:00")
    unsupported = machine(1, "Limited access", "Weekends only")
    candidates = [*near, closed, shortcut, same_block_full, missing, unsupported]
    lengths = {m.id: 700 for m in near}
    lengths.update({missing.id: 12, shortcut.id: 320, closed.id: 80})
    assert eligibility(missing, now, now, 3) is None

    async def directory():
        return candidates

    async def walk(start, end, mode, departure, deadline):
        assert end.id in lengths
        result = await demo.route(start, end, mode, departure, deadline)
        result.source = "live"
        result.legs[0].distance = lengths[end.id]
        return result

    result = await plan(
        PlanRequest(origin=origin, destination=origin, nearest=True), walk, directory
    )
    assert [o.id for o in result.options[:2]] == [missing.id, shortcut.id]
    assert {m.id for m in result.machines}.isdisjoint(
        [same_block_full.id, closed.id, unsupported.id]
    )


async def test_next_minute_transit_search_keeps_original_start_and_mode():
    from unittest.mock import AsyncMock

    start = now_ms()
    later_start = (start // 60000 + 1) * 60000
    req = request(returns=False, mode="rail", departure=start).model_copy(update={"source": "live"})
    later = await demo.route(req.origin, req.destination, "rail", later_start, later_start + 60000)
    router = AsyncMock(
        side_effect=[
            ProviderError("no_route", "No catchable ride"),
            later.model_copy(update={"source": "live"}),
        ]
    )
    result = await plan(req, router, directory)
    assert router.await_args_list[1].args[2:4] == ("rail", later_start)
    assert result.baseline.departure == start
    assert result.baseline.arrival == later.arrival
    assert all(leg.departure >= later_start for leg in result.baseline.legs)


@pytest.mark.parametrize("at_origin", [True, False])
async def test_machine_without_direct_transit_uses_walk_at_endpoint(at_origin):
    origin, destination = demo.PLACES[:2]
    endpoint = origin if at_origin else destination
    machine = demo.machines()[0].model_copy(
        update={"lat": endpoint.lat, "lng": endpoint.lng + 0.003, "source": "live"}
    )
    queried = []
    baseline_departures = []

    async def machines():
        return [machine]

    async def route(a, b, mode, departure, deadline):
        queried.append((a.name, b.name, mode))
        if mode != "walk" and (a == machine or b == machine):
            raise ProviderError("no_route", "No transit itinerary for the machine pin")
        if a == origin and b == destination and mode != "walk":
            baseline_departures.append(departure)
            if at_origin and len(baseline_departures) == 2:
                raise ProviderError("no_route", "No departure at this instant")
        route = await demo.route(a, b, mode, departure, deadline)
        return route.model_copy(update={"source": "live"})

    req = PlanRequest(origin=origin, destination=destination, detours="endpoints")
    result = await plan(req, route, machines)
    if at_origin:
        assert len(baseline_departures) == 3
        assert baseline_departures[-1] == (baseline_departures[-2] // 60000 + 1) * 60000
    assert any(mode != "walk" and machine.name in (a, b) for a, b, mode in queried)
    (best,) = result.options
    assert best.machine == machine
    assert best.extra_boardings == 0
    stop = next(i for i, leg in enumerate(best.legs) if leg.mode == "RETURN")
    assert best.legs[stop - 1].destination.name == machine.name
    assert best.legs[stop + 1].origin.name == machine.name
    assert best.legs[-1].destination.name == destination.name
    assert all(a.arrival <= b.departure for a, b in zip(best.legs, best.legs[1:]))


async def test_short_trip_can_walk_when_neither_transit_departure_has_a_route():
    origin = demo.PLACES[0]
    destination = origin.model_copy(update={"lng": origin.lng + 0.002})
    machine = demo.machines()[0].model_copy(update={"source": "live"})

    async def machines():
        return [machine]

    async def router(a, b, mode, departure, deadline):
        if mode != "walk":
            raise ProviderError("no_route", "No transit itinerary")
        route = await demo.route(a, b, mode, departure, deadline)
        return route.model_copy(update={"source": "live"})

    req = PlanRequest(origin=origin, destination=destination, mode="rail")
    result = await plan(req, router, machines)
    assert result.options and all(leg.mode in ("WALK", "RETURN") for leg in result.options[0].legs)


async def test_closest_endpoint_machine_outside_shortlist_radius_can_still_be_reached():
    origin, destination = demo.PLACES[:2]
    # An isolated destination has one available machine about 1.8 km beyond it.
    machine = demo.machines()[0].model_copy(
        update={"lat": destination.lat - 0.016, "lng": destination.lng}
    )

    async def directory():
        return [machine]

    result = await plan(request(detours="endpoints"), demo.route, directory)
    (best,) = result.options
    assert best.id == machine.id and best.extra_boardings == 0
    assert best.legs[-1].mode == "WALK" and best.legs[-1].destination == destination
    limited = await plan(request(detours="endpoints", max_extra=1), demo.route, directory)
    assert not limited.options


async def test_tenth_endpoint_machine_is_tried_when_first_nine_are_closed_on_arrival():
    from bcrsmap.models import Hours

    early = demo.machines()[0]
    # The first nine are reported operating but their published access hours cannot cover a return.
    candidates = [
        early.model_copy(
            update={
                "id": str(i),
                "lng": early.lng + i * 0.00001,
                "hours": Hours(open=0, close=0) if i < 9 else "always",
            }
        )
        for i in range(10)
    ]

    async def machines():
        return candidates

    result = await plan(request(detours="endpoints", mode="walk"), demo.route, machines)
    assert [option.id for option in result.options] == ["9"]


async def test_better_ordinary_train_keeps_the_destination_return_in_the_same_search():
    origin, destination, interchange = demo.PLACES[:3]
    early, late = demo.machines()[::2][:2]

    async def machines():
        return [early, late]

    async def router(start, end, mode, departure, deadline):
        def leg(a, b, kind, begin, finish):
            return Leg(
                mode=kind,
                origin=a,
                destination=b,
                departure=departure + begin * 60000,
                arrival=departure + finish * 60000,
                distance=200,
                instruction=b.name,
                path=[(a.lat, a.lng), (b.lat, b.lng)],
            )

        if mode == "walk":
            legs = [leg(start, end, "WALK", 0, 1)]
        elif start == early:
            legs = [leg(start, end, "RAIL", 2, 10)]
        else:
            legs = [leg(start, interchange, "RAIL", 1, 10), leg(interchange, end, "RAIL", 11, 21)]
        return Journey(legs=legs, departure=departure, arrival=legs[-1].arrival, source="demo")

    result = await plan(request(detours="endpoints"), router, machines)
    assert sum(leg.mode == "RAIL" for leg in result.baseline.legs) == 1
    assert {o.id for o in result.options} == {early.id, late.id}
    repaired = next(o for o in result.options if o.id == late.id)
    assert repaired.extra_boardings == 0
    assert [leg.mode for leg in repaired.legs][-3:] == ["WALK", "RETURN", "WALK"]


async def test_later_destination_can_beat_six_completed_return_options():
    from bcrsmap.models import Point
    from bcrsmap.website import machine_from_card

    origin = Point(name="Start", lat=1.30, lng=103.81)
    destination = Point(name="Finish", lat=1.30, lng=103.83)
    sites = [("Early", origin.lng + 0.0001)]
    sites.extend((f"End {i}", destination.lng - 0.0002 * i) for i in range(1, 7))
    machines = [
        machine_from_card(
            dict(
                name=name, address=name, status="In Operation", hours="24 Hrs", checked_at=now_ms()
            ),
            Point(name=name, lat=origin.lat, lng=lng),
        )
        for name, lng in sites
    ]

    async def directory():
        return machines

    async def walk(a, b, mode, departure, deadline):
        assert mode == "walk"
        if b == destination and a == origin:
            minutes = 30
        elif a == origin:
            minutes = {"Early": 1, "End 6": 30}.get(b.name, 39)
        else:
            minutes = {"Early": 47, "End 6": 3}.get(a.name, 12)
        arrival = departure + minutes * 60000
        leg = Leg(
            mode="WALK",
            origin=a,
            destination=b,
            departure=departure,
            arrival=arrival,
            distance=minutes * 65,
            instruction=b.name,
            path=[],
        )
        return Journey(legs=[leg], departure=departure, arrival=arrival, source="live")

    result = await plan(
        PlanRequest(origin=origin, destination=destination, mode="walk"), walk, directory
    )
    assert [(o.machine.name, o.extra_minutes) for o in result.options[:2]] == [
        ("End 6", 5),
        ("Early", 20),
    ]


@pytest.mark.parametrize(
    "hour,walk_fails,reason",
    [(15, False, None), (23, False, "outside_hours"), (15, True, "directions_unavailable")],
)
async def test_orchard_boulevard_keeps_verified_tanglin_mall_sites(hour, walk_fails, reason):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from bcrsmap.models import Point
    from bcrsmap.website import machine_from_card

    origin = Point(name="Orchard Boulevard MRT", lat=1.303, lng=103.824)
    mall = Point(name="Tanglin Mall", lat=1.305, lng=103.824)
    names = ["CS Fresh Gold Tanglin Mall", "Little Farms Market, Tanglin Mall"]
    cards = [
        (
            names[0],
            "163 Tanglin Road Tanglin Mall #B1-101 to 104, 247933",
            "In Operation",
            "Mon - Sun: 09:00 AM - 10:00 PM",
        ),
        (
            names[1],
            "163 Tanglin Rd, #02-136, 247933",
            "In Operation",
            "Mon - Sun: 08:30 AM - 09:30 PM",
        ),
        ("Cold Storage Orchard Hotel", "442 Orchard Rd, 238879", "Bin Full", ""),
        ("Marks & Spencer Wheelock Place", "501 Orchard Rd, 238880", "Bin Full", ""),
    ]
    machines = [
        machine_from_card(
            dict(name=name, address=address, status=label, hours=hours, checked_at=now_ms()), mall
        )
        for name, address, label, hours in cards
    ]

    async def directory():
        return machines

    async def walk(start, end, mode, departure, deadline):
        assert end.name in names
        if walk_fails:
            raise ProviderError("no_route", "Walking directions unavailable")
        result = await demo.route(start, end, mode, departure, deadline)
        result.source = "live"
        return result

    departure = int(
        datetime(2026, 12, 5, hour, 4, tzinfo=ZoneInfo("Asia/Singapore")).timestamp() * 1000
    )
    result = await plan(
        PlanRequest(origin=origin, destination=origin, nearest=True, departure=departure),
        walk,
        directory,
    )
    if reason is None:
        assert {o.machine.name for o in result.options} == set(names)
        assert not result.nearby_details
    else:
        assert not result.options and result.baseline is None
        assert {(d.machine.name, d.reason) for d in result.nearby_details} == {
            (n, reason) for n in names
        }
