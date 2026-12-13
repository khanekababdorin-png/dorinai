from django.urls import include, path

urlpatterns = [
    path("", include("apps.core.urls")),
    path("accounts/", include("apps.accounts.urls")),
    path("branch/", include("apps.branch.urls")),
    path("branch/", include("apps.central.urls")),
    path("branch/", include("apps.files.urls")),
    path("branch/", include("apps.finance.urls")),
    path("branch/", include("apps.parties.urls")),
    path("branch/", include("apps.personnel.urls")),
    path("owner/website/", include("apps.website.urls")),
    path("owner/", include("apps.owner.urls")),
    path("central-office/", include("apps.central.office_urls")),   # T-012
]

handler403 = "apps.core.views.error_403"
handler404 = "apps.core.views.error_404"
