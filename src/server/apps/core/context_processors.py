import re

from django.urls import reverse
from django.utils import timezone

from apps.core import jalali, navstate

from apps.core.models import Location
from apps.core.names import ACCOUNTANT


def nav(request):
    """Navigation items for the signed-in user. Only links the user is allowed to open."""
    u = getattr(request, "user", None)
    items = []
    badges = {}          # T-086: label -> number shown as a small badge (the label itself never changes)
    menu_cache = {}      # T-071: the owner menu's branches and review counts are read once per page (was twice)
    if u is not None and u.is_authenticated:
        from apps.files.messaging import unread_count
        menu_cache["inbox"] = unread_count(u)        # T-093c: the mark on «پیام‌ها» in the header, every role
        if u.is_owner:
            groups = owner_groups(cache=menu_cache)      # headings: «شعب و مرکزی» opens a branch's «حساب با مرکزی» (T-067)
            # T-086 (owner): only the daily headings in the bar; the rest under «بیشتر» (one hub page, badge = waiting)
            items = [(g["label"], g["items"][0][1], g["prefixes"]) for g in groups if g["label"] in OWNER_MAIN]
            items.append((_more_label(menu_cache), reverse("owner:more"), ("owner:more",)))
        elif u.is_branch_manager and u.location and u.location.branch_ops_enabled:
            # T-028 (owner 1405/09/24): the manager's menu = the branch items (same list as the owner's tab bar).
            # T-084 (owner): «داشبورد» (the new home) first. T-086: 4 branch items, the rest under «بیشتر».
            items = [("داشبورد", reverse("home:dashboard"), ("home:",)), *branch_tab_items(u.location)]
            if sees_wh(u):         # T-099 (owner): «انبار» is a main item, once, just before «بیشتر»
                items.insert(len(items) - 1, WAREHOUSE_ITEM())
            badges = {"حساب با مرکزی": central_waiting(u, u.location)}
        elif u.is_accountant:
            # T-077 (D-097): the accountant's view-only menu (branch pages get the 4 section tabs below)
            items = accountant_items()
        elif u.is_central_manager:
            # T-012 / T-099 (owner): the central manager's menu = «شعبه‌ها، خرید، انبار، بیشتر» (one row on a phone)
            from apps.central.office_views import central_menu
            items = central_menu()
        elif u.is_partner:
            # T-059 (D-071): the menu of the place chosen in the switcher — a branch's 6 items, or the central menu
            loc0 = getattr(request, "location", None)
            rm0 = getattr(request, "resolver_match", None)
            if rm0 is not None and (rm0.namespace in ("home", "warehouse", "msgs", "exits")
                                    or rm0.view_name in ("sales:analysis", "sales:analysis_part")):
                items = []          # T-084: the home page has only the switcher (its first item = «داشبورد»); T-091: + «انبار»; T-100: + exits pages
            elif loc0 is not None and loc0.kind == Location.Kind.BRANCH:
                items = branch_tab_items(loc0)
            else:           # T-099: the same short central menu; «انبار» is in the partner's switcher (once)
                from apps.central.office_views import central_menu
                items = central_menu(warehouse=False)
    current = ""
    rm = getattr(request, "resolver_match", None)
    if rm:
        current = f"{rm.namespace}:{rm.url_name}"
    tabs = []
    loc = getattr(request, "location", None)
    if (u is not None and u.is_authenticated and u.is_owner and loc is not None and loc.kind == Location.Kind.BRANCH
            and current.startswith(BRANCH_NAMESPACES)):      # T-049: the central kitchen's personnel has no branch tabs
        tabs = [{"label": l, "url": url, "active": current.startswith(p)} for l, url, p in branch_tab_items(loc)]
    if (u is not None and u.is_authenticated and getattr(u, "is_accountant", False) and loc is not None
            and loc.kind == Location.Kind.BRANCH):      # T-077: the accountant's 4 sections of this branch
        tabs = [{"label": l, "url": url, "active": current.startswith(p)} for l, url, p in accountant_branch_tabs(loc)]
    central_menu = u is not None and u.is_authenticated and (u.is_central_manager or (
        u.is_partner and not (loc is not None and loc.kind == Location.Kind.BRANCH)))
    if central_menu:     # T-012 / T-099: the four central headings, marked by the page's URL name
        nav_items = [{"label": l, "url": url, "active": current.startswith(p)} for l, url, p in items]
        if not any(n["active"] for n in nav_items) and current.startswith("office:") and nav_items:
            nav_items[0]["active"] = True
    else:
        nav_items = [{"label": l, "url": url, "active": current.startswith(p), "badge": badges.get(l, 0)}
                     for l, url, p in items]
    owner_tabs = []
    if u is not None and u.is_authenticated and u.is_owner:
        # T-024 (owner menu): the items of the active heading, as tabs on the same page
        here = (request.path, request.GET) if (loc is not None and loc.kind == Location.Kind.BRANCH) else None
        groups = owner_groups(_branch_section(loc, current), cache=menu_cache, here=here)
        active_g = _owner_active_group(groups, current, request)
        if active_g is not None:
            navstate.remember_group(request, group_key(active_g["label"]))
        if active_g is not None and len(active_g["items"]) > 1:
            kitchen = loc is not None and loc.kind == Location.Kind.KITCHEN   # T-050: central staff = central dashboard
            owner_tabs = [{"label": l, "url": url,
                           "active": (kitchen and url.startswith("/central-office/")) or (
                               _same_area(request.path, url) if url.startswith(("/branch/", "/central-office/"))
                               else (current.startswith(p) or request.path == url))}
                          for l, url, p in active_g["items"]]
        on_more = current == "owner:more" or (active_g is not None and active_g["label"] not in OWNER_MAIN)
        nav_items = [{"label": n["label"], "url": n["url"],
                      "active": (n["url"] == reverse("owner:more")) if on_more else (
                          active_g is not None and n["label"] == active_g["label"])}
                     for n in nav_items]
    switch = partner_switch(u, loc, request.path, request.GET) if u is not None else []
    q = selected_day_query(request)
    if q:          # T-072 (owner): a day chosen on this page stays when moving to the cash report / a card (any branch)
        for item in nav_items + owner_tabs + tabs + switch:
            item["url"] = with_day(item["url"], q)
    for n in nav_items:          # T-099: a shorter word on a phone, so every menu stays one row
        n["short"] = SHORT_LABELS.get(n["label"], n["label"])
    return {"nav_items": nav_items, "owner_tabs": owner_tabs, "branch_tabs": tabs, "partner_switch": switch,
            "place_switch": place_switch(u, request, current), "unread_messages": menu_cache.get("inbox", 0)}


def place_switch(u, request, current):
    """T-095 (owner): on a warehouse page of one place, the other places this user may open — each opens the SAME
    page of that place (navstate.same_page). Nothing for a user with one place."""
    if u is None or not u.is_authenticated or not current.startswith("warehouse:"):
        return []
    here = navstate.code_of(request.path)
    if here is None:
        return []
    from apps.warehouse import access
    places = access.places_for(u)
    if current.startswith("warehouse:bought"):          # T-110: invoices of the branches only (central has its own purchase)
        from apps.warehouse.bought import branches_for
        places = branches_for(u)
    if len(places) < 2:
        return []
    return [{"label": access.place_label(p), "active": p.code == here,
             "url": navstate.same_page(request.path, request.GET, p.code, reverse("warehouse:place", args=[p.code]))}
            for p in places]


DAY_PAGES = re.compile(r"^/branch/[^/]+/(cash|cards)/(\d+/)?$")     # T-072: pages that open on a chosen day


def selected_day_query(request):
    """T-072 (owner): «?date=…» when the current page shows a day the user CHOSE (a valid «date» in the address),
    else "" — then the menus open today as before. Display only: no data, no calculation."""
    raw = request.GET.get("date") if request.method == "GET" else None
    if not raw:
        return ""
    try:
        return "?date=" + jalali.format_input(jalali.parse(raw))
    except ValueError:
        return ""


def with_day(url, q):
    """The menu link with the chosen day, only for the cash report and the card pages (other pages unchanged)."""
    return url + q if q and "?" not in url and DAY_PAGES.match(url) else url


def partner_switch(u, loc, path, query=None):
    """T-059 (owner, D-071): the partner's compact switcher at the top — each live branch + «مرکزی».
    T-095 (owner): another branch opens the SAME page of that branch (navstate.same_page), else its cash report."""
    on_branch = loc is not None and loc.kind == Location.Kind.BRANCH

    def to(l):
        base = reverse("branch:cash", args=[l.code])
        return navstate.same_page(path, query, l.code, base) if on_branch else base
    if u.is_authenticated and getattr(u, "is_accountant", False):     # T-077 (D-097): same switcher, view only
        out = [{"label": l.name, "url": to(l), "active": on_branch and loc.pk == l.pk}
               for l in Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True, branch_ops_enabled=True)]
        out.append({"label": "مرکزی", "url": reverse("accountant:central_debts"),
                    "active": path.startswith(("/accountant/central-debts/", "/accountant/invoices/"))})
        return out
    if not (u.is_authenticated and u.is_partner):
        return []
    out = [{"label": "داشبورد", "url": reverse("home:dashboard"), "active": path.startswith("/home/")}]   # T-084
    out += [{"label": l.name, "url": to(l), "active": on_branch and loc.pk == l.pk}
            for l in Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True, branch_ops_enabled=True)]
    out.append({"label": "مرکزی", "url": reverse("office:home"), "active": not on_branch and (
        path.startswith("/central-office/") or (loc is not None and loc.kind == Location.Kind.KITCHEN))})
    out.append({"label": "انبار", "url": reverse("warehouse:home"), "active": path.startswith("/warehouse/")})  # T-091
    return out


def _same_area(path, url):
    """A branch item is active on every page of that branch (its link is the cash report, not the branch root)."""
    return path.split("/")[:3] == url.split("/")[:3]


def _owner_active_group(groups, current, request):
    """T-028: the cash report page belongs to the heading «گزارش صندوق»; any other branch page (request.location)
    belongs to «شعب و مرکزی», whatever app serves it.
    T-095 (owner bug: «بیشتر» → «تحلیل فروش» → a branch jumped to «شعب و مرکزی»): a page may belong to SEVERAL
    headings (a branch's sales files are under «تحلیل فروش» and under the branch's «بیشتر»). Every heading that claims
    the page is a candidate; the heading the owner came from (remembered in the session) wins when it is one of them,
    else the old order decides. A page no heading claims keeps the heading the owner came from."""
    by_name = {g["label"]: g for g in groups}
    cands = []
    if current.startswith(("branch:cash", "owner:cash")):
        cands.append(by_name["گزارش صندوق"])
    for g in groups:                               # an exact menu item of this heading
        if any(url.split("?")[0] == request.path for _, url, _ in g["items"]) and g not in cands:
            cands.append(g)
    if getattr(request, "location", None) is not None or request.path.startswith("/central-office/"):
        g = by_name["شعب و مرکزی"]
        if g not in cands:
            cands.append(g)
    for g in groups:
        if current.startswith(g["prefixes"]) and g not in cands:
            cands.append(g)
    came = navstate.remembered_group(request)
    for g in cands:
        if group_key(g["label"]) == came:
            return g
    if cands:
        return cands[0]
    return next((g for g in groups if group_key(g["label"]) == came), None)


def group_key(label):
    """A heading's name without its count («پیام‌ها (۳)» → «پیام‌ها»): the remembered heading survives a new count."""
    return re.sub(r"\s*\(.*\)\s*$", "", label or "")


def _branch_section(loc, current):
    """T-067: index of the branch menu item (branch_tab_items) the current branch page belongs to, else None."""
    if loc is None or loc.kind != Location.Kind.BRANCH or not current.startswith(BRANCH_NAMESPACES):
        return None
    for i, (_, _, prefixes) in enumerate(branch_tab_items(loc)):
        if current.startswith(prefixes):
            return i
    return None


BRANCHES_DEFAULT_SECTION = 2        # T-067: «شعب و مرکزی» → a branch opens its «حساب با مرکزی» (not the cash report)


def owner_groups(section=None, cache=None, here=None):
    """T-024 (owner decision 4, 1405/09/24; T-028: + «گزارش صندوق»): the owner's menu headings; every heading is one page whose items
    are tabs. [{"label", "items": [(label, url, url-name prefixes)], "prefixes": all prefixes, "paths": url paths}]
    T-067 (owner bug): under «شعب و مرکزی» picking another branch keeps the section the owner is on (e.g. «حساب با
    مرکزی» of شاهین → «حساب با مرکزی» of فاطمی); off a branch page it opens the branch's «حساب با مرکزی». It used to
    open the cash report every time (and the menu then jumped to «گزارش صندوق»).
    T-071: `cache` = a dict shared by the calls of ONE page (nav() builds the menu twice): the live branches and the
    review counts are read once. Never kept between pages, so a count is never stale."""
    cache = {} if cache is None else cache
    if "live" not in cache:
        from apps.files.services import unread_message_count
        cache["live"] = list(Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True,
                                                     branch_ops_enabled=True))
        from apps.sitefeed.services import unseen_count
        # T-087: no expense / exit approval counts any more; T-090: + new website comments (database only)
        cache["counts"] = (cache.get("inbox", 0), unread_message_count(), unseen_count())     # T-093c: + the new messages
    live = cache["live"]
    unread, unread_old, site_new = cache["counts"]
    idx = BRANCHES_DEFAULT_SECTION if section is None else section
    # T-095 (owner): on a branch page the other branches open the SAME page (only the branch changes)
    branches = [(loc.name, navstate.same_page(here[0], here[1], loc.code, branch_tab_items(loc)[min(idx, 3)][1])
                 if here else branch_tab_items(loc)[min(idx, 3)][1], ("branch:",)) for loc in live]
    # T-028 (owner): «گزارش صندوق» → pick branch → the branch's cash report page (the same page as the manager's).
    cash = [(loc.name, reverse("branch:cash", args=[loc.code]), ("branch:cash",)) for loc in live]   # T-086: short
    raw = [
        ("داشبورد", [("داشبورد", reverse("owner:dashboard"), ("owner:dashboard", "owner:warning"))]),
        # T-052 (owner): no «انتخاب شعبه» item — the three branch entries are enough (owner:cash stays reachable)
        ("گزارش صندوق", cash or [("انتخاب شعبه", reverse("owner:cash"), ("owner:cash",))]),
        # T-086: short names (one row on a phone); «مرکزی» = the central dashboard
        ("شعب و مرکزی", [*branches, ("مرکزی", reverse("office:home"), ("office:",)),
                         ("قرض کالا", reverse("loans:home"), ("loans:",))]),      # T-076 (D-096): owner views only
        ("انبار", [WAREHOUSE_ITEM()]),                 # T-091; T-099: in the bar again (short labels on a phone)
        # ---- T-086 (owner): the headings below are under «بیشتر» (OWNER_MAIN = the three above)
        (_reviews_group_label(unread + unread_old),            # T-087 (D-102): «بررسی خرج‌ها» / «بررسی خروج‌ها» removed
         [("پیام‌های من", reverse("msgs:inbox"), ("msgs:inbox", "msgs:sent", "msgs:new", "msgs:detail")),   # T-093c
          ("همه‌ی پیام‌ها", reverse("msgs:all"), ("msgs:all",)),
          (_messages_label(unread_old), reverse("owner:messages"), ("owner:message",))]),
        # T-090 (owner): the website comments, first thing under «بیشتر», with the number of new ones.
        # T-092b (owner): + «آمار بازدید سایت» (the full site page with the charts); each page marks its own tab
        ("سایت: نظرات و بازدید", [(_site_label(site_new), reverse("sitefeed:comments"), ("sitefeed:comments",)),
                                 ("آمار بازدید سایت", reverse("sitefeed:page"), ("sitefeed:page", "sitefeed:panel"))]),
        ("حساب‌ها", [("منابع شعب و پوزها", reverse("owner:sources"), ("owner:source", "owner:persons", "finance:")),
                     ("طرف‌حساب‌ها", reverse("owner:parties"), ("owner:part",)),
                     ("حساب با مرکزی", reverse("owner:central"), ("owner:central", "central:")),
                     ("پاک کردن فاکتورهای تأییدنشده", reverse("owner:invoice_clear"), ("owner:invoice_clear",)),
                     # T-089 (D-105): one button for every account; «شروع از صفر» stays reachable from each account
                     ("شروع از این موجودی", reverse("owner:start_list"), ("owner:start", "owner:restart")),
                     ("حذف‌شده‌ها", reverse("owner:deleted_list"), ("owner:deleted", "owner:record_delete"))]),  # T-090
        ("هزینه‌ها", [("جمع هر هزینه در ماه", reverse("home:expense_month"), ("home:expense_month",))]),      # T-107d (D-129)
        ("پرسنل و فایل‌ها", [("پرسنل شعب", reverse("owner:personnel"), ("owner:personnel",)),
                             ("فایل‌ها", reverse("owner:files"), ("owner:files", "files:"))]),
        ("تحلیل فروش", [("تحلیل فروش", reverse("sales:analysis"), ("sales:analysis", "sales:analysis_part")),      # T-093c (D-111)
                        ("شماره‌های کم فایل فروش", reverse("sales:gaps_owner"), ("sales:gaps_owner",)),     # T-110 part B
                        *[(f"فایل فروش {loc.name}", reverse("sales:files", args=[loc.code]), ("sales:",)) for loc in live]]),
        ("مسابقه", [("مسابقه",reverse("home:contest"), ("home:contest",))]),          # T-085 (D-100)
        ("تنظیمات", [("کاربران و آنلاین‌ها", reverse("accounts:user_list"), ("accounts:user",)),
                     ("حد هشدار کسری", reverse("owner:allowances"), ("owner:allowances",)),     # T-060 (D-074)
                     ("سقف تسویه نرم مدیران", reverse("owner:soft_limit"), ("owner:soft_limit",)),      # T-107b (D-127)
                     ("بخش‌های تحلیل فروش", reverse("sales:analysis_settings"), ("sales:analysis_settings",)),     # T-110 part D
                     ("سایت", reverse("website:home"), ("website:",)),
                     ("سوابق عملیات", reverse("owner:audit_log"), ("owner:audit_log", "owner:record")),
                     ("تغییر رمز", reverse("accounts:password_change"), ("accounts:password",))]),
    ]
    out = []
    for label, items in raw:
        prefixes = tuple(p for _, _, ps in items for p in ps)
        out.append({"label": label, "items": items, "prefixes": prefixes,
                    "paths": tuple(url for _, url, _ in items if url != "/")})
    return out


def _site_label(n):
    return f"نظرات مشتریان ({jalali.to_fa_digits(n)} جدید)" if n else "نظرات مشتریان"


def _reviews_group_label(unread):
    return f"پیام‌ها ({jalali.to_fa_digits(unread)})" if unread else "پیام‌ها"


# T-086: the owner's bar; every other heading = «بیشتر». T-099 (owner): + «انبار» (a main heading, not under «بیشتر»)
OWNER_MAIN = ("داشبورد", "گزارش صندوق", "شعب و مرکزی", "انبار")
SHORT_LABELS = {"داشبورد": "خانه", "گزارش صندوق": "صندوق", "شعب و مرکزی": "شعب", "حساب با مرکزی": "مرکزی"}


def sees_wh(u):
    from apps.warehouse.access import sees_warehouse
    return sees_warehouse(u)


def WAREHOUSE_ITEM():      # noqa: N802 — T-091: the one «انبار» menu item (owner, managers, central, accountant)
    return ("انبار", reverse("warehouse:home"), ("warehouse:",))


def _more_label(cache):
    n = sum(cache.get("counts", (0, 0, 0)))
    return f"بیشتر ({jalali.to_fa_digits(n)})" if n else "بیشتر"


def owner_more_sections(cache=None):
    """T-086: the owner's «بیشتر» page = every heading not in the bar, with its items (nothing removed, only moved)."""
    return [g for g in owner_groups(cache=cache) if g["label"] not in OWNER_MAIN]


BRANCH_NAMESPACES = ("branch:", "finance:", "parties:", "central:", "files:", "personnel:", "sales:")


def branch_tab_items(loc):
    """T-028 (owner, ui-redesign-v2.md §2): the 6 menu items of EVERY branch, right to left. ONE list for all three
    branches. Items not rebuilt yet open the current pages (T-029…T-033). The URL-name prefixes mark which pages
    belong to which item; old pages (month sales, report list, single report forms) stay reachable by URL and
    belong to «گزارش صندوق»."""
    c = loc.code
    return [
        ("گزارش صندوق", reverse("branch:cash", args=[c]),
         ("branch:cash", "branch:dashboard", "branch:closing", "branch:receivable", "branch:payment")),
        ("کارت‌ها", reverse("finance:cards", args=[c]),          # T-029: one page per card
         ("finance:card", "finance:sources", "finance:real_balance", "finance:exit", "branch:expense")),
        ("حساب با مرکزی", reverse("central:home", args=[c]), ("central:",)),
        # T-086 (owner): suppliers, personnel and file sending under «بیشتر» (the branch hub page)
        ("بیشتر", reverse("branch:more", args=[c]), ("branch:more", "parties:", "finance:person", "personnel:", "files:", "sales:")),
    ]


def branch_more_items(loc):
    """T-086: the items of a branch's «بیشتر» page (they were menu items until T-086)."""
    c = loc.code
    return [("تأمین‌کنندگان", reverse("parties:suppliers", args=[c])),
            ("پرسنل", reverse("personnel:list", args=[c])),
            ("فاکتورهای خرید کالا", reverse("warehouse:bought", args=[c])),     # T-110 (D-130)
            ("فایل فروش", reverse("sales:files", args=[c])),                  # T-093c
            ("ارسال فایل", reverse("files:branch_list", args=[c]))]          # T-099: «انبار» is a main menu item now


def central_waiting(user, loc):
    """T-086 (owner): the badge on the manager's «حساب با مرکزی» — central invoices, invoice edit proposals and goods
    loans / returns waiting for THIS user's approval (the same lists the page shows; display only)."""
    from apps.central import services as cs
    from apps.loans import services as ls
    return len(cs.awaiting(user, loc)) + len(cs.awaiting_changes(user, loc)) + ls.waiting_count(user, loc)


def accountant_items():
    """T-077 (owner, D-097): the accountant's menu — view only, but for its own goods invoices (T-110)."""
    return [(f"داشبورد {ACCOUNTANT}",reverse("accountant:home"), ("accountant:home", "accountant:browse", "accountant:days", "accountant:ask")),
            ("سؤال‌ها", reverse("accountant:questions"), ("accountant:question",)),       # T-110 part C
            ("بدهی مرکزی", reverse("accountant:central_debts"), ("accountant:central_debts",)),
            ("فاکتورهای مرکزی", reverse("accountant:invoices"), ("accountant:invoices",)),
            ("فاکتور خرید", reverse("warehouse:bought_home"), ("warehouse:bought",)),       # T-110 (D-130)
            WAREHOUSE_ITEM()]                                                       # T-091


def accountant_branch_tabs(loc):
    """T-077: the 4 sections the accountant sees of a branch (same pages as the owner's)."""
    c = loc.code
    return [(f"گزارش صندوق {loc.name}", reverse("branch:cash", args=[c]), ("branch:cash",)),
            ("کارت‌ها", reverse("finance:cards", args=[c]), ("finance:card",)),
            ("خرج‌کرد", reverse("branch:expense_list", args=[c]), ("branch:expense",)),
            ("طرف‌حساب‌ها", reverse("parties:suppliers", args=[c]), ("parties:",))]


def _messages_label(n):
    """T-093c: the OLD branch messages (T-009; look only) with the number the owner has not read yet."""
    return f"پیام‌های قدیمی شعب ({jalali.to_fa_digits(n)})" if n else "پیام‌های قدیمی شعب"


def clock(request):
    """Server time for the live clock in the top bar (Asia/Tehran, Jalali). The page shows this value at once
    and the script keeps it running from the server's time, so a wrong phone clock does not change it."""
    now = timezone.localtime()
    return {"clock_now_ms": int(now.timestamp() * 1000),
            # T-072 (owner): the header shows the date WITHOUT the year (and no clock any more)
            "clock_date": jalali.format_date(now.date(), with_weekday=True).rsplit(" ", 1)[0],
            "clock_time": jalali.to_fa_digits(now.strftime("%H:%M"))}


def warn_back(request):
    """T-111 (owner, request 38): after «باز کردن ثبت» the way back to that item of «ثبت با وجود هشدار», also after an edit or
    a void there. Cleared by that page and by the dashboard (owner.views.warnings_page, home.views.render_home)."""
    u, s = getattr(request, "user", None), getattr(request, "session", None)
    pk = s.get("warn_back") if s is not None and u is not None and u.is_authenticated and u.is_owner else None
    if not pk:
        return {}
    from apps.core import prewarn
    fresh = prewarn.unseen().filter(pk=pk).exists()
    return {"warn_back_url": reverse("owner:warnings") + ("" if fresh else "?seen=1") + f"#w-{pk}"}


def app_version(request):
    """T-039 (D-049): the version label («نسخه ۱.۶» since T-083) for the header badge and footer of every page."""
    from apps.core.version import app_version_label
    return {"app_version": app_version_label()}
