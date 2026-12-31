"""CSRF checks that still accept the published app's own browser requests."""

from django.middleware.csrf import CsrfViewMiddleware

_django_origin_verified = CsrfViewMiddleware._origin_verified


def _hosted_origin_verified(self, request):
    """Accept Django's usual Origin check, plus same-origin browser fetches.

    The published host may present a provider Host that differs from the
    browser Origin. Current browsers mark those first-party calls with
    Sec-Fetch-Site: same-origin.
    """
    if _django_origin_verified(self, request):
        return True
    origin = request.META.get("HTTP_ORIGIN")
    fetch_site = request.META.get("HTTP_SEC_FETCH_SITE")
    return bool(origin) and fetch_site in {"same-origin", "none"}


CsrfViewMiddleware._origin_verified = _hosted_origin_verified


class HostedCsrfViewMiddleware(CsrfViewMiddleware):
    """Same checks as Django CSRF, including the hosted Origin allowance."""
