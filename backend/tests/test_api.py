import httpx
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


def test_live_without_credentials_is_explicitly_unavailable(tmp_path):
    app = create_app(Settings(db_path=str(tmp_path / "test.sqlite")))
    with TestClient(app) as client:
        response = client.post("/api/plan", json=payload(source="live"))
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
    import pytest

    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("BCRSMAP_OWNER_PASSWORD", "")
    with pytest.raises(ValueError, match="OWNER_PASSWORD"):
        Settings.load()
