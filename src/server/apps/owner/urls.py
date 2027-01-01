from django.urls import path

from apps.central.views import owner_overview, owner_transfer
from apps.files.views import owner_files, owner_message_read, owner_messages
from apps.finance import views as finance_views
from apps.parties import views as party_views
from apps.personnel import views as personnel_views
from . import restart_views, views

app_name = "owner"
urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("more/", views.more, name="more"),                              # T-086: «بیشتر»
    path("audit/", views.audit_log, name="audit_log"),
    path("warnings/", views.warnings_page, name="warnings"),                             # T-104 part 3e (D-123)
    path("warnings/<int:pk>/open/", views.warning_open, name="warning_open"),            # T-111 (request 38)
    path("salary-fix/", personnel_views.salary_fix_list, name="salary_fix"),                    # T-106 (D-124)
    path("salary-fix/<int:pk>/", personnel_views.salary_fix_person, name="salary_fix_person"),
    path("cash/", views.cash_pick, name="cash"),                                       # T-028
    path("shortage/<int:pk>/seen/", views.shortage_seen, name="shortage_seen"),          # T-054 (D-065)
    path("allowances/", views.allowances, name="allowances"),                            # T-060 (D-074)
    path("record/<slug:key>/<int:pk>/", views.record_edit, name="record_edit"),     # T-024 pencil «✎»
    path("delete/<slug:key>/<int:pk>/", views.record_delete, name="record_delete"),     # T-090 (D-106)
    path("deleted/", views.deleted_list, name="deleted_list"),                          # T-090: «برگشت»
    path("closing/<int:pk>/void/", views.closing_void, name="closing_void"),                  # T-024 (3)
    path("closing/<int:pk>/restore/", views.closing_restore, name="closing_restore"),
    path("closing/<int:pk>/override/<int:field_id>/", views.closing_override, name="closing_override"),  # T-024 (2)
    path("restart/", restart_views.restart_list, name="restart_list"),                          # T-020
    path("restart/<slug:kind>/<int:pk>/", restart_views.restart_detail, name="restart_detail"),
    path("start/", restart_views.start_list, name="start_list"),                                # T-089 (D-105)
    path("start/<slug:kind>/<int:pk>/", restart_views.start_balance, name="start_balance"),
    path("cards/<int:pk>/reset/", restart_views.card_reset, name="card_reset"),                 # T-066 (D-082)
    path("central/", owner_overview, name="central"),
    path("central/pending-clear/", views.invoice_clear, name="invoice_clear"),                  # T-089 (D-105)
    path("files/", owner_files, name="files"),
    path("messages/", owner_messages, name="messages"),
    path("messages/<int:pk>/read/", owner_message_read, name="message_read"),
    path("sources/", finance_views.owner_sources, name="sources"),
    path("sources/<slug:location_code>/new/", finance_views.owner_source_add, name="source_add"),
    path("sources/s/<int:pk>/rename/", finance_views.owner_source_rename, name="source_rename"),
    path("sources/s/<int:pk>/exit-titles/", finance_views.owner_source_exit_titles, name="source_exit_titles"),
    path("sources/s/<int:pk>/toggle/", finance_views.owner_source_toggle, name="source_toggle"),
    path("sources/s/<int:pk>/delete/", finance_views.owner_source_delete, name="source_delete"),
    path("sources/s/<int:pk>/opening/", finance_views.owner_source_opening, name="source_opening"),
    path("central/<slug:location_code>/opening/", finance_views.owner_central_opening, name="central_opening"),
    path("central/<slug:location_code>/transfer/", owner_transfer, name="central_transfer"),
    path("pos-x/", finance_views.owner_persons, name="persons"),
    path("personnel/", personnel_views.owner_list, name="personnel"),   # T-011a
    path("bonus/<int:pk>/decide/", personnel_views.bonus_decide, name="bonus_decide"),   # T-073 (D-092)
    path("parties/", party_views.party_list, name="parties"),
    path("parties/new/", party_views.party_new, name="party_new"),
    path("parties/<int:pk>/", party_views.party_ledger, name="party_ledger"),
    path("parties/<int:pk>/accounts/", party_views.party_detail, name="party_detail"),
    path("parties/<int:pk>/central/open/", party_views.party_central_open, name="party_central_open"),
    path("parties/account/<int:pk>/", party_views.party_account, name="party_account"),
    path("parties/account/<int:pk>/soft/", party_views.party_soft, name="party_soft"),    # T-107b (D-127)
    path("parties/soft/", party_views.soft_list, name="soft_list"),
    path("parties/soft/limit/", party_views.soft_limit, name="soft_limit"),
    path("parties/account/<int:pk>/opening/", party_views.party_account_opening, name="party_account_opening"),
    path("parties/account/<int:pk>/entry/", party_views.party_entry_new, name="party_entry_new"),
    path("parties/account/<int:pk>/toggle/", party_views.party_account_toggle, name="party_account_toggle"),
    path("parties/entries/<int:pk>/edit/", party_views.party_entry_edit, name="party_entry_edit"),
    path("parties/entries/<int:pk>/void/", party_views.party_entry_void, name="party_entry_void"),
    path("parties/balances/", party_views.owner_balances, name="party_balances"),
    path("parties/<int:pk>/edit/", party_views.party_edit, name="party_edit"),
    path("parties/<int:pk>/opening/", party_views.party_opening, name="party_opening"),
    path("parties/<int:pk>/toggle/", party_views.party_toggle, name="party_toggle"),
    path("parties/<int:pk>/delete/", party_views.party_delete, name="party_delete"),
]
