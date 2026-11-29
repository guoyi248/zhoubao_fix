"""登录图形验证码与防暴力破解限流测试。"""

import base64
from datetime import timedelta
from io import BytesIO

import pytest
from PIL import Image
from django.test import Client
from django.utils import timezone

from accounts import captcha as captcha_mod
from accounts.models import AccountStatus, LoginCaptcha, User, UserRole
from audit.models import AuditEvent

pytestmark = pytest.mark.django_db


@pytest.fixture
def active_user():
    return User.objects.create_user(
        username="guoyi",
        password="Password123!",
        display_name="郭溢",
        role=UserRole.ADMIN,
        account_status=AccountStatus.ACTIVE,
    )


def _issue_known_captcha(monkeypatch, client: Client, fixed_code="AB34", ip="127.0.0.1"):
    with monkeypatch.context() as ctx:
        chars = iter(fixed_code)
        ctx.setattr(captcha_mod.secrets, "choice", lambda alphabet: next(chars))
        return client.get("/api/v1/auth/captcha", REMOTE_ADDR=ip)


class TestLoginCaptchaAndDefense:
    def test_captcha_endpoint_returns_valid_png_and_no_store_header(self):
        client = Client()
        resp = client.get("/api/v1/auth/captcha")
        assert resp.status_code == 200
        assert "no-store" in resp["Cache-Control"]
        body = resp.json()
        assert body["captcha_id"]
        assert body["expires_in"] == 300
        prefix = "data:image/png;base64,"
        assert body["image"].startswith(prefix)
        raw = base64.b64decode(body["image"][len(prefix):])
        with Image.open(BytesIO(raw)) as img:
            assert img.format == "PNG"
            assert img.size == (captcha_mod.CAPTCHA_WIDTH, captcha_mod.CAPTCHA_HEIGHT)

    def test_captcha_required_case_insensitive_and_single_use(self, monkeypatch, settings, active_user):
        settings.LOGIN_CAPTCHA_REQUIRED = True
        settings.LOGIN_THROTTLE_ENABLED = True
        client = Client()

        # 缺少图形验证码被拒，且不执行密码比对
        called = []
        monkeypatch.setattr("accounts.views.authenticate", lambda *a, **kw: called.append(1) or None)
        missing = client.post(
            "/api/v1/auth/login",
            {"username": "guoyi", "password": "Password123!"},
            content_type="application/json",
        )
        assert missing.status_code == 400
        assert missing.json()["code"] == "CAPTCHA_REQUIRED"
        assert not called

        # 恢复正常 authenticate
        monkeypatch.undo()

        # 输错验证码会被原子消费，无法二次复用同一个 captcha_id
        c1 = _issue_known_captcha(monkeypatch, client, "K7M9").json()
        wrong = client.post(
            "/api/v1/auth/login",
            {
                "username": "guoyi",
                "password": "Password123!",
                "captcha_id": c1["captcha_id"],
                "captcha_code": "XXXX",
            },
            content_type="application/json",
        )
        assert wrong.status_code == 400
        assert wrong.json()["code"] == "INVALID_CAPTCHA"
        assert not LoginCaptcha.objects.filter(pk=c1["captcha_id"]).exists()

        # 再用正确的码重放已作废的 captcha_id 必须失败
        replay_after_fail = client.post(
            "/api/v1/auth/login",
            {
                "username": "guoyi",
                "password": "Password123!",
                "captcha_id": c1["captcha_id"],
                "captcha_code": "K7M9",
            },
            content_type="application/json",
        )
        assert replay_after_fail.status_code == 400
        assert replay_after_fail.json()["code"] == "CAPTCHA_EXPIRED"

        # 大小写不敏感登录成功，且成功后同一 captcha_id 也不可重放
        c2 = _issue_known_captcha(monkeypatch, client, "P4Q8").json()
        ok = client.post(
            "/api/v1/auth/login",
            {
                "username": "guoyi",
                "password": "Password123!",
                "captcha_id": c2["captcha_id"],
                "captcha_code": "p4q8",
            },
            content_type="application/json",
        )
        assert ok.status_code == 200
        client.logout()
        replay_after_ok = client.post(
            "/api/v1/auth/login",
            {
                "username": "guoyi",
                "password": "Password123!",
                "captcha_id": c2["captcha_id"],
                "captcha_code": "P4Q8",
            },
            content_type="application/json",
        )
        assert replay_after_ok.status_code == 400
        assert replay_after_ok.json()["code"] == "CAPTCHA_EXPIRED"

    def test_expired_captcha_rejected(self, monkeypatch, settings, active_user):
        settings.LOGIN_CAPTCHA_REQUIRED = True
        client = Client()
        c = _issue_known_captcha(monkeypatch, client, "R5T6").json()
        LoginCaptcha.objects.filter(pk=c["captcha_id"]).update(expires_at=timezone.now() - timedelta(seconds=1))
        resp = client.post(
            "/api/v1/auth/login",
            {
                "username": "guoyi",
                "password": "Password123!",
                "captcha_id": c["captcha_id"],
                "captcha_code": "R5T6",
            },
            content_type="application/json",
        )
        assert resp.status_code == 400
        assert resp.json()["code"] == "CAPTCHA_EXPIRED"

    def test_login_lockout_and_captcha_rate_limit(self, monkeypatch, settings, active_user):
        settings.LOGIN_CAPTCHA_REQUIRED = True
        settings.LOGIN_THROTTLE_ENABLED = True
        settings.LOGIN_FAIL_ACCOUNT_LIMIT = 3
        settings.LOGIN_LOCKOUT_SECONDS = 120
        client = Client()

        # 连续 3 次密码错误触发锁定（返回 429 与 Retry-After）
        for attempt in range(3):
            c = _issue_known_captcha(monkeypatch, client, "W2X3").json()
            resp = client.post(
                "/api/v1/auth/login",
                {
                    "username": "guoyi",
                    "password": "WrongPassword!",
                    "captcha_id": c["captcha_id"],
                    "captcha_code": "W2X3",
                },
                content_type="application/json",
            )
            if attempt < 2:
                assert resp.status_code == 401
            else:
                assert resp.status_code == 429
                assert resp.json()["code"] == "LOGIN_RATE_LIMITED"
                assert int(resp["Retry-After"]) >= 1

        # 锁定期间即使填对密码和验证码也被拦截并记审计日志
        c_locked = _issue_known_captcha(monkeypatch, client, "Y8Z9").json()
        blocked = client.post(
            "/api/v1/auth/login",
            {
                "username": "guoyi",
                "password": "Password123!",
                "captcha_id": c_locked["captcha_id"],
                "captcha_code": "Y8Z9",
            },
            content_type="application/json",
        )
        assert blocked.status_code == 429
        assert AuditEvent.objects.filter(event_type="LOGIN_FAILURE", result="denied").exists()

        # 验证码获取限流
        settings.LOGIN_CAPTCHA_RATE_LIMIT = 2
        for _ in range(2):
            assert client.get("/api/v1/auth/captcha", REMOTE_ADDR="10.9.9.9").status_code == 200
        limited = client.get("/api/v1/auth/captcha", REMOTE_ADDR="10.9.9.9")
        assert limited.status_code == 429
        assert limited.json()["code"] == "CAPTCHA_RATE_LIMITED"
