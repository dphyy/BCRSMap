import asyncio
from collections import Counter
from typing import Awaitable, Callable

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
        **journey.model_dump(),
        id=machine.id if machine else "baseline",
        machine=machine,
        extra_minutes=round(extra, 1),
        walk_minutes=round(walking(journey), 1),
        extra_boardings=added_boardings,
        score=score,
        reason=reason,
    )


async def plan(
    request: PlanRequest, router: Route, directory: Callable[[], Awaitable[list[Machine]]]
) -> Plan:
    departure = request.departure or now_ms()
    deadline = now_ms() + (45000 if request.source == "live" else 20000)
    baseline = await router(request.origin, request.destination, request.mode, departure, deadline)
    if baseline.source != request.source or not allowed(baseline, request.mode):
        raise ProviderError(
            "invalid_response", "The provider returned an incompatible baseline route."
        )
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
        machines = await directory()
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
            "Checks cover a limited selection near your endpoints. Locations are address estimates; follow access notes and signs."
        )
    rejected: Counter = Counter()
    candidates = []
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
        if request.detours == "endpoints" and endpoint_distance > 1500:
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
                endpoint_distance
                if request.detours == "endpoints"
                else min(endpoint_distance, corridor + 300),
                machine,
            )
        )
    candidates.sort(key=lambda item: item[0])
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
                if request.detours == "endpoints" or endpoint or request.mode == "walk":
                    first_mode = "walk" if near_start else request.mode
                    second_mode = request.mode if near_start else "walk"
                else:
                    first_mode = second_mode = request.mode
                first = await router(request.origin, machine, first_mode, departure, deadline)
                onward = first.arrival + request.dwell * 60000
                second = await router(machine, request.destination, second_mode, onward, deadline)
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
                if candidate.extra_minutes > request.max_extra:
                    rejected["Exceeds your extra-time limit"] += 1
                    return
                output.options.append(candidate)
            except ProviderError as exc:
                rejected[exc.message] += 1

    await asyncio.gather(*(evaluate(machine) for _, machine in candidates[:3]))
    if not output.options and now_ms() + 3000 < deadline:
        await asyncio.gather(*(evaluate(machine) for _, machine in candidates[3:5]))
    # A slow candidate must not leave an earlier result labelled fresh after expiry.
    still_eligible = []
    for candidate in output.options:
        arrival = next(leg.departure for leg in candidate.legs if leg.mode == "RETURN")
        reason = eligibility(candidate.machine, now_ms(), arrival, request.dwell)
        if reason:
            rejected[reason] += 1
        else:
            still_eligible.append(candidate)
    output.options = still_eligible
    output.options.sort(
        key=lambda o: (
            o.score,
            o.walk_minutes,
            next(leg.arrival for leg in o.legs if leg.mode == "RETURN"),
        )
    )
    output.options = output.options[:3]
    output.rejected = dict(rejected)
    output.checked_at = now_ms()
    if not output.options:
        output.notices.append(
            "No verified return option meets these settings. Try more extra time or a different stopover preference."
        )
    return output
