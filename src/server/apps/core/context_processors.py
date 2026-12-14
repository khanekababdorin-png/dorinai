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
            groups = owner_groups()
            items = [(g["label"], g["items"][0][1], g["prefixes"]) for g in groups]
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
    owner_tabs = []
    if u is not None and u.is_authenticated and u.is_owner:
        # T-024 (owner menu): the items of the active heading, as tabs on the same page
        groups = owner_groups()
        active_g = _owner_active_group(groups, current, request)
        if active_g is not None:
            owner_tabs = [{"label": l, "url": url,
                           "active": request.path.startswith(url) if url.startswith(("/branch/", "/central-office/"))
                           else (current.startswith(p) or request.path == url)}
                          for l, url, p in active_g["items"]]
            nav_items = [{"label": n["label"], "url": n["url"], "active": n["label"] == active_g["label"]}
                         for n in nav_items]
    return {"nav_items": nav_items, "owner_tabs": owner_tabs,
            "branch_tabs": tabs}


def _owner_active_group(groups, current, request):
    """A branch page (request.location) always belongs to «شعب و مرکزی», whatever app serves it."""
    if getattr(request, "location", None) is not None or request.path.startswith("/central-office/"):
        return groups[1]
    for g in groups:
        if current.startswith(g["prefixes"]):
            return g
    return None


def owner_groups():
    """T-024 (owner decision 4, 1405/09/24): the owner's menu = 6 headings; every heading is one page whose items
    are tabs. [{"label", "items": [(label, url, url-name prefixes)], "prefixes": all prefixes, "paths": url paths}]"""
    branches = [(f"شعبه {loc.name}", reverse("branch:dashboard", args=[loc.code]), ("branch:",))
                for loc in Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True, branch_ops_enabled=True)]
    raw = [
        ("داشبورد", [("داشبورد", reverse("owner:dashboard"), ("owner:dashboard",))]),
        ("شعب و مرکزی", [*branches, ("داشبورد مرکزی", reverse("office:home"), ("office:",))]),
        (_reviews_group_label(), [(_reviews_label(), reverse("owner:expense_reviews"),
                                   ("owner:expense_review", "owner:standing")),
                                  (_exit_reviews_label(), reverse("owner:exit_reviews"), ("owner:exit_review",)),
                                  (_messages_label(), reverse("owner:messages"), ("owner:message",))]),
        ("حساب‌ها", [("منابع شعب و پوزها", reverse("owner:sources"), ("owner:source", "owner:persons", "finance:")),
                     ("طرف‌حساب‌ها", reverse("owner:parties"), ("owner:part",)),
                     ("حساب با مرکزی", reverse("owner:central"), ("owner:central", "central:")),
                     ("شروع از صفر", reverse("owner:restart_list"), ("owner:restart",))]),
        ("پرسنل و فایل‌ها", [("پرسنل شعب", reverse("owner:personnel"), ("owner:personnel",)),
                             ("فایل‌ها", reverse("owner:files"), ("owner:files", "files:"))]),
        ("تنظیمات", [("کاربران و آنلاین‌ها", reverse("accounts:user_list"), ("accounts:",)),
                     ("سایت", reverse("website:home"), ("website:",)),
                     ("سوابق عملیات", reverse("owner:audit_log"), ("owner:audit_log", "owner:record"))]),
    ]
    out = []
    for label, items in raw:
        prefixes = tuple(p for _, _, ps in items for p in ps)
        out.append({"label": label, "items": items, "prefixes": prefixes,
                    "paths": tuple(url for _, url, _ in items if url != "/")})
    return out


def _reviews_group_label():
    from apps.branch.review import pending_count
    from apps.files.services import unread_message_count
    from apps.finance.services import pending_exit_count
    n = pending_count() + unread_message_count() + pending_exit_count()
    return f"بررسی و پیام‌ها ({jalali.to_fa_digits(n)})" if n else "بررسی و پیام‌ها"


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
