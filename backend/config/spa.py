"""Serve the built Vue app for browser routes."""

from pathlib import Path

from django.http import FileResponse, Http404, HttpResponse
from django.views.decorators.http import require_http_methods

# spa.py lives in backend/config; the Vue build lives at <repo>/frontend/dist.
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def _safe_dist_path(relative: str) -> Path:
    candidate = (FRONTEND_DIST / relative).resolve()
    try:
        candidate.relative_to(FRONTEND_DIST.resolve())
    except ValueError as exc:
        raise Http404("Not found") from exc
    return candidate


@require_http_methods(["GET", "HEAD"])
def spa_file(request, path=""):
    if request.method == "HEAD":
        return HttpResponse(status=200)
    if path:
        target = _safe_dist_path(path)
        if target.is_file():
            return FileResponse(target.open("rb"))
    index = FRONTEND_DIST / "index.html"
    if not index.is_file():
        raise Http404("Frontend build is missing")
    return HttpResponse(index.read_text(encoding="utf-8"), content_type="text/html; charset=utf-8")
