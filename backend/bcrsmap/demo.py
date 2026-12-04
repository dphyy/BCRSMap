"""Synthetic machine/route fixtures, never used by the live provider path."""

from .models import Journey, Leg, Machine, Observation, Point, distance, now_ms

PLACES = [
    Point(name="Orchard MRT", lat=1.3048, lng=103.8318),
    Point(name="Raffles Place MRT", lat=1.2839, lng=103.8515),
    Point(name="City Hall MRT", lat=1.2929, lng=103.8526),
    Point(name="Dhoby Ghaut MRT", lat=1.2987, lng=103.8461),
    Point(name="Somerset MRT", lat=1.3002, lng=103.8392),
    Point(name="Tiong Bahru MRT", lat=1.2865, lng=103.8270),
    Point(name="Tampines MRT", lat=1.3545, lng=103.9453),
    Point(name="Expo MRT", lat=1.3350, lng=103.9635),
    Point(name="Bishan MRT", lat=1.3509, lng=103.8484),
    Point(name="Marina Bay MRT", lat=1.2764, lng=103.8546),
]


def machines(now: int | None = None) -> list[Machine]:
    now = now if now is not None else now_ms()
    result = []
    for index, place in enumerate(PLACES):
        for n in range(2):
            state = ("full" if index % 2 == 0 else "filling_fast") if n else "available"
            result.append(
                Machine(
                    id=f"demo-{index}-{n}",
                    name=place.name.replace(" MRT", "")
                    + " · sample return point"
                    + (" B" if n else ""),
                    lat=place.lat + 0.00065 + n * 0.0003,
                    lng=place.lng + 0.0005,
                    address="Illustrative location — not an actual return point",
                    access="Demo: street-level access outside the paid station area.",
                    hours="always",
                    source="demo",
                    operating=Observation(
                        status="available", fetched_at=now, source_updated_at=now
                    ),
                    capacity=Observation(
                        status=state,
                        fill_percent=(100 if state == "full" else 82) if n else 24 + index * 3,
                        fetched_at=now,
                        source_updated_at=now,
                    ),
                )
            )
    return result


async def route(
    origin: Point, destination: Point, mode: str, departure: int, deadline: int
) -> Journey:
    legs = []
    time = departure

    def add(a: Point, b: Point, travel: str):
        nonlocal time
        metres = distance(a, b) * (1.3 if travel == "BUS" else 1.15)
        minutes = (
            metres / 75 if travel == "WALK" else metres / (500 if travel == "RAIL" else 240) + 1
        )
        if travel != "WALK":
            time += (5 if travel == "BUS" else 2) * 60000
        arrival = time + int(max(0.3, minutes) * 60000)
        legs.append(
            Leg(
                mode=travel,
                origin=a,
                destination=b,
                departure=time,
                arrival=arrival,
                distance=metres,
                instruction=f"Walk to {b.name}"
                if travel == "WALK"
                else f"Illustrative {travel.lower()} journey to {b.name}",
                line="Demo rail" if travel == "RAIL" else "Demo bus" if travel == "BUS" else None,
                path=[
                    (a.lat, a.lng),
                    (a.lat * 0.6 + b.lat * 0.4, a.lng * 0.45 + b.lng * 0.55),
                    (b.lat, b.lng),
                ],
            )
        )
        time = arrival

    if mode == "walk" or distance(origin, destination) < 600:
        add(origin, destination, "WALK")
    else:
        a = min(PLACES, key=lambda p: distance(p, origin))
        b = min(PLACES, key=lambda p: distance(p, destination))
        if a.name == b.name:
            add(origin, destination, "WALK")
        else:
            add(origin, a, "WALK")
            add(a, b, "BUS" if mode == "bus" else "RAIL")
            add(b, destination, "WALK")
    return Journey(legs=legs, departure=departure, arrival=time, source="demo")
