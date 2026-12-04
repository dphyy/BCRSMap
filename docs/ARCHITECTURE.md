# Proposed architecture

Status: design proposal, not implemented. Limits and cache durations below are application defaults to validate, not provider-granted quotas.

## Stack and boundaries

| Layer | Initial choice | Responsibility |
| --- | --- | --- |
| UI | Next.js, React, TypeScript | Mobile search, preferences, map and itinerary |
| Map | Leaflet + OneMap tiles | Display and pin interactions; not route computation |
| Server | Next.js route handlers | Input validation, orchestration and private provider calls |
| Routing/search | OneMap adapter | Time-aware routes, address search and mode mapping |
| Machine data | Independent BCRS adapter | Directory, operating state, capacity and provider timestamps |
| Persistence | SQLite for a persistent local process | Metadata, latest observations and migrations |
| Hosted persistence | Managed SQL or another durable supported store | Required if runtime filesystem is ephemeral |
| Tests | Unit/integration runner + Playwright | Rules, provider contracts and user journeys |

Keep a single persistent backend for the initial local prototype, allowing one in-process limiter per provider. Hosting is chosen after M0. A serverless deployment needs a shared atomic limiter/cooldown and request coordination, or a central worker; per-instance counters are insufficient.

OneMap is the first candidate, not a proven integration. Google Routes is a fallback to evaluate independently: validate pricing, storage and display requirements before mixing it with a non-Google map. Do not persist Google route responses under a generic cache policy.

## Request flow

```text
Browser: validate inputs, debounce search, submit journey
  -> Backend: validate and deduplicate journey request
  -> Route provider: baseline itinerary
  -> Stored machine metadata: shortlist candidates
  -> BCRS adapter: refresh required observations through shared limiter
  -> Eligibility rules: state + capacity + freshness + access hours
  -> Route provider: origin -> machine -> dwell -> destination
  -> Constraints and deterministic ranking
  -> Browser: baseline, return options, reasons and observation ages
```

Provider failures produce typed outcomes such as `rate_limited`, `unauthorized`, `unavailable`, `invalid_response` and `no_route`. A failed fetch must never be represented as an empty successful directory or an available machine.

## Data model

Proposed internal fields; verify the source schema in M0 rather than treating these as upstream API fields.

- `machine`: provider, machine ID, location ID, name, coordinates, address, access notes, opening-hours value and metadata fetch time. One site can contain multiple machines.
- `operating_observation`: machine ID, raw provider state, normalized operating state, source update time if present, fetched time and validation result.
- `capacity_observation`: machine ID, compartment/material if exposed, raw reading, validated fill indicator, source update time if present and fetched time.
- `fetch_state`: provider/resource key, last attempt, last successful fetch, failure category and next allowed refresh time. Failed attempts do not advance observation freshness.
- `provider_control`: shared cooldown/budget state when using multiple instances.

Normalize conservatively and keep a small sanitized raw sample where useful for debugging. Use UTC for stored instants and Asia/Singapore for display and provider-local scheduling. Source timestamps in the future, missing hours and unrecognized status enums need explicit handling.

Availability is derived from separate conditions, not a single cached boolean: operational, accepting the relevant materials, not full/filling fast, sufficiently fresh and accessible throughout the expected return interval. If material-specific availability cannot be determined, do not infer it from a different bin.

## Caching and freshness

| Resource | Proposed lifetime | Behaviour |
| --- | --- | --- |
| Machine metadata | 24 hours | Reuse for candidate discovery; preserve source attribution |
| Operating state and capacity | 120 seconds | Refresh before recommending when expired |
| Failed fetch suppression | 30 seconds initially | Prevent repeated attempts; honour longer provider cooldowns |
| Provider authentication | Provider expiry minus safety margin | One coordinated refresh, no token logging |
| Address/route responses | Undecided until M0 policy review | No assumed right to store provider responses |

If the directory also carries live operating state, refresh that response as needed during active use even though coordinates remain cacheable for longer. Coalesce a bulk directory request across candidates. Do not download it once per machine.

Freshness uses the source observation time when available as well as fetch age. A fresh fetch of old telemetry is still old. When source time is absent, display “checked at” and disclose unknown source age; M0 must decide whether provider evidence is sufficient for recommendation eligibility.

Expired observations may be displayed as historical context but cannot qualify a machine. A refresh failure preserves the last observation and makes current eligibility unknown. Do not implement stale-while-revalidate for the affirmative availability decision.

Use in-flight request deduplication keyed by provider and resource to prevent simultaneous cache misses from multiplying calls. Journey deduplication keys must include coordinates, travel mode, departure time and all route-affecting preferences; avoid broad rounding that changes transit departures.

## Outbound request controls

| Provider | Initial rate | Burst | Concurrency | Work selection |
| --- | --- | --- | --- | --- |
| BCRS | 1 request/second | 1 | 1 | Only shortlisted/selected machines; directory refresh when needed |
| OneMap backend calls | 2 requests/second total | 2 | 2 | Baseline, then three candidates; search shares the overall budget |

Every network attempt, including auth and retries, passes the appropriate provider limiter. Tile rendering follows the tile provider's documented client/cache rules; do not funnel individual browser tiles through the route-planning queue or bulk-prefetch tiles.

- Start with at most three candidates (approximately seven route calls for baseline plus two segments each, excluding other walking checks and retries).
- Expand to five candidates only if needed and within a per-search budget of 20 routing attempts and a 20-second overall deadline; stop dispatching expired work. Tune after measuring real responses.
- Introduce configurable daily attempt caps as runaway protection: initial local proposals are 500 BCRS and 300 routing attempts per day, including retries. These are not price estimates or service entitlements. Return an explicit budget-exhausted state.
- Prioritize interactive planning and selected-machine refresh over background work. Bound queue length; cancel superseded jobs. A new pin drag must not leave an unlimited trail of old searches.
- Address search uses a 400 ms debounce; route calculation uses an explicit submit action.
- Keep one owner-only access gate and a small per-user submission limit at the app boundary; outbound provider limits remain authoritative.

## Retries and failures

- `429`: honour `Retry-After` (seconds or HTTP date) and apply a provider-wide cooldown. Without it, start at 30 seconds, increase on recurrence and add jitter. Persist long cooldowns instead of sleeping through a user request deadline.
- Temporary transport failures or retryable `5xx`: at most two retries with exponential backoff and jitter, respecting the overall deadline and provider allowance.
- Authentication expiry: one coordinated refresh only when the provider's semantics identify an expired token. Persistent `401/403` or an HTML challenge is an access failure, not a reason to loop or bypass protections.
- Invalid requests and permanent failures: no automatic retry. Do not stack retries in both the adapter and caller.
- Repeated transient failures: stop dispatch temporarily and allow a controlled recovery probe. Auth failures require a corrected access path rather than repeated probes.

The reference tracker already shares its token bucket across retries and auth calls, but its retry policy needs review for `Retry-After` and repeated `403` handling. Reuse ideas selectively; do not deploy the entire analytics stack by default.

## Route construction and scoring

1. Compute the baseline with the same departure time and travel preferences as return candidates.
2. Shortlist near the origin/destination and their access walks. Geometric distance only selects candidates; actual pedestrian routing validates access.
3. Compute origin-to-machine and its arrival time. Add a configurable return allowance (initially three minutes; no queue-length claim).
4. Compute machine-to-destination with departure at arrival plus allowance. Include waiting and all access walks in the total.
5. Validate mode, time continuity, opening hours through return completion, machine eligibility and MVP no-interruption topology. Recheck if final timing invalidates an earlier hours check.
6. Calculate added time as candidate door-to-door duration minus baseline duration, including dwell. Reject candidates above the user's ceiling.
7. Rank primarily by added time, then extra walking and earlier disposal as tie-breakers. Unknown eligibility is a rejection, not a small numerical penalty.

For M6, add configurable inconvenience penalties for additional rail/bus interruptions. Waiting is already in journey duration and must not be counted twice. Lower rail interruption penalties are a starting preference, not a guarantee that rail is always more convenient.

The candidate shortlist is a heuristic; do not claim a globally optimal route. Return fewer results when only fewer valid options exist.

## Verification and operations

- Unit tests: eligibility, independent freshness, hours spanning midnight, added-time arithmetic, mode enforcement and ranking invariants.
- Integration tests with fake time/HTTP: rate/burst/concurrency, shared cooldown, retry accounting, duplicate suppression, bounded queues, deadlines and partial provider failures.
- End-to-end tests with fixtures: input -> compare -> itinerary -> refresh -> fallback, including no-result and unknown-status states.
- Opt-in live smoke checks: very small request volume, credentialed environment, no CI dependence on public API uptime.
- Metrics/logs: attempt counts, cache hits, duplicate suppression, queue delay, request latency, errors, cooldown and source/fetch age. Exclude coordinates of personal journeys, tokens and precise location history from routine logs.
- Never expose backend credentials to the browser. Private hosted access and restricted API credentials must be configured before the personal pilot is reachable.
