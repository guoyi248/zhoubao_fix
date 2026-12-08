"""团队成果视图：GitHub 组织仓库浏览/同步 + 论文/软著/专利学术成果库。"""

from pathlib import Path
import uuid
from urllib.parse import quote

from django.conf import settings
from django.db.models import Count, Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, parser_classes
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from common.exceptions import ObjectNotFound, PermissionDeniedError
from common import storage as storage_mod

from .github_service import (
    GitHubServiceError,
    fetch_repo_blob,
    fetch_repo_tree,
    get_github_config,
    save_github_config,
    sync_organization_repos,
    sync_single_repo,
    test_github_connection,
)
from .models import AcademicAchievement, AchievementCategory, RepoSource, TeamRepository
from .serializers import (
    AcademicAchievementSerializer,
    AcademicAchievementWriteSerializer,
    GitHubConfigPatchSerializer,
    ManualRepositorySerializer,
    TeamRepositoryDetailSerializer,
    TeamRepositoryListSerializer,
)

ALLOWED_PROOF_EXTS = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".doc", ".docx"}
_EXT_TO_MIME = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
_SAFE_INLINE_MIMES = {"application/pdf", "image/png", "image/jpeg", "image/webp"}
MAX_PROOF_BYTES = 30 * 1024 * 1024  # 30 MB


def _require_admin(user):
    if not user.is_authenticated or not user.is_active or not user.is_admin:
        raise PermissionDeniedError()


# ═══════════════════════════════════════════════════════════════
# GitHub 配置（仅管理员）
# ═══════════════════════════════════════════════════════════════


@api_view(["GET", "PATCH"])
def github_config_view(request):
    _require_admin(request.user)
    if request.method == "GET":
        return Response(get_github_config(include_token=False))

    form = GitHubConfigPatchSerializer(data=request.data, partial=True)
    form.is_valid(raise_exception=True)
    data = form.validated_data
    try:
        updated = save_github_config(
            org_login=data.get("org_login"),
            org_title=data.get("org_title"),
            api_base_url=data.get("api_base_url"),
            proxy_url=data.get("proxy_url"),
            token=data.get("token"),
            clear_token=bool(data.get("clear_token")),
        )
    except GitHubServiceError as exc:
        return Response({"code": "GITHUB_CONFIG_ERROR", "message": exc.message}, status=exc.status_code)
    return Response(updated)


@api_view(["POST"])
def github_config_test_view(request):
    _require_admin(request.user)
    try:
        result = test_github_connection()
    except GitHubServiceError as exc:
        return Response({"code": "GITHUB_TEST_FAILED", "message": exc.message}, status=exc.status_code)
    return Response(result)


# ═══════════════════════════════════════════════════════════════
# 团队 GitHub 代码仓库（全员可读，管理员可同步与手动维护）
# ═══════════════════════════════════════════════════════════════


@api_view(["GET"])
def repo_list_view(request):
    """GET /api/v1/achievements/repos —— 组织概览与仓库列表（支持筛选搜索）。"""
    cfg = get_github_config(include_token=False)
    qs = TeamRepository.objects.all()

    q = (request.GET.get("q") or "").strip()
    lang = (request.GET.get("language") or "").strip()
    visibility = (request.GET.get("visibility") or "").strip()

    if q:
        qs = qs.filter(
            Q(name__icontains=q)
            | Q(full_name__icontains=q)
            | Q(description__icontains=q)
            | Q(primary_language__icontains=q)
        )
    if lang:
        qs = qs.filter(primary_language__iexact=lang)
    if visibility == "private":
        qs = qs.filter(is_private=True)
    elif visibility == "public":
        qs = qs.filter(is_private=False)

    all_languages = sorted(
        {
            name
            for name in TeamRepository.objects.exclude(primary_language="").values_list("primary_language", flat=True)
        }
    )

    org_profile = cfg["org_profile"] or {}
    return Response({
        "organization": {
            "login": org_profile.get("login") or cfg["org_login"],
            "title": cfg["org_title"] or org_profile.get("name") or cfg["org_login"],
            "avatar_url": org_profile.get("avatar_url") or "",
            "description": org_profile.get("description") or "",
            "html_url": org_profile.get("html_url") or f"https://github.com/{cfg['org_login']}",
            "last_synced_at": cfg["last_synced_at"],
            "has_token": cfg["has_token"],
        },
        "languages": all_languages,
        "total": TeamRepository.objects.count(),
        "private_count": TeamRepository.objects.filter(is_private=True).count(),
        "repos": TeamRepositoryListSerializer(qs, many=True).data,
    })


@api_view(["POST"])
def repo_sync_all_view(request):
    """POST /api/v1/achievements/repos/sync —— 管理员一键同步组织下所有 GitHub 仓库。"""
    _require_admin(request.user)
    try:
        result = sync_organization_repos()
    except GitHubServiceError as exc:
        return Response({"code": "GITHUB_SYNC_FAILED", "message": exc.message}, status=exc.status_code)
    return Response(result)


@api_view(["POST"])
def repo_create_manual_view(request):
    """POST /api/v1/achievements/repos/manual —— 管理员手动登记/补充仓库（离线可用）。"""
    _require_admin(request.user)
    form = ManualRepositorySerializer(data=request.data)
    form.is_valid(raise_exception=True)
    data = form.validated_data
    cfg = get_github_config(include_token=False)
    owner = data["owner_login"].strip() or cfg["org_login"]
    name = data["name"].strip()
    full_name = f"{owner}/{name}"

    if TeamRepository.objects.filter(full_name=full_name).exists():
        return Response({"code": "REPO_EXISTS", "message": f"仓库 {full_name} 已存在"}, status=409)

    repo = TeamRepository.objects.create(
        full_name=full_name,
        owner_login=owner,
        name=name,
        description=data["description"].strip(),
        html_url=data["html_url"].strip() or f"https://github.com/{full_name}",
        homepage=data["homepage"].strip(),
        is_private=data["is_private"],
        is_pinned=data["is_pinned"],
        default_branch=data["default_branch"].strip() or "main",
        primary_language=data["primary_language"].strip(),
        topics_json=data["topics_json"],
        branches_json=[data["default_branch"].strip() or "main"],
        readme_content=data["readme_content"],
        source=RepoSource.MANUAL,
        pushed_at=timezone.now(),
        synced_at=timezone.now(),
    )
    return Response(TeamRepositoryDetailSerializer(repo).data, status=status.HTTP_201_CREATED)


@api_view(["GET", "PATCH", "DELETE"])
def repo_detail_view(request, repo_id):
    """GET 仓库详情（全员可读）；PATCH / DELETE（仅管理员）。"""
    repo = get_object_or_404(TeamRepository, id=repo_id)

    if request.method == "GET":
        # 如果是从 GitHub 同步列表而来但还没拉取过目录树/语言详情，自动按需补拉一次（失败则优雅回退缓存）
        if repo.source == RepoSource.GITHUB and not repo.root_tree_json and not repo.readme_content:
            try:
                repo = sync_single_repo(repo)
            except GitHubServiceError:
                pass
        return Response(TeamRepositoryDetailSerializer(repo).data)

    _require_admin(request.user)
    if request.method == "DELETE":
        repo.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    form = ManualRepositorySerializer(data=request.data, partial=True)
    form.is_valid(raise_exception=True)
    data = form.validated_data
    for field in (
        "description", "html_url", "homepage", "is_private", "is_pinned",
        "default_branch", "primary_language", "topics_json", "readme_content",
    ):
        if field in data:
            setattr(repo, field, data[field])
    repo.save()
    return Response(TeamRepositoryDetailSerializer(repo).data)


@api_view(["POST"])
def repo_sync_one_view(request, repo_id):
    """POST /api/v1/achievements/repos/{id}/sync —— 刷新单个 GitHub 仓库。"""
    _require_admin(request.user)
    repo = get_object_or_404(TeamRepository, id=repo_id)
    try:
        repo = sync_single_repo(repo)
    except GitHubServiceError as exc:
        return Response({"code": "GITHUB_SYNC_FAILED", "message": exc.message}, status=exc.status_code)
    return Response(TeamRepositoryDetailSerializer(repo).data)


@api_view(["GET"])
def repo_tree_view(request, repo_id):
    """GET /api/v1/achievements/repos/{id}/tree?ref=main&path=frontend"""
    repo = get_object_or_404(TeamRepository, id=repo_id)
    try:
        data = fetch_repo_tree(repo, ref=request.GET.get("ref", ""), path=request.GET.get("path", ""))
    except GitHubServiceError as exc:
        return Response({"code": "GITHUB_TREE_FAILED", "message": exc.message}, status=exc.status_code)
    return Response(data)


@api_view(["GET"])
def repo_blob_view(request, repo_id):
    """GET /api/v1/achievements/repos/{id}/blob?ref=main&path=README.md"""
    repo = get_object_or_404(TeamRepository, id=repo_id)
    try:
        data = fetch_repo_blob(repo, ref=request.GET.get("ref", ""), path=request.GET.get("path", ""))
    except GitHubServiceError as exc:
        return Response({"code": "GITHUB_BLOB_FAILED", "message": exc.message}, status=exc.status_code)
    return Response(data)


# ═══════════════════════════════════════════════════════════════
# 论文 / 软著 / 专利学术成果库（全员可读，管理员可增删改与传附件）
# ═══════════════════════════════════════════════════════════════


@api_view(["GET", "POST"])
def academic_list_view(request):
    if request.method == "GET":
        qs = AcademicAchievement.objects.select_related("created_by").all()
        category = (request.GET.get("category") or "").strip()
        year = (request.GET.get("year") or "").strip()
        q = (request.GET.get("q") or "").strip()

        if category:
            qs = qs.filter(category=category)
        if year.isdigit():
            qs = qs.filter(year=int(year))
        if q:
            qs = qs.filter(
                Q(title__icontains=q)
                | Q(authors__icontains=q)
                | Q(venue__icontains=q)
                | Q(identifier__icontains=q)
                | Q(level__icontains=q)
                | Q(abstract__icontains=q)
            )

        raw_counts = dict(
            AcademicAchievement.objects.values_list("category").annotate(c=Count("id"))
        )
        counts = {
            "total": sum(raw_counts.values()),
            **{choice.value: raw_counts.get(choice.value, 0) for choice in AchievementCategory},
        }
        years = list(
            AcademicAchievement.objects.values_list("year", flat=True).distinct().order_by("-year")
        )
        return Response({
            "counts": counts,
            "years": years,
            "items": AcademicAchievementSerializer(qs, many=True).data,
        })

    _require_admin(request.user)
    form = AcademicAchievementWriteSerializer(data=request.data)
    form.is_valid(raise_exception=True)
    item = AcademicAchievement.objects.create(
        **form.validated_data,
        created_by=request.user,
        updated_by=request.user,
    )
    return Response(AcademicAchievementSerializer(item).data, status=status.HTTP_201_CREATED)


@api_view(["GET", "PATCH", "DELETE"])
def academic_detail_view(request, achievement_id):
    item = get_object_or_404(AcademicAchievement, id=achievement_id)
    if request.method == "GET":
        return Response(AcademicAchievementSerializer(item).data)

    _require_admin(request.user)
    if request.method == "DELETE":
        if item.attachment_object_key:
            try:
                storage_mod.storage.delete_object(settings.S3_BUCKET_ORIGINALS, item.attachment_object_key)
            except Exception:
                pass
        item.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    form = AcademicAchievementWriteSerializer(data=request.data, partial=True)
    form.is_valid(raise_exception=True)
    for key, val in form.validated_data.items():
        setattr(item, key, val)
    item.updated_by = request.user
    item.save()
    return Response(AcademicAchievementSerializer(item).data)


@api_view(["GET", "POST", "DELETE"])
@parser_classes([MultiPartParser])
def academic_attachment_view(request, achievement_id):
    """成果证明材料/论文全文 PDF 上传（管理员）与下载预览（全员）。"""
    item = get_object_or_404(AcademicAchievement, id=achievement_id)

    if request.method == "GET":
        if not item.attachment_object_key:
            return Response({"code": "NO_ATTACHMENT", "message": "该成果尚未上传证明文件"}, status=404)
        try:
            stream = storage_mod.storage.generate_download_stream(settings.S3_BUCKET_ORIGINALS, item.attachment_object_key)
        except (FileNotFoundError, ObjectNotFound):
            return Response({"code": "NOT_FOUND", "message": "证明文件不存在"}, status=404)
        ext = Path(item.attachment_name or item.attachment_object_key).suffix.lower()
        mime = _EXT_TO_MIME.get(ext, "application/octet-stream")
        inline = mime in _SAFE_INLINE_MIMES
        resp = FileResponse(stream, content_type=mime)
        disposition = "inline" if inline else "attachment"
        encoded = quote(item.attachment_name or "attachment")
        resp["Content-Disposition"] = f"{disposition}; filename*=UTF-8''{encoded}"
        resp["X-Content-Type-Options"] = "nosniff"
        return resp

    _require_admin(request.user)
    if request.method == "DELETE":
        if item.attachment_object_key:
            try:
                storage_mod.storage.delete_object(settings.S3_BUCKET_ORIGINALS, item.attachment_object_key)
            except Exception:
                pass
            item.attachment_name = ""
            item.attachment_object_key = ""
            item.attachment_size = 0
            item.attachment_mime = ""
            item.updated_by = request.user
            item.save(update_fields=[
                "attachment_name", "attachment_object_key", "attachment_size",
                "attachment_mime", "updated_by", "updated_at",
            ])
        return Response(AcademicAchievementSerializer(item).data)

    uploaded = request.FILES.get("file")
    if not uploaded:
        return Response({"code": "NO_FILE", "message": "请选择要上传的文件"}, status=400)
    ext = Path(uploaded.name).suffix.lower()
    if ext not in ALLOWED_PROOF_EXTS:
        return Response({"code": "FILE_TYPE_NOT_ALLOWED", "message": "仅支持 PDF、图片或 Word 证明文件"}, status=400)
    if uploaded.size <= 0 or uploaded.size > MAX_PROOF_BYTES:
        return Response({"code": "FILE_TOO_LARGE", "message": "文件不能为空且不能超过 30 MB"}, status=400)

    old_key = item.attachment_object_key
    new_key = f"achievements/{item.pk}/{uuid.uuid4()}{ext}"
    result = storage_mod.storage.upload_stream(settings.S3_BUCKET_ORIGINALS, new_key, uploaded)
    safe_name = Path(uploaded.name or f"attachment{ext}").name
    if len(safe_name) > 255:
        safe_name = safe_name[: 255 - len(ext)] + ext
    item.attachment_name = safe_name
    item.attachment_object_key = new_key
    item.attachment_size = result["size"]
    item.attachment_mime = _EXT_TO_MIME.get(ext, "application/octet-stream")
    item.updated_by = request.user
    item.save(update_fields=[
        "attachment_name", "attachment_object_key", "attachment_size",
        "attachment_mime", "updated_by", "updated_at",
    ])
    if old_key and old_key != new_key:
        try:
            storage_mod.storage.delete_object(settings.S3_BUCKET_ORIGINALS, old_key)
        except Exception:
            pass
    return Response(AcademicAchievementSerializer(item).data, status=status.HTTP_201_CREATED)
