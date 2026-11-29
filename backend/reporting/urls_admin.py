"""管理员周报 URL 路由。"""

from django.urls import path
from . import progress, views

app_name = "reporting_admin"

urlpatterns = [
    path("reminders/<int:user_id>", views.set_reminder_preference, name="reminder-preference"),
    path("overview", views.admin_week_overview, name="week-overview"),
    path("progress", progress.progress_sheet, name="progress-sheet"),
    path("progress/cell", progress.save_progress_cell, name="progress-cell"),
    path("progress/columns", progress.add_progress_column, name="progress-columns"),
    path("progress/export", progress.export_progress_excel, name="progress-export"),
    path("", views.admin_list_reports, name="list-reports"),
    path("<uuid:report_id>", views.admin_get_report, name="get-report"),
    path("<uuid:report_id>/revisions/<uuid:revision_id>", views.admin_get_revision, name="get-revision"),
    path("<uuid:report_id>/notes", views.admin_add_note, name="add-note"),
]
