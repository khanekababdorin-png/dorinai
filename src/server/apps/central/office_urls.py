from django.urls import path

from . import office_views as v

app_name = "office"
urlpatterns = [
    path("", v.home, name="home"),
    path("<slug:code>/", v.branch, name="branch"),
    path("<slug:code>/invoices/<int:pk>/edit/", v.invoice_edit, name="invoice_edit"),
    path("<slug:code>/invoices/<int:pk>/void/", v.invoice_void, name="invoice_void"),
    path("<slug:code>/invoices/<int:pk>/confirm/", v.invoice_confirm, name="invoice_confirm"),
    path("<slug:code>/invoices/<int:pk>/reject/", v.invoice_reject, name="invoice_reject"),
    path("<slug:code>/invoice-changes/<int:pk>/approve/", v.change_approve, name="change_approve"),  # T-066 (D-084)
    path("<slug:code>/invoice-changes/<int:pk>/reject/", v.change_reject, name="change_reject"),
]
