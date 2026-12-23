from django.urls import path

from . import views as v

app_name = "accountant"
urlpatterns = [
    path("", v.home, name="home"),
    path("central-debts/", v.central_debts, name="central_debts"),
    path("invoices/", v.invoices, name="invoices"),
]
