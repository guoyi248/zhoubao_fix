"""测试组内周报对普通成员开放只读共享，以及草稿隐私与上传失败原因。"""

import io
import pytest
from django.test import Client

from accounts.models import AccountStatus, User, UserRole


@pytest.mark.django_db
@pytest.mark.usefixtures("local_files")
def test_member_can_read_published_team_reports_but_not_drafts():
    author = User.objects.create_user(
        username="author1",
        display_name="作者甲",
        role=UserRole.MEMBER,
        account_status=AccountStatus.ACTIVE,
    )
    reader = User.objects.create_user(
        username="reader1",
        display_name="成员乙",
        role=UserRole.MEMBER,
        account_status=AccountStatus.ACTIVE,
    )

    c_author = Client()
    c_author.force_login(author)
    c_reader = Client()
    c_reader.force_login(reader)

    # 1. 作者创建草稿并上传附件（未提交）
    report = c_author.get("/api/v1/me/reports/current").json()
    report_id = report["id"]

    # 0 字节文件应返回明确失败原因
    empty_file = io.BytesIO(b"")
    empty_file.name = "empty.txt"
    empty_resp = c_author.post(f"/api/v1/me/reports/{report_id}/attachments", {"file": empty_file})
    assert empty_resp.status_code == 400
    assert "为空" in empty_resp.json()["message"]

    draft_file = io.BytesIO(b"weekly content line 1")
    draft_file.name = "week.txt"
    uploaded = c_author.post(f"/api/v1/me/reports/{report_id}/attachments", {"file": draft_file})
    assert uploaded.status_code == 201
    att_id = uploaded.json()["id"]

    # 草稿阶段：其他普通成员无法看详情或下载草稿附件
    assert c_reader.get(f"/api/v1/me/reports/team/{report_id}").status_code == 403
    assert c_reader.get(f"/api/v1/attachments/{att_id}/download").status_code == 403

    # 2. 作者提交周报
    sub = c_author.post(f"/api/v1/me/reports/{report_id}/submit", {}, content_type="application/json")
    assert sub.status_code == 201
    rev_id = sub.json()["revision_id"]

    # 3. 提交后：普通成员可以在组内总览看到，并只读查看详情、修订版及下载附件
    overview = c_reader.get("/api/v1/me/reports/team/overview")
    assert overview.status_code == 200
    assert any(r["id"] == report_id for r in overview.json()["submitted"])

    detail = c_reader.get(f"/api/v1/me/reports/team/{report_id}")
    assert detail.status_code == 200
    assert detail.json()["owner_name"] == "作者甲"

    rev = c_reader.get(f"/api/v1/me/reports/team/{report_id}/revisions/{rev_id}")
    assert rev.status_code == 200

    dl = c_reader.get(f"/api/v1/attachments/{att_id}/download")
    assert dl.status_code == 200
    dl.close()

    # 4. 管理员专属写接口仍保持 403
    assert c_reader.get("/api/v1/admin/reports/overview").status_code == 403
    assert c_reader.post(
        f"/api/v1/admin/reports/{report_id}/notes",
        {"content": "越权批注"},
        content_type="application/json",
    ).status_code == 403
