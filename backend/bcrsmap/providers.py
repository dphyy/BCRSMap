import asyncio
import hashlib
import re
from collections import OrderedDict
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

from pydantic import BaseModel, Field, ValidationError

from .comparison import depart_again
from .config import Settings
from .models import Journey, Leg, Machine, Mode, Point, ProviderError, allowed, now_ms
from .network import Network, cached
from .storage import Store


def decode_polyline(encoded: str) -> list[tuple[float, float]]:
    cursor, lat, lng = 0, 0, 0
    path = []

    def next_value():
        nonlocal cursor
        result, shift = 0, 0
        while True:
            if cursor >= len(encoded) or shift > 30:
                raise ProviderError("invalid_response", "Invalid route geometry.")
            byte = ord(encoded[cursor]) - 63
            cursor += 1
            if byte < 0 or byte > 63:
                raise ProviderError("invalid_response", "Invalid route geometry.")
            result |= (byte & 31) << shift
            shift += 5
            if byte < 32:
                return ~(result >> 1) if result & 1 else result >> 1

    while cursor < len(encoded):
        lat += next_value()
        lng += next_value()
        path.append((lat / 1e5, lng / 1e5))
    return path


def parse_route(
    raw: dict, origin: Point, destination: Point, mode: Mode, departure: int
) -> Journey:
    try:
        if mode == "walk":
            if raw.get("status") != 0:
                raise ProviderError("no_route", "No walking route was found.")
            seconds = float(raw["route_summary"]["total_time"])
            if not 0 <= seconds <= 172800:
                raise ValueError("Invalid walking duration")
            arrival = departure + int(seconds * 1000)
            leg = Leg(
                mode="WALK",
                origin=origin,
                destination=destination,
                departure=departure,
                arrival=arrival,
                distance=raw["route_summary"]["total_distance"],
                instruction=f"Walk to {destination.name}",
                path=decode_polyline(raw["route_geometry"]),
            )
            return Journey(legs=[leg], departure=departure, arrival=arrival, source="live")
        choices = []
        for itinerary in raw["plan"]["itineraries"]:
            legs = []
            invalid = False
            for raw_leg in itinerary["legs"]:
                travel = {
                    "WALK": "WALK",
                    "BUS": "BUS",
                    "SUBWAY": "RAIL",
                    "RAIL": "RAIL",
                    "TRAM": "RAIL",
                }.get(raw_leg["mode"])
                if not travel:
                    invalid = True
                    break
                a = Point(
                    lat=raw_leg["from"]["lat"],
                    lng=raw_leg["from"]["lon"],
                    name=raw_leg["from"].get("name") or origin.name,
                )
                b = Point(
                    lat=raw_leg["to"]["lat"],
                    lng=raw_leg["to"]["lon"],
                    name=raw_leg["to"].get("name") or destination.name,
                )
                line = raw_leg.get("routeShortName")
                leg = Leg(
                    mode=travel,
                    origin=a,
                    destination=b,
                    departure=raw_leg["startTime"],
                    arrival=raw_leg["endTime"],
                    distance=raw_leg["distance"],
                    line=line,
                    instruction=f"Walk to {b.name}"
                    if travel == "WALK"
                    else f"Take {raw_leg.get('routeLongName') or line or travel} to {b.name}",
                    path=decode_polyline(raw_leg["legGeometry"]["points"])
                    if raw_leg.get("legGeometry")
                    else [(a.lat, a.lng), (b.lat, b.lng)],
                )
                if (legs and leg.departure < legs[-1].arrival) or leg.arrival < leg.departure:
                    invalid = True
                legs.append(leg)
            if invalid or not legs or itinerary["endTime"] < legs[-1].arrival:
                continue
            journey = Journey(
                legs=legs, departure=departure, arrival=itinerary["endTime"], source="live"
            )
            if legs[0].departure < departure:
                # The suggested access walk can start before the requested time.
                # Shift the walk only if every scheduled boarding stays catchable.
                journey.departure = legs[0].departure
                journey = depart_again(journey, departure)
            if journey is not None and allowed(journey, mode):
                choices.append(journey)
        if not choices:
            raise ProviderError("no_route", "No route meets the selected transport preference.")
        return min(choices, key=lambda j: j.arrival)
    except (KeyError, TypeError, ValueError, ValidationError) as exc:
        raise ProviderError(
            "invalid_response", "The route provider returned an unexpected itinerary."
        ) from exc


class OneMap:
    def __init__(self, config: Settings, network: Network):
        self.config = config
        self.network = network
        self._token = ""
        self._expires = 0
        self._token_lock = asyncio.Lock()
        self._reads = OrderedDict()
        self._pending = {}

    async def _cached_read(self, key, ttl, loader):
        hit = self._reads.get(key)
        if hit and hit[0] > now_ms():
            self._reads.move_to_end(key)
            return hit[1]

        async def load():
            try:
                value = await loader()
                self._reads[key] = (now_ms() + ttl, value)
                self._reads.move_to_end(key)
                if len(self._reads) > 256:
                    self._reads.popitem(last=False)
                return value
            finally:
                self._pending.pop(key, None)

        if key not in self._pending:
            self._pending[key] = asyncio.create_task(load())
            self._pending[key].add_done_callback(lambda t: None if t.cancelled() else t.exception())
        return await asyncio.shield(self._pending[key])

    async def token(self, deadline: int) -> str:
        if self.config.token:
            return self.config.token
        if not self.config.email or not self.config.password:
            raise ProviderError(
                "not_configured",
                "Live routing needs OneMap credentials.",
            )
        async with self._token_lock:
            if self._token and self._expires > now_ms():
                return self._token
            raw = await self.network.json(
                "onemap",
                "https://www.onemap.gov.sg/api/auth/post/getToken",
                deadline,
                method="POST",
                json={"email": self.config.email, "password": self.config.password},
            )
            if not raw.get("access_token"):
                raise ProviderError("unauthorized", "OneMap authentication failed.")
            self._token = raw["access_token"]
            self._expires = min(
                now_ms() + 1800000,
                int(raw.get("expiry_timestamp", (now_ms() + 1800000) / 1000)) * 1000 - 60000,
            )
            return self._token

    def remember_route(self, origin, destination, mode, journey, *, improved=False):
        key = ("schedule", origin.lat, origin.lng, destination.lat, destination.lng, mode)
        expires = now_ms() + 30000
        if improved:
            previous = self._reads.get(key)
            if previous and previous[0] > now_ms():
                usable = depart_again(previous[1], journey.departure)
                if usable and usable.arrival <= journey.arrival:
                    return
        self._reads[key] = (expires, journey)
        self._reads.move_to_end(key)
        if len(self._reads) > 256:
            self._reads.popitem(last=False)

    async def route(
        self, origin: Point, destination: Point, mode: Mode, departure: int, deadline: int
    ) -> Journey:
        # Parsed schedules may include endpoint names and enriched Machine objects.
        # Raw OneMap geometry and timetables remain reusable across searches.
        cache_schedule = mode != "walk" and not any(
            isinstance(p, Machine) and p.capacity.basis == "website" for p in (origin, destination)
        )
        if cache_schedule:
            hit = self._reads.get(
                ("schedule", origin.lat, origin.lng, destination.lat, destination.lng, mode)
            )
            if hit and hit[0] > now_ms():
                usable = depart_again(hit[1], departure)
                if usable:
                    return usable
        token = await self.token(deadline)
        # OneMap accepts whole seconds. Round up so its earliest leg is catchable.
        sg = datetime.fromtimestamp((departure + 999) // 1000, UTC) + timedelta(hours=8)
        params = {
            "start": f"{origin.lat},{origin.lng}",
            "end": f"{destination.lat},{destination.lng}",
            "routeType": "walk" if mode == "walk" else "pt",
            "mode": "transit" if mode in ("mixed", "walk") else mode,
            "date": sg.strftime("%m-%d-%Y"),
            "time": sg.strftime("%H:%M:%S"),
            "numItineraries": "3",
        }
        key = (
            "route",
            hashlib.sha256(f"{params['start']}|{params['end']}".encode()).digest(),
            mode,
            None if mode == "walk" else (params["date"], params["time"]),
        )
        raw = await self._cached_read(
            key,
            300000 if mode == "walk" else 30000,
            lambda: self.network.json(
                "onemap",
                "https://www.onemap.gov.sg/api/public/routingsvc/route",
                deadline,
                params=params,
                headers={"Authorization": token},
            ),
        )
        journey = parse_route(raw, origin, destination, mode, departure)
        if cache_schedule:
            self.remember_route(origin, destination, mode, journey)
        return journey

    async def search(self, query: str) -> list[Point]:
        query = query.strip()
        return await self._cached_read(
            ("search", hashlib.sha256(query.casefold().encode()).digest()),
            300000,
            lambda: self._search(query),
        )

    async def _search(self, query: str) -> list[Point]:
        deadline = now_ms() + 20000
        token = await self.token(deadline)
        raw = await self.network.json(
            "onemap",
            "https://www.onemap.gov.sg/api/common/elastic/search",
            deadline,
            params={"searchVal": query, "returnGeom": "Y", "getAddrDetails": "Y", "pageNum": "1"},
            headers={"Authorization": token},
        )
        try:
            return [
                Point(
                    lat=float(r["LATITUDE"]), lng=float(r["LONGITUDE"]), name=r["SEARCHVAL"][:200]
                )
                for r in raw["results"][:6]
            ]
        except (KeyError, TypeError, ValueError) as exc:
            raise ProviderError(
                "invalid_response", "Address search returned an unexpected response."
            ) from exc

    async def nearby_postal(self, point: Point) -> str:
        return await self._cached_read(
            ("postal", point.lat, point.lng), 300000, lambda: self._postal(point)
        )

    async def _postal(self, point: Point) -> str:
        deadline = now_ms() + 20000
        token = await self.token(deadline)
        raw = await self.network.json(
            "onemap",
            "https://www.onemap.gov.sg/api/public/revgeocode",
            deadline,
            params={"location": f"{point.lat},{point.lng}", "buffer": "500", "addressType": "All"},
            headers={"Authorization": token},
        )
        try:
            for address in raw["GeocodeInfo"]:
                postal = str(address.get("POSTALCODE", ""))
                if re.fullmatch(r"\d{6}", postal):
                    return postal
        except (TypeError, KeyError):
            pass
        raise ProviderError(
            "no_route", "No nearby postal address was found for the machine search."
        )


class MachineFeed(BaseModel):
    machines: list[Machine] = Field(max_length=5000)


def parse_machines(raw: dict, fetched_at: int) -> list[Machine]:
    try:
        feed = MachineFeed.model_validate(raw)
    except ValidationError as exc:
        raise ProviderError(
            "invalid_response", "The machine feed does not match the validated format."
        ) from exc
    ids = set()
    for machine in feed.machines:
        if machine.id in ids:
            raise ProviderError("invalid_response", "Duplicate machine identifiers in the feed.")
        ids.add(machine.id)
        machine.source = "live"
        # Only the rendered-website collector may attest to a website check.
        # A configured telemetry feed still requires its original source age.
        for observation in (machine.operating, machine.capacity):
            observation.fetched_at = fetched_at
            observation.basis = "telemetry"
            observation.website_checked_at = None
    return feed.machines


class Machines:
    def __init__(self, config: Settings, store: Store, network: Network):
        self.config, self.store, self.network = config, store, network

    async def get(self, *, fresh=False) -> list[Machine]:
        if not self.config.feed_url:
            raise ProviderError(
                "not_configured",
                "Live machine availability is not connected yet. Ordinary routes work; return recommendations need a verified BCRS feed.",
            )
        if urlparse(self.config.feed_url).scheme != "https":
            raise ProviderError("not_configured", "The configured machine feed must use HTTPS.")
        key = "live:machines:" + hashlib.sha256(self.config.feed_url.encode()).hexdigest()

        async def fetch():
            headers = (
                {"Authorization": f"Bearer {self.config.feed_token}"}
                if self.config.feed_token
                else {}
            )
            raw = await self.network.json("bcrs", self.config.feed_url, headers=headers)
            machines = parse_machines(raw, now_ms())
            # Partial snapshots must not erase known locations. Retention is per
            # machine so frequently seen IDs cannot keep absent ones indefinitely.
            now = now_ms()
            metadata_key = key + ":metadata"
            metadata = {
                identifier: entry
                for identifier, entry in (self.store.get(metadata_key) or {}).items()
                if entry["last_seen"] > now - 86400000
            }
            for machine in machines:
                metadata[machine.id] = {
                    "machine": machine.model_dump(exclude={"operating", "capacity"}),
                    "last_seen": now,
                }
            self.store.set(metadata_key, metadata, now + 86400000)
            # Only this snapshot's observations can participate in eligibility.
            return [m.model_dump() for m in machines]

        data = await fetch() if fresh else await cached(self.store, key, 120000, fetch)
        if fresh:
            self.store.set(key, data, now_ms() + 120000)
        return [Machine.model_validate(m) for m in data]
