import asyncio
from collections import Counter
from typing import Awaitable, Callable

from .comparison import RIDES, depart_again, fastest_connection, without_return
from .models import (
    Journey,
    Leg,
    Machine,
    Option,
    Plan,
    PlanRequest,
    ProviderError,
    allowed,
    availability_reason,
    boardings,
    distance,
    eligibility,
    now_ms,
    path_distance,
    walking,
)

Route = Callable[..., Awaitable[Journey]]


def planning_seconds(request: PlanRequest) -> int:
    if request.source == "demo":
        return 20
    if request.nearest:
        return 70  # Leave time for walking directions after the hosted finder check.
    return 85 if request.returns else 45


def option(
    journey: Journey,
    baseline: Journey,
    machine: Machine | None = None,
    reason: str = "Your ordinary journey",
) -> Option:
    extra = (journey.arrival - baseline.arrival) / 60000
    added_boardings = max(0, boardings(journey) - boardings(baseline))
    bus_extra = max(
        0,
        sum(leg.mode == "BUS" for leg in journey.legs)
        - sum(leg.mode == "BUS" for leg in baseline.legs),
    )
    # Penalties express inconvenience, not additional elapsed time.
    score = extra + added_boardings * 3 + bus_extra * 5
    return Option(
        legs=journey.legs,
        departure=journey.departure,
        arrival=journey.arrival,
        source=journey.source,
        id=machine.id if machine else "baseline",
        machine=machine,
        extra_minutes=round(extra, 1),
        walk_minutes=round(walking(journey), 1),
        extra_boardings=added_boardings,
        score=score,
        reason=reason,
    )


async def plan(
    request: PlanRequest,
    router: Route,
    directory: Callable[[], Awaitable[list[Machine]]],
    *,
    nearby=None,
    label_allows: Callable[[Machine], bool] | None = None,
) -> Plan:
    departure = request.departure or now_ms()
    deadline = now_ms() + planning_seconds(request) * 1000
    if request.nearest:
        machines = await nearby([request.origin]) if nearby else await directory()
        return await nearest_plan(request, router, machines, departure, deadline, label_allows)

    async def catchable_route(start, end, mode, ready, until):
        try:
            return await router(start, end, mode, ready, until)
        except ProviderError as exc:
            if exc.code != "no_route" or request.source != "live" or mode == "walk":
                raise
            next_minute = (ready // 60000 + 1) * 60000
            later = await router(start, end, mode, next_minute, until)
            return later.model_copy(update={"departure": ready})

    try:
        baseline = await catchable_route(
            request.origin, request.destination, request.mode, departure, deadline
        )
    except ProviderError as exc:
        if (
            exc.code != "no_route"
            or request.source != "live"
            or request.mode == "walk"
            or distance(request.origin, request.destination) > 1500
        ):
            raise
        baseline = await router(request.origin, request.destination, "walk", departure, deadline)
    if baseline.source != request.source or not allowed(baseline, request.mode):
        raise ProviderError(
            "invalid_response", "The provider returned an incompatible baseline route."
        )
    # Query from the actual boarding station as well. Starting the transit
    # search at a street address can produce a different set of interchanges.
    if request.source == "live" and boardings(baseline) > 1:
        board = next(i for i, leg in enumerate(baseline.legs) if leg.mode in RIDES)
        if board and distance(request.origin, baseline.legs[board].origin) > 20:
            access = baseline.legs[:board]
            try:
                connection = await router(
                    baseline.legs[board].origin,
                    request.destination,
                    request.mode,
                    access[-1].arrival,
                    min(deadline, now_ms() + 4500),
                )
                if (
                    connection.source == request.source
                    and allowed(connection, request.mode)
                    and connection.departure >= access[-1].arrival
                    and connection.arrival < baseline.arrival
                ):
                    baseline = Journey(
                        legs=access + connection.legs,
                        departure=departure,
                        arrival=connection.arrival,
                        source=request.source,
                    )
            except ProviderError:
                pass  # The direct itinerary is still usable.
    output = Plan(
        baseline=option(baseline, baseline),
        options=[],
        machines=[],
        notices=[],
        rejected={},
        checked_at=now_ms(),
        source=request.source,
    )
    if request.source == "demo":
        output.notices.append(
            "Demo routes and machine locations are illustrative. Do not use them for real navigation or returns."
        )
    else:
        output.notices.append(
            "Transit times are provider estimates, not verified live train arrivals."
        )
    if not request.returns:
        return output
    try:
        rides = [leg for leg in baseline.legs if leg.mode in RIDES]
        changes = list(zip(rides, rides[1:]))
        first_board = next((i for i, leg in enumerate(baseline.legs) if leg.mode in RIDES), 0)
        approach_legs = baseline.legs[:first_board]
        points = [request.origin, request.destination]
        if request.detours != "endpoints":
            for left, right in changes:
                points.extend((left.destination, right.origin))
        if approach_legs:
            points.append(rides[0].origin)
        if request.mode == "walk" and request.detours != "endpoints":
            for leg in baseline.legs:
                if len(leg.path) > 2 and leg.distance > 1500:
                    lat, lng = leg.path[len(leg.path) // 2]
                    points.append(request.origin.model_copy(update={"lat": lat, "lng": lng}))
        machines = await nearby(points) if nearby else await directory()
    except ProviderError as exc:
        output.availability_error = True
        output.notices.append(exc.message)
        return output
    if any(m.source != request.source for m in machines):
        raise ProviderError(
            "invalid_response", "Machine data source does not match the journey source."
        )
    output.machines = machines
    if any(m.capacity.basis == "website" for m in machines):
        output.notices.append(
            "Machine availability follows the latest label checked on Return Right: In Operation means accepting containers. "
            "Checks cover nearby machines along this journey. Follow the machine pin and on-site access notes."
        )
    rejected: Counter = Counter()
    candidates = []
    outside_corridor = []

    def approach_gap(machine):
        return min(
            (path_distance(machine, leg.path) for leg in approach_legs), default=float("inf")
        )

    for machine in machines:
        if machine.id in request.excluded:
            rejected["Excluded for this journey"] += 1
            continue
        # Hours must cover the eventual arrival, not necessarily the departure.
        reason = availability_reason(machine, now_ms())
        if not reason and machine.hours == "unknown":
            reason = "Access hours do not cover your return"
        if reason:
            rejected[reason] += 1
            continue
        endpoint_distance = min(
            distance(machine, request.origin), distance(machine, request.destination)
        )
        transfer_gap = min(
            (
                min(distance(machine, left.destination), distance(machine, right.origin))
                for left, right in changes
            ),
            default=float("inf"),
        )
        access_gap = approach_gap(machine)
        early = access_gap <= 120
        # Existing baseline path supplies a cheap shortlist only, never walk validation.
        corridor = min(
            (distance(machine, leg.origin) for leg in baseline.legs), default=endpoint_distance
        )
        for leg in baseline.legs:
            corridor = min(corridor, path_distance(machine, leg.path))
        along_route = (
            early
            or request.detours in {"rail", "any"}
            or (request.detours == "transfers" and (request.mode == "walk" or transfer_gap <= 600))
        )
        if endpoint_distance > 1500 and (corridor > 600 or not along_route):
            outside_corridor.append(machine)
            continue
        start_gap = distance(machine, request.origin)
        end_gap = distance(machine, request.destination)
        if early or start_gap <= min(transfer_gap, end_gap):
            group = "start"
        elif transfer_gap < end_gap and request.detours != "endpoints":
            group = (
                "transfer",
                min(
                    range(len(changes)),
                    key=lambda i: min(
                        distance(machine, changes[i][0].destination),
                        distance(machine, changes[i][1].origin),
                    ),
                ),
            )
        else:
            group = "destination"
        proximity = access_gap if early else min(endpoint_distance, transfer_gap, corridor + 300)
        candidates.append((not early, proximity, machine.id, group, machine))

    # Give each part of the journey a chance even in a dense origin area.
    candidates.sort(key=lambda item: item[:3])
    groups = {}
    for *_, group, machine in candidates:
        groups.setdefault(group, []).append(machine)
    shortlist = [
        group[index]
        for index in range(max(map(len, groups.values()), default=0))
        for group in groups.values()
        if index < len(group)
    ]
    semaphore = asyncio.Semaphore(2)

    def join(first, second):
        if (
            first.source != request.source
            or second.source != request.source
            or second.departure < first.arrival
        ):
            raise ProviderError("invalid_response", "Invalid itinerary timing or source")
        return Journey(
            legs=first.legs + second.legs,
            departure=first.departure,
            arrival=second.arrival,
            source=first.source,
        )

    async def walk_after_last_ride(machine):
        last = next((leg for leg in reversed(baseline.legs) if leg.mode in RIDES), None)
        if last and baseline.legs[-1].mode == "WALK":
            prefix = baseline.model_copy(
                update={
                    "legs": baseline.legs[: baseline.legs.index(last) + 1],
                    "arrival": last.arrival,
                }
            )
            try:
                walk = await router(last.destination, machine, "walk", last.arrival, deadline)
                return join(prefix, walk)
            except ProviderError as exc:
                if exc.code != "no_route":
                    raise
        walk = await router(request.destination, machine, "walk", baseline.arrival, deadline)
        return join(baseline, walk)

    async def candidate_route(machine: Machine, *, via_endpoint=False):
        near_start = distance(machine, request.origin) <= distance(machine, request.destination)
        endpoint = (
            min(distance(machine, request.origin), distance(machine, request.destination)) <= 700
        )
        transfer = min(
            changes,
            key=lambda pair: min(
                distance(machine, pair[0].destination), distance(machine, pair[1].origin)
            ),
            default=None,
        )
        at_change = (
            request.detours != "endpoints"
            and transfer
            and min(
                distance(machine, transfer[0].destination),
                distance(machine, transfer[1].origin),
            )
            <= 600
        )
        if not rides:
            first_mode = second_mode = "walk"
        elif request.detours in ("endpoints", "transfers") or endpoint:
            first_mode = "walk" if near_start else request.mode
            second_mode = request.mode if near_start else "walk"
        else:
            first_mode = second_mode = request.mode
        if via_endpoint:
            if near_start:
                first = await router(request.origin, machine, "walk", departure, deadline)
                onward = first.arrival + request.return_minutes * 60000
                back = await router(machine, request.origin, "walk", onward, deadline)
                tail = depart_again(baseline, back.arrival)
                if tail is None:
                    tail = await catchable_route(
                        request.origin, request.destination, request.mode, back.arrival, deadline
                    )
                second = join(back, tail)
            else:
                first = await walk_after_last_ride(machine)
                onward = first.arrival + request.return_minutes * 60000
                second = await router(machine, request.destination, "walk", onward, deadline)
        elif approach_gap(machine) <= 120 and rides:
            # Follow the original first boarding when it is still catchable.
            # Otherwise route from the station at the actual arrival time.
            ride = rides[0]
            first = await router(request.origin, machine, "walk", departure, deadline)
            onward = first.arrival + request.return_minutes * 60000
            access = await router(machine, ride.origin, "walk", onward, deadline)
            if access.arrival <= ride.departure:
                tail = baseline.legs[first_board:]
                arrival = baseline.arrival
            else:
                connection = await router(
                    ride.origin, request.destination, request.mode, access.arrival, deadline
                )
                if connection.source != request.source or connection.departure < access.arrival:
                    raise ProviderError("invalid_response", "Invalid onward connection")
                tail, arrival = connection.legs, connection.arrival
            second = Journey(
                legs=access.legs + tail,
                departure=onward,
                arrival=arrival,
                source=access.source,
            )
        elif at_change:
            left, right = transfer
            approach = await router(left.destination, machine, "walk", left.arrival, deadline)
            first = Journey(
                legs=baseline.legs[: baseline.legs.index(left) + 1] + approach.legs,
                arrival=approach.arrival,
                departure=departure,
                source=approach.source,
            )
            onward = first.arrival + request.return_minutes * 60000
            access = await router(machine, right.origin, "walk", onward, deadline)
            if access.arrival <= right.departure:
                tail = baseline.legs[baseline.legs.index(right) :]
                second = Journey(
                    legs=access.legs + tail,
                    departure=onward,
                    arrival=baseline.arrival,
                    source=access.source,
                )
            else:
                second = await router(machine, request.destination, request.mode, onward, deadline)
        else:
            first = await router(request.origin, machine, first_mode, departure, deadline)
            onward = first.arrival + request.return_minutes * 60000
            second = await router(machine, request.destination, second_mode, onward, deadline)
        if (
            first.source != request.source
            or second.source != request.source
            or second.departure < onward
        ):
            raise ProviderError("invalid_response", "Invalid itinerary timing or source")
        stop = Leg(
            mode="RETURN",
            origin=machine,
            destination=machine,
            departure=first.arrival,
            arrival=onward,
            distance=0,
            instruction=f"Return containers at {machine.name}",
            path=[(machine.lat, machine.lng)],
        )
        journey = Journey(
            legs=[*first.legs, stop, *second.legs],
            departure=departure,
            arrival=second.arrival,
            source=request.source,
        )
        if not allowed(journey, request.mode):
            raise ProviderError("preference", "Transport preference not met")
        reason = eligibility(machine, now_ms(), first.arrival, request.return_minutes)
        if reason:
            raise ProviderError("ineligible", reason)
        interrupted = boardings(first) > 0 and boardings(second) > 0
        added = max(0, boardings(journey) - boardings(baseline))
        bus_added = sum(leg.mode == "BUS" for leg in journey.legs) > sum(
            leg.mode == "BUS" for leg in baseline.legs
        )
        if request.detours == "transfers" and (added or (interrupted and not at_change)):
            raise ProviderError("preference", "Would add a transit interruption")
        if request.detours == "endpoints" and (interrupted or added):
            raise ProviderError("preference", "Would add a transit interruption")
        first_transit = [leg for leg in first.legs if leg.mode in ("RAIL", "BUS")]
        second_transit = [leg for leg in second.legs if leg.mode in ("RAIL", "BUS")]
        bus_at_stop = interrupted and (
            first_transit[-1].mode == "BUS" or second_transit[0].mode == "BUS"
        )
        if request.detours == "rail" and interrupted and (bus_added or (added and bus_at_stop)):
            raise ProviderError("preference", "Would add a bus interruption")
        description = (
            "Return before boarding"
            if not boardings(first) and boardings(second)
            else "Return after your last ride"
            if boardings(first) and not boardings(second)
            else "Return along your walk"
            if not boardings(journey)
            else "Return during a transfer"
            if not added
            else "Includes an extra transit stop"
        )
        return option(journey, baseline, machine, description)

    route_errors = set()

    async def evaluate(machine: Machine, *, endpoint_only=False):
        async with semaphore:
            if now_ms() >= deadline:
                rejected["Search time limit reached"] += 1
                return
            try:
                try:
                    candidate = await candidate_route(machine, via_endpoint=endpoint_only)
                except ProviderError as exc:
                    # A transit query to a machine pin may have no usable itinerary.
                    # Keep the ordinary route and check a real walk out and back.
                    if (
                        endpoint_only
                        or exc.code not in ("no_route", "preference")
                        or min(
                            distance(machine, request.origin),
                            distance(machine, request.destination),
                        )
                        > 1500
                    ):
                        raise
                    candidate = await candidate_route(machine, via_endpoint=True)
                output.options.append(candidate)
            except ProviderError as exc:
                rejected[exc.message] += 1
                if exc.code not in ("no_route", "preference", "ineligible"):
                    route_errors.add(exc.message)

    # If the normal shortlist yields nothing, try remaining endpoint cards
    # (up to ten per end) while the original planning deadline allows.
    preferred = shortlist[:9]
    endpoints = {m.id for g in ("start", "destination") for m in groups.get(g, [])[:10]}
    shortlist = preferred + [m for m in shortlist[9:] if m.id in endpoints]
    for start in range(0, len(shortlist), 3):
        if start >= 9 and output.options:
            break
        if start and now_ms() + 3000 >= deadline:
            break
        await asyncio.gather(*(evaluate(machine) for machine in shortlist[start : start + 3]))
        if start >= 3 and len(output.options) >= 3:
            break
    if not output.options and outside_corridor and now_ms() + 3000 < deadline:
        # The corridor radius is a search optimisation, not a user walking limit.
        # Give the closest remaining verified pins at each end a routed walk.
        fallback = {}
        for point in (request.origin, request.destination):
            for machine in sorted(outside_corridor, key=lambda m: distance(m, point))[:2]:
                fallback[machine.id] = machine
        await asyncio.gather(*(evaluate(m, endpoint_only=True) for m in fallback.values()))

    def compare_schedules(ordinary, options):
        schedules = [ordinary, *(without_return(candidate) for candidate in options)]
        best = min(
            (fastest_connection(j, schedules) for j in schedules),
            key=lambda j: (j.arrival, boardings(j), walking(j)),
        )
        return best, schedules

    def catchable_return(candidate, schedules):
        improved = fastest_connection(candidate, schedules)
        if boardings(improved) <= boardings(candidate) and sum(
            leg.mode == "BUS" for leg in improved.legs
        ) <= sum(leg.mode == "BUS" for leg in candidate.legs):
            return improved
        return candidate

    original_boardings = boardings(baseline)
    baseline, schedules = compare_schedules(baseline, output.options)
    if request.detours in {"endpoints", "transfers"} and boardings(baseline) < original_boardings:
        # An origin-side option may reveal a faster ordinary train. Rebuild
        # endpoint walks against that train before rejecting their older schedules.
        repair = [
            o
            for o in output.options
            if boardings(catchable_return(o, schedules)) > boardings(baseline)
            and min(distance(o.machine, request.origin), distance(o.machine, request.destination))
            <= 1500
        ]
        if repair and now_ms() + 3000 < deadline:
            replaced = {o.id for o in repair}
            output.options = [o for o in output.options if o.id not in replaced]
            await asyncio.gather(*(evaluate(o.machine, endpoint_only=True) for o in repair))
            baseline, schedules = compare_schedules(baseline, output.options)
    output.baseline = option(baseline, baseline)
    # A slow candidate must not leave an earlier result labelled fresh after expiry.
    still_eligible = []
    for candidate in output.options:
        candidate = option(
            catchable_return(candidate, schedules), baseline, candidate.machine, candidate.reason
        )
        if request.detours in {"endpoints", "transfers"} and candidate.extra_boardings:
            rejected["Would add a transit interruption"] += 1
            continue
        if request.max_extra is not None and candidate.extra_minutes > request.max_extra:
            rejected["Exceeds your extra-time limit"] += 1
            continue
        arrival = next(leg.departure for leg in candidate.legs if leg.mode == "RETURN")
        if label_allows and not label_allows(candidate.machine):
            rejected["Machine availability changed"] += 1
            continue
        reason = eligibility(candidate.machine, now_ms(), arrival, request.return_minutes)
        if reason:
            rejected[reason] += 1
        else:
            still_eligible.append(candidate)
    if label_allows:
        output.machines = [m for m in output.machines if label_allows(m)]
    output.options = still_eligible

    def return_time(o):
        return next(leg.departure for leg in o.legs if leg.mode == "RETURN")

    output.options.sort(
        key=lambda o: (
            o.arrival if request.dwell is None else 0,
            o.score + min(3, (return_time(o) - o.departure) / 60000 * 0.1),
            return_time(o),
            o.walk_minutes,
            o.id,
        )
    )
    output.options = output.options[:3]
    output.rejected = dict(rejected)
    output.checked_at = now_ms()
    if not output.options and (route_errors or now_ms() >= deadline):
        output.notices.append(
            "Some walking or onward directions could not be verified. Please retry."
        )
    elif not output.options:
        output.notices.append(
            "No verified return option meets these settings. Try a different stopover preference."
        )
    return output


async def nearest_plan(request, router, machines, departure, deadline, label_allows):
    candidates = sorted(
        (
            m
            for m in machines
            if m.source == request.source
            and m.id not in request.excluded
            and m.hours != "unknown"
            and not availability_reason(m, now_ms())
        ),
        key=lambda m: distance(request.origin, m),
    )[:10]
    options = []
    failures = []

    async def walk(machine):
        try:
            journey = await router(request.origin, machine, "walk", departure, deadline)
        except ProviderError as exc:
            failures.append(exc)
            return
        if (
            journey.source == request.source
            and allowed(journey, "walk")
            and not eligibility(machine, now_ms(), journey.arrival, request.return_minutes)
        ):
            reason = (
                "At the same mapped walking point"
                if journey.legs and all(leg.distance == 0 for leg in journey.legs)
                else "Walk to the return point"
            )
            options.append(option(journey, journey, machine, reason))

    await asyncio.gather(*(walk(machine) for machine in candidates))
    options = [
        o
        for o in options
        if not eligibility(o.machine, now_ms(), o.arrival, request.return_minutes)
        and (label_allows is None or label_allows(o.machine))
    ]
    options.sort(key=lambda o: (sum(leg.distance for leg in o.legs), o.arrival, o.id))
    if not options:
        if failures and len(failures) == len(candidates):
            raise failures[0]
        raise ProviderError(
            "no_route", "No nearby available machine with a usable walking route was found."
        )
    return Plan(
        baseline=options[0],
        options=options[:3],
        machines=[o.machine for o in options],
        source=request.source,
        notices=["Sorted by walking distance among nearby machines checked."],
        rejected={},
        checked_at=now_ms(),
    )
