# Provider integration setup

## OneMap

Place `ONEMAP_TOKEN=...` in root `.env.local`. An email/password pair may be configured instead for token acquisition. Credentials are never returned by the configuration endpoint. FastAPI loads root `.env.local` at startup. Restart the server after changing it. No secrets are copied into the frontend.

Five live probes with the owner's token succeeded on 5 December 2026: Orchard to Raffles Place in rail, bus and mixed modes; Tampines to Expo in rail mode; and a short Orchard walking route. Rail legs were reported as `SUBWAY`, bus legs as `BUS`. Walking uses a different response schema. Initial waiting is measured from the requested departure rather than the itinerary's potentially later start.

An expired explicitly supplied token produces an access error. Replace it locally and restart, or configure email/password instead. Do not assume an arbitrary 403 indicates token expiry.

## Return Right website (default)

Set `BCRS_SOURCE=website` (the default), run `make browsers`, and restart Python. Live website collection also needs OneMap credentials for postal lookup, address geocoding and routing. Chromium runs the public finder on the backend host. Its first paint can show an operating machine as available while bin checks are pending. The collector matches the displayed name and postal address to a unique finder machine ID, waits for the finder’s bin requests to settle, and reads the updated list badge. Missing or unsuccessful bin responses cannot establish availability.

Nearest-machine searches request fresh labels. Return journeys can reuse verified finder areas for up to two minutes. Matching allows whitespace differences in rendered names and preserves postal codes with leading zeros. Ambiguous matches stay unverified. Each search considers up to ten displayed cards per area and uses the opening hours supplied with the corresponding location. A verified operating machine with blank hours is labelled “Opening hours unlisted.” A published schedule must cover the visit. Weekday ranges such as “Mon–Thu” and “Fri–Sun & PH” are checked at the predicted arrival in Singapore, including the time needed to finish the return. The resulting candidate set is bounded and may miss other suitable machines.

The owner-defined interpretation is:

| Website label | Recommendation policy |
| --- | --- |
| In Operation | Accepting containers; eligible subject to hours, freshness and route constraints |
| Filling Fast | Avoid; exclude from recommendations |
| Bin Full | Full; exclude |
| Anything else | Unknown; exclude |

Per the owner’s explicit policy, the latest label shown by the finder is treated as current status. We record when it was checked; no separate telemetry timestamp is required. The website does not expose an original operator timestamp, so that technical field stays null. No numeric capacity is inferred. Walking directions use the matched machine’s finder coordinates. A missing or invalid pin falls back to a labelled postal-address estimate. The app does not verify specific container eligibility or material compartments.

If the browser is missing, the finder changes or access fails, the ordinary route remains available with an explicit status-check failure. Check `make browsers` and whether the official finder loads normally; do not work around an access challenge. The old direct API prefixes returned 403, while ordinary browser access succeeded. This website integration is not an officially supported third-party API, and broad reuse/hosting permissions remain unverified.

## Optional normalized BCRS feed

Set `BCRS_SOURCE=feed` to select this adapter. Demo machines remain synthetic and strictly separate from live data.

`BCRS_FEED_URL` accepts an operator-approved HTTPS feed normalized to the following schema. `BCRS_FEED_TOKEN` optionally adds bearer authorization. This adapter contract is implemented; it is not a claim that BCRS offers this exact API.

```json
{
  "machines": [{
    "id": "provider-machine-id",
    "name": "Machine display name",
    "lat": 1.30,
    "lng": 103.85,
    "address": "Street address",
    "access": "Entrance and floor details",
    "hours": { "open": 480, "close": 1320 },
    "operating": { "status": "available", "sourceUpdatedAt": 1796400000000 },
    "capacity": { "status": "available", "fillPercent": 35, "sourceUpdatedAt": 1796400000000 }
  }]
}
```

Times are Unix milliseconds; opening/closing values are minutes after midnight in Singapore. Hours may be `always` or `unknown`. Accepted states: `available`, `filling_fast`, `full`, `faulty`, `unknown`. The feed normalizer must conservatively combine all relevant material compartments; unknown material support must not be labelled available. Missing observation timestamps remain unknown-age and ineligible. Do not invent timestamps or replace them with request time.

Only fetch this feed during active use, at most once per two-minute cache window. All attempts share the BCRS limiter. Preserve the original source timestamp when normalizing. Do not point this adapter at an arbitrary scraper whose freshness or usage permissions cannot be verified.
