from django.urls import path

from . import views

app_name = "finance"
p = "<slug:location_code>/"
urlpatterns = [
    path(p + "sources/", views.sources_home, name="sources"),
    path(p + "sources/<int:pk>/real/", views.real_balance, name="real_balance"),
    path(p + "sources/<int:pk>/exit/", views.exit_form, name="exit_new"),
    path(p + "sources/<int:pk>/central-supplier/", views.central_supplier_payment, name="central_supplier_payment"),
    path(p + "sources/<int:pk>/supplier-payment/", views.central_supplier_payment, name="supplier_payment"),
    path(p + "exits/<int:pk>/edit/", views.exit_form, name="exit_edit"),
    path(p + "exits/<int:pk>/void/", views.exit_void, name="exit_void"),
    path(p + "pos-x/", views.persons, name="persons"),
    path(p + "pos-x/new/", views.person_form, name="person_new"),
    path(p + "pos-x/<int:pk>/edit/", views.person_form, name="person_edit"),
    path(p + "pos-x/<int:pk>/toggle/", views.person_toggle, name="person_toggle"),
]
