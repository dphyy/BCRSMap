# Decisions, evidence and open questions

Planning baseline: 5 December 2026. Distinguish proposed design choices from verified provider capabilities. Update this document as M0 supplies reproducible evidence.

## Decisions

| Decision | Rationale | Revisit when |
| --- | --- | --- |
| Python backend with FastAPI and SQLite | Explicit owner preference; straightforward local operation | Hosting or scale requires a different storage deployment |
| Mobile website first | Map selection and comparison suit the core task | Native navigation/background requirements emerge |
| OneMap first provider candidate | Singapore-focused search and transit modes | Pilot routing quality or access is inadequate |
| One return stop, before/after transit in MVP | Useful trips with fewer timing/topology risks | Basic itinerary validation is dependable |
| Deterministic scoring | Recommendations can explain added time and inconvenience | Personal pilot suggests better explicit weights |
| Request-driven availability | Personal demand does not justify islandwide polling | Measured usage establishes another need |
| Public website labels for the local prototype | Owner explicitly defined In Operation / Filling Fast / Bin Full; the finder works through normal browser access | A supported feed with original source timestamps becomes available |
| Latest observations before history | Availability decisions need current state | Reliability analysis has a specific use case |
| Small provider adapters | Endpoint/schema changes should not affect UI and scoring | Proven integration needs justify more complexity |
| Single persistent local backend initially | Simplifies a genuinely shared request limiter | Hosting requires distributed execution |

## Evidence and limitations

- The official [Return Right machine finder](https://returnright.sg/p/find-my-nearest-rvm) is the consumer reference. Its existence does not establish an officially supported third-party feed.
- [BCRSTracking configuration](https://github.com/TheDJVG/BCRSTracking/blob/main/internal/config/config.go) was inspected during planning: defaults were 8 requests/second, burst 16, eight workers, 15-minute directory polling and five-minute bin polling. These are author choices, not BCRS-approved limits.
- Its [HTTP client](https://github.com/TheDJVG/BCRSTracking/blob/main/internal/client/bcrs_client.go) uses a shared token bucket for outbound attempts and token acquisition. The inspected implementation did not honour `Retry-After` and retried `403` responses. Re-inspect at a pinned commit before adopting code.
- Its [poller](https://github.com/TheDJVG/BCRSTracking/blob/main/internal/poller/poller.go) obtains operating state through locations and polls bins for all known non-deleted machines. An on-demand scheduler is a planned change, not an existing configuration option.
- Direct HTTP retrieval of the official map application and old API prefixes returned `403`. Normal browser access subsequently worked, including automated collection through the local app. A supported live BCRS API remains unverified; the prototype uses rendered website labels instead.
- [OneMap routing documentation](https://www.onemap.gov.sg/apidocs/routing) describes walking/public transport and transit/bus/rail modes. Authenticated routing and mode mapping were verified; current account quotas still require confirmation.
- OneMap published quota guidance varies by document/date; confirm the effective limit for the account. The app's proposed 2 requests/second is independent of the provider ceiling. [Workshop material](https://www.onemap.gov.sg/apidocs/static/media/OneMap_API_Workshop_Demo_260825.6522ddef4affd370a81a.pdf).
- Google transit routes [do not accept intermediate waypoints](https://developers.google.com/maps/documentation/routes/transit-route); combining separately timed segments would still be needed. Google also has [provider-specific caching and display rules](https://developers.google.com/maps/documentation/routes/policies) and [request/element billing](https://developers.google.com/maps/documentation/routes/usage-and-billing).
- Do not assume public live train arrivals are available. [MOT's published response](https://www.mot.gov.sg/news-resources/newsroom/proposal-to-publish-real-time-train-arrival-data-on-lta-datamall/) says LTA does not provide them online. Validate present provider coverage and label estimates accurately.

External links can change. The feasibility report should record the actual commit/date, source semantics and sanitized observations used for implementation. Preserve license notices for any adopted code; do not infer data-reuse permission from a repository's software license.

## Risks and responses

| Risk | Response |
| --- | --- |
| Machine feed is unavailable or restricted | Use the verified public website path while available; report failures and keep the ordinary route, without substituting demo status |
| Recent fetch contains stale telemetry | Track source time separately and do not reset observation age |
| Machine fills after planning | Show uncertainty, refresh before departure, provide fallback; no availability guarantee |
| Map pin masks inaccessible entrance | Validate walking route/access notes and test real journeys |
| Directory and bin state disagree | Treat eligibility conservatively and retain independent timestamps |
| Slow or rate-limited providers | Bound queues/deadlines, return partial results honestly, share cooldowns |
| Deployment multiplies limiters | Use a central worker or shared atomic limiter before multiple instances |
| Full tracker adds operational overhead | Reuse client ideas selectively; omit ClickHouse/Grafana/Kubernetes from initial MVP |
| Unknown hours or material support | Disclose uncertainty and exclude from confident recommendations until verified |

## Questions to resolve

No answers are needed to commit this planning baseline. Resolve the following at the indicated milestone:

1. **Before live integration (M0):** What BCRS access method, usage conditions and update cadence are actually available? Can operating state, capacity and hours be verified?
2. **Before live integration (M0):** Which OneMap account/credentials and current limits will be used? Keep secrets out of chat and Git; configure them locally or through the deployment secret store.
3. **Before route calibration (M3):** What three journeys should guide testing, and is 10 minutes an acceptable default added-time ceiling? Exact home/work coordinates do not belong in the repository.
4. **Before route calibration (M3):** Should rail-only include LRT? Default label is MRT/LRT; strict MRT-only requires validated vehicle classification.
5. **Before the pilot (M5):** What monthly spending ceiling and private hosting/access method does the owner prefer? Do not purchase subscriptions on the basis of this plan.

## Implementation update

The owner subsequently authorized implementation, milestone commits and pushes. The local Python prototype is implemented. OneMap credentials are configured and website-backed return routing is verified. The owner accepted In Operation as accepting containers, Filling Fast as unsuitable and Bin Full as full. This replaces the earlier assumption that original telemetry timestamps were mandatory for every data source: website check time is shown separately, and underlying age stays unknown. Original timestamps are still mandatory for telemetry feeds. Exact entrances, broad automation/reuse permissions and the physical pilot remain unresolved. No subscriptions were purchased and no messages were sent to the operator. The earlier Workers/D1 scaffold is superseded by FastAPI/SQLite. See BUILD_PLAN.md for the current milestone status.

The owner further clarified that the latest website label should be treated as the most up-to-date status. The UI now uses that label as authoritative for recommendation eligibility and shows check age without requiring or repeatedly warning about an unavailable telemetry timestamp. The two-minute cache expiry and exclusions for unknown/full/filling-fast labels remain.
