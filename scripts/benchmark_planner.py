"""Offline first-option benchmark. Run with PYTHONPATH=backend and the project Python."""

import asyncio
import json
import math
import statistics
import time
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

from bcrsmap import demo
from bcrsmap.config import Settings
from bcrsmap.main import create_app
from bcrsmap.models import PlanRequest, Point, now_ms
from bcrsmap.providers import OneMap
from fastapi.testclient import TestClient

# Same locations, service delays and machine observations on either revision.
CASES = [(0, 1, "mixed"), (6, 7, "rail"), (8, 2, "bus"), (5, 4, "walk")]


class RoutingFixture:
    """Exercise the OneMap parser and its real route caches without using API quota."""

    def __init__(self):
        self.calls = 0
        self.slots = asyncio.Semaphore(2)

    async def json(self, provider, url, deadline, *, params, headers):
        self.calls += 1
        async with self.slots:
            await asyncio.sleep(0.01)

        def point(key):
            lat, lng = map(float, params[key].split(","))
            return Point(name=key, lat=lat, lng=lng)

        start, end = point("start"), point("end")
        at = datetime.strptime(params["date"] + params["time"], "%m-%d-%Y%H:%M:%S")
        departure = int(at.replace(tzinfo=ZoneInfo("Asia/Singapore")).timestamp() * 1000)
        mode = "walk" if params["routeType"] == "walk" else params["mode"]
        route = await demo.route(start, end, mode, departure, deadline)
        if mode == "walk":
            return {
                "status": 0,
                "route_summary": {
                    "total_time": (route.arrival - departure) / 1000,
                    "total_distance": route.legs[0].distance,
                },
                "route_geometry": "",
            }
        legs = [
            {
                "mode": leg.mode,
                "from": leg.origin.model_dump() | {"lon": leg.origin.lng},
                "to": leg.destination.model_dump() | {"lon": leg.destination.lng},
                "startTime": leg.departure,
                "endTime": leg.arrival,
                "distance": leg.distance,
            }
            for leg in route.legs
        ]
        return {"plan": {"itineraries": [{"endTime": route.arrival, "legs": legs}]}}


def measure(case, nearest, results):
    origin, destination, mode = case
    request = PlanRequest(
        origin=demo.PLACES[origin],
        destination=demo.PLACES[destination],
        mode=mode,
        nearest=nearest,
        departure=now_ms(),
    )
    network = RoutingFixture()
    maps = OneMap(Settings(token="offline-fixture"), network)
    sites = []
    for index in [origin] if nearest else [origin, destination]:
        machine = demo.machines()[index * 2]
        for i in range(4):
            sites.append(
                dict(
                    name=f"Fixture {index}-{i}",
                    address=f"Fixture address {index:06}",
                    lat=machine.lat + i * 0.0001,
                    lng=machine.lng,
                    hours="00:00 - 00:00" if i == 1 else "24 Hrs",
                    status="In Operation",
                )
            )
    app = create_app(
        Settings(token="offline-fixture", machine_source="website", db_path=":memory:")
    )
    first_body = None

    async def timed_app(scope, receive, send):
        async def record(message):
            nonlocal first_body
            if (
                message["type"] == "http.response.body"
                and message.get("body")
                and first_body is None
            ):
                first_body = time.perf_counter()
            await send(message)

        await app(scope, receive, record)

    calls = 0

    async def postal(point):
        return f"{point.lat:.5f},{point.lng:.5f}"

    async def collect(queries):
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.01)
        return [dict(card, checked_at=now_ms()) for card in sites]

    with TestClient(timed_app) as client:
        app.state.maps = maps
        app.state.website.maps.nearby_postal = postal
        app.state.website._collect = collect
        for attempt in ("first", "repeat"):
            if attempt == "repeat":
                time.sleep(0.51)  # Respect the normal submission limiter.
            first_body = None
            before, finder_before = network.calls, calls
            start = time.perf_counter()
            response = client.post(
                "/api/plan", json=request.model_dump(), headers={"Accept": "application/x-ndjson"}
            )
            elapsed = time.perf_counter() - start
            response.raise_for_status()
            final = json.loads(response.text.splitlines()[-1])
            assert final.get("plan", final)["options"] and first_body is not None
            assert calls - finder_before == 1
            key = ("nearest" if nearest else "journey", attempt)
            results[key].append(
                (first_body - start, elapsed, network.calls - before, calls - finder_before)
            )


def main():
    results = defaultdict(list)
    for _ in range(5):
        for case in CASES:
            for nearest in (False, True):
                measure(case, nearest, results)
    print("feature run n first_ms_p50/p95 final_ms_p50/p95 total_mock_route/finder_calls")
    for key, rows in results.items():
        first, final, routes, finders = zip(*rows)

        def times(values):
            p95 = sorted(values)[math.ceil(len(values) * 0.95) - 1]
            return f"{statistics.median(values) * 1000:.1f}/{p95 * 1000:.1f}"

        print(*key, len(rows), times(first), times(final), f"{sum(routes)}/{sum(finders)}")


if __name__ == "__main__":
    main()
