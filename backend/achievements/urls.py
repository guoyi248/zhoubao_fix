"""团队成果路由。"""

from django.urls import path

from . import views

app_name = "achievements"

urlpatterns = [
    path("github-config", views.github_config_view, name="github-config"),
    path("github-config/test", views.github_config_test_view, name="github-config-test"),
    path("repos", views.repo_list_view, name="repo-list"),
    path("repos/sync", views.repo_sync_all_view, name="repo-sync-all"),
    path("repos/manual", views.repo_create_manual_view, name="repo-create-manual"),
    path("repos/<uuid:repo_id>", views.repo_detail_view, name="repo-detail"),
    path("repos/<uuid:repo_id>/sync", views.repo_sync_one_view, name="repo-sync-one"),
    path("repos/<uuid:repo_id>/tree", views.repo_tree_view, name="repo-tree"),
    path("repos/<uuid:repo_id>/blob", views.repo_blob_view, name="repo-blob"),
    path("academic", views.academic_list_view, name="academic-list"),
    path("academic/<uuid:achievement_id>", views.academic_detail_view, name="academic-detail"),
    path("academic/<uuid:achievement_id>/attachment", views.academic_attachment_view, name="academic-attachment"),
]
