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
                     ("داشبورد مرکزی", reverse("office:home"), "office:"),     # T-024: beside the 3 branches
                     (_reviews_label(), reverse("owner:expense_reviews"), ("owner:expense_review", "owner:standing")),
                     (_exit_reviews_label(), reverse("owner:exit_reviews"), "owner:exit_review"),
                     ("سایت", reverse("website:home"), "website:"),
                     ("منابع شعب", reverse("owner:sources"), ("owner:source", "owner:persons", "finance:")),
                     ("طرف‌حساب‌ها", reverse("owner:parties"), "owner:part"),
                     ("پرسنل شعب", reverse("owner:personnel"), "owner:personnel"),
                     ("حساب با مرکزی", reverse("owner:central"), ("owner:central", "central:")),
                     ("فایل‌ها", reverse("owner:files"), ("owner:files", "files:")),
                     (_messages_label(), reverse("owner:messages"), "owner:message"),
                     ("شروع از صفر حساب‌ها", reverse("owner:restart_list"), "owner:restart"),   # T-020
                     ("سوابق عملیات", reverse("owner:audit_log"), "owner:audit_log")]
        elif u.is_branch_manager and u.location and u.location.branch_ops_enabled:
            # T-007 (owner 1405/09/23): the manager's menu = the 5 branch tabs (same list as the owner's tab bar).
            items = branch_tab_items(u.location)
        elif u.is_central_manager:
            # T-012: the central manager's menu = one tab per branch of its dashboard (no other page).
            from apps.central.office_views import office_tab_items
            items = office_tab_items()
    current = ""
    rm = getattr(request, "resolver_match", None)
    if rm:
        current = f"{rm.namespace}:{rm.url_name}"
    tabs = []
    loc = getattr(request, "location", None)
    if u is not None and u.is_authenticated and u.is_owner and loc is not None and current.startswith(BRANCH_NAMESPACES):
        tabs = [{"label": l, "url": url, "active": current.startswith(p)} for l, url, p in branch_tab_items(loc)]
    if u is not None and u.is_authenticated and u.is_central_manager:     # T-012: tabs share one URL name
        nav_items = [{"label": l, "url": url, "active": request.path.startswith(url)} for l, url, _ in items]
    else:
        nav_items = [{"label": l, "url": url, "active": current.startswith(p)} for l, url, p in items]
    return {"nav_items": nav_items,
            "branch_tabs": tabs}


BRANCH_NAMESPACES = ("branch:", "finance:", "parties:", "central:", "files:", "personnel:")


def branch_tab_items(loc):
    """T-007 (owner request 1405/09/23, layout only): the 5 tabs of EVERY branch dashboard, right to left. ONE list for
    all three branches; the only branch-specific part is the branch name in tab 4, read from the Location row.
    Each tab opens existing pages; the URL-name prefixes mark which pages belong to which tab."""
    c = loc.code
    return [
        ("گزارش صندوق", reverse("branch:dashboard", args=[c]),
         ("branch:dashboard", "branch:closing", "branch:receivable", "branch:payment")),
        ("خرج‌کردها و موجودی کارت‌ها", reverse("finance:sources", args=[c]),
         ("finance:sources", "finance:real_balance", "finance:exit", "branch:expense")),
        ("طرف‌حساب‌ها", reverse("parties:suppliers", args=[c]), ("parties:", "finance:person")),
        (f"حساب {loc.name} با مرکزی", reverse("central:home", args=[c]), ("central:",)),
        ("ارسال عکس و فایل", reverse("files:branch_list", args=[c]), ("files:",)),
        ("پرسنل", reverse("personnel:list", args=[c]), ("personnel:",)),     # T-011 (owner 1405/09/23)
    ]


def _reviews_label():
    """«بررسی خرج‌ها» with the number of expenses waiting for the owner, e.g. «بررسی خرج‌ها (۳)»."""
    from apps.branch.review import pending_count
    n = pending_count()
    return f"بررسی خرج‌ها ({jalali.to_fa_digits(n)})" if n else "بررسی خرج‌ها"


def _messages_label():
    """«پیام‌های شعب» with the number of branch messages the owner has not read yet (T-009)."""
    from apps.files.services import unread_message_count
    n = unread_message_count()
    return f"پیام‌های شعب ({jalali.to_fa_digits(n)})" if n else "پیام‌های شعب"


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
