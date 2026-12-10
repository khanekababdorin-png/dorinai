"""WSGI entry point (used by waitress on Windows or gunicorn on a Linux server)."""
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "dorin.settings")
application = get_wsgi_application()
