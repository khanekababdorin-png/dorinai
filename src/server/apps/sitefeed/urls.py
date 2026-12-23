from django.urls import path

from . import views as v

app_name = "sitefeed"
urlpatterns = [
    path("", v.page, name="page"),
    path("panel/", v.panel, name="panel"),
    path("comments/", v.comments, name="comments"),
]
