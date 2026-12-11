from django.urls import path

from . import views

app_name = "parties"
p = "<slug:location_code>/"
urlpatterns = [
    path(p + "suppliers/", views.suppliers, name="suppliers"),
    path(p + "suppliers/new/", views.supplier_new, name="supplier_new"),
    path(p + "suppliers/<int:pk>/", views.supplier, name="supplier"),
    path(p + "suppliers/<int:pk>/opening/", views.supplier_opening, name="supplier_opening"),
    path(p + "suppliers/<int:pk>/entry/", views.supplier_entry_new, name="supplier_entry_new"),
    path(p + "suppliers/<int:pk>/toggle/", views.supplier_toggle, name="supplier_toggle"),
    path(p + "suppliers/entries/<int:pk>/edit/", views.supplier_entry_edit, name="supplier_entry_edit"),
    path(p + "suppliers/entries/<int:pk>/void/", views.supplier_entry_void, name="supplier_entry_void"),
    path(p + "barats/", views.barats, name="barats"),
    path(p + "barats/new/", views.barat_new, name="barat_new"),
    path(p + "barats/<int:pk>/", views.barat_detail, name="barat_detail"),
    path(p + "barats/<int:pk>/edit/", views.barat_edit, name="barat_edit"),
    path(p + "barats/<int:pk>/void/", views.barat_void, name="barat_void"),
]
