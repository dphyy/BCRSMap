"""Compare scheduled rides discovered from the same origin and destination."""

from .models import Journey, distance

RIDES = {"BUS", "RAIL"}


def without_return(journey: Journey) -> Journey:
    """Skip the errand and start subsequent walks earlier until a scheduled ride."""
    legs = []
    saved = 0
    for leg in journey.legs:
        if leg.mode == "RETURN":
            saved += leg.arrival - leg.departure
            continue
        if leg.mode in RIDES:
            saved = 0
        legs.append(
            leg.model_copy(
                update={"departure": leg.departure - saved, "arrival": leg.arrival - saved}
            )
        )
    return Journey(
        legs=legs,
        departure=journey.departure,
        arrival=journey.arrival - saved,
        source=journey.source,
    )


def fastest_connection(journey: Journey, alternatives: list[Journey]) -> Journey:
    """Use a faster scheduled continuation from the same boarding point if catchable."""
    best = journey
    last_return = max((i for i, leg in enumerate(journey.legs) if leg.mode == "RETURN"), default=-1)
    for i, ride in enumerate(journey.legs):
        if ride.mode not in RIDES or i <= last_return:
            continue
        ready = journey.legs[i - 1].arrival if i else journey.departure
        for other in alternatives:
            if other.arrival >= best.arrival:
                continue
            for j, connection in enumerate(other.legs):
                if connection.mode != ride.mode or connection.departure < ready:
                    continue
                if (
                    connection.origin.name != ride.origin.name
                    or distance(connection.origin, ride.origin) > 15
                ):
                    continue
                # Only exchange rides at the same boarding point. Keep all
                # subsequent waits, transfers and walking legs on their timetable.
                if any(leg.mode == "RETURN" for leg in other.legs[j:]):
                    continue
                best = Journey(
                    legs=journey.legs[:i] + other.legs[j:],
                    departure=journey.departure,
                    arrival=other.arrival,
                    source=journey.source,
                )
                break
    return best


def depart_again(journey: Journey, departure: int) -> Journey | None:
    """Reuse a recent itinerary only when the new traveller can still board."""
    if departure < journey.departure:
        return None
    shift = departure - journey.departure
    legs = []
    for leg in journey.legs:
        if leg.mode in RIDES:
            if (legs[-1].arrival if legs else departure) > leg.departure:
                return None
            shift = 0
        legs.append(
            leg.model_copy(
                update={"departure": leg.departure + shift, "arrival": leg.arrival + shift}
            )
        )
    return Journey(
        legs=legs, departure=departure, arrival=journey.arrival + shift, source=journey.source
    )
