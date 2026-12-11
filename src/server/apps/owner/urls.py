from django.urls import path

from apps.central.views import owner_overview
from apps.files.views import owner_files
from apps.finance import views as finance_views
from . import views

app_name = "owner"
urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("audit/", views.audit_log, name="audit_log"),
    path("central/", owner_overview, name="central"),
    path("files/", owner_files, name="files"),
    path("sources/", finance_views.owner_sources, name="sources"),
    path("sources/<slug:location_code>/new/", finance_views.owner_source_add, name="source_add"),
    path("sources/s/<int:pk>/rename/", finance_views.owner_source_rename, name="source_rename"),
    path("sources/s/<int:pk>/toggle/", finance_views.owner_source_toggle, name="source_toggle"),
    path("sources/s/<int:pk>/delete/", finance_views.owner_source_delete, name="source_delete"),
    path("sources/s/<int:pk>/opening/", finance_views.owner_source_opening, name="source_opening"),
    path("central/<slug:location_code>/opening/", finance_views.owner_central_opening, name="central_opening"),
    path("pos-x/", finance_views.owner_persons, name="persons"),
    path("expense-reviews/", views.expense_reviews, name="expense_reviews"),
    path("expense-reviews/<int:pk>/", views.expense_review_detail, name="expense_review_detail"),
    path("expense-reviews/<int:pk>/decide/", views.expense_review_decide, name="expense_review_decide"),
    path("standing-approvals/<int:pk>/revoke/", views.standing_revoke, name="standing_revoke"),
]
