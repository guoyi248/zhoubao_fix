"""
管理员成员进度表接口：
- GET  /api/v1/admin/reports/progress         —— 获取成员 × 周次日期矩阵、已保存进度与 AI 周报总结
- PUT  /api/v1/admin/reports/progress/cell    —— 单个单元格自动保存（乐观锁防覆盖）
- POST /api/v1/admin/reports/progress/columns —— 手动新增指定日期对应的 ISO 周列
- GET  /api/v1/admin/reports/progress/export  —— 导出当前周期范围为 Excel (.xlsx)
"""

from __future__ import annotations

import io
from datetime import date, timedelta
from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.models import OuterRef, Subquery
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response

from accounts.models import User
from analysis.models import AnalysisRun
from common.exceptions import PermissionDeniedError
from .models import ProgressEntry, ReportingPeriod, WeeklyReport
from .periods import current_period
from .serializers import ReportingPeriodSerializer


def _require_admin(user):
    if not user.is_authenticated or not user.is_active or not user.is_admin:
        raise PermissionDeniedError()


class SaveProgressCellSerializer(serializers.Serializer):
    member_id = serializers.IntegerField(min_value=1)
    period_id = serializers.UUIDField()
    content = serializers.CharField(max_length=5000, allow_blank=True, trim_whitespace=False)
    expected_version = serializers.IntegerField(min_value=0, required=False, allow_null=True, default=None)


class AddProgressColumnSerializer(serializers.Serializer):
    date = serializers.DateField()


def _parse_sheet_periods(request) -> tuple[list[ReportingPeriod], ReportingPeriod, date, int | str]:
    """解析周期范围参数，确保返回按时间正序排列的 ISO 周列。"""
    today = timezone.localdate()
    current = current_period(today)
    raw_weeks = (request.query_params.get("weeks") or "8").strip().lower()
    raw_anchor = (request.query_params.get("anchor") or "").strip()

    if raw_anchor:
        try:
            anchor = date.fromisoformat(raw_anchor)
        except ValueError:
            raise serializers.ValidationError({"anchor": ["日期格式应为 YYYY-MM-DD"]})
    else:
        anchor = today

    if raw_weeks == "all":
        periods = list(ReportingPeriod.objects.all().order_by("iso_year", "iso_week"))
        return periods, current, anchor, "all"

    try:
        weeks = int(raw_weeks)
    except ValueError:
        raise serializers.ValidationError({"weeks": ["周期数无效"]})
    weeks = max(1, min(weeks, 52))

    # 确保从 anchor 向前推 weeks 周的每个 ISO 周期都存在，便于直接按周填写
    anchor_period = current_period(anchor)
    period_map: dict[UUID, ReportingPeriod] = {}
    for offset in range(weeks - 1, -1, -1):
        target_date = anchor_period.start_date - timedelta(days=7 * offset)
        p = current_period(target_date)
        period_map[p.pk] = p

    # 若指定了额外展示的周期（例如刚手动添加的周列），一并纳入
    extra_id = (request.query_params.get("include_period") or "").strip()
    if extra_id:
        try:
            extra_period = ReportingPeriod.objects.filter(pk=UUID(extra_id)).first()
            if extra_period:
                period_map[extra_period.pk] = extra_period
        except ValueError:
            pass

    periods = sorted(period_map.values(), key=lambda p: (p.iso_year, p.iso_week))
    return periods, current, anchor, weeks


def _cell_payload(entry: ProgressEntry) -> dict:
    return {
        "member_id": entry.member_id,
        "period_id": str(entry.reporting_period_id),
        "content": entry.content,
        "version": entry.version,
        "updated_at": entry.updated_at.isoformat() if entry.updated_at else None,
        "updated_by_name": entry.updated_by.display_name if entry.updated_by else "",
    }


def _build_sheet_data(periods: list[ReportingPeriod], current: ReportingPeriod) -> dict:
    members = list(
        User.objects.active()
        .select_related("department")
        .order_by("display_name", "pk")
    )
    period_ids = [p.pk for p in periods]
    member_ids = [m.pk for m in members]

    entries_qs = (
        ProgressEntry.objects.filter(reporting_period_id__in=period_ids, member_id__in=member_ids)
        .select_related("updated_by")
    )
    entries = {
        f"{entry.member_id}:{entry.reporting_period_id}": _cell_payload(entry)
        for entry in entries_qs
    }

    # 批量关联同周期已提交周报及其最新的已完成 AI 总结，用于单元格一键引用
    reports = list(
        WeeklyReport.objects.filter(
            reporting_period_id__in=period_ids,
            owner_id__in=member_ids,
            current_revision__isnull=False,
        ).values("id", "owner_id", "reporting_period_id", "current_revision_id")
    )
    revision_ids = [r["current_revision_id"] for r in reports if r["current_revision_id"]]
    ai_by_revision: dict[UUID, str] = {}
    if revision_ids:
        latest_completed = AnalysisRun.objects.filter(
            revision_id=OuterRef("revision_id"),
            status="completed",
        ).order_by("-created_at")
        runs = AnalysisRun.objects.filter(
            revision_id__in=revision_ids,
            pk=Subquery(latest_completed.values("pk")[:1]),
        ).values_list("revision_id", "output_json__summary")
        ai_by_revision = {rev_id: (summary or "").strip() for rev_id, summary in runs}

    ai_summaries = {}
    for rep in reports:
        key = f"{rep['owner_id']}:{rep['reporting_period_id']}"
        ai_summaries[key] = {
            "report_id": str(rep["id"]),
            "submitted": True,
            "summary": ai_by_revision.get(rep["current_revision_id"], ""),
        }

    period_rows = [
        {**ReportingPeriodSerializer(p).data, "is_current": p.pk == current.pk}
        for p in periods
    ]
    member_rows = [
        {
            "id": m.pk,
            "username": m.username,
            "display_name": m.display_name,
            "department_name": m.department.name if m.department else "",
            "role": m.role,
        }
        for m in members
    ]
    return {
        "current_period_id": str(current.pk),
        "periods": period_rows,
        "members": member_rows,
        "entries": entries,
        "ai_summaries": ai_summaries,
    }


@api_view(["GET"])
def progress_sheet(request):
    """GET /api/v1/admin/reports/progress"""
    _require_admin(request.user)
    periods, current, anchor, weeks = _parse_sheet_periods(request)
    data = _build_sheet_data(periods, current)
    data["anchor_date"] = anchor.isoformat()
    data["weeks"] = weeks
    return Response(data)


@api_view(["PUT"])
def save_progress_cell(request):
    """PUT /api/v1/admin/reports/progress/cell —— 自动保存单个成员单周进度。"""
    _require_admin(request.user)
    serializer = SaveProgressCellSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data

    member = get_object_or_404(User.objects.active(), pk=data["member_id"])
    period = get_object_or_404(ReportingPeriod, pk=data["period_id"])
    content = data["content"]
    expected_version = data["expected_version"]

    for _ in range(2):
        try:
            with transaction.atomic():
                # 不可与可空外键 updated_by 的 select_related 混用：PostgreSQL 禁止对 LEFT OUTER JOIN 使用 FOR UPDATE
                entry = (
                    ProgressEntry.objects.select_for_update()
                    .filter(member=member, reporting_period=period)
                    .first()
                )
                if entry is None:
                    if expected_version not in (None, 0):
                        return Response(
                            {
                                "code": "PROGRESS_VERSION_CONFLICT",
                                "message": "该单元格状态已变化，已同步最新内容",
                                "cell": {
                                    "member_id": member.pk,
                                    "period_id": str(period.pk),
                                    "content": "",
                                    "version": 0,
                                    "updated_at": None,
                                    "updated_by_name": "",
                                },
                            },
                            status=409,
                        )
                    if not content:
                        return Response(
                            {
                                "member_id": member.pk,
                                "period_id": str(period.pk),
                                "content": "",
                                "version": 0,
                                "updated_at": None,
                                "updated_by_name": "",
                            }
                        )
                    entry = ProgressEntry.objects.create(
                        member=member,
                        reporting_period=period,
                        content=content,
                        version=1,
                        updated_by=request.user,
                    )
                    return Response(_cell_payload(entry))

                if expected_version is not None and entry.version != expected_version:
                    return Response(
                        {
                            "code": "PROGRESS_VERSION_CONFLICT",
                            "message": "该单元格已被其他管理员更新，已加载最新内容",
                            "cell": _cell_payload(entry),
                        },
                        status=409,
                    )

                if entry.content == content:
                    return Response(_cell_payload(entry))

                entry.content = content
                entry.version += 1
                entry.updated_by = request.user
                entry.save(update_fields=["content", "version", "updated_by", "updated_at"])
                return Response(_cell_payload(entry))
        except IntegrityError:
            continue

    return Response({"code": "PROGRESS_CONFLICT", "message": "并发保存冲突，请重试"}, status=409)


@api_view(["POST"])
def add_progress_column(request):
    """POST /api/v1/admin/reports/progress/columns —— 按日期手动添加对应 ISO 周列。"""
    _require_admin(request.user)
    serializer = AddProgressColumnSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    chosen_date = serializer.validated_data["date"]
    period = current_period(chosen_date)
    current = current_period()
    return Response({**ReportingPeriodSerializer(period).data, "is_current": period.pk == current.pk}, status=201)


@api_view(["GET"])
def export_progress_excel(request):
    """GET /api/v1/admin/reports/progress/export —— 导出成员进度表为 .xlsx。"""
    _require_admin(request.user)
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    periods, current, _anchor, _weeks = _parse_sheet_periods(request)
    sheet_data = _build_sheet_data(periods, current)

    wb = Workbook()
    ws = wb.active
    ws.title = "成员进度表"

    header_fill = PatternFill("solid", fgColor="E4F1E8")
    current_fill = PatternFill("solid", fgColor="D1E8D8")
    header_font = Font(bold=True, color="192F27")
    member_font = Font(bold=True, color="192F27")
    wrap_align = Alignment(vertical="top", wrap_text=True)
    header_align = Alignment(horizontal="center", vertical="center", wrap_text=True)

    headers = ["成员", "部门"]
    for p in sheet_data["periods"]:
        start_short = p["start_date"][5:].replace("-", ".")
        end_short = p["end_date"][5:].replace("-", ".")
        tag = "（本周）" if p["is_current"] else ""
        headers.append(f"{p['iso_year']} 第{p['iso_week']}周{tag}\n{start_short}–{end_short}")

    ws.append(headers)
    ws.row_dimensions[1].height = 34
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.font = header_font
        cell.alignment = header_align
        is_cur = col_idx >= 3 and sheet_data["periods"][col_idx - 3]["is_current"]
        cell.fill = current_fill if is_cur else header_fill

    entries = sheet_data["entries"]
    for row_idx, member in enumerate(sheet_data["members"], start=2):
        row_values = [member["display_name"], member["department_name"]]
        for p in sheet_data["periods"]:
            cell_data = entries.get(f"{member['id']}:{p['id']}")
            row_values.append(cell_data["content"] if cell_data else "")
        ws.append(row_values)
        ws.cell(row=row_idx, column=1).font = member_font
        for col_idx in range(1, len(row_values) + 1):
            ws.cell(row=row_idx, column=col_idx).alignment = wrap_align

    ws.column_dimensions["A"].width = 16
    ws.column_dimensions["B"].width = 14
    for col_idx in range(3, len(headers) + 1):
        ws.column_dimensions[get_column_letter(col_idx)].width = 30
    ws.freeze_panes = "C2"

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    filename = f"成员进度表_{timezone.localdate().isoformat()}.xlsx"
    return FileResponse(
        buf,
        as_attachment=True,
        filename=filename,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
