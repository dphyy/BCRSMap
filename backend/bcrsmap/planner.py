import asyncio
from collections import Counter
from typing import Awaitable, Callable

from .comparison import RIDES, fastest_connection, without_return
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
    deadline = now_ms() + (45000 if request.source == "live" else 20000)
    if request.nearest:
        machines = await nearby([request.origin]) if nearby else await directory()
        return await nearest_plan(request, router, machines, departure, deadline, label_allows)
    baseline = await router(request.origin, request.destination, request.mode, departure, deadline)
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
        changes = [
            (left, right) for left, right in zip(rides, rides[1:]) if left.mode != right.mode
        ]
        first_board = next((i for i, leg in enumerate(baseline.legs) if leg.mode in RIDES), 0)
        approach_legs = baseline.legs[:first_board]
        points = [request.origin]
        if approach_legs:
            points.append(rides[0].origin)
        if request.detours != "endpoints":
            points.extend(left.destination for left, _ in changes[:2])
        points.append(request.destination)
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
        if not reason and machine.hours in ("unlisted", "unknown"):
            reason = "Access hours do not cover your return"
        if reason:
            rejected[reason] += 1
            continue
        endpoint_distance = min(
            distance(machine, request.origin), distance(machine, request.destination)
        )
        transfer_gap = min(
            (distance(machine, left.destination) for left, _ in changes), default=float("inf")
        )
        access_gap = approach_gap(machine)
        early = access_gap <= 120
        if (
            not early
            and request.detours == "transfers"
            and transfer_gap > 600
            and endpoint_distance > 1500
        ):
            continue
        if not early and request.detours == "endpoints" and endpoint_distance > 1500:
            continue
        # Existing baseline path supplies a cheap shortlist only, never walk validation.
        corridor = min(
            (distance(machine, leg.origin) for leg in baseline.legs), default=endpoint_distance
        )
        for leg in baseline.legs:
            corridor = min(corridor, path_distance(machine, leg.path))
        if endpoint_distance > 1500 and corridor > 600:
            continue
        candidates.append(
            (
                (0 if early else 1),
                access_gap
                if early
                else endpoint_distance
                if request.detours == "endpoints"
                else min(endpoint_distance, transfer_gap, corridor + 300),
                machine,
            )
        )
    candidates.sort(key=lambda item: item[:2])
    semaphore = asyncio.Semaphore(2)

    async def evaluate(machine: Machine):
        async with semaphore:
            try:
                if now_ms() >= deadline:
                    rejected["Search time limit reached"] += 1
                    return
                near_start = distance(machine, request.origin) <= distance(
                    machine, request.destination
                )
                endpoint = (
                    min(distance(machine, request.origin), distance(machine, request.destination))
                    <= 700
                )
                transfer = min(
                    changes, key=lambda pair: distance(machine, pair[0].destination), default=None
                )
                at_change = (
                    request.detours != "endpoints"
                    and transfer
                    and distance(machine, transfer[0].destination) <= 600
                )
                if (
                    request.detours in ("endpoints", "transfers")
                    or endpoint
                    or request.mode == "walk"
                ):
                    first_mode = "walk" if near_start else request.mode
                    second_mode = request.mode if near_start else "walk"
                else:
                    first_mode = second_mode = request.mode
                if approach_gap(machine) <= 120 and rides:
                    # Follow the original first boarding when it is still catchable.
                    # Otherwise route from the station at the actual arrival time.
                    ride = rides[0]
                    first = await router(request.origin, machine, "walk", departure, deadline)
                    onward = first.arrival + request.dwell * 60000
                    access = await router(machine, ride.origin, "walk", onward, deadline)
                    if access.arrival <= ride.departure:
                        tail = baseline.legs[first_board:]
                        arrival = baseline.arrival
                    else:
                        connection = await router(
                            ride.origin, request.destination, request.mode, access.arrival, deadline
                        )
                        if (
                            connection.source != request.source
                            or connection.departure < access.arrival
                        ):
                            return
                        tail, arrival = connection.legs, connection.arrival
                    second = Journey(
                        legs=access.legs + tail,
                        departure=onward,
                        arrival=arrival,
                        source=access.source,
                    )
                elif at_change:
                    left, right = transfer
                    approach = await router(
                        left.destination, machine, "walk", left.arrival, deadline
                    )
                    first = Journey(
                        legs=baseline.legs[: baseline.legs.index(left) + 1] + approach.legs,
                        arrival=approach.arrival,
                        departure=departure,
                        source=approach.source,
                    )
                    onward = first.arrival + request.dwell * 60000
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
                        second = await router(
                            machine, request.destination, request.mode, onward, deadline
                        )
                else:
                    first = await router(request.origin, machine, first_mode, departure, deadline)
                    onward = first.arrival + request.dwell * 60000
                    second = await router(
                        machine, request.destination, second_mode, onward, deadline
                    )
                if (
                    first.source != request.source
                    or second.source != request.source
                    or second.departure < onward
                ):
                    rejected["Invalid itinerary timing or source"] += 1
                    return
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
                    rejected["Transport preference not met"] += 1
                    return
                reason = eligibility(machine, now_ms(), first.arrival, request.dwell)
                if reason:
                    rejected[reason] += 1
                    return
                interrupted = boardings(first) > 0 and boardings(second) > 0
                added = max(0, boardings(journey) - boardings(baseline))
                bus_added = sum(leg.mode == "BUS" for leg in journey.legs) > sum(
                    leg.mode == "BUS" for leg in baseline.legs
                )
                if request.detours == "transfers" and (added or (interrupted and not at_change)):
                    rejected["Would add a transit interruption"] += 1
                    return
                if request.detours == "endpoints" and (interrupted or added):
                    rejected["Would add a transit interruption"] += 1
                    return
                first_transit = [leg for leg in first.legs if leg.mode in ("RAIL", "BUS")]
                second_transit = [leg for leg in second.legs if leg.mode in ("RAIL", "BUS")]
                bus_at_stop = interrupted and (
                    first_transit[-1].mode == "BUS" or second_transit[0].mode == "BUS"
                )
                if (
                    request.detours == "rail"
                    and interrupted
                    and (bus_added or (added and bus_at_stop))
                ):
                    rejected["Would add a bus interruption"] += 1
                    return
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
                candidate = option(journey, baseline, machine, description)
                output.options.append(candidate)
            except ProviderError as exc:
                rejected[exc.message] += 1

    await asyncio.gather(*(evaluate(machine) for _, _, machine in candidates[:3]))
    if len(output.options) < 3 and now_ms() + 3000 < deadline:
        await asyncio.gather(*(evaluate(machine) for _, _, machine in candidates[3:5]))
    schedules = [baseline, *(without_return(candidate) for candidate in output.options)]
    baseline = min(
        (fastest_connection(j, schedules) for j in schedules), key=lambda j: (j.arrival, walking(j))
    )
    output.baseline = option(baseline, baseline)
    # A slow candidate must not leave an earlier result labelled fresh after expiry.
    still_eligible = []
    for candidate in output.options:
        improved = fastest_connection(candidate, schedules)
        if boardings(improved) <= boardings(candidate) and sum(
            leg.mode == "BUS" for leg in improved.legs
        ) <= sum(leg.mode == "BUS" for leg in candidate.legs):
            candidate = option(improved, baseline, candidate.machine, candidate.reason)
        else:
            candidate = option(candidate, baseline, candidate.machine, candidate.reason)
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
        reason = eligibility(candidate.machine, now_ms(), arrival, request.dwell)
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
            o.score + min(3, (return_time(o) - o.departure) / 60000 * 0.1),
            return_time(o),
            o.walk_minutes,
        )
    )
    output.options = output.options[:3]
    output.rejected = dict(rejected)
    output.checked_at = now_ms()
    if not output.options:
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
            and not eligibility(
                machine, now_ms(), journey.arrival, request.dwell, allow_unlisted=True
            )
        ):
            options.append(option(journey, journey, machine, "Walk to the return point"))

    await asyncio.gather(*(walk(machine) for machine in candidates))
    options = [
        o
        for o in options
        if not eligibility(o.machine, now_ms(), o.arrival, request.dwell, allow_unlisted=True)
        and (label_allows is None or label_allows(o.machine))
    ]
    options.sort(key=lambda o: (sum(leg.distance for leg in o.legs), o.arrival))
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
