"""WSGI entry for hosts that invoke a Python function for API routes."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")

from django.core.management import call_command
from django.core.wsgi import get_wsgi_application

application = get_wsgi_application()
app = application


def _ensure_preview_user(username, password, display_name, role):
    from accounts.models import AccountStatus, User
    from organizations.models import Department

    department, _ = Department.objects.get_or_create(name="技术部", defaults={"code": "tech"})
    user = User.objects.filter(username=username).first()
    if user is None:
        User.objects.create_user(
            username=username,
            password=password,
            display_name=display_name,
            role=role,
            account_status=AccountStatus.ACTIVE,
            department=department,
        )
        return
    changed = False
    if user.account_status != AccountStatus.ACTIVE:
        user.account_status = AccountStatus.ACTIVE
        changed = True
    if user.role != role:
        user.role = role
        changed = True
    if not user.has_usable_password():
        user.set_password(password)
        changed = True
    if changed:
        user.save()


try:
    call_command("migrate", interactive=False, verbosity=0)
    from accounts.models import UserRole

    _ensure_preview_user(
        "admin",
        os.environ.get("WEEKLY_BOOTSTRAP_ADMIN_PASSWORD") or "admin123456",
        "系统管理员",
        UserRole.ADMIN,
    )
    _ensure_preview_user(
        "member",
        os.environ.get("WEEKLY_BOOTSTRAP_MEMBER_PASSWORD") or "member123456",
        "普通成员",
        UserRole.MEMBER,
    )
except Exception:
    # The page and health routes must still answer if migrate cannot run yet.
    pass


def handler(environ, start_response):
    return application(environ, start_response)
