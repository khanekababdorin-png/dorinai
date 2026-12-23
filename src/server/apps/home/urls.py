from django.urls import path

from . import views as v

app_name = "home"
urlpatterns = [
    path("", v.dashboard, name="dashboard"),        # T-084: partner + branch managers (owner: owner:dashboard)
]
