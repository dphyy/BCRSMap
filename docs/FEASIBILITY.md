# Provider feasibility — 5 December 2026

## Verified

OneMap credentials are configured locally. Five low-volume authenticated probes succeeded: Orchard–Raffles Place in rail, bus and mixed modes; Tampines–Expo in rail mode; and an Orchard walking route. Rail legs use `SUBWAY`, bus legs use `BUS`, and walking has a separate response schema. A real Orchard–Raffles journey also worked through FastAPI and the browser UI. Tokens and raw responses are excluded from Git.

OneMap geometry, initial waiting, mode filtering and onward departure times are handled by the Python adapter. Transit times are estimates, not independently verified live arrivals. Account quotas and persistent caching rights remain unverified, so route/address responses are not saved.

## BCRS access blocker

Single requests to each referenced prefix — `/forapi/v2/locations/access-token` and `/ab0capi/map-token` on `bts.bcrs.sg` — returned HTTP 403 with Azure Application Gateway HTML. No bypass or retry loop was attempted. A working and permitted live machine feed has **not** been established.

The BCRSTracking repository informed the investigation, but its source was not copied. The independent backend accepts an approved normalized HTTPS feed described in [INTEGRATIONS.md](INTEGRATIONS.md). That contract is implemented and tested; it is not an official BCRS API or a completed BCRS connection.

## Release boundary

The local prototype has live ordinary OneMap routing and complete synthetic return-aware journeys. Live mode never substitutes demo machines. The live-data gate remains open until an approved feed's operating state, capacity, source timestamps, hours and material semantics can be checked against at least three real machines.

The remaining real-world release checks are an owner pilot, actual return attempts and private hosting if desired. Automated tests and synthetic journeys cannot establish physical access or actual capacity at arrival.
