# BCRSMap

Plan a trip through a Singapore Return Right machine, or find a machine you can walk to from your current location. The owner-only app runs on Render Free and also works locally. [Open BCRSMap](https://bcrsmap.onrender.com/)

## What works

- FastAPI + SQLite backend; React/TypeScript + Leaflet frontend.
- Live OneMap address search and ordinary mixed-transit, MRT/LRT, bus and walking routes.
- Return-aware journeys check the official machine label, opening hours at estimated arrival, walking access and the onward connection. Each itinerary shows the ordinary journey for comparison.
- Journey search includes existing MRT–bus transfers by default. Compare added minutes against the fastest catchable ordinary itinerary found.
- Nearest machine searches check up to ten finder cards and show up to three eligible machines, sorted by OneMap walking distance. The finder’s distance order can differ, especially around malls with several entrances. Familiar routes can be named and saved on this device.
- Shared provider rate limits, retry cooldowns, request budgets and machine caching.
- Responsive web interface, map pins, keyboard search and installable app shell.

**Website labels drive live availability:** “In Operation” is eligible; “Filling Fast” and “Bin Full” are excluded. The Python server reads rendered public cards in Chromium, checks published access hours, and routes to finder pins. Nearest searches and return journeys include a verified operating machine with no listed hours and flag it on the result. It shows website check time; the latest displayed label is treated as current, without inferring an exact capacity percentage. If a finder pin is missing, the app labels the geocoded address as an estimate. If a journey lookup fails, the app can use other areas with verified labels or show the ordinary route with an explanation. A nearest-machine search needs a fresh check. An optional normalized feed is also supported; see [provider setup](docs/INTEGRATIONS.md).

The hosted checks covered several public locations. Successful nearest searches took about 38–42 seconds on Render Free. See the [regional results and finder comparisons](docs/VALIDATION.md#regional-acceptance-checks-on-render).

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

The local server binds to `127.0.0.1`. For access from a phone away from home, use the Render deployment below. API credentials remain in Python, journey history is not persisted, and transport preferences and explicitly saved familiar routes stay in the browser.

Website cards expire two minutes after their earliest check, not two minutes after a slow collection finishes. Telemetry feeds additionally require fresh original source timestamps. A bounded memory cache reuses walking routes and address lookups for five minutes and catchable transit schedules for up to 30 seconds. Journey searches reuse finder areas within their original two-minute lifetime. Each nearest-machine search reads the current status again. If you find a machine unavailable in person, you can skip it on this device for 30 minutes. Defaults are 2 requests/second and 300/day for OneMap, 1 request/second and 500/day for machine API requests, including those made by the website browser. These are application budgets, not statements of provider allowance. See [architecture](docs/ARCHITECTURE.md).

## Project documents

- [Build plan and milestone status](docs/BUILD_PLAN.md)
- [Architecture and cache/limiter decisions](docs/ARCHITECTURE.md)
- [Provider setup](docs/INTEGRATIONS.md)
- [Provider evidence and limitations](docs/FEASIBILITY.md)
- [Decisions and open questions](docs/DECISIONS.md)

The hosted and local prototypes are available. The regional checks and their limitations are recorded in the [validation notes](docs/VALIDATION.md). Physical access checks and the owner pilot remain outstanding. Website automation is not an officially supported data API; its layout or access rules can change.

## Deploy your personal planner on Render

The included Blueprint runs the Python API, React frontend and headless Chromium in one Docker service in Singapore. It uses the Free instance on a Hobby workspace.

1. In Render, choose **New → Blueprint**, connect your GitHub account, and select **dphyy/BCRSMap**, branch **main**. Use the root `render.yaml`.
2. Enter your current `ONEMAP_TOKEN` when prompted. The Blueprint generates a separate `BCRSMAP_OWNER_PASSWORD` for the website login.
3. Confirm the preview shows one **Free** web service with no disk, then apply the Blueprint.
4. Once the service is **Live**, open its HTTPS address. Sign in as `owner` with the generated password from the service’s **Environment** tab.
5. Try **Nearest machine** from a starting point of your choice, then plan a journey to Raffles Hall with returns enabled. Check live labels and opening hours on the cards. An ordinary route with a machine-check error indicates the hosted service could reach OneMap but could not complete the Return Right search.

Render sleeps after 15 minutes without incoming traffic. The first visit after that can take about a minute. Spin-downs, restarts and redeploys clear SQLite machine observations and the planner’s daily request counters. Provider quotas still apply. Saved familiar routes stay in your browser. [Render Free limits](https://render.com/docs/free)

The public `/api/health` endpoint confirms service startup. The planner and provider-backed API require the owner login. If OneMap rejects an expired token, replace it in Render and redeploy. For automatic token renewal, configure `ONEMAP_EMAIL` and `ONEMAP_PASSWORD` and clear `ONEMAP_TOKEN`. [Render Blueprints](https://render.com/docs/infrastructure-as-code)
