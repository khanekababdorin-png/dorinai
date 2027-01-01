from django.urls import path

from . import views

app_name = "sales"
p = "branch/<slug:location_code>/sales-files/"
urlpatterns = [
    path("sales-analysis/", views.analysis_page, name="analysis"),
    path("sales-analysis/part/<slug:key>/", views.analysis_part, name="analysis_part"),       # T-110 part D
    path("sales-analysis/settings/", views.analysis_settings, name="analysis_settings"),      # T-110 part D: owner only
    path("sales-files/<int:pk>/date/", views.owner_date, name="owner_date"),          # T-105: owner only
    path("sales-files/<int:pk>/restore/", views.owner_restore, name="owner_restore"),  # T-105: owner only
    path("sales-gaps/", views.gaps_owner, name="gaps_owner"),                 # T-110 part B: owner only
    path(p + "gaps/", views.gaps, name="gaps"),
    path(p, views.files, name="files"),
    path(p + "check/", views.check, name="check"),
    path(p + "day/", views.day_upload, name="day_upload"),                 # T-093f: the box in «گزارش صندوق»
    path(p + "day/<int:pk>/", views.day_decide, name="day_decide"),
    path(p + "check/<int:pk>/drop/", views.drop, name="drop"),
    path(p + "<int:pk>/", views.detail, name="detail"),
    path(p + "<int:pk>/download/", views.download, name="download"),
    path(p + "<int:pk>/void/", views.void, name="void"),
]
