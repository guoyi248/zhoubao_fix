from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from django.utils.cache import get_conditional_response
from django.utils.http import quote_etag
from rest_framework.decorators import api_view, authentication_classes, parser_classes, permission_classes
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from audit.events import record
from audit.models import AuditEvent
from common.exceptions import PermissionDeniedError
from common import storage as storage_mod
from . import appearance, attachment_limits
from .credentials import seal
from .integrations import (KEYS, SECRET_FIELD, defaults, destination, effective_config,
                           get_config, http_address, mail_issues, model_issues)
from .models import SystemSetting
from .serializers import ModelFields, MailFields


def _public(section, values):
    url_name = "base_url" if section == "model" else "site_url"
    if values[url_name] and not http_address(values[url_name]):
        # Existing .env URLs may contain embedded credentials.
        values[url_name] = ""
    return values


def _error(message, status=400):
    return Response({"code": "CONFIG_CONFLICT" if status == 409 else "INVALID_CONFIG", "message": message}, status=status)


def _persist(request, row, value, label, reset):
    with transaction.atomic():
        saved = SystemSetting.objects.filter(pk=row.pk, value__version=value["version"] - 1).update(
            value=value, updated_at=timezone.now()
        )
        if saved:
            summary = ("恢复环境配置 · " if reset else "更新配置 · ") + label
            record(request, AuditEvent.EventType.SYSTEM_SETTING_CHANGED, summary, target=row, risk="medium")
        return bool(saved)


@api_view(["GET", "PATCH"])
def attachment_policy(request):
    if not request.user.is_admin:
        raise PermissionDeniedError()
    if request.method == "GET":
        return Response(attachment_limits.policy())
    data = request.data
    if not isinstance(data, dict) or type(data.get("version")) is not int:
        return _error("版本号无效，请重新载入。")
    reset = data.get("reset") is True
    patch = data.get("values", {})
    hard = attachment_limits.ceilings()
    if not isinstance(patch, dict) or set(patch) - set(hard) or (reset and patch) or (not reset and not patch):
        return _error("请填写有效的附件限制。")
    labels = {"count": "附件数量", "file_bytes": "单文件大小", "total_bytes": "附件总大小"}
    for field, val in patch.items():
        if type(val) is not int or not 0 < val <= hard[field]:
            limit = str(hard[field]) + " 个" if field == "count" else attachment_limits.byte_label(hard[field])
            return _error(labels[field] + "必须大于零，且不能超过部署上限 " + limit)
    row, _ = SystemSetting.objects.get_or_create(key=attachment_limits.KEY, defaults={"value": {"version": 0, "values": {}}})
    value = {"version": data["version"] + 1, "values": {} if reset else {**row.value["values"], **patch}}
    if not _persist(request, row, value, "附件限制", reset):
        return _error("其他管理员已更新此配置，请重新载入后再保存。", 409)
    return Response(attachment_limits.policy(value))


@api_view(["GET"])
def list_config(request):
    if not request.user.is_admin:
        raise PermissionDeniedError()
    excluded = {*KEYS.values(), "achievements.github"}
    return Response(dict(SystemSetting.objects.exclude(key__in=excluded).values_list("key", "value")))


@api_view(["GET", "PATCH"])
def integrations(request):
    if not request.user.is_admin:
        raise PermissionDeniedError()
    if request.method == "GET":
        return Response({section: _public(section, get_config(section)) for section in KEYS})

    payload = request.data
    if not isinstance(payload, dict) or payload.get("section") not in ("model", "mail"):
        return _error("请选择模型解析或邮箱提醒。")
    section = payload["section"]
    version = payload.get("version")
    reset = payload.get("reset") is True
    patch = payload.get("values", {})
    if type(version) is not int or version < 0 or not isinstance(patch, dict) or (reset and patch):
        return _error("配置数据无效，请刷新页面。")
    form = (ModelFields if section == "model" else MailFields)(data=patch, partial=True)
    if set(patch) - set(form.fields):
        return _error("包含不支持的配置项。")
    if not form.is_valid():
        field, messages = next(iter(form.errors.items()))
        return _error(f"{field} · {messages[0]}")
    changes = dict(form.validated_data)
    if not changes and not reset:
        return _error("尚未修改配置。")
    if "body_template" in changes and isinstance(changes["body_template"], str):
        changes["body_template"] = changes["body_template"].replace("\r\n", "\n").replace("\r", "\n")
    for field_name, value in changes.items():
        if not isinstance(value, str):
            continue
        allowed_ctrl = "\n\t" if field_name == "body_template" else ""
        if any((ord(c) < 32 and c not in allowed_ctrl) or ord(c) == 127 for c in value):
            return _error("配置不能包含换行或控制字符。")

    row, _ = SystemSetting.objects.get_or_create(key=KEYS[section], defaults={"value": {"version": 0, "values": {}}})
    old = row.value
    if old["version"] != version:
        return _error("其他管理员已更新此配置，请重新载入后再保存。", 409)
    secret_field = SECRET_FIELD[section]
    secret = changes.pop(secret_field, None)
    overrides = {} if reset else {**old["values"], **changes}
    current = effective_config(section, old)
    updated = {**defaults(section), **overrides}
    address = destination(section, updated)
    if secret:
        try:
            overrides[secret_field] = {"destination": address, "token": seal(secret, section=section, destination=address)}
        except ImproperlyConfigured as exc:
            return _error(str(exc))
    elif not reset and (secret == "" or destination(section, current) != address):
        # Never send an existing credential to a new host, account or protocol.
        overrides[secret_field] = ""

    value = {"version": version + 1, "values": overrides}
    effective = effective_config(section, value)
    issues = (model_issues if section == "model" else mail_issues)(effective)
    if not reset and effective["enabled"] and issues:
        return _error("启用前请补全或修正：" + "、".join(issues))
    if not reset and section == "mail" and effective["use_ssl"] and effective["use_tls"]:
        return _error("请选择一种 SMTP 加密方式。")

    label = "模型解析" if section == "model" else "邮箱提醒"
    if not _persist(request, row, value, label, reset):
        return _error("其他管理员已更新此配置，请重新载入后再保存。", 409)
    return Response(_public(section, effective))


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def public_branding_view(request):
    """公开站点名称与壁纸配置（登录页与工作区共用）。"""
    response = Response(appearance.public_branding())
    response["Cache-Control"] = "public, max-age=60"
    return response


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def public_wallpaper_view(request):
    """流式返回管理员上传的自定义静态壁纸（WebP + 长效缓存）。"""
    key, sha = appearance.current_custom_wallpaper()
    if not key or not sha:
        return Response({"message": "未设置自定义壁纸"}, status=404)
    etag = quote_etag(f"wallpaper:{sha}")
    response = get_conditional_response(request, etag=etag)
    if response is None:
        try:
            body = storage_mod.storage.download_to_bytes(settings.S3_BUCKET_PREVIEWS, key)
        except FileNotFoundError:
            return Response({"message": "自定义壁纸文件不存在"}, status=404)
        response = HttpResponse(body, content_type="image/webp")
    response["ETag"] = etag
    response["Cache-Control"] = "public, max-age=86400"
    return response


@api_view(["GET", "PATCH"])
def appearance_config(request):
    """管理员读取或更新站点外观与命名。"""
    if not request.user.is_admin:
        raise PermissionDeniedError()
    if request.method == "GET":
        return Response(appearance.get_appearance_state())

    data = request.data
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] < 0:
        return _error("版本号无效，请重新载入。")
    reset = data.get("reset") is True
    patch = data.get("values", {})
    allowed_fields = {"site_name", "wallpaper_mode"}
    if not isinstance(patch, dict) or set(patch) - allowed_fields or (reset and patch) or (not reset and not patch):
        return _error("请填写有效的外观配置。")

    row, _ = SystemSetting.objects.get_or_create(
        key=appearance.KEY,
        defaults={"value": {"version": 0, "values": {}}, "is_public": True},
    )
    old_values = dict(row.value.get("values") or {})
    cleaned = {}
    if not reset:
        if "site_name" in patch:
            name = patch["site_name"]
            if not isinstance(name, str) or not name.strip():
                return _error("系统名称不能为空。")
            name = name.strip()
            if len(name) > appearance.MAX_SITE_NAME_LEN:
                return _error(f"系统名称不能超过 {appearance.MAX_SITE_NAME_LEN} 个字符。")
            if any(ord(c) < 32 or ord(c) == 127 for c in name):
                return _error("系统名称不能包含换行或控制字符。")
            cleaned["site_name"] = name
        if "wallpaper_mode" in patch:
            mode = patch["wallpaper_mode"]
            if mode not in appearance.WALLPAPER_MODES:
                return _error("不支持的壁纸选项。")
            if mode == "custom" and not old_values.get("custom_wallpaper_key"):
                return _error("请先上传自定义壁纸。")
            cleaned["wallpaper_mode"] = mode

    new_values = {} if reset else {**old_values, **cleaned}
    value = {"version": data["version"] + 1, "values": new_values}
    if not _persist(request, row, value, "外观与命名", reset):
        return _error("其他管理员已更新此配置，请重新载入后再保存。", 409)
    if reset:
        old_key = old_values.get("custom_wallpaper_key")
        if isinstance(old_key, str) and old_key:
            try:
                storage_mod.storage.delete_object(settings.S3_BUCKET_PREVIEWS, old_key)
            except Exception:
                pass
    return Response(appearance.get_appearance_state(value))


@api_view(["POST"])
@parser_classes([MultiPartParser])
def upload_appearance_wallpaper(request):
    """管理员上传自定义静态壁纸并设为当前壁纸。"""
    if not request.user.is_admin:
        raise PermissionDeniedError()
    uploaded = request.FILES.get("file")
    if not uploaded:
        return _error("请选择要上传的壁纸图片。")
    try:
        key, digest = appearance.process_wallpaper_upload(uploaded)
    except ValueError as exc:
        return _error(str(exc))

    old_key = ""
    with transaction.atomic():
        row, _ = SystemSetting.objects.select_for_update().get_or_create(
            key=appearance.KEY,
            defaults={"value": {"version": 0, "values": {}}, "is_public": True},
        )
        old_version = row.value.get("version", 0) if isinstance(row.value, dict) else 0
        old_values = dict(row.value.get("values") or {}) if isinstance(row.value, dict) else {}
        old_key = old_values.get("custom_wallpaper_key") or ""
        new_values = {
            **old_values,
            "wallpaper_mode": "custom",
            "custom_wallpaper_key": key,
            "custom_wallpaper_sha": digest,
        }
        value = {"version": old_version + 1, "values": new_values}
        row.value = value
        row.is_public = True
        row.updated_at = timezone.now()
        row.save(update_fields=["value", "is_public", "updated_at"])
        record(request, AuditEvent.EventType.SYSTEM_SETTING_CHANGED, "更新配置 · 自定义壁纸", target=row, risk="medium")
    if isinstance(old_key, str) and old_key and old_key != key:
        try:
            storage_mod.storage.delete_object(settings.S3_BUCKET_PREVIEWS, old_key)
        except Exception:
            pass
    return Response(appearance.get_appearance_state(value))
