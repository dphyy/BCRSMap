"""Read public, rendered Return Right cards without inventing telemetry timestamps."""

import asyncio
import hashlib
import logging
import os
import re
import secrets
from collections import Counter
from urllib.parse import urlparse

from playwright.async_api import Error as BrowserError
from playwright.async_api import async_playwright

from .config import ROOT
from .models import Hours, Machine, Observation, Point, ProviderError, WeeklyHours, distance, now_ms
from .network import cached, check_provider_limit, provider_limits, retry_delay
from .providers import OneMap
from .storage import Store

FINDER = "https://returnright.sg/p/find-my-nearest-rvm"
logger = logging.getLogger(__name__)


def website_state(label: str) -> str:
    return {
        "in operation": "available",
        "filling fast": "filling_fast",
        "bin full": "full",
    }.get(" ".join(label.casefold().split()), "unknown")


def website_hours(text: str) -> Hours | WeeklyHours | str:
    value = " ".join(text.casefold().replace("–", "-").split())
    if not value:
        return "unlisted"
    daily = daily_hours(re.sub(r"^mon\s*-\s*sun\s*:\s*", "", value))
    if daily != "unknown":
        return daily

    weekdays = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    days = {}
    holiday = None
    for clause in re.split(r"[,;]", value):
        match = re.fullmatch(r"\s*([a-z &-]+):\s*(.+)", clause)
        if not match:
            return "unknown"
        window = daily_hours(match[2])
        if window == "unknown" or isinstance(window, Hours) and window.close <= window.open:
            return "unknown"
        for group in match[1].split("&"):
            group = group.strip()
            if group == "ph":
                if holiday is not None:
                    return "unknown"
                holiday = window
                continue
            bounds = [part.strip() for part in group.split("-")]
            if len(bounds) > 2 or any(day not in weekdays for day in bounds):
                return "unknown"
            start, end = weekdays.index(bounds[0]), weekdays.index(bounds[-1])
            for offset in range((end - start) % 7 + 1):
                day = (start + offset) % 7
                if day in days:
                    return "unknown"
                days[day] = window
    if not days:
        return "unknown"
    return WeeklyHours(days=[days.get(i) for i in range(7)], holiday=holiday)


def daily_hours(value: str) -> Hours | str:
    if value in {"24 hrs", "24 hours", "24 hr", "24/7"}:
        return "always"
    match = re.fullmatch(r"(\d{1,2}:\d{2}\s*(?:am|pm)?)\s*-\s*(\d{1,2}:\d{2}\s*(?:am|pm)?)", value)
    if not match:
        return "unknown"

    def minute(raw):
        parsed = re.fullmatch(r"(\d{1,2}):(\d{2})\s*(am|pm)?", raw)
        hour, mins = int(parsed[1]), int(parsed[2])
        suffix = parsed[3]
        if mins >= 60 or (suffix and not 1 <= hour <= 12) or (not suffix and hour > 23):
            raise ValueError("Invalid time")
        if suffix:
            hour = hour % 12 + (12 if suffix == "pm" else 0)
        return hour * 60 + mins

    try:
        return Hours(open=minute(match[1]), close=minute(match[2]))
    except ValueError:
        return "unknown"


def machine_from_card(card: dict, point: Point, *, address_estimate=True) -> Machine:
    state = website_state(card["status"])
    checked = card["checked_at"]
    common = {"basis": "website", "website_checked_at": checked, "fetched_at": checked}
    return Machine(
        id="website-"
        + hashlib.sha256((card["name"] + "\n" + card["address"]).encode()).hexdigest()[:20],
        name=card["name"],
        lat=point.lat,
        lng=point.lng,
        address=card["address"],
        access=card.get("access", "")
        or "Use the website's address and on-site signs to find the machine.",
        hours=website_hours(card.get("hours", "")),
        operating=Observation(status="available" if state != "unknown" else "unknown", **common),
        capacity=Observation(status=state, **common),
        source="live",
        status_label=card["status"],
        location_basis="address" if address_estimate else "machine",
    )


def area_key(postal: str) -> str:
    return "finder-area-v3:" + hashlib.sha256(postal.encode()).hexdigest()


def label_key(card):
    return (
        "finder-label:"
        + hashlib.sha256((card["name"] + "\n" + card["address"]).encode()).hexdigest()
    )


CARD_LIST = r"""elements => elements.slice(0, 10).map(el => ({
    name: el.querySelector('h5')?.innerText.trim() || '',
    address: el.querySelector('p')?.innerText.trim() || '',
    status: el.querySelector('.badge')?.innerText.trim() || '',
    access: (el.querySelector('small')?.innerText || '').replace(/^Note:\s*/i, '').trim()
}))"""


async def successful_rows(response):
    if not response or not response.ok:
        return None
    try:
        body = await response.json()
    except (ValueError, BrowserError):
        return None
    if isinstance(body, dict) and body.get("status") == "ok" and isinstance(body.get("data"), list):
        return body["data"]
    return None


def bin_level(row):
    value = row.get("threshold_level") if isinstance(row, dict) else None
    if type(value) not in (int, float, str):
        return None
    try:
        number = float(value)
    except (ValueError, OverflowError):
        return None
    return number if 0 <= number <= 100 else None


def usable_bin_readings(rows):
    return bool(rows) and all(bin_level(row) is not None for row in rows)


def match_locations(cards, rows):
    matches = {}
    for card in cards:
        postals = re.findall(r"\b\d{6}\b", card["address"])
        if not postals:
            continue
        # innerText collapses the whitespace in HTML headings. Preserve the
        # full name and postal code so distinct machines in a mall stay separate.
        name = " ".join(card["name"].split()).casefold()
        possible = [
            r
            for r in rows
            if isinstance(r, dict)
            and isinstance(r.get("locationName"), str)
            and " ".join(r["locationName"].split()).casefold() == name
            and str(r.get("postalCode", "")).strip() in {postals[-1], str(int(postals[-1]))}
            and str(r.get("id", "")).isascii()
            and str(r.get("id", "")).isdecimal()
        ]
        if len(possible) == 1:
            matches[(card["name"], card["address"])] = possible[0]
    return matches


class WebsiteMachines:
    def __init__(self, store: Store, maps: OneMap):
        self.store, self.maps = store, maps
        self.pending = {}

    def _release(self, request):
        entry = self.pending.pop(request, None)
        if entry:
            self.store.release(entry[0], entry[1])
        return entry

    def _response(self, response):
        entry = self._release(response.request)
        if not entry:
            return
        provider, _lease, failed_key = entry
        if response.status in {401, 403}:
            self.store.set(failed_key, True, now_ms() + 30000)
        if response.status == 429:
            delay = retry_delay(response.headers.get("retry-after"), now_ms())
            self.store.cooldown(provider, now_ms() + delay)

    async def _guard(self, route):
        """Share API request budgets with HTTP adapters, including browser retries."""
        request = route.request
        if request.resource_type in {"image", "font", "media"}:
            await route.abort()
            return
        if request.resource_type not in {"xhr", "fetch"}:
            await route.continue_()
            return
        host = urlparse(request.url).hostname or ""
        if host == "onemap.gov.sg" or host.endswith(".onemap.gov.sg"):
            provider = "onemap"
        elif any(
            host == domain or host.endswith("." + domain)
            for domain in ("returnright.sg", "bcrs.sg")
        ):
            provider = "bcrs"
        else:
            # Advertising/analytics must not occupy a machine API slot or send
            # search activity to unrelated services in the collector browser.
            await route.abort()
            return
        interval, concurrency, budget = provider_limits(provider)
        failed_key = "website-denied:" + hashlib.sha256(request.url.encode()).hexdigest()
        deadline = now_ms() + 20000
        lease = 0.0
        acquired = False
        try:
            while now_ms() < deadline:
                try:
                    check_provider_limit(self.store, provider, now_ms())
                except ProviderError:
                    await route.abort()
                    return
                if self.store.get(failed_key):
                    await route.abort()
                    return
                # Waiting for a slot must not use up its lifetime.
                lease = now_ms() + 15000 + secrets.randbelow(1000) / 1000
                if self.store.acquire(provider, interval, concurrency, budget, now_ms(), lease):
                    acquired = True
                    break
                await asyncio.sleep(0.1)
            if not acquired:
                await route.abort()
                return
            self.pending[request] = (provider, lease, failed_key)
            # Finish interception immediately; response events release the slot.
            await route.continue_()
        except (BrowserError, TimeoutError):
            if acquired:
                self._release(request)

    async def _read_area(self, page, query):
        # The finder paints "In Operation" from the location's running state,
        # then updates the badge after a separate bin check for that machine.
        bin_requests = {}
        visible_ids = set()
        selection_ready = asyncio.Event()
        requests_seen = asyncio.Event()

        async def visible_bins_only(route):
            await selection_ready.wait()
            identifier = urlparse(route.request.url).path.split("/")[-2]
            if identifier in visible_ids:
                bin_requests[identifier] = route.request
                if visible_ids <= bin_requests.keys():
                    requests_seen.set()
                await route.fallback()  # The shared provider limiter still applies.
            else:
                await route.abort()

        await page.route(
            "https://returnright.sg/px-api/locations/rvms/*/bin-status*", visible_bins_only
        )
        try:
            response = await page.goto(FINDER, wait_until="domcontentloaded", timeout=15000)
            if response and not response.ok:
                raise ProviderError("unavailable", "The official finder could not be opened.")
            frame = page.frame_locator('iframe[src*="/px/"]')
            search = frame.get_by_role("textbox")
            await search.fill(query, timeout=12000)
            async with page.expect_response(
                lambda r: r.url.split("?")[0] == "https://returnright.sg/px-api/locations/nearby",
                timeout=16000,
            ) as pending:
                await search.press("Enter")
            nearby = await pending.value
            rows = await successful_rows(nearby)
            if rows is None:
                raise ProviderError("unavailable", "The finder could not confirm nearby locations.")
            if not rows:
                return []

            items = frame.locator("li.rvm-list-item")
            await items.first.wait_for(state="visible", timeout=5000)
            initial = await items.evaluate_all(CARD_LIST)
            matched = match_locations(initial, rows)
            visible_ids.update(str(row["id"]) for row in matched.values())
            selection_ready.set()
            # The finder updates the list after its parallel bin requests settle.
            # A quiet page alone is insufficient: validate the exact response for
            # each card as well, including failed, aborted and missing responses.
            if visible_ids:
                # On a warm/idle page Playwright can report networkidle before
                # the finder has dispatched its asynchronous bin requests.
                try:
                    await asyncio.wait_for(requests_seen.wait(), timeout=4)
                except TimeoutError:
                    pass  # Some locations might never issue a bin request.
            readings_by_id = {}
            outcomes = Counter()
            for identifier, request in list(bin_requests.items()):
                response = await request.response()
                outcomes[response.status if response else "failed"] += 1
                readings_by_id[identifier] = await successful_rows(response)
            # The surrounding CMS page can keep loading after the map has
            # finished. Only the iframe that owns the badges must settle.
            search_handle = await search.element_handle()
            finder_frame = await search_handle.owner_frame() if search_handle else None
            if finder_frame is None:
                raise ProviderError(
                    "unavailable", "The official machine finder closed during the check."
                )
            await finder_frame.wait_for_load_state("networkidle", timeout=12000)
            settled = await items.evaluate_all(CARD_LIST)
            checked = now_ms()
            cards = []
            verified = 0
            for card in settled:
                location = matched.get((card["name"], card["address"]))
                readings = readings_by_id.get(str(location["id"])) if location else None
                valid = usable_bin_readings(readings)
                if valid:
                    verified += 1
                if website_state(card["status"]) == "available" and (
                    not valid or any(bin_level(r) == 100 for r in readings)
                ):
                    # A missing check or a full compartment contradicts a positive badge.
                    card["status"] = "Unknown"
                self.store.set(
                    label_key(card),
                    {"status": card["status"], "checked_at": checked},
                    checked + 120000,
                )
                if valid and website_state(card["status"]) == "available":
                    cards.append(
                        {
                            **card,
                            "checked_at": checked,
                            "hours": location.get("rvmOpeningHours") or "",
                            "lat": location.get("latitude"),
                            "lng": location.get("longitude"),
                        }
                    )
            if not verified and any(website_state(c["status"]) == "unknown" for c in settled):
                logger.warning(
                    "Finder verification failed: cards=%d matched=%d bin_responses=%s",
                    len(settled),
                    len(matched),
                    dict(outcomes),
                )
                if not matched:
                    detail = "The listed machines could not be matched to their locations."
                elif not bin_requests:
                    detail = "The finder did not send bin checks for the listed machines."
                elif 429 in outcomes:
                    detail = "The finder is limiting bin checks. Try again later."
                elif 403 in outcomes or 401 in outcomes:
                    detail = "The finder denied this server’s bin checks."
                elif 200 in outcomes:
                    detail = "The finder supplied no usable bin readings."
                else:
                    detail = "The finder’s bin checks did not complete."
                raise ProviderError(
                    "unavailable", f"Return Right could not confirm availability. {detail}"
                )
            return cards
        finally:
            selection_ready.set()

    async def _collect(self, queries: list[str]) -> list[dict]:
        for provider in ("bcrs", "onemap"):
            check_provider_limit(self.store, provider, now_ms())
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(ROOT / "data/local/browsers"))
        owner = secrets.token_hex(16)
        if not self.store.claim("website-browser", owner, now_ms() + 70000, now_ms()):
            raise ProviderError(
                "busy", "Another machine search is running. Please try again shortly."
            )
        # Include browser startup in the collection budget. Leave time for
        # Chromium to exit and the planner to use already verified areas.
        loop = asyncio.get_running_loop()
        stop_at = loop.time() + (44 if len(queries) == 1 else 54)
        stage = "browser startup"
        try:
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(headless=True)
                try:
                    context = await browser.new_context()
                    context.on("response", self._response)
                    context.on("requestfailed", self._release)
                    await context.route("**/*", self._guard)
                    cards = []
                    completed_areas = 0
                    last_error = None
                    try:
                        async with asyncio.timeout_at(stop_at):
                            for query in queries:
                                if completed_areas and stop_at - loop.time() < 12:
                                    break
                                for provider in ("bcrs", "onemap"):
                                    check_provider_limit(self.store, provider, now_ms())
                                stage = "waiting for confirmed machine labels"
                                page = await context.new_page()
                                try:
                                    completed = await self._read_area(page, query)
                                except (BrowserError, ProviderError) as exc:
                                    last_error = exc
                                    continue
                                finally:
                                    await page.close()
                                cards.extend(completed)
                                completed_areas += 1
                                expires = (
                                    min((c["checked_at"] for c in completed), default=now_ms())
                                    + 120000
                                )
                                self.store.set(area_key(query), completed, expires)
                    except (TimeoutError, BrowserError, ProviderError) as exc:
                        last_error = exc
                    if last_error and not completed_areas:
                        for provider in ("bcrs", "onemap"):
                            check_provider_limit(self.store, provider, now_ms())
                        raise last_error
                    if not cards and completed_areas < len(queries):
                        raise ProviderError(
                            "unavailable", "Some machine search areas could not be checked."
                        )
                    return cards
                finally:
                    await browser.close()
                    for pending in list(self.pending):
                        self._release(pending)
        except BrowserError as exc:
            reason = "certificate validation" if "ERR_CERT" in str(exc) else type(exc).__name__
            logger.warning("Website collection failed at %s (%s)", stage, reason)
            raise ProviderError(
                "unavailable",
                "The official finder could not be read right now. Machine availability was not refreshed.",
            ) from exc
        finally:
            self.store.unclaim("website-browser", owner)

    def label_allows(self, machine: Machine) -> bool:
        # Another finder lookup can see a full bin while walking directions load.
        latest = self.store.get(label_key({"name": machine.name, "address": machine.address}))
        return (
            not latest
            or latest["checked_at"] < machine.capacity.website_checked_at
            or website_state(latest["status"]) == "available"
        )

    async def get(self, points: list[Point], *, fresh=False) -> list[Machine]:
        try:
            async with asyncio.timeout(55 if len(points) == 1 else 67):
                return await self._get(points, fresh=fresh)
        except TimeoutError as exc:
            raise ProviderError(
                "deadline",
                "The machine status check timed out. Please try again.",
            ) from exc

    async def _get(self, points: list[Point], *, fresh=False) -> list[Machine]:
        # Distinct nearby endpoints can belong to different finder lists. Resolve
        # both postals, then share identical searches and nearby transfer points.
        search_points = []
        for index, point in enumerate(points):
            radius = 0 if index < 2 else 250
            if not any(distance(point, existing) <= radius for existing in search_points):
                search_points.append(point)

        postals = await asyncio.gather(
            *(self.maps.nearby_postal(p) for p in search_points), return_exceptions=True
        )
        queries = []
        for postal in postals:
            if isinstance(postal, ProviderError):
                continue
            if isinstance(postal, BaseException):
                raise postal
            if postal not in queries:
                queries.append(postal)
        if not queries:
            for error in postals:
                if isinstance(error, ProviderError) and error.code != "no_route":
                    raise error
            raise ProviderError(
                "no_route", "No nearby postal address was found for the machine search."
            )

        async def load_areas():
            cards = []
            missing = []
            for query in queries:
                area = self.store.get(area_key(query))
                if area is None:
                    missing.append(query)
                else:
                    cards.extend(area)
            if missing:
                try:
                    cards.extend(await self._collect(missing))
                except (ProviderError, TimeoutError):
                    # An area is saved only after its bin checks finish. Recover
                    # those results if a subsequent area or browser shutdown fails.
                    finished = [self.store.get(area_key(q)) for q in missing]
                    if not cards and not any(finished) and any(area is None for area in finished):
                        raise
                    cards.extend(card for area in finished if area for card in area)
            return cards

        # Key the combined snapshot by the requested areas even if only one of
        # them completed. Repeating that search should not trigger a new browser.
        key = "website-cards-v3:" + hashlib.sha256("\n".join(sorted(queries)).encode()).hexdigest()
        if fresh:
            # An explicit nearest search must observe the finder again, even if
            # a previous journey already cached this postal area's candidates.
            cards = await self._collect(queries)
        else:
            # A nearest search may have refreshed one area since a combined
            # result (or its failure) was cached. Read those observations first.
            current = [self.store.get(area_key(q)) for q in queries]
            known_cards = [card for area in current if area for card in area]
            if all(area is not None for area in current):
                cards = known_cards
            else:
                try:
                    cards = await cached(
                        self.store,
                        key,
                        120000,
                        load_areas,
                        now_ms() + 67000,
                        valid_until=lambda rows: (
                            min((r["checked_at"] for r in rows), default=now_ms()) + 120000
                            if all(self.store.get(area_key(q)) is not None for q in queries)
                            else now_ms() + 10000
                        ),
                    )
                except (ProviderError, TimeoutError):
                    if not known_cards:
                        raise
                    cards = []
                cards = [*cards, *known_cards]
        location_errors = []
        result = {}
        semaphore = asyncio.Semaphore(2)

        async def locate(card):
            latest = self.store.get(label_key(card))
            if (
                latest
                and latest["checked_at"] >= card["checked_at"]
                and website_state(latest["status"]) != "available"
            ):
                return
            if (
                website_state(card["status"]) != "available"
                or website_hours(card.get("hours", "")) == "unknown"
            ):
                return
            # Two machines at the same block can have different entrances and statuses.
            try:
                point = Point(name=card["name"], lat=card.get("lat"), lng=card.get("lng"))
            except ValueError:
                postals = re.findall(r"\b\d{6}\b", card["address"])
                if not postals:
                    return
                try:
                    async with semaphore:
                        matches = await self.maps.search(postals[-1])
                except ProviderError as exc:
                    location_errors.append(exc)
                    return
                if not matches:
                    return
                machine = machine_from_card(card, matches[0])
            else:
                machine = machine_from_card(card, point, address_estimate=False)
            result[machine.id] = machine

        unique = {
            (card["name"], card["address"]): card
            for card in sorted(cards, key=lambda card: card["checked_at"])
        }
        await asyncio.gather(*(locate(card) for card in unique.values()))
        if not result and location_errors:
            raise location_errors[0]
        return list(result.values())
