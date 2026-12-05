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
from playwright.async_api import async_playwright, expect

from .config import ROOT
from .models import Hours, Machine, Observation, Point, ProviderError, distance, now_ms
from .network import cached, retry_delay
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


def website_hours(text: str) -> Hours | str:
    value = " ".join(text.casefold().replace("–", "-").split())
    # Only daily schedules are supported. Never turn unparsed hours into 24/7.
    value = re.sub(r"^mon\s*-\s*sun\s*:\s*", "", value)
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


def machine_from_card(card: dict, point: Point) -> Machine:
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
        location_basis="address",
    )


def area_key(postal: str) -> str:
    return "finder-area-v2:" + hashlib.sha256(postal.encode()).hexdigest()


def label_key(card):
    return (
        "finder-label:"
        + hashlib.sha256((card["name"] + "\n" + card["address"]).encode()).hexdigest()
    )


class WebsiteMachines:
    def __init__(self, store: Store, maps: OneMap):
        self.store, self.maps = store, maps
        self.pending = {}
        self.outcomes = Counter()

    def _release(self, request):
        entry = self.pending.pop(request, None)
        if entry:
            self.store.release(entry[0], entry[1])
        return entry

    def _response(self, response):
        self.outcomes[f"http_{response.status}"] += 1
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
        interval, concurrency, budget = (500, 2, 300) if provider == "onemap" else (1000, 1, 500)
        failed_key = "website-denied:" + hashlib.sha256(request.url.encode()).hexdigest()
        deadline = now_ms() + 12000
        lease = now_ms() + 15000 + secrets.randbelow(1000) / 1000
        acquired = False
        try:
            while now_ms() < deadline:
                if (
                    self.store.get(failed_key)
                    or self.store.state(provider).get("cooldown", 0) > now_ms()
                ):
                    await route.abort()
                    return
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

    async def _collect(self, queries: list[str]) -> list[dict]:
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(ROOT / "data/local/browsers"))
        owner = secrets.token_hex(16)
        if not self.store.claim("website-browser", owner, now_ms() + 45000, now_ms()):
            raise ProviderError(
                "busy", "Another machine search is running. Please try again shortly."
            )
        stage = "browser startup"
        self.outcomes.clear()
        try:
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(headless=True)
                try:
                    context = await browser.new_context()
                    context.on("response", self._response)
                    context.on("requestfailed", self._release)
                    await context.route("**/*", self._guard)
                    cards = []
                    try:
                        # Leave time for geocoding and preserve completed cards if
                        # another endpoint stalls; never reuse an earlier snapshot.
                        async with asyncio.timeout(24):
                            for query in queries:
                                start_index = len(cards)
                                page = await context.new_page()
                                try:
                                    stage = "finder navigation"
                                    response = await page.goto(
                                        FINDER, wait_until="domcontentloaded", timeout=15000
                                    )
                                    if response and response.status in {401, 403, 429}:
                                        raise ProviderError(
                                            "unavailable",
                                            "The official finder is not accepting website access right now.",
                                        )
                                    frame = page.frame_locator('iframe[src*="/px/"]')
                                    search = frame.get_by_role("textbox")
                                    stage = "search control"
                                    await search.wait_for(state="visible", timeout=12000)
                                    # A new page avoids retaining results from a previous failed search.
                                    await search.fill(query)
                                    await search.press("Enter")
                                    stage = "search results"
                                    items = frame.locator("li.rvm-list-item")
                                    try:
                                        # The finder performs several serialized API calls.
                                        # Keep the outer 30s limit, but allow its initial
                                        # search more than the per-request queue deadline.
                                        await items.first.wait_for(state="visible", timeout=20000)
                                    except BrowserError:
                                        logger.warning(
                                            "Website search state: input_disabled=%s cards=%s no_address=%s empty_area=%s",
                                            await search.is_disabled(),
                                            await items.count(),
                                            await frame.get_by_text(
                                                "No results found for this address/postal code.",
                                                exact=True,
                                            ).count(),
                                            await frame.get_by_text(
                                                "No RVMs found in your area", exact=True
                                            ).count(),
                                        )
                                        logger.warning(
                                            "Website request outcomes: %s; pending_hosts=%s",
                                            dict(self.outcomes),
                                            [
                                                urlparse(request.url).hostname
                                                for request in self.pending
                                            ],
                                        )
                                        raise
                                    await expect(search).to_be_enabled(timeout=12000)
                                    if await frame.get_by_text(
                                        "No results found for this address/postal code.", exact=True
                                    ).count():
                                        raise ProviderError(
                                            "no_route",
                                            "The official finder could not locate this address.",
                                        )
                                    records = await items.evaluate_all("""elements => elements.slice(0,10).map(el => ({
                                        name: el.querySelector('h5')?.textContent?.trim() || '',
                                        address: el.querySelector('p')?.textContent?.trim() || '',
                                        status: el.querySelector('.badge')?.textContent?.trim() || '',
                                        text: el.innerText
                                    }))""")
                                    checked = now_ms()
                                    for record in records:
                                        self.store.set(
                                            label_key(record),
                                            {"status": record["status"], "checked_at": checked},
                                            checked + 120000,
                                        )
                                    # Search all ten displayed cards. A machine on the station walk
                                    # may be farther from the search pin than three off-path machines.
                                    for record in [
                                        r
                                        for r in records
                                        if website_state(r["status"]) == "available"
                                    ]:
                                        if not record["name"] or not record["address"]:
                                            continue
                                        record["checked_at"] = checked
                                        note = re.search(
                                            r"Note:\s*(.*?)\s*In Operation",
                                            record.pop("text"),
                                            re.S,
                                        )
                                        record["access"] = note[1].strip() if note else ""
                                        await frame.get_by_role(
                                            "heading", name=record["name"], exact=True
                                        ).click()
                                        stage = "machine details"
                                        dialog = frame.get_by_role("dialog")
                                        await dialog.wait_for(state="visible")
                                        text = await dialog.inner_text()
                                        hours = re.search(
                                            r"Opening Hours:\s*(.*?)\s*(?:Distance:|View on Map)",
                                            text,
                                            re.S,
                                        )
                                        record["hours"] = (
                                            " ".join(hours[1].split()) if hours else ""
                                        )
                                        record["status"] = (
                                            await dialog.locator(".badge").inner_text()
                                        ).strip()
                                        await dialog.get_by_role(
                                            "button", name="", exact=True
                                        ).click()
                                        await dialog.wait_for(state="hidden")
                                        record["checked_at"] = now_ms()
                                        self.store.set(
                                            label_key(record),
                                            {
                                                "status": record["status"],
                                                "checked_at": record["checked_at"],
                                            },
                                            record["checked_at"] + 120000,
                                        )
                                        cards.append(record)
                                    completed = cards[start_index:]
                                    self.store.set(area_key(query), completed, checked + 120000)
                                finally:
                                    await page.close()
                    except (TimeoutError, BrowserError, ProviderError):
                        if not cards:
                            raise
                        logger.warning(
                            "Website collection ended at %s; keeping %s completed cards",
                            stage,
                            len(cards),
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
            async with asyncio.timeout(30):
                return await self._get(points, fresh=fresh)
        except TimeoutError as exc:
            raise ProviderError(
                "deadline",
                "The website check took too long. Your ordinary route is still available.",
            ) from exc

    async def _get(self, points: list[Point], *, fresh=False) -> list[Machine]:
        # Nearby endpoints share a small search area. Avoid fetching substantially
        # overlapping lists twice on short walks; the router still validates access.
        search_points = []
        for point in points:
            if not any(distance(point, existing) < 800 for existing in search_points):
                search_points.append(point)
        queries = list(
            dict.fromkeys(
                await asyncio.gather(*(self.maps.nearby_postal(p) for p in search_points))
            )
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
                except ProviderError:
                    if not cards:
                        raise
            return cards

        # Key the combined snapshot by the requested areas even if only one of
        # them completed. Repeating that search should not trigger a new browser.
        key = "website-cards-v2:" + hashlib.sha256("\n".join(sorted(queries)).encode()).hexdigest()
        if fresh:
            # An explicit nearest search must observe the finder again, even if
            # a previous journey already cached this postal area's candidates.
            cards = await self._collect(queries)
        else:
            cards = await cached(
                self.store,
                key,
                120000,
                load_areas,
                now_ms() + 30000,
                valid_until=lambda rows: (
                    min((r["checked_at"] for r in rows), default=now_ms()) + 120000
                ),
            )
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
            postals = re.findall(r"\b\d{6}\b", card["address"])
            if not postals:
                return
            async with semaphore:
                matches = await self.maps.search(postals[-1])
            if matches:
                machine = machine_from_card(card, matches[0])
                result[machine.id] = machine

        unique = {(card["name"], card["address"]): card for card in cards}
        await asyncio.gather(*(locate(card) for card in unique.values()))
        return list(result.values())
