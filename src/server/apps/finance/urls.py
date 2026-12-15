from django.urls import path

from . import views

app_name = "finance"
p = "<slug:location_code>/"
urlpatterns = [
    path(p + "sources/", views.sources_home, name="sources"),
    path(p + "cards/", views.cards_home, name="cards"),                       # T-029: «کارت‌ها»
    path(p + "cards/<int:pk>/", views.card_page, name="card"),
    path(p + "cards/<int:pk>/save/", views.card_save, name="card_save"),
    path(p + "sources/<int:pk>/real/", views.real_balance, name="real_balance"),
    path(p + "sources/<int:pk>/exit/", views.exit_form, name="exit_new"),
    path(p + "sources/<int:pk>/supplier-payment/", views.supplier_payment, name="supplier_payment"),
    path(p + "exits/<int:pk>/edit/", views.exit_form, name="exit_edit"),
    path(p + "exits/<int:pk>/void/", views.exit_void, name="exit_void"),
    path(p + "pos-x/", views.persons, name="persons"),
    path(p + "pos-x/new/", views.person_form, name="person_new"),
    path(p + "pos-x/<int:pk>/edit/", views.person_form, name="person_edit"),
    path(p + "pos-x/<int:pk>/toggle/", views.person_toggle, name="person_toggle"),
]
