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

try:
    call_command("migrate", interactive=False, verbosity=0)
except Exception:
    # The page and health routes must still answer if migrate cannot run yet.
    pass


def handler(environ, start_response):
    return application(environ, start_response)
