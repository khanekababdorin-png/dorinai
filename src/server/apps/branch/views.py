"""Branch-manager pages. Every view is wrapped by branch_access, which scopes it to ONE branch on the server."""
from datetime import timedelta

from django.contrib import messages
from django.db import transaction
from django.db.models import Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.permissions import branch_access
from apps.core import audit, jalali
from apps.core.models import AuditLog
from apps.core.money import format_amount, parse_amount
from . import services
from .forms import ExpenseForm, LegacyReceivableForm, VoidForm
from .models import CashClosing, CashFieldDef, Expense, Receivable, ReceivablePayment


def _today():
    return timezone.localdate()


def _day_from_query(request):
    raw = request.GET.get("date")
    if raw:
        try:
            return jalali.parse(raw)
        except ValueError:
            messages.error(request, "تاریخ نامعتبر بود؛ امروز نمایش داده می‌شود.")
    return _today()


def _expense_initial():
    now = timezone.localtime()
    return {"expense_date": now.date(), "expense_time": now.strftime("%H:%M")}


# ------------------------------------------------------------------ dashboard

@branch_access()
def dashboard(request):
    loc = request.location
    today = _today()
    expenses = Expense.objects.filter(location=loc, expense_date=today).select_related("payment_source", "created_by")
    closings = {c.shift: c for c in CashClosing.objects.filter(location=loc, business_date=today)}
    summary = services.day_summary(loc, today)
    form = ExpenseForm(location=loc, initial=_expense_initial()) if request.can_write else None
    shifts = []
    for value, label in CashClosing.Shift.choices:
        c = closings.get(value)
        shifts.append({"value": value, "label": label, "closing": c,
                       "sales": services.closing_sales(c) if c else None})
    return render(request, "branch/dashboard.html", {
        "today": today, "expenses": expenses, "summary": summary, "form": form, "shifts": shifts})


# ------------------------------------------------------------------ expenses

@branch_access()
def expense_list(request):
    loc = request.location
    day = _day_from_query(request)
    expenses = Expense.objects.filter(location=loc, expense_date=day).select_related("payment_source", "created_by")
    totals_by_source = (expenses.filter(is_void=False).values("payment_source__name", "payment_source__sort_order")
                        .annotate(total=Sum("amount")).order_by("payment_source__sort_order"))
    return render(request, "branch/expense_list.html", {
        "day": day, "prev_day": day - timedelta(days=1), "next_day": day + timedelta(days=1),
        "is_today": day == _today(), "expenses": expenses, "totals_by_source": totals_by_source,
        "summary": services.day_summary(loc, day)})


@branch_access(write=True)
def expense_create(request):
    loc = request.location
    form = ExpenseForm(request.POST or None, location=loc, initial=_expense_initial())
    if request.method == "POST" and form.is_valid() and _date_ok(request, form, "expense_date"):
        d = form.cleaned_data
        with transaction.atomic():
            e = Expense.objects.create(location=loc, expense_date=d["expense_date"], expense_time=d["expense_time"],
                                       amount=d["amount"], description=d["description"].strip(),
                                       payment_source=d["payment_source"], source_note=d["source_note"].strip(),
                                       created_by=request.user)
            audit.log(request, "expense.create", obj=e, location=loc, after=e.snapshot(),
                      summary=f"هزینه {format_amount(e.amount)} ریال — {e.description}")
        messages.success(request, f"هزینه‌ی {format_amount(e.amount)} ریال ثبت شد.")
        if request.POST.get("next") == "dashboard":
            return redirect("branch:dashboard", location_code=loc.code)
        return redirect(f"{_url('branch:expense_list', loc)}?date={jalali.format_input(e.expense_date)}")
    return render(request, "branch/expense_form.html", {"form": form, "title": "ثبت هزینه"})


def _own_expense(request, pk):
    return get_object_or_404(Expense, pk=pk, location=request.location)


@branch_access(write=True)
def expense_edit(request, pk):
    loc = request.location
    e = _own_expense(request, pk)
    if e.is_void:
        raise Http404
    if not services.can_edit_day(request.user, loc, e.expense_date):
        return _window_denied(request, f"{_url('branch:expense_list', loc)}?date={jalali.format_input(e.expense_date)}")
    form = ExpenseForm(request.POST or None, location=loc, initial={
        "expense_date": e.expense_date, "expense_time": e.expense_time.strftime("%H:%M"), "amount": e.amount,
        "description": e.description, "payment_source": e.payment_source, "source_note": e.source_note})
    if request.method == "POST" and form.is_valid() and _date_ok(request, form, "expense_date"):
        d = form.cleaned_data
        before = e.snapshot()
        with transaction.atomic():
            for k in ("expense_date", "expense_time", "amount", "payment_source"):
                setattr(e, k, d[k])
            e.description, e.source_note = d["description"].strip(), d["source_note"].strip()
            e.updated_by, e.updated_at = request.user, timezone.now()
            e.save()
            audit.log(request, "expense.update", obj=e, location=loc, before=before, after=e.snapshot(),
                      summary=f"ویرایش هزینه — {e.description}")
        messages.success(request, "تغییرات هزینه ذخیره شد.")
        return redirect(f"{_url('branch:expense_list', loc)}?date={jalali.format_input(e.expense_date)}")
    return render(request, "branch/expense_form.html", {"form": form, "title": "ویرایش هزینه", "expense": e,
                                                        "history": _history("Expense", e.pk)})


@branch_access(write=True)
def expense_void(request, pk):
    loc = request.location
    e = _own_expense(request, pk)
    if e.is_void:
        raise Http404
    if not services.can_edit_day(request.user, loc, e.expense_date):
        return _window_denied(request, f"{_url('branch:expense_list', loc)}?date={jalali.format_input(e.expense_date)}")
    form = VoidForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        before = e.snapshot()
        with transaction.atomic():
            e.is_void, e.voided_by, e.voided_at = True, request.user, timezone.now()
            e.void_reason = form.cleaned_data["reason"]
            e.save()
            audit.log(request, "expense.void", obj=e, location=loc, before=before, after=e.snapshot(),
                      summary=f"ابطال هزینه {format_amount(e.amount)} ریال. دلیل: {e.void_reason}")
        messages.success(request, "هزینه باطل شد (حذف نشده و در سوابق باقی می‌ماند).")
        return redirect(f"{_url('branch:expense_list', loc)}?date={jalali.format_input(e.expense_date)}")
    return render(request, "branch/void_confirm.html", {
        "form": form, "title": "ابطال هزینه",
        "what": f"{e.description} — {format_amount(e.amount)} ریال"})


# ------------------------------------------------------------------ cash closing

@branch_access()
def closing_list(request):
    loc = request.location
    closings = list(CashClosing.objects.filter(location=loc).select_related("created_by")[:120])
    days = {}
    for c in closings:
        days.setdefault(c.business_date, {})[c.shift] = {"closing": c, "sales": services.closing_sales(c)}
    rows = []
    for day, by_shift in sorted(days.items(), reverse=True):
        complete = all(by_shift.get(s) and by_shift[s]["sales"] is not None for s in (1, 2))
        rows.append({"day": day, "s1": by_shift.get(1), "s2": by_shift.get(2),
                     "total": sum(v["sales"] for v in by_shift.values() if v["sales"] is not None),
                     "complete": complete})
    return render(request, "branch/closing_list.html", {"rows": rows})


def _closing_fields(loc):
    return services.closing_fields(loc)


def _parse_closing_post(request, loc, fields):
    """Reads the closing form. Returns (manual_values, new_receivables, payments, errors, raw)."""
    P = request.POST
    errors, manual, raw = {}, {}, {"values": {}, "rc": [], "rp": []}
    for f in fields:
        if f.kind != CashFieldDef.Kind.MANUAL:
            continue
        v = P.get(f"f_{f.code}", "")
        raw["values"][f.code] = v
        try:
            manual[f.code] = parse_amount(v, allow_negative=f.allow_negative)
        except ValueError as e:
            errors[f.code] = str(e)

    new_rc = []
    for i, (name, phone, amount) in enumerate(zip(P.getlist("rc_name"), P.getlist("rc_phone"), P.getlist("rc_amount"))):
        name, phone, amount = name.strip()[:120], phone.strip()[:30], amount.strip()
        raw["rc"].append({"name": name, "phone": phone, "amount": amount})
        if not (name or phone or amount):
            continue
        try:
            new_rc.append(services.NewReceivableLine(name, phone, parse_amount(amount, allow_zero=False)))
        except ValueError as e:
            errors[f"rc_{i}"] = f"ردیف {jalali.to_fa_digits(i + 1)}: {e}"

    payments = []
    valid_ids = {r.pk for r in services.open_receivables(loc)}
    for i, (rid, amount) in enumerate(zip(P.getlist("rp_receivable"), P.getlist("rp_amount"))):
        rid, amount = rid.strip(), amount.strip()
        raw["rp"].append({"receivable": rid, "amount": amount})
        if not (rid or amount):
            continue
        if not rid.isdigit() or int(rid) not in valid_ids:
            errors[f"rp_{i}"] = f"ردیف {jalali.to_fa_digits(i + 1)}: طلب مشتری را انتخاب کنید."
            continue
        try:
            payments.append(services.PaymentLine(int(rid), parse_amount(amount, allow_zero=False)))
        except ValueError as e:
            errors[f"rp_{i}"] = f"ردیف {jalali.to_fa_digits(i + 1)}: {e}"
    # Two lines paying the same receivable are merged so the remaining-balance check sees the total.
    merged = {}
    for p in payments:
        merged[p.receivable_id] = merged.get(p.receivable_id, 0) + p.amount
    payments = [services.PaymentLine(k, v) for k, v in merged.items()]
    raw["note"] = P.get("note", "").strip()[:500]
    return manual, new_rc, payments, errors, raw


def _pad(lines, n, blank):
    return lines + [dict(blank) for _ in range(max(0, n - len(lines)))]


@branch_access(write=True)
def closing_form(request, pk=None):
    loc = request.location
    closing = get_object_or_404(CashClosing, pk=pk, location=loc) if pk else None
    fields = _closing_fields(loc)
    errors, raw = {}, {"values": {}, "rc": [], "rp": [], "note": ""}

    if closing:
        if not services.can_edit_day(request.user, loc, closing.business_date):
            return _window_denied(request, reverse("branch:closing_detail", kwargs={"location_code": loc.code, "pk": closing.pk}))
        business_date, shift = closing.business_date, closing.shift
        amounts = services.closing_amounts(closing)
        raw["values"] = {code: format_amount(v) for code, v in amounts.items()}
        raw["note"] = closing.note
    else:
        shift = request.GET.get("shift") or request.POST.get("shift")
        if shift not in ("1", "2"):
            messages.error(request, "شیفت را انتخاب کنید.")
            return redirect("branch:dashboard", location_code=loc.code)
        shift = int(shift)
        try:
            business_date = jalali.parse(request.POST.get("business_date") or request.GET.get("date")) \
                if (request.POST.get("business_date") or request.GET.get("date")) else _today()
        except ValueError as e:
            errors["business_date"] = str(e)
            business_date = _today()
        existing = CashClosing.objects.filter(location=loc, business_date=business_date, shift=shift).first()
        if existing and request.method == "GET":
            messages.info(request, "گزارش این شیفت قبلاً ثبت شده است؛ صفحه‌ی ویرایش باز شد.")
            return redirect("branch:closing_edit", location_code=loc.code, pk=existing.pk)

    if request.method == "POST":
        manual, new_rc, payments, perr, praw = _parse_closing_post(request, loc, fields)
        errors.update(perr)
        raw = praw
        if not errors:
            try:
                closing = services.save_closing(request, location=loc, closing=closing, business_date=business_date,
                                                shift=shift, manual_values=manual, new_receivables=new_rc,
                                                payments=payments, note=raw["note"])
            except services.BusinessError as e:
                errors["__all__"] = str(e)
            else:
                messages.success(request, f"گزارش صندوق {closing.get_shift_display()} ذخیره شد.")
                return redirect("branch:closing_detail", location_code=loc.code, pk=closing.pk)

    rows = []
    for f in fields:
        rows.append({"field": f, "raw": raw["values"].get(f.code, ""), "error": errors.get(f.code)})
    line_errors = [v for k, v in errors.items() if k.startswith(("rc_", "rp_"))]
    return render(request, "branch/closing_form.html", {
        "closing": closing, "business_date": business_date, "shift": shift,
        "shift_label": dict(CashClosing.Shift.choices)[shift], "rows": rows,
        "rc_lines": _pad(raw["rc"], 2, {"name": "", "phone": "", "amount": ""}),
        "rp_lines": _pad(raw["rp"], 2, {"receivable": "", "amount": ""}),
        "open_receivables": services.open_receivables(loc), "note": raw.get("note", ""),
        "errors": errors, "line_errors": line_errors, "date_error": errors.get("business_date"),
        "form_error": errors.get("__all__"),
        "existing_created": closing.receivables_created.filter(is_void=False) if closing else [],
        "existing_paid": closing.receivable_payments.filter(is_void=False).select_related("receivable") if closing else [],
    })


@branch_access()
def closing_detail(request, pk):
    loc = request.location
    closing = get_object_or_404(CashClosing.objects.select_related("created_by", "updated_by"), pk=pk, location=loc)
    amounts, totals = services.closing_figures(closing)
    sales = totals["sales"]
    rows = [{"field": f, "amount": amounts.get(f.code)} for f in _closing_fields(loc)]
    return render(request, "branch/closing_detail.html", {
        "closing": closing, "rows": rows, "sales": sales, "amounts": amounts, "totals": totals,
        "can_edit": services.can_edit_day(request.user, loc, closing.business_date),
        "created": closing.receivables_created.all(),
        "paid": closing.receivable_payments.select_related("receivable"),
        "history": _history("CashClosing", closing.pk)})


# ------------------------------------------------------------------ receivables

@branch_access()
def receivable_list(request):
    loc = request.location
    show = request.GET.get("show", "open")
    qs = Receivable.objects.filter(location=loc).prefetch_related("payments").select_related("closing")
    items = []
    for r in qs:
        paid = sum(p.amount for p in r.payments.all() if not p.is_void)
        r.paid_cached, r.remaining_cached = paid, r.amount - paid
        is_open = not r.is_void and r.remaining_cached > 0
        if (show == "open" and is_open) or show == "all":
            items.append(r)
    open_total = sum(r.remaining_cached for r in qs if not r.is_void and r.remaining_cached > 0)
    return render(request, "branch/receivable_list.html", {"items": items, "show": show, "open_total": open_total})


@branch_access()
def receivable_detail(request, pk):
    r = get_object_or_404(Receivable, pk=pk, location=request.location)
    return render(request, "branch/receivable_detail.html", {
        "r": r, "payments": r.payments.select_related("closing", "created_by"),
        "history": _history("Receivable", r.pk)})


@branch_access(write=True)
def receivable_create(request):
    loc = request.location
    form = LegacyReceivableForm(request.POST or None, initial={"created_on": _today()})
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        with transaction.atomic():
            r = Receivable.objects.create(location=loc, customer_name=d["customer_name"].strip(),
                                          customer_phone=d["customer_phone"].strip(), amount=d["amount"],
                                          created_on=d["created_on"], origin=Receivable.Origin.LEGACY,
                                          note=d["note"].strip(), created_by=request.user)
            audit.log(request, "receivable.create", obj=r, location=loc, after=r.snapshot(),
                      summary=f"ثبت طلب قبلی {format_amount(r.amount)} ریال ({r.customer_label}).")
        messages.success(request, "طلب ثبت شد. اکنون می‌توانید وصول آن را در گزارش صندوق ثبت کنید.")
        return redirect("branch:receivable_list", location_code=loc.code)
    return render(request, "branch/receivable_form.html", {"form": form})


@branch_access(write=True)
def receivable_void(request, pk):
    r = get_object_or_404(Receivable, pk=pk, location=request.location)
    form = VoidForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.void_receivable(request, r, form.cleaned_data["reason"])
        except services.BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "طلب باطل شد.")
        return redirect("branch:receivable_detail", location_code=request.location.code, pk=r.pk)
    return render(request, "branch/void_confirm.html", {
        "form": form, "title": "ابطال طلب", "what": f"{r.customer_label} — {format_amount(r.amount)} ریال"})


@branch_access(write=True)
def payment_void(request, pk):
    p = get_object_or_404(ReceivablePayment.objects.select_related("receivable"), pk=pk,
                          receivable__location=request.location)
    form = VoidForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.void_payment(request, p, form.cleaned_data["reason"])
        except services.BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "پرداخت باطل شد و مانده‌ی بدهی به‌روز شد.")
        return redirect("branch:receivable_detail", location_code=request.location.code, pk=p.receivable_id)
    return render(request, "branch/void_confirm.html", {
        "form": form, "title": "ابطال وصول طلب",
        "what": f"{p.receivable.customer_label} — {format_amount(p.amount)} ریال"})


# ------------------------------------------------------------------ helpers

def _url(name, loc):
    return reverse(name, kwargs={"location_code": loc.code})


def _date_ok(request, form, field):
    """Edit-window check for a date entered in a form (branch managers only; the owner has no limit)."""
    if services.can_edit_day(request.user, request.location, form.cleaned_data[field]):
        return True
    form.add_error(field, services.edit_window_message())
    return False


def _window_denied(request, back_url):
    messages.error(request, services.edit_window_message())
    return redirect(back_url)


def _history(object_type, pk):
    return AuditLog.objects.filter(object_type=object_type, object_id=str(pk)).select_related("actor")
