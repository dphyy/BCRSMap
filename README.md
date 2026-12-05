# BCRSMap

A personal Singapore journey planner with a **Python backend**. Compare an ordinary journey with a return stop, including extra time, walking and transit interruptions.

## What works

- FastAPI + SQLite backend; React/TypeScript + Leaflet frontend.
- Live OneMap address search and ordinary mixed-transit, MRT/LRT, bus and walking routes.
- Live return journeys using the official Return Right website: operating machines, access hours, timed detours and refresh. A real Raffles Hall–UTown walking journey has been verified.
- Journey search includes existing MRT–bus transfers by default. Compare added minutes against the fastest catchable ordinary itinerary found.
- Nearest machine search compares walking distances to available nearby machines. Familiar routes can be named and saved on this device.
- Shared provider rate limits, retry cooldowns, request budgets and machine caching.
- Responsive web interface, map pins, keyboard search and installable app shell.

**Website labels drive live availability:** “In Operation” is eligible; “Filling Fast” and “Bin Full” are excluded. The app reads rendered public cards in a local Chromium browser, checks published access hours, and routes to finder pins. Nearest searches and return journeys include a verified operating machine with no listed hours and flag it on the result. It shows website check time; the latest displayed label is treated as current, without inferring an exact capacity percentage. If a finder pin is missing, the app labels the geocoded address as an estimate. If collection fails, the ordinary route remains available with an explanation. An optional normalized feed is also supported; see [provider setup](docs/INTEGRATIONS.md).

## Run locally

Prerequisites: [uv](https://docs.astral.sh/uv/) and Node.js 24 LTS. Run from the repository root:

```sh
uv sync --locked
npm --prefix web ci
make browsers
npm --prefix web run build
uv run uvicorn bcrsmap.main:app --app-dir backend --host 127.0.0.1 --port 8765 --no-access-log
```

Open **http://127.0.0.1:8765**. Python serves the built frontend and `/api` together. The database is created automatically at `data/local/bcrsmap.sqlite`. `make browsers` installs Chromium in ignored `data/local/browsers` for live website collection. On Linux, Playwright may also require its documented system dependencies.

For live routing, copy `.env.example` to `.env.local` **only if you do not already have one**, set `ONEMAP_TOKEN`, and restart Python. Alternatively use `ONEMAP_EMAIL` plus `ONEMAP_PASSWORD` for token acquisition. An email alone cannot renew a token. Never put credentials into frontend environment variables or Git.

For frontend development, run `npm --prefix web run dev` in another terminal and open http://127.0.0.1:5173. It proxies API requests to Python on port 8765. Add `--reload` to the Python command during backend development.

## Checks

```sh
uv run ruff check backend
uv run ruff format --check backend
uv run pytest
npm --prefix web run lint
npm --prefix web run format:check
npm --prefix web run build
```

Or use `make check`. GitHub Actions runs the same checks. Tests use synthetic fixtures and mock transports; they never consume your live provider quota. See [validation evidence](docs/VALIDATION.md).

## Personal-use boundaries

Keep the server bound to `127.0.0.1`. Remote hosting needs owner authentication, HTTPS and persistent shared storage; those are not configured here. No subscriptions or hosted deployment are needed for this local prototype. API credentials remain in Python, journey history is not persisted, and transport preferences and explicitly saved familiar routes stay in the browser.

Website cards expire two minutes after their earliest check, not two minutes after a slow collection finishes. Telemetry feeds additionally require fresh original source timestamps. A bounded memory cache reuses walking routes and address lookups for five minutes and catchable transit schedules for up to 30 seconds. Journey searches reuse finder areas within their original two-minute lifetime. Each nearest-machine search reads the current status again. If you find a machine unavailable in person, you can skip it on this device for 30 minutes. Defaults are 2 requests/second and 300/day for OneMap, 1 request/second and 500/day for machine API requests, including those made by the website browser. These are application budgets, not statements of provider allowance. See [architecture](docs/ARCHITECTURE.md).

## Project documents

- [Build plan and milestone status](docs/BUILD_PLAN.md)
- [Architecture and cache/limiter decisions](docs/ARCHITECTURE.md)
- [Provider setup](docs/INTEGRATIONS.md)
- [Provider evidence and limitations](docs/FEASIBILITY.md)
- [Decisions and open questions](docs/DECISIONS.md)

A working local prototype is available. Physical access checks and an owner pilot remain outstanding. Website automation is not an officially supported data API; its layout or access rules can change. Private hosting is optional future work, not part of the local setup.
