"""«حساب با مرکزی» pages. Branch pages use branch_access (one branch, enforced on the server); the owner's
overview of all branches uses owner_required. The central manager has no access (no approval yet)."""
import uuid
from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.permissions import branch_access, owner_required
from apps.branch.forms import VoidForm
from apps.branch.services import BusinessError, can_edit_day, edit_window_message
from apps.core import jalali, once, prewarn
from apps.core.models import AuditLog, Location
from apps.core.money import format_amount, parse_amount
from apps.core.names import named
from apps.files import services as file_services
from apps.loans import views as loan_views
from . import services
from .forms import InvoiceForm, RejectForm, ReturnForm, TransferForm
from .models import CentralInvoice, CentralInvoiceChange, CentralPayment, CentralReturn
from apps.branch.models import CashClosing, PaymentSource, PersonAccount


def _day(request, key="date"):
    raw = request.GET.get(key) or request.POST.get(key)
    if raw:
        try:
            return jalali.parse(raw)
        except ValueError:
            messages.error(request, "تاریخ نامعتبر بود؛ امروز نمایش داده می‌شود.")
    return timezone.localdate()


def _home(loc):
    return reverse("central:home", kwargs={"location_code": loc.code})


def _history(obj):
    return AuditLog.objects.filter(object_type=obj.__class__.__name__, object_id=str(obj.pk)).select_related("actor")


@branch_access()
def home(request):
    loc = request.location
    as_of = _day(request) if request.GET.get("date") else None
    today = timezone.localdate()
    rows = services.ledger(loc, as_of)
    awaiting = services.awaiting(request.user, loc)                 # T-012: invoices waiting for MY confirmation
    mine = {i.pk for i in awaiting}
    changes_mine = services.awaiting_changes(request.user, loc)     # T-066 (D-084): edit proposals for MY approval
    changes_other = [c for c in services.open_changes(loc) if c.pk not in {x.pk for x in changes_mine}]
    services.with_proposed(changes_mine + changes_other, request.user)          # T-092: proposed item lines
    # T-065 (owner, D-081): ONE «منتظر تأیید» button (badge = len(awaiting)) opens the invoices to confirm / reject and,
    # read only, the other not-yet-confirmed ones; below it the CONFIRMED invoices as slim rows. Lists only, no figures.
    open_invoices = CentralInvoice.objects.filter(location=loc, is_void=False).exclude(
        status=CentralInvoice.Status.CONFIRMED).select_related("created_by")
    return render(request, "central/home.html", {
        "balance": services.balance(loc, as_of), "as_of": as_of, "day": as_of or today, "is_today": not as_of or as_of >= today,
        "prev_day": (as_of or today) - timedelta(days=1), "next_day": (as_of or today) + timedelta(days=1),
        "rows": list(reversed(rows)),
        "awaiting": awaiting, "changes_mine": changes_mine, "changes_other": changes_other,
        "awaiting_count": len(awaiting) + len(changes_mine),
        "pending_other": [i for i in open_invoices if i.pk not in mine],
        # T-089: the confirmed-invoice, payment and return lists are now ONE timeline (`rows`)
        # T-029 (owner): payment of the debt recorded directly here (card expense or counterparty POS)
        "can_pay": request.can_write and not request.user.acts_central,
        "direct_cards": services.direct_cards(loc), "direct_persons": services.direct_pos_persons(loc),
        "token_card": uuid.uuid4().hex, "token_pos": uuid.uuid4().hex,     # T-029a: one-time form tokens
        "shifts": CashClosing.Shift.choices, "today": today,
        # T-107c (D-128): a new invoice without goods = the owner; a partner gets the way to the item form they already have
        "plain_ok": services.can_record_plain(request.user), "goods_url": _goods_url(request.user, loc),
        # T-076 (D-096): the 4th title «قرض کالا» (goods only, never money; read from apps.loans, nothing here uses it)
        **loan_views.place_context(request, loc),
    })


def _goods_url(user, loc):
    """T-107c: the existing way of this user to an invoice WITH goods of the branch («فروش به شعبه»), or ""."""
    from .office_views import sale_on
    return reverse("office:branch", args=[loc.code]) + "#sale" if (user.is_owner or user.is_partner) and sale_on() else ""


# ------------------------------------------------------------------ invoices

def invoice_warns(loc, inv, d, before, editing):
    """T-107d: the warnings of an invoice whose amount is typed (branch, central and owner forms)."""
    from apps.finance import prechecks
    warns = prechecks.central_invoice(loc, inv, d["invoice_date"], d["amount"], d.get("external_ref"))
    if not editing:
        return warns
    return prewarn.changed({"amount": before["amount"], "date": before["invoice_date"], "external_ref": before.get("external_ref")},
                           {"amount": d["amount"], "date": d["invoice_date"], "external_ref": d.get("external_ref")}, warns)


@branch_access(write=True)
def invoice_form(request, pk=None):
    loc = request.location
    inv = get_object_or_404(CentralInvoice, pk=pk, location=loc) if pk else None
    if inv is None and not services.can_record_plain(request.user):          # T-107c (D-128): a NEW one = the owner only
        raise PermissionDenied
    if inv is not None and inv.is_items:
        # T-092 (D-108): an item invoice is changed only on the central side with its lines («فروش به شعبه»); the
        # branch confirms, asks for a correction, or proposes a void — exactly as for any invoice
        messages.error(request, "فاکتور کالا را مرکزی با ردیف‌هایش اصلاح می‌کند؛ اگر درست نیست «درخواست اصلاح» یا "
                                "«پیشنهاد ابطال» بزنید.")
        return redirect("central:invoice_detail", location_code=loc.code, pk=inv.pk)
    propose = bool(inv and inv.status == CentralInvoice.Status.CONFIRMED and not request.user.is_owner)   # T-066
    if propose and not services.can_propose(request.user, inv):
        messages.error(request, "این فاکتور قابل پیشنهاد اصلاح نیست (باطل‌شده یا خارج از بازه‌ی مجاز).")
        return redirect("central:invoice_detail", location_code=loc.code, pk=inv.pk)
    if inv and not propose and not services.can_modify(request.user, inv):
        messages.error(request, "این فاکتور باطل شده است." if inv.is_void else
                       named("این فاکتور را فقط طرفی که آن را ثبت کرده (یا مالک) در بازه‌ی مجاز اصلاح می‌کند."))
        return redirect("central:invoice_detail", location_code=loc.code, pk=inv.pk)
    initial, editing = {"invoice_date": timezone.localdate()}, inv is not None
    if inv:
        initial = {k: getattr(inv, k) for k in services.INVOICE_FIELDS}
    form = InvoiceForm(request.POST or None, request.FILES or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            with transaction.atomic():
                asked = None
                if propose:                                  # T-066 (D-084): the invoice keeps counting as it is
                    asked = services.propose_change(request, inv, d)
                else:
                    inv = services.save_invoice(request, location=loc, invoice=inv, data=d)
                # T-107d (D-129): before the commit and before the file is stored; an edit only about what changed
                prewarn.saved(request, inv, invoice_warns(loc, inv, d, initial, editing), loc, entered=asked)
                if d.get("file") and not propose:            # T-066 review: no file on a confirmed invoice before approval
                    file_services.save_upload(request, location=loc, f=d["file"], title="تصویر فاکتور", linked=inv)
        except BusinessError as e:
            form.add_error("file" if "فایل" in str(e) else None, str(e))
        else:
            if propose:
                messages.success(request, "پیشنهاد اصلاح ثبت شد. تا تأیید طرف مقابل، فاکتور با مبلغ قبلی در مانده "
                                          "حساب می‌شود.")
            else:
                messages.success(request, "فاکتور ذخیره شد و به بدهی شعبه به مرکزی اضافه شد." if inv.status == "confirmed"
                                 else named("فاکتور ذخیره شد و بعد از تأیید مدیر مرکزی به بدهی شعبه اضافه می‌شود."))
            return redirect("central:invoice_detail", location_code=loc.code, pk=inv.pk)
    return render(request, "central/invoice_form.html", {
        "form": form, "invoice": inv, "propose": propose,
        "title": "پیشنهاد اصلاح فاکتور مرکزی" if propose else ("ویرایش فاکتور مرکزی" if inv else "ثبت فاکتور ورودی از مرکزی"),
        "back_url": reverse("central:invoice_detail", kwargs={"location_code": loc.code, "pk": inv.pk}) if inv else _home(loc)})


@branch_access()
def invoice_detail(request, pk):
    loc = request.location
    inv = get_object_or_404(CentralInvoice.objects.select_related("created_by", "updated_by", "voided_by"), pk=pk, location=loc)
    change = services.open_change(inv)                                   # T-066 (D-084)
    services.with_proposed([change], request.user)                       # T-092
    items = inv.is_items                 # T-092: an item invoice is edited only on the central side (office pages)
    return render(request, "central/invoice_detail.html", {
        "inv": inv, "lines": services.line_rows(inv, request.user) if items else None, "is_items": items,
        "edit_url": reverse("office:invoice_edit", args=[loc.code, inv.pk]) if items and request.user.is_owner else "",
        "can_edit": services.can_modify(request.user, inv) and (request.user.is_owner or inv.status != "confirmed")
        and (not items or request.user.is_owner),
        "can_void": services.can_modify(request.user, inv) and (request.user.is_owner or inv.status != "confirmed"),
        "can_propose": services.can_propose(request.user, inv) and not items,
        "can_propose_void": services.can_propose(request.user, inv),
        "change": change, "can_review_change": bool(change and services.can_review_change(request.user, change)),
        "can_review": services.can_review(request.user, inv),
        "files": file_services.attachments_for(inv), "link": file_services.link_key(inv), "history": _history(inv)})


@branch_access(write=True)
def invoice_void(request, pk):
    loc = request.location
    inv = get_object_or_404(CentralInvoice, pk=pk, location=loc)
    back = reverse("central:invoice_detail", kwargs={"location_code": loc.code, "pk": inv.pk})
    # T-066 (owner, D-084 extended): a CONFIRMED invoice is voided only after the other side approves (owner: direct)
    propose = inv.status == CentralInvoice.Status.CONFIRMED and not request.user.is_owner and not inv.is_void
    form = VoidForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            if propose:
                services.propose_void(request, inv, form.cleaned_data["reason"])
            else:
                services.void_invoice(request, inv, form.cleaned_data["reason"])
        except BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "پیشنهاد ابطال ثبت شد؛ تا تأیید مرکزی، فاکتور در مانده حساب می‌شود." if propose
                             else "فاکتور باطل شد (حذف نشده و در سوابق باقی می‌ماند).")
        return redirect(back)
    return render(request, "branch/void_confirm.html", {
        "form": form, "title": "پیشنهاد ابطال فاکتور مرکزی" if propose else "ابطال فاکتور مرکزی",
        "what": f"{inv.description} — {format_amount(inv.amount)} ریال", "back_url": back})


@branch_access(write=True)
@require_POST
def invoice_confirm(request, pk):
    """T-012: the branch confirms an invoice recorded by the central office -> counted in the balance."""
    inv = get_object_or_404(CentralInvoice, pk=pk, location=request.location)
    try:
        services.confirm_invoice(request, inv)
    except BusinessError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, f"فاکتور {format_amount(inv.amount)} ریال تأیید شد و به بدهی شعبه به مرکزی اضافه شد.")
    return redirect(_home(request.location))


@branch_access(write=True)
def invoice_reject(request, pk):
    """T-012: «درخواست اصلاح» with a required reason -> status «نیاز به اصلاح», visible to the central office."""
    inv = get_object_or_404(CentralInvoice, pk=pk, location=request.location)
    form = RejectForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.reject_invoice(request, inv, form.cleaned_data["reason"])
        except BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, named("درخواست اصلاح فاکتور ثبت شد؛ مدیر مرکزی دلیل را می‌بیند."))
        return redirect(_home(request.location))
    return render(request, "branch/void_confirm.html", {
        "form": form, "title": "درخواست اصلاح فاکتور مرکزی", "back_url": _home(request.location),
        "what": f"{inv.description} — {format_amount(inv.amount)} ریال — {jalali.format_date(inv.invoice_date)}"})


@branch_access(write=True)
@require_POST
def change_approve(request, pk):
    """T-066 (D-084): approve the other side's proposed edit of a confirmed invoice -> the new values count."""
    ch = get_object_or_404(CentralInvoiceChange, pk=pk, invoice__location=request.location)
    try:
        inv = services.approve_change(request, ch)
    except BusinessError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, "ابطال فاکتور تأیید شد (حذف نشده و در سوابق می‌ماند)." if inv.is_void else
                         f"اصلاح فاکتور تأیید شد؛ مبلغ فاکتور اکنون {format_amount(inv.amount)} ریال است.")
    return redirect(_home(request.location))


@branch_access(write=True)
def change_reject(request, pk):
    ch = get_object_or_404(CentralInvoiceChange, pk=pk, invoice__location=request.location)
    form = RejectForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.reject_change(request, ch, form.cleaned_data["reason"])
        except BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "پیشنهاد اصلاح رد شد؛ فاکتور همان‌طور که بود ماند.")
        return redirect(_home(request.location))
    return render(request, "branch/void_confirm.html", {
        "form": form, "title": "رد پیشنهاد اصلاح فاکتور مرکزی", "back_url": _home(request.location),
        "what": f"{ch.invoice.description} — " + (f"ابطال {format_amount(ch.invoice.amount)} ریال" if ch.is_void_request
                                                  else f"{format_amount(ch.invoice.amount)} ← {format_amount(ch.amount)} ریال")})


# ------------------------------------------------------------------ goods returned to central (no payment)

@branch_access(write=True)
def return_form(request, pk=None):
    loc = request.location
    ret = get_object_or_404(CentralReturn, pk=pk, location=loc) if pk else None
    if ret and (ret.is_void or not can_edit_day(request.user, loc, ret.return_date)):
        messages.error(request, edit_window_message() if not ret.is_void else "این سند باطل شده است.")
        return redirect("central:return_detail", location_code=loc.code, pk=ret.pk)
    initial = {k: getattr(ret, k) for k in services.RETURN_FIELDS + ("stock_item", "stock_qty")} if ret else {
        "return_date": timezone.localdate()}
    from apps.warehouse import returns
    if ret and ret.unit_price is not None:              # T-107b: the box is only for an amount agreed apart from the product
        initial["unit_price"] = ret.unit_price
        if ret.amount == returns.total(ret.stock_qty, ret.unit_price):
            initial["amount"] = None
    form = ReturnForm(request.POST or None, initial=initial, keep=ret.stock_item_id if ret else None,
                      sees_price=returns.sees_unit_price(request.user))
    back = reverse("central:return_detail", kwargs={"location_code": loc.code, "pk": ret.pk}) if ret else _home(loc)
    if request.method == "POST" and form.is_valid():
        from apps.finance import prechecks
        from apps.warehouse import prechecks as goods_checks
        old = {"amount": ret.amount, "date": ret.return_date, "qty": (ret.stock_item_id, ret.stock_qty)} if ret else None
        try:
            with transaction.atomic():
                ret = services.save_return(request, location=loc, ret=ret, data=form.cleaned_data)
                warns = prechecks.central_return(loc, ret) + goods_checks.leaves_stock(
                    request.user, loc, ret.stock_item, ret.return_date, ret.stock_qty, "برگشت")
                if old:
                    warns = prewarn.changed(old, {"amount": ret.amount, "date": ret.return_date,
                                                  "qty": (ret.stock_item_id, ret.stock_qty)}, warns)
                prewarn.saved(request, ret, warns, loc)                                          # T-107d (D-129)
        except BusinessError as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, f"برگشت کالا {ret.number} ثبت شد و از بدهی شعبه به مرکزی کم شد (بدون پرداخت)."
                             + (f" «{ret.stock_item.name}» از موجودی شعبه کم و به موجودی مرکزی اضافه شد."
                                if ret.stock_item_id else ""))
            return redirect("central:return_detail", location_code=loc.code, pk=ret.pk)
    return render(request, "finance/owner_form.html", {
        "form": form, "back_url": back,
        "return_url": reverse("central:return_price", args=[loc.code]) + (f"?ret={ret.pk}" if ret else ""),
        "title": f"ویرایش برگشت کالا {ret.number}" if ret else "ثبت برگشت کالا به مرکزی",
        "what": "برای کالایی که شعبه به مرکزی پس می‌دهد. بدهی شعبه به مرکزی را بدون هیچ پرداختی کم می‌کند؛ "
                "پرداخت نیست و از هیچ منبعی پول خارج نمی‌کند."})


@branch_access(write=True)
def return_price(request):
    """T-107b part 7 — GET: the total of a return to central (and, only for who may see it, the unit price). No save."""
    from apps.core.money import parse_amount
    from apps.warehouse import pricing, returns
    from apps.warehouse.models import Item
    g, loc = request.GET, request.location
    item = Item.objects.filter(pk=int(g["item"])).first() if (g.get("item") or "").isdigit() else None
    ret = CentralReturn.objects.filter(pk=int(g["ret"]), location=loc).first() if (g.get("ret") or "").isdigit() else None
    try:
        day = jalali.parse(g.get("date") or "")
    except ValueError:
        day = timezone.localdate()
    sees = returns.sees_unit_price(request.user)
    out, last = {"counted": False, "total": None, "from": ""}, returns.branch_price(item, loc, day)
    try:
        qty = pricing.parse_qty(g.get("qty"), whole=bool(item and item.is_piece))
        price = parse_amount(g["price"]) if sees and (g.get("price") or "").strip() else None
        out["total"] = services.return_figures(request.user, loc, ret, {
            "stock_item": item, "stock_qty": qty, "unit_price": price, "return_date": day})[1]
    except (ValueError, pricing.LineError):
        pass
    if item is not None:
        out["from"] = "از آخرین فاکتور تأییدشده‌ی این کالا" if last else "فاکتور قبلی ندارد؛ مبلغ را بنویسید."
    if sees:
        out["price"] = last
    r = JsonResponse(out)
    r["Cache-Control"] = "no-store"
    return r


@branch_access()
def return_detail(request, pk):
    loc = request.location
    from apps.warehouse.returns import sees_unit_price
    ret = get_object_or_404(CentralReturn.objects.select_related("created_by", "updated_by", "voided_by"), pk=pk, location=loc)
    return render(request, "central/return_detail.html", {
        "ret": ret, "sees_price": sees_unit_price(request.user), "can_edit": not ret.is_void and request.can_write and can_edit_day(request.user, loc, ret.return_date),
        "files": file_services.attachments_for(ret), "link": file_services.link_key(ret), "history": _history(ret)})


@branch_access(write=True)
def return_void(request, pk):
    loc = request.location
    ret = get_object_or_404(CentralReturn, pk=pk, location=loc)
    back = reverse("central:return_detail", kwargs={"location_code": loc.code, "pk": ret.pk})
    form = VoidForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.void_return(request, ret, form.cleaned_data["reason"])
        except BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "سند برگشت باطل شد (حذف نشده و در سوابق باقی می‌ماند).")
        return redirect(back)
    return render(request, "branch/void_confirm.html", {
        "form": form, "title": f"ابطال برگشت کالا {ret.number}", "back_url": back,
        "what": f"{ret.description} — {format_amount(ret.amount)} ریال"})


@owner_required
def owner_transfer(request, location_code):
    """Owner only: record a central warehouse transfer (حواله). The same transfer number cannot be recorded twice."""
    loc = get_object_or_404(Location, code=location_code, kind=Location.Kind.BRANCH)
    form = TransferForm(request.POST or None, initial={"invoice_date": timezone.localdate(), "category": "other"})
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            with transaction.atomic():
                inv, created = services.record_transfer_invoice(
                    request, location=loc, invoice_date=d["invoice_date"], amount=d["amount"], description=d["description"],
                    external_ref=d["external_ref"], category=d["category"], note=d["note"])
                prewarn.saved(request, inv, invoice_warns(loc, inv, d, {}, False), loc, repeat=not created)
        except BusinessError as e:
            form.add_error(None, str(e))
        else:
            if created:
                messages.success(request, f"حواله‌ی {inv.external_ref} برای شعبه {loc.name} ثبت شد.")
            else:
                messages.warning(request, f"حواله‌ی {inv.external_ref} قبلاً برای شعبه {loc.name} ثبت شده بود؛ دوباره ثبت نشد.")
            return redirect("central:invoice_detail", location_code=loc.code, pk=inv.pk) if loc.branch_ops_enabled                 else redirect("owner:central")
    return render(request, "finance/owner_form.html", {
        "form": form, "back_url": reverse("owner:central"), "title": f"ثبت حواله‌ی مرکزی — شعبه {loc.name}",
        "what": "حواله‌ی ارسال کالا از انبار مرکزی (سردخانه، برنج و ...) که بدهی شعبه به مرکزی را زیاد می‌کند. "
                "هر شماره‌ی حواله برای هر شعبه فقط یک بار ثبت می‌شود. ماژول انبار هنوز ساخته نشده است."})


# ------------------------------------------------------------------ payments

def _parse_payment_rows(request):
    P = request.POST
    lines, errors, raw = [], [], []
    for i, (key, amount, note) in enumerate(zip(P.getlist("pay_source"), P.getlist("pay_amount"), P.getlist("pay_note")), 1):
        key, amount, note = key.strip(), amount.strip(), note.strip()[:300]
        raw.append({"source": key, "amount": amount, "note": note})
        if not amount:                       # empty amount = 0 = no row
            continue
        try:
            n = parse_amount(amount)
        except ValueError as e:
            errors.append(f"ردیف {jalali.to_fa_digits(i)}: {e}")
            continue
        if n == 0:
            continue
        if not key:
            errors.append(f"ردیف {jalali.to_fa_digits(i)}: منبع پرداخت را انتخاب کنید.")
            continue
        lines.append(services.PaymentLine(key, n, note))
    return lines, errors, raw


@branch_access(write=True)
def payment_form(request):
    loc = request.location
    day = _day(request)
    errors, raw = [], []
    if not can_edit_day(request.user, loc, day):
        errors.append(edit_window_message())
    if request.method == "POST" and not errors:
        lines, errors, raw = _parse_payment_rows(request)
        if not errors:
            try:
                from apps.finance import prechecks
                with transaction.atomic():
                    made = services.save_payments(request, location=loc, day=day, lines=lines)
                    if made:                                                                     # T-107d (D-129)
                        prewarn.saved(request, made[0], prechecks.central_payment(loc, day, sum(p.amount for p in made)), loc)
            except BusinessError as e:
                errors.append(str(e))
            else:
                messages.success(request, "پرداخت به مرکزی ثبت شد و از بدهی شعبه کم شد.")
                return redirect(_home(loc))
    sources = services.sources_for_day(loc, day, include_person_pos=False)
    raw = raw + [{"source": "", "amount": "", "note": ""} for _ in range(max(0, 2 - len(raw)))]
    return render(request, "central/payment_form.html", {
        "day": day, "is_today": day >= timezone.localdate(), "prev_day": day - timedelta(days=1),
        "next_day": day + timedelta(days=1), "sources": sources,
        "pos_sources": [s for s in sources if s.kind == CentralPayment.SourceKind.PERSON_POS],
        "expense_sources": [s for s in sources if s.kind == CentralPayment.SourceKind.EXPENSE],
        "warnings": services.day_warnings(loc, day), "errors": errors, "rows": raw,
        "balance": services.balance(loc), "back_url": _home(loc)})


@branch_access()
def payment_detail(request, pk):
    loc = request.location
    p = get_object_or_404(CentralPayment.objects.select_related(
        "created_by", "voided_by", "person", "closing", "expense__payment_source"), pk=pk, location=loc)
    return render(request, "central/payment_detail.html", {
        "p": p, "barat": p.barat_obj, "direct": services.direct_kind(p),
        "can_void": not p.is_void and (p.barat_obj is None or services.direct_kind(p))
                    and can_edit_day(request.user, loc, p.paid_on),
        "files": file_services.attachments_for(p), "link": file_services.link_key(p), "history": _history(p)})


@branch_access(write=True)
def payment_void(request, pk):
    loc = request.location
    p = get_object_or_404(CentralPayment, pk=pk, location=loc)
    back = reverse("central:payment_detail", kwargs={"location_code": loc.code, "pk": p.pk})
    form = VoidForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.void_direct(request, p, form.cleaned_data["reason"])   # T-029: both sides together
        except BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "پرداخت باطل شد؛ مبلغ آن دوباره به بدهی شعبه برگشت و منبع آن آزاد شد.")
        return redirect(back)
    return render(request, "branch/void_confirm.html", {
        "form": form, "title": "ابطال پرداخت به مرکزی", "what": f"{p.source_label} — {format_amount(p.amount)} ریال", "back_url": back})


# ------------------------------------------------------------------ T-029: payment of the debt, recorded directly

@require_POST
@branch_access(write=True)
def pay_direct(request):
    """«پرداخت بدهی به مرکزی» on this page even when the day's cash report / card expense does not exist yet; the
    service writes the other side itself (one record, counted once)."""
    loc = request.location
    p = request.POST
    try:
        day = jalali.parse(p.get("date") or "")
    except ValueError:
        messages.error(request, "تاریخ پرداخت معتبر نیست.")
        return redirect(_home(loc) + "#payments")
    try:
        amount = parse_amount(p.get("amount", ""), allow_zero=False)
    except ValueError as e:
        messages.error(request, f"مبلغ: {e}")
        return redirect(_home(loc) + "#payments")
    method = p.get("method", "")
    source = person = None
    if method == services.DIRECT_CARD and (p.get("source") or "").isdigit():
        source = PaymentSource.objects.filter(pk=int(p["source"]), location=loc).first()
    if method == services.DIRECT_POS and (p.get("person") or "").isdigit():
        person = PersonAccount.objects.filter(pk=int(p["person"]), location=loc).first()
    try:
        from apps.finance import prechecks
        repeat = once.find(CentralPayment, p.get("client_token"), request.user) is not None
        with transaction.atomic():
            pay = services.pay_direct(request, location=loc, day=day, method=method, amount=amount,
                                      note=p.get("note", ""), source=source, person=person, shift=p.get("shift", ""),
                                      client_token=p.get("client_token", ""))
            prewarn.saved(request, pay, prechecks.central_payment(loc, day, amount, pay.expense), loc, repeat=repeat)
    except BusinessError as e:
        messages.error(request, str(e))
        return redirect(_home(loc) + "#payments")
    where = (f"هزینه روی «{source.card_label}» در صفحه‌ی کارت‌ها" if method == services.DIRECT_CARD
             else "ردیف «پوز» در گزارش صندوق همان روز")
    messages.success(request, f"پرداخت {format_amount(pay.amount)} ریال به مرکزی ثبت شد و {where} خودکار ساخته شد.")
    return redirect(_home(loc) + "#payments")


@branch_access(write=True)
def payment_edit(request, pk):
    """Edit a direct payment here; the card expense / cash-report row follows in the same save."""
    loc = request.location
    p = get_object_or_404(CentralPayment.objects.select_related("expense__payment_source"), pk=pk, location=loc)
    kind = services.direct_kind(p)
    back = reverse("central:payment_detail", kwargs={"location_code": loc.code, "pk": p.pk})
    if not kind:
        messages.error(request, "این پرداخت از صفحه‌ی خودش (هزینه، کارت یا گزارش صندوق) اصلاح می‌شود.")
        return redirect(back)
    error = None
    if request.method == "POST":
        try:
            amount = parse_amount(request.POST.get("amount", ""), allow_zero=False)
            day = jalali.parse(request.POST["date"]) if kind == services.DIRECT_CARD and request.POST.get("date") else None
            from apps.finance import prechecks
            old = {"amount": p.amount, "date": p.paid_on}
            with transaction.atomic():
                new = services.edit_direct(request, p, amount=amount, day=day,
                                           note=request.POST.get("note") if kind == services.DIRECT_CARD else None)
                if new:                                                                          # T-107d (D-129)
                    prewarn.saved(request, new, prewarn.changed(
                        old, {"amount": new.amount, "date": new.paid_on},
                        prechecks.central_payment(loc, new.paid_on, new.amount, new.expense)), loc)
        except (ValueError, BusinessError) as e:
            error = str(e)
        else:
            messages.success(request, "پرداخت و طرف دیگر آن (هزینه‌ی کارت / ردیف گزارش صندوق) با هم اصلاح شد.")
            return redirect(reverse("central:payment_detail", kwargs={"location_code": loc.code, "pk": new.pk})
                            if new else _home(loc))
    return render(request, "central/payment_edit.html", {"p": p, "kind": kind, "error": error, "back_url": back})


# ------------------------------------------------------------------ owner overview

@owner_required
def owner_overview(request):
    as_of = _day(request) if request.GET.get("date") else None
    today = timezone.localdate()
    locs = list(Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True))
    figures = services.balances([loc for loc in locs if loc.branch_ops_enabled], as_of)
    branches = [{"location": loc, "balance": figures.get(loc.pk)} for loc in locs]
    live = [b["balance"] for b in branches if b["balance"]]
    total = {"invoices": sum(b.invoices for b in live), "payments": sum(b.payments for b in live),
             "returns": sum(b.returns for b in live), "central_expenses": sum(b.central_expenses for b in live),
             "central_staff": sum(b.central_staff for b in live),                 # T-049 (D-058)
             "balance": sum(b.balance for b in live),
             "count": len(live), "of": len(branches)}
    return render(request, "central/owner_overview.html", {
        "branches": branches, "total": total, "as_of": as_of, "day": as_of or today, "is_today": not as_of or as_of >= today,
        "prev_day": (as_of or today) - timedelta(days=1), "next_day": (as_of or today) + timedelta(days=1)})
