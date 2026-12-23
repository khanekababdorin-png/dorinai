from django.urls import path

from . import views as v

app_name = "loans"
urlpatterns = [
    path("", v.home, name="home"),
    path("<slug:code>/", v.place, name="place"),
    path("<slug:code>/new/", v.new, name="new"),
    path("<slug:code>/<int:pk>/", v.detail, name="detail"),
    path("<slug:code>/<int:pk>/return/", v.return_new, name="return_new"),
    path("<slug:code>/changes/<int:pk>/approve/", v.change_approve, name="change_approve"),
    path("<slug:code>/changes/<int:pk>/reject/", v.change_reject, name="change_reject"),
    path("<slug:code>/<str:kind>/<int:pk>/edit/", v.edit, name="edit"),
    path("<slug:code>/<str:kind>/<int:pk>/cancel/", v.cancel, name="cancel"),
    path("<slug:code>/<str:kind>/<int:pk>/approve/", v.approve, name="approve"),
    path("<slug:code>/<str:kind>/<int:pk>/reject/", v.reject, name="reject"),
]
