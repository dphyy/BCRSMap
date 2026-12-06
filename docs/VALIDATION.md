# Prototype validation

Local and hosted checks on 5 December 2026, Singapore time. Live results are snapshots. Physical access and machine capacity on arrival still require an on-site check.

## Finder cache removal

On 6 December 2026, 115 backend tests passed. The upgrade test opened an older populated SQLite database twice and verified that finder records were gone while feed entries, request controls and cooldowns survived. An API test ran overlapping searches for two machines at one postal address. A new full-bin observation withdrew the visible preview for both subscribers to the first search, preserved the other machine and expired when the search ended. A subsequent independent lookup could recommend the first machine again after a fresh operating observation. Other tests covered returns at either endpoint, MRT–bus transfers, partial finder timeouts and OneMap schedule content.

Chromium exercised the production frontend at 390 × 844 and 1280 × 800 using the real planning API with synthetic finder and route providers. Both layouts completed three return journeys (Tampines Mall → Bishan, Bishan → Raffles Hall and Raffles Hall → Tampines Mall) and a nearest-machine search at each origin. The result cards opened, the full machine at the same address stayed out of recommendations and the page fit the viewport.

The table compares the local fixture benchmark immediately before and after cache removal. Each row represents 20 searches. Timings are median / p95 milliseconds and calls are totals for the cohort. The finder stub imposes a 10 ms delay per collection. The updated benchmark exercises the website adapter through that collection boundary. Each collection may make several browser requests in production.

| Search | First visible response, before → after | Completion, before → after | OneMap calls, before → after | Finder lookups, before → after |
| --- | --- | --- | --- | --- |
| First return journey | 51.8/54.1 → 52.4/54.0 | 127.6/133.5 → 127.2/131.9 | 315 → 315 | 20 → 20 |
| Repeat return journey | 10.4/11.3 → 24.1/26.0 | 11.6/12.5 → 25.3/26.9 | 0 → 0 | 0 → 20 |
| First nearest search | 26.9/28.0 → 25.8/27.6 | 38.8/40.5 → 38.1/39.9 | 80 → 80 | 20 → 20 |
| Repeat nearest search | 19.1/19.9 → 19.1/19.7 | 20.2/21.2 → 20.3/21.3 | 0 → 0 | 20 → 20 |

The production cost of a repeat journey now includes another finder visit. Regional results above describe fixture behavior. Earlier live finder observations and timings below are historical.

## Provider terms changes on 6 December 2026

All 112 backend tests passed, including ordinary routing, endpoint and transfer returns, nearest-machine ordering and exclusion of full machines. A separate database upgrade and restart check confirmed that old finder cards are dropped while current status checks and feed entries survive. The frontend passed lint, formatting, TypeScript and the production build. A headless browser rendered the built app at 390 × 844 and 1280 × 800 and verified that the OneMap logo element, linked SLA credit and Open Data Licence notice fit on screen. These checks used fixtures and local assets. They did not collect fresh Return Right data.

## Regional acceptance checks on Render

On 5 December 2026 starting at 20:50 SGT, the hosted planner was exercised with four search locations. Each nearest result below is the first option by routed walking distance. Each return result is the first recommended journey from a successful search. The time difference includes the three-minute return and any change in waiting time.

| Search area | First nearby result | Return journey tested | First return option |
| --- | --- | --- | --- |
| Tampines Mall, 529510 | FairPrice Tampines Mall, 5 m | Tampines Mall to Pasir Ris MRT (EW1), rail only | FairPrice Tampines Mall, +3.2 min, East West Line |
| Jurong Point, 648886 | 689 Jurong West Central 1, 241 m | Jurong Point to Pioneer Polyclinic, bus only | 689 Jurong West Central 1, +0 min, before bus 192 |
| Walking test | Machine at the starting point, 0 m on OneMap’s walking network | Walking only | Machine at the starting point, +3.0 min |
| Plaza Singapura, 238839 | CS Fresh Plaza Singapura, 325 m | Dhoby Ghaut to Bishan MRT, mixed transport | CS Fresh Plaza Singapura, +11.3 min, North South Line |

**Finder comparison.** A separate browser session searched the same four postal codes on the official site. The displayed names, addresses and “In Operation” labels matched the four top recommendations. Additional checks included Century Square in Tampines labelled “Bin Full”, 60 Jurong West Central 3 labelled “Filling Fast” and another machine labelled “Offline”. None appeared in the corresponding successful recommendations. During the checks, 698C Jurong West Central 3 changed from “Filling Fast” to “In Operation”. The later western result matched a second finder check. The website and planner were observed at different times.

**Itinerary checks.** The successful nearby lists were ordered by walking distance. Returned journeys had chronological legs, respected the selected transport mode, stopped at the named machine for three minutes and arrived at or after their ordinary comparison. The address dropdown also passed a delayed-response browser regression check: editing the query immediately removed the previous options. A separate rail search with returns disabled produced an ordinary itinerary without a machine stop. In the walking test, a 0 m walking result means the endpoints snap to the same mapped walking point. That version included the machine address and finder access note in the directions. The terms review on 6 December removed finder notes.

**Failures and regression checks.** The first cold eastern journey kept its baseline but lost return options to a finder timeout. Initial eastern and western nearest lookups also failed. The revised collector reserves time to return completed areas, skips individual search points without postal matches and reports an exhausted application budget directly. A rail-only search initially found no catchable itinerary for the selected departure. The planner now checks the next minute once and includes the wait. At a 390 × 844 viewport, the mobile browser subsequently returned three rail itineraries via Tampines machines. The first card was visible without scrolling, the details opened and the document had no horizontal overflow. A following nearby refresh received HTTP 503. The collector now waits for the embedded map to settle after reading the bin responses, so unrelated traffic on the parent page cannot hold up a completed check. The nearest error view links to the official finder. Unit tests cover partial failures, unambiguous machine matching despite whitespace differences, the daily budget and the next-minute timetable comparison.

Successful nearest API searches in this sample took approximately 38–42 seconds. OneMap and the public finder can still time out or change between searches. During deployment, two probes received non-JSON responses. Fresh capacity at arrival, indoor walking distances and on-site access were outside this software test.

In the final 390 × 844 mobile check, nearby search returned FairPrice Tampines Mall, Cold Storage Tampines One and BITES BY SCARLETT@TAMPINES ONE. Their labels matched the official finder. The first card fit on screen, its details opened and Chromium reported no page errors.

One cold Dhoby Ghaut–Bishan search returned its ordinary route after 56.7 seconds when machine availability could not be confirmed. A repeat returned three verified stopovers in 63 seconds, with FairPrice Finest Junction 8 first at +3.4 minutes. A separate nearby search returned CS Fresh Plaza Singapura first in 37.9 seconds. The official finder showed the other Plaza Singapura machine at SCARLETT as “Filling Fast”.

## Endpoint route checks

On 5 December 2026, authenticated Render checks exercised the default two-minute return allowance. The Bedok Mall to Paya Lebar Square rail search found verified stops both before boarding and after alighting. A separate nearest search placed FairPrice Finest Bedok Mall at the same mapped walking point as the origin. At the Hougang Mall destination, nearest search found FairPrice Finest Hougang Mall at 10 metres. When origin-area machines were explicitly excluded from the NEX to Hougang Mall journey, the planner returned three destination-side stops. FairPrice Finest Hougang Mall added two minutes on the North East Line. After the comparison fix, an unrestricted repeat to the same destination ranked that machine first at +2.3 minutes. A HarbourFront Centre to VivoCity walking search included Resorts World Sentosa. A separate visit to the official finder showed the Bedok, Hougang and Sentosa machines as “In Operation” and FairPrice Xtra VivoCity as “Offline”. These observations are specific to the times checked.

Regression tests cover both ends of a transit journey when OneMap has no transit itinerary for the machine pin, missed onward departures, a short journey with walking access only, failure to resolve one endpoint, and a freshly checked area following a previous finder failure. Additional tests cover a machine beyond the initial 1.5 km radius and a tenth candidate when the first nine are closed on arrival, and a destination stop that needs rebuilding after an origin machine reveals a faster ordinary train.

Marina Barrage reproduced an empty nearest search at 21:57 SGT. The official finder showed Jasons Deli Marina Bay Sands as “In Operation” with separate Mon–Thu and Fri–Sun/public-holiday hours. The original parser discarded the entire schedule. On the deployed weekday-hours fix, the same nearest search returned Jasons Deli at 1,757 m walking distance. A mixed-mode journey from Marina Barrage to Gardens by the Bay MRT included the same machine on a walking itinerary at +33 minutes. Both responses contained a fresh “In Operation” label. Tests now cover Saturday evening eligibility, Monday closing time, an incomplete weekday listing and a return that would run past closing.

## Orchard Boulevard and route search performance

At 23:31 SGT on 5 December 2026, the official Orchard Boulevard MRT search showed CS Fresh Gold Tanglin Mall and Little Farms Market, Tanglin Mall as **In Operation**. Their detail dialogs listed daily access of **09:00–22:00** and **08:30–21:30** respectively. Both share postal code 247933. Cold Storage Orchard Hotel and Marks & Spencer Wheelock Place showed **Bin Full**. At 23:29 the Raffles Hall search showed the UTown main walkway, NUS Frontier Canteen, Cold Storage West Coast Plaza and FairPrice Dover Crescent as **In Operation**. These were independent readings of the visible finder.

A replay with the Tanglin Mall labels and published hours returned both walks in the afternoon. At 23:04 it returned both addresses with an access-hours explanation. With walking directions unavailable it kept the verified addresses and omitted the walking estimates. The two full machines appeared in none of these results. A separate seven-candidate journey regression reproduced a 20-minute recommendation on the old planner and verified that the revised search selected a 5-minute destination detour.

Run the offline benchmark with `PYTHONPATH=backend .venv/bin/python scripts/benchmark_planner.py`. It exercises the actual planning API, route parser and route caches with fixture services. Each cohort includes 20 searches over four cases: Orchard to Raffles Place (mixed), Tampines to Expo (rail), Bishan to City Hall (bus) and Tiong Bahru to Somerset (walk). Nearest searches use the four origins. Each pair starts with empty caches and repeats with the same inputs. Fixture calls have a 10 ms delay and at most two simultaneous route calls. Finder counts are logical area lookups. They do not measure the individual browser requests in a live lookup.

The comparison uses revision `9a47fa2` as the baseline. Times below are milliseconds, median / p95, measured at the first non-empty API response chunk and at response completion. Call totals cover each 20-search cohort.

| Feature and cache | First result before → after | Completion before → after | Mock routing calls before → after | Mock finder calls before → after |
| --- | --- | --- | --- | --- |
| Journey, first | 136.2 / 138.8 → 55.3 / 57.6 | 137.4 / 140.1 → 135.1 / 142.3 | 275 → 315 | 20 → 20 |
| Journey, repeat | 10.3 / 12.4 → 9.5 / 10.9 | 11.4 / 13.8 → 10.9 / 12.4 | 0 → 0 | 0 → 0 |
| Nearest, first | 41.1 / 45.5 → 28.9 / 30.2 | 42.1 / 46.6 → 41.8 / 42.7 | 80 → 80 | 20 → 20 |
| Nearest, repeat | 18.3 / 19.4 → 17.7 / 19.0 | 19.5 / 20.5 → 19.2 / 20.5 | 0 → 0 | 20 → 20 |

The first verified result arrived sooner in the fixture. Comparing the remaining candidates cost two additional routing calls per cold journey on average. Final cold-journey p95 increased by 2.2 ms. Chromium checks at 390 px and 1280 px verified that the first walk appeared while the second was pending, the ranked list replaced it, and both addresses remained visible when directions failed. Both layouts also showed a journey preview, final return options and the ordinary itinerary.

Two separate GETs to the hosted health endpoint took 28.29 s and 0.05 s. This measures initial hosting delay separately from planner execution. The health endpoint does not establish whether the service had been asleep. A local live planner attempt reached the configured OneMap daily limit before producing a new comparison. Production latency for these changes remains unmeasured.

## Automated

- 112 Python rule, provider, planner and API tests passed, using synthetic fixtures and mock transports.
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

- Repeat the regional transit checks at other times of day. A supported feed with original source age and material-specific capacity remains preferable if available; website labels do not expose those fields.
- Complete the ten-trip personal pilot and real return attempts from BUILD_PLAN.md. No physical journey has been performed by this agent.
- Validate actual station exits, pedestrian barriers, transfer behaviour and fare implications before relying on intermediate stopovers.
- Confirm effective OneMap account quotas and storage rights. Persistent address/route caching remains disabled.
- The hosted service reached OneMap and Return Right in the regional checks above. The container smoke test separately checks owner authentication, SQLite writes and browser startup.
- Browser automation was a manual acceptance pass, not an unattended browser test suite. Offline installation and geolocation permission behaviour still need testing on the owner's phone.

## Recovery

Stop the Python process with Ctrl-C. To reset the disposable application cache, stop Python and move `data/local/bcrsmap.sqlite` and its `-wal`/`-shm` companions aside together; do not do this while running. Restarting recreates the schema. Keep `.env.local` private and unchanged. Use Git commits to revert code; do not reset shared history. Schema changes should include forward migrations and backup instructions before storing irreplaceable data.

## Live planner update, 5 December 2026

On a journey to Kent Ridge, the ordinary route and three return options were evaluated at the same departure time. The fastest ordinary itinerary found in the final check transferred at Jurong East and Buona Vista. The return choices added about six minutes. With recent finder areas available, the search took 7.09 seconds and an immediate repeat took 2.01 seconds. Earlier searches requiring a fresh finder visit took about 31 seconds. The nearest-machine query reused the area and walking results and returned a nearby FairPrice machine. These timings describe individual local requests.

A City Hall–Changi Village search combined the East West Line and bus 19 at Tampines. The app returned three Tampines One machines during the transfer with the same estimated arrival time as the ordinary route. Tests cover both transfer directions and a missed boarding in the timetable comparison.

A browser check at 390 pixels wide confirmed that the map and planner stack vertically without horizontal overflow. A named familiar route persisted across reload and could be removed. Desktop map checks showed a Bus 167 label and a red NS label. All 72 Python tests passed along with the frontend checks and production build.

## Render Free nearest-machine search

On 5 December 2026 the hosted nearest-machine endpoint returned HTTP 503 for a nearby-machine search even though the official finder listed nearby machines. After the collector and time limits were updated, the first search returned three walking routes in 38.4 seconds. A second search from another starting point found a machine at the starting block in 38.0 seconds. Both timings include address lookup.

Those results and timings describe individual live checks. Results depend on the current finder labels, opening hours and walking routes.
