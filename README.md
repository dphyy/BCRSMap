# BCRSMap

BCRSMap is a personal route planner for Singapore’s Beverage Container Return Scheme (BCRS). If you’re carrying empty bottles or cans, it helps you find a Return Right reverse vending machine on a trip you’re already making and shows how much time the stop would add. You can also use it to find the shortest walk to a nearby machine that is accepting containers.

The [hosted planner](https://bcrsmap.onrender.com/) requires an owner login. You can also [run your own copy locally](#run-locally).

## Plan a journey with a return stop

1. Open **Plan a journey** and choose your start and destination. Search for a place or postal code, pick a point on the map, or use your current location as the start.
2. Choose mixed transit, MRT/LRT, bus or walking. Switch on **Return containers**. Under **Options**, the default **Include existing MRT–bus transfers** lets you return containers during a transfer you already need. The default return time, **N/A · Fastest journey**, allows two minutes at the machine and shows the earliest arrival among the eligible routes checked. Choose 2, 3, 5 or 10 minutes if you want a fixed allowance.
3. Select **Find my route**. Compare the return options with the fastest ordinary journey the planner found for the same departure. Each option shows the machine, added time, walking and any extra boarding. An initial route can appear while the planner checks the other candidates. The final list ranks the routes checked within the time limit.

For example, on a trip from **Tampines Mall to Raffles Hall**, the planner can check for a machine before you board at Tampines MRT, during an existing MRT–bus transfer or near Raffles Hall. If transit directions to a machine would add an unnecessary boarding, the planner also checks whether you can reach it on foot at either end of the ordinary journey. The recommendation depends on the latest machine labels and the connections you can catch after returning your containers. You can save a familiar origin and destination under a name of your choice on the same device.

## Find a nearby machine

Open **Nearest machine**, choose a starting point and select **Find nearest machine**. The app checks up to ten nearby finder listings and shows up to three eligible machines, ranked by OneMap walking distance. A machine across the road can look closer on the official map yet require a longer walk to reach a crossing. Select a result for directions and the machine address. While the planner compares walks, it can show the first verified route on the map. If a nearby machine is operating but its access hours or walking directions prevent a recommendation, its name, address and reason appear under **Other nearby machines**.

## How availability works

The planner uses the latest label it reads on the official Return Right finder. **In Operation** means the machine is accepting containers. **Filling Fast**, **Bin Full**, offline and unrecognised statuses are excluded from recommendations. The app checks published opening hours against your estimated arrival and flags machines whose hours are unknown. Each result shows when the website was checked. The label can change before you arrive.

Each new nearest-machine or return-journey search checks the finder again. Within one search, verified stops from a completed area remain usable if a later area times out. Repeating a return journey can therefore take as long as a fresh finder visit. If no stop can be verified, the journey view can still show the ordinary route. In hosted checks across several parts of Singapore, successful nearby searches took about 38–42 seconds. [Regional checks and finder comparisons](docs/VALIDATION.md#regional-acceptance-checks-on-render)

## How it’s built

A Python FastAPI backend uses OneMap for address search and routing, reads the public Return Right finder with Chromium, and uses SQLite to coordinate request limits. Finder results live only in the active search on the server. A React and TypeScript frontend uses Leaflet to display walking paths, MRT lines, bus services and machine pins on desktop and mobile. [Architecture](docs/ARCHITECTURE.md) · [Provider setup](docs/INTEGRATIONS.md)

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

The Render configuration uses the Return Right website. BCRS restricts caching and external links and sets conditions on reuse. An owner login limits the audience. Written clearance for hosted collection and display is still unconfirmed. Ordinary routing works independently. Both recycling features also support an operator-approved feed. Read the [provider terms review](docs/INTEGRATIONS.md#provider-terms-review--6-december-2026) before enabling machine lookups on a host.

The local server binds to `127.0.0.1`. For access from a phone away from home, use the Render deployment below. API credentials remain in Python, journey history is not persisted, and transport preferences and explicitly saved familiar routes stay in the browser.

The server discards finder data after each search. The result on screen shows its original check time and needs refreshing after two minutes. A newer full-bin observation withdraws that machine from overlapping searches, including an already visible preview. OneMap address and walking responses can be reused for five minutes, and catchable transit schedules for up to 30 seconds. The optional telemetry feed requires fresh original source timestamps. If you find a machine unavailable in person, you can skip it on this device for 30 minutes. Defaults are 2 requests/second and 300/day for OneMap, 1 request/second and 500/day for machine API requests, including those made by the website browser. These are application budgets, not statements of provider allowance. See [architecture](docs/ARCHITECTURE.md).

## Suggested improvements

1. **Connect an operator-approved machine API.** Return Right publishes a consumer finder. A review on 6 December 2026 found no public developer documentation for live third-party machine status. If BCRS supplies authorised locations, hours and timestamped availability, connect them through the existing feed adapter. This would eliminate Chromium startup and waiting for the finder to render. Measure end-to-end latency and requests per machine before claiming a speed improvement. [Feed requirements and provider review](docs/INTEGRATIONS.md)
2. **Cache machine data only with explicit permission.** If BCRS authorises it, keep stable locations and hours separately from fast-changing status. Agree on retention for each field, preserve the original check time and invalidate unavailable machines promptly. Permission would determine whether the former two-minute cache is appropriate.
3. **Show the ordinary route while return stops load.** The backend already computes it first. Showing it immediately would give the traveller a usable itinerary while verified return options arrive.
4. **Measure each stage of a search.** Collect aggregate durations for finder lookup, OneMap routing, first visible route and final results. Compare first and repeat searches without logging personal coordinates or machine records. [Current fixture measurements](docs/VALIDATION.md#finder-cache-removal)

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
5. Try **Nearest machine** from **Tampines Mall**. Then choose **Plan a journey**, keep Tampines Mall as your starting point, enter **Raffles Hall** as your destination and switch on **Return containers**. Check live labels and opening hours on the cards. An ordinary route with a machine-check error indicates the hosted service could reach OneMap but could not complete the Return Right search.

Render sleeps after 15 minutes without incoming traffic. The first visit after that can take about a minute. Spin-downs, restarts and redeploys clear the planner’s local request counters and any optional feed cache. Provider quotas still apply. Saved familiar routes stay in your browser. [Render Free limits](https://render.com/docs/free)

The public `/api/health` endpoint confirms service startup. The planner and provider-backed API require the owner login. If OneMap rejects an expired token, replace it in Render and redeploy. For automatic token renewal, configure `ONEMAP_EMAIL` and `ONEMAP_PASSWORD` and clear `ONEMAP_TOKEN`. [Render Blueprints](https://render.com/docs/infrastructure-as-code)
