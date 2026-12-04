# Prototype validation

Local checks on 5 December 2026. These results do not establish actual machine availability or real-world journey quality.

## Automated

- All 63 Python rule/provider/planner/API tests pass, using synthetic fixtures and HTTPX mock transports.
- SQLite tests verify request coordination across two database connections, concurrency slots, budgets, shared cooldown and cache-miss deduplication.
- Retry tests cover no 403 retry, 429 cooldown, escalating backoff, attempt accounting and malformed JSON.
- Partial-feed tests preserve known metadata without treating missing observations as current availability. Failed refreshes retain metadata and do not renew status.
- Routing tests cover pedestrian barriers, opening after departure, closing during the return, all modes, return-off behaviour, dwell/onward timing, extra-time limits, excluded-machine fallback, stale operating status, source isolation, and optional rail versus bus stopovers.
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

GitHub Actions passed for the preceding milestone `343fe42`: [workflow result](https://github.com/dphyy/BCRSMap/actions/runs/47382610922). The website milestone uses the same workflow; inspect the repository Actions page for its result.

## Remaining release checks

- Extend live verification to a timestamped comparison of at least three collected machines and real transit return journeys. A supported feed with original source age and material-specific capacity remains preferable if available; website labels do not expose those fields.
- Complete the ten-trip personal pilot and real return attempts from BUILD_PLAN.md. No physical journey has been performed by this agent.
- Validate actual station exits, pedestrian barriers, transfer behaviour and fare implications before relying on intermediate stopovers.
- Confirm effective OneMap account quotas and storage rights. Persistent address/route caching remains disabled.
- Owner authentication and persistent hosting are required before remote deployment. Loopback local use is the current supported setup.
- Browser automation was a manual acceptance pass, not an unattended browser test suite. Offline installation and geolocation permission behaviour still need testing on the owner's phone.

## Recovery

Stop the Python process with Ctrl-C. To reset the disposable application cache, stop Python and move `data/local/bcrsmap.sqlite` and its `-wal`/`-shm` companions aside together; do not do this while running. Restarting recreates the schema. Keep `.env.local` private and unchanged. Use Git commits to revert code; do not reset shared history. Schema changes should include forward migrations and backup instructions before storing irreplaceable data.
