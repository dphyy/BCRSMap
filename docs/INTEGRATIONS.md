# Provider integration setup

## OneMap

Place `ONEMAP_TOKEN=...` in root `.env.local`. An email/password pair may be configured instead for token acquisition. Credentials are never returned by the configuration endpoint. FastAPI loads root `.env.local` at startup. Restart the server after changing it. No secrets are copied into the frontend.

Five live probes with the owner's token succeeded on 5 December 2026: Orchard to Raffles Place in rail, bus and mixed modes; Tampines to Expo in rail mode; and a short Orchard walking route. Rail legs were reported as `SUBWAY`, bus legs as `BUS`. Walking uses a different response schema. Initial waiting is measured from the requested departure rather than the itinerary's potentially later start.

An expired explicitly supplied token produces an access error. Replace it locally and restart, or configure email/password instead. Do not assume an arbitrary 403 indicates token expiry.

## BCRS

The two referenced public API prefixes returned 403 during low-volume checks. No functioning official live feed has been demonstrated. Live mode intentionally returns no machine recommendation until an approved feed is configured. Demo machines are synthetic and strictly separate from live data.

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
