from django.urls import path

from apps.personnel import payment_views

from . import views

app_name = "branch"
p = "<slug:location_code>/"
urlpatterns = [
    path(p, views.dashboard, name="dashboard"),
    path(p + "more/", views.more, name="more"),                          # T-086: «بیشتر»
    path(p + "cash/", views.cash_report, name="cash"),                  # T-028: «گزارش صندوق»
    path(p + "cash/save/", views.cash_save, name="cash_save"),
    path(p + "cash/note/", views.cash_note_save, name="cash_note"),            # T-100: «توضیحات» of the night
    path(p + "cash/day-tools/", views.cash_day_tools, name="cash_day_tools"),      # T-066 (D-086)
    path(p + "expenses/", views.expense_list, name="expense_list"),
    path(p + "expenses/new/", views.expense_create, name="expense_create"),
    path(p + "expenses/<int:pk>/edit/", views.expense_edit, name="expense_edit"),
    path(p + "expenses/<int:pk>/staff/", payment_views.payment_edit, name="staff_payment"),       # T-107a (D-126)
    path(p + "staff-full-amount/", payment_views.full_quote, name="staff_full_quote"),            # T-107a (D-126)
    path(p + "expenses/<int:pk>/void/", views.expense_void, name="expense_void"),
    path(p + "expenses/<int:pk>/resolve/", views.expense_resolve, name="expense_resolve"),     # T-101 (owner)
    path(p + "expenses/<int:pk>/delete/", views.expense_delete, name="expense_delete"),   # T-037
    path(p + "closings/", views.closing_list, name="closing_list"),
    path(p + "closings/new/", views.closing_form, name="closing_new"),
    path(p + "closings/<int:pk>/", views.closing_detail, name="closing_detail"),
    path(p + "closings/<int:pk>/edit/", views.closing_form, name="closing_edit"),
    path(p + "receivables/", views.receivable_list, name="receivable_list"),
    path(p + "receivables/new/", views.receivable_create, name="receivable_create"),
    path(p + "receivables/<int:pk>/", views.receivable_detail, name="receivable_detail"),
    path(p + "receivables/<int:pk>/void/", views.receivable_void, name="receivable_void"),
    path(p + "payments/<int:pk>/void/", views.payment_void, name="payment_void"),
]
