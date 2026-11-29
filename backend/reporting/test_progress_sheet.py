"""管理员成员进度表接口测试。"""

from io import BytesIO

import pytest
from django.test import Client
from openpyxl import load_workbook

from accounts.models import AccountStatus, User, UserRole
from analysis.models import AnalysisRun
from organizations.models import Department
from reporting.models import ProgressEntry, WeeklyReport
from reporting.periods import current_period

pytestmark = pytest.mark.django_db


@pytest.fixture
def dept():
    return Department.objects.create(name="研发部", code="rd")


@pytest.fixture
def admin_user(dept):
    return User.objects.create_user(
        username="guoyi",
        password="Password123!",
        display_name="郭溢",
        role=UserRole.ADMIN,
        account_status=AccountStatus.ACTIVE,
        department=dept,
    )


@pytest.fixture
def member_user(dept):
    return User.objects.create_user(
        username="zhangsan",
        password="Password123!",
        display_name="张三",
        role=UserRole.MEMBER,
        account_status=AccountStatus.ACTIVE,
        department=dept,
    )


@pytest.fixture
def disabled_user(dept):
    return User.objects.create_user(
        username="old_member",
        password="Password123!",
        display_name="离职成员",
        role=UserRole.MEMBER,
        account_status=AccountStatus.DISABLED,
        is_active=False,
        department=dept,
    )


class TestMemberProgressSheet:
    def test_member_cannot_access_progress_endpoints(self, member_user):
        client = Client()
        client.force_login(member_user)
        assert client.get("/api/v1/admin/reports/progress").status_code == 403
        assert client.put("/api/v1/admin/reports/progress/cell", {}, content_type="application/json").status_code == 403
        assert client.post("/api/v1/admin/reports/progress/columns", {"date": "2026-11-28"}, content_type="application/json").status_code == 403
        assert client.get("/api/v1/admin/reports/progress/export").status_code == 403

    def test_sheet_syncs_active_members_iso_weeks_and_ai_summaries(self, admin_user, member_user, disabled_user):
        period = current_period()
        report = WeeklyReport.objects.create(owner=member_user, reporting_period=period, draft_content_json={"done": "完成实验"})
        revision = report.submit(member_user)
        AnalysisRun.objects.create(
            revision=revision,
            model_name="test-model",
            prompt_version="v2",
            schema_version="v1.0",
            input_text_hash="abc",
            output_json={"summary": "本周完成了核心实验验证与数据整理。"},
            status="completed",
        )

        client = Client()
        client.force_login(admin_user)
        resp = client.get("/api/v1/admin/reports/progress", {"weeks": 4})
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["periods"]) == 4
        assert body["periods"][-1]["is_current"] is True

        names = [m["display_name"] for m in body["members"]]
        assert "郭溢" in names and "张三" in names
        assert "离职成员" not in names

        ai_key = f"{member_user.pk}:{period.pk}"
        assert body["ai_summaries"][ai_key]["submitted"] is True
        assert body["ai_summaries"][ai_key]["summary"] == "本周完成了核心实验验证与数据整理。"

    def test_autosave_cell_and_optimistic_lock(self, admin_user, member_user, django_assert_num_queries):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        period = current_period()
        client = Client()
        client.force_login(admin_user)

        # 初次保存（验证行锁查询不含 LEFT OUTER JOIN，避免 PostgreSQL FOR UPDATE 报错）
        with CaptureQueriesContext(connection) as queries:
            first = client.put(
                "/api/v1/admin/reports/progress/cell",
                {
                    "member_id": admin_user.pk,
                    "period_id": str(period.pk),
                    "content": "完成验证码防御与成员进度表开发",
                    "expected_version": 0,
                },
                content_type="application/json",
            )
        assert first.status_code == 200
        assert not any("OUTER JOIN" in q["sql"].upper() and "member_progress_entries" in q["sql"] for q in queries)
        assert first.json()["version"] == 1
        assert ProgressEntry.objects.filter(member=admin_user, reporting_period=period).exists()

        # 正常更新
        second = client.put(
            "/api/v1/admin/reports/progress/cell",
            {
                "member_id": admin_user.pk,
                "period_id": str(period.pk),
                "content": "完成开发并通过前后端测试",
                "expected_version": 1,
            },
            content_type="application/json",
        )
        assert second.status_code == 200
        assert second.json()["version"] == 2

        # 过期版本号触发 409 冲突并返回最新单元格内容
        stale = client.put(
            "/api/v1/admin/reports/progress/cell",
            {
                "member_id": admin_user.pk,
                "period_id": str(period.pk),
                "content": "旧标签页覆盖",
                "expected_version": 1,
            },
            content_type="application/json",
        )
        assert stale.status_code == 409
        assert stale.json()["code"] == "PROGRESS_VERSION_CONFLICT"
        assert stale.json()["cell"]["version"] == 2
        assert stale.json()["cell"]["content"] == "完成开发并通过前后端测试"

    def test_add_column_and_export_excel(self, admin_user, member_user):
        client = Client()
        client.force_login(admin_user)

        added = client.post(
            "/api/v1/admin/reports/progress/columns",
            {"date": "2026-09-10"},
            content_type="application/json",
        )
        assert added.status_code == 201
        col = added.json()
        assert col["iso_year"] == 2026 and col["iso_week"] == 37

        client.put(
            "/api/v1/admin/reports/progress/cell",
            {
                "member_id": admin_user.pk,
                "period_id": col["id"],
                "content": "项目立项与方案评审",
                "expected_version": 0,
            },
            content_type="application/json",
        )

        export = client.get("/api/v1/admin/reports/progress/export", {"weeks": "all"})
        assert export.status_code == 200
        assert "spreadsheetml" in export["Content-Type"]
        wb = load_workbook(BytesIO(b"".join(export.streaming_content)))
        ws = wb.active
        values = [[cell.value for cell in row] for row in ws.iter_rows()]
        assert values[0][0] == "成员"
        assert any("郭溢" in row and "项目立项与方案评审" in row for row in values[1:])
