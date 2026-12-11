from django.urls import path

from . import views

app_name = "website"
urlpatterns = [
    path("", views.home, name="home"),
    path("menu/", views.menu, name="menu"),
    path("packs/", views.packs, name="packs"),
    path("info/", views.info, name="info"),
    path("texts/", views.texts, name="texts"),
    path("images/", views.images, name="images"),
    path("publish/", views.publish, name="publish"),
    path("discard/", views.discard, name="discard"),
    path("history/", views.history, name="history"),
    path("preview/", views.preview, name="preview"),
    path("preview/<path:path>", views.preview, name="preview_path"),
    path("releases/<int:number>/preview/", views.release_preview, name="release_preview"),
    path("releases/<int:number>/preview/<path:path>", views.release_preview, name="release_preview_path"),
    path("releases/<int:number>/download/", views.release_download, name="release_download"),
]
