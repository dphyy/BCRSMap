# Prototype validation

Local checks on 5 December 2026. These results do not establish actual machine availability or real-world journey quality.

## Automated

- All 66 Python rule/provider/planner/API tests pass, using synthetic fixtures and HTTPX mock transports.
- SQLite tests verify request coordination across two database connections, concurrency slots, budgets, shared cooldown and cache-miss deduplication.
- Retry tests cover no 403 retry, 429 cooldown, escalating backoff, attempt accounting and malformed JSON.
- Partial-feed tests preserve known metadata without treating missing observations as current availability. Failed refreshes retain metadata and do not renew status.
- Routing tests cover pedestrian barriers, opening after departure, closing during the return, all modes, return-off behaviour, dwell/onward timing, extra-time limits, excluded-machine fallback, stale operating status, source isolation, and optional rail versus bus stopovers.
- Additional collector tests verify that nearby endpoints share a search, unrelated requests cannot consume provider slots, and a later search failure preserves only completed current cards.
- Website tests cover the three owner-defined labels, unknown labels/hours, daily hours parsing, source/check-time separation, cached-card age, failed collection suppression, request-slot release and shared 429 cooldown. A telemetry feed cannot use website provenance to bypass source-age checks.
- Ruff lint/format and frontend TypeScript, ESLint, Prettier and production build pass.

## Browser and live integration

- Demo Orchard–Raffles journey produced two return options, ordinary comparison and a timed itinerary.
- Unavailable-machine fallback changed the recommendation from the origin-side machine to the destination-side machine.
- Before website integration, live Orchard–Raffles routing returned a OneMap itinerary and an explicit unavailable-BCRS explanation.
- The website-backed live Raffles Hall–UTown walking journey subsequently returned a real UTown machine stop: about 10 minutes ordinary, 13 with the return allowance, +3 minutes and no extra boarding. The itinerary showed website provenance and unknown operator update time. Refresh succeeded. See FEASIBILITY.md for the recorded scope.
- Live address lookup initially failed without authorization; adding the existing OneMap token fixed it. A regression test verifies that search sends authorization through the shared request controls.
- Editing an address disables planning until a result is selected. Arrow Down and Enter select a result. The help dialog takes focus and Escape closes it.
- Desktop and 390-pixel mobile layouts were inspected; the mobile document had no horizontal overflow.
- Map tiles and route geometry rendered. No browser-console error appeared in the inspected session.

GitHub Actions passed for the preceding milestone `343fe42`: [workflow result](https://github.com/dphyy/BCRSMap/actions/runs/47382610922). Website milestone `f584f13` also [passed CI](https://github.com/dphyy/BCRSMap/actions/runs/47389549495).

## Official finder comparison

At approximately 01:43–01:46 Singapore time on 5 December, three finder cards/detail dialogs were compared against the earlier 01:28 collected snapshot. Names, addresses, operating labels and hours matched:

| Machine | Postal code | Label | Published daily hours |
| --- | --- | --- | --- |
| NUS UTown Level 1 main walkway | 138600 | In Operation | 24 hours |
| Sheng Siong Blk 420A Clementi Ave 1 | 121420 | In Operation | 24 hours |
| Singapore Polytechnic T11A | 139651 | In Operation | 08:00–23:00 |

This is a comparison at separate times, not proof of telemetry age or physical availability. Cold Storage West Coast Plaza changed from the earlier collected In Operation label to Filling Fast in the later browser view, reinforcing the need to expire cached labels. Full and Filling Fast labels were also visible on other official cards; rule tests exclude them.

Later collector attempts hit search timeouts. The app retained the ten-minute ordinary route and showed an explicit availability-check failure. The collector now isolates provider requests, allows a longer initial search within the existing outer deadline, shares overlapping endpoint searches and preserves completed current cards when a later search stalls. At approximately 01:48, the revised collector again returned the live 13-minute UTown return journey (+3 minutes versus the ordinary route). Website latency remains an external dependency. The UI now treats the latest label as current and shows check age without requiring a separate operator timestamp; zero-duration, zero-distance walking connectors are omitted from the itinerary.

## Remaining release checks

- Extend live verification to real transit return journeys and repeated checks at different times. A supported feed with original source age and material-specific capacity remains preferable if available; website labels do not expose those fields.
- Complete the ten-trip personal pilot and real return attempts from BUILD_PLAN.md. No physical journey has been performed by this agent.
- Validate actual station exits, pedestrian barriers, transfer behaviour and fare implications before relying on intermediate stopovers.
- Confirm effective OneMap account quotas and storage rights. Persistent address/route caching remains disabled.
- Confirm provider access from the deployed Render service. The container smoke test checks owner authentication, SQLite writes and browser startup.
- Browser automation was a manual acceptance pass, not an unattended browser test suite. Offline installation and geolocation permission behaviour still need testing on the owner's phone.

## Recovery

Stop the Python process with Ctrl-C. To reset the disposable application cache, stop Python and move `data/local/bcrsmap.sqlite` and its `-wal`/`-shm` companions aside together; do not do this while running. Restarting recreates the schema. Keep `.env.local` private and unchanged. Use Git commits to revert code; do not reset shared history. Schema changes should include forward migrations and backup instructions before storing irreplaceable data.

## Live planner update, 5 December 2026

On a journey to Kent Ridge, the ordinary route and three return options were evaluated at the same departure time. The fastest ordinary itinerary found in the final check transferred at Jurong East and Buona Vista. The return choices added about six minutes. With recent finder areas available, the search took 7.09 seconds and an immediate repeat took 2.01 seconds. Earlier searches requiring a fresh finder visit took about 31 seconds. The nearest-machine query reused the area and walking results and returned a nearby machine. These timings describe individual local requests.

A City Hall–Changi Village search combined the East West Line and bus 19 at Tampines. The app returned three Tampines One machines during the transfer with the same estimated arrival time as the ordinary route. Tests cover both transfer directions and a missed boarding in the timetable comparison.

A browser check at 390 pixels wide confirmed that the map and planner stack vertically without horizontal overflow. A named familiar route persisted across reload and could be removed. Desktop map checks showed a Bus 167 label and a red NS label. All 72 Python tests passed along with the frontend checks and production build.

## Render Free nearest-machine search

On 5 December 2026 the hosted nearest-machine endpoint returned HTTP 503 for a nearby-machine search even though the official finder listed nearby machines. After updating the collector and its time limits, authenticated searches on the Render deployment returned walking routes in both areas checked:

- The first search returned three machines (38.4 seconds including address lookup).
- The second search returned a machine at the starting point (38.0 seconds including address lookup).

Those results and timings describe individual live checks. Results depend on the current finder labels, opening hours and walking routes.
