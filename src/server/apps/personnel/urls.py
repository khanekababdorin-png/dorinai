from django.urls import path

from . import views

app_name = "personnel"
p = "<slug:location_code>/personnel/"
urlpatterns = [
    path(p, views.employee_list, name="list"),
    path(p + "new/", views.employee_new, name="new"),
    path(p + "quick/", views.employee_quick, name="quick"),              # T-107b part 9: the same right as «new»
    path(p + "<int:pk>/", views.employee_detail, name="detail"),
    path(p + "<int:pk>/edit/", views.employee_edit, name="edit"),
    path(p + "<int:pk>/deactivate/", views.employee_deactivate, name="deactivate"),
    path(p + "<int:pk>/resign/", views.employee_resign, name="resign"),
    path(p + "<int:pk>/reactivate/", views.employee_reactivate, name="reactivate"),
    path(p + "<int:pk>/documents/<int:doc>/", views.document_file, name="document"),               # T-067 (D-087)
    path(p + "<int:pk>/documents/<int:doc>/void/", views.document_void, name="document_void"),
    path(p + "<int:pk>/pay/", views.employee_pay, name="pay"),          # T-039 (D-049)
    path(p + "<int:pk>/days/<int:jy>/<int:jm>/", views.attendance_days, name="days"),               # T-051 (D-061)
    path(p + "<int:pk>/days/<int:jy>/<int:jm>/<int:row>/void/", views.attendance_day_void, name="day_void"),
    path(p + "<int:pk>/adjustments/<int:jy>/<int:jm>/", views.adjustments, name="adjustments"),     # T-057
    path(p + "<int:pk>/adjustments/<int:jy>/<int:jm>/<int:row>/void/", views.adjustment_void, name="adjustment_void"),
]
