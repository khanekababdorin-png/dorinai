"""T-110 part A (owner, D-130) — the pages of «فاکتور خرید شعبه». One form and one list per branch for every role; the
rules are in warehouse.bought. Access (bought_view): owner everything; partner looks only; accountant all branches; a
manager only the own branch; anyone else, and another branch's manager, 404 — also by direct address. The accountant's
pages and POSTs stand by name in accounts.middleware."""
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from apps.branch.models import PaymentSource
from apps.branch.services import BusinessError
from apps.core import jalali, once, prewarn
from apps.core.models import AuditLog
from apps.core.money import format_amount, parse_amount
from apps.core.names import named_now
from . import bought as svc, prechecks, pricing
from .models import BranchInvoice, BranchInvoiceLine, BranchInvoiceSetting

EMPTY_ROWS = 8
FIELDS = ("b_item", "b_name", "b_packs", "b_content", "b_loose", "b_price", "b_per")


def bought_view(view):
    @login_required
    @wraps(view)
    def wrapper(request, code=None, **kwargs):
        mine = svc.branches_for(request.user)
        if code is None:
            if not mine:
                raise Http404
            return view(request, mine, **kwargs)
        loc = next((b for b in mine if b.code == code), None)
        if loc is None:
            raise Http404
        if request.user.is_partner and request.method not in ("GET", "HEAD", "OPTIONS"):
            raise PermissionDenied
        return view(request, loc, **kwargs)
    return wrapper


def _of(loc, pk, **kw):
    return get_object_or_404(svc.joined(BranchInvoice.objects.all()), pk=pk, location=loc, **kw)


def _list_url(loc):
    return reverse("warehouse:bought", args=[loc.code])


def _day(raw):
    try:
        return jalali.parse(raw) if (raw or "").strip() else None
    except ValueError:
        raise BusinessError("تاریخ نامعتبر است.")


def _sources(loc):
    return list(PaymentSource.objects.filter(location=loc, is_active=True).order_by("sort_order", "id"))


def _view(inv):
    """What the lists show of an invoice (read only)."""
    inv.state = svc.state_of(inv)
    inv.state_text, inv.state_css = svc.STATE_TEXT[inv.state], svc.STATE_CSS[inv.state]
    if inv.state == svc.PAID:
        inv.state_text = f"پرداخت شد از {inv.expense.payment_source.card_label}"
    inv.again = svc.needs_confirm(inv)
    inv.diff = svc.linked_diff(inv) if inv.state == svc.LINKED else 0
    inv.money = svc.money_of(inv)
    inv.url = svc.url_of(inv)
    return inv


# ------------------------------------------------------------------ all branches (owner, partner, accountant)

@bought_view
def home(request, locs):
    if request.user.is_branch_manager:
        return redirect("warehouse:bought", code=locs[0].code)
    counts = svc.waiting_counts(locs)
    rows = [{"loc": b, "wait": counts.get(b.pk, 0), "set": svc.setting(b), "url": _list_url(b), "final": svc.final_of(b)}
            for b in locs]
    return render(request, "warehouse/bought_home.html", {"rows": rows, "whos": [(v, named_now(l)) for v, l in BranchInvoiceSetting.Who.choices],
                                                          "can_upto": request.user.is_accountant or request.user.is_owner,
                                                          "today": timezone.localdate()})


@bought_view
def setting(request, loc):
    """OWNER: who may record goods invoices of this branch."""
    if request.method != "POST":
        return redirect("warehouse:bought_home")
    try:
        row = svc.set_who(request, loc, request.POST.get("who", ""))
        messages.success(request, f"شعبه {loc.name}: ثبت فاکتور کالا با «{named_now(row.get_who_display())}». ثبت‌های قبلی دست نخورد.")
    except BusinessError as e:
        messages.error(request, str(e))
    return redirect("warehouse:bought_home")


@bought_view
def upto(request, loc):
    """The accountant: «فاکتورها تا تاریخ … کامل است» (may be moved back)."""
    if request.method != "POST":
        return redirect("warehouse:bought_home")
    try:
        row = svc.set_upto(request, loc, _day(request.POST.get("upto")))
        messages.success(request, f"شعبه {loc.name}: " + (f"فاکتورها تا {jalali.format_date(row.complete_upto)} کامل است."
                                                         if row.complete_upto else "تاریخ برداشته شد."))
    except BusinessError as e:
        messages.error(request, str(e))
    return redirect("warehouse:bought_home")


# ------------------------------------------------------------------ one branch: the list

@bought_view
def index(request, loc):
    u = request.user
    decide = svc.can_decide(u, loc)
    wait = []
    if decide or u.is_partner or u.is_accountant:
        for inv in svc.waiting(loc):
            _view(inv)
            inv.ready = decide and len(wait) < 10              # the first ones here; the others on their own page
            if inv.ready and not inv.again:
                inv.cands = svc.candidates(loc, inv.invoice_date, inv.total, inv.account, inv.supplier, exclude=inv.pk, wide=True)
                inv.pick = svc.preselected(inv.cands, best=True)
            wait.append(inv)
    month = jalali.month_start(timezone.localdate())
    show_all = request.GET.get("all") == "1"
    qs = svc.joined(BranchInvoice.objects.filter(location=loc))
    rows = [_view(i) for i in (qs if show_all else qs.filter(invoice_date__gte=month))[:400]]
    return render(request, "warehouse/bought.html", {
        "loc": loc, "wait": wait, "rows": rows, "show_all": show_all, "enter": svc.can_enter(u, loc), "decide": decide,
        "sources": _sources(loc) if decide else [], "fix": [i for i in rows if i.fix_note and i.created_by_id == u.pk and not i.is_void],
        "total": sum(i.total for i in rows if not i.is_void), "back": "" if u.is_branch_manager else reverse("warehouse:bought_home")})


# ------------------------------------------------------------------ the form

def _read_rows(post):
    """([RowIn], [error], [typed values]) of the form; an empty row is skipped."""
    cols = {f: post.getlist(f) for f in FIELDS}
    out, errors, typed = [], [], []
    for n in range(max((len(v) for v in cols.values()), default=0)):
        r = {f[2:]: (cols[f][n].strip() if n < len(cols[f]) else "") for f in FIELDS}
        if not any(r[k] for k in ("item", "name", "packs", "loose", "price")):
            continue
        typed.append(r)
        at = f"ردیف {jalali.to_fa_digits(len(typed))}: "
        try:
            packs = pricing.parse_qty(r["packs"], whole=True)
            out.append(svc.RowIn(item_id=int(r["item"]) if r["item"].isascii() and r["item"].isdigit() else None,
                                 name=r["name"] if not r["item"].isdigit() else "", packs=int(packs) if packs else None,
                                 content=pricing.parse_qty(r["content"]) or None, loose=pricing.parse_qty(r["loose"]) or None,
                                 price=parse_amount(r["price"]) if r["price"] else None, per=r["per"]))
        except ValueError as e:                     # LineError too
            errors.append(at + str(e))
    return out, errors, typed


def _money(post, name):
    try:
        return parse_amount(post.get(name)) if (post.get(name) or "").strip() else 0
    except ValueError as e:
        raise BusinessError(f"{'تخفیف' if name == 'discount' else 'کرایه'}: {e}")


def _typed_rows(inv):
    n = lambda x: "" if x is None else format(x.normalize(), "f")        # noqa: E731
    return [{"item": "" if l.typed_name or not l.item_id else str(l.item_id), "name": l.typed_name, "packs": l.packs or "",
             "content": n(l.pack_content), "loose": n(l.loose), "price": l.price, "per": l.price_per} for l in inv.current_lines()]


def _supplier(post):
    raw = post.get("account", "")
    return (int(raw), "") if raw.isascii() and raw.isdigit() else (None, post.get("supplier_name", ""))


def _form_page(request, loc, inv=None, error="", error_url="", post=None):
    if post is not None:
        rows = _read_rows(post)[2]
        v = {k: post.get(k, "") for k in ("account", "supplier_name", "invoice_date", "number", "discount", "delivery", "money",
                                          "source", "paid_on", "link")}
        token = post.get("client_token", "")
    elif inv is not None:
        rows, token = _typed_rows(inv), ""
        v = {"account": str(inv.account_id or ""), "supplier_name": inv.typed_name, "number": inv.number,
             "invoice_date": jalali.format_input(inv.invoice_date), "discount": inv.discount or "", "delivery": inv.delivery or "",
             "source": str(inv.expense.payment_source_id) if inv.made and inv.expense_id else "",
             "paid_on": jalali.format_input(inv.paid_on) if inv.paid_on else ""}
    else:
        rows, token = [], once.new()
        v = {"invoice_date": jalali.format_input(timezone.localdate())}
    cat = svc.catalog(loc)
    offered = {str(c["id"]) for c in cat}
    if inv is not None:                     # a good that left the list since: still shown in its own row
        cat += [{"id": l.item_id, "name": l.name, "unit": l.item.unit_word, "pack": l.item.pack_name if l.item.packaged else "",
                 "content": "", "last": "", "per": ""} for l in inv.current_lines()
                if l.item_id and not l.typed_name and str(l.item_id) not in offered]
    decide = svc.can_decide(request.user, loc)
    state = svc.state_of(inv) if inv is not None else ""
    return render(request, "warehouse/bought_form.html", {
        "loc": loc, "inv": inv, "v": v, "rows": rows + [{} for _ in range(max(1, EMPTY_ROWS - len(rows)))], "catalog": cat,
        "accounts": svc.supplier_accounts(loc), "token": token, "error": error, "error_url": error_url, "decide": decide,
        "sources": _sources(loc) if decide else [], "ask_money": inv is None and decide, "find": inv is None and not decide,
        "paid": decide and state == svc.PAID, "fixed_supplier": inv is not None and state != svc.WAITING,
        "waits_again": inv is not None and not decide and inv.made and state in (svc.PAID, svc.UNPAID),
        "back": svc.url_of(inv) if inv is not None else _list_url(loc)})


def _save(request, loc, inv=None):
    """Reads the form and saves inside ONE transaction with the warnings (core.prewarn)."""
    p = request.POST
    rows, errors, _typed = _read_rows(p)
    if errors:
        raise BusinessError(" ".join(errors))
    account_id, name = _supplier(p)
    if inv is not None and inv.account_id and not account_id and not name:
        account_id = inv.account_id                                  # the supplier is fixed on this page
    choice, source = "", None
    if p.get("source", "").isdigit():
        source = next((s for s in _sources(loc) if s.pk == int(p["source"])), None)
        if source is None:
            raise BusinessError("منبع پرداخت را از فهرست همین شعبه انتخاب کنید.")
    if inv is None:
        choice = p.get("money", "")
        if choice == "link" or (request.user.is_accountant and not choice):
            choice = f"link:{p['link']}" if p.get("link") else ""
    old = None
    if inv is not None:
        inv = BranchInvoice.objects.prefetch_related("lines").get(pk=inv.pk)
        old = {"goods": prechecks.goods_of(inv), "day": inv.invoice_date, "total": inv.total,
               "prices": {l.item_id: (l.price, l.price_per) for l in inv.current_lines()}}
    digest = once.digest(loc.pk, *(f"{k}={v}" for k, vals in sorted(prewarn.posted(request).items()) for v in vals))
    with transaction.atomic():
        done = svc.save(request, loc, inv=inv, account_id=account_id, typed=name, day=_day(p.get("invoice_date")),
                        number=p.get("number", ""), discount=_money(p, "discount"), delivery=_money(p, "delivery"), rows=rows,
                        choice=choice, source=source, paid_on=_day(p.get("paid_on")), client_token=p.get("client_token"),
                        form_hash=digest)
        repeat = once.is_repeat(done)
        fresh = svc.joined(BranchInvoice.objects.filter(pk=done.pk)).prefetch_related("lines").get()
        prewarn.saved(request, done, [] if repeat else prechecks.branch_invoice(request.user, fresh, old), loc, repeat=repeat)
    return done


@bought_view
def new(request, loc):
    if not svc.can_enter(request.user, loc):
        raise PermissionDenied
    if request.user.is_accountant:
        request.session["acct_branch"] = loc.code               # T-110 part C3: first on the dashboard next time
    if request.method != "POST":
        return _form_page(request, loc)
    try:
        inv = _save(request, loc)
    except once.FormUsed as e:
        post = request.POST.copy()
        post["client_token"] = once.new()
        return _form_page(request, loc, error=str(e), post=post)
    except BusinessError as e:
        return _form_page(request, loc, error=str(e), error_url=getattr(e, "url", ""), post=request.POST)
    messages.success(request, f"فاکتور «{inv.supplier}» {format_amount(inv.total)} ریال ثبت شد — "
                              f"{svc.STATE_TEXT[svc.state_of(svc.joined(BranchInvoice.objects.filter(pk=inv.pk)).get())]}.")
    if request.user.is_accountant:                      # a pile of papers: the empty form of the same branch again
        return redirect("warehouse:bought_new", code=loc.code)
    return redirect(svc.url_of(inv))


@bought_view
def edit(request, loc, pk):
    inv = _of(loc, pk, is_void=False)
    if not svc.can_change(request.user, inv):
        raise PermissionDenied
    if request.method != "POST":
        return _form_page(request, loc, inv)
    try:
        _save(request, loc, inv)
    except BusinessError as e:
        return _form_page(request, loc, inv, error=str(e), error_url=getattr(e, "url", ""), post=request.POST)
    inv = _of(loc, pk)
    messages.success(request, "فاکتور اصلاح شد." + (" پول آن تا تأیید دوباره‌ی مدیر همان قبلی می‌ماند." if svc.needs_confirm(inv) else ""))
    return redirect(svc.url_of(inv))


@bought_view
def look(request, loc):
    """GET, while typing: row amounts and total (the SAME calculation as the save), this branch's recent invoices of the
    supplier, and the money records that fit. Nothing is written."""
    u, p = request.user, request.GET
    if u.is_partner:
        raise Http404
    rows, errors, _typed = _read_rows(p)
    lines = []
    if rows and not errors:
        old = BranchInvoice.objects.filter(pk=p.get("inv"), location=loc).first() if p.get("inv", "").isdigit() else None
        lines, errors = svc.plan(rows, list(old.current_lines()) if old else ())
    out = {"amounts": [format_amount(l.amount) for l in lines] if not errors else [], "total": "", "html": ""}
    total = 0
    try:
        if lines and not errors:
            total = svc.total_of(lines, _money(p, "discount"), _money(p, "delivery"))
            out["total"] = format_amount(total)
        day = _day(p.get("invoice_date"))
    except BusinessError:
        return JsonResponse(out)
    account_id, name = _supplier(p)
    try:
        account, typed = svc.resolve_supplier(loc, account_id, name)
    except BusinessError as e:
        out["html"] = format_html('<p class="msg msg--warning">{}</p>', str(e)) if name else ""
        return JsonResponse(out)
    inv_pk = int(p["inv"]) if p.get("inv", "").isdigit() else None
    supplier = account.counterparty.name if account is not None else typed
    cands = svc.candidates(loc, day, total, account, supplier, wide=svc.can_decide(u, loc)) if day and total > 0 and inv_pk is None else []
    decide = svc.can_decide(u, loc)
    picked = p.get("link") if any(c.key == p.get("link") for c in cands) else svc.preselected(cands, best=decide)
    out["html"] = render_to_string("warehouse/_bought_look.html", {
        "recent": [_view(i) for i in svc.recent_of(loc, account, typed, day, exclude=inv_pk)], "cands": cands, "picked": picked,
        "decide": decide, "find": inv_pk is None, "asked": bool(day and total > 0), "loc": loc}, request=request)
    return JsonResponse(out)


# ------------------------------------------------------------------ one invoice

@bought_view
def one(request, loc, pk):
    u, inv = request.user, _view(_of(loc, pk))
    decide = svc.can_decide(u, loc) and not inv.is_void
    waits = inv.state == svc.WAITING and not inv.is_void
    own_link = waits and u.is_accountant and svc.can_change(u, inv)
    cands = svc.candidates(loc, inv.invoice_date, inv.total, inv.account, inv.supplier, exclude=inv.pk, wide=decide) \
        if waits and (decide or own_link) else []
    inv.cands, inv.pick = cands, svc.preselected(cands, best=decide)
    lines = list(inv.current_lines())
    return render(request, "warehouse/bought_one.html", {
        "loc": loc, "inv": inv, "lines": lines, "decide": decide, "waits": waits, "own_link": own_link,
        "sources": _sources(loc) if decide and waits else [], "change": svc.can_change(u, inv),
        "may_undo": inv.money is not None and not inv.is_void and (decide or (u.is_accountant and inv.state == svc.LINKED and svc.can_change(u, inv))),
        "may_mark": svc.can_mark(u, loc) and not inv.is_void, "may_fix": svc.can_mark(u, loc) and not inv.is_void and inv.created_by_id != u.pk,
        "log": AuditLog.objects.filter(object_type="BranchInvoice", object_id=str(inv.pk)).select_related("actor").order_by("-id")
        if u.is_owner else None, "back": _list_url(loc)})


@bought_view
def void(request, loc, pk):
    inv = _of(loc, pk, is_void=False)
    if not svc.can_change(request.user, inv):
        raise PermissionDenied
    if request.method == "POST":
        try:
            svc.void(request, inv, request.POST.get("reason", ""))
            messages.success(request, "فاکتور باطل شد؛ کالایش از موجودی کم شد.")
            return redirect(_list_url(loc))
        except BusinessError as e:
            messages.error(request, str(e))
            return redirect(svc.url_of(inv))
    return redirect(svc.url_of(inv) + "#void")


@bought_view
def mark(request, loc, pk=None):
    """«همین است» (the paper arrived) and «نیاز به اصلاح» — nothing else of the record changes."""
    raw = str(pk or request.POST.get("invoice", ""))
    inv = _of(loc, int(raw) if raw.isdigit() else 0)
    if request.method == "POST":
        try:
            if request.POST.get("act") == "fix":
                svc.ask_fix(request, inv, request.POST.get("note", ""))
                messages.success(request, f"به {inv.created_by.label} گفته می‌شود این فاکتور را اصلاح کند.")
            else:
                svc.mark_paper(request, inv)
                messages.success(request, "کاغذ این فاکتور رسید؛ فاکتور تازه‌ای ثبت نشد.")
        except BusinessError as e:
            messages.error(request, str(e))
    return redirect(svc.url_of(inv))


@bought_view
def link(request, loc, pk):
    """The accountant links an own waiting invoice to the manager's record, or takes an own link away."""
    inv = _of(loc, pk)
    if request.method == "POST":
        try:
            if request.POST.get("act") == "undo":
                svc.undo_money(request, inv)
                messages.success(request, "فاکتور از آن ثبت جدا شد؛ خود آن ثبت عوض نشد.")
            else:
                svc.link_own(request, inv, request.POST.get("link", ""))
                messages.success(request, "فاکتور به ثبت مدیر وصل شد؛ آن ثبت عوض نشد.")
        except BusinessError as e:
            messages.error(request, str(e))
    return redirect(svc.url_of(inv))


@bought_view
def money(request, loc, pk):
    """«فاکتورهای منتظر شما»: the manager / the owner says what happened with the money (one tap per answer)."""
    inv = _of(loc, pk)
    if not svc.can_decide(request.user, loc):
        raise PermissionDenied
    if request.method != "POST":
        return redirect(svc.url_of(inv))
    p, act = request.POST, request.POST.get("act", "")
    back = _list_url(loc) if p.get("from") == "list" else svc.url_of(inv)
    try:
        if act == "undo":
            svc.undo_money(request, inv)
            messages.success(request, "پول این فاکتور برداشته شد؛ دوباره منتظر جواب شماست.")
            return redirect(back)
        source = next((s for s in _sources(loc) if str(s.pk) == p.get("source")), None) if act == "paid" else None
        choice = f"link:{p.get('link', '')}" if act == "link" else act
        with transaction.atomic():
            done = svc.decide(request, inv, choice, source=source, paid_on=_day(p.get("paid_on")))
            repeat = once.is_repeat(done)
            made = done.expense if done.made and done.expense_id and not repeat else None
            from apps.finance import prechecks as cash
            warns = []
            if made is not None and act == "paid":
                twice = svc.paid_already(done)
                warns = [prewarn.Warn("duplicate", twice, "amount")] if twice else []
                warns += cash.expense(loc, made.payment_source, made.expense_date, made.amount, "", made.description, exclude=made.pk)
            elif act == "unpaid" and done.entry_id and not repeat:
                warns = cash.supplier_invoice(done.account, done.invoice_date, done.total, exclude=done.entry_id)
            prewarn.saved(request, done, warns, loc, repeat=repeat)
        messages.success(request, f"فاکتور «{inv.supplier}»: " + ("قبلاً جواب داده شده بود؛ چیزی عوض نشد." if repeat else
                                                                 "مبلغ تازه تأیید شد." if act == "again" else
                                                                 f"{svc.STATE_TEXT[svc.state_of(done)]}."))
    except BusinessError as e:
        messages.error(request, str(e))
    return redirect(back)


# ------------------------------------------------------------------ «این پولِ همان فاکتور … است؟»

def ask_same(request, rec, back):
    """After an expense / a supplier invoice was recorded: when it fits a waiting invoice, ask ONCE (this one page) whether
    it is that invoice's money. None = nothing fits; go on as before."""
    inv = svc.match_waiting(rec)
    if inv is None or not svc.can_decide(request.user, inv.location):
        return None
    key = f"{'entry' if hasattr(rec, 'entry_date') else 'expense'}:{rec.pk}"
    from urllib.parse import urlencode
    return redirect(reverse("warehouse:bought_same", args=[inv.location.code, inv.pk]) + "?" + urlencode({"rec": key, "next": back}))


@bought_view
def same(request, loc, pk):
    from apps.core.nexturl import safe_next
    inv = _of(loc, pk)
    if not svc.can_decide(request.user, loc):
        raise PermissionDenied
    back = safe_next(request) or _list_url(loc)
    if request.method == "POST":
        try:
            svc.decide(request, inv, f"link:{request.POST.get('rec', '')}")
            messages.success(request, "وصل شد: این پول و آن فاکتور یکی هستند و دو بار حساب نمی‌شوند.")
        except BusinessError as e:
            messages.error(request, str(e))
        return redirect(back)
    if svc.state_of(inv) != svc.WAITING:
        return redirect(back)
    return render(request, "warehouse/bought_same.html", {"loc": loc, "inv": _view(inv), "rec": request.GET.get("rec", ""), "back": back})


def made_redirect(request, rec):
    """An expense / supplier entry made by an invoice is corrected on the invoice's page (None = not made by one)."""
    inv = svc.made_by(rec)
    if inv is None:
        return None
    messages.info(request, svc.MADE_MSG)
    return redirect(svc.url_of(inv))
