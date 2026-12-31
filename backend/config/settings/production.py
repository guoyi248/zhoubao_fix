"""
生产环境设置。
所有敏感值从环境变量读取，不允许硬编码。
"""

from .base import *  # noqa: F403

DEBUG = False

def _hosted_allowed_hosts():
    hosts = [
        "localhost",
        "127.0.0.1",
        "[::1]",
        "testserver",
        "zhoubao-fix.apps.grok.bot",
        ".apps.grok.bot",
        ".vercel.app",
    ]
    for value in (
        os.environ.get("VERCEL_URL"),
        os.environ.get("VERCEL_PROJECT_PRODUCTION_URL"),
        os.environ.get("CURSOR_APP_HOST"),
    ):
        if value:
            hosts.append(value.replace("https://", "").replace("http://", "").split("/")[0])
    return hosts


_allowed = os.environ.get("DJANGO_ALLOWED_HOSTS", "").strip()  # noqa: F405
ALLOWED_HOSTS = [h for h in _allowed.split(",") if h] if _allowed else _hosted_allowed_hosts()

CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o]  # noqa: F405
for _origin_host in (
    os.environ.get("VERCEL_URL"),
    os.environ.get("VERCEL_PROJECT_PRODUCTION_URL"),
    os.environ.get("CURSOR_APP_HOST"),
):
    if _origin_host:
        _origin = _origin_host if _origin_host.startswith("http") else f"https://{_origin_host}"
        if _origin not in CSRF_TRUSTED_ORIGINS:
            CSRF_TRUSTED_ORIGINS.append(_origin)

CORS_ALLOWED_ORIGINS = CSRF_TRUSTED_ORIGINS
CORS_ALLOW_CREDENTIALS = True

# 内网 HTTP 部署保持原样；Grok Build 的 HTTPS 托管打开安全 cookie。
_hosted_https = bool(os.environ.get("CURSOR_APP_ID"))  # noqa: F405
SESSION_COOKIE_SECURE = _hosted_https
CSRF_COOKIE_SECURE = _hosted_https
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False  # 前端 SPA 需要读取 CSRF cookie
CSRF_COOKIE_SAMESITE = "Lax"
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_HSTS_SECONDS = 0

# 静态文件（Django 5.2+ 使用 STORAGES）
STATIC_ROOT = BASE_DIR / "staticfiles"  # noqa: F405
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage",
    },
}

# 跨 Worker 共享缓存（用于 Session、密码重置令牌、限流与 GitHub 树缓存）
_redis_url = os.environ.get("CACHE_REDIS_URL") or os.environ.get("REDIS_URL")  # noqa: F405
if _redis_url:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": _redis_url,
            "KEY_PREFIX": "weekly_report",
        }
    }
else:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "weekly-report",
        }
    }

# Celery
if os.environ.get("REDIS_URL"):  # noqa: F405
    CELERY_BROKER_URL = os.environ["REDIS_URL"]  # noqa: F405
    CELERY_RESULT_BACKEND = os.environ.get(  # noqa: F405
        "CELERY_RESULT_BACKEND",
        "redis://redis:6379/1",
    )
else:
    CELERY_BROKER_URL = "memory://"
    CELERY_RESULT_BACKEND = "cache+memory://"
    CELERY_TASK_ALWAYS_EAGER = True
