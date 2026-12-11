from django.urls import path

from . import views

app_name = "core"
urlpatterns = [
    path("", views.home, name="home"),
    path("manifest.webmanifest", views.manifest, name="manifest"),
    path("sw.js", views.service_worker, name="sw"),
    path("offline/", views.offline, name="offline"),
    path("branch/<slug:location_code>/suggest/<str:key>/", views.branch_suggest, name="suggest"),
    path("owner/suggest/<str:key>/", views.owner_suggest, name="owner_suggest"),
]
