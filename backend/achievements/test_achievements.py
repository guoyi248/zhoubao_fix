"""团队成果模块测试：GitHub 配置加密、仓库同步/离线浏览、学术成果增删改查与权限。"""

import base64
import io
from unittest.mock import patch

import pytest
from django.test import Client

from accounts.models import AccountStatus, User, UserRole
from achievements.models import TeamRepository


@pytest.fixture
def admin_and_member(db):
    admin = User.objects.create_user(
        username="ach_admin",
        display_name="管理员",
        role=UserRole.ADMIN,
        account_status=AccountStatus.ACTIVE,
    )
    member = User.objects.create_user(
        username="ach_member",
        display_name="普通成员",
        role=UserRole.MEMBER,
        account_status=AccountStatus.ACTIVE,
    )
    ca = Client()
    ca.force_login(admin)
    cm = Client()
    cm.force_login(member)
    return ca, cm


@pytest.mark.django_db
def test_github_config_encryption_and_rbac(settings):
    settings.SECRET_KEY = "test-secret-key-for-achievements-encryption"
    admin = User.objects.create_user(
        username="ach_admin_cfg",
        display_name="管理员",
        role=UserRole.ADMIN,
        account_status=AccountStatus.ACTIVE,
    )
    member = User.objects.create_user(
        username="ach_member_cfg",
        display_name="普通成员",
        role=UserRole.MEMBER,
        account_status=AccountStatus.ACTIVE,
    )
    ca = Client()
    ca.force_login(admin)
    cm = Client()
    cm.force_login(member)
    assert cm.get("/api/v1/achievements/github-config").status_code == 403

    resp = ca.patch(
        "/api/v1/achievements/github-config",
        {
            "org_login": "hubu-mdzhang",
            "org_title": "湖大地理信息服务与AI研究小组",
            "proxy_url": "http://127.0.0.1:7890",
            "token": "github_pat_secret_123456",
        },
        content_type="application/json",
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["has_token"] is True
    assert "token" not in body
    assert b"github_pat_secret_123456" not in resp.content


@pytest.mark.django_db
def test_repo_manual_and_github_tree_preview(admin_and_member):
    ca, cm = admin_and_member

    # 普通成员不能手动登记或触发同步
    assert cm.post("/api/v1/achievements/repos/manual", {"name": "demo"}, content_type="application/json").status_code == 403
    assert cm.post("/api/v1/achievements/repos/sync").status_code == 403

    # 管理员手动登记项目
    created = ca.post(
        "/api/v1/achievements/repos/manual",
        {
            "name": "oge-track1",
            "description": "基于 OGE 的土地沙化检测平台",
            "primary_language": "Java",
            "is_private": True,
            "is_pinned": True,
            "topics_json": ["OGE", "GIS"],
            "readme_content": "# 基于 OGE 的土地沙化检测平台\n\n测试文档",
        },
        content_type="application/json",
    )
    assert created.status_code == 201
    repo_id = created.json()["id"]

    # 普通成员可列出并查看仓库详情
    listed = cm.get("/api/v1/achievements/repos")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["repos"][0]["name"] == "oge-track1"

    detail = cm.get(f"/api/v1/achievements/repos/{repo_id}")
    assert detail.status_code == 200
    assert "土地沙化检测平台" in detail.json()["readme_content"]

    # 测试模拟 GitHub 同步目录树与文件内容
    repo = TeamRepository.objects.get(pk=repo_id)
    repo.source = "github"
    repo.save(update_fields=["source"])

    class FakeResp:
        def __init__(self, payload):
            self._payload = payload
            self.status_code = 200
            self.headers = {}

        def json(self):
            return self._payload

    tree_payload = [
        {"name": "README.md", "path": "README.md", "type": "file", "size": 120, "sha": "aaa"},
        {"name": "backend", "path": "backend", "type": "dir", "size": 0, "sha": "bbb"},
    ]
    blob_payload = {
        "type": "file",
        "name": "README.md",
        "size": 15,
        "content": base64.b64encode(b"# Hello OGE\n").decode(),
        "html_url": "https://github.com/hubu-mdzhang/oge-track1/blob/main/README.md",
    }

    with patch("achievements.github_service._gh_get", return_value=FakeResp(tree_payload)):
        tree = cm.get(f"/api/v1/achievements/repos/{repo_id}/tree")
        assert tree.status_code == 200
        # 目录排在文件前面
        assert [e["name"] for e in tree.json()["entries"]] == ["backend", "README.md"]

    with patch("achievements.github_service._gh_get", return_value=FakeResp(blob_payload)):
        blob = cm.get(f"/api/v1/achievements/repos/{repo_id}/blob", {"path": "README.md"})
        assert blob.status_code == 200
        assert blob.json()["content"] == "# Hello OGE\n"


@pytest.mark.django_db
@pytest.mark.usefixtures("local_files")
def test_academic_achievement_crud_and_attachment(admin_and_member):
    ca, cm = admin_and_member

    assert cm.post(
        "/api/v1/achievements/academic",
        {"category": "paper", "title": "无权新增", "year": 2026},
        content_type="application/json",
    ).status_code == 403

    created = ca.post(
        "/api/v1/achievements/academic",
        {
            "category": "software_copyright",
            "title": "基于 OGE 的土地沙化智能监测系统 V1.0",
            "authors": "张明达, 郭溢",
            "venue": "国家版权局",
            "year": 2026,
            "identifier": "2026SR0123456",
            "status": "published",
            "level": "软件著作权",
        },
        content_type="application/json",
    )
    assert created.status_code == 201
    ach_id = created.json()["id"]

    # 上传 PDF 证明
    pdf = io.BytesIO(b"%PDF-1.4\ncertificate\n%%EOF")
    pdf.name = "cert.pdf"
    up = ca.post(f"/api/v1/achievements/academic/{ach_id}/attachment", {"file": pdf})
    assert up.status_code == 201
    assert up.json()["has_attachment"] is True

    # 普通成员可检索并下载/预览证明文件
    listed = cm.get("/api/v1/achievements/academic", {"category": "software_copyright", "q": "沙化"})
    assert listed.status_code == 200
    assert listed.json()["counts"]["software_copyright"] == 1
    assert len(listed.json()["items"]) == 1

    dl = cm.get(f"/api/v1/achievements/academic/{ach_id}/attachment")
    assert dl.status_code == 200
    dl.close()
