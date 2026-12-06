import asyncio
import base64
import hashlib
import json
import os
import secrets
import ssl
from contextlib import asynccontextmanager, nullcontext

import httpx
import truststore
from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .config import ROOT, Settings
from .models import PlanRequest, ProviderError, now_ms
from .network import Network
from .planner import plan, planning_seconds
from .providers import Machines, OneMap
from .storage import Store
from .website import WebsiteMachines


def create_app(settings: Settings | None = None, transport: httpx.AsyncBaseTransport | None = None):
    settings = settings or Settings.load()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store = Store(settings.db_path)
        store.prune()
        # Use OS certificate roots; TLS verification stays enabled.
        context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        async with httpx.AsyncClient(
            verify=context, timeout=10, transport=transport, follow_redirects=False
        ) as client:
            app.state.store = store
            app.state.network = Network(store, client)
            app.state.maps = OneMap(settings, app.state.network)
            app.state.machines = Machines(settings, store, app.state.network)
            app.state.website = WebsiteMachines(store, app.state.maps)
            app.state.inflight = {}
            yield
        store.close()

    app = FastAPI(title="BCRSMap", version="0.1.0", lifespan=lifespan)

    owner_token = base64.b64encode(f"owner:{settings.owner_password}".encode())
    allowed_origins = {settings.external_url} if settings.external_url else set()
    if not settings.owner_password:
        allowed_origins.update({"http://127.0.0.1:5173", "http://localhost:5173"})

    @app.middleware("http")
    async def request_controls(request: Request, call_next):
        if settings.owner_password and request.url.path != "/api/health":
            scheme, _, token = request.headers.get("authorization", "").partition(" ")
            if scheme.lower() != "basic" or not secrets.compare_digest(token.encode(), owner_token):
                return JSONResponse(
                    {"message": "Sign in to use your personal planner."},
                    status_code=401,
                    headers={
                        "WWW-Authenticate": 'Basic realm="BCRSMap"',
                        "Cache-Control": "no-store",
                    },
                )
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/") and origin not in allowed_origins:
            return JSONResponse(
                {"code": "forbidden", "message": "This request must come from BCRSMap."},
                status_code=403,
            )
        try:
            size = int(request.headers.get("content-length", "0"))
        except ValueError:
            return JSONResponse({"message": "Invalid request length."}, status_code=400)
        if request.method == "POST" and size > 20000:
            return JSONResponse(
                {"code": "invalid_request", "message": "Request too large."}, status_code=413
            )
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    @app.exception_handler(ProviderError)
    async def provider_error(_request, exc: ProviderError):
        status = (
            429
            if exc.code in {"rate_limited", "budget", "busy"}
            else 503
            if exc.code in {"not_configured", "unavailable", "unauthorized", "deadline"}
            else 422
        )
        return JSONResponse(
            {"code": exc.code, "message": exc.message, "retryAfter": exc.retry_after},
            status_code=status,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request, _exc):
        return JSONResponse(
            {
                "code": "invalid_request",
                "message": "Check your locations and route preferences. Both points must be in Singapore.",
            },
            status_code=422,
        )

    @app.get("/api/config")
    async def config():
        return {
            "routingReady": settings.routing_ready,
            "machinesReady": settings.machine_source == "website" or bool(settings.feed_url),
            "machineSource": settings.machine_source,
            "backend": "Python / FastAPI",
            "revision": os.getenv("RENDER_GIT_COMMIT", "")[:12],
        }

    @app.get("/api/health")
    async def health():
        return {"status": "ok", "backend": "python", "version": "0.1.0"}

    @app.get("/api/search")
    async def search(q: str = Query(min_length=2, max_length=100), source: str = "live"):
        if source != "live":
            raise ProviderError("invalid_request", "Only live journeys are supported.")
        return [p.model_dump() for p in await app.state.maps.search(q)]

    @app.get("/api/machines")
    async def machine_directory(source: str = "live"):
        if source != "live":
            raise ProviderError("invalid_request", "Only live journeys are supported.")
        machines = [] if settings.machine_source == "website" else await app.state.machines.get()
        return [m.model_dump(by_alias=True) for m in machines]

    async def plan_response(request, task, preview, withdrawn):
        if "application/x-ndjson" not in request.headers.get("accept", ""):
            return (await asyncio.shield(task)).model_dump(by_alias=True)

        # Preserve the HTTP error status if planning fails before any preview.
        await asyncio.wait((preview, task), return_when=asyncio.FIRST_COMPLETED)
        if task.done():
            return Response(
                task.result().model_dump_json(by_alias=True), media_type="application/json"
            )

        async def events():
            if preview.done() and not withdrawn.done() and not task.done():
                yield '{"preview":' + preview.result().model_dump_json(by_alias=True) + "}\n"
                await asyncio.wait((task, withdrawn), return_when=asyncio.FIRST_COMPLETED)
                if withdrawn.done() and not task.done():
                    yield '{"previewWithdrawn":true}\n'
            try:
                result = await asyncio.shield(task)
            except ProviderError as exc:
                yield json.dumps({"error": exc.message, "code": exc.code}) + "\n"
            else:
                yield '{"plan":' + result.model_dump_json(by_alias=True) + "}\n"

        return StreamingResponse(
            events(), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no"}
        )

    @app.post("/api/plan")
    async def journey(payload: PlanRequest, request: Request):
        if payload.source != "live":
            raise ProviderError("invalid_request", "Only live journeys are supported.")
        if payload.departure is not None and abs(payload.departure - now_ms()) > 60000:
            raise ProviderError(
                "invalid_request", "This prototype plans departures now. Please start a new search."
            )
        payload.departure = payload.departure or now_ms()
        # Hash only lives in memory; personal journey coordinates are not persisted.
        serialized = payload.model_dump(exclude={"departure"})
        key = hashlib.sha256(json.dumps(serialized, sort_keys=True).encode()).hexdigest()
        existing = app.state.inflight.get(key)
        if existing:
            return await plan_response(request, *existing)
        if len(app.state.inflight) >= 3:
            raise ProviderError(
                "busy", "A few journeys are already being planned. Please wait a moment."
            )
        timeout = planning_seconds(payload) + 2
        lease = now_ms() + (timeout + 3) * 1000 + secrets.randbelow(1000) / 1000
        if not app.state.store.acquire("journey", 500, 2, 100, now_ms(), lease):
            raise ProviderError("busy", "Please wait a moment before starting another journey.")

        preview = asyncio.get_running_loop().create_future()

        withdrawn = asyncio.get_running_loop().create_future()

        def withdraw_preview(identifier, checked):
            if preview.done() and not withdrawn.done():
                machine = preview.result().machine
                if (
                    machine.id == identifier
                    and (machine.capacity.website_checked_at or 0) <= checked
                ):
                    withdrawn.set_result(True)

        def first_option(candidate):
            if not preview.done():
                preview.set_result(candidate)

        async def run():
            router = app.state.maps.route

            async def directory():
                return await app.state.machines.get(fresh=payload.nearest)

            try:
                async with asyncio.timeout(timeout):

                    async def website_nearby(points):
                        machines = await app.state.website.get(points, nearest=payload.nearest)
                        return [machine for machine in machines if label_allows(machine)]

                    nearby = website_nearby if settings.machine_source == "website" else None
                    uses_finder = nearby is not None and (payload.returns or payload.nearest)
                    watch = (
                        app.state.website.watch_availability(withdraw_preview)
                        if uses_finder
                        else nullcontext()
                    )
                    with watch as label_allows:
                        result = await plan(
                            payload,
                            router,
                            directory,
                            nearby=nearby,
                            label_allows=label_allows,
                            on_option=first_option,
                        )
                    # A baseline assembled from finder detours can carry machine details
                    # in walk instructions even after removing its return leg.
                    if not uses_finder and not payload.nearest and payload.mode != "walk":
                        app.state.maps.remember_route(
                            payload.origin,
                            payload.destination,
                            payload.mode,
                            result.baseline,
                            improved=True,
                        )
                    return result
            except TimeoutError as exc:
                raise ProviderError(
                    "deadline", "Planning took too long. Please try again with fewer stopovers."
                ) from exc
            finally:
                app.state.store.release("journey", lease)
                app.state.inflight.pop(key, None)

        task = asyncio.create_task(run())
        app.state.inflight[key] = (task, preview, withdrawn)
        # The task is bounded even if the browser disconnects. Duplicate requests share it.
        return await plan_response(request, task, preview, withdrawn)

    frontend = ROOT / "web/dist"
    if frontend.is_dir():
        app.mount("/", StaticFiles(directory=frontend, html=True), name="frontend")
    return app


app = create_app()
