import os
from unittest.mock import patch

import pytest
from django.test import RequestFactory

from accounts.models import AccountStatus, UserRole
from config.hosted_identity import HostedIdentityMiddleware, user_for_hosted_identity, verify_hosted_token


@pytest.mark.django_db
def test_owner_with_verified_email_becomes_admin():
    identity = {
        "sub": "user:owner",
        "name": "所有者",
        "email": "G3107282038@gmail.com",
        "email_verified": True,
    }
    user = user_for_hosted_identity(identity)
    assert user is not None
    assert user.role == UserRole.ADMIN
    assert user.account_status == AccountStatus.ACTIVE
    assert not user.has_usable_password()


@pytest.mark.django_db
def test_invited_viewer_is_member_not_admin():
    identity = {
        "sub": "user:teammate",
        "name": "同事",
        "email": "teammate@example.com",
        "email_verified": True,
    }
    user = user_for_hosted_identity(identity)
    assert user is not None
    assert user.role == UserRole.MEMBER
    again = user_for_hosted_identity(identity)
    assert again is not None and again.pk == user.pk
    assert again.role == UserRole.MEMBER


@pytest.mark.django_db
def test_unverified_owner_email_does_not_become_admin():
    identity = {
        "sub": "user:unverified-owner",
        "name": "未验证",
        "email": "g3107282038@gmail.com",
        "email_verified": False,
    }
    user = user_for_hosted_identity(identity)
    assert user is not None
    assert user.role == UserRole.MEMBER


@pytest.mark.django_db
def test_hosted_identity_does_not_reactivate_disabled_user():
    identity = {
        "sub": "user:viewer-2",
        "name": "停用用户",
        "email": "disabled@example.com",
        "email_verified": True,
    }
    user = user_for_hosted_identity(identity)
    user.account_status = AccountStatus.DISABLED
    user.save(update_fields=["account_status"])
    assert user_for_hosted_identity(identity) is None


def test_unsigned_or_forged_token_is_rejected():
    with patch.dict(os.environ, {"CURSOR_APP_ID": "app_test", "CURSOR_APP_IDENTITY_ISSUER": "https://issuer.example"}):
        assert verify_hosted_token("not-a-jwt") is None
        assert verify_hosted_token("") is None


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


@pytest.mark.django_db
def test_middleware_ignores_plaintext_identity_headers():
    request = RequestFactory().get(
        "/api/v1/me/",
        HTTP_X_CURSOR_IDENTITY="plaintext-not-a-token",
        HTTP_X_USER_EMAIL="g3107282038@gmail.com",
    )
    request.user = type("Anon", (), {"is_authenticated": False})()
    seen = {}

    def get_response(req):
        seen["authenticated"] = getattr(req.user, "is_authenticated", False)
        return req

    with patch.dict(
        os.environ,
        {"CURSOR_APP_ID": "app_test", "CURSOR_APP_IDENTITY_ISSUER": "https://issuer.example"},
    ):
        HostedIdentityMiddleware(get_response)(request)
    assert seen["authenticated"] is False
