"""组会序列化器。"""

from rest_framework import serializers
from accounts.models import User
from .models import (
    Meeting,
    MeetingReportSnapshot,
    MeetingReportState,
    ActionItem,
    MeetingStatus,
)


class ActionItemSerializer(serializers.ModelSerializer):
    owner_name = serializers.CharField(source="owner.display_name", read_only=True)
    created_by_name = serializers.CharField(source="created_by.display_name", read_only=True)

    class Meta:
        model = ActionItem
        fields = [
            "id",
            "title",
            "source_report_id",
            "owner_id",
            "owner_name",
            "due_date",
            "status",
            "created_by_name",
            "resolved_at",
            "resolution_note",
            "created_at",
        ]
        read_only_fields = ["id", "created_by_name", "resolved_at", "created_at"]


class CreateActionItemSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=500)
    owner_id = serializers.PrimaryKeyRelatedField(source="owner", queryset=User.objects.active(),
                                                  required=False, allow_null=True)
    due_date = serializers.DateField(required=False, allow_null=True)
    source_report_id = serializers.UUIDField(required=False, allow_null=True)


class UpdateActionItemSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=500, required=False)
    owner_id = serializers.PrimaryKeyRelatedField(source="owner", queryset=User.objects.active(),
                                                  required=False, allow_null=True)
    due_date = serializers.DateField(required=False, allow_null=True)
    status = serializers.ChoiceField(
        choices=["open", "in_progress", "done", "cancelled"],
        required=False,
    )
    resolution_note = serializers.CharField(required=False, allow_blank=True)


class ReportSnapshotSerializer(serializers.ModelSerializer):
    member_name = serializers.CharField(source="member.display_name")
    member_department = serializers.CharField(source="member.department.name", default="")
    report_id = serializers.UUIDField(source="report_revision.report_id", read_only=True)
    revision_no = serializers.IntegerField(source="report_revision.revision_no", read_only=True)
    confirmed_pdf_attachment_id = serializers.UUIDField(source="report_revision.confirmed_pdf_attachment_id", read_only=True, allow_null=True)
    structured_content = serializers.JSONField(source="report_revision.structured_content_json", read_only=True)

    class Meta:
        model = MeetingReportSnapshot
        fields = [
            "id",
            "member_id",
            "member_name",
            "member_department",
            "report_revision_id",
            "revision_no",
            "report_id",
            "confirmed_pdf_attachment_id",
            "structured_content",
            "display_order",
        ]


class MeetingDetailSerializer(serializers.ModelSerializer):
    period_label = serializers.CharField(source="reporting_period", read_only=True)
    created_by_name = serializers.CharField(source="created_by.display_name", read_only=True)
    snapshots = serializers.SerializerMethodField()
    report_states = serializers.SerializerMethodField()
    action_items = ActionItemSerializer(many=True, read_only=True)

    class Meta:
        model = Meeting
        fields = [
            "id",
            "reporting_period_id",
            "status",
            "created_by_name",
            "period_label",
            "member_order_json",
            "started_at",
            "ended_at",
            "notes",
            "snapshots",
            "report_states",
            "action_items",
            "created_at",
        ]

    def get_snapshots(self, obj):
        return ReportSnapshotSerializer(
            obj.report_snapshots.order_by("display_order").select_related(
                "member", "member__department", "report_revision"
            ),
            many=True,
        ).data

    def get_report_states(self, obj):
        states = MeetingReportState.objects.filter(meeting=obj).select_related("report")
        return {
            str(s.report_id): {
                "discussed": s.discussed,
                "discussed_at": s.discussed_at.isoformat() if s.discussed_at else None,
                "note": s.note,
            }
            for s in states
        }


class MeetingListSerializer(serializers.ModelSerializer):
    """组会列表（轻量）。"""

    created_by_name = serializers.CharField(source="created_by.display_name", read_only=True)
    snapshot_count = serializers.SerializerMethodField()

    class Meta:
        model = Meeting
        fields = [
            "id",
            "reporting_period_id",
            "status",
            "created_by_name",
            "started_at",
            "ended_at",
            "snapshot_count",
            "created_at",
        ]

    def get_snapshot_count(self, obj):
        annotated = getattr(obj, "snapshot_count_annotated", None)
        return annotated if annotated is not None else obj.report_snapshots.count()


class MarkDiscussedSerializer(serializers.Serializer):
    discussed = serializers.BooleanField(default=True)
    note = serializers.CharField(required=False, allow_blank=True)


class RefreshSnapshotSerializer(serializers.Serializer):
    """刷新为最新修订（需审计）。"""
    pass
