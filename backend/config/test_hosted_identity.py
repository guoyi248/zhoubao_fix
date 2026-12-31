import os
from unittest.mock import patch

import pytest
from django.test import RequestFactory

from accounts.models import AccountStatus, User, UserRole
from config.hosted_identity import HostedIdentityMiddleware, user_for_hosted_identity


@pytest.mark.django_db
def test_hosted_identity_creates_admin_once():
    identity = {"sub": "user:viewer-1", "name": "预览用户", "email": "viewer@example.com"}
    first = user_for_hosted_identity(identity)
    second = user_for_hosted_identity(identity)
    assert first is not None and second is not None
    assert first.pk == second.pk
    assert first.role == UserRole.ADMIN
    assert first.account_status == AccountStatus.ACTIVE
    assert not first.has_usable_password()
    assert User.objects.filter(username=first.username).count() == 1


@pytest.mark.django_db
def test_hosted_identity_does_not_reactivate_disabled_user():
    identity = {"sub": "user:viewer-2", "name": "停用用户", "email": ""}
    user = user_for_hosted_identity(identity)
    user.account_status = AccountStatus.DISABLED
    user.save(update_fields=["account_status"])
    assert user_for_hosted_identity(identity) is None


@pytest.mark.django_db
def test_middleware_ignores_requests_without_hosted_identity():
    request = RequestFactory().get("/api/v1/me/")
    request.user = type("Anon", (), {"is_authenticated": False})()
    seen = {}

    def get_response(req):
        seen["authenticated"] = getattr(req.user, "is_authenticated", False)
        return req

    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("CURSOR_APP_ID", None)
        os.environ.pop("CURSOR_APP_IDENTITY_ISSUER", None)
        HostedIdentityMiddleware(get_response)(request)
    assert seen["authenticated"] is False
