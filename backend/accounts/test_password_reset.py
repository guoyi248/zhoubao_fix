"""测试忘记密码与邮件自助重置密码流程。"""

import re
from urllib.parse import parse_qs, urlparse

import pytest
from django.core import mail
from django.core.cache import cache

from accounts.models import AccountStatus, SessionRevocation, User


@pytest.fixture
def active_user(db):
    user = User.objects.create_user(
        username="alice",
        display_name="爱丽丝",
        email="alice@example.test",
        password="OldPassword123!",
        account_status=AccountStatus.ACTIVE,
        is_active=True,
    )
    cache.clear()
    return user


@pytest.fixture
def configured_mail(settings):
    settings.LOGIN_CAPTCHA_REQUIRED = False
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.EMAIL_HOST = "smtp.example.test"
    settings.EMAIL_PORT = 587
    settings.EMAIL_HOST_USER = "sender"
    settings.EMAIL_HOST_PASSWORD = "secret"
    settings.EMAIL_USE_TLS = True
    settings.EMAIL_USE_SSL = False
    settings.DEFAULT_FROM_EMAIL = "weekly@example.test"
    settings.WEEKLY_SITE_URL = "https://weekly.example.test"
    mail.outbox.clear()


@pytest.mark.django_db
def test_password_reset_full_flow_and_single_use(client, active_user, configured_mail, settings):
    settings.AUTH_PASSWORD_VALIDATORS = [
        {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
    ]
    resp = client.post(
        "/api/v1/auth/password-reset/request",
        {"identifier": "alice"},
        content_type="application/json",
    )
    assert resp.status_code == 200
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["alice@example.test"]

    match = re.search(r"https://weekly\.example\.test/reset-password\?token=\S+", mail.outbox[0].body)
    assert match is not None
    token = parse_qs(urlparse(match.group(0)).query)["token"][0]

    # 弱密码被拒绝且不消费令牌
    weak = client.post(
        "/api/v1/auth/password-reset/confirm",
        {"token": token, "new_password": "12345678"},
        content_type="application/json",
    )
    assert weak.status_code == 400
    assert weak.json()["code"] == "WEAK_PASSWORD"

    # 使用强密码重置成功
    ok = client.post(
        "/api/v1/auth/password-reset/confirm",
        {"token": token, "new_password": "NewStrongPass2026!"},
        content_type="application/json",
    )
    assert ok.status_code == 200

    active_user.refresh_from_db()
    assert active_user.check_password("NewStrongPass2026!")
    assert not active_user.check_password("OldPassword123!")
    assert SessionRevocation.objects.filter(user=active_user).exists()

    # 同一令牌不可重复使用
    reuse = client.post(
        "/api/v1/auth/password-reset/confirm",
        {"token": token, "new_password": "AnotherStrong2026!"},
        content_type="application/json",
    )
    assert reuse.status_code == 404


@pytest.mark.django_db
def test_unknown_identifier_does_not_leak_or_send_mail(client, active_user, configured_mail):
    resp = client.post(
        "/api/v1/auth/password-reset/request",
        {"identifier": "nonexistent@example.test"},
        content_type="application/json",
    )
    assert resp.status_code == 200
    assert len(mail.outbox) == 0


@pytest.mark.django_db
def test_unconfigured_mail_returns_503(client, active_user, settings):
    settings.LOGIN_CAPTCHA_REQUIRED = False
    settings.EMAIL_HOST = ""
    settings.DEFAULT_FROM_EMAIL = ""

    resp = client.post(
        "/api/v1/auth/password-reset/request",
        {"identifier": "alice"},
        content_type="application/json",
    )
    assert resp.status_code == 503
    assert resp.json()["code"] == "MAIL_UNAVAILABLE"
