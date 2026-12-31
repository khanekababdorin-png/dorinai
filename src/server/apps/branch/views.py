"""Branch-manager pages. Every view is wrapped by branch_access, which scopes it to ONE branch on the server."""
from datetime import timedelta

from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.permissions import branch_access
from apps.core import audit, jalali, once, prewarn
from apps.core.db import lock_location
from apps.core.deleted import hide_deleted
from apps.core.models import AuditLog
from apps.core.names import OWNER
from apps.core.nexturl import follow_next, safe_next
from apps.core.money import format_amount, parse_amount
from apps.central import services as central_services
from apps.files.services import attachments_for
from apps.personnel import services as personnel_services
from apps.personnel.payments import is_staff_payment, payment_rows, void_payment
from . import review, services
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
def more(request):
    """T-086 (owner): the branch's «بیشتر» — suppliers, personnel, file sending (menu items until T-086) and the
    password change. Same page for the manager, a partner and the owner (each sees only what it may open)."""
    from apps.core.context_processors import branch_more_items
    items = branch_more_items(request.location)
    if not request.user.is_owner:
        items.append(("تغییر رمز", reverse("accounts:password_change")))
    return render(request, "core/more.html", {"sections": [{"title": "", "items": items}],
                                              "title": f"بیشتر — شعبه {request.location.name}"})


@branch_access()
def dashboard(request):
    """Tab 1 «گزارش صندوق»: today's shift boxes and day total (T-007), then — for the day picked in the Jalali date
    picker (default today, T-008) — the daily sales of that Jalali month up to that day and the month-to-date total
    (services.month_sales, read only). Expenses and sources are on tab 2."""
    from apps.central.services import balance as central_balance
    loc = request.location
    today = _today()
    day = _day_from_query(request)
    if not services.future_allowed(request.user, day):          # T-040 (D-050): a future day = owner only
        messages.error(request, f"تاریخ آینده فقط برای {OWNER} قابل نمایش است؛ امروز نمایش داده می‌شود.")
        day = today
    closings = {c.shift: c for c in CashClosing.objects.filter(location=loc, business_date=today, is_void=False)}
    return render(request, "branch/dashboard.html", {
        "today": today, "summary": services.day_summary(loc, today), "shifts": _shift_cards(loc, today, closings),
        "day": day, "prev_day": day - timedelta(days=1), "next_day": day + timedelta(days=1), "is_today": day >= today,
        "month": services.month_sales(loc, day),
        "central_balance": central_balance(loc),      # T-025: debt card, THE ONE balance (apps/central)
        "partner_report": _partner_report(loc, day) if request.user.is_partner else None})   # T-066 (D-083)


# ------------------------------------------------------------------ T-028: «گزارش صندوق» (one box per day)

def _cash_url(loc, day, anchor="", col=None):
    return (f"{_url('branch:cash', loc)}?date={jalali.format_input(day)}" + (f"&col={col}" if col else "")
            + (f"#{anchor}" if anchor else ""))


def _show_col(request, grid):
    """T-037 (owner): the column shown on a phone stays the one the user was on (after a save, ?col=); else the
    grid's default."""
    raw = request.POST.get("show_col") or request.GET.get("col") or ""
    return int(raw) if raw in ("1", "2", "3") else grid.default_col


def _render_cash(request, day, post=None, errors=None):
    from . import cash
    loc = request.location
    today = _today()
    try:
        upto = jalali.parse(request.GET["upto"]) if request.GET.get("upto") else today
    except ValueError:
        upto = today
    upto = min(upto, max(today, day))
    # T-089 (owner): «همه‌ی روزها» runs up to today (also after the open day) and at least 14 days before it
    past = max(45, (upto - day).days + 15) if upto >= day else 45
    rc, rp = cash.day_entries(loc, day)
    mark, changed_after = cash.final_mark(loc, day)
    window = cash.page_window(loc, day, upto, past=past)   # T-071: the past-days list read once
    grid = cash.cash_grid(loc, day, post=post, errors=errors, window=window)
    _central_debts_on_grid(request.user, loc, grid)                  # T-092b
    editing = set()
    if post is not None:            # after an error: the rows that were open stay open
        editing = set(post.getlist("open_row"))
    elif request.GET.get("edit"):
        editing = {request.GET["edit"]}
    editing |= {r.key for r in grid.rows if any(c.error for c in r.cells)}
    return render(request, "branch/cash.html", {
        **_sales_box(request, loc, day),                              # T-093f: the sales file of this day

        "day": day, "prev_day": day - timedelta(days=1), "next_day": day + timedelta(days=1),
        "is_today": day >= today, "grid": grid, "editing": editing, "show_col": _show_col(request, grid),
        "rc_entries": rc, "rp_entries": rp, "final": mark, "changed_after_final": changed_after,
        "days": cash.past_days(loc, upto, n=past, window=window), "upto": upto, "upto_is_today": upto == today,
        "older": upto - timedelta(days=past),
        "can_edit_day": request.can_write and services.can_edit_day(request.user, loc, day),
        "moves": _cash_moves(grid),                                   # T-066 (D-086): day tools
        "cleared": services.cleared_closings(loc, day) if not grid.closings else [],
        "charcoal": _charcoal_cells(loc, day, post, errors),           # T-068 (D-089): kilograms, never money
        "cash_note": services.cash_note(loc, day) if services.sees_cash_note(request.user) else None,     # T-100
        "sees_cash_note": services.sees_cash_note(request.user),
    })


def _sales_box(request, loc, day):
    """T-093f (owner): the box under «مصرف ذغال» — the sales file of the open day (salesfiles owns every rule).
    T-105: no choice is waiting any more (the app finds the date itself)."""
    from apps.salesfiles.views import can_see_box, day_box
    if not can_see_box(request.user, loc):
        return {}
    return day_box(request, loc, day)


def _central_debts_on_grid(user, loc, grid):
    """T-092b (owner): central's current debt beside each «پوز X» row on a central account whose counterparty the
    owner ticked for this branch manager (parties.services.manager_central_debts; nothing for anyone else)."""
    from apps.parties.services import central_debt_text, manager_central_debts
    debts = manager_central_debts(user, loc)
    if not debts:
        return
    for r in grid.rows:
        if r.kind == "person" and r.group == "central" and r.counterparty_id in debts:
            r.debt_text = central_debt_text(debts[r.counterparty_id])


def _central_debt_warnings(request, loc, day):
    """T-092b: after a saved cash report, the neutral «more than the debt» note for each ticked central counterparty
    paid on this day's report (never for an unticked one; never blocks)."""
    from apps.branch.models import CashClosingPersonLine
    from apps.parties.services import central_debt_overpaid, manager_central_debts
    debts = manager_central_debts(request.user, loc)
    if not debts:
        return
    paid = set(CashClosingPersonLine.objects.filter(
        services.counted_q(), closing__location=loc, closing__business_date=day, superseded_at__isnull=True,
        account__location__isnull=True, account__counterparty_id__in=list(debts)).values_list("account__counterparty_id", flat=True))
    for cp in sorted(paid):
        w = central_debt_overpaid(request.user, loc, cp)
        if w:
            messages.warning(request, w)


def _charcoal_cells(loc, day, post, errors):
    """T-068: the «مصرف ذغال» row — one cell per column (1 ناهار, 2 شام, 3 جمع کل); after an error the typed text."""
    row = services.charcoal_of(loc, day)
    vals = row.values() if row else (None, None, None)
    cells = []
    for i, v in enumerate(vals, start=1):
        raw = post.get(f"cc_{i}", "") if post is not None else ("" if v is None else jalali.to_fa_digits(format(v.normalize(), "f")).replace(".", "٫"))
        cells.append({"col": i, "name": f"cc_{i}", "raw": raw, "saved": v})
    unit = services.charcoal_unit(post) if post is not None else "kg"     # T-072: after an error the chosen unit stays
    units = [{"value": k, "label": lbl, "selected": k == unit} for k, (lbl, _) in services.CHARCOAL_UNITS.items()]
    return {"cells": cells, "error": (errors or {}).get("cc", ""), "units": units}


def _cash_moves(grid):
    """T-066 (D-086): for each column with a SAVED report, the two buttons «→ other column» (display only; the rule
    and its checks are services.move_cash_column)."""
    out = []
    for c in grid.columns:
        if c["closing"] is None:
            continue
        out.append({"col": c["col"], "label": c["label"],
                    "targets": [{"col": t["col"], "label": t["label"], "swap": t["closing"] is not None}
                                for t in grid.columns if t["col"] != c["col"]]})
    return out


def _partner_report(loc, day):
    """T-066, T-093c (owner, D-111): the branch's shortages, shown on the branch dashboard to a PARTNER only (the owner
    has them on the owner dashboard; managers do not see this box). EVERY shortage, however small: the day's own shortage
    of each card (also when the month as a whole has a surplus) and the one since the 1st. A figure that is not entered
    is «داده ثبت نشده», never «no shortage». Read only."""
    from apps.finance.cards import card_sources
    from apps.finance.services import card_day, card_shortage_applies, ledgers_for, month_to_date
    from .cash import day_total, page_window
    ledgers = ledgers_for(card_sources(loc))          # T-071: the branch's cards / reports read once
    window = page_window(loc, day)
    cards, missing = [], []
    for c in month_to_date(loc, day, ledgers, window):
        if c.source is None or not card_shortage_applies(c.source):
            continue
        diff = card_day(c.source, day, ledgers.get(c.source.pk)).diff
        if diff is None:
            missing.append(c)
        if c.shortage or (diff is not None and diff < 0):
            cards.append({"label": c.label, "day": -diff if diff is not None and diff < 0 else None, "month": c.shortage})
    t = day_total(loc, day, window)
    return {"card_shortages": cards, "cards_missing": missing, "cash_shortage": services.day_shortage(loc, day),
            "cash_missing": not t.has_report or t.over_short is None or not t.slips, "day": day}


@branch_access()
def cash_report(request):
    """T-028 (owner, ui-redesign-v2.md §2.1): «گزارش صندوق» — the day's box like docs/forms/cash.jpg, every row with
    its own edit button (also after «ثبت نهایی»), the edit log, and the past days below. Read: every user of the
    branch; manager and owner edit any day as can_edit_day allows (pilot: any day, owner: always)."""
    day = _day_from_query(request)
    if not services.future_allowed(request.user, day):        # T-040 (D-050): a future day = owner only
        messages.error(request, f"تاریخ آینده فقط برای {OWNER} قابل نمایش و ثبت است؛ امروز نمایش داده می‌شود.")
        day = _today()
    return _render_cash(request, day)


def _cash_post_day(request):
    try:
        day = jalali.parse(request.POST.get("date") or "")
    except ValueError:
        return None
    return day if services.future_allowed(request.user, day) else None     # T-040 (D-050)


@require_POST
@branch_access(write=True)
def cash_note_save(request):
    """T-100 (owner): the optional «توضیحات» at the bottom of the night's cash report. Never required, no amount."""
    loc = request.location
    day = _cash_post_day(request)
    if day is None:
        messages.error(request, "تاریخ نامعتبر است یا در آینده است.")
        return redirect("branch:cash", location_code=loc.code)
    try:
        services.save_cash_note(request, loc, day, request.POST.get("text", ""))
    except services.BusinessError as e:
        messages.error(request, f"{e} چیزی ذخیره نشد.")
    else:
        messages.success(request, "توضیحات ذخیره شد.")
    return redirect(_cash_url(loc, day, anchor="cash-note"))


@require_POST
@branch_access(write=True)
def cash_save(request):
    """Saves the box (every column through services.save_closing). With «ثبت نهایی» the day also gets the
    display-only final mark (no lock)."""
    from . import cash
    loc = request.location
    day = _cash_post_day(request)
    if day is None:
        messages.error(request, "تاریخ نامعتبر است یا در آینده است.")
        return redirect("branch:cash", location_code=loc.code)
    # T-068 (D-089): «مصرف ذغال» (kilograms, never money) is checked first and saved together with the box
    try:
        charcoal = services.charcoal_from_post(request.POST)
    except services.BusinessError as e:
        messages.error(request, f"{e} چیزی ذخیره نشد.")
        return _render_cash(request, day, post=request.POST, errors={"cc": str(e)})
    from apps.finance import prechecks
    before = prechecks.cash_state(loc, day)
    try:
        with transaction.atomic():
            result = cash.save_cash_grid(request, loc, day, request.POST)
            if "__saved__" in result:
                box = result["__saved__"]
                result["__saved__"] = services.save_charcoal(request, loc, day, charcoal,
                                                             services.charcoal_unit(request.POST)) or box
                if box:                                  # T-107d: asked last, before the commit, one window
                    prewarn.saved(request, cash.main_closing(loc, day), prechecks.cash_report(loc, day, before), loc)
    except services.BusinessError as e:
        result = {"__all__": str(e)}
    if "__saved__" not in result:
        if "__all__" in result:
            messages.error(request, result["__all__"])
        else:
            messages.error(request, "برخی مبالغ نیاز به اصلاح دارند. خانه‌های قرمز را بررسی کنید. چیزی ذخیره نشد.")
        return _render_cash(request, day, post=request.POST, errors=result)
    final = request.POST.get("final") == "1"
    if final:
        if not CashClosing.objects.filter(location=loc, business_date=day, is_void=False).exists():
            messages.error(request, "هنوز گزارشی برای این روز ثبت نشده است؛ ثبت نهایی انجام نشد.")
            return redirect(_cash_url(loc, day))
        with transaction.atomic():
            cash.mark_final(request, loc, day)
        messages.success(request, "گزارش صندوق ذخیره و «ثبت نهایی» شد. ویرایش همچنان ممکن است و در سابقه ثبت می‌شود.")
    else:
        messages.success(request, "گزارش صندوق ذخیره شد." if result["__saved__"] else "تغییری برای ذخیره نبود.")
    if result["__saved__"]:
        _central_debt_warnings(request, loc, day)                    # T-092b
    # T-054 (D-065): never blocks; the owner gets an alert. T-066 (D-085): managers no longer see the warning
    w = services.shortage_warning(loc, day) if request.user.sees_shortage_alerts else ""
    if w:
        messages.warning(request, w)
    col = request.POST.get("show_col", "")
    return redirect(_cash_url(loc, day, "cash", col if col in ("1", "2", "3") else None))


@require_POST
@branch_access(write=True)
def cash_day_tools(request):
    """T-066 (owner, D-086): «انتقال ستون» (move=<src>-<dst>), «پاک کردن این روز» (clear=1) and its «برگشت» (undo=1).
    Manager and owner, every branch; the edit-window rule and every check live in services."""
    from . import cash as cash_mod
    loc = request.location
    day = _cash_post_day(request)
    if day is None:
        messages.error(request, "تاریخ نامعتبر است یا در آینده است.")
        return redirect("branch:cash", location_code=loc.code)
    p = request.POST
    try:
        if p.get("move"):
            src, _, dst = p["move"].partition("-")
            if not (src.isdigit() and dst.isdigit()):
                raise services.BusinessError("ستون نامعتبر است.")
            labels = services.COLUMN_LABELS
            swapped = services.move_cash_column(request, loc, day, int(src), int(dst))
            messages.success(request, f"ستون «{labels.get(int(src), '')}» و «{labels.get(int(dst), '')}» جابه‌جا شدند."
                             if swapped else f"ستون «{labels.get(int(src), '')}» به «{labels.get(int(dst), '')}» منتقل شد. "
                             "برای برگشت، همین دکمه را در جهت مخالف بزنید.")
        elif p.get("file_slips"):                                    # T-107d (D-129): only by this tap, never by itself
            seen = p["file_slips"]
            total = cash_mod.take_file_slips(request, loc, day, int(seen) if seen.isascii() and seen.isdigit() else -1)
            messages.success(request, f"جمع فایل فروش ({format_amount(total)} ریال) «کل فیش» این روز شد.")
        elif p.get("clear"):
            n = services.clear_cash_day(request, loc, day, p.get("reason", ""))
            messages.success(request, f"گزارش این روز پاک شد ({jalali.to_fa_digits(n)} ستون). در سابقه ثبت شد و با "
                                      "«برگشت» برمی‌گردد.")
        elif p.get("undo"):
            services.undo_clear_cash_day(request, loc, day)
            messages.success(request, "گزارش این روز برگردانده شد.")
        else:
            messages.error(request, "کاری انتخاب نشده است.")
    except services.BusinessError as e:
        messages.error(request, str(e))
    return redirect(_cash_url(loc, day, "cash"))


# ------------------------------------------------------------------ expenses

@branch_access()
def expense_list(request):
    loc = request.location
    day = _day_from_query(request)
    day_qs = Expense.objects.filter(location=loc, expense_date=day)
    every = services.with_central_used(day_qs.select_related("payment_source", "created_by", "employee"))
    # T-090: the owner's deletes leave the LIST only; the per-source totals below read every row (is_void filter)
    shown = set(hide_deleted(day_qs).values_list("pk", flat=True))
    expenses = [e for e in every if e.pk in shown]
    # Per-source totals leave out the part paid to the central office (owner decision 1405/09/21).
    by_source = {}
    for e in every:
        if e.is_void:
            continue
        key = (e.payment_source.sort_order, e.payment_source.name)
        by_source[key] = by_source.get(key, 0) + e.amount - e.central_used
    totals_by_source = [{"payment_source__name": name, "total": total}
                        for (_, name), total in sorted(by_source.items())]
    return render(request, "branch/expense_list.html", {
        "day": day, "prev_day": day - timedelta(days=1), "next_day": day + timedelta(days=1),
        "is_today": day == _today(), "expenses": expenses, "totals_by_source": totals_by_source,
        "summary": services.day_summary(loc, day)})


@branch_access(write=True)
def expense_create(request):
    loc = request.location
    form = ExpenseForm(request.POST or None, location=loc, initial=_expense_initial())
    token = request.POST.get("client_token")
    done = once.find(Expense, token, request.user)              # T-107a part 3: a second tap = the first record
    if done is not None and form.is_valid():
        d = form.cleaned_data
        if done.is_void or done.form_hash != _form_hash(loc, d):
            form.add_error(None, "این فرم قبلاً یک بار ثبت شده است و چیز تازه‌ای ذخیره نشد. اگر ثبت دیگری می‌خواهید، "
                                 "دوباره «ذخیره» را بزنید.")
            token = None
        else:
            messages.success(request, f"هزینه‌ی {format_amount(done.amount)} ریال ثبت شد.")
            return redirect(f"{_url('branch:expense_list', loc)}?date={jalali.format_input(done.expense_date)}")
    if request.method == "POST" and form.is_valid() and _date_ok(request, form, "expense_date") \
            and _salary_ok(request, form):
        d = form.cleaned_data
        with transaction.atomic():
            lock_location(loc)
            if once.find(Expense, token, request.user) is not None:      # saved while this request waited for the lock
                return expense_create(request, location_code=loc.code)
            e = Expense(client_token=once.clean(token), form_hash=_form_hash(loc, d), location=loc, expense_date=d["expense_date"], expense_time=d["expense_time"],
                        amount=d["amount"], description=d["description"].strip(),
                        payment_source=d["payment_source"], source_note=d["source_note"].strip(),
                        created_by=request.user)
            personnel_services.link_expense(e, personnel_services.parse_month(d.get("salary_month")),   # T-011/T-011a
                                            divert=True)        # T-042: last month not settled -> its settlement
            e.save()
            audit.log(request, "expense.create", obj=e, location=loc, after=e.snapshot(),
                      summary=f"هزینه {format_amount(e.amount)} ریال — {e.description}")
            review.on_expense_saved(request, e)    # owner oversight: marks only, never waits or blocks
            from apps.finance import prechecks                   # T-107d (D-129): one window, also the T-036 duplicate
            prewarn.saved(request, e, prechecks.expense(loc, e.payment_source, e.expense_date, e.amount, e.category,
                                                        e.description, exclude=e.pk), loc)
        messages.success(request, f"هزینه‌ی {format_amount(e.amount)} ریال ثبت شد.")
        from apps.warehouse.bought_views import ask_same           # T-110 (D-130): the money of a waiting goods invoice?
        asked = ask_same(request, e, f"{_url('branch:expense_list', loc)}?date={jalali.format_input(e.expense_date)}")
        if asked is not None:
            return asked
        if request.POST.get("next") == "dashboard":
            return redirect("branch:dashboard", location_code=loc.code)
        if request.POST.get("next") == "sources":       # tab 2 «خرج‌کردها و موجودی کارت‌ها» (T-007)
            return redirect(f"{_url('finance:sources', loc)}?date={jalali.format_input(e.expense_date)}")
        return redirect(f"{_url('branch:expense_list', loc)}?date={jalali.format_input(e.expense_date)}")
    return render(request, "branch/expense_form.html", {"form": form, "title": "ثبت هزینه",
                                                        "form_token": token or once.new()})


def _form_hash(loc, d):
    return once.digest("branch", loc.pk, *(d.get(k) for k in ("expense_date", "expense_time", "amount", "description",
                                                              "payment_source", "source_note", "salary_month")))


def _own_expense(request, pk):
    return get_object_or_404(Expense, pk=pk, location=request.location)


@follow_next
@branch_access(write=True)
def expense_edit(request, pk):
    loc = request.location
    e = _own_expense(request, pk)
    if e.is_void:
        raise Http404
    if not services.can_edit_day(request.user, loc, e.expense_date):
        return _window_denied(request, f"{_url('branch:expense_list', loc)}?date={jalali.format_input(e.expense_date)}")
    from apps.warehouse.bought_views import made_redirect
    made = made_redirect(request, e)                                 # T-110 (D-130): corrected with its goods invoice
    if made is not None:
        return made
    if request.method == "GET" and is_staff_payment(e):              # T-107a (D-126): its own small page
        q = request.GET.urlencode()
        return redirect(reverse("branch:staff_payment", args=[loc.code, e.pk]) + (f"?{q}" if q else ""))
    if request.method == "POST" and e.staff_split:       # T-107a: two rows = one payment, never one half alone
        messages.error(request, "این پرداخت دو بخش دارد؛ در همین صفحه با هم اصلاح کنید. چیزی ذخیره نشد.")
        return redirect("branch:staff_payment", loc.code, e.pk)
    form = ExpenseForm(request.POST or None, location=loc, current_source=e.payment_source, initial={
        "expense_date": e.expense_date, "expense_time": e.expense_time.strftime("%H:%M"), "amount": e.amount,
        "description": e.description, "payment_source": e.payment_source, "source_note": e.source_note,
        "salary_month": f"{e.salary_jyear}/{e.salary_jmonth:02d}" if e.salary_jyear else ""})
    if request.method == "POST" and form.is_valid() and _date_ok(request, form, "expense_date")             and _central_ok(form, e, request.user) and _salary_ok(request, form, e):
        d = form.cleaned_data
        before = e.snapshot()
        try:
            with transaction.atomic():
                lock_location(loc)          # T-101 (finance-reviewer): the guard again, under the branch lock
                central_services.check_expense_change(Expense.objects.get(pk=e.pk), new_amount=d["amount"],
                                                      new_date=d["expense_date"], user=request.user)
                stored = Expense.objects.select_related("employee").get(pk=e.pk)     # T-101 B2: link by id
                for k in ("expense_date", "expense_time", "amount", "payment_source"):
                    setattr(e, k, d[k])
                e.description, e.source_note = d["description"].strip(), d["source_note"].strip()
                e.updated_by, e.updated_at = request.user, timezone.now()
                personnel_services.link_expense(e, personnel_services.parse_month(d.get("salary_month")),   # T-011/T-011a
                                                stored=stored)
                e.save()
                audit.log(request, "expense.update", obj=e, location=loc, before=before, after=e.snapshot(),
                          summary=f"ویرایش هزینه — {e.description}")
                review.on_expense_saved(request, e)
                # T-029 / T-101 (D-119): the payments that follow it (supplier payment: barat + central payment)
                central_services.sync_auto_payment(request, e, old_amount=before["amount"])
                from apps.finance import prechecks               # T-107d: only about what was changed
                warns = prechecks.expense(loc, e.payment_source, e.expense_date, e.amount, e.category, e.description,
                                          exclude=e.pk)
                moved = stored.payment_source_id != e.payment_source_id
                prewarn.saved(request, e, prewarn.changed(
                    {"amount": stored.amount, "date": stored.expense_date},
                    {"amount": -1 if moved else e.amount, "date": e.expense_date}, warns), loc)
        except services.BusinessError as err:          # T-049: e.g. the central-staff double-use guard; nothing saved
            form.add_error(None, f"{err} چیزی ذخیره نشد.")
        else:
            messages.success(request, "تغییرات هزینه ذخیره شد.")
            return redirect(f"{_url('branch:expense_list', loc)}?date={jalali.format_input(e.expense_date)}")
    mismatch = central_services.doc_mismatch(e)       # T-101: an old mismatched document — the owner picks
    return render(request, "branch/expense_form.html", {"form": form, "title": "ویرایش هزینه", "expense": e,
                                                        "files": attachments_for(e), "link": f"expense:{e.pk}",
                                                        "history": _history("Expense", e.pk),
                                                        "mismatch": bool(mismatch),
                                                        "resolve_options": (central_services.resolve_options(e)
                                                                            if mismatch and request.user.is_owner
                                                                            else []),
                                                        "mismatch_message": (central_services.mismatch_message(request.user)
                                                                             if mismatch else "")})


@require_POST
@branch_access(write=True)
def expense_resolve(request, pk):
    """T-101 (owner only): pick the right figure of an old mismatched supplier / central payment document."""
    loc = request.location
    e = _own_expense(request, pk)
    try:
        central_services.resolve_doc(request, e, request.POST.get("pick", ""))
    except services.BusinessError as err:
        messages.error(request, str(err))
    else:
        messages.success(request, "مبلغ درست انتخاب شد؛ هزینه، تسویه و پرداخت به مرکزی اکنون یکی هستند.")
    return redirect(reverse("branch:expense_edit", args=[loc.code, e.pk]))


@follow_next
@branch_access(write=True)
def expense_void(request, pk):
    loc = request.location
    e = _own_expense(request, pk)
    if e.is_void:
        raise Http404
    if not services.can_edit_day(request.user, loc, e.expense_date):
        return _window_denied(request, f"{_url('branch:expense_list', loc)}?date={jalali.format_input(e.expense_date)}")
    from apps.warehouse.bought_views import made_redirect
    made = made_redirect(request, e)                                 # T-110 (D-130)
    if made is not None:
        return made
    form = VoidForm(request.POST or None)
    rows = payment_rows(e) if is_staff_payment(e) else [e]
    if request.method == "POST" and form.is_valid() and is_staff_payment(e):
        try:                          # T-107a (D-126): ONE payment — both rows of a split one together
            done = void_payment(request, e, form.cleaned_data["reason"])
        except services.BusinessError as err:
            messages.error(request, str(err))
        else:
            messages.success(request, f"پرداخت {format_amount(sum(x.amount for x in done))} ریال باطل شد (حذف نشده و "
                                      "در سوابق باقی می‌ماند).")
        return redirect(f"{_url('branch:expense_list', loc)}?date={jalali.format_input(e.expense_date)}")
    if request.method == "POST" and form.is_valid():
        before = e.snapshot()
        try:
            with transaction.atomic():
                lock_location(loc)          # T-101 (finance-reviewer): the guard is checked under the branch lock
                e = Expense.objects.get(pk=e.pk)
                central_services.check_expense_change(e, voiding=True, user=request.user)
                e.is_void, e.voided_by, e.voided_at = True, request.user, timezone.now()
                e.void_reason = form.cleaned_data["reason"]
                e.save()
                audit.log(request, "expense.void", obj=e, location=loc, before=before, after=e.snapshot(),
                          summary=f"ابطال هزینه {format_amount(e.amount)} ریال. دلیل: {e.void_reason}")
                central_services.sync_auto_payment(request, e)     # T-029 / T-101: its followers are voided too
        except services.BusinessError as err:
            messages.error(request, str(err))
            return redirect(f"{_url('branch:expense_list', loc)}?date={jalali.format_input(e.expense_date)}")
        messages.success(request, "هزینه باطل شد (حذف نشده و در سوابق باقی می‌ماند).")
        return redirect(f"{_url('branch:expense_list', loc)}?date={jalali.format_input(e.expense_date)}")
    return render(request, "branch/void_confirm.html", {
        "form": form, "title": "ابطال هزینه",
        "what": " + ".join(f"{x.description} — {format_amount(x.amount)} ریال" for x in rows),
        "note": ("این یک پرداخت در دو ردیف است؛ هر دو ردیف با هم باطل می‌شوند." if len(rows) > 1 else ""),
        "back_url": safe_next(request) or f"{_url('branch:expense_list', loc)}?date={jalali.format_input(e.expense_date)}"})


@follow_next
@branch_access(write=True)
def expense_delete(request, pk):
    """T-037 old link. (Superseded 1405/10/04 (2026-12-25), T-090 / D-106: no hard delete any more — the owner goes to
    «حذف مالک» (owner:record_delete); everyone else is refused, also on a POST.)"""
    from django.core.exceptions import PermissionDenied
    from django.urls import reverse
    from urllib.parse import quote
    e = _own_expense(request, pk)
    if not request.user.is_owner:
        raise PermissionDenied
    back = f"{_url('branch:expense_list', request.location)}?date={jalali.format_input(e.expense_date)}"
    return redirect(reverse("owner:record_delete", args=["expense", e.pk]) + "?next=" + quote(back))


# ------------------------------------------------------------------ cash closing

@branch_access()
def closing_list(request):
    loc = request.location
    rows = services.sales_rows(CashClosing.objects.filter(location=loc, is_void=False).select_related("created_by")[:120])
    # T-024: the owner sees soft-deleted reports and can open / restore them
    deleted = (CashClosing.objects.filter(location=loc, is_void=True).order_by("-business_date")[:60]
               if request.user.is_owner else [])
    # «مطالبات» now lives inside «گزارش صندوق» (owner request 1405/09/21): show its open total here.
    open_items = services.open_receivables(loc)
    return render(request, "branch/closing_list.html", {
        "rows": rows, "deleted": deleted, "open_receivables_total": sum(r.remaining for r in open_items),
        "open_receivables_count": len(open_items)})


def _shift_cards(loc, day, closings):
    """The three shift boxes of the dashboard. T-024: «کل شیفت» is always available; when «کل شیفت» and one shift
    exist, the other shift is calculated (کل شیفت − that shift) and cannot be entered (server: shift_conflict)."""
    derived = services.derived_shift(loc, day)
    cards = []
    for value, label in CashClosing.Shift.choices:
        c = closings.get(value)
        disabled = None
        calc = None
        if c is None and derived and derived["shift"] == value:
            calc = derived["totals"].get("sales")
            disabled = "خودکار محاسبه می‌شود: «کل شیفت» منهای شیفت ثبت‌شده (هر ردیف جدا)."
        cards.append({"value": value, "label": label, "closing": c, "disabled": disabled, "calc": calc,
                      "derived": bool(calc is not None or (c is None and derived and derived["shift"] == value)),
                      "sales": services.closing_sales(c) if c else None})
    return cards


def _closing_fields(loc):
    return services.closing_fields(loc)


def _parse_closing_post(request, loc, fields, closing=None):
    """Reads the closing form. Returns (manual_values, new_receivables, payments, person_lines, errors, raw)."""
    P = request.POST
    errors, manual, raw = {}, {}, {"values": {}, "rc": [], "rp": [], "pl": []}
    for f in fields:
        if f.kind != CashFieldDef.Kind.MANUAL:
            continue
        v = P.get(f"f_{f.code}", "")
        raw["values"][f.code] = v
        try:
            # Owner decision 1405/09/21: an empty amount means zero.
            manual[f.code] = parse_amount(v, allow_negative=f.allow_negative) if v.strip() else 0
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
    for i, (rid, amount) in enumerate(zip(P.getlist("rp_receivable"), P.getlist("rp_amount"))):
        rid, amount = rid.strip(), amount.strip()
        raw["rp"].append({"receivable": rid, "amount": amount})
        if not amount or _is_zero(amount):      # empty amount = 0 = no payment row
            continue
        # T-040 (owner, D-050): no earlier «وجه مانده» chosen = still saved (warning); the service makes a «طلب قبلی»
        try:
            payments.append(services.PaymentLine(int(rid) if rid.isdigit() else None,
                                                 parse_amount(amount, allow_zero=False)))
        except ValueError as e:
            errors[f"rp_{i}"] = f"ردیف {jalali.to_fa_digits(i + 1)}: {e}"
    # Two lines paying the same receivable are merged so the remaining-balance check sees the total.
    merged = {}
    for p in payments:
        if p.receivable_id is not None:
            merged[p.receivable_id] = merged.get(p.receivable_id, 0) + p.amount
    payments = [services.PaymentLine(k, v) for k, v in merged.items()] + [p for p in payments if p.receivable_id is None]

    person_lines = []
    person_ids = {p.pk for p in services.active_persons(loc)}
    if closing is not None:
        person_ids |= {l.person_id for l in services.current_person_lines(closing)}
    targets = P.getlist("pl_target")
    for i, (pid, amount) in enumerate(zip(P.getlist("pl_person"), P.getlist("pl_amount"))):
        pid, amount = pid.strip(), amount.strip()
        target = (targets[i] if i < len(targets) else "").strip()
        target = target if target in ("branch", "central") else "branch"
        raw["pl"].append({"person": pid, "amount": amount, "target": target})
        if not amount or _is_zero(amount):      # empty amount = 0 = no «اشخاص» row
            continue
        if not pid.isdigit() or int(pid) not in person_ids:
            errors[f"pl_{i}"] = f"اشخاص، ردیف {jalali.to_fa_digits(i + 1)}: شخص را از فهرست انتخاب کنید."
            continue
        try:
            person_lines.append(services.PersonLine(int(pid), parse_amount(amount, allow_zero=False), target))
        except ValueError as e:
            errors[f"pl_{i}"] = f"اشخاص، ردیف {jalali.to_fa_digits(i + 1)}: {e}"
    raw["note"] = P.get("note", "").strip()[:500]
    return manual, new_rc, payments, person_lines, errors, raw


def _is_zero(raw_amount):
    try:
        return parse_amount(raw_amount) == 0
    except ValueError:
        return False


def _persons_for_form(loc, closing):
    """Active «پوزهای X», plus any deactivated one already on this report (so editing keeps it)."""
    people = services.active_persons(loc)
    if closing is not None:
        ids = {p.pk for p in people}
        people += [l.person for l in services.current_person_lines(closing) if l.person_id not in ids]
    # T-014a: suppliers with both an own-branch and a central account get the choice «بابت حساب شعبه / مرکزی»
    from apps.parties.services import suppliers_with_both
    both = suppliers_with_both(loc, {p.counterparty_id for p in people})
    for p in people:
        p.both = p.counterparty_id in both
    return people


def _pad(lines, n, blank):
    return lines + [dict(blank) for _ in range(max(0, n - len(lines)))]


@branch_access(write=True)
def closing_form(request, pk=None):
    loc = request.location
    closing = get_object_or_404(CashClosing, pk=pk, location=loc) if pk else None
    fields = _closing_fields(loc)
    errors, raw = {}, {"values": {}, "rc": [], "rp": [], "pl": [], "note": ""}

    if closing:
        if not services.can_edit_day(request.user, loc, closing.business_date):
            return _window_denied(request, reverse("branch:closing_detail", kwargs={"location_code": loc.code, "pk": closing.pk}))
        business_date, shift = closing.business_date, closing.shift
        amounts = services.closing_amounts(closing)
        # T-053 (owner): an auto-created report (T-029a) shows its untyped zeros empty, never as guessed «۰»
        raw["values"] = {code: format_amount(v) for code, v in amounts.items()
                         if not (closing.auto_created and v == 0)}
        raw["pl"] = [{"person": str(l.person_id), "amount": format_amount(l.amount),
                      "target": "central" if l.account_id and l.account.is_central else "branch"}
                     for l in services.current_person_lines(closing)]
        raw["note"] = closing.note
    else:
        shift = request.GET.get("shift") or request.POST.get("shift")
        if shift not in [str(v) for v in CashClosing.Shift.values]:
            messages.error(request, "شیفت را انتخاب کنید.")
            return redirect("branch:dashboard", location_code=loc.code)
        shift = int(shift)
        try:
            business_date = jalali.parse(request.POST.get("business_date") or request.GET.get("date")) \
                if (request.POST.get("business_date") or request.GET.get("date")) else _today()
        except ValueError as e:
            errors["business_date"] = str(e)
            business_date = _today()
        existing = CashClosing.objects.filter(location=loc, business_date=business_date, shift=shift,
                                              is_void=False).first()
        if existing and request.method == "GET":
            messages.info(request, "گزارش این شیفت قبلاً ثبت شده است؛ صفحه‌ی ویرایش باز شد.")
            return redirect("branch:closing_edit", location_code=loc.code, pk=existing.pk)
        conflict = services.shift_conflict(loc, business_date, shift)
        if conflict and request.method == "GET":
            messages.error(request, conflict)
            return redirect("branch:dashboard", location_code=loc.code)

    if request.method == "POST":
        manual, new_rc, payments, person_lines, perr, praw = _parse_closing_post(request, loc, fields, closing)
        errors.update(perr)
        raw = praw
        if not errors:
            from apps.finance import prechecks                            # T-107d: the same check as «گزارش صندوق»
            before = prechecks.cash_state(loc, business_date)
            try:
                with transaction.atomic():
                    closing = services.save_closing(request, location=loc, closing=closing, business_date=business_date,
                                                    shift=shift, manual_values=manual, new_receivables=new_rc,
                                                    payments=payments, note=raw["note"], person_lines=person_lines)
                    prewarn.saved(request, closing, prechecks.cash_report(loc, business_date, before), loc)
            except services.BusinessError as e:
                errors["__all__"] = str(e)
            else:
                messages.success(request, f"گزارش صندوق {closing.get_shift_display()} ذخیره شد.")
                w = (services.shortage_warning(loc, closing.business_date)          # T-054 (D-065)
                     if request.user.sees_shortage_alerts else "")                  # T-066 (D-085)
                if w:
                    messages.warning(request, w)
                return redirect("branch:closing_detail", location_code=loc.code, pk=closing.pk)

    rows = []
    for f in fields:
        rows.append({"field": f, "raw": raw["values"].get(f.code, ""), "error": errors.get(f.code)})
    line_errors = [v for k, v in errors.items() if k.startswith(("rc_", "rp_", "pl_"))]
    if closing:
        back_url = reverse("branch:closing_detail", kwargs={"location_code": loc.code, "pk": closing.pk})
    else:
        back_url = _url("branch:dashboard", loc)
    from .cash import file_slips_for_form
    return render(request, "branch/closing_form.html", {
        "file_slips": file_slips_for_form(loc, business_date, closing),           # T-107c: display only
        "closing": closing, "business_date": business_date, "shift": shift,
        "shift_label": dict(CashClosing.Shift.choices)[shift], "rows": rows, "back_url": back_url,
        "rc_lines": _pad(raw["rc"], 2, {"name": "", "phone": "", "amount": ""}),
        "rp_lines": _pad(raw["rp"], 2, {"receivable": "", "amount": ""}),
        # «اشخاص»: one empty row to start with; the manager adds more rows with «+ ردیف».
        "pl_lines": _pad(raw["pl"], 1, {"person": "", "amount": "", "target": "branch"}),
        "persons": _persons_for_form(loc, closing),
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
    from .cash import closing_view, day_total
    amounts, totals = closing_view(closing)                      # T-107c: with «کل فیش» of the sales file
    sales = totals["sales"]
    calc = closing_view(closing, calculated_only=True)[0]
    ov = services.current_overrides(closing)          # T-024 (2): owner's values, the calculated one kept beside
    rows = [{"field": f, "amount": amounts.get(f.code), "override": ov.get(f.code), "calculated": calc.get(f.code)}
            for f in services.closing_fields_for(closing)]
    return render(request, "branch/closing_detail.html", {
        "closing": closing, "rows": rows, "sales": sales,
        "slips_from_file": not closing.is_void and closing.shift == services.FULL
        and day_total(loc, closing.business_date).from_file, "amounts": amounts, "totals": totals,
        "person_lines": services.current_person_lines(closing),
        "derived": services.derived_shift(loc, closing.business_date) if closing.shift == services.FULL else None,
        "can_edit": not closing.is_void and services.can_edit_day(request.user, loc, closing.business_date),
        "created": closing.receivables_created.all(),
        "paid": closing.receivable_payments.select_related("receivable"),
        "files": attachments_for(closing), "link": f"closing:{closing.pk}",
        "history": _history("CashClosing", closing.pk)})


# ------------------------------------------------------------------ receivables

@branch_access()
def receivable_list(request):
    loc = request.location
    show = request.GET.get("show", "open")
    # T-024: receivables of a deleted report or of a shift report inside «کل شیفت» are counted once (in the full one)
    qs = (Receivable.objects.filter(services.counted_q(), location=loc).prefetch_related("payments__closing")
          .select_related("closing"))
    items = []
    for r in qs:
        paid = sum(p.amount for p in r.payments.all()
                   if not p.is_void and (p.closing is None or p.closing.counted))
        r.paid_cached, r.remaining_cached = paid, (0 if r.auto_from_payment else r.amount - paid)   # T-040: never a debt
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
    if request.method == "POST" and form.is_valid() and not services.future_allowed(request.user, form.cleaned_data["created_on"]):
        form.add_error("created_on", services.FUTURE_MESSAGE)            # T-040 (D-050): future = owner only
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        with transaction.atomic():
            r = Receivable.objects.create(location=loc, customer_name=d["customer_name"].strip(),
                                          customer_phone=d["customer_phone"].strip(), amount=d["amount"],
                                          created_on=d["created_on"], origin=Receivable.Origin.LEGACY,
                                          note=d["note"].strip(), created_by=request.user)
            audit.log(request, "receivable.create", obj=r, location=loc, after=r.snapshot(),
                      summary=f"ثبت طلب قبلی {format_amount(r.amount)} ریال ({r.customer_label}).")
            from apps.finance import prechecks
            prewarn.saved(request, r, prechecks.receivable(r), loc)                             # T-107d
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
        "form": form, "title": "ابطال طلب", "what": f"{r.customer_label} — {format_amount(r.amount)} ریال",
        "back_url": reverse("branch:receivable_detail", kwargs={"location_code": request.location.code, "pk": r.pk})})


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
        "what": f"{p.receivable.customer_label} — {format_amount(p.amount)} ریال",
        "back_url": reverse("branch:receivable_detail", kwargs={"location_code": request.location.code,
                                                                "pk": p.receivable_id})})


# ------------------------------------------------------------------ helpers

def _url(name, loc):
    return reverse(name, kwargs={"location_code": loc.code})


def _date_ok(request, form, field):
    """Edit-window check for a date entered in a form (branch managers only; the owner has no limit)."""
    if services.can_edit_day(request.user, request.location, form.cleaned_data[field]):
        if not services.in_edit_window(request.user, request.location, form.cleaned_data[field]):
            services.soft(services.edit_window_message())      # T-024 pilot: saved, with a warning
        return True
    form.add_error(field, services.edit_window_message())
    return False


def _salary_ok(request, form, expense=None):
    """T-011a: the salary month of a «تسویه حقوق» is not after the payment's month."""
    d = form.cleaned_data
    try:
        personnel_services.check_salary_month(request.location, d["description"], d["expense_date"],
                                              personnel_services.parse_month(d.get("salary_month")),
                                              current=expense.employee if expense else None)
    except services.BusinessError as e:
        form.add_error("salary_month", str(e))
        return False
    return True


def _central_ok(form, expense, user):
    """An expense used as a payment source to the central office keeps its day and at least the used amount."""
    try:
        central_services.check_expense_change(expense, new_amount=form.cleaned_data["amount"],
                                              new_date=form.cleaned_data["expense_date"], user=user)
    except services.BusinessError as e:
        form.add_error(None, str(e))
        return False
    return True


def _window_denied(request, back_url):
    messages.error(request, services.edit_window_message())
    return redirect(back_url)


def _history(object_type, pk):
    return AuditLog.objects.filter(object_type=object_type, object_id=str(pk)).select_related("actor")
