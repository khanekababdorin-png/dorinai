from django.urls import path

from . import views

app_name = "accounts"
urlpatterns = [
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("users/", views.user_list, name="user_list"),
    path("users/new/", views.user_create, name="user_create"),
    path("users/exit-names/", views.exit_names, name="user_exit_names"),          # T-093c (owner)
    path("users/<int:pk>/edit/", views.user_edit, name="user_edit"),
    path("users/<int:pk>/password/", views.user_password, name="user_password"),
    path("users/<int:pk>/toggle-active/", views.user_toggle_active, name="user_toggle_active"),
    # Every role changes its own password here (current password required). "my-password/" kept as an alias.
    path("password/", views.password_change, name="password_change"),
    path("my-password/", views.password_change, name="my_password"),
]
