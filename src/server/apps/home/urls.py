from django.urls import path

from . import views as v
from . import views_contest as vc

app_name = "home"
urlpatterns = [
    path("", v.dashboard, name="dashboard"),        # T-084: partner + branch managers (owner: owner:dashboard)
    path("flags/<int:pk>/seen/", v.flag_seen, name="flag_seen"),      # T-087 (D-102): «دیدم»
    path("expense-month/", v.expense_month, name="expense_month"),      # T-107d (D-129)
    # T-085 (D-100): the owner's contest page
    path("contest/", vc.contest_page, name="contest"),
    path("contest/sales/", vc.contest_sales, name="contest_sales"),
    path("contest/period/", vc.contest_period, name="contest_period"),
    path("contest/announce/", vc.contest_announce, name="contest_announce"),
    path("contest/announce/<int:pk>/void/", vc.contest_announce_void, name="contest_announce_void"),
]
