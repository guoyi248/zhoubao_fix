"""团队成果数据模型：GitHub 团队代码仓库缓存 + 论文/软著/专利成果库。"""

from django.conf import settings
from django.db import models

from common.models import BaseModel


class RepoSource(models.TextChoices):
    GITHUB = "github", "GitHub 同步"
    MANUAL = "manual", "手动登记"


class TeamRepository(BaseModel):
    """团队代码仓库（支持 GitHub API 同步缓存 + 手动登记与离线浏览）。"""

    full_name = models.CharField("仓库全名", max_length=255, unique=True)
    owner_login = models.CharField("所属组织/用户", max_length=120, db_index=True)
    name = models.CharField("仓库名称", max_length=150)
    description = models.TextField("仓库简介", blank=True, default="")
    html_url = models.URLField("GitHub 地址", max_length=500, blank=True, default="")
    homepage = models.URLField("演示/主页地址", max_length=500, blank=True, default="")
    is_private = models.BooleanField("私有仓库", default=False)
    is_pinned = models.BooleanField("置顶推荐", default=False)
    default_branch = models.CharField("默认分支", max_length=120, default="main")
    primary_language = models.CharField("主要语言", max_length=64, blank=True, default="")

    stars_count = models.PositiveIntegerField("Star 数", default=0)
    forks_count = models.PositiveIntegerField("Fork 数", default=0)
    watchers_count = models.PositiveIntegerField("Watch 数", default=0)
    open_issues_count = models.PositiveIntegerField("Open Issues", default=0)
    commits_count = models.PositiveIntegerField("提交数", default=0)

    topics_json = models.JSONField("主题标签", default=list, blank=True)
    languages_json = models.JSONField("语言字节占比", default=dict, blank=True)
    branches_json = models.JSONField("分支列表", default=list, blank=True)
    tags_json = models.JSONField("标签列表", default=list, blank=True)
    releases_json = models.JSONField("发布列表", default=list, blank=True)
    contributors_json = models.JSONField("贡献者列表", default=list, blank=True)
    latest_commit_json = models.JSONField("最新提交", default=dict, blank=True)
    root_tree_json = models.JSONField("根目录文件树缓存", default=list, blank=True)

    readme_filename = models.CharField("README 文件名", max_length=120, blank=True, default="README.md")
    readme_content = models.TextField("README 正文缓存", blank=True, default="")

    source = models.CharField("来源", max_length=20, choices=RepoSource.choices, default=RepoSource.GITHUB)
    pushed_at = models.DateTimeField("最近推送时间", null=True, blank=True)
    synced_at = models.DateTimeField("最近同步时间", null=True, blank=True)

    class Meta:
        db_table = "team_repositories"
        verbose_name = "团队代码仓库"
        verbose_name_plural = "团队代码仓库"
        ordering = ["-is_pinned", "-pushed_at", "name"]
        indexes = [
            models.Index(fields=["owner_login", "-pushed_at"]),
            models.Index(fields=["primary_language"]),
        ]

    def __str__(self):
        return self.full_name


class AchievementCategory(models.TextChoices):
    PAPER = "paper", "学术论文"
    SOFTWARE_COPYRIGHT = "software_copyright", "软件著作权"
    PATENT = "patent", "发明专利"
    AWARD = "award", "竞赛与获奖"
    PROJECT = "project", "科研项目"


class AchievementStatus(models.TextChoices):
    PUBLISHED = "published", "已发表/已授权"
    ACCEPTED = "accepted", "已录用/已受理"
    UNDER_REVIEW = "under_review", "审稿/实审中"
    AWARDED = "awarded", "已获奖"
    COMPLETED = "completed", "已结题/已登记"


class AcademicAchievement(BaseModel):
    """团队论文、软著、专利、获奖及科研项目成果记录。"""

    category = models.CharField(
        "成果类型",
        max_length=32,
        choices=AchievementCategory.choices,
        default=AchievementCategory.PAPER,
        db_index=True,
    )
    title = models.CharField("成果标题", max_length=300)
    authors = models.CharField("作者/完成人", max_length=500, blank=True, default="")
    venue = models.CharField("发表刊物/授权机构", max_length=255, blank=True, default="")
    year = models.PositiveSmallIntegerField("年份", db_index=True)
    publish_date = models.DateField("发表/登记日期", null=True, blank=True)
    identifier = models.CharField("DOI / 专利号 / 软著登记号", max_length=180, blank=True, default="")
    status = models.CharField(
        "状态",
        max_length=24,
        choices=AchievementStatus.choices,
        default=AchievementStatus.PUBLISHED,
    )
    level = models.CharField("级别/分区", max_length=80, blank=True, default="")
    abstract = models.TextField("成果简介", blank=True, default="")
    external_url = models.URLField("外部链接", max_length=500, blank=True, default="")

    attachment_name = models.CharField("证明文件名", max_length=255, blank=True, default="")
    attachment_object_key = models.CharField("证明文件对象键", max_length=500, blank=True, default="")
    attachment_size = models.PositiveBigIntegerField("证明文件大小", default=0)
    attachment_mime = models.CharField("证明文件 MIME", max_length=120, blank=True, default="")

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_achievements",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_achievements",
    )

    class Meta:
        db_table = "academic_achievements"
        verbose_name = "团队学术成果"
        verbose_name_plural = "团队学术成果"
        ordering = ["-year", "-publish_date", "-created_at"]
        indexes = [
            models.Index(fields=["category", "-year"]),
        ]

    def __str__(self):
        return f"[{self.get_category_display()}] {self.title}"
