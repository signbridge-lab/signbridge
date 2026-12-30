import pytest
from fastapi.testclient import TestClient

from server.main import app, web_origins

KIOSK = "http://localhost:8080"


@pytest.mark.parametrize("origin", [KIOSK, "http://localhost:8081"])
def test_web_screen_can_read_books(origin):
    with TestClient(app) as client:
        response = client.get("/books", headers={"Origin": origin})

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


def test_web_screen_can_send_json():
    with TestClient(app) as client:
        response = client.options(
            "/songs",
            headers={
                "Origin": KIOSK,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == KIOSK


def test_unlisted_address_is_not_allowed():
    with TestClient(app) as client:
        response = client.get("/books", headers={"Origin": "http://example.com"})

    assert "access-control-allow-origin" not in response.headers


def test_addresses_can_be_changed_by_environment(monkeypatch):
    monkeypatch.setenv(
        "SIGNBRIDGE_WEB_ORIGINS", "http://192.168.1.45:8080/, http://localhost:8080"
    )
    assert web_origins() == ["http://192.168.1.45:8080", "http://localhost:8080"]


def test_empty_setting_uses_default(monkeypatch):
    monkeypatch.setenv("SIGNBRIDGE_WEB_ORIGINS", "")
    assert web_origins() == ["http://localhost:8080", "http://localhost:8081"]
