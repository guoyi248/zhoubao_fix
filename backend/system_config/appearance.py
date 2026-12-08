"""站点外观与品牌配置（系统名称、静态壁纸与自定义壁纸）。"""

import io
from hashlib import sha256

from django.conf import settings
from PIL import Image, ImageOps, UnidentifiedImageError

from common import storage as storage_mod
from .models import SystemSetting

KEY = "site.appearance"
DEFAULT_SITE_NAME = "周报空间"
DEFAULT_WALLPAPER_MODE = "forest"
WALLPAPER_MODES = ("forest", "workspace", "team", "custom")
MAX_SITE_NAME_LEN = 24
MAX_WALLPAPER_BYTES = 10 * 1024 * 1024
ALLOWED_IMAGE_FORMATS = {"PNG", "JPEG", "WEBP"}


def _raw_record():
    row = SystemSetting.objects.filter(key=KEY).first()
    if row and isinstance(row.value, dict):
        return row.value
    return {"version": 0, "values": {}}


def get_appearance_state(raw=None) -> dict:
    data = raw if isinstance(raw, dict) else _raw_record()
    values = data.get("values") if isinstance(data.get("values"), dict) else {}
    version = data.get("version") if isinstance(data.get("version"), int) else 0

    site_name = values.get("site_name")
    if not isinstance(site_name, str) or not site_name.strip():
        site_name = DEFAULT_SITE_NAME
    else:
        site_name = site_name.strip()[:MAX_SITE_NAME_LEN]

    custom_key = values.get("custom_wallpaper_key")
    custom_key = custom_key if isinstance(custom_key, str) else ""
    custom_sha = values.get("custom_wallpaper_sha")
    custom_sha = custom_sha if isinstance(custom_sha, str) else ""

    mode = values.get("wallpaper_mode")
    if mode not in WALLPAPER_MODES:
        mode = DEFAULT_WALLPAPER_MODE
    if mode == "custom" and not custom_key:
        mode = DEFAULT_WALLPAPER_MODE

    custom_url = f"/api/v1/branding/wallpaper?v={custom_sha}" if custom_key and custom_sha else ""
    has_overrides = bool(values)

    return {
        "site_name": site_name,
        "wallpaper_mode": mode,
        "custom_wallpaper_url": custom_url,
        "has_custom_wallpaper": bool(custom_key),
        "version": version,
        "source": "database" if has_overrides else "default",
    }


def public_branding() -> dict:
    state = get_appearance_state()
    return {
        "site_name": state["site_name"],
        "wallpaper_mode": state["wallpaper_mode"],
        "custom_wallpaper_url": state["custom_wallpaper_url"],
    }


def current_custom_wallpaper() -> tuple[str, str]:
    values = _raw_record().get("values") or {}
    key = values.get("custom_wallpaper_key") or ""
    sha = values.get("custom_wallpaper_sha") or ""
    return (key if isinstance(key, str) else ""), (sha if isinstance(sha, str) else "")


def process_wallpaper_upload(uploaded_file) -> tuple[str, str]:
    """校验并压缩上传壁纸为轻量 WebP（最大 1920x1080），存入预览桶。"""
    if uploaded_file.size > MAX_WALLPAPER_BYTES:
        raise ValueError("壁纸文件不能超过 10 MB。")

    raw_bytes = uploaded_file.read(MAX_WALLPAPER_BYTES + 1)
    if len(raw_bytes) > MAX_WALLPAPER_BYTES:
        raise ValueError("壁纸文件不能超过 10 MB。")

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            if (img.format or "").upper() not in ALLOWED_IMAGE_FORMATS:
                raise ValueError("仅支持 PNG、JPG、WebP 格式的图片。")
            img = ImageOps.exif_transpose(img)
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGB")
            elif img.mode == "RGBA":
                bg = Image.new("RGB", img.size, (228, 238, 227))
                bg.paste(img, mask=img.split()[-1])
                img = bg
            img.thumbnail((1920, 1080), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="WEBP", quality=82, method=4)
            webp_bytes = buf.getvalue()
    except ValueError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as exc:
        raise ValueError("无法识别图片文件或图片分辨率过大，请上传有效的 PNG、JPG 或 WebP 图片。") from exc

    digest = sha256(webp_bytes).hexdigest()[:16]
    key = f"branding/wallpaper-{digest}.webp"
    storage_mod.storage.client.put_object(
        Bucket=settings.S3_BUCKET_PREVIEWS,
        Key=key,
        Body=webp_bytes,
        ContentType="image/webp",
    )
    return key, digest
