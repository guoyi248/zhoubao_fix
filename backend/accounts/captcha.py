"""
登录图形验证码生成、一次性原子核验及多维度防暴力破解限流。

安全特性：
- 字符集排除易混字符（0/O/1/I/l），使用 secrets 真随机生成；
- 验证码答案以 salted_hmac 哈希存储，不落明文；
- 无论校验成功或失败，单次请求内原子消费并删除，杜绝重放与并发复用；
- 先验图形验证码再做 Argon2 密码比对，防止 CPU DoS；
- 按 IP、IP+账号、全局账号三维度防撞库与分布式爆破，数据库存储兼容多 Worker Gunicorn。
"""

from __future__ import annotations

import base64
import hmac
import io
import math
import secrets
from datetime import timedelta
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .models import LoginCaptcha, LoginThrottle

# 排除 0/O/1/I/l 等易混淆字符
CAPTCHA_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CAPTCHA_LENGTH = 4
CAPTCHA_WIDTH = 140
CAPTCHA_HEIGHT = 46

_FONT_CANDIDATES = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/consolab.ttf",
    "C:/Windows/Fonts/msyhbd.ttc",
)


class CaptchaValidationError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class LoginRateLimited(Exception):
    def __init__(self, retry_after: int, message: str):
        super().__init__(message)
        self.retry_after = max(1, int(retry_after))
        self.message = message


@lru_cache(maxsize=4)
def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in _FONT_CANDIDATES:
        if Path(candidate).is_file():
            try:
                return ImageFont.truetype(candidate, size=size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _rand_int(low: int, high: int) -> int:
    return low + secrets.randbelow(high - low + 1)


def _hash_code(captcha_id, code: str) -> str:
    normalized = code.strip().upper()
    return salted_hmac("accounts.login_captcha", f"{captcha_id}:{normalized}", algorithm="sha256").hexdigest()


def render_captcha_png(code: str) -> bytes:
    """使用 Pillow 绘制带旋转字符、干扰曲线和轻微波形扭曲的 PNG 验证码。"""
    width, height = CAPTCHA_WIDTH, CAPTCHA_HEIGHT
    base = Image.new("RGBA", (width, height), (238, 246, 240, 255))
    draw = ImageDraw.Draw(base)

    # 柔和的浅绿渐变背景 + 细微噪点，贴合工作区视觉同时增加背景复杂度
    for x in range(0, width, 2):
        ratio = x / max(1, width - 1)
        r = int(236 + 12 * ratio)
        g = int(246 + 5 * ratio)
        b = int(239 + 8 * ratio)
        draw.line([(x, 0), (x, height)], fill=(r, g, b, 255), width=2)

    for _ in range(95):
        px = _rand_int(0, width - 1)
        py = _rand_int(0, height - 1)
        dot_color = (_rand_int(150, 205), _rand_int(175, 220), _rand_int(160, 205), 210)
        draw.point((px, py), fill=dot_color)

    # 背景干扰弧线/折线
    for _ in range(3):
        line_color = (_rand_int(130, 175), _rand_int(165, 200), _rand_int(145, 185), 180)
        x0, y0 = _rand_int(0, 24), _rand_int(4, height - 4)
        x1, y1 = _rand_int(width - 24, width), _rand_int(4, height - 4)
        draw.line([(x0, y0), (x1, y1)], fill=line_color, width=_rand_int(1, 2))

    # 逐字绘制并随机旋转、微调垂直位置
    slot_width = (width - 20) // len(code)
    palette = (
        (24, 88, 59, 255),
        (31, 78, 95, 255),
        (46, 94, 52, 255),
        (36, 62, 54, 255),
        (68, 88, 44, 255),
    )
    for idx, ch in enumerate(code):
        font = _load_font(_rand_int(26, 31))
        char_layer = Image.new("RGBA", (42, 42), (0, 0, 0, 0))
        char_draw = ImageDraw.Draw(char_layer)
        bbox = char_draw.textbbox((0, 0), ch, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        tx = (42 - tw) // 2 - bbox[0]
        ty = (42 - th) // 2 - bbox[1]
        color = palette[secrets.randbelow(len(palette))]
        char_draw.text((tx, ty), ch, font=font, fill=color)
        angle = _rand_int(-18, 18)
        rotated = char_layer.rotate(angle, resample=Image.Resampling.BICUBIC, expand=False)
        px = 10 + idx * slot_width + _rand_int(-2, 3)
        py = _rand_int(0, 5)
        base.alpha_composite(rotated, (px, py))

    # 轻微水平正弦波扭曲（提高 OCR 门槛但保持人眼清晰）
    rgb = base.convert("RGB")
    warped = Image.new("RGB", (width, height), (242, 248, 243))
    src = rgb.load()
    dst = warped.load()
    amp = 1.6 + secrets.randbelow(8) / 10.0
    freq = 2 * math.pi / _rand_int(52, 72)
    phase = secrets.randbelow(628) / 100.0
    for y in range(height):
        shift = int(round(amp * math.sin(y * freq + phase)))
        for x in range(width):
            sx = min(max(x + shift, 0), width - 1)
            dst[x, y] = src[sx, y]

    # 前景细干扰线与微弱平滑
    overlay = ImageDraw.Draw(warped)
    for _ in range(2):
        pts = [
            (_rand_int(2, 20), _rand_int(6, height - 6)),
            (_rand_int(width // 3, width * 2 // 3), _rand_int(6, height - 6)),
            (_rand_int(width - 20, width - 2), _rand_int(6, height - 6)),
        ]
        overlay.line(pts, fill=(_rand_int(75, 125), _rand_int(120, 160), _rand_int(95, 135)), width=1)
    warped = warped.filter(ImageFilter.SMOOTH_MORE)

    buf = io.BytesIO()
    warped.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _format_wait(seconds: int) -> str:
    seconds = max(1, int(seconds))
    if seconds >= 60:
        minutes = math.ceil(seconds / 60)
        return f"{minutes} 分钟"
    return f"{seconds} 秒"


def _bump_counter(scope: str, key: str, *, window_seconds: int, limit: int, lock_seconds: int) -> int | None:
    """递增窗口计数；达到阈值后写入锁定截止时间并返回剩余锁定秒数。"""
    now = timezone.now()
    window_cutoff = now - timedelta(seconds=window_seconds)
    for _ in range(2):
        try:
            with transaction.atomic():
                row, created = LoginThrottle.objects.select_for_update().get_or_create(
                    scope=scope,
                    key=key[:190],
                    defaults={"window_started_at": now, "attempts": 1},
                )
                if not created:
                    if row.locked_until and row.locked_until > now:
                        return int((row.locked_until - now).total_seconds()) + 1
                    if row.window_started_at < window_cutoff:
                        row.window_started_at = now
                        row.attempts = 1
                        row.locked_until = None
                    else:
                        row.attempts += 1
                    if row.attempts >= limit:
                        row.locked_until = now + timedelta(seconds=lock_seconds)
                        row.save(update_fields=["window_started_at", "attempts", "locked_until", "updated_at"])
                        return lock_seconds
                    row.save(update_fields=["window_started_at", "attempts", "locked_until", "updated_at"])
                elif limit <= 1:
                    row.locked_until = now + timedelta(seconds=lock_seconds)
                    row.save(update_fields=["locked_until", "updated_at"])
                    return lock_seconds
                return None
        except IntegrityError:
            continue
    return None


def _active_lock_seconds(scopes_and_keys: list[tuple[str, str]]) -> int:
    now = timezone.now()
    remaining = 0
    for scope, key in scopes_and_keys:
        row = LoginThrottle.objects.filter(scope=scope, key=key[:190], locked_until__gt=now).only("locked_until").first()
        if row and row.locked_until:
            remaining = max(remaining, int((row.locked_until - now).total_seconds()) + 1)
    return remaining


def _ip_key(client_ip: str | None) -> str:
    return str(client_ip) if client_ip else "unknown"


def issue_captcha(client_ip: str | None) -> dict:
    """签发新的图形验证码（含单 IP 刷接口限流与过期清理）。"""
    now = timezone.now()
    # 顺带清理已过期验证码，保持表小巧
    LoginCaptcha.objects.filter(expires_at__lte=now).delete()

    if getattr(settings, "LOGIN_THROTTLE_ENABLED", True):
        limit = getattr(settings, "LOGIN_CAPTCHA_RATE_LIMIT", 30)
        window = getattr(settings, "LOGIN_CAPTCHA_RATE_WINDOW_SECONDS", 60)
        locked = _bump_counter("captcha_ip", _ip_key(client_ip), window_seconds=window, limit=limit + 1, lock_seconds=window)
        if locked:
            raise LoginRateLimited(locked, f"验证码获取过于频繁，请 {_format_wait(locked)} 后重试")

    code = "".join(secrets.choice(CAPTCHA_ALPHABET) for _ in range(CAPTCHA_LENGTH))
    ttl = max(30, int(getattr(settings, "LOGIN_CAPTCHA_TTL_SECONDS", 300)))
    challenge = LoginCaptcha(
        client_ip=str(client_ip) if client_ip else None,
        expires_at=now + timedelta(seconds=ttl),
    )
    challenge.code_hash = _hash_code(challenge.id, code)
    challenge.save()

    png_bytes = render_captcha_png(code)
    data_uri = "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")
    return {
        "captcha_id": str(challenge.id),
        "image": data_uri,
        "expires_in": ttl,
    }


def verify_and_consume_captcha(captcha_id, code: str) -> None:
    """原子消费并校验图形验证码；无论对错均立即作废以防重放。"""
    if not captcha_id or not (code or "").strip():
        raise CaptchaValidationError("CAPTCHA_REQUIRED", "请输入图形验证码")

    now = timezone.now()
    with transaction.atomic():
        challenge = LoginCaptcha.objects.select_for_update().filter(pk=captcha_id).first()
        if challenge is None:
            raise CaptchaValidationError("CAPTCHA_EXPIRED", "图形验证码已失效，请点击图片刷新")
        stored_hash = challenge.code_hash
        expires_at = challenge.expires_at
        challenge.delete()

    if expires_at <= now:
        raise CaptchaValidationError("CAPTCHA_EXPIRED", "图形验证码已过期，请点击图片刷新")

    expected_hash = _hash_code(captcha_id, code)
    if not hmac.compare_digest(stored_hash, expected_hash):
        raise CaptchaValidationError("INVALID_CAPTCHA", "图形验证码错误，请重新输入")


def check_login_throttle(client_ip: str | None, username: str) -> None:
    """检查当前 IP / 账号是否处于暴力破解锁定冷却期。"""
    if not getattr(settings, "LOGIN_THROTTLE_ENABLED", True):
        return
    ip = _ip_key(client_ip)
    uname = (username or "").strip().lower()
    checks = [("login_ip", ip)]
    if uname:
        checks.append(("login_account", f"{ip}:{uname}"))
        checks.append(("login_user", uname))
    remaining = _active_lock_seconds(checks)
    if remaining > 0:
        raise LoginRateLimited(remaining, f"登录失败次数过多，请 {_format_wait(remaining)} 后重试")


def record_captcha_failure(client_ip: str | None) -> None:
    """验证码错误仅计入 IP 维度，防止未认证攻击者恶意锁死他人账号。"""
    if not getattr(settings, "LOGIN_THROTTLE_ENABLED", True):
        return
    ip = _ip_key(client_ip)
    window = getattr(settings, "LOGIN_FAIL_WINDOW_SECONDS", 900)
    lock_seconds = getattr(settings, "LOGIN_LOCKOUT_SECONDS", 600)
    ip_limit = getattr(settings, "LOGIN_FAIL_IP_LIMIT", 15)
    _bump_counter("login_ip", ip, window_seconds=window, limit=ip_limit, lock_seconds=lock_seconds)


def record_credential_failure(client_ip: str | None, username: str) -> int | None:
    """密码或 TOTP 验证失败：同步计入 IP、IP+账号、全局账号三维度。"""
    if not getattr(settings, "LOGIN_THROTTLE_ENABLED", True):
        return None
    ip = _ip_key(client_ip)
    uname = (username or "").strip().lower()
    window = getattr(settings, "LOGIN_FAIL_WINDOW_SECONDS", 900)
    lock_seconds = getattr(settings, "LOGIN_LOCKOUT_SECONDS", 600)

    locked_ip = _bump_counter(
        "login_ip", ip, window_seconds=window,
        limit=getattr(settings, "LOGIN_FAIL_IP_LIMIT", 15), lock_seconds=lock_seconds,
    )
    locked_account = None
    locked_user = None
    if uname:
        locked_account = _bump_counter(
            "login_account", f"{ip}:{uname}", window_seconds=window,
            limit=getattr(settings, "LOGIN_FAIL_ACCOUNT_LIMIT", 5), lock_seconds=lock_seconds,
        )
        locked_user = _bump_counter(
            "login_user", uname, window_seconds=window,
            limit=getattr(settings, "LOGIN_FAIL_USER_LIMIT", 10), lock_seconds=lock_seconds,
        )
    locks = [val for val in (locked_ip, locked_account, locked_user) if val]
    return max(locks) if locks else None


def clear_login_throttle(client_ip: str | None, username: str) -> None:
    """登录成功后清空该账号的失败计数。"""
    if not getattr(settings, "LOGIN_THROTTLE_ENABLED", True):
        return
    ip = _ip_key(client_ip)
    uname = (username or "").strip().lower()
    if uname:
        LoginThrottle.objects.filter(scope="login_account", key=f"{ip}:{uname}"[:190]).delete()
        LoginThrottle.objects.filter(scope="login_user", key=uname[:190]).delete()
