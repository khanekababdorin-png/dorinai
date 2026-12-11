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
    path(p + "payments/new/", views.payment_form, name="payment_new"),
    path(p + "payments/<int:pk>/", views.payment_detail, name="payment_detail"),
    path(p + "payments/<int:pk>/void/", views.payment_void, name="payment_void"),
]
