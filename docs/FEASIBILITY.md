# Provider feasibility — 5 December 2026

## Observed checks

- A single unauthenticated GET to `https://bts.bcrs.sg/forapi/v2/locations/access-token` returned HTTP 403 with an Azure Application Gateway HTML response. No access-control bypass or repeated retries were attempted.
- A single GET to OneMap's public-transport routing endpoint, with valid-format coordinates/date/time but no authorization, returned HTTP 401 (`Unauthorized`).
- The owner is registering for OneMap. Credentials are not yet configured.

## Gate outcome

The live-data gate remains **unpassed**. Neither working live machine availability nor authenticated live transit routing has been demonstrated. This is a provider-access blocker, not a reason to present fixture data as live.

The owner has authorized implementation through a usable prototype. Independent foundation, provider adapters, deterministic routing, UI and tests will proceed with an explicit demonstration mode. Live mode must fail transparently until real dependencies are configured and verified. Demo observations and routes must never enter the live cache or live recommendations.

## Implementation decisions

- Use the Sites Vinext starter for Next.js-compatible React routes on Cloudflare Workers, with D1 for hosted persistence and shared request controls. This replaces the proposed local-only SQLite implementation with SQLite-compatible D1 locally and remotely.
- Keep the application in `web/`; GitHub remains the source of record for milestone commits.
- Implement independent adapters rather than copying the tracker's source. Its old endpoint remains configurable and disabled unless explicitly enabled with supported access. Do not infer machine capacity from undocumented conversions.
- Provide a normalized, authenticated-by-configuration feed option so an approved BCRS integration can be connected without rewriting the planner. Runtime credentials remain server-side.
- Capture normalized fixtures with explicit synthetic provenance. They validate behaviour, not live-provider fidelity or real journey quality.

## Required before a live release

1. Configure OneMap credentials; verify the five representative routing cases and mode mapping against actual responses.
2. Obtain a supported BCRS feed; compare at least three machine observations with the official map, verify capacity semantics and source timestamps, and document operating hours.
3. Run the personal pilot, including actual returns. The assistant cannot claim to have physically returned containers or measured real-world detours.

M0 investigation is recorded; M0's live release gate is still open. Subsequent milestone reports must preserve this distinction.
