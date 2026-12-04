"""
忘记密码 / 邮件自助重置密码服务。
- 使用 Redis/Django Cache 存储 SHA-256 哈希后的一次性令牌（30 分钟有效），无需数据库迁移。
- 复用 system_config 中的 SMTP 邮件配置。
- 内置 IP 频控、账号冷却期与密码指纹校验（密码一旦变更，旧令牌自动失效）。
"""

import hashlib
import logging
import secrets
from smtplib import SMTPException
from urllib.parse import urlencode

from django.core.cache import cache
from django.core.mail import EmailMessage, get_connection

from system_config.credentials import CredentialUnavailable
from system_config.integrations import get_config, mail_issues

logger = logging.getLogger(__name__)

PASSWORD_RESET_TTL = 1800  # 30 分钟
IP_LIMIT_WINDOW = 900      # 15 分钟
IP_LIMIT_MAX = 10
USER_COOLDOWN = 60         # 同一用户 60 秒内不重复发信

_TOKEN_PREFIX = "accounts:pwd_reset:token:"
_IP_PREFIX = "accounts:pwd_reset:ip:"
_USER_PREFIX = "accounts:pwd_reset:user:"


class MailServiceUnavailable(Exception):
    """SMTP 邮件服务未配置或不可用。"""


class ResetRateLimited(Exception):
    """请求过于频繁。"""

    def __init__(self, message: str, retry_after: int = 60):
        super().__init__(message)
        self.message = message
        self.retry_after = retry_after


def _token_key(raw_token: str) -> str:
    digest = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    return f"{_TOKEN_PREFIX}{digest}"


def check_reset_ip_rate_limit(ip: str | None) -> None:
    if not ip:
        return
    key = f"{_IP_PREFIX}{ip}"
    count = cache.get(key, 0)
    if count >= IP_LIMIT_MAX:
        raise ResetRateLimited("请求过于频繁，请稍后再试", retry_after=IP_LIMIT_WINDOW)
    if count == 0:
        cache.set(key, 1, timeout=IP_LIMIT_WINDOW)
    else:
        try:
            cache.incr(key)
        except ValueError:
            cache.set(key, count + 1, timeout=IP_LIMIT_WINDOW)


def get_ready_mail_config() -> dict:
    """读取并检查 SMTP 发件配置（不要求周报定时提醒开关开启，只要 SMTP 通道可用即可）。"""
    try:
        config = get_config("mail", credentials=True)
    except CredentialUnavailable as exc:
        logger.warning("Password reset mail credentials unavailable: %s", exc)
        raise MailServiceUnavailable("系统发件服务暂不可用，请联系管理员重置密码。") from exc

    # 检查发件必需项（host / port / from_email 等）
    issues = mail_issues({**config, "enabled": True})
    if issues or not config.get("host") or not config.get("from_email"):
        raise MailServiceUnavailable("系统尚未配置发件邮箱服务，请联系管理员在「用户管理」中重置密码。")
    return config


def issue_reset_token(user) -> str:
    """签发一次性密码重置令牌并存入缓存。"""
    raw_token = secrets.token_urlsafe(32)
    cache.set(
        _token_key(raw_token),
        {"user_id": user.pk, "pw_hash": user.password},
        timeout=PASSWORD_RESET_TTL,
    )
    return raw_token


def peek_reset_token(raw_token: str) -> dict | None:
    if not raw_token:
        return None
    data = cache.get(_token_key(raw_token))
    return data if isinstance(data, dict) else None


def revoke_reset_token(raw_token: str) -> None:
    if raw_token:
        cache.delete(_token_key(raw_token))


def send_password_reset_email(user, request, config: dict) -> bool:
    """向用户绑定邮箱发送一次性重置密码链接；命中冷却期则跳过发送。"""
    cooldown_key = f"{_USER_PREFIX}{user.pk}"
    if not cache.add(cooldown_key, 1, timeout=USER_COOLDOWN):
        return False

    raw_token = issue_reset_token(user)
    base_url = (config.get("site_url") or "").strip().rstrip("/")
    if not base_url:
        base_url = request.build_absolute_uri("/").rstrip("/")
    reset_url = f"{base_url}/reset-password?{urlencode({'token': raw_token})}"

    subject = "【周报空间】重置登录密码"
    body = (
        f"{user.display_name}，你好：\n\n"
        f"我们收到了你的账号（{user.username}）重置密码请求。\n"
        f"请点击以下链接设置新密码（链接 30 分钟内有效，仅可使用一次）：\n\n"
        f"{reset_url}\n\n"
        f"如果这不是你本人操作，请忽略此邮件，你的原密码不会受到任何影响。\n"
    )

    connection = get_connection(
        host=config["host"],
        port=config["port"],
        username=config["username"],
        password=config["password"],
        use_tls=config["use_tls"],
        use_ssl=config["use_ssl"],
    )
    try:
        message = EmailMessage(
            subject,
            body,
            config["from_email"],
            [user.email],
            connection=connection,
        )
        if message.send(fail_silently=False) != 1:
            raise SMTPException("SMTP did not accept the password reset email")
    except (SMTPException, OSError, ValueError) as exc:
        # 发送失败时回滚令牌和冷却锁，允许用户重试
        revoke_reset_token(raw_token)
        cache.delete(cooldown_key)
        logger.warning("Password reset email failed for user %s: %s", user.pk, exc)
        raise MailServiceUnavailable("重置邮件发送失败，请稍后重试或联系管理员重置密码。") from exc
    return True
