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

# Preview accounts are created only when missing. Existing accounts keep their
# password, role and status so a restart cannot undo an administrator change.
_PREVIEW_USERS = (
    {
        "username": "admin",
        "display_name": "系统管理员",
        "role": "admin",
        "password": "argon2$argon2id$v=19$m=102400,t=2,p=8$cHdoYzJkQlhGbXVOZnl0ZURLV3AyWA$6GLPFWRy2gizmAebxsFzIK3uv/GZe/5Pe2jah/51K3Q",
    },
    {
        "username": "member",
        "display_name": "普通成员",
        "role": "member",
        "password": "argon2$argon2id$v=19$m=102400,t=2,p=8$RE5yVnNSMGpSU2JZQkRXNXVPdzM2RA$iuyTdX98kllDmEygKh/NjLzTw0/eNpDOuP4EpgIm5wc",
    },
)


def _ensure_preview_user(username, password_hash, display_name, role):
    from accounts.models import AccountStatus, User
    from organizations.models import Department

    if User.objects.filter(username=username).exists():
        return
    department, _ = Department.objects.get_or_create(name="技术部", defaults={"code": "tech"})
    user = User(
        username=username,
        display_name=display_name,
        role=role,
        account_status=AccountStatus.ACTIVE,
        department=department,
    )
    user.password = password_hash
    user.save()


try:
    call_command("migrate", interactive=False, verbosity=0)
    for preview_user in _PREVIEW_USERS:
        _ensure_preview_user(
            preview_user["username"],
            preview_user["password"],
            preview_user["display_name"],
            preview_user["role"],
        )
except Exception:
    # The page and health routes must still answer if migrate cannot run yet.
    pass


def handler(environ, start_response):
    return application(environ, start_response)
