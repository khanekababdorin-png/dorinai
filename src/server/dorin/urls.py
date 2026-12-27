from django.urls import include, path

from apps.owner import views as owner_views

urlpatterns = [
    path("", include("apps.core.urls")),
    path("home/", include("apps.home.urls")),                        # T-084: partner + branch managers' home
    path("accounts/", include("apps.accounts.urls")),
    path("messages/", include("apps.files.message_urls")),           # T-093c (D-111): messages, every role
    path("", include("apps.salesfiles.urls")),                       # T-093c (D-111): sales files + «تحلیل فروش»
    path("branch/", include("apps.branch.urls")),
    path("branch/", include("apps.central.urls")),
    path("branch/", include("apps.files.urls")),
    path("branch/", include("apps.finance.urls")),
    path("branch/", include("apps.parties.urls")),
    path("branch/", include("apps.personnel.urls")),
    path("owner/website/", include("apps.website.urls")),
    path("owner/site-feed/", include("apps.sitefeed.urls")),          # T-081 (D-098): owner only
    path("owner/", include("apps.owner.urls")),
    path("record/<slug:key>/<int:pk>/", owner_views.record_edit, name="record_edit"),   # T-042: managers' ✎ (own branch)
    path("central-office/", include("apps.central.office_urls")),   # T-012
    path("loans/", include("apps.loans.urls")),                      # T-076 (D-096): «قرض کالا»
    path("exits/", include("apps.finance.exit_urls")),               # T-100: goods exits + share balance
    path("accountant/", include("apps.accountant.urls")),            # T-077 (D-097): view only
    path("warehouse/", include("apps.warehouse.urls")),              # T-091: «انبار» preview, look only
]

handler403 = "apps.core.views.error_403"
handler404 = "apps.core.views.error_404"
