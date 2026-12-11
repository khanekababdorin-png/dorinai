from django.urls import path

from . import views

app_name = "files"
p = "<slug:location_code>/files/"
urlpatterns = [
    path(p, views.branch_files, name="branch_list"),
    path(p + "<int:pk>/", views.download, name="download"),
    path(p + "<int:pk>/void/", views.void, name="void"),
]
