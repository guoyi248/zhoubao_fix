"""团队成果序列化器。"""

from rest_framework import serializers

from .models import AcademicAchievement, AchievementCategory, AchievementStatus, TeamRepository


class TeamRepositoryListSerializer(serializers.ModelSerializer):
    class Meta:
        model = TeamRepository
        fields = [
            "id",
            "full_name",
            "owner_login",
            "name",
            "description",
            "html_url",
            "homepage",
            "is_private",
            "is_pinned",
            "default_branch",
            "primary_language",
            "stars_count",
            "forks_count",
            "watchers_count",
            "commits_count",
            "topics_json",
            "languages_json",
            "latest_commit_json",
            "source",
            "pushed_at",
            "synced_at",
            "updated_at",
        ]


class TeamRepositoryDetailSerializer(TeamRepositoryListSerializer):
    class Meta(TeamRepositoryListSerializer.Meta):
        fields = TeamRepositoryListSerializer.Meta.fields + [
            "open_issues_count",
            "branches_json",
            "tags_json",
            "releases_json",
            "contributors_json",
            "root_tree_json",
            "readme_filename",
            "readme_content",
        ]


class ManualRepositorySerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150)
    owner_login = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    description = serializers.CharField(required=False, allow_blank=True, default="")
    html_url = serializers.URLField(max_length=500, required=False, allow_blank=True, default="")
    homepage = serializers.URLField(max_length=500, required=False, allow_blank=True, default="")
    is_private = serializers.BooleanField(required=False, default=False)
    is_pinned = serializers.BooleanField(required=False, default=False)
    default_branch = serializers.CharField(max_length=120, required=False, default="main")
    primary_language = serializers.CharField(max_length=64, required=False, allow_blank=True, default="")
    topics_json = serializers.ListField(child=serializers.CharField(max_length=40), required=False, default=list)
    readme_content = serializers.CharField(required=False, allow_blank=True, default="")


class GitHubConfigPatchSerializer(serializers.Serializer):
    org_login = serializers.CharField(max_length=120, required=False)
    org_title = serializers.CharField(max_length=160, required=False)
    api_base_url = serializers.URLField(max_length=300, required=False)
    proxy_url = serializers.CharField(max_length=300, required=False, allow_blank=True)
    token = serializers.CharField(max_length=500, required=False, allow_blank=True)
    clear_token = serializers.BooleanField(required=False, default=False)


class AcademicAchievementSerializer(serializers.ModelSerializer):
    category_label = serializers.CharField(source="get_category_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    has_attachment = serializers.SerializerMethodField()
    created_by_name = serializers.CharField(source="created_by.display_name", default="", read_only=True)

    class Meta:
        model = AcademicAchievement
        fields = [
            "id",
            "category",
            "category_label",
            "title",
            "authors",
            "venue",
            "year",
            "publish_date",
            "identifier",
            "status",
            "status_label",
            "level",
            "abstract",
            "external_url",
            "attachment_name",
            "attachment_size",
            "attachment_mime",
            "has_attachment",
            "created_by_name",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "attachment_name",
            "attachment_size",
            "attachment_mime",
            "has_attachment",
            "created_by_name",
            "created_at",
            "updated_at",
        ]

    def get_has_attachment(self, obj: AcademicAchievement) -> bool:
        return bool(obj.attachment_object_key)


class AcademicAchievementWriteSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=AchievementCategory.choices)
    title = serializers.CharField(max_length=300)
    authors = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
    venue = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    year = serializers.IntegerField(min_value=1990, max_value=2100)
    publish_date = serializers.DateField(required=False, allow_null=True, default=None)
    identifier = serializers.CharField(max_length=180, required=False, allow_blank=True, default="")
    status = serializers.ChoiceField(choices=AchievementStatus.choices, required=False, default=AchievementStatus.PUBLISHED)
    level = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    abstract = serializers.CharField(required=False, allow_blank=True, default="")
    external_url = serializers.URLField(max_length=500, required=False, allow_blank=True, default="")
