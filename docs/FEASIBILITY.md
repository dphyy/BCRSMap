# Provider feasibility — 5 December 2026

## Verified OneMap access

OneMap credentials are configured locally. Five low-volume authenticated probes succeeded: Orchard–Raffles Place in rail, bus and mixed modes; Tampines–Expo in rail mode; and an Orchard walking route. Rail legs use `SUBWAY`, bus legs use `BUS`, and walking has a separate response schema. A real Orchard–Raffles journey also worked through FastAPI and the browser UI. Tokens and raw responses are excluded from Git.

OneMap geometry, initial waiting, mode filtering and onward departure times are handled by the Python adapter. Transit times are estimates, not independently verified live arrivals. Account quotas and persistent caching rights remain unverified, so route/address responses are not saved. Reverse geocoding supplies nearby postal addresses for website searches; geocoding the published postal address supplies an approximate machine position.

## Website-backed machine access now works

The owner supplied a screenshot of the official finder and defined the labels: In Operation means accepting containers, Filling Fast means nearly full and should be avoided, and Bin Full means full. Normal browser access to the [official finder](https://returnright.sg/p/find-my-nearest-rvm) succeeded. Its public application is embedded at `https://returnright.sg/px/`.

The browser showed the searched Raffles Hall area with nearby names, addresses and statuses matching the structure in the owner's screenshot. Opening the UTown card exposed its address, postal code and daily 24-hour opening schedule. A coordinate-string search failed, while postal/address searches worked; the collector therefore reverse-geocodes endpoint coordinates first and uses a new page for each search, avoiding the finder's retained cards after a failed search.

The Python Playwright collector reads visible cards and detail dialogs through a normal local Chromium session. It shares API request budgets with the HTTP adapters. On 5 December at approximately 01:27 Singapore time, the live app produced:

- Origin: National University of Singapore (Raffles Hall).
- Destination: University Town (UTown Residence North Tower).
- Mode: walking, with returns enabled.
- Ordinary journey: about 10 minutes.
- Return journey via the UTown Level 1 main-walkway machine: about 13 minutes, including the configured three-minute return allowance, with no extra boarding.
- Status: Website reports In Operation; website check age shown; operator update time explicitly unknown.

Opening the itinerary and refreshing the journey both worked. This verifies a real provider-backed software flow, not a physical return attempt. Three earlier collected records were subsequently compared against official cards and detail dialogs; see VALIDATION.md for names, times and the limits of that comparison. Later transit checks are recorded in [VALIDATION.md](VALIDATION.md).

## Historical direct-API failures

Single requests to `/forapi/v2/locations/access-token` and `/ab0capi/map-token` on `bts.bcrs.sg` returned HTTP 403 with Azure Application Gateway HTML. Direct HTTP retrieval of the embedded website also returned 403. These results did not predict normal browser access, which subsequently worked. No challenge bypass or blocked-endpoint retry loop was used.

The BCRSTracking revision inspected was `e64a6ee5c5ecc9a5946d9b41940206dfddbf5aa2`. Its [client](https://github.com/TheDJVG/BCRSTracking/blob/e64a6ee5c5ecc9a5946d9b41940206dfddbf5aa2/internal/client/bcrs_client.go) still resolves the old token route and supplies no separate hosted feed. Its source was not copied. The optional normalized HTTPS feed contract in [INTEGRATIONS.md](INTEGRATIONS.md) remains available for a future supported integration.

## Limits of the evidence

- The website publishes qualitative labels, not a verified percentage or original telemetry timestamp. A recently read label may still reflect delayed operator data.
- The owner's label interpretation permits recommendations but does not establish material-specific eligibility or capacity at arrival.
- The planner now uses the matched finder pin and labels a geocoded postal address as an estimate when the pin is missing. Exact entrances, access restrictions and real pedestrian routes need physical validation.
- Collection is bounded to nearby endpoint candidates, not an islandwide directory or exhaustive intermediate-stop search.
- The website is not a supported third-party API. Layout stability, broad reuse/hosting permissions and operator update cadence remain unverified.
- Local use is supported. The Render Free deployment uses owner authentication and HTTPS. Its local request counters last for the lifetime of the instance.
- The owner pilot and actual return attempts remain outstanding; automated tests cannot establish physical access or arrival-time capacity.
