"""The API container also serves the landing page and dashboard."""

import os
import sys
from contextlib import nullcontext
from email.message import Message
from types import SimpleNamespace
from urllib.error import HTTPError, URLError

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["ENVIRONMENT"] = "development"
os.environ["MIZAN_API_KEY"] = "test-secret-key"

from fastapi.testclient import TestClient  # noqa: E402

from app import container_health  # noqa: E402
from app.main import LANDING_DIR, _landing_directory, app  # noqa: E402

client = TestClient(app)


def test_landing_directory_is_discovered():
    assert LANDING_DIR is not None
    assert (LANDING_DIR / "index.html").is_file()


def test_configured_landing_directory_is_required(monkeypatch, tmp_path):
    monkeypatch.setenv("MIZAN_LANDING_DIR", str(tmp_path))
    with pytest.raises(RuntimeError, match="does not contain index.html"):
        _landing_directory()
    (tmp_path / "index.html").write_text("<html></html>")
    assert _landing_directory() == tmp_path


def test_image_healthcheck_probes_the_existing_frontend(monkeypatch):
    def open_from_app(url, *, timeout):
        assert url.startswith(container_health.ORIGIN)
        response = client.get(url.removeprefix(container_health.ORIGIN))
        headers = Message()
        headers["Content-Type"] = response.headers.get("content-type", "application/octet-stream")
        return patch_response(response.status_code, headers, response.content)

    monkeypatch.setattr(container_health, "urlopen", open_from_app)
    container_health.check()

    def api_only(url, *, timeout):
        if url.endswith("/health"):
            return open_from_app(url, timeout=timeout)
        headers = Message()
        headers["Content-Type"] = "application/json"
        return patch_response(404, headers, b'{"detail":"Not Found"}')

    monkeypatch.setattr(container_health, "urlopen", api_only)
    with pytest.raises(RuntimeError, match="Unexpected response for /$"):
        container_health.check()


def test_startup_probe_retries_connection_refused_only(monkeypatch):
    attempts = []
    delays = []

    def opening(url, *, timeout):
        attempts.append(url)
        if len(attempts) == 1:
            raise URLError(ConnectionRefusedError("not listening"))
        if url.endswith("/health"):
            headers = Message()
            headers["Content-Type"] = "application/json"
            return patch_response(200, headers, b'{"status":"ok"}')
        raise HTTPError(url, 404, "Not Found", None, None)

    monkeypatch.setattr(container_health, "urlopen", opening)
    monkeypatch.setattr(container_health, "sleep", delays.append)
    with pytest.raises(RuntimeError, match=r"^/: HTTP 404$"):
        container_health.wait_for_startup(30)
    assert attempts == [container_health.ORIGIN + path for path in ("/health", "/health", "/")]
    assert delays == [1]


def patch_response(status, headers, body):
    return nullcontext(SimpleNamespace(status=status, headers=headers, read=lambda size: body[:size]))


def test_landing_and_dashboard_are_served_from_the_root():
    landing = client.get("/")
    assert landing.status_code == 200
    assert "text/html" in landing.headers["content-type"]
    assert "/demo-requests" in landing.text

    dashboard = client.get("/dashboard.html")
    assert dashboard.status_code == 200
    assert "dashboard.js" in dashboard.text

    assert client.get("/styles.css").status_code == 200
    assert client.get("/dashboard.js").status_code == 200


def test_contract_rehearsal_is_public_and_linked_from_the_homepage():
    assert 'href="rehearsal.html"' in client.get("/").text
    rehearsal = client.get("/rehearsal.html")
    assert rehearsal.status_code == 200
    assert "داده‌های ساختگی" in rehearsal.text
    for asset in ("rehearsal.js", "rehearsal.css"):
        assert asset in rehearsal.text
        assert client.get(f"/{asset}").status_code == 200


def test_decision_lab_is_linked_and_served_in_persian():
    for path in ("/", "/rehearsal.html"):
        assert 'href="scenario-lab.html"' in client.get(path).text
    page = client.get("/scenario-lab.html")
    assert page.status_code == 200
    assert 'lang="fa" dir="rtl"' in page.text
    assert "منبع و فرض‌های شبیه‌سازی" in page.text
    assert client.get("/scenario-lab.test.cjs").status_code == 404


def test_source_and_test_files_are_not_exposed():
    for path in ("/dashboard.test.cjs", "/rehearsal.test.cjs", "/README.md", "/package.json"):
        assert client.get(path).status_code == 404


def test_api_routes_win_over_the_static_mount():
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/me").status_code == 401
    assert client.post("/demo-requests", json={}).status_code == 422


def test_unknown_paths_do_not_fall_back_to_the_landing_page():
    response = client.get("/does-not-exist")
    assert response.status_code == 404
    assert "<html" not in response.text.lower()


def test_security_headers_are_set_for_pages_and_api_responses():
    for path in ("/", "/health"):
        headers = client.get(path).headers
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["referrer-policy"] == "no-referrer"
        assert headers["x-frame-options"] == "DENY"
