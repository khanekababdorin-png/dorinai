from django.urls import reverse

from apps.core.models import Location


def nav(request):
    """Navigation items for the signed-in user. Only links the user is allowed to open."""
    u = getattr(request, "user", None)
    items = []
    if u is not None and u.is_authenticated:
        if u.is_owner:
            items = [("داشبورد", reverse("owner:dashboard"), "owner:dashboard"),
                     ("کاربران", reverse("accounts:user_list"), "accounts:"),
                     *[(f"شعبه {loc.name}", reverse("branch:dashboard", args=[loc.code]), "branch:")
                       for loc in Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True,
                                                          branch_ops_enabled=True)],
                     ("سوابق عملیات", reverse("owner:audit_log"), "owner:audit_log")]
        elif u.is_branch_manager and u.location and u.location.branch_ops_enabled:
            c = u.location.code
            items = [("امروز", reverse("branch:dashboard", args=[c]), "branch:dashboard"),
                     ("هزینه‌ها", reverse("branch:expense_list", args=[c]), "branch:expense"),
                     ("گزارش صندوق", reverse("branch:closing_list", args=[c]), "branch:closing"),
                     ("مطالبات", reverse("branch:receivable_list", args=[c]), "branch:receivable")]
    current = ""
    rm = getattr(request, "resolver_match", None)
    if rm:
        current = f"{rm.namespace}:{rm.url_name}"
    return {"nav_items": [{"label": l, "url": url, "active": current.startswith(p)} for l, url, p in items]}
