"""个人计划视图——仅计划所有者可访问。"""

from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import PrivatePlan
from common.exceptions import PermissionDeniedError


def _parse_plan_payload(data, *, partial: bool = False):
    if not isinstance(data, dict):
        return None, "请求体格式无效"
    cleaned = {}
    if "title" in data or not partial:
        raw_title = data.get("title")
        if not isinstance(raw_title, str) or not raw_title.strip():
            return None, "计划标题不能为空"
        cleaned["title"] = raw_title.strip()[:500]
    for text_field in ("description", "notes"):
        if text_field in data:
            val = data[text_field]
            cleaned[text_field] = "" if val is None else str(val)[:5000]
    if "status" in data:
        val = data["status"]
        if val not in PrivatePlan.PlanStatus.values:
            return None, "计划状态无效"
        cleaned["status"] = val
    if "due_date" in data:
        raw_date = data["due_date"]
        if raw_date in (None, ""):
            cleaned["due_date"] = None
        elif isinstance(raw_date, str):
            parsed = parse_date(raw_date.strip())
            if parsed is None:
                return None, "截止日期格式无效，应为 YYYY-MM-DD"
            cleaned["due_date"] = parsed
        else:
            return None, "截止日期格式无效"
    return cleaned, None


class PlanSerializer:
    """内联序列化器（避免文件碎片化）。"""
    @staticmethod
    def serialize(plan):
        return {
            "id": str(plan.id),
            "title": plan.title,
            "description": plan.description,
            "status": plan.status,
            "due_date": plan.due_date.isoformat() if plan.due_date else None,
            "notes": plan.notes,
            "created_at": plan.created_at.isoformat(),
            "updated_at": plan.updated_at.isoformat(),
        }


@api_view(["GET", "POST"])
def plan_list(request):
    """GET /api/v1/me/private-plans  or  POST 创建"""
    if request.method == "GET":
        plans = PrivatePlan.objects.filter(owner=request.user).order_by("-created_at")[:100]
        return Response([PlanSerializer.serialize(p) for p in plans])

    cleaned, error = _parse_plan_payload(request.data, partial=False)
    if error:
        return Response({"code": "INVALID_INPUT", "message": error}, status=status.HTTP_400_BAD_REQUEST)
    plan = PrivatePlan.objects.create(owner=request.user, **cleaned)
    return Response(PlanSerializer.serialize(plan), status=status.HTTP_201_CREATED)


@api_view(["GET", "PATCH", "DELETE"])
def plan_detail(request, plan_id):
    """GET/PATCH/DELETE /api/v1/me/private-plans/{id}"""
    plan = get_object_or_404(PrivatePlan, id=plan_id)

    if plan.owner != request.user:
        raise PermissionDeniedError()

    if request.method == "GET":
        return Response(PlanSerializer.serialize(plan))

    if request.method == "DELETE":
        plan.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    cleaned, error = _parse_plan_payload(request.data, partial=True)
    if error:
        return Response({"code": "INVALID_INPUT", "message": error}, status=status.HTTP_400_BAD_REQUEST)
    for field, value in cleaned.items():
        setattr(plan, field, value)
    plan.save()
    return Response(PlanSerializer.serialize(plan))
