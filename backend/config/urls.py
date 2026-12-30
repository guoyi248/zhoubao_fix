"""Root URL configuration."""

from django.urls import include, path, re_path
from django.views.decorators.csrf import ensure_csrf_cookie
from django.http import JsonResponse

from config.spa import spa_file

# ── 健康检查 ──────────────────────────────────────────────


def health_live(request):
    """存活检查：进程能否响应。"""
    return JsonResponse({"status": "ok"})


def health_ready(request):
    """就绪检查：关键依赖是否可用。"""
    from django.db import connections
    from django.core.cache import cache

    checks = {"database": False, "cache": False}

    try:
        with connections["default"].cursor() as cur:
            cur.execute("SELECT 1")
        checks["database"] = True
    except Exception:
        pass

    try:
        cache.set("__healthcheck__", 1, 1)
        checks["cache"] = True
    except Exception:
        pass

    healthy = all(checks.values())
    status_code = 200 if healthy else 503
    return JsonResponse({"status": "ready" if healthy else "degraded", "checks": checks}, status=status_code)


@ensure_csrf_cookie
def csrf_token_view(request):
    """返回 CSRF Token。"""
    return JsonResponse({"detail": "CSRF cookie set"})


# ── URL 路由 ──────────────────────────────────────────────
from meetings import views as meetings_views
from system_config import views as system_config_views

urlpatterns = [
    # 健康检查
    path("health/live", health_live, name="health-live"),
    path("health/ready", health_ready, name="health-ready"),

    # CSRF & 公开品牌外观
    path("api/v1/auth/csrf", csrf_token_view, name="auth-csrf"),
    path("api/v1/branding/", system_config_views.public_branding_view, name="public-branding"),
    path("api/v1/branding/wallpaper", system_config_views.public_wallpaper_view, name="public-wallpaper"),

    # API v1
    path("api/v1/knowledge/", include("knowledge.urls")),
    path("api/v1/achievements/", include("achievements.urls")),
    path("api/v1/auth/", include("accounts.urls_auth")),
    path("api/v1/me/", include("accounts.urls_me")),
    path("api/v1/admin/", include("accounts.urls_admin")),
    path("api/v1/me/reports/", include("reporting.urls_me")),
    path("api/v1/admin/reports/", include("reporting.urls_admin")),
    path("api/v1/attachments/", include("attachments.urls")),
    path("api/v1/reports/", include("analysis.urls_reports")),
    path("api/v1/", include("analysis.urls")),
    path("api/v1/admin/team-summary/", include("analysis.urls_admin")),
    path("api/v1/admin/meetings/", include("meetings.urls")),
    path("api/v1/admin/action-items/<uuid:action_item_id>", meetings_views.update_action_item, name="update-action-item"),
    path("api/v1/me/private-plans/", include("private_plans.urls")),
    path("api/v1/admin/audit/", include("audit.urls")),
    path("api/v1/admin/config/", include("system_config.urls")),

    # Vue history routes and built assets. API and health stay on Django.
    re_path(r"^(?P<path>(?:assets|pet-webm)/.*)$", spa_file, name="spa-asset"),
    path("favicon.svg", spa_file, {"path": "favicon.svg"}, name="spa-favicon"),
    path("og.jpg", spa_file, {"path": "og.jpg"}, name="spa-og"),
    re_path(r"^(?P<path>.*)$", spa_file, name="spa-index"),
]
