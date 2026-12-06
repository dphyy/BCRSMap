import httpx
import pytest
from bcrsmap.config import Settings
from bcrsmap.demo import PLACES
from bcrsmap.main import create_app
from fastapi.testclient import TestClient


def payload(**changes):
    return {"origin": PLACES[0].model_dump(), "destination": PLACES[1].model_dump(), **changes}


def test_api_accepts_only_live_journeys_and_keeps_credentials_private(tmp_path):
    app = create_app(Settings(token="SECRET_TOKEN", db_path=str(tmp_path / "test.sqlite")))
    with TestClient(app) as client:
        config = client.get("/api/config")
        assert config.json()["routingReady"] is True
        assert "SECRET_TOKEN" not in config.text
        response = client.post("/api/plan", json=payload(source="demo"))
        assert response.status_code == 422
        assert response.json()["code"] == "invalid_request"
        assert "Cache-Control" in response.headers


def test_invalid_coordinates_rejected_and_external_origin_blocked(tmp_path):
    app = create_app(Settings(db_path=str(tmp_path / "test.sqlite")))
    with TestClient(app) as client:
        assert (
            client.post(
                "/api/plan", json=payload(origin={"name": "Elsewhere", "lat": 20, "lng": 30})
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/plan", json=payload(), headers={"Origin": "https://elsewhere.test"}
            ).status_code
            == 403
        )


@pytest.mark.parametrize("accept", ["application/json", "application/x-ndjson"])
def test_live_without_credentials_is_explicitly_unavailable(tmp_path, accept):
    app = create_app(Settings(db_path=str(tmp_path / "test.sqlite")))
    with TestClient(app) as client:
        response = client.post("/api/plan", json=payload(source="live"), headers={"Accept": accept})
        assert response.status_code == 503
        assert response.json()["code"] == "not_configured"


def test_live_machine_feed_is_never_substituted_with_demo(tmp_path):
    app = create_app(
        Settings(db_path=str(tmp_path / "test.sqlite")),
        httpx.MockTransport(lambda request: httpx.Response(403)),
    )
    with TestClient(app) as client:
        response = client.get("/api/machines?source=live")
        assert response.status_code == 503
        assert "demo-" not in response.text


def test_live_search_authenticates_without_disclosing_token(tmp_path):
    def provider(request):
        assert request.headers["Authorization"] == "PRIVATE_TOKEN"
        return httpx.Response(
            200,
            json={
                "results": [
                    {"LATITUDE": "1.30398", "LONGITUDE": "103.83224", "SEARCHVAL": "ORCHARD MRT"}
                ]
            },
        )

    app = create_app(
        Settings(token="PRIVATE_TOKEN", db_path=str(tmp_path / "test.sqlite")),
        httpx.MockTransport(provider),
    )
    with TestClient(app) as client:
        result = client.get("/api/search?q=Orchard&source=live")
        assert result.status_code == 200
        assert result.json()[0]["name"] == "ORCHARD MRT"
        assert "PRIVATE_TOKEN" not in result.text
        assert app.state.store.state("onemap")["count"] == 1


def test_hosted_planner_requires_owner_login_for_ui_and_api(tmp_path):
    app = create_app(
        Settings(
            owner_password="test-owner-password",
            external_url="https://planner.example",
            db_path=str(tmp_path / "test.db"),
        )
    )
    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200
        for path in ["/", "/api/config", "/api/search?q=Orchard"]:
            assert client.get(path).status_code == 401
        assert client.get("/api/config", auth=("owner", "wrong")).status_code == 401
        response = client.get(
            "/api/config",
            headers={"Origin": "https://planner.example"},
            auth=("owner", "test-owner-password"),
        )
        assert response.status_code == 200 and "test-owner-password" not in response.text


def test_hosted_startup_requires_a_password(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("BCRSMAP_OWNER_PASSWORD", "")
    with pytest.raises(ValueError, match="OWNER_PASSWORD"):
        Settings.load()


def test_stream_sends_a_verified_walk_before_the_final_ranked_plan(tmp_path):
    import asyncio
    import json

    from bcrsmap import demo

    app = create_app(Settings(db_path=str(tmp_path / "stream.sqlite")))
    with TestClient(app) as client:
        candidates = [m.model_copy(update={"source": "live"}) for m in demo.machines()[:3:2]]

        async def machines(*, fresh):
            assert fresh
            return candidates

        async def walk(origin, machine, mode, departure, deadline):
            if machine == candidates[1]:
                await asyncio.sleep(0.03)
            route = await demo.route(origin, machine, mode, departure, deadline)
            return route.model_copy(update={"source": "live"})

        app.state.machines.get = machines
        app.state.maps.route = walk
        response = client.post(
            "/api/plan", json=payload(nearest=True), headers={"Accept": "application/x-ndjson"}
        )
        assert response.status_code == 200
        preview, final = [json.loads(line) for line in response.text.splitlines()]
        assert preview["preview"]["id"] == candidates[0].id
        assert {o["id"] for o in final["plan"]["options"]} == {m.id for m in candidates}


async def test_overlapping_search_withdraws_the_preview_and_repeat_reads_finder():
    import asyncio
    import json

    from bcrsmap import demo
    from bcrsmap.models import now_ms

    app = create_app(Settings(machine_source="website", db_path=":memory:"))
    preview_sent, withdrawn_sent = asyncio.Event(), asyncio.Event()
    calls = 0
    card = dict(
        name="Fixture bin",
        address="Fixture 123456",
        status="In Operation",
        hours="24 Hrs",
        lat=PLACES[0].lat,
        lng=PLACES[0].lng,
    )

    async def collect(queries):
        nonlocal calls
        calls += 1
        checked = now_ms()
        if calls == 2:
            app.state.website._withdraw(card, checked)
            return []
        return [
            dict(card, checked_at=checked),
            dict(card, name="Other entrance", checked_at=checked, lng=card["lng"] + 0.001),
        ]

    async def walk(origin, destination, mode, departure, deadline):
        if destination.name == "Other entrance" and calls == 1:
            await asyncio.wait_for(withdrawn_sent.wait(), timeout=5)
        route = await demo.route(origin, destination, mode, departure, deadline)
        return route.model_copy(update={"source": "live"})

    async def postal(point):
        return "123456"

    async def observed(scope, receive, send):
        async def record(event):
            body = event.get("body", b"")
            if body.startswith(b'{"preview":'):
                preview_sent.set()
            elif body.startswith(b'{"previewWithdrawn":'):
                withdrawn_sent.set()
            await send(event)

        await app(scope, receive, record)

    async with app.router.lifespan_context(app):
        app.state.maps.route = walk
        app.state.maps.nearby_postal = postal
        app.state.website._collect = collect
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=observed), base_url="http://planner.test"
        ) as client:
            body = payload(nearest=True)
            headers = {"Accept": "application/x-ndjson"}
            pending = asyncio.create_task(client.post("/api/plan", json=body, headers=headers))
            await asyncio.wait_for(preview_sent.wait(), timeout=5)
            duplicate = asyncio.create_task(client.post("/api/plan", json=body, headers=headers))
            await asyncio.sleep(0.51)
            other = await client.post("/api/plan", json={**body, "origin": PLACES[2].model_dump()})
            assert other.json()["code"] == "no_route"
            for result in await asyncio.gather(pending, duplicate):
                preview, withdrawn, final = map(json.loads, result.text.splitlines())
                assert preview["preview"]["machine"]["name"] == card["name"]
                assert withdrawn == {"previewWithdrawn": True}
                assert [o["machine"]["name"] for o in final["plan"]["options"]] == [
                    "Other entrance"
                ]
            assert calls == 2 and not app.state.website._active_checks
            await asyncio.sleep(0.51)
            repeat = await client.post("/api/plan", json=body)
            assert calls == 3 and repeat.json()["options"][0]["machine"]["name"] == card["name"]
            assert not app.state.store.connection.execute("SELECT key FROM cache").fetchall()
