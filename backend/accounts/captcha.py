"""
登录滑块拼图验证码生成、一次性原子核验及多维度防暴力破解限流。

安全特性：
- 后端使用 Pillow 动态绘制风景几何底图与拼图缺口，随机目标 X/Y 坐标；
- 目标坐标与挑战 ID 绑定 salted_hmac 签名存储，防篡改；
- 无论校验成功或失败，单次请求内原子消费并删除，杜绝重放与并发复用；
- 先验滑块验证码再做 Argon2 密码比对，防止 CPU DoS；
- 按 IP、IP+账号、全局账号三维度防撞库与分布式爆破，数据库存储兼容多 Worker Gunicorn。
"""

from __future__ import annotations

import base64
import hmac
import io
import math
import secrets
from datetime import timedelta

from PIL import Image, ImageDraw, ImageFilter
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .models import LoginCaptcha, LoginThrottle

SLIDER_WIDTH = 300
SLIDER_HEIGHT = 136
PIECE_SIZE = 48
SLIDER_TOLERANCE = 6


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


def _rand_int(low: int, high: int) -> int:
    return low + secrets.randbelow(high - low + 1)


def _sign_target(captcha_id, target_x: int) -> str:
    sig = salted_hmac("accounts.slider_captcha", f"{captcha_id}:{target_x}", algorithm="sha256").hexdigest()[:48]
    return f"s:{target_x}:{sig}"


def _parse_and_verify_stored(captcha_id, stored: str) -> int | None:
    parts = (stored or "").split(":")
    if len(parts) != 3 or parts[0] != "s":
        return None
    try:
        target_x = int(parts[1])
    except ValueError:
        return None
    expected = _sign_target(captcha_id, target_x)
    if not hmac.compare_digest(stored, expected):
        return None
    return target_x


def _build_piece_mask(size: int) -> Image.Image:
    """绘制带凹凸耳扣的拼图遮罩（RGBA alpha 通道）。"""
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    pad = 8
    body_r = 6
    tab_r = 7
    # 主体圆角方块
    draw.rounded_rectangle((pad, pad, size - pad, size - pad), radius=body_r, fill=255)
    # 顶部凸起圆耳
    cx = size // 2
    draw.ellipse((cx - tab_r, pad - tab_r + 1, cx + tab_r, pad + tab_r + 1), fill=255)
    # 右侧凸起圆耳
    cy = size // 2
    draw.ellipse((size - pad - tab_r - 1, cy - tab_r, size - pad + tab_r - 1, cy + tab_r), fill=255)
    # 左侧凹槽
    draw.ellipse((pad - tab_r + 1, cy - tab_r, pad + tab_r + 1, cy + tab_r), fill=0)
    return mask


def _render_scene(width: int, height: int) -> Image.Image:
    """生成轻量、清新且每次不同的风景几何底图。"""
    palettes = (
        # 森系青绿
        ((216, 236, 224), (170, 212, 190), (88, 154, 126), (52, 114, 90), (248, 240, 210)),
        # 晨雾湖蓝
        ((215, 232, 242), (168, 204, 224), (84, 138, 174), (48, 96, 132), (255, 244, 218)),
        # 暖阳苔绿
        ((236, 236, 218), (194, 214, 176), (112, 152, 102), (68, 108, 72), (252, 230, 184)),
    )
    sky_top, sky_bot, hill1, hill2, sun_col = palettes[secrets.randbelow(len(palettes))]
    img = Image.new("RGB", (width, height), sky_top)
    draw = ImageDraw.Draw(img)

    # 渐变天空
    for y in range(height):
        t = y / max(1, height - 1)
        r = int(sky_top[0] + (sky_bot[0] - sky_top[0]) * t)
        g = int(sky_top[1] + (sky_bot[1] - sky_top[1]) * t)
        b = int(sky_top[2] + (sky_bot[2] - sky_top[2]) * t)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    # 太阳/月亮光晕
    sx = _rand_int(35, width - 35)
    sy = _rand_int(20, 52)
    sr = _rand_int(14, 22)
    draw.ellipse((sx - sr, sy - sr, sx + sr, sy + sr), fill=sun_col)

    # 远山与近山波浪
    p1 = secrets.randbelow(628) / 100.0
    p2 = secrets.randbelow(628) / 100.0
    pts1 = [(0, height)]
    pts2 = [(0, height)]
    for x in range(0, width + 6, 6):
        y1 = int(height * 0.56 + 14 * math.sin(x * 0.025 + p1) + 7 * math.cos(x * 0.055))
        y2 = int(height * 0.72 + 12 * math.sin(x * 0.032 + p2) + 6 * math.cos(x * 0.07))
        pts1.append((x, y1))
        pts2.append((x, y2))
    pts1.append((width, height))
    pts2.append((width, height))
    draw.polygon(pts1, fill=hill1)
    draw.polygon(pts2, fill=hill2)

    # 少量随机几何装饰（提升拼图纹理辨识度）
    for _ in range(10):
        cx = _rand_int(12, width - 12)
        cy = _rand_int(12, height - 12)
        rad = _rand_int(4, 11)
        c = (
            min(255, hill1[0] + _rand_int(25, 75)),
            min(255, hill1[1] + _rand_int(25, 75)),
            min(255, hill1[2] + _rand_int(25, 75)),
        )
        if secrets.randbelow(2) == 0:
            draw.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), outline=c, width=2)
        else:
            draw.rectangle((cx - rad, cy - rad, cx + rad, cy + rad), outline=c, width=2)

    return img


def render_slider_captcha(target_x: int, target_y: int) -> tuple[bytes, bytes]:
    """生成带缺口的底图（WebP）与独立拼图滑块（PNG）。"""
    scene = _render_scene(SLIDER_WIDTH, SLIDER_HEIGHT).convert("RGBA")
    mask = _build_piece_mask(PIECE_SIZE)

    # 1. 裁剪出拼图滑块，并添加白色高亮描边
    crop = scene.crop((target_x, target_y, target_x + PIECE_SIZE, target_y + PIECE_SIZE))
    piece = Image.new("RGBA", (PIECE_SIZE, PIECE_SIZE), (0, 0, 0, 0))
    piece.paste(crop, (0, 0), mask)
    edge = mask.filter(ImageFilter.FIND_EDGES)
    border_layer = Image.new("RGBA", (PIECE_SIZE, PIECE_SIZE), (255, 255, 255, 220))
    piece.paste(border_layer, (0, 0), edge)

    # 2. 在底图对应位置绘制半透明深色缺口 + 细白边
    hole_fill = Image.new("RGBA", (PIECE_SIZE, PIECE_SIZE), (18, 38, 30, 145))
    scene.paste(hole_fill, (target_x, target_y), mask)
    hole_border = Image.new("RGBA", (PIECE_SIZE, PIECE_SIZE), (255, 255, 255, 170))
    scene.paste(hole_border, (target_x, target_y), edge)

    bg_buf = io.BytesIO()
    scene.convert("RGB").save(bg_buf, format="WEBP", quality=80, method=4)

    piece_buf = io.BytesIO()
    piece.save(piece_buf, format="PNG", optimize=True)

    return bg_buf.getvalue(), piece_buf.getvalue()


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
    """签发新的滑块拼图验证码（含单 IP 刷接口限流与过期清理）。"""
    now = timezone.now()
    LoginCaptcha.objects.filter(expires_at__lte=now).delete()

    if getattr(settings, "LOGIN_THROTTLE_ENABLED", True):
        limit = getattr(settings, "LOGIN_CAPTCHA_RATE_LIMIT", 30)
        window = getattr(settings, "LOGIN_CAPTCHA_RATE_WINDOW_SECONDS", 60)
        locked = _bump_counter("captcha_ip", _ip_key(client_ip), window_seconds=window, limit=limit + 1, lock_seconds=window)
        if locked:
            raise LoginRateLimited(locked, f"验证获取过于频繁，请 {_format_wait(locked)} 后重试")

    target_x = _rand_int(86, SLIDER_WIDTH - PIECE_SIZE - 20)
    target_y = _rand_int(16, SLIDER_HEIGHT - PIECE_SIZE - 16)
    ttl = max(30, int(getattr(settings, "LOGIN_CAPTCHA_TTL_SECONDS", 300)))
    challenge = LoginCaptcha(
        client_ip=str(client_ip) if client_ip else None,
        expires_at=now + timedelta(seconds=ttl),
    )
    challenge.code_hash = _sign_target(challenge.id, target_x)
    challenge.save()

    bg_bytes, piece_bytes = render_slider_captcha(target_x, target_y)
    return {
        "captcha_id": str(challenge.id),
        "type": "slider",
        "bg_image": "data:image/webp;base64," + base64.b64encode(bg_bytes).decode("ascii"),
        "piece_image": "data:image/png;base64," + base64.b64encode(piece_bytes).decode("ascii"),
        "width": SLIDER_WIDTH,
        "height": SLIDER_HEIGHT,
        "piece_size": PIECE_SIZE,
        "y": target_y,
        "expires_in": ttl,
    }


def verify_and_consume_captcha(captcha_id, code: str) -> None:
    """原子消费并校验滑块拼图坐标；无论对错均立即作废以防重放。"""
    raw = (str(code) if code is not None else "").strip()
    if not captcha_id or not raw:
        raise CaptchaValidationError("CAPTCHA_REQUIRED", "请拖动滑块完成拼图验证")

    now = timezone.now()
    with transaction.atomic():
        challenge = LoginCaptcha.objects.select_for_update().filter(pk=captcha_id).first()
        if challenge is None:
            raise CaptchaValidationError("CAPTCHA_EXPIRED", "拼图验证已失效，请重新拖动")
        stored = challenge.code_hash
        expires_at = challenge.expires_at
        challenge.delete()

    if expires_at <= now:
        raise CaptchaValidationError("CAPTCHA_EXPIRED", "拼图验证已过期，请刷新后重试")

    target_x = _parse_and_verify_stored(captcha_id, stored)
    if target_x is None:
        raise CaptchaValidationError("CAPTCHA_EXPIRED", "拼图验证已失效，请刷新后重试")

    try:
        parsed = float(raw)
        if not (parsed == parsed and abs(parsed) != float("inf")):
            raise ValueError("non-finite")
        submitted_x = int(round(parsed))
    except (ValueError, OverflowError):
        raise CaptchaValidationError("INVALID_CAPTCHA", "拼图位置未对齐，请重试")

    if abs(submitted_x - target_x) > SLIDER_TOLERANCE:
        raise CaptchaValidationError("INVALID_CAPTCHA", "拼图位置未对齐，请重试")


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
    """验证失败仅计入 IP 维度，防止未认证攻击者恶意锁死他人账号。"""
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
