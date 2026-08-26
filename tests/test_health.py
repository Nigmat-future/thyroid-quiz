"""M0 冒烟测试：health 端点返回 200。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def test_health_ok() -> None:
    client = TestClient(app)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "version" in body


def test_index_html_served() -> None:
    client = TestClient(app)
    resp = client.get("/")
    assert resp.status_code == 200
    assert "甲状腺" in resp.text


def test_public_pages_are_cached_at_cdn_but_revalidated_by_browser() -> None:
    # Given: public HTML contains no user-specific data.
    client = TestClient(app)

    # When: a browser requests a public auth page.
    resp = client.get("/forgot")

    # Then: browsers revalidate while Railway CDN can serve stale during origin wake-up.
    assert resp.headers["cache-control"] == (
        "public, max-age=0, s-maxage=3600, "
        "stale-while-revalidate=86400, stale-if-error=86400"
    )


def test_static_assets_are_cached_by_browser_and_cdn() -> None:
    # Given: static files are shared by all users.
    client = TestClient(app)

    # When: a browser requests the stylesheet.
    resp = client.get("/static/styles.css")

    # Then: both browser and Railway CDN may reuse it; deploys purge the CDN cache.
    assert resp.status_code == 200
    assert resp.headers["cache-control"] == (
        "public, max-age=3600, s-maxage=86400, "
        "stale-while-revalidate=604800, stale-if-error=604800"
    )
