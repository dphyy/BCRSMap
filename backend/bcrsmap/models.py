from __future__ import annotations

import math
import time
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

Mode = Literal["mixed", "rail", "bus", "walk"]
Source = Literal["demo", "live"]
State = Literal["available", "filling_fast", "full", "faulty", "unknown"]


def now_ms() -> int:
    return int(time.time() * 1000)


class Model(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="ignore")


class Point(Model):
    lat: float = Field(ge=1.15, le=1.48, allow_inf_nan=False)
    lng: float = Field(ge=103.59, le=104.1, allow_inf_nan=False)
    name: str = Field(min_length=1, max_length=200)


class Observation(Model):
    status: State
    fill_percent: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    source_updated_at: int | None = None
    fetched_at: int = 0
    basis: Literal["telemetry", "website"] = "telemetry"
    website_checked_at: int | None = None


class Hours(Model):
    open: int = Field(ge=0, le=1439)
    close: int = Field(ge=0, le=1439)


class WeeklyHours(Model):
    days: list[Hours | Literal["always"] | None] = Field(min_length=7, max_length=7)
    holiday: Hours | Literal["always"] | None = None


class Machine(Point):
    id: str = Field(min_length=1, max_length=100)
    address: str = Field(max_length=500)
    access: str = Field(max_length=1000)
    hours: Hours | WeeklyHours | Literal["always", "unlisted", "unknown"]
    operating: Observation
    capacity: Observation
    source: Source = "live"
    status_label: str | None = None
    location_basis: Literal["machine", "address"] = "machine"


class Leg(Model):
    mode: Literal["WALK", "RAIL", "BUS", "RETURN"]
    origin: Point
    destination: Point
    departure: int
    arrival: int
    distance: float = Field(ge=0)
    instruction: str
    path: list[tuple[float, float]]
    line: str | None = None


class Journey(Model):
    legs: list[Leg]
    departure: int
    arrival: int
    source: Source


class PlanRequest(Model):
    origin: Point
    destination: Point
    mode: Mode = "mixed"
    returns: bool = True
    max_extra: int | None = Field(default=None, ge=1, le=60)
    dwell: int | None = Field(default=None, ge=1, le=20)
    detours: Literal["endpoints", "transfers", "rail", "any"] = "transfers"
    departure: int | None = None
    source: Source = "live"
    nearest: bool = False
    excluded: list[str] = Field(default_factory=list, max_length=30)

    @property
    def return_minutes(self) -> int:
        # Flexible searches use the shortest stop offered in the planner.
        return 2 if self.dwell is None else self.dwell


class Option(Journey):
    id: str
    machine: Machine | None = None
    extra_minutes: float = 0
    walk_minutes: float = 0
    extra_boardings: int = 0
    score: float = 0
    reason: str


class NearbyDetail(Model):
    machine: Machine
    reason: Literal["directions_unavailable", "outside_hours", "hours_unknown"]


class Plan(Model):
    baseline: Option | None
    options: list[Option]
    machines: list[Machine]
    notices: list[str]
    rejected: dict[str, int]
    checked_at: int
    source: Source
    availability_error: bool = False
    nearby_details: list[NearbyDetail] = Field(default_factory=list)


class ProviderError(Exception):
    def __init__(self, code: str, message: str, retry_after: int | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retry_after = retry_after


def distance(a: Point, b: Point) -> float:
    r = math.pi / 180
    x = (
        math.sin((b.lat - a.lat) * r / 2) ** 2
        + math.cos(a.lat * r) * math.cos(b.lat * r) * math.sin((b.lng - a.lng) * r / 2) ** 2
    )
    return 6371000 * 2 * math.atan2(math.sqrt(x), math.sqrt(max(0, 1 - x)))


def boardings(journey: Journey) -> int:
    return sum(leg.mode in ("BUS", "RAIL") for leg in journey.legs)


def path_distance(point: Point, path: list[tuple[float, float]]) -> float:
    """Approximate segment distance for shortlisting only; routing verifies access."""
    scale = math.cos(math.radians(point.lat))
    best = math.inf
    for a, b in zip(path, path[1:]):
        ax, ay = (a[1] - point.lng) * scale, a[0] - point.lat
        bx, by = (b[1] - point.lng) * scale, b[0] - point.lat
        dx, dy = bx - ax, by - ay
        length = dx * dx + dy * dy
        t = max(0, min(1, -(ax * dx + ay * dy) / length)) if length else 0
        best = min(best, math.hypot(ax + t * dx, ay + t * dy) * 111195)
    return best


def walking(journey: Journey) -> float:
    return sum((leg.arrival - leg.departure) / 60000 for leg in journey.legs if leg.mode == "WALK")


def fresh(reading: Observation, now: int) -> bool:
    checked = (
        reading.website_checked_at if reading.basis == "website" else reading.source_updated_at
    )
    if checked is None:
        return False
    times = [reading.fetched_at, checked]
    if reading.source_updated_at is not None:
        times.append(reading.source_updated_at)
    return all(-10000 <= now - value <= 120000 for value in times)


def open_throughout(machine: Machine, arrival: int, dwell: int) -> bool:
    if machine.hours == "always":
        return True
    if machine.hours in ("unlisted", "unknown"):
        return False
    minute = (arrival / 60000 + 480) % 1440
    if isinstance(machine.hours, WeeklyHours):
        local = datetime.fromtimestamp(arrival / 1000, timezone(timedelta(hours=8)))
        # Where the finder gives a PH exception, require the visit to fit both
        # schedules since we do not have an official holiday calendar.
        today = machine.hours.days[local.weekday()]
        if today is None:
            return False
        for window in (today, machine.hours.holiday):
            if window is not None and window != "always":
                if not (window.open <= minute < window.close and minute + dwell <= window.close):
                    return False
        if minute + dwell > 1440:
            # A 24-hour day can run into a different schedule after midnight.
            tomorrow = machine.hours.days[(local.weekday() + 1) % 7]
            return tomorrow == "always" or (
                tomorrow is not None
                and tomorrow.open == 0
                and minute + dwell - 1440 <= tomorrow.close
            )
        return True
    length = (machine.hours.close - machine.hours.open) % 1440
    elapsed = (minute - machine.hours.open) % 1440
    return length > 0 and elapsed < length and elapsed + dwell <= length


def availability_reason(machine: Machine, now: int) -> str | None:
    if not fresh(machine.operating, now) or not fresh(machine.capacity, now):
        return "Status is stale or source age is unknown"
    if machine.operating.status != "available":
        return "Machine is not reported operational"
    if machine.capacity.status != "available" or (
        machine.capacity.fill_percent is not None and machine.capacity.fill_percent >= 70
    ):
        return "Machine is full, filling fast or capacity is unknown"
    return None


def eligibility(machine: Machine, now: int, arrival: int, dwell: int) -> str | None:
    reason = availability_reason(machine, now)
    if reason:
        return reason
    if machine.hours == "unlisted" and machine.capacity.basis == "website":
        return None
    if not open_throughout(machine, arrival, dwell):
        return "Access hours do not cover your return"
    return None


def allowed(journey: Journey, mode: Mode) -> bool:
    return all(
        leg.mode in ("WALK", "RETURN")
        or mode == "mixed"
        or (mode == "rail" and leg.mode == "RAIL")
        or (mode == "bus" and leg.mode == "BUS")
        for leg in journey.legs
    )
