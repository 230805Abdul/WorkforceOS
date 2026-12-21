"""Production pieces: serving the built frontend, the liveness check, hosted-database URLs, the app-user grants."""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import postgres_url
from app.frontend import FRONTEND_CSP
from app.main import create_app
from app.setup_app_user import grant_statements

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def site(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><div id=root></div>")
    (dist / "assets" / "index-abc123.js").write_text("console.log('app')")
    (dist / "favicon.svg").write_text("<svg/>")
    (tmp_path / "secret.txt").write_text("outside dist")
    return TestClient(create_app(rate_limits=None, frontend_dist=str(dist)), raise_server_exceptions=False)


@pytest.mark.parametrize("path", ["/", "/employees", "/admin/users", "/login?next=%2Fjobs"])
def test_app_pages_get_index_html_with_the_frontend_headers(site, path):
    r = site.get(path)
    assert r.status_code == 200 and "<div id=root>" in r.text
    assert r.headers["content-security-policy"] == FRONTEND_CSP
    assert r.headers["cache-control"] == "no-cache"
    assert r.headers["x-frame-options"] == "DENY"


def test_hashed_assets_are_cached_and_other_files_revalidated(site):
    asset = site.get("/assets/index-abc123.js")
    assert asset.status_code == 200 and "immutable" in asset.headers["cache-control"]
    assert site.get("/favicon.svg").headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("path", ["/../secret.txt", "/%2e%2e/secret.txt", "/assets/../../secret.txt"])
def test_files_outside_the_build_are_never_served(site, path):
    assert "outside dist" not in site.get(path).text


def test_api_keeps_its_json_and_strict_headers(site):
    missing = site.get("/api/no-such-endpoint")
    assert missing.status_code == 404 and missing.headers["content-type"].startswith("application/json")
    live = site.get("/api/live")
    assert live.json() == {"status": "ok"}
    assert live.headers["content-security-policy"].startswith("default-src 'none'")
    assert live.headers["cache-control"] == "no-store"


def test_frontend_csp_matches_frontend_security_headers_js():
    js = (ROOT / "frontend" / "security-headers.js").read_text()
    block = re.search(r"productionCsp = \[(.*?)\]\.join", js, re.S).group(1)
    assert "; ".join(re.findall(r'"([^"]+)"', block)) == FRONTEND_CSP


def test_missing_build_fails_loudly(tmp_path):
    with pytest.raises(RuntimeError, match="npm run build"):
        create_app(rate_limits=None, frontend_dist=str(tmp_path))


def test_without_a_frontend_only_the_api_is_served(client):
    assert client.get("/employees").status_code == 404
    assert client.get("/api/live").json() == {"status": "ok"}


@pytest.mark.parametrize("url, expected", [
    ("postgres://u:p@h.neon.tech/db?sslmode=require", "postgresql+psycopg://u:p@h.neon.tech/db?sslmode=require"),
    ("postgresql://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
    ("postgresql+psycopg://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
    ("sqlite:///./x.db", "sqlite:///./x.db"),
    ("", ""),
])
def test_hosted_postgres_urls_get_the_driver(url, expected):
    assert postgres_url(url) == expected


def test_grant_statements_fill_in_and_quote_the_names():
    statements = grant_statements("neondb", "neondb_owner", "workforceos_app")
    assert 'GRANT CONNECT ON DATABASE "neondb" TO "workforceos_app"' in statements
    assert 'REVOKE UPDATE, DELETE, TRUNCATE ON audit_events FROM "workforceos_app"' in statements
    assert all(":" not in s and "\\set" not in s and "--" not in s for s in statements)
    assert any('FOR ROLE "neondb_owner"' in s for s in statements)
