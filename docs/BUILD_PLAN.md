# Build plan

Updated 5 December 2026, Asia/Singapore. The owner requested Python during implementation; FastAPI replaces the original TypeScript backend proposal.

## Current milestone status

| Milestone | Status and evidence |
| --- | --- |
| M0 | OneMap verified with five probes. Public finder browser collection now works; source telemetry age, exact entrance coordinates and broad reuse rights remain unknown. |
| M1 | Python/FastAPI, SQLite migrations, React/Vite and CI implemented. |
| M2 | Normalized feed adapter, freshness, eligibility, cache and shared limits implemented and tested. Website-label adapter and shared request budgets verified; an official telemetry feed remains unavailable. |
| M3 | Baseline, endpoint returns, timed onward segments, mode filtering and ranking implemented. Live ordinary routing and a real Raffles Hall–UTown return-aware walking route verified. |
| M4 | Responsive UI, map/search, cards, itinerary, refresh, fallback and late-response protection implemented. Browser QA recorded in VALIDATION.md. |
| M5 | Local prototype available. Website-backed local prototype verified. Optional hosting and physical pilot remain pending; no real return attempt is claimed. |
| M6 | Optional rail/bus stopovers implemented with synthetic tests. Real transfer/access and fare validation remain pending. |

The deliverable is a local prototype, not a completed physical recycling pilot. The owner accepted the public website status labels as the availability basis on 5 December; the policy explicitly discloses unknown telemetry age. See [FEASIBILITY.md](FEASIBILITY.md) for evidence and remaining limitations. Optional hosting and the owner’s physical pilot remain release follow-ups rather than claims of completed agent work.

## Outcome and definition of success

Build a personal-use Singapore journey planner that helps its owner successfully return eligible containers with an acceptable detour. It must compare complete journeys, explain the inconvenience added and never present stale or missing observations as confirmed current availability.

The local software acceptance criteria are below; the physical pilot is a separate owner acceptance step:

- Origin/destination search, current-location permission and map pin selection work on mobile and desktop.
- Mixed transit, rail-only, bus-only and walking choices are validated against every returned leg. Walking access is allowed in transit modes. Rail is labelled MRT/LRT unless a strict MRT-only filter has been verified.
- With returns off, the app provides ordinary routing. With returns on, every recommended return itinerary includes a machine stop and a return-time allowance.
- It offers up to three distinct viable return options, or an explicit explanation that none meets the constraints.
- Machine operating state, relevant capacity and access hours are suitable under the documented eligibility policy. Status freshness is visible and refresh failures cannot silently become availability.
- Route cards compare total duration, added duration, walking, extra boarding and the ordinary baseline at the same departure time and mode.
- A refresh before departure and an unavailable-machine fallback work without duplicate request bursts.
- Automated checks pass. The personal pilot described under M5 remains required before claiming real-world journey quality.

This is a recommendation based on reported observations, not a reservation or guarantee of machine capacity at arrival.

## Scope

### MVP

- Singapore only, one user, one return stop per itinerary.
- Mobile-first website with map and itinerary cards.
- Returns before the first boarding or after the final alighting. Verify this topology rather than assuming a machine near an endpoint qualifies.
- Departure now first; add scheduled departure only after provider timing is validated.
- Default maximum added time of 10 minutes and return allowance of 3 minutes, both configurable assumptions pending user calibration.
- Exclude unknown, stale, full, faulty, closed or filling-fast machines from confident recommendations.
- Store machine metadata and latest observations; save preferences and optional named places on the user's device.
- An optional owner-only hosted pilot after local validation, with minimal application logs; local loopback operation is the supported initial setup.

### Subsequent release

- Returns along an already-required transfer, then optional intermediate rail stops.
- Intermediate bus interruptions as an opt-in, with explicit wait/reboarding costs.
- Scheduled departures, improved opening-hours handling, station-exit/access annotations and fallback machines along an active journey.
- PWA installation and offline app shell. Offline machine status must be labelled unavailable/stale; no offline live-availability claims.

### Deferred

Native apps, Telegram interface, turn-by-turn navigation, background location tracking, multiple errands, public accounts, social features, rewards accounting, islandwide continuous telemetry and predictive capacity models.

## Delivery milestones

Milestones are ordered by dependency, not fixed calendar promises. Live status must come from an observed provider response or rendered public website label, with its provenance and age limitations visible. Synthetic responses cannot establish live integration.

### M0 — Verify providers and record evidence

Tasks:

- Confirm a usable and permitted BCRS data-access path, source update cadence, schema, machine IDs, bin/material semantics, authentication and limits.
- Inspect the official map and the BCRSTracking reference at a recorded commit. Check its actual license before copying any code; retain required notices. Do not inherit undocumented capacity conversions.
- Compare observations for at least three machines with the official UI, recording timestamps and any discrepancies. Use fixtures for full/faulty states when they are not naturally available.
- Verify OneMap credentials, endpoint quotas, routing output, attribution and storage rules. Record response structure and route quality for at least five representative journeys, covering all intended modes.
- Confirm whether machine operating status requires refreshing the locations endpoint independently of capacity.
- Save sanitized examples and a concise evidence report with source references, access restrictions and unresolved fields. Never save authentication headers or tokens.

Exit criteria:

- An authorized read path returns identifiable machines, usable coordinates and enough operational/capacity information for a conservative eligibility decision.
- Freshness can be represented honestly: distinguish source timestamps from retrieval times and disclose when source age is unknown.
- At least one public-transport provider returns usable, time-aware routes and the requested modes can be enforced.
- If all live data access fails, report it and retain the ordinary route; never substitute demo observations. The owner-approved website-label policy is a separate supported basis from source-timestamped telemetry.

### M1 — Application foundation

Tasks:

- Scaffold Python/FastAPI and React/TypeScript using supported dependencies, a pinned runtime and a committed lockfile.
- Add formatting, linting, type checking, unit-test tooling and CI. Document the actual commands in README once they exist.
- Introduce provider interfaces, runtime response validation, typed failures and sanitized fixtures.
- Set up a durable local SQLite store with migrations and a documented hosted-storage choice before deployment.
- Add environment validation and an `.env.example` containing placeholders only.
- Build the responsive map/search/preferences shell and accessible loading/error/empty states.

Exit criteria: clean-checkout installation and checks pass; mocked journeys work without external credentials; server-only credentials are absent from browser bundles and logs.

### M2 — Machine directory and availability service

Tasks:

- Ingest and update metadata by stable provider IDs without deleting machines on partial/failed responses.
- Store separate observations for operating state and bin capacity, including source and fetch timestamps.
- Implement eligibility, opening/access-hours checks, cache expiry, in-flight deduplication and conditional refresh where supported.
- Add one shared BCRS limiter, bounded queue, retry budget and provider-wide cooldown. Include authentication calls and retries in request accounting.
- Provide candidate status lookup and refresh endpoints; disable islandwide bin polling.

Exit criteria: deterministic tests cover cache expiry, simultaneous requests, separate status ages, failed refresh, missing timestamps, malformed payloads, full/faulty/filling-fast states and partial material availability. Unknown opening hours cannot silently become open-at-arrival.

### M3 — Ordinary and return-aware routing

Tasks:

- Implement baseline routes for the selected mode and departure time.
- Shortlist nearby machines using coordinates, then validate actual pedestrian access and complete journey topology.
- Evaluate three candidates initially; expand to five only within the request/time budget when needed.
- Route to each machine, add dwell time, and request the onward leg at the resulting departure time.
- Reject mode violations, excessive detours, inaccessible stops, stale/unknown status and extra transit interruptions outside MVP scope.
- Rank valid itineraries and provide explicit comparison fields and explanations. Avoid double-counting waiting time.

Exit criteria: fixtures cover return-off routing, no eligible machines, a pedestrian barrier, changed onward departure, mode mismatch, route-provider failure, closing before return completion and a candidate requiring an extra boarding. All results respect the configured detour ceiling.

### M4 — Journey UI and resilience

Tasks:

- Add map pins, baseline comparison, up to three result cards and a step-by-step itinerary.
- Show machine entrance/access notes, status source, freshness, return allowance and added inconvenience.
- Add pre-departure refresh, unavailable-machine fallback and explicit partial-result states.
- Debounce address search; abort superseded browser requests and ignore late results from old searches; keep server work bounded.
- Use a short journey deadline rather than holding the UI through lengthy provider cooldowns.

Exit criteria: end-to-end tests cover normal planning, mode changes, stale refresh failure, empty results and fallback. Keyboard operation and mobile layout are manually checked. No stale itinerary replaces a newer search.

### M5 — Personal pilot and release

Tasks:

- Deploy behind an owner-only access gate; select hosting based on the proven provider integration and shared-limiter requirements.
- Configure provider quotas, app call budgets and logs for request count, queue delay, cache hit rate, errors and observation age.
- Complete ten planned-trip checks across at least three origin/destination pairs, including three real return attempts when practicable.
- Record expected versus actual added time, machine status on arrival, avoidable interruptions and whether the owner would select the route again. Keep the personal log outside the repository.
- Fix every misleading availability claim or invalid itinerary discovered. Document remaining provider limitations and the rollback procedure.

Exit criteria: all automated checks pass; no known invalid route or misleading live-status claim remains; pilot results and owner acceptance are recorded without personal addresses. A target is at least 8/10 useful planned journeys; record failures rather than hiding them or treating this small sample as statistical proof.

### M6 — Intermediate stops

Implement existing-transfer opportunities, rail interruptions and opt-in bus interruptions in that order. Model actual walking exits, re-entry, onward waiting and potential fare implications; avoid unsupported fare guarantees. Calibrate additional inconvenience weights from pilot feedback. Each extension needs its own fixtures and real-journey validation before release.

## Initial work queue

| ID | Work item | Depends on | Completion evidence |
| --- | --- | --- | --- |
| DATA-01 | BCRS live-access and schema spike | None | Sanitized response samples and evidence report |
| MAP-01 | OneMap routing and policy spike | None | Five sample journeys, modes and quota notes |
| APP-01 | Typed app, storage and CI foundation | M0 conclusions | Clean-install CI and mock journey |
| DATA-02 | Latest-status cache and eligibility | DATA-01, APP-01 | Freshness and failure tests |
| NET-01 | Shared limiter, queue and retries | APP-01 | Fake-clock/request-count tests |
| ROUTE-01 | Baseline and candidate generation | MAP-01, APP-01 | Representative route fixtures |
| ROUTE-02 | Composed journey and ranking | DATA-02, NET-01, ROUTE-01 | Constraint and time tests |
| UI-01 | Results, refresh and fallback | ROUTE-02 | Mobile/keyboard review and end-to-end checks |
| PILOT-01 | Private deployment and personal trial | UI-01 | Release checklist and pilot findings |

## Engineering workflow

- Use short-lived feature branches and focused commits; describe behaviour, validation and limitations in each PR.
- Keep provider I/O separate from pure eligibility and scoring functions. Prefer small interfaces over a generic plugin framework.
- Use recorded, sanitized fixtures for CI. Live-provider checks are explicit, low-volume smoke checks, not a dependency of every test run.
- Test meaningful invariants: time consistency, mode enforcement, freshness, bounded request counts and honest failure states.
- Review schema migrations and preserve rollback options. Do not rewrite shared Git history or include unrelated changes.
- Track unresolved decisions in `DECISIONS.md`; update this plan when evidence changes the scope.
- No full telemetry platform is needed for the personal MVP. Structured logs and latest observations are sufficient.
