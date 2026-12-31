from django.urls import path

from . import views as v

app_name = "accountant"
urlpatterns = [
    path("", v.home, name="home"),
    # T-110 part C (D-130)
    path("browse/", v.browse, name="browse"),
    path("start/", v.start, name="start"),
    path("days/<slug:code>/", v.days, name="days"),
    path("mark/<slug:code>/", v.mark, name="mark"),
    path("mark/invoice/<int:pk>/", v.mark_invoice, name="mark_invoice"),
    path("ask/", v.ask, name="ask"),
    path("questions/", v.question_list, name="questions"),
    path("questions/<int:pk>/close/", v.question_close, name="question_close"),
    path("central-debts/", v.central_debts, name="central_debts"),
    path("invoices/", v.invoices, name="invoices"),
]
