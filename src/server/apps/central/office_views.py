"""T-012 (owner 1405/09/23): the central manager's dashboard «داشبورد مرکزی».

One tab per branch, generated from the database (active branches with a dashboard) — never hard-coded. In each tab:
«ثبت فاکتور» (date, amount, optional number/note), the invoices the central office recorded with their status and
the branch's correction reason, and the invoices the branch recorded that wait for central confirmation.
(Superseded 1405/09/26 (2026-12-17), T-055 / D-042: «NO balance or debt is shown here».) The branch's debt to central
is shown read-only (amount + status, `services.balance`); its details and actions stay with the branch and the owner.
Layout is ready for a future warehouse tab (itemised invoices); no warehouse code exists."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.permissions import central_office_required
from apps.branch.forms import VoidForm
from apps.branch.services import BusinessError, edit_window_message
from apps.core import jalali
from apps.core.models import AuditLog, Location
from apps.core.money import format_amount
from apps.core.names import OWNER, named
from . import services
from .forms import CentralInvoiceForm, RejectForm
from .models import CentralInvoice, CentralInvoiceChange


def branches():
    return Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True, branch_ops_enabled=True).order_by("sort_order", "id")


def office_tab_items():
    """[(label, url, url-name prefix)] — one tab per branch (used by the nav for the central manager);
    T-049 (D-058): + «پرسنل مرکزی» (the central kitchen's staff, the shared personnel pages)."""
    items = [(f"شعبه {b.name}", reverse("office:branch", args=[b.code]), f"office:{b.code}") for b in branches()]
    kitchen = Location.objects.filter(kind=Location.Kind.KITCHEN, is_active=True).first()
    if kitchen is not None:
        items.append(("پرسنل مرکزی", reverse("personnel:list", args=[kitchen.code]), "personnel:"))
    items.append(("خرید مرکزی", reverse("office:purchases"), "office:purchase"))      # T-075 (owner)
    if kitchen is not None:                    # T-076 (D-096): Central's «قرض کالا» (goods only, never money)
        items.append(("قرض کالا", reverse("loans:place", args=[kitchen.code]), "loans:"))
    items.append(("انبار", reverse("warehouse:home"), "warehouse:"))         # T-091: «انبار» preview
    return items


def central_menu(warehouse=True):
    """T-099 (owner): the central manager's main menu — «شعبه‌ها، خرید، انبار، بیشتر» (url-name prefixes mark each).
    «پرسنل مرکزی» and «قرض کالا» moved to «بیشتر» (office:more); nothing removed."""
    items = [("شعبه‌ها", reverse("office:home"), ("office:home", "office:branch", "office:invoice", "office:change")),
             ("خرید", reverse("office:purchases"), ("office:purchase", "office:goods"))]
    if warehouse:
        items.append(("انبار", reverse("warehouse:home"), ("warehouse:",)))
    items.append(("بیشتر", reverse("office:more"), ("office:more", "personnel:", "loans:")))
    return items


def more_items():
    """T-099: the items of the central «بیشتر» page (they were menu items until T-099)."""
    kitchen = Location.objects.filter(kind=Location.Kind.KITCHEN, is_active=True).first()
    out = []
    if kitchen is not None:
        out.append(("پرسنل مرکزی", reverse("personnel:list", args=[kitchen.code])))
        out.append(("قرض کالا", reverse("loans:place", args=[kitchen.code])))
    return out


@central_office_required
def more(request):
    return render(request, "central/more.html", {"items": more_items()})


def _branch(code):
    return get_object_or_404(branches(), code=code)


def _url(loc):
    return reverse("office:branch", args=[loc.code])


@central_office_required
def home(request):
    first = branches().first()
    if first is None:
        return render(request, "core/not_ready.html")
    return redirect("office:branch", code=first.code)


# ------------------------------------------------------------------ T-092 (owner, D-108): «فروش به شعبه» (item invoice)

def sale_on():
    from apps.warehouse import parts
    return parts.is_on("sale")


def _form_groups(request, catalog):
    """T-093g: the group buttons of an item form (filter mode: they only filter the item lists of the page, so one
    invoice may hold items of several groups and nothing typed is lost). The groups of the items in `catalog`."""
    from apps.warehouse import groups
    from apps.warehouse.models import ItemGroup
    codes = {c.get("group") for c in catalog if c.get("group")}
    usable = [g for g in ItemGroup.objects.filter(code__in=codes).order_by("sort_order", "id")]
    chosen, usable = groups.choose(request, usable)
    return groups.bar(request, usable, chosen, mode="filter")


def _sale_ctx(request, *, inv=None, post=None, error=""):
    """The item form: catalog (price per kg / piece, pack, pack amount, purchase price — never the screw, yield,
    additives or overhead; this page is central side / owner only), rows, «شروع رسمی». A line the invoice already has
    keeps its own version's prices in the catalog, exactly as the server prices it (central.services.price_lines)."""
    from apps.warehouse import pricing
    from apps.warehouse.models import Item
    day = inv.invoice_date if inv else timezone.localdate()
    cat = {c["id"]: c for c in pricing.catalog(day, show_purchase=True)}
    rows = []
    if inv is not None:
        for l in inv.current_lines().select_related("version"):
            p = pricing.price_of(l.version, l.unit)
            cat[l.item_id] = {"id": l.item_id, "name": l.item.name, "unit": l.unit, "piece": l.unit == Item.Unit.PIECE,
                              "group": l.item.group_id,
                              "pack": str(l.pack_size.normalize()) if l.pack_size else "",
                              "unit_price": l.unit_price or "", "pack_amount": l.pack_amount or "",
                              "per_kg": p.per_kg or "",
                              "purchase": l.version.purchase_price if l.version and l.version.purchase_price is not None else ""}
            rows.append({"item": l.item_id, "packs": l.full_packs or "",
                         "partial": format(l.partial.normalize(), "f") if l.partial else ""})
    if post is not None:
        items, packs, parts_ = post.getlist("item"), post.getlist("packs"), post.getlist("partial")
        rows = [{"item": int(i) if (i or "").isdigit() else "", "packs": packs[n] if n < len(packs) else "",
                 "partial": parts_[n] if n < len(parts_) else ""} for n, i in enumerate(items)
                if (i or "").strip() or (n < len(packs) and packs[n].strip())]
    pre = request.GET.get("prefill", "") if (post is None and inv is None) else ""
    if pre.isdigit() and int(pre) in cat:        # T-095 part F: «احتمالاً باری ثبت نشده» → the form, prefilled (not saved)
        rows.insert(0, {"item": int(pre), "packs": "", "partial": ""})
    while len(rows) < 3:
        rows.append({"item": "", "packs": "", "partial": ""})
    from apps.warehouse.services import official_start
    return {"catalog": list(cat.values()), "rows": rows, "official": official_start(), "error": error,
            "gbar": _form_groups(request, cat.values()),
            "date": (post.get("invoice_date") if post is not None else None) or _pre_day(request, pre) or jalali.format_input(day),
            "typed": post.get("final_amount", "") if post is not None else (
                format_amount(inv.amount) if inv is not None and inv.amount_changed else ""),
            "ref": post.get("external_ref", "") if post is not None else (inv.external_ref if inv else ""),
            "note": post.get("note", "") if post is not None else (inv.note if inv else ""),
            "no_charge": (post.get("no_charge") == "1") if post is not None else bool(inv and inv.no_charge),
            "may_free": request.user.is_owner,
            # T-099 (owner): «امروز / دیروز / پریروز» write the day with one tap (a new invoice only)
            "day_chips": [] if inv is not None else [(l, jalali.format_input(timezone.localdate() - timezone.timedelta(days=n)))
                                                     for n, l in ((0, "امروز"), (1, "دیروز"), (2, "پریروز"))]}


def _pre_day(request, pre):
    """T-095: a prefilled late load carries its real day (the day the sales ran out), never a future one."""
    if not pre:
        return ""
    try:
        d = jalali.parse(request.GET.get("date", ""))
    except ValueError:
        return ""
    return jalali.format_input(min(d, timezone.localdate()))


def _sale_save(request, loc, inv=None, propose=False):
    """POST of the item form → (invoice / proposal, None) or (None, error message). One transaction in the service."""
    from apps.warehouse import pricing
    from apps.warehouse.forms import parse_sale_post
    try:
        day, lines, typed, ref, note = parse_sale_post(request.POST)
        if propose:
            return services.propose_item_change(request, inv, invoice_date=day, lines=lines, typed_amount=typed,
                                                external_ref=ref, note=note), None
        free = (request.POST.get("no_charge") == "1") if request.user.is_owner else None    # T-095: owner only
        return services.save_item_invoice(request, location=loc, invoice=inv, invoice_date=day, lines=lines,
                                          typed_amount=typed, external_ref=ref, note=note, no_charge=free), None
    except (BusinessError, pricing.LineError) as e:
        return None, str(e)


def _sale_message(inv, loc):
    extra = "" if inv.computed_amount == inv.amount else (
        f" (محاسبه‌شده {format_amount(inv.computed_amount)} ریال)" if inv.computed_amount is not None else " (مبلغ دستی)")
    tail = "و در حساب شعبه است." if inv.status == CentralInvoice.Status.CONFIRMED else f"و در انتظار تأیید شعبه {loc.name} است."
    return f"فاکتور کالا {format_amount(inv.amount)} ریال{extra} ثبت شد {tail}"


@central_office_required
def branch(request, code):
    loc = _branch(code)
    sale = sale_on()
    if request.method == "POST" and request.POST.get("form") == "items" and sale:
        inv, err = _sale_save(request, loc)
        if inv is not None:
            messages.success(request, _sale_message(inv, loc))
            return redirect(_url(loc))
        return _branch_page(request, loc, CentralInvoiceForm(initial={"invoice_date": timezone.localdate()}),
                            _sale_ctx(request, post=request.POST, error=err))
    if request.method == "POST" and not _plain_allowed(request.user):          # T-107b part 8 (D-127)
        raise PermissionDenied
    form = CentralInvoiceForm(request.POST or None, initial={"invoice_date": timezone.localdate()})
    if request.method == "POST" and form.is_valid():
        try:
            inv = services.save_central_invoice(request, location=loc, data=form.cleaned_data)
        except BusinessError as e:
            form.add_error("invoice_date" if "روز" in str(e) or "تاریخ" in str(e) else None, str(e))
        else:
            messages.success(request, f"فاکتور {format_amount(inv.amount)} ریال برای شعبه {loc.name} ثبت شد و در "
                                      f"انتظار تأیید شعبه است.")
            return redirect(_url(loc))
    return _branch_page(request, loc, form, _sale_ctx(request) if sale else None)


def _branch_page(request, loc, form, sale_ctx):
    from apps.core.deleted import hide_deleted      # T-092: an owner-deleted item invoice leaves every list
    own = hide_deleted(CentralInvoice.objects.filter(location=loc, created_side=CentralInvoice.Side.CENTRAL)).select_related("location", "created_by")[:50]
    for i in own:
        i.can_edit = services.can_modify(request.user, i) and i.status != CentralInvoice.Status.CONFIRMED
        i.can_propose = services.can_propose(request.user, i)               # T-066 (D-084)
        i.can_void = services.can_modify(request.user, i) and (request.user.is_owner or i.status != CentralInvoice.Status.CONFIRMED)
    # T-066 (D-084): confirmed invoices the BRANCH recorded — central may propose an edit too
    branch_made = list(CentralInvoice.objects.filter(location=loc, created_side=CentralInvoice.Side.BRANCH,
                                                     is_void=False, status=CentralInvoice.Status.CONFIRMED)
                       .select_related("location")[:30])
    for i in branch_made:
        i.can_propose = services.can_propose(request.user, i)
    mine = services.awaiting_changes(request.user, loc)
    others = [c for c in services.open_changes(loc) if c.pk not in {x.pk for x in mine}]
    services.with_proposed(mine + others, request.user)                    # T-092: proposed item lines
    return render(request, "central/office_branch.html", {
        "loc": loc, "form": form, "plain_ok": _plain_allowed(request.user), "own": own, "awaiting": services.awaiting(request.user, loc),
        "changes_mine": mine, "branch_made": branch_made,
        "changes_other": others,
        # T-055 (owner; D-042 «central manager MAY see branch debt to central», PILOT D2): read-only, the ONE balance
        "balance": services.balance(loc),
        "rows": list(reversed(services.ledger(loc))),                       # T-089: the shared timeline
        # T-050 (owner): ALL tabs incl. «پرسنل مرکزی» (it was filtered out, so the owner had no way to central staff here)
        # T-099: the central manager / partner pick the branch with one tap (the branch tabs only)
        "office_tabs": [{"label": l, "url": u, "active": u == _url(loc)} for l, u, _ in office_tab_items()
                        if request.user.is_owner or u.startswith("/central-office/") and l.startswith("شعبه")],
        "window_hint": edit_window_message(),
        "sale": sale_ctx, "sale_action": _url(loc),                      # T-092: «فروش به شعبه»
        "load_hints": _load_hints(loc) if sale_ctx is not None else []})


def _load_hints(loc):
    """T-095 (owner) part F: neutral «احتمالاً باری ثبت نشده» lines (warehouse.hints) — display only."""
    from apps.warehouse import hints
    try:
        return hints.for_branch(loc)
    except BusinessError:
        return []


def _invoice(code, pk):
    loc = _branch(code)
    return loc, get_object_or_404(CentralInvoice, pk=pk, location=loc)


@central_office_required
def invoice_edit(request, code, pk):
    loc, inv = _invoice(code, pk)
    # T-066 (D-084): a CONFIRMED invoice (recorded by either side) gets a «پیشنهاد اصلاح» the branch approves; it keeps
    # counting with its confirmed values meanwhile. A pending / needs-correction one is edited as before (own only).
    propose = inv.status == CentralInvoice.Status.CONFIRMED and not request.user.is_owner
    if propose and not services.can_propose(request.user, inv):
        messages.error(request, "این فاکتور قابل پیشنهاد اصلاح نیست (باطل‌شده یا خارج از بازه‌ی مجاز).")
        return redirect(_url(loc))
    own_side = inv.created_side == CentralInvoice.Side.CENTRAL or (request.user.is_owner and inv.is_items)   # T-092
    if not propose and (not own_side or not services.can_modify(request.user, inv)):
        messages.error(request, "این فاکتور قابل اصلاح نیست (باطل‌شده، ثبت‌شده توسط شعبه، یا خارج از بازه‌ی مجاز).")
        return redirect(_url(loc))
    if inv.is_items:                             # T-092 (D-108): lines + amount together, never the amount alone
        return _item_edit(request, loc, inv, propose)
    form = CentralInvoiceForm(request.POST or None, initial={k: getattr(inv, k) for k in services.CENTRAL_INVOICE_FIELDS})
    if request.method == "POST" and form.is_valid():
        try:
            if propose:
                data = {k: form.cleaned_data[k] for k in services.CENTRAL_INVOICE_FIELDS}
                if inv.created_side == CentralInvoice.Side.CENTRAL:      # its description follows the number
                    data["description"] = services.central_description(data)
                services.propose_change(request, inv, data)
            else:
                services.save_central_invoice(request, location=loc, invoice=inv, data=form.cleaned_data)
        except BusinessError as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, "پیشنهاد اصلاح ثبت شد؛ تا تأیید شعبه، فاکتور با مبلغ قبلی حساب می‌شود." if propose
                             else "فاکتور اصلاح شد و دوباره در انتظار تأیید شعبه است (نسخه‌ی قبلی در سوابق ماند).")
            return redirect(_url(loc))
    history = AuditLog.objects.filter(object_type="CentralInvoice", object_id=str(inv.pk)).select_related("actor")
    return render(request, "central/office_form.html", {
        "form": form, "title": f"{'پیشنهاد اصلاح' if propose else 'اصلاح'} فاکتور مرکزی — شعبه {loc.name}",
        "back_url": _url(loc), "inv": inv, "history": history, "propose": propose})


def _item_edit(request, loc, inv, propose):
    if not sale_on():
        messages.error(request, "«فروش به شعبه» هنوز روشن نشده است.")
        return redirect(_url(loc))
    err = ""
    if request.method == "POST":
        obj, err = _sale_save(request, loc, inv, propose=propose)
        if obj is not None:
            messages.success(request, "پیشنهاد اصلاح ثبت شد؛ تا تأیید شعبه، فاکتور با مقدار قبلی حساب می‌شود." if propose
                             else _sale_message(obj, loc))
            return redirect(_url(loc))
    history = AuditLog.objects.filter(object_type="CentralInvoice", object_id=str(inv.pk)).select_related("actor")
    return render(request, "central/office_item_form.html", {
        "title": f"{'پیشنهاد اصلاح' if propose else 'اصلاح'} فاکتور کالا — شعبه {loc.name}", "back_url": _url(loc),
        "inv": inv, "propose": propose, "history": history, "loc": loc,
        "sale": _sale_ctx(request, inv=inv, post=request.POST if request.method == "POST" else None, error=err),
        "sale_action": reverse("office:invoice_edit", args=[loc.code, inv.pk])})


@central_office_required
@require_POST
def change_approve(request, code, pk):
    """T-066 (D-084): central approves the branch's proposed edit of a confirmed invoice."""
    loc = _branch(code)
    ch = get_object_or_404(CentralInvoiceChange, pk=pk, invoice__location=loc)
    try:
        inv = services.approve_change(request, ch)
    except BusinessError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, "ابطال فاکتور تأیید شد (حذف نشده و در سوابق می‌ماند)." if inv.is_void else
                         f"اصلاح فاکتور تأیید شد؛ مبلغ اکنون {format_amount(inv.amount)} ریال است.")
    return redirect(_url(loc))


@central_office_required
def change_reject(request, code, pk):
    loc = _branch(code)
    ch = get_object_or_404(CentralInvoiceChange, pk=pk, invoice__location=loc)
    form = RejectForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.reject_change(request, ch, form.cleaned_data["reason"])
        except BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "پیشنهاد اصلاح شعبه رد شد؛ فاکتور همان‌طور که بود ماند.")
        return redirect(_url(loc))
    return render(request, "branch/void_confirm.html", {
        "form": form, "title": "رد پیشنهاد اصلاح فاکتور", "back_url": _url(loc),
        "what": f"شعبه {loc.name} — " + (f"ابطال {format_amount(ch.invoice.amount)} ریال" if ch.is_void_request
                                         else f"{format_amount(ch.invoice.amount)} ← {format_amount(ch.amount)} ریال")})


@central_office_required
def invoice_void(request, code, pk):
    loc, inv = _invoice(code, pk)
    # T-066 (owner, D-084 extended): a CONFIRMED invoice (either side's) gets a void REQUEST the branch approves
    propose = inv.status == CentralInvoice.Status.CONFIRMED and not request.user.is_owner and not inv.is_void
    form = VoidForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            if propose:
                services.propose_void(request, inv, form.cleaned_data["reason"])
            else:
                if inv.created_side != CentralInvoice.Side.CENTRAL and not request.user.is_owner:
                    raise BusinessError("فاکتوری را که شعبه ثبت کرده فقط خود شعبه باطل می‌کند.")
                services.void_invoice(request, inv, form.cleaned_data["reason"])
        except BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "پیشنهاد ابطال ثبت شد؛ تا تأیید شعبه، فاکتور در مانده حساب می‌شود." if propose
                             else "فاکتور باطل شد (حذف نشده و در سوابق باقی می‌ماند).")
        return redirect(_url(loc))
    return render(request, "branch/void_confirm.html", {
        "form": form, "title": "پیشنهاد ابطال فاکتور مرکزی" if propose else "ابطال فاکتور مرکزی", "back_url": _url(loc),
        "what": f"شعبه {loc.name} — {format_amount(inv.amount)} ریال — {jalali.format_date(inv.invoice_date)}"})


@central_office_required
@require_POST
def invoice_confirm(request, code, pk):
    """Reverse direction: an invoice recorded by the BRANCH waits for central confirmation."""
    loc, inv = _invoice(code, pk)
    try:
        services.confirm_invoice(request, inv)
    except BusinessError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, "فاکتور ثبت‌شده‌ی شعبه تأیید شد.")
    return redirect(_url(loc))


@central_office_required
def invoice_reject(request, code, pk):
    loc, inv = _invoice(code, pk)
    form = RejectForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.reject_invoice(request, inv, form.cleaned_data["reason"])
        except BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "درخواست اصلاح برای شعبه ثبت شد.")
        return redirect(_url(loc))
    return render(request, "branch/void_confirm.html", {
        "form": form, "title": "درخواست اصلاح فاکتور ثبت‌شده‌ی شعبه", "back_url": _url(loc),
        "what": f"شعبه {loc.name} — {format_amount(inv.amount)} ریال — {jalali.format_date(inv.invoice_date)}"})


# ------------------------------------------------------------------ T-075: central purchase invoices

def _purchase_save(request, form, entry=None):
    """Shared POST handling of the purchase form: similar-invoice warning (never blocks), then ONE save through the
    single record the owner also uses (parties.services.save_entry, CounterpartyEntry INVOICE on the central
    account). Returns (entry or None, warning message)."""
    from apps.parties import services as parties
    from apps.parties.models import CounterpartyEntry
    d = form.cleaned_data
    acc = entry.account if entry is not None else d["account"]
    if not request.POST.get("confirm_similar") and not (entry is None and parties.already_saved(d.get("client_token"))):
        msg = parties.similar_purchase_message(
            parties.similar_purchases(acc, d["entry_date"], d["amount"], exclude_pk=entry.pk if entry else None),
            d["entry_date"])
        if msg:
            return None, msg
    try:
        e = parties.save_entry(request, acc=acc, entry=entry, kind=CounterpartyEntry.Kind.INVOICE,
                               entry_date=d["entry_date"], amount=d["amount"],
                               description=entry.description if entry else "فاکتور خرید مرکزی",
                               client_token=(d.get("client_token") or None) if entry is None else None)
    except BusinessError as err:
        form.add_error(None, str(err))
        return None, ""
    return e, ""


def _purchase_page(request, template, **ctx):
    from apps.parties import services as parties
    return render(request, template, {**ctx, "window_hint": edit_window_message(),
                                      "supplier_debts": parties.central_supplier_debts(timezone.localdate())})


def _plain_allowed(user):
    """T-107b part 8 (D-127): a NEW «فاکتور بدون کالا» — the owner only (services.can_record_plain). Only while the item
    forms of the warehouse are switched OFF the central manager keeps the plain form (it is the only one then); a partner
    never has it (T-107c, D-128). Invoices already recorded stay visible, counted and editable as before."""
    return services.can_record_plain(user) or (user.is_central_manager and not sale_on())


@central_office_required
def purchase_amount(request):
    """T-099 (owner): «فاکتور بدون کالا» on its own page (the T-075 form, the same one save, unchanged). T-107b: owner."""
    if not request.user.is_owner:
        raise PermissionDenied
    import uuid
    from apps.parties import services as parties
    from apps.parties.forms import CentralPurchaseForm
    form = CentralPurchaseForm(request.POST or None, accounts=parties.central_purchase_accounts(),
                               initial={"entry_date": timezone.localdate(), "client_token": uuid.uuid4().hex})
    similar_msg = ""
    if request.method == "POST" and form.is_valid():
        e, similar_msg = _purchase_save(request, form)
        if e is not None:
            messages.success(request, f"فاکتور خرید {format_amount(e.amount)} ریال از «{e.account.counterparty.name}» "
                                      f"({jalali.format_date(e.entry_date)}) ثبت شد؛ بدهی مرکزی به او همین مقدار زیاد شد.")
            return redirect("office:purchases")
    return _purchase_page(request, "central/purchase_amount.html", form=form, similar_msg=similar_msg)


@central_office_required
def purchase_return(request):
    """T-099 (owner): «برگشت به تأمین‌کننده» — ONE page (the T-088 / T-093b «مرجوعی بار», the same one save)."""
    from apps.parties import services as parties
    ret_form = _return_form(request, parties, request.POST if request.method == "POST" else None)
    if request.method == "POST" and ret_form.is_valid():
        e = _return_save(request, ret_form)
        if e is not None:
            messages.success(request, f"برگشت {format_amount(e.amount)} ریال به «{e.account.counterparty.name}» "
                                      f"({jalali.format_date(e.entry_date)}) ثبت شد؛ بدهی مرکزی به او همین مقدار کم شد "
                                      f"(پرداخت نیست؛ کارت و صندوق تغییری نکرد)."
                                      + (f" «{e.stock_item.name}» از موجودی کم شد." if e.stock_qty else
                                         f" تعداد «{e.stock_item.name}» معلوم نشد؛ موجودی آن تا شمارش بعدی «ناقص» است."
                                         if e.stock_item_id else ""))
            return redirect("office:purchases")
    return _purchase_page(request, "central/purchase_return.html", ret_form=ret_form)


@central_office_required
def purchases(request):
    """T-075 (owner): «خرید مرکزی» — the central manager records an incoming purchase invoice: ONLY a central supplier,
    the invoice date and the amount. Saved = central's debt to that supplier + amount, once (the one account
    calculation). Same record as the owner's central «+ فاکتور». Owner answer T-075 (D-094): the page also shows
    central's debt to each central supplier, VIEW ONLY — the same function and list as the owner dashboard
    (parties.services.central_supplier_debts). Branch managers never reach this page (central_office_required → 404)."""
    import uuid
    from apps.parties import services as parties
    from apps.parties.forms import CentralPurchaseForm
    is_return_post = request.method == "POST" and request.POST.get("form") == "return"
    is_goods_post = request.method == "POST" and request.POST.get("form") == "goods"     # T-093a «ثبت خرید»
    if request.method == "POST" and not is_goods_post:      # T-099: the two other forms have their own pages (one save)
        return purchase_return(request) if is_return_post else purchase_amount(request)
    goods_ctx = None
    if is_goods_post:
        saved, goods_ctx = _goods_post(request)
        if saved is not None:
            _goods_saved_message(request, saved)
            return redirect("office:purchases")
    form = CentralPurchaseForm(None if (is_return_post or is_goods_post) else (request.POST or None),
                               accounts=parties.central_purchase_accounts(),
                               initial={"entry_date": timezone.localdate(), "client_token": uuid.uuid4().hex})
    ret_form = _return_form(request, parties, None if not is_return_post else request.POST)
    if is_return_post and ret_form.is_valid():
        e = _return_save(request, ret_form)
        if e is not None:
            messages.success(request, f"مرجوعی بار {format_amount(e.amount)} ریال به «{e.account.counterparty.name}» "
                                      f"({jalali.format_date(e.entry_date)}) ثبت شد؛ بدهی مرکزی به او همین مقدار کم شد "
                                      f"(پرداخت نیست؛ کارت و صندوق تغییری نکرد)."
                                      + (f" «{e.stock_item.name}» از موجودی سردخانه هم کم شد." if e.stock_qty else
                                         f" تعداد «{e.stock_item.name}» معلوم نشد؛ موجودی آن تا شمارش بعدی «ناقص» است."
                                         if e.stock_item_id else ""))
            return redirect("office:purchases")
    similar_msg = ""
    if request.method == "POST" and not is_return_post and not is_goods_post and form.is_valid():
        e, similar_msg = _purchase_save(request, form)
        if e is not None:
            messages.success(request, f"فاکتور خرید {format_amount(e.amount)} ریال از «{e.account.counterparty.name}» "
                                      f"({jalali.format_date(e.entry_date)}) ثبت شد؛ بدهی مرکزی به او همین مقدار زیاد شد.")
            return redirect("office:purchases")
    rows = list(parties.central_purchases())
    from apps.warehouse.models import Purchase
    goods = dict(Purchase.objects.filter(entry__in=[r.pk for r in rows]).values_list("entry_id", "pk"))
    for r in rows:
        r.can_edit = not r.is_void and parties.can_write_central_purchase(request.user, r)
        r.goods_id = goods.get(r.pk)
    from apps.parties import soft
    sees_soft = request.user.is_owner or request.user.is_partner        # T-107b (D-127): never the central manager
    soft_rows = soft.recent_central() if sees_soft else []
    for r in soft_rows:
        r.can_void = soft.can_void(request.user, r)
    today = timezone.localdate()
    return render(request, "central/purchases.html", {
        "g": goods_ctx or _goods_ctx(request),
        "amount_open": request.method == "POST" and not is_return_post and not is_goods_post,
        "form": form, "ret_form": ret_form, "ret_open": is_return_post,
        "rows": rows, "similar_msg": similar_msg, "window_hint": edit_window_message(),
        "supplier_debts": parties.central_supplier_debts(today), "day": today,
        "soft_settle": sees_soft, "soft_rows": soft_rows,
        "office_tabs": [{"label": l, "url": u, "active": u == reverse("office:purchases")} for l, u, _ in office_tab_items()]})


def _soft_only(request):
    if not (request.user.is_owner or request.user.is_partner):
        raise PermissionDenied


@central_office_required
def soft_settle(request, pk):
    """T-107b part 5 (D-127): a CENTRAL counterparty — owner and partners only."""
    from apps.parties.models import PartyAccount
    from apps.parties.views import soft_page
    _soft_only(request)
    acc = get_object_or_404(PartyAccount.objects.select_related("counterparty", "location"), pk=pk, location__isnull=True)
    return soft_page(request, acc, reverse("office:purchases") + "#supplier-debts")


@central_office_required
def soft_void(request, pk):
    from apps.branch.forms import VoidForm
    from apps.parties import services as parties
    from apps.parties.models import CounterpartyEntry
    _soft_only(request)
    e = get_object_or_404(CounterpartyEntry, pk=pk, soft=True, account__location__isnull=True)
    form, back = VoidForm(request.POST or None), reverse("office:purchases") + "#supplier-debts"
    if request.method == "POST" and form.is_valid():
        try:
            parties.void_entry(request, e, form.cleaned_data["reason"])
        except BusinessError as err:
            messages.error(request, str(err))
        else:
            messages.success(request, "تسویه نرم باطل شد؛ مانده به حالت قبل برگشت.")
        return redirect(back)
    return render(request, "branch/void_confirm.html", {
        "form": form, "title": "ابطال تسویه نرم", "back_url": back,
        "what": f"{e.account} — {format_amount(e.amount)} ریال — {jalali.format_date(e.entry_date)}"})


def _return_form(request, parties, data, entry=None):
    """T-088: the «مرجوعی بار» form (new: every active central supplier; edit: the supplier is fixed)."""
    import uuid
    from apps.parties.forms import SupplierReturnForm
    from apps.parties.models import PartyAccount
    from apps.warehouse.models import Item                    # T-093b: optional item of the return (never an additive)
    items = Item.objects.filter(is_active=True, group__is_active=True).exclude(group=Item.Group.ADDITIVE)   # T-093g
    if entry is None:
        return SupplierReturnForm(data, accounts=parties.central_purchase_accounts(), deliveries=parties.return_deliveries(),
                                  items=items.order_by("sort_order", "id"),
                                  initial={"entry_date": timezone.localdate(), "client_token": uuid.uuid4().hex},
                                  prefix="ret")
    deliveries = parties.return_deliveries().model.objects.filter(
        account=entry.account, kind=entry.Kind.INVOICE, is_void=False).select_related("account__counterparty")
    if entry.return_of_id:
        deliveries = deliveries | entry.__class__.objects.filter(pk=entry.return_of_id)
    if entry.stock_item_id:
        items = items | Item.objects.filter(pk=entry.stock_item_id)
    form = SupplierReturnForm(data, accounts=PartyAccount.objects.filter(pk=entry.account_id),
                              items=items.order_by("sort_order", "id"),
                              deliveries=deliveries.order_by("-entry_date", "-id"), prefix="ret",
                              initial={"account": entry.account_id, "entry_date": entry.entry_date,
                                       "return_of": entry.return_of_id, "description": entry.description,
                                       "weight_kg": entry.weight_kg, "unit_price": entry.unit_price,
                                       "count": int(entry.stock_qty) if entry.weight_kg is None and entry.stock_qty else None,
                                       "amount": None if _is_product(entry) else entry.amount,
                                       "stock_item": entry.stock_item_id})
    form.fields["account"].disabled = True          # another supplier = void and record again
    return form


def _is_product(entry):
    """The saved total is exactly weight / count × unit price (then the «agreed amount» box stays empty when editing)."""
    from apps.warehouse import returns
    return entry.amount == returns.total(entry.weight_kg if entry.weight_kg is not None else entry.stock_qty, entry.unit_price)


@central_office_required
def return_price(request):
    """T-107b part 7 — GET: the starting unit price of a return to a supplier (last purchase from that supplier, else the
    last purchase of the item, with its date and supplier) and the total of what is typed. Nothing is saved."""
    from apps.core.money import parse_amount
    from apps.parties import services as parties
    from apps.warehouse import pricing, returns
    from apps.warehouse.models import Item
    g = request.GET
    item = Item.objects.filter(pk=int(g["item"])).first() if (g.get("item") or "").isdigit() else None
    acc = parties.central_purchase_accounts().filter(pk=int(g["account"])).first() if (g.get("account") or "").isdigit() else None
    try:
        day = jalali.parse(g.get("date") or "")
    except ValueError:
        day = timezone.localdate()
    out = {"counted": bool(item and returns.by_count(item)), "price": None, "from": "", "total": None}
    f = returns.supplier_price(item, acc, day)
    if f is not None:
        out["price"] = f.price
        out["from"] = (f"آخرین خرید از همین تأمین‌کننده: {jalali.format_date(f.day)}" if f.own else
                       f"از این تأمین‌کننده خریدی نیست؛ آخرین خرید: «{f.supplier}»، {jalali.format_date(f.day)}")
    elif item is not None:
        out["from"] = "خرید قبلی ندارد؛ قیمت را بنویسید."
    try:
        qty = pricing.parse_qty(g.get("qty"), whole=out["counted"])
        out["total"] = returns.total(qty, parse_amount(g["price"])) if (g.get("price") or "").strip() else None
    except (ValueError, pricing.LineError):
        pass
    r = JsonResponse(out)
    r["Cache-Control"] = "no-store"
    return r


@central_office_required
def prices(request):
    """T-107b part 8 (D-127): the last purchase price of every supplier of ONE item side by side, cheapest first. Read only."""
    from apps.warehouse import returns
    items = returns.compared_items()
    pk = request.GET.get("item", "")
    item = next((i for i in items if str(i.pk) == pk), items[0] if items else None)
    return render(request, "central/prices.html", {
        "items": items, "item": item, "rows": returns.compare(item, timezone.localdate()) if item else []})


def _return_save(request, form, entry=None):
    """T-088: ONE save through parties.services.save_entry (kind SUPPLIER_RETURN on the central account)."""
    from apps.parties import services as parties
    from apps.parties.models import CounterpartyEntry
    d = form.cleaned_data
    try:
        return parties.save_entry(request, acc=entry.account if entry is not None else d["account"], entry=entry,
                                  kind=CounterpartyEntry.Kind.SUPPLIER_RETURN, entry_date=d["entry_date"],
                                  amount=d["amount"], description=d.get("description") or "",
                                  weight_kg=d.get("weight_kg"), return_of=d.get("return_of"),
                                  stock_item=d.get("stock_item"), count=d.get("count"), unit_price=d.get("unit_price"),
                                  client_token=(d.get("client_token") or None) if entry is None else None)
    except BusinessError as err:
        form.add_error(None, str(err))
        return None


def _purchase(request, pk):
    from apps.parties import services as parties
    from apps.parties.models import CounterpartyEntry
    e = get_object_or_404(CounterpartyEntry.objects.select_related("account__counterparty", "created_by"), pk=pk,
                          account__location__isnull=True, kind__in=parties.CENTRAL_WRITE_KINDS)
    if e.is_void or not parties.can_write_central_purchase(request.user, e):
        raise BusinessError(named("این مورد قابل اصلاح یا ابطال نیست (باطل‌شده، ثبت مالک، یا خارج از بازه‌ی مجاز)."))
    return e


@central_office_required
def purchase_edit(request, pk):
    from apps.parties import services as parties
    from apps.parties.forms import CentralPurchaseForm
    try:
        e = _purchase(request, pk)
    except BusinessError as err:
        messages.error(request, str(err))
        return redirect("office:purchases")
    if parties.is_goods_entry(e):                    # T-093a: a goods purchase has its own page
        return redirect("office:goods_edit", e.goods.pk)
    if e.is_return:                                  # T-088: «مرجوعی بار» — same edit rules, its own form
        form = _return_form(request, parties, request.POST or None, entry=e)
        if request.method == "POST" and form.is_valid() and _return_save(request, form, entry=e) is not None:
            messages.success(request, "مرجوعی بار اصلاح شد؛ بدهی مرکزی به همان اندازه اصلاح شد (مقدار قبلی در سوابق ماند).")
            return redirect("office:purchases")
        history = AuditLog.objects.filter(object_type="CounterpartyEntry", object_id=str(e.pk)).select_related("actor")
        return render(request, "central/purchase_form.html", {
            "form": form, "title": f"اصلاح مرجوعی بار — {e.account.counterparty.name}",
            "back_url": reverse("office:purchases"), "history": history, "similar_msg": "", "is_return": True})
    form = CentralPurchaseForm(request.POST or None, accounts=e.account.__class__.objects.filter(pk=e.account_id),
                               initial={"account": e.account_id, "entry_date": e.entry_date, "amount": e.amount})
    form.fields["account"].disabled = True          # the supplier is fixed; another supplier = void and record again
    similar_msg = ""
    if request.method == "POST" and form.is_valid():
        saved, similar_msg = _purchase_save(request, form, entry=e)
        if saved is not None:
            messages.success(request, "فاکتور خرید اصلاح شد؛ بدهی مرکزی به همان اندازه اصلاح شد (مقدار قبلی در سوابق ماند).")
            return redirect("office:purchases")
    history = AuditLog.objects.filter(object_type="CounterpartyEntry", object_id=str(e.pk)).select_related("actor")
    return render(request, "central/purchase_form.html", {
        "form": form, "title": f"اصلاح فاکتور خرید — {e.account.counterparty.name}", "back_url": reverse("office:purchases"),
        "history": history, "similar_msg": similar_msg})


@central_office_required
def purchase_void(request, pk):
    from apps.parties import services as parties
    try:
        e = _purchase(request, pk)
    except BusinessError as err:
        messages.error(request, str(err))
        return redirect("office:purchases")
    if parties.is_goods_entry(e):                    # T-093a
        return redirect("office:goods_void", e.goods.pk)
    form = VoidForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            parties.void_entry(request, e, form.cleaned_data["reason"])
        except BusinessError as err:
            messages.error(request, str(err))
        else:
            messages.success(request, "مرجوعی بار باطل شد؛ بدهی مرکزی به همان اندازه برگشت (سابقه باقی است)." if e.is_return
                             else "فاکتور خرید باطل شد؛ بدهی مرکزی به همان اندازه کم شد (سابقه باقی است).")
        return redirect("office:purchases")
    return render(request, "branch/void_confirm.html", {
        "form": form, "title": "ابطال مرجوعی بار" if e.is_return else "ابطال فاکتور خرید مرکزی",
        "back_url": reverse("office:purchases"),
        "what": f"{e.account.counterparty.name} — {format_amount(e.amount)} ریال — {jalali.format_date(e.entry_date)}"})


# ------------------------------------------------------------------ T-093a (owner): «ثبت خرید» — central purchases by item

def _goods_rows_from_post(post):
    from apps.warehouse.forms import ROW_KEYS
    cols = {k: post.getlist(k) for k in ROW_KEYS}
    n = max([len(v) for v in cols.values()] + [0])
    rows = [{k[2:]: (cols[k][i] if i < len(cols[k]) else "") for k in ROW_KEYS} for i in range(n)]
    return [r for r in rows if any((v or "").strip() for v in r.values())]


def _q(x):
    return "" if x is None else format(x.normalize(), "f")


def _goods_rows_from_purchase(p):
    rows = []
    lines = list(p.current_lines())
    children = {l.parent_id: l for l in lines if l.parent_id}
    for l in lines:
        if l.parent_id:
            continue
        ch = children.get(l.pk)
        rows.append({
            # T-105: a package line comes back as packages (never qty together with a per-package price)
            "item": str(l.item_id) if l.item_id else "new", "name": l.typed_name, "qty": "" if l.pack_content else _q(l.qty),
            "price": str(l.price) if l.price_kind == "typed" else "", "second": _q(ch.qty) if ch else "",
            "rfull": str(l.real_full_packs) if l.is_corrected and l.real_full_packs is not None else "",
            "rpart": _q(l.real_partial) if l.is_corrected else "",
            "srfull": str(ch.real_full_packs) if ch and ch.is_corrected and ch.real_full_packs is not None else "",
            "srpart": _q(ch.real_partial) if ch and ch.is_corrected else "",
            # T-105: a package line comes back with ITS content, packages and loose units (price = per package)
            "packs": str(l.packs) if l.pack_content and l.packs is not None else "",
            "content": _q(l.pack_content) if l.pack_content else "",
            "loose": _q(l.loose) if l.pack_content and l.loose else ""})
    return rows


def _goods_ctx(request, *, purchase=None, post=None, error="", locks=None, similar=""):
    import uuid
    from apps.parties import services as parties
    from apps.warehouse import purchases as wp
    if post is not None:
        rows = _goods_rows_from_post(post)
        date, acc, ref = post.get("purchase_date", ""), post.get("account", ""), post.get("external_ref", "")
        token, message = post.get("client_token") or uuid.uuid4().hex, post.get("message", "")
    elif purchase is not None:
        rows = _goods_rows_from_purchase(purchase)
        date, acc, ref = jalali.format_input(purchase.entry.entry_date), str(purchase.entry.account_id), purchase.entry.external_ref
        token, message = "", ""
    else:
        rows, date, acc, ref, token, message = [], jalali.format_input(timezone.localdate()), "", "", uuid.uuid4().hex, ""
    try:
        day = jalali.parse(date)
    except ValueError:
        day = timezone.localdate()
    blank = {"item": "", "name": "", "qty": "", "price": "", "second": "", "rfull": "", "rpart": "", "srfull": "", "srpart": "",
             "packs": "", "content": "", "loose": ""}
    rows = rows + [dict(blank) for _ in range(max(3 - len(rows), 1))]
    catalog = wp.form_catalog(day)
    # T-099 (owner): the supplier chips — the most used (last 60 days) first
    from django.db.models import Count
    from apps.parties.models import CounterpartyEntry
    used = dict(CounterpartyEntry.objects.filter(account__location__isnull=True, is_void=False,
                                                 entry_date__gte=day - timezone.timedelta(days=60))
                .values("account").annotate(n=Count("id")).values_list("account", "n"))
    accounts = sorted(parties.central_purchase_accounts(), key=lambda a: -used.get(a.pk, 0))
    return {"date": date, "account": acc, "ref": ref, "token": token, "message": message, "rows": rows,
            "catalog": catalog, "gbar": _form_groups(request, catalog), "accounts": accounts,
            "error": error, "locks": locks or [], "similar": similar, "purchase": purchase,
            "calc_url": reverse("office:goods_calc"), "is_owner": request.user.is_owner,
            "day_chips": [] if purchase is not None else [      # T-099: «امروز / دیروز» with one tap
                (l, jalali.format_input(timezone.localdate() - timezone.timedelta(days=n))) for n, l in ((0, "امروز"), (1, "دیروز"))]}


def _goods_post(request, purchase=None):
    """Shared POST of «ثبت خرید» (new / edit). Returns (saved purchase or draft, ctx). Actions: save (default),
    send (to the owner, after the 25 % lock refused the save)."""
    from apps.parties import services as parties
    from apps.parties.models import PartyAccount
    from apps.warehouse import pricing, purchases as wp
    from apps.warehouse.forms import parse_purchase_post
    post = request.POST
    try:
        day, acc_id, rows, ref, message = parse_purchase_post(post, need_account=purchase is None)
    except pricing.LineError as e:
        return None, _goods_ctx(request, purchase=purchase, post=post, error=str(e))
    acc = purchase.entry.account if purchase is not None else (
        parties.central_purchase_accounts().filter(pk=acc_id).first() if acc_id else None)
    if acc is None:
        return None, _goods_ctx(request, purchase=purchase, post=post, error="تأمین‌کننده را از فهرست انتخاب کنید.")
    token = (post.get("client_token") or None) if purchase is None else None
    try:
        if post.get("action") == "send":
            return wp.send_to_owner(request, account=acc, day=day, rows=rows, external_ref=ref, message=message,
                                    edit_of=purchase, client_token=token), None
        if purchase is None and not post.get("confirm_similar") and not parties.already_saved(token):
            planned, errors, locks = wp.plan(day, rows, user=request.user)
            total = wp.total_of(planned) if not errors and not locks else None
            if total:
                msg = parties.similar_purchase_message(parties.similar_purchases(acc, day, total), day)
                if msg:
                    return None, _goods_ctx(request, post=post, similar=msg)
        return wp.save_purchase(request, account=acc, purchase=purchase, day=day, rows=rows, external_ref=ref,
                                client_token=token), None
    except wp.PriceLocked as e:
        return None, _goods_ctx(request, purchase=purchase, post=post, locks=e.lock_messages)
    except BusinessError as e:
        return None, _goods_ctx(request, purchase=purchase, post=post, error=str(e))


def _goods_saved_message(request, obj, edited=False):
    from apps.warehouse.models import PurchaseDraft
    if isinstance(obj, PurchaseDraft):
        messages.warning(request, f"برای {OWNER} فرستاده شد. تا {OWNER} تأیید نکند، این خرید در بدهی و موجودی حساب نمی‌شود.")
        return
    e = obj.entry
    messages.success(request, (f"خرید اصلاح شد: {format_amount(e.amount)} ریال؛ بدهی مرکزی به «{e.account.counterparty.name}» "
                               f"همراه با کالاها اصلاح شد (مقدار قبلی در سوابق ماند).") if edited else
                     (f"خرید {format_amount(e.amount)} ریال از «{e.account.counterparty.name}» ({jalali.format_date(e.entry_date)}) "
                      f"ثبت شد؛ بدهی مرکزی به او همین مقدار زیاد شد. هیچ پرداختی ثبت نشد."))
    if any(l.lock_warned for l in obj.current_lines()):          # T-094 pilot: saved, never waits
        messages.warning(request, f"قیمت یکی از کالاها بیش از ۲۵٪ با قیمت قبلی فرق دارد؛ خرید ثبت شد و {OWNER} آن را می‌بیند.")
    if any(l.owner_price_missing for l in obj.current_lines()):
        messages.warning(request, f"قیمت ثابت یکی از کالاها را {OWNER} هنوز تعیین نکرده؛ قیمت تایپ‌شده ثبت شد و {OWNER} آن را می‌بیند.")


def _goods_purchase(request, pk):
    from apps.warehouse import purchases as wp
    from apps.warehouse.models import Purchase
    p = get_object_or_404(Purchase.objects.select_related("entry__account__counterparty", "entry__created_by"), pk=pk)
    if p.entry.is_void or not wp.can_write(request.user, p):
        raise BusinessError(named("این خرید قابل اصلاح یا ابطال نیست (باطل‌شده، ثبت مالک، یا خارج از بازه‌ی مجاز)."))
    return p


@central_office_required
def goods_edit(request, pk):
    """T-093a: correct a goods purchase — rows and the ONE supplier invoice together. The central side: its own, in
    the window; the owner: any day. The edit log is shown to the owner only."""
    try:
        p = _goods_purchase(request, pk)
    except BusinessError as err:
        messages.error(request, str(err))
        return redirect("office:purchases")
    ctx = None
    if request.method == "POST":
        saved, ctx = _goods_post(request, purchase=p)
        if saved is not None:
            _goods_saved_message(request, saved, edited=True)
            return redirect("office:purchases")
    history = (AuditLog.objects.filter(object_type__in=["Purchase", "CounterpartyEntry"],
                                       object_id__in=[str(p.pk), str(p.entry_id)]).select_related("actor")
               .order_by("-id")) if request.user.is_owner else []
    return render(request, "central/goods_edit.html", {
        "g": ctx or _goods_ctx(request, purchase=p), "p": p, "history": history,
        "back_url": reverse("office:purchases"), "window_hint": edit_window_message()})


@central_office_required
def goods_void(request, pk):
    from apps.warehouse import purchases as wp
    try:
        p = _goods_purchase(request, pk)
    except BusinessError as err:
        messages.error(request, str(err))
        return redirect("office:purchases")
    form = VoidForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            wp.void_purchase(request, p, form.cleaned_data["reason"])
        except BusinessError as err:
            messages.error(request, str(err))
        else:
            messages.success(request, "خرید باطل شد؛ کالاها و بدهی مرکزی با هم برگشت (سابقه باقی است).")
        return redirect("office:purchases")
    return render(request, "branch/void_confirm.html", {
        "form": form, "title": "ابطال خرید کالا", "back_url": reverse("office:purchases"),
        "what": f"{p.entry.account.counterparty.name} — {format_amount(p.entry.amount)} ریال — {jalali.format_date(p.entry.entry_date)}"})


@central_office_required
def goods_calc(request):
    """T-093a: the live numbers of «ثبت خرید» (GET, read only): warehouse.purchases.preview_json — the SAME plan() as
    the save. Never the yield or any additive data."""
    from django.http import JsonResponse
    from apps.warehouse import pricing, purchases as wp
    from apps.warehouse.forms import parse_purchase_post
    from apps.warehouse.models import Purchase
    purchase = None
    if (request.GET.get("purchase") or "").isdigit():
        purchase = Purchase.objects.filter(pk=int(request.GET["purchase"])).select_related("entry").first()
        if purchase is None or not wp.can_write(request.user, purchase):
            raise Http404
    try:
        day, _acc, rows, _ref, _msg = parse_purchase_post(request.GET, need_account=False)
    except pricing.LineError as e:
        return JsonResponse({"rows": [], "total": None, "errors": [str(e)], "locks": []})
    return JsonResponse(wp.preview_json(day, rows, user=request.user, purchase=purchase))
