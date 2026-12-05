# BCRSMap web app

The React and TypeScript frontend uses Vite and Leaflet. The Python backend supplies address search, verified machine labels and route recommendations. It also serves the production frontend on Render.

From the repository root, run `npm --prefix web ci`, start the Python backend, then run `npm --prefix web run dev`. Open the local URL printed by Vite. The development server forwards requests under `/api` to the backend on port 8765.

Run `npm --prefix web run build` to produce `web/dist`. The frontend checks are `typecheck`, `lint` and `format:check`. OneMap and Render credentials belong on the server.

See the [project README](../README.md) for setup and hosting, and the [validation notes](../docs/VALIDATION.md) for hosted tests.
