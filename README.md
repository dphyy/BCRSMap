# BCRSMap

A personal journey planner for Singapore that recommends a convenient Return Right beverage-container return machine along a walking and public-transport journey.

## Build goal

Given an origin, destination, departure time, transport preference and a return-containers toggle, recommend a feasible journey through a machine reported to be accepting returns, explain the extra time and boarding involved, and disclose the freshness of its availability data.

The first useful release supports returns before the first boarding or after the final alighting. Later releases consider existing transfers and optional intermediate MRT or bus interruptions.

## Project status

Planning only. No application, working live BCRS integration, API credentials or deployment is included yet. Live machine data access is the first feasibility gate; an open-source tracker is a reference, not proof of current upstream access.

## Planning documents

- [Build plan](docs/BUILD_PLAN.md): scope, milestones, acceptance criteria, backlog and release gates.
- [Architecture](docs/ARCHITECTURE.md): proposed stack, data contracts, routing, caching and request control.
- [Decisions and open questions](docs/DECISIONS.md): assumptions, evidence, risks and decisions to revisit.

## Intended experience

1. Search for or place origin and destination pins.
2. Choose mixed transit, rail only, bus only or walking, and whether to return containers.
3. Compare the normal journey with up to three return options, including added time, walking, boarding and machine status freshness.
4. Review the itinerary and refresh availability before departure.
5. If a machine becomes unavailable, find a suitable alternative or show an honest no-result state.

## Engineering approach

- Start with a mobile-friendly web application; add PWA installation after the basic journey works.
- Keep route scoring deterministic and explainable. An LLM is not needed for routing.
- Isolate upstream providers behind small adapters; preserve unknown and stale data explicitly.
- Use small commits, focused tests and CI checks. Never commit credentials, precise personal journey history or live tokens.
- Validate route quality on real journeys before broadening scope.

See the build plan for the proposed implementation sequence. All implementation milestones are currently unstarted.
