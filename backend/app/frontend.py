"""Serve the built React app (frontend/dist) from FastAPI in production, so the site and the API share one origin.

* Files that exist (JavaScript, CSS, fonts, icons) are sent as they are. Vite puts a content hash in the names of
  everything under /assets/, so those may be cached for a year; index.html is revalidated on every visit.
* Any other path that isn't under /api/ gets index.html, and React Router shows the page (/employees, /admin/users...).
* The headers are the PRODUCTION set from frontend/security-headers.js (tests/test_frontend.py keeps the two in sync).
  The API keeps its own stricter headers (app/security/headers.py).
"""
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from app.errors import ApiError

FRONTEND_CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self'",
    "img-src 'self' data:",
    "font-src 'self' data:",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])

FRONTEND_HEADERS = {
    "Content-Security-Policy": FRONTEND_CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "accelerometer=(), browsing-topics=(), camera=(), display-capture=(), geolocation=(), "
                          "gyroscope=(), magnetometer=(), microphone=(), payment=(), usb=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}


def mount_frontend(app: FastAPI, dist: str) -> None:
    root = Path(dist).resolve()
    index = root / "index.html"
    if not index.is_file():
        raise RuntimeError(f"FRONTEND_DIST={dist!r} has no index.html. Run `npm run build` in frontend/ first.")

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def frontend(path: str):
        if path == "api" or path.startswith("api/"):
            raise ApiError(404, "Not found")  # unknown API paths stay JSON 404s, never the HTML page
        file = (root / path).resolve()
        if path and file.is_file() and file.is_relative_to(root):  # is_relative_to: no ../ escapes
            cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
            return FileResponse(file, headers={**FRONTEND_HEADERS, "Cache-Control": cache})
        return FileResponse(index, headers={**FRONTEND_HEADERS, "Cache-Control": "no-cache"})
