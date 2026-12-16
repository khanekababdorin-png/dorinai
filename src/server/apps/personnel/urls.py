from django.urls import path

from . import views

app_name = "personnel"
p = "<slug:location_code>/personnel/"
urlpatterns = [
    path(p, views.employee_list, name="list"),
    path(p + "new/", views.employee_new, name="new"),
    path(p + "<int:pk>/", views.employee_detail, name="detail"),
    path(p + "<int:pk>/edit/", views.employee_edit, name="edit"),
    path(p + "<int:pk>/deactivate/", views.employee_deactivate, name="deactivate"),
    path(p + "<int:pk>/resign/", views.employee_resign, name="resign"),
    path(p + "<int:pk>/reactivate/", views.employee_reactivate, name="reactivate"),
    path(p + "<int:pk>/pay/", views.employee_pay, name="pay"),          # T-039 (D-049)
    path(p + "<int:pk>/attendance/<int:jy>/<int:jm>/", views.attendance_edit, name="attendance"),
]
