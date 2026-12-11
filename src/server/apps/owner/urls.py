from django.urls import path

from apps.central.views import owner_overview
from apps.files.views import owner_files
from . import views

app_name = "owner"
urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("audit/", views.audit_log, name="audit_log"),
    path("central/", owner_overview, name="central"),
    path("files/", owner_files, name="files"),
]
