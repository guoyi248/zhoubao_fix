"""
GitHub 组织仓库同步、加密配置与在线代码树/文件代理服务。
- 复用 system_config.credentials 对 GitHub PAT 加密存储。
- 支持可选 HTTP/HTTPS 代理（适配校园网服务器环境）。
- 将组织信息、仓库元数据、根目录树、语言占比、贡献者、发布及 README 持久化缓存到数据库，
  离线状态下亦可随时秒开浏览。
"""

from __future__ import annotations

import base64
import logging
import re
from datetime import datetime
from urllib.parse import quote

import requests
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from system_config.credentials import CredentialUnavailable, seal, unseal
from system_config.models import SystemSetting

from .models import RepoSource, TeamRepository

logger = logging.getLogger(__name__)

SETTING_KEY = "achievements.github"
DEFAULT_ORG = "hubu-mdzhang"
DEFAULT_TITLE = "湖大地理信息服务与AI研究小组"
DEFAULT_API_BASE = "https://api.github.com"

TREE_CACHE_TTL = 300   # 5 分钟
BLOB_CACHE_TTL = 300
MAX_PREVIEW_BYTES = 1024 * 1024  # 1 MB 文本在线预览上限

_SAFE_REF_RE = re.compile(r"^[A-Za-z0-9._/\-]{1,120}$")


class GitHubServiceError(Exception):
    """GitHub 同步或代理读取失败时的可读中文异常。"""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _default_record() -> dict:
    return {
        "org_login": DEFAULT_ORG,
        "org_title": DEFAULT_TITLE,
        "api_base_url": DEFAULT_API_BASE,
        "proxy_url": "",
        "org_profile": {},
        "last_synced_at": None,
        "version": 0,
    }


def get_github_config(*, include_token: bool = False) -> dict:
    """读取 GitHub 集成配置；include_token=False 时绝不返回明文 Token。"""
    raw = SystemSetting.objects.filter(key=SETTING_KEY).values_list("value", flat=True).first()
    stored = raw if isinstance(raw, dict) else {}
    defaults = _default_record()
    cfg = {
        "org_login": (stored.get("org_login") or defaults["org_login"]).strip(),
        "org_title": (stored.get("org_title") or defaults["org_title"]).strip(),
        "api_base_url": (stored.get("api_base_url") or defaults["api_base_url"]).strip().rstrip("/"),
        "proxy_url": (stored.get("proxy_url") or "").strip(),
        "org_profile": stored.get("org_profile") if isinstance(stored.get("org_profile"), dict) else {},
        "last_synced_at": stored.get("last_synced_at"),
        "version": int(stored.get("version", 0)),
    }
    secret_box = stored.get("token_box")
    has_token = isinstance(secret_box, dict) and bool(secret_box.get("token"))
    cfg["has_token"] = has_token
    if include_token:
        token = ""
        if has_token:
            dest = [cfg["org_login"], cfg["api_base_url"]]
            if secret_box.get("destination") == dest:
                try:
                    token = unseal(secret_box["token"], section="github", destination=dest)
                except CredentialUnavailable:
                    token = ""
        cfg["token"] = token
    return cfg


def save_github_config(
    *,
    org_login: str | None = None,
    org_title: str | None = None,
    api_base_url: str | None = None,
    proxy_url: str | None = None,
    token: str | None = None,
    clear_token: bool = False,
    org_profile: dict | None = None,
    last_synced_at: str | None = None,
) -> dict:
    row, _ = SystemSetting.objects.get_or_create(key=SETTING_KEY, defaults={"value": {}})
    stored = dict(row.value) if isinstance(row.value, dict) else {}
    prev_org = (stored.get("org_login") or DEFAULT_ORG).strip()
    prev_api = (stored.get("api_base_url") or DEFAULT_API_BASE).strip().rstrip("/")

    next_org = (org_login if org_login is not None else prev_org).strip() or DEFAULT_ORG
    next_title = (org_title if org_title is not None else stored.get("org_title") or DEFAULT_TITLE).strip() or DEFAULT_TITLE
    next_api = (api_base_url if api_base_url is not None else prev_api).strip().rstrip("/") or DEFAULT_API_BASE
    next_proxy = (proxy_url if proxy_url is not None else stored.get("proxy_url") or "").strip()

    stored["org_login"] = next_org
    stored["org_title"] = next_title
    stored["api_base_url"] = next_api
    stored["proxy_url"] = next_proxy
    if org_profile is not None:
        stored["org_profile"] = org_profile
    if last_synced_at is not None:
        stored["last_synced_at"] = last_synced_at

    dest = [next_org, next_api]
    if clear_token:
        stored.pop("token_box", None)
    elif token is not None and token.strip():
        try:
            sealed = seal(token.strip(), section="github", destination=dest)
        except ImproperlyConfigured as exc:
            raise GitHubServiceError(str(exc), status_code=400) from exc
        stored["token_box"] = {"destination": dest, "token": sealed}
    elif prev_org != next_org or prev_api != next_api:
        # 切换组织或 API 地址时清空旧密文绑定，避免凭证错发
        stored.pop("token_box", None)

    stored["version"] = int(stored.get("version", 0)) + 1
    row.value = stored
    row.save(update_fields=["value", "updated_at"])
    return get_github_config(include_token=False)


def _build_session(cfg: dict) -> requests.Session:
    sess = requests.Session()
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "weekly-report-hubu-achievements",
    }
    if cfg.get("token"):
        headers["Authorization"] = f"Bearer {cfg['token']}"
    sess.headers.update(headers)
    if cfg.get("proxy_url"):
        sess.proxies = {"http": cfg["proxy_url"], "https": cfg["proxy_url"]}
    return sess


def _gh_get(sess: requests.Session, cfg: dict, path: str, *, params: dict | None = None, timeout: int = 12):
    url = f"{cfg['api_base_url']}{path}"
    try:
        resp = sess.get(url, params=params, timeout=timeout)
    except requests.exceptions.ProxyError as exc:
        raise GitHubServiceError("无法连接配置的代理服务器，请检查代理地址与端口。", 502) from exc
    except requests.exceptions.Timeout as exc:
        raise GitHubServiceError("连接 GitHub API 超时，请检查服务器网络或配置代理地址。", 504) from exc
    except requests.exceptions.RequestException as exc:
        raise GitHubServiceError(f"无法连接 GitHub API（{exc.__class__.__name__}），请检查网络或代理配置。", 502) from exc

    if resp.status_code == 401:
        raise GitHubServiceError("GitHub Token 无效或已过期，请在系统配置中更新。", 401)
    if resp.status_code == 403:
        remaining = resp.headers.get("X-RateLimit-Remaining")
        if remaining == "0":
            raise GitHubServiceError("GitHub API 请求达到频率上限，请配置只读 Token 提高配额。", 429)
        raise GitHubServiceError("当前 Token 权限不足，无法访问该仓库或组织。", 403)
    if resp.status_code == 404:
        raise GitHubServiceError("GitHub 上未找到对应的组织、仓库或文件路径（私有仓库请确认已配置 Token）。", 404)
    if resp.status_code >= 400:
        raise GitHubServiceError(f"GitHub API 返回异常状态（HTTP {resp.status_code}）。", 502)
    return resp


def _safe_resp_json(resp: requests.Response, default=None):
    """安全解析 JSON 响应，兼容 GitHub 204 No Content 或空响应体。"""
    if getattr(resp, "status_code", 200) == 204 or getattr(resp, "content", None) == b"":
        return default
    try:
        return resp.json()
    except ValueError:
        return default


def _parse_last_page_count(resp: requests.Response) -> int:
    """利用 per_page=1 响应的 Link 头快速拿到总提交数，不消耗额外请求。"""
    link = resp.headers.get("Link", "")
    match = re.search(r'[?&]page=(\d+)>;\s*rel="last"', link)
    if match:
        return int(match.group(1))
    data = _safe_resp_json(resp, [])
    return len(data) if isinstance(data, list) else 0


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    dt = parse_datetime(value)
    if dt and timezone.is_naive(dt):
        dt = timezone.make_aware(dt)
    return dt


def _fetch_org_and_repos(sess: requests.Session, cfg: dict) -> tuple[dict, list[dict]]:
    org = quote(cfg["org_login"], safe="")
    is_org = True
    try:
        profile_raw = _safe_resp_json(_gh_get(sess, cfg, f"/orgs/{org}"), {})
    except GitHubServiceError as exc:
        if exc.status_code != 404:
            raise
        is_org = False
        profile_raw = _safe_resp_json(_gh_get(sess, cfg, f"/users/{org}"), {})
    if not isinstance(profile_raw, dict):
        profile_raw = {}

    profile = {
        "login": profile_raw.get("login", cfg["org_login"]),
        "name": profile_raw.get("name") or cfg["org_title"],
        "avatar_url": profile_raw.get("avatar_url", ""),
        "description": profile_raw.get("description") or profile_raw.get("bio") or "",
        "html_url": profile_raw.get("html_url", f"https://github.com/{cfg['org_login']}"),
        "blog": profile_raw.get("blog", ""),
        "location": profile_raw.get("location", ""),
        "public_repos": profile_raw.get("public_repos", 0),
        "followers": profile_raw.get("followers", 0),
        "type": "Organization" if is_org else "User",
    }

    repos: list[dict] = []
    endpoint = f"/orgs/{org}/repos" if is_org else f"/users/{org}/repos"
    page = 1
    while page <= 5:
        batch = _safe_resp_json(
            _gh_get(
                sess,
                cfg,
                endpoint,
                params={"type": "all" if is_org else "owner", "sort": "pushed", "direction": "desc", "per_page": 100, "page": page},
            ),
            [],
        )
        if not isinstance(batch, list) or not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return profile, repos


def _sort_tree_entries(entries: list[dict]) -> list[dict]:
    normalized = []
    for item in entries:
        if not isinstance(item, dict):
            continue
        item_type = "dir" if item.get("type") == "dir" else "file"
        normalized.append({
            "name": item.get("name", ""),
            "path": item.get("path", ""),
            "type": item_type,
            "size": int(item.get("size") or 0),
            "sha": item.get("sha", ""),
            "html_url": item.get("html_url", ""),
        })
    normalized.sort(key=lambda e: (0 if e["type"] == "dir" else 1, e["name"].lower()))
    return normalized


def _hydrate_repo_details(sess: requests.Session, cfg: dict, full_name: str, default_branch: str) -> dict:
    """拉取单个仓库的语言、分支、标签、发布、贡献者、最新提交、根目录树与 README。"""
    details: dict = {}

    def safe_json(path: str, params: dict | None = None):
        try:
            return _gh_get(sess, cfg, path, params=params, timeout=10)
        except GitHubServiceError:
            return None

    if r := safe_json(f"/repos/{full_name}/languages"):
        data = _safe_resp_json(r)
        if isinstance(data, dict):
            details["languages_json"] = data

    if r := safe_json(f"/repos/{full_name}/branches", {"per_page": 30}):
        data = _safe_resp_json(r)
        if isinstance(data, list):
            details["branches_json"] = [b.get("name", "") for b in data if b.get("name")]

    if r := safe_json(f"/repos/{full_name}/tags", {"per_page": 20}):
        data = _safe_resp_json(r)
        if isinstance(data, list):
            details["tags_json"] = [t.get("name", "") for t in data if t.get("name")]

    if r := safe_json(f"/repos/{full_name}/releases", {"per_page": 5}):
        data = _safe_resp_json(r)
        if isinstance(data, list):
            details["releases_json"] = [
                {
                    "tag_name": rel.get("tag_name", ""),
                    "name": rel.get("name") or rel.get("tag_name", ""),
                    "published_at": rel.get("published_at") or rel.get("created_at"),
                    "html_url": rel.get("html_url", ""),
                    "prerelease": bool(rel.get("prerelease")),
                }
                for rel in data
            ]

    if r := safe_json(f"/repos/{full_name}/contributors", {"per_page": 12}):
        data = _safe_resp_json(r)
        if isinstance(data, list):
            details["contributors_json"] = [
                {
                    "login": c.get("login", ""),
                    "avatar_url": c.get("avatar_url", ""),
                    "html_url": c.get("html_url", ""),
                    "contributions": int(c.get("contributions") or 0),
                }
                for c in data
                if c.get("login")
            ]

    if r := safe_json(f"/repos/{full_name}/commits", {"sha": default_branch, "per_page": 1}):
        data = _safe_resp_json(r)
        details["commits_count"] = _parse_last_page_count(r)
        if isinstance(data, list) and data:
            c = data[0]
            commit_obj = c.get("commit") or {}
            author_obj = commit_obj.get("author") or {}
            gh_author = c.get("author") or {}
            first_line = ((commit_obj.get("message") or "").splitlines() or [""])[0]
            details["latest_commit_json"] = {
                "sha": (c.get("sha") or "")[:7],
                "full_sha": c.get("sha") or "",
                "message": first_line[:160],
                "author": author_obj.get("name") or gh_author.get("login") or "",
                "avatar_url": gh_author.get("avatar_url") or "",
                "date": author_obj.get("date") or "",
                "html_url": c.get("html_url") or "",
            }

    if r := safe_json(f"/repos/{full_name}/contents", {"ref": default_branch}):
        data = _safe_resp_json(r)
        if isinstance(data, list):
            details["root_tree_json"] = _sort_tree_entries(data)

    if r := safe_json(f"/repos/{full_name}/readme", {"ref": default_branch}):
        data = _safe_resp_json(r)
        if isinstance(data, dict) and data.get("content"):
            try:
                decoded = base64.b64decode(data["content"]).decode("utf-8", errors="replace")
                details["readme_filename"] = data.get("name") or "README.md"
                details["readme_content"] = decoded
            except Exception:
                pass

    return details


def test_github_connection() -> dict:
    """管理员测试当前 GitHub 配置（组织名、Token 与代理）是否连通。"""
    cfg = get_github_config(include_token=True)
    with _build_session(cfg) as sess:
        profile, repos = _fetch_org_and_repos(sess, cfg)
    private_count = sum(1 for r in repos if r.get("private"))
    return {
        "ok": True,
        "org_login": profile["login"],
        "org_name": profile["name"],
        "total_repos": len(repos),
        "private_repos": private_count,
        "public_repos": len(repos) - private_count,
    }


def sync_organization_repos() -> dict:
    """同步组织下所有公开与私有仓库到本地数据库缓存。"""
    cfg = get_github_config(include_token=True)
    with _build_session(cfg) as sess:
        profile, raw_repos = _fetch_org_and_repos(sess, cfg)
        now = timezone.now()
        synced_full_names: list[str] = []

        for idx, item in enumerate(raw_repos):
            full_name = item.get("full_name") or ""
            if not full_name:
                continue
            synced_full_names.append(full_name)
            default_branch = item.get("default_branch") or "main"
            owner = (item.get("owner") or {}).get("login") or cfg["org_login"]

            # 为前 12 个活跃仓库同步完整细节（树、语言、README、贡献者），其余点击进入时再按需补全，避免同步耗时过长
            extra = _hydrate_repo_details(sess, cfg, full_name, default_branch) if idx < 12 else {}

            defaults = {
                "owner_login": owner,
                "name": item.get("name") or full_name.split("/")[-1],
                "description": item.get("description") or "",
                "html_url": item.get("html_url") or "",
                "homepage": item.get("homepage") or "",
                "is_private": bool(item.get("private")),
                "default_branch": default_branch,
                "primary_language": item.get("language") or "",
                "stars_count": int(item.get("stargazers_count") or 0),
                "forks_count": int(item.get("forks_count") or 0),
                "watchers_count": int(item.get("watchers_count") or 0),
                "open_issues_count": int(item.get("open_issues_count") or 0),
                "topics_json": item.get("topics") or [],
                "source": RepoSource.GITHUB,
                "pushed_at": _parse_iso(item.get("pushed_at")),
                "synced_at": now,
                **extra,
            }
            TeamRepository.objects.update_or_create(full_name=full_name, defaults=defaults)

    save_github_config(org_profile=profile, last_synced_at=now.isoformat())
    return {
        "synced_count": len(synced_full_names),
        "org_profile": profile,
        "synced_at": now.isoformat(),
    }


def sync_single_repo(repo: TeamRepository) -> TeamRepository:
    """刷新单个 GitHub 仓库的完整详情并写入缓存。"""
    if repo.source != RepoSource.GITHUB:
        return repo
    cfg = get_github_config(include_token=True)
    with _build_session(cfg) as sess:
        item = _safe_resp_json(_gh_get(sess, cfg, f"/repos/{repo.full_name}"), {})
        if not isinstance(item, dict):
            item = {}
        default_branch = item.get("default_branch") or repo.default_branch or "main"
        extra = _hydrate_repo_details(sess, cfg, repo.full_name, default_branch)
    now = timezone.now()

    repo.description = item.get("description") or ""
    repo.html_url = item.get("html_url") or repo.html_url
    repo.homepage = item.get("homepage") or ""
    repo.is_private = bool(item.get("private"))
    repo.default_branch = default_branch
    repo.primary_language = item.get("language") or ""
    repo.stars_count = int(item.get("stargazers_count") or 0)
    repo.forks_count = int(item.get("forks_count") or 0)
    repo.watchers_count = int(item.get("watchers_count") or 0)
    repo.open_issues_count = int(item.get("open_issues_count") or 0)
    repo.topics_json = item.get("topics") or []
    repo.pushed_at = _parse_iso(item.get("pushed_at"))
    repo.synced_at = now
    for key, val in extra.items():
        setattr(repo, key, val)
    repo.save()
    return repo


def _clean_repo_path(path: str) -> str:
    cleaned = (path or "").strip().strip("/")
    parts = [p for p in cleaned.split("/") if p]
    if any(p in {".", ".."} for p in parts):
        raise GitHubServiceError("文件路径不合法。", 400)
    return "/".join(parts)


def _clean_ref(ref: str, default_branch: str) -> str:
    val = (ref or default_branch or "main").strip()
    if not _SAFE_REF_RE.match(val):
        raise GitHubServiceError("分支或标签名称不合法。", 400)
    return val


def fetch_repo_tree(repo: TeamRepository, *, ref: str = "", path: str = "") -> dict:
    """获取仓库指定分支和子目录的文件列表，根目录优先缓存兜底。"""
    clean_path = _clean_repo_path(path)
    target_ref = _clean_ref(ref, repo.default_branch)

    if repo.source == RepoSource.MANUAL:
        return {
            "ref": target_ref,
            "path": clean_path,
            "entries": repo.root_tree_json if not clean_path else [],
            "cached": True,
        }

    cache_key = f"achievements:tree:{repo.pk}:{target_ref}:{clean_path}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    cfg = get_github_config(include_token=True)
    encoded_path = "/" + quote(clean_path, safe="/") if clean_path else ""
    try:
        with _build_session(cfg) as sess:
            resp = _gh_get(sess, cfg, f"/repos/{repo.full_name}/contents{encoded_path}", params={"ref": target_ref})
        raw = _safe_resp_json(resp, [])
        entries = _sort_tree_entries(raw if isinstance(raw, list) else [])
        result = {"ref": target_ref, "path": clean_path, "entries": entries, "cached": False}
        cache.set(cache_key, result, timeout=TREE_CACHE_TTL)
        if not clean_path and target_ref == repo.default_branch and entries:
            repo.root_tree_json = entries
            repo.save(update_fields=["root_tree_json", "updated_at"])
        return result
    except GitHubServiceError:
        if not clean_path and repo.root_tree_json:
            return {"ref": target_ref, "path": "", "entries": repo.root_tree_json, "cached": True, "offline_fallback": True}
        raise


def fetch_repo_blob(repo: TeamRepository, *, ref: str = "", path: str) -> dict:
    """获取仓库指定文件的内容供在线预览。"""
    clean_path = _clean_repo_path(path)
    if not clean_path:
        raise GitHubServiceError("请指定要查看的文件路径。", 400)
    target_ref = _clean_ref(ref, repo.default_branch)

    # README 本地缓存快捷兜底
    if repo.source == RepoSource.MANUAL:
        if clean_path.lower() == (repo.readme_filename or "README.md").lower():
            return {
                "ref": target_ref,
                "path": clean_path,
                "name": repo.readme_filename or "README.md",
                "size": len(repo.readme_content.encode("utf-8")),
                "is_binary": False,
                "content": repo.readme_content,
                "html_url": repo.html_url,
            }
        raise GitHubServiceError("手动登记的项目暂不支持查看子文件内容。", 404)

    cache_key = f"achievements:blob:{repo.pk}:{target_ref}:{clean_path}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    cfg = get_github_config(include_token=True)
    encoded_path = quote(clean_path, safe="/")
    try:
        with _build_session(cfg) as sess:
            data = _safe_resp_json(_gh_get(sess, cfg, f"/repos/{repo.full_name}/contents/{encoded_path}", params={"ref": target_ref}), {})
    except GitHubServiceError:
        if clean_path.lower() == (repo.readme_filename or "README.md").lower() and repo.readme_content:
            return {
                "ref": target_ref,
                "path": clean_path,
                "name": repo.readme_filename or "README.md",
                "size": len(repo.readme_content.encode("utf-8")),
                "is_binary": False,
                "content": repo.readme_content,
                "html_url": repo.html_url,
                "offline_fallback": True,
            }
        raise

    if not isinstance(data, dict) or data.get("type") != "file":
        raise GitHubServiceError("目标路径不是可预览的文件。", 400)

    size = int(data.get("size") or 0)
    name = data.get("name") or clean_path.split("/")[-1]
    html_url = data.get("html_url") or ""
    download_url = data.get("download_url") or ""

    if size > MAX_PREVIEW_BYTES:
        result = {
            "ref": target_ref,
            "path": clean_path,
            "name": name,
            "size": size,
            "is_binary": True,
            "too_large": True,
            "content": "",
            "html_url": html_url,
            "download_url": download_url,
        }
        cache.set(cache_key, result, timeout=BLOB_CACHE_TTL)
        return result

    raw_b64 = data.get("content") or ""
    raw_bytes = base64.b64decode(raw_b64) if raw_b64 else b""
    is_binary = b"\x00" in raw_bytes[:4096]
    content = "" if is_binary else raw_bytes.decode("utf-8", errors="replace")
    result = {
        "ref": target_ref,
        "path": clean_path,
        "name": name,
        "size": size or len(raw_bytes),
        "is_binary": is_binary,
        "too_large": False,
        "content": content,
        "html_url": html_url,
        "download_url": download_url,
    }
    cache.set(cache_key, result, timeout=BLOB_CACHE_TTL)
    return result
