# BCRSMap

A personal Singapore journey planner with a **Python backend**. Compare an ordinary journey with a return stop, including extra time, walking and transit interruptions.

## What works

- FastAPI + SQLite backend; React/TypeScript + Leaflet frontend.
- Live OneMap address search and ordinary mixed-transit, MRT/LRT, bus and walking routes.
- Live return journeys using the official Return Right website: operating machines, access hours, timed detours and refresh. A real Raffles Hall–UTown walking journey has been verified.
- Separate **demo** journeys with synthetic machines for trying all modes, stopovers and unavailable-machine fallback.
- Shared provider rate limits, retry cooldowns, request budgets and machine caching.
- Responsive web interface, map pins, keyboard search and installable app shell.

**Website labels drive live availability:** “In Operation” is eligible; “Filling Fast” and “Bin Full” are excluded. The app reads rendered public cards in a local Chromium browser, checks access hours, and geocodes their published addresses. It shows website check time; the latest displayed label is treated as current, without inferring an exact capacity percentage. Pins are address estimates. If collection fails, the ordinary route remains available with an explanation. Demo machines are imaginary. An optional normalized feed is also supported; see [provider setup](docs/INTEGRATIONS.md).

## Run locally

Prerequisites: [uv](https://docs.astral.sh/uv/) and Node.js 24 LTS. Run from the repository root:

```sh
uv sync --locked
npm --prefix web ci
make browsers
npm --prefix web run build
uv run uvicorn bcrsmap.main:app --app-dir backend --host 127.0.0.1 --port 8765 --no-access-log
```

Open **http://127.0.0.1:8765**. Demo mode needs no credentials. Python serves the built frontend and `/api` together. The database is created automatically at `data/local/bcrsmap.sqlite`. `make browsers` installs Chromium in ignored `data/local/browsers`; it is needed for live website collection, not demo mode. On Linux, Playwright may also require its documented system dependencies.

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

Keep the server bound to `127.0.0.1`. Remote hosting needs owner authentication, HTTPS and persistent shared storage; those are not configured here. No subscriptions or hosted deployment are needed for this local prototype. API credentials remain in Python, journey history is not persisted, and only mode/extra-time preferences are saved in the browser.

Website cards expire two minutes after their earliest check, not two minutes after a slow collection finishes. Telemetry feeds additionally require fresh original source timestamps. OneMap routes are not persistently cached pending policy review. Defaults are 2 requests/second and 300/day for OneMap, 1 request/second and 500/day for machine API requests, including those made by the website browser. These are application budgets, not statements of provider allowance. See [architecture](docs/ARCHITECTURE.md).

## Project documents

- [Build plan and milestone status](docs/BUILD_PLAN.md)
- [Architecture and cache/limiter decisions](docs/ARCHITECTURE.md)
- [Provider setup](docs/INTEGRATIONS.md)
- [Provider evidence and limitations](docs/FEASIBILITY.md)
- [Decisions and open questions](docs/DECISIONS.md)

A working local prototype is available. Physical access checks and an owner pilot remain outstanding. Website automation is not an officially supported data API; its layout or access rules can change. Private hosting is optional future work, not part of the local setup.
