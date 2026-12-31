from django.urls import path

from . import quick, views

app_name = "parties"
p = "<slug:location_code>/"
urlpatterns = [
    path(p + "suppliers/", views.suppliers, name="suppliers"),
    path(p + "suppliers/new/", views.supplier_new, name="supplier_new"),
    path(p + "suppliers/quick/", quick.branch_party, name="quick_party"),               # T-107b part 9 (owner only)
    path(p + "suppliers/<int:pk>/", views.supplier, name="supplier"),
    path(p + "suppliers/<int:pk>/opening/", views.supplier_opening, name="supplier_opening"),
    path(p + "suppliers/<int:pk>/soft/", views.supplier_soft, name="supplier_soft"),            # T-107b (D-127)
    path(p + "suppliers/<int:pk>/entry/", views.supplier_entry_new, name="supplier_entry_new"),
    path(p + "suppliers/<int:pk>/toggle/", views.supplier_toggle, name="supplier_toggle"),
    path(p + "suppliers/entries/<int:pk>/edit/", views.supplier_entry_edit, name="supplier_entry_edit"),
    path(p + "suppliers/entries/<int:pk>/void/", views.supplier_entry_void, name="supplier_entry_void"),
    # T-038 (owner, D-048): the barat pages are gone from the UI; the barat accounting (automatic from the cash
    # report, «بابت حساب مرکزی» on the cards page) stays in parties.services.
]
