from django.urls import path

from . import views

app_name = "central"
p = "<slug:location_code>/central/"
urlpatterns = [
    path(p, views.home, name="home"),
    path(p + "invoices/new/", views.invoice_form, name="invoice_new"),
    path(p + "invoices/<int:pk>/", views.invoice_detail, name="invoice_detail"),
    path(p + "invoices/<int:pk>/edit/", views.invoice_form, name="invoice_edit"),
    path(p + "invoices/<int:pk>/void/", views.invoice_void, name="invoice_void"),
    path(p + "invoices/<int:pk>/confirm/", views.invoice_confirm, name="invoice_confirm"),
    path(p + "invoices/<int:pk>/reject/", views.invoice_reject, name="invoice_reject"),
    path(p + "invoice-changes/<int:pk>/approve/", views.change_approve, name="change_approve"),      # T-066 (D-084)
    path(p + "invoice-changes/<int:pk>/reject/", views.change_reject, name="change_reject"),
    path(p + "returns/new/", views.return_form, name="return_new"),
    path(p + "returns/price/", views.return_price, name="return_price"),               # T-107b part 7 (D-127)
    path(p + "returns/<int:pk>/", views.return_detail, name="return_detail"),
    path(p + "returns/<int:pk>/edit/", views.return_form, name="return_edit"),
    path(p + "returns/<int:pk>/void/", views.return_void, name="return_void"),
    path(p + "payments/new/", views.payment_form, name="payment_new"),
    path(p + "payments/direct/", views.pay_direct, name="pay_direct"),                # T-029
    path(p + "payments/<int:pk>/edit/", views.payment_edit, name="payment_edit"),
    path(p + "payments/<int:pk>/", views.payment_detail, name="payment_detail"),
    path(p + "payments/<int:pk>/void/", views.payment_void, name="payment_void"),
]
