from django.urls import path

from . import message_views as views

app_name = "msgs"
urlpatterns = [
    path("", views.inbox, name="inbox"),
    path("sent/", views.sent, name="sent"),
    path("all/", views.everyone, name="all"),
    path("new/", views.new, name="new"),
    path("<int:pk>/", views.detail, name="detail"),
    path("file/<int:pk>/", views.file, name="file"),
]
