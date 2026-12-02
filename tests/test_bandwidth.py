"""Bandwidth fix — Render's free workspace allows 5 GB/month of
outbound bandwidth, so response size and cacheability are the budget.

Acceptance:
- the home page references the WebP portraits, not the PNGs
- /static/img/ responses cache for 30 days as immutable
- /static/css/ and /static/js/ responses cache for one day
- HTML responses are gzip-encoded when the client accepts gzip
- non-static HTML still sends Cache-Control: no-store (v3.6 rule —
  the bandwidth fix must not weaken it)
"""

from fastapi.testclient import TestClient

from app.main import app


def test_home_references_webp_portraits():
    home = TestClient(app).get("/").text
    assert "/static/img/characters/hackerp.webp" in home
    assert home.count("/static/img/characters/") == 12
    assert ".png" not in home.split('id="battalion"')[1].split("</section>")[0]


def test_static_images_cache_immutable():
    r = TestClient(app).get("/static/img/characters/hackerp.webp")
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/webp"
    assert r.headers["cache-control"] == (
        "public, max-age=2592000, immutable"
    )


def test_static_css_and_js_cache_one_day():
    client = TestClient(app)
    for path in ("/static/css/style.css", "/static/js/home.js"):
        r = client.get(path)
        assert r.status_code == 200
        assert r.headers["cache-control"] == "public, max-age=86400"


def test_html_is_gzipped_when_accepted():
    r = TestClient(app).get("/", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200
    assert r.headers["content-encoding"] == "gzip"


def test_html_still_no_store():
    r = TestClient(app).get("/")
    assert r.status_code == 200
    assert r.headers["cache-control"] == (
        "no-store, no-cache, must-revalidate"
    )
