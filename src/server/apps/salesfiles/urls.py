from django.urls import path

from . import views

app_name = "sales"
p = "branch/<slug:location_code>/sales-files/"
urlpatterns = [
    path("sales-analysis/", views.analysis_page, name="analysis"),
    path(p, views.files, name="files"),
    path(p + "check/", views.check, name="check"),
    path(p + "day/", views.day_upload, name="day_upload"),                 # T-093f: the box in «گزارش صندوق»
    path(p + "day/<int:pk>/", views.day_decide, name="day_decide"),
    path(p + "check/<int:pk>/drop/", views.drop, name="drop"),
    path(p + "<int:pk>/", views.detail, name="detail"),
    path(p + "<int:pk>/download/", views.download, name="download"),
    path(p + "<int:pk>/void/", views.void, name="void"),
]
