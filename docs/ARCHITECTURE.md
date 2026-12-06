# Architecture

Implemented prototype, 5 December 2026. Rate limits are conservative application budgets, not provider-granted quotas.

## Stack

| Layer | Technology | Responsibility |
| --- | --- | --- |
| Backend | Python 3.13, FastAPI, Pydantic, HTTPX, Playwright | Validation, routing, provider calls and eligibility |
| Storage | SQLite with WAL and SQL migrations | Optional feed cache, request budgets, leases and cooldowns |
| Frontend | React, TypeScript, Vite | Search, preferences, itinerary and status displays |
| Map | Leaflet and OneMap tiles | Map rendering, route geometry and pin selection |
| Checks | pytest, Ruff, TypeScript, ESLint, Prettier | Behaviour, types and code consistency |

The backend serves the built frontend on the same origin. Development can use Vite's `/api` proxy. Provider secrets stay in Python. SQLite coordinates limits between processes sharing the same database on one host; it does not coordinate independent machines. Run one backend instance for personal use.

## Journey planning

1. Validate Singapore coordinates, departure now and preferences.
2. Get the baseline in the selected transport mode.
3. Obtain fresh machine observations, shortlisting by endpoint or path proximity.
4. Include candidates near the origin, transfers and destination. Interleave up to ten candidates per journey area and evaluate two at a time until the shortlist or time budget is exhausted. Finding three usable routes leaves other candidates eligible for comparison.
5. Route to the machine and check access hours at arrival before requesting its onward journey. Include the time needed to finish the return.
6. Validate every mode, status age, opening hours, transit interruption and extra-time constraint.
7. With an omitted or null `dwell` (N/A), allow two minutes to return containers and sort eligible journeys by arrival time. Break ties using the usual preference for fewer boardings and an earlier return. With an explicit duration, use that allowance and rank by added minutes, adding 3 per extra boarding and 5 per extra bus boarding plus a small penalty for a late return. The default interruption setting includes existing transfers and excludes extra boardings.
8. Return up to three choices, the baseline and exclusion explanations.

The frontend requests newline-delimited JSON from `POST /api/plan`. When a usable route is ready while others are still being checked, the server emits a preview. A previewWithdrawn event clears a provisional result when another active search disqualifies its machine. The final plan replaces the preview after comparing schedules and checking for invalidations. When the plan is ready immediately, the server can send the final JSON directly. Ordinary JSON clients still receive one response. Identical concurrent searches share one planner task and provider budget.

In nearest-machine results, `options` contains routed choices. `nearbyDetails` contains freshly verified machines whose walk failed or whose access hours could not cover the return or be interpreted. Details include the address and reason. A details-only response has a null baseline. Full, stale, and locally excluded machines stay out of both lists.

For a machine within 1.5 km of an endpoint, a failed direct route to the pin or an extra boarding triggers a walking alternative using the ordinary journey. At the destination the planner checks a walk from the last ride or the destination itself. At the origin it checks the walk back and a catchable onward connection. The walk in each direction is routed independently. If another candidate reveals a faster ordinary journey with fewer boardings, affected endpoint walks are checked again against that journey. If no shortlisted stop works, the planner uses the remaining search time to check walks to the two closest remaining machine pins at each end outside its usual corridor. If transit has no itinerary for a trip of up to 1.5 km, the planner also checks an entirely walking route. Walking access remains permitted in bus/rail modes. Before/after-transit mode rejects both extra boarding and transit on both sides of the return. Optional rail stopovers reject additional bus interruptions. Corridor geometry is only a shortlist: actual walking segments come from the router. Initial waiting is included by measuring from requested departure. Fare impacts and real-time train arrivals are not calculated.

## Eligibility

Telemetry feeds require both source and retrieval timestamps no older than 120 seconds, with at most 10 seconds of future clock skew. A fresh retrieval cannot refresh old telemetry. Website observations instead carry the time the rendered label was checked; the original operator timestamp is unknown. The UI treats the latest checked label as current under the owner’s explicit policy and displays its check time. Only the website collector can create this provenance: feed input cannot opt out of the source-age requirement. Website observations must be checked within 120 seconds. Each new plan reads the finder again. Operating and capacity states must both be `available`; reported fill of 70% or more is excluded as a conservative personal threshold. Both journey modes allow blank website hours with a visible access-hours notice. Unknown or unsupported schedules remain ineligible for planned stopovers. Full, faulty and filling-fast machines do not qualify. Hours must cover arrival through return completion. Daily schedules support overnight windows. Weekly schedules support a single daytime window or 24 hours per listed day in Singapore time. When the finder publishes a public-holiday exception, the visit must fit both the weekday and holiday hours. Days without a published window in a weekly schedule are ineligible.

The website policy follows the owner’s interpretation: `In Operation` means accepting containers; `Filling Fast` and `Bin Full` are excluded. Unknown labels are ineligible; no fill percentage or material-specific guarantee is inferred. Unrecognised or overlapping schedules remain ineligible. Routing uses the matched machine’s finder pin. If the pin is unavailable, OneMap supplies a labelled address estimate.

The configured feed normalizer must establish that all intended materials are supported and combine compartment statuses conservatively. The UI does not collect material types, so a feed with unresolved material support is not suitable for live use.

## Caching and request controls

| Resource | Policy |
| --- | --- |
| Machine observations | Feed cache: 120 seconds, source age checked independently. Finder cards live only in the current search |
| Feed machine metadata | Per-machine 24-hour retention; partial responses preserve absent IDs without reusing their status |
| Failed machine refresh | Feed failures can be suppressed for 30 seconds. Website searches retry subject to request budgets, denied-URL suppression and provider cooldowns |
| OneMap routes and addresses | No persistent cache pending data-storage policy review |
| Identical active journeys | Coalesced in memory within a process |
| Feed/website refresh | Feed misses share a SQLite lease. Website mode runs one browser collection at a time and checks each postal area once per search |
| Auth token from email/password | Memory only, provider expiry with safety margin; at most 30 minutes |

OneMap: starts at most twice per second, two concurrent requests, 300 attempts per UTC day. BCRS API calls: one per second, one concurrent request, 500 attempts per UTC day. The website browser shares those SQLite budgets for its XHR/fetch calls; images, fonts and media are blocked, while page/script/style assets load normally. These are personal defaults shared through `network.py`; adjust only after measuring usage and confirming provider limits. Journey submissions have a separate 100/day budget and two active slots. No background islandwide polling runs. Turning returns off also suppresses the frontend machine-directory request.

Every HTTP adapter attempt, including authentication and retries, consumes budget. Its queue holds at most 30 callers per process, with 10-second attempts and at most two transient retries with jitter. A 429 sets shared `Retry-After` cooldown; repeated adapter throttling increases backoff to five minutes. The browser intercepts API starts, waits at most 20 seconds for a slot, shares 429 cooldowns, and suppresses denied URLs for 30 seconds. The collector validates each matching bin response and waits for the embedded map to settle before reading the badges. Failure never becomes affirmative availability.

A single-point website lookup has a 55-second deadline to accommodate browser startup and rate-limited bin checks on Render Free. A multi-point lookup can use up to 67 seconds. If OneMap returns no catchable baseline for a live transit request, the planner checks the next minute once with the same mode and includes the wait. The planner allows 70 seconds for a nearest-machine search, 45 seconds for an ordinary journey and 85 seconds for a return journey. Demo planning remains capped at 20 seconds. A website failure returns the already-computed baseline with an explicit availability error. Browser searches use nearby postal addresses from OneMap reverse geocoding, inspect up to ten displayed cards per area, starting with the walk to the first boarding stop and then checking changes of transport and the destination. An explicit nearest-machine search requests a fresh observation. Unusable labels and unsupported published schedules are excluded before routing. This bounded endpoint search does not provide islandwide or comprehensive intermediate-stop coverage.

Superseded browser requests are aborted and late responses ignored. Already running server tasks remain bounded by the journey deadline so duplicate callers can share them; server-side disconnect cancellation is a remaining efficiency improvement.

## Data boundaries and deployment

Demo observations and routes are explicitly synthetic; source checks prevent mixing with live responses. Credentials, raw local probes, SQLite files and personal data are ignored by Git. Device storage holds the selected transport mode, saved journeys and temporary exclusions for machines the user reports unavailable. API responses are `no-store`; the service worker caches the static app shell only, never API responses or external tiles.

Local development runs on loopback. The Render Blueprint deploys one Docker service behind HTTPS with HTTP Basic owner login on the Free instance. SQLite uses the container filesystem, so spin-downs, restarts and redeploys reset its counters and observations. The container requires an owner password at startup. Only the health endpoint is public.

The origin and destination each resolve to a postal area, even if they are on opposite sides of the same block. Identical postals share one finder search. Additional transfer points within 250 metres of an existing search point are skipped. A journey checks the origin and destination first, followed by transfers and the first boarding stop. Each area gets its own finder page so results from two searches cannot mix. The collector budgets 44 seconds for one postal area or 54 seconds across several areas, including browser startup. Once one area is complete, it skips starting another with less than 12 seconds left. A failed reverse lookup or machine address lookup leaves other verified pins available. Completed areas remain usable during the same search if a later check fails. Both search modes start a new lookup after the previous request completes. Active plans receive in-memory notifications when a more recent check disqualifies a machine. These notifications share the single Render worker and are discarded as each plan finishes. The UI explains that checks cover a limited endpoint selection. Unrelated third-party XHR/fetch requests are blocked so analytics cannot consume provider slots.
