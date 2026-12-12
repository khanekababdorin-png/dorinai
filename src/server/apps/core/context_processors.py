from django.urls import reverse
from django.utils import timezone

from apps.core import jalali

from apps.core.models import Location


def nav(request):
    """Navigation items for the signed-in user. Only links the user is allowed to open."""
    u = getattr(request, "user", None)
    items = []
    if u is not None and u.is_authenticated:
        if u.is_owner:
            items = [("داشبورد", reverse("owner:dashboard"), "owner:dashboard"),
                     ("کاربران", reverse("accounts:user_list"), "accounts:"),
                     *[(f"شعبه {loc.name}", reverse("branch:dashboard", args=[loc.code]), ("branch:",))
                       for loc in Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True,
                                                          branch_ops_enabled=True)],
                     (_reviews_label(), reverse("owner:expense_reviews"), ("owner:expense_review", "owner:standing")),
                     (_exit_reviews_label(), reverse("owner:exit_reviews"), "owner:exit_review"),
                     ("سایت", reverse("website:home"), "website:"),
                     ("منابع شعب", reverse("owner:sources"), ("owner:source", "owner:persons", "finance:")),
                     ("طرف‌حساب‌ها", reverse("owner:parties"), "owner:part"),
                     ("حساب با مرکزی", reverse("owner:central"), ("owner:central", "central:")),
                     ("فایل‌ها", reverse("owner:files"), ("owner:files", "files:")),
                     ("سوابق عملیات", reverse("owner:audit_log"), "owner:audit_log")]
        elif u.is_branch_manager and u.location and u.location.branch_ops_enabled:
            c = u.location.code
            items = [("امروز", reverse("branch:dashboard", args=[c]), "branch:dashboard"),
                     ("هزینه‌ها", reverse("branch:expense_list", args=[c]), "branch:expense"),
                     # «مطالبات» is part of «گزارش صندوق»; «حساب با مرکزی» takes its menu place (owner, 1405/09/21).
                     ("گزارش صندوق", reverse("branch:closing_list", args=[c]), ("branch:closing", "branch:receivable")),
                     ("منابع", reverse("finance:sources", args=[c]), "finance:"),
                     ("تأمین‌کنندگان", reverse("parties:suppliers", args=[c]), "parties:"),
                     ("حساب با مرکزی", reverse("central:home", args=[c]), "central:"),
                     ("فایل‌ها", reverse("files:branch_list", args=[c]), "files:")]
    current = ""
    rm = getattr(request, "resolver_match", None)
    if rm:
        current = f"{rm.namespace}:{rm.url_name}"
    return {"nav_items": [{"label": l, "url": url, "active": current.startswith(p)} for l, url, p in items]}


def _reviews_label():
    """«بررسی خرج‌ها» with the number of expenses waiting for the owner, e.g. «بررسی خرج‌ها (۳)»."""
    from apps.branch.review import pending_count
    n = pending_count()
    return f"بررسی خرج‌ها ({jalali.to_fa_digits(n)})" if n else "بررسی خرج‌ها"


def _exit_reviews_label():
    """«بررسی خروج‌ها» with the number of partner exits waiting for the owner (T-005)."""
    from apps.finance.services import pending_exit_count
    n = pending_exit_count()
    return f"بررسی خروج‌ها ({jalali.to_fa_digits(n)})" if n else "بررسی خروج‌ها"


def clock(request):
    """Server time for the live clock in the top bar (Asia/Tehran, Jalali). The page shows this value at once
    and the script keeps it running from the server's time, so a wrong phone clock does not change it."""
    now = timezone.localtime()
    return {"clock_now_ms": int(now.timestamp() * 1000),
            "clock_date": jalali.format_date(now.date(), with_weekday=True),
            "clock_time": jalali.to_fa_digits(now.strftime("%H:%M"))}
