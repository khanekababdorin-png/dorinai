"""Main-source pages.

Branch pages (branch_access): the source status of one branch, exits, real balances and «پوزهای X» management.
Owner pages (owner_required): source management, openings and the central-account opening for every branch.
Every owner-only operation is ALSO refused in apps/finance/services.py when the user is not the owner.
"""
import uuid
from datetime import timedelta

from django.contrib import messages
from django.http import Http404
from django.db import transaction
from django.db.models import Max
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.permissions import branch_access, owner_required
from apps.branch import services as branch_services
from apps.branch.forms import ExpenseForm, VoidForm
from apps.branch.models import Expense, PaymentSource, PersonAccount
from apps.branch.services import BusinessError, can_edit_day
from apps.central import services as central_services
from apps.core import audit, jalali, once, prewarn
from apps.core.deleted import hide_deleted
from apps.core.models import AuditLog, Location
from apps.core.names import OWNER
from apps.core.nexturl import follow_next
from apps.core.money import format_amount
from . import prechecks, services
from .forms import (CentralOpeningForm, SupplierPaymentForm, ExitForm, OpeningForm, PersonForm, RealBalanceForm, ReasonForm,
                    SourceAddForm, SourceExitTitlesForm, SourceRenameForm)
from .models import SourceExit


def _day(request):
    raw = request.GET.get("date") or request.POST.get("date")
    if raw:
        try:
            return jalali.parse(raw)
        except ValueError:
            messages.error(request, "تاریخ نامعتبر بود؛ امروز نمایش داده می‌شود.")
    return timezone.localdate()


def _warn(request, msg):
    """D-034 (T-016a): a money-out entry above the source balance is saved; the user only sees this warning."""
    if msg:
        messages.warning(request, msg)


def _sources_url(loc, day=None):
    url = reverse("finance:sources", kwargs={"location_code": loc.code})
    return f"{url}?date={jalali.format_input(day)}" if day else url


# ------------------------------------------------------------------ branch: status, real balances, exits

@branch_access()
def sources_home(request):
    """Tab 2 «خرج‌کردها و موجودی کارت‌ها» (T-007, layout only): one panel per main source of the branch (read from
    its PaymentSource rows), the existing expense form and the day's expenses. No new calculation."""
    loc = request.location
    day = _day(request)
    today = timezone.localdate()
    data = services.branch_sources(loc, day)
    day_exits = SourceExit.objects.filter(location=loc, exit_date=day)
    # T-074 (D-093): only the exits this user may see one by one; the rest as ONE total «خروج درین» (or nothing)
    # T-090: the owner's deletes leave the LIST only; the «خروج درین» total below keeps filtering is_void
    exits = services.visible_exits(request.user, hide_deleted(day_exits)).select_related("source", "created_by")
    totals = {}
    if services.shows_exits_total(request.user):
        for r in data.rows:
            totals[r.source.pk] = services.hidden_exits_total(request.user, day_exits.filter(source=r.source))
    expenses = branch_services.with_central_used(hide_deleted(
        Expense.objects.filter(location=loc, expense_date=day)).select_related("payment_source", "created_by"))
    edit_day = can_edit_day(request.user, loc, day)
    # T-008: each active source card has its OWN expense form with the source pre-set (hidden field). It posts to the
    # same expense_create view (same ExpenseForm validation: only this branch's active sources; same owner review).
    now = timezone.localtime().strftime("%H:%M")
    panels = []
    for r in data.rows:
        form = None
        if request.can_write and edit_day and r.source.is_active:
            form = ExpenseForm(location=loc, auto_id=f"id_src{r.source.pk}_%s",
                               initial={"expense_date": day, "expense_time": now, "payment_source": r.source.pk})
        pay_form = None
        if request.can_write and edit_day and r.source.is_active:     # T-014: «پرداخت به تأمین‌کننده مرکزی»
            pay_form = SupplierPaymentForm(location=loc, user=request.user, auto_id=f"id_csp{r.source.pk}_%s", initial={
                "day": day, "client_token": uuid.uuid4().hex})
        titles = services.exit_titles(loc, source=r.source, user=request.user) \
            if request.can_write and edit_day and r.source.is_active else []
        panels.append({"r": r, "form": form, "pay_form": pay_form, "can_exit": bool(titles),
                       "exits_total": totals.get(r.source.pk)})
    return render(request, "finance/sources.html", {
        "data": data, "panels": panels, "day": day, "is_today": day >= today, "prev_day": day - timedelta(days=1),
        "next_day": day + timedelta(days=1), "exits": exits, "can_edit_day": edit_day,
        "exits_full": request.user.is_owner or request.user.is_partner,     # T-074: exit totals column
        "exits_any": services.exit_scope(request.user) != frozenset(),
        "exits_label": services.exits_total_label(request.user),
        "exits_day_total": services.hidden_exits_total(request.user, day_exits),
        "expenses": expenses,
        "summary": branch_services.day_summary(loc, day)})


@branch_access(write=True)
@require_POST
def supplier_payment(request, pk):
    """T-014 / T-014a (D-032, D-033): «پرداخت به تأمین‌کننده». «بابت حساب مرکزی»: ONE save reduces the source, the
    branch's debt to central and central's debt to the supplier; «بابت حساب شعبه»: the source and the branch's own
    account with the supplier. Both count as a branch expense."""
    from apps.parties import services as parties_services
    from apps.parties.views import offer_soft
    loc = request.location
    src = get_object_or_404(PaymentSource, pk=pk, location=loc, is_active=True)
    form = SupplierPaymentForm(request.POST, location=loc, user=request.user)
    if not form.is_valid():
        messages.error(request, "فرم «پرداخت به تأمین‌کننده» کامل نیست: " +
                       " ".join(str(e) for errs in form.errors.values() for e in errs))
        return redirect(_sources_url(loc, _day(request)))
    d = form.cleaned_data
    try:
        kind, doc = parties_services.pay_supplier(
            request, location=loc, source=src, counterparty=d["counterparty"], target=d["target"], day=d["day"],
            amount=d["amount"], note=d["note"], client_token=d["client_token"])
    except BusinessError as e:
        messages.error(request, str(e))
        return redirect(_sources_url(loc, d["day"]))
    where = "مرکزی — از بدهی شعبه به مرکزی کم شد" if kind == "central" \
        else "شعبه — فقط از حساب شعبه با او کم شد، نه از بدهی به مرکزی"          # T-057 (D-067)
    messages.success(request, f"پرداخت {format_amount(doc.amount)} ریال به «{d['counterparty'].name}» ثبت شد ({where}).")
    _warn(request, services.source_balance_warning(src, d["day"], "پرداخت"))
    if kind == "central":            # T-092b: neutral, only for a ticked counterparty; saving was never blocked
        _warn(request, parties_services.central_debt_overpaid(request.user, loc, d["counterparty"]))
    offer_soft(request, doc.account)            # T-107b part 5b
    return redirect(_sources_url(loc, d["day"]))


@branch_access(write=True)
@require_POST
def real_balance(request, pk):
    loc = request.location
    src = get_object_or_404(PaymentSource, pk=pk, location=loc)
    day = _day(request)
    form = RealBalanceForm(request.POST)
    if form.is_valid():
        try:
            services.save_real_balance(request, source=src, day=day, amount=form.cleaned_data["amount"],
                                       note=form.cleaned_data["note"])
        except BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, f"موجودی واقعی «{src.name}» ثبت شد.")
    else:
        messages.error(request, "مبلغ موجودی واقعی معتبر نیست.")
    return redirect(_sources_url(loc, day))


@follow_next
@branch_access(write=True)
def exit_form(request, pk):
    """New exit for source `pk` (URL sources/<pk>/exit/) or edit of exit `pk` (URL exits/<pk>/edit/)."""
    loc = request.location
    editing = request.resolver_match.url_name == "exit_edit"
    ex = get_object_or_404(SourceExit, pk=pk, location=loc) if editing else None
    if ex is not None and not services.can_see_exit(request.user, ex.title):     # T-074 (D-093): direct link
        raise Http404
    src = ex.source if ex else get_object_or_404(PaymentSource, pk=pk, location=loc, is_active=True)
    if ex and (ex.is_void or not can_edit_day(request.user, loc, ex.exit_date)):
        messages.error(request, "این خروج قابل ویرایش نیست.")
        return redirect(_sources_url(loc, ex.exit_date))
    initial = {"exit_date": ex.exit_date, "title": ex.title, "amount": ex.amount, "note": ex.note} if ex \
        else {"exit_date": _day(request)}
    titles = services.exit_titles(loc, keep=ex.title if ex else None, source=src, user=request.user)   # T-074
    if services.exit_scope(request.user) == frozenset():  # T-074 (D-093): a manager «هیچ» — no exit page at all
        raise Http404
    if not titles:
        messages.error(request, f"برای منبع «{src.name}» هیچ شخصی مجاز به خروج نیست.")
        return redirect(_sources_url(loc, ex.exit_date if ex else _day(request)))
    form = ExitForm(request.POST or None, initial=initial, titles=titles)
    used = False
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            ex = services.save_exit(request, location=loc, source=src, exit_obj=ex, day=d["exit_date"],
                                    title=d["title"], amount=d["amount"], note=d["note"],
                                    client_token=request.POST.get("client_token"))
        except BusinessError as e:
            used = isinstance(e, once.FormUsed)
            form.add_error(None, str(e))
        else:
            messages.success(request, "خروج ثبت شد و فقط از موجودی همین منبع کم شد.")
            _warn(request, services.source_balance_warning(src, ex.exit_date, "خروج"))
            return redirect(_sources_url(loc, ex.exit_date))
    day = form.cleaned_data.get("exit_date") if form.is_bound and form.is_valid() else initial["exit_date"]
    return render(request, "finance/exit_form.html", {
        "form": form, "source": src, "exit": ex,
        "form_token": (not used and request.POST.get("client_token")) or once.new(), "available": services.computed_balance(src, day, ex.pk if ex else None),
        "history": AuditLog.objects.filter(object_type="SourceExit", object_id=str(ex.pk)).select_related("actor") if ex else [],
        "back_url": _sources_url(loc, ex.exit_date if ex else day)})


@follow_next
@branch_access(write=True)
def exit_void(request, pk):
    loc = request.location
    ex = get_object_or_404(SourceExit, pk=pk, location=loc)
    if not services.can_see_exit(request.user, ex.title):                       # T-074 (D-093): direct link
        raise Http404
    back = _sources_url(loc, ex.exit_date)
    form = VoidForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.void_exit(request, ex, form.cleaned_data["reason"])
        except BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "خروج باطل شد؛ مبلغ آن به موجودی منبع برگشت.")
        return redirect(back)
    return render(request, "branch/void_confirm.html", {
        "form": form, "title": "ابطال خروج", "what": f"{ex.get_title_display()} از «{ex.source.name}» — {format_amount(ex.amount)} ریال",
        "back_url": back})


# ------------------------------------------------------------------ «پوزهای X»: OWNER ONLY (T-093c, owner, D-111)
# Managers and partners are refused here, also by direct address. They keep choosing an existing «پوز X» in the cash
# report and in payments; that reads PersonAccount directly and does not pass through these pages.

@owner_required
@branch_access()
def persons(request):
    loc = request.location
    return render(request, "finance/persons.html", {
        "people": PersonAccount.objects.filter(location=loc).order_by("-is_active", "sort_order", "id")})


def _person_has_history(person):
    from apps.branch.models import CashClosingPersonLine
    from apps.central.models import CentralPayment
    return (CashClosingPersonLine.objects.filter(person=person).exists()
            or CentralPayment.objects.filter(person=person).exists())


@owner_required
@branch_access(write=True)
def person_form(request, pk=None):
    loc = request.location
    person = get_object_or_404(PersonAccount, pk=pk, location=loc) if pk else None
    locked = bool(person and _person_has_history(person))
    form = PersonForm(request.POST or None, location=loc, current=person.account if person else None,
                      lock_account=locked,
                      initial={"account": person.account_id, "pos_name": person.pos_name} if person else None)
    if request.method == "POST" and form.is_valid():
        acc, pos_name = form.cleaned_data["account"], form.cleaned_data["pos_name"].strip()
        cp, name = acc.counterparty, acc.counterparty.name
        if not acc.is_central and acc.location_id != loc.pk:
            form.add_error("account", "این حساب متعلق به شعبه‌ی دیگری است.")
        elif PersonAccount.objects.filter(location=loc, counterparty=cp).exclude(pk=pk).exists()                 or PersonAccount.objects.filter(location=loc, name=name).exclude(pk=pk).exists():
            form.add_error("account", "برای این طرف‌حساب در این شعبه قبلاً پوز X ثبت شده است.")
        else:
            with transaction.atomic():
                before = person.snapshot() if person else None
                if person is None:
                    sort = (PersonAccount.objects.filter(location=loc).aggregate(m=Max("sort_order"))["m"] or 0) + 1
                    person = PersonAccount.objects.create(location=loc, name=name, pos_name=pos_name, sort_order=sort,
                                                          counterparty=cp, account=acc)
                else:
                    person.name, person.pos_name, person.counterparty, person.account = name, pos_name, cp, acc
                    person.save(update_fields=["name", "pos_name", "counterparty", "account"])
                audit.log(request, "person.update" if before else "person.create", obj=person, location=loc,
                          before=before, after=person.snapshot(), summary=f"«{person.pos_label}» ({person.name})")
            messages.success(request, f"«{person.pos_label}» ذخیره شد.")
            return redirect("finance:persons", location_code=loc.code)
    return render(request, "finance/person_form.html", {"form": form, "person": person})


@owner_required
@branch_access(write=True)
@require_POST
def person_toggle(request, pk):
    loc = request.location
    person = get_object_or_404(PersonAccount, pk=pk, location=loc)
    with transaction.atomic():
        before = person.snapshot()
        person.is_active = not person.is_active
        person.save(update_fields=["is_active"])
        audit.log(request, "person.activate" if person.is_active else "person.deactivate", obj=person, location=loc,
                  before=before, after=person.snapshot(),
                  summary=f"«{person.pos_label}» {'فعال' if person.is_active else 'غیرفعال'} شد.")
    messages.success(request, f"«{person.pos_label}» {'فعال' if person.is_active else 'غیرفعال (سوابق آن باقی است)'} شد.")
    return redirect("finance:persons", location_code=loc.code)


# ------------------------------------------------------------------ owner only

def _branches():
    return Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True)


@owner_required
def owner_sources(request):
    """All branches' main sources side by side (same calculation as the branch page)."""
    day = _day(request)
    today = timezone.localdate()
    branches = [{"location": loc, "data": services.branch_sources(loc, day) if loc.branch_ops_enabled else None,
                 "all_sources": PaymentSource.objects.filter(location=loc).order_by("sort_order", "id")}
                for loc in _branches()]
    live = [b["data"] for b in branches if b["data"]]

    def total(attr):          # combined view of the branches; real balance only when every branch has one
        vals = [getattr(d, attr) for d in live]
        return None if not vals or any(v is None for v in vals) else sum(vals)
    totals = {k: total(k) for k in ("inflow", "expenses", "exits", "supplier", "computed", "real")}
    # T-041 (owner): sources and POS split by sub-tabs — one per active branch (shared Location order), then «مرکزی»
    # (central cards come later; the tab is empty until then). Display only: the figures above are unchanged.
    tabs = [{"code": b["location"].code, "label": b["location"].name, "branch": b} for b in branches]
    kitchen = Location.objects.filter(kind=Location.Kind.KITCHEN, is_active=True).first()
    if kitchen:
        tabs.append({"code": kitchen.code, "label": "مرکزی", "branch": None})
    code = request.GET.get("loc", "")
    current = next((t for t in tabs if t["code"] == code), tabs[0] if tabs else None)
    for t in tabs:
        t["active"] = t is current
    if current and current["branch"]:
        current["branch"]["people"] = PersonAccount.objects.filter(location=current["branch"]["location"]).select_related(
            "counterparty").order_by("-is_active", "sort_order", "id")
    return render(request, "finance/owner_sources.html", {
        "branches": branches, "totals": totals, "live_count": len(live), "day": day, "is_today": day >= today, "prev_day": day - timedelta(days=1),
        "next_day": day + timedelta(days=1), "tabs": tabs, "current": current,
        "daynav_loc": current["code"] if current else ""})


def _owner_back():
    return reverse("owner:sources")


def _owner_form(request, form, title, what, action, back=None):
    """Runs an owner action; BusinessError messages are shown on the form."""
    if request.method == "POST" and form.is_valid():
        try:
            action(form.cleaned_data)
        except BusinessError as e:
            form.add_error(None, str(e))
        else:
            return redirect(back or _owner_back())
    return render(request, "finance/owner_form.html", {"form": form, "title": title, "what": what,
                                                       "back_url": back or _owner_back()})


@owner_required
def owner_source_add(request, location_code):
    loc = get_object_or_404(Location, code=location_code, kind=Location.Kind.BRANCH)

    def act(d):
        src = services.add_source(request, location=loc, name=d["name"], kind=d["kind"], reason=d["reason"])
        messages.success(request, f"منبع «{src.name}» به شعبه {loc.name} اضافه شد.")
    return _owner_form(request, SourceAddForm(request.POST or None), f"افزودن منبع اصلی — شعبه {loc.name}",
                       "منبع جدید فقط برای همین شعبه است. منبع پوز/واریزی/نقدی یک ردیف ورودی در گزارش صندوق همین شعبه می‌گیرد.", act)


@owner_required
def owner_source_exit_titles(request, pk):
    src = get_object_or_404(PaymentSource, pk=pk)
    choices = services.exit_titles(src.location)

    def act(d):
        services.set_source_exit_titles(request, source=src, titles=d["titles"], reason=d["reason"])
        messages.success(request, f"افراد مجاز خروج از «{src.name}» ذخیره شد.")
    form = SourceExitTitlesForm(request.POST or None, choices=choices, initial={"titles": list(src.exit_titles or "")})
    return _owner_form(request, form, f"افراد مجاز خروج شرکا — {src.name} (شعبه {src.location.name})",
                       "فقط افراد علامت‌خورده می‌توانند از این منبع خروج ثبت کنند. خروج‌های قبلی تغییر نمی‌کنند.", act)


@owner_required
def owner_source_rename(request, pk):
    src = get_object_or_404(PaymentSource, pk=pk)

    def act(d):
        services.rename_source(request, source=src, name=d["name"], reason=d["reason"])
        messages.success(request, "نام منبع تغییر کرد.")
    return _owner_form(request, SourceRenameForm(request.POST or None, initial={"name": src.name}),
                       f"تغییر نام منبع — شعبه {src.location.name}", f"نام فعلی: {src.name}", act)


@owner_required
def owner_source_toggle(request, pk):
    src = get_object_or_404(PaymentSource, pk=pk)

    def act(d):
        services.set_source_active(request, source=src, active=not src.is_active, reason=d["reason"])
        messages.success(request, f"منبع «{src.name}» {'فعال' if src.is_active else 'غیرفعال'} شد.")
    verb = "فعال‌سازی" if not src.is_active else "غیرفعال‌سازی"
    return _owner_form(request, ReasonForm(request.POST or None), f"{verb} منبع «{src.name}» — شعبه {src.location.name}",
                       "منبع غیرفعال برای هزینه، خروج و گزارش صندوقِ جدید انتخاب نمی‌شود؛ سوابق آن حفظ و همچنان حساب می‌شود.", act)


@owner_required
def owner_source_delete(request, pk):
    src = get_object_or_404(PaymentSource, pk=pk)

    def act(d):
        name = src.name
        services.delete_source(request, source=src, reason=d["reason"])
        messages.success(request, f"منبع بدون سابقه‌ی «{name}» حذف شد.")
    return _owner_form(request, ReasonForm(request.POST or None), f"حذف منبع «{src.name}» — شعبه {src.location.name}",
                       "فقط منبعی که هیچ سابقه‌ی مالی ندارد حذف می‌شود؛ در غیر این صورت آن را غیرفعال کنید.", act)


@owner_required
def owner_source_opening(request, pk):
    src = get_object_or_404(PaymentSource, pk=pk)
    op = services.current_opening(src)
    initial = {"amount": op.amount, "start_date": op.start_date} if op else {"start_date": timezone.localdate()}

    def act(d):
        services.set_opening(request, source=src, amount=d["amount"], start_date=d["start_date"], note=d["note"])
        messages.success(request, f"موجودی افتتاحیه «{src.name}» ثبت شد.")
    return _owner_form(request, OpeningForm(request.POST or None, initial=initial),
                       f"موجودی افتتاحیه «{src.name}» — شعبه {src.location.name}",
                       "سوابق پیش از تاریخ شروع داخل همین مبلغ حساب شده‌اند و دوباره شمرده نمی‌شوند (حذف هم نمی‌شوند). "
                       "اصلاح، نسخه‌ی قبلی را با سابقه نگه می‌دارد.", act)


@owner_required
def owner_central_opening(request, location_code):
    loc = get_object_or_404(Location, code=location_code, kind=Location.Kind.BRANCH)
    op = central_services.current_opening(loc)
    initial = {"direction": op.direction, "amount": op.amount, "start_date": op.start_date} if op \
        else {"direction": "settled", "start_date": timezone.localdate()}

    def act(d):
        central_services.set_opening(request, location=loc, direction=d["direction"], amount=d["amount"] or 0,
                                     start_date=d["start_date"], note=d["note"])
        messages.success(request, f"مانده افتتاحیه حساب با مرکزی شعبه {loc.name} ثبت شد.")
    return _owner_form(request, CentralOpeningForm(request.POST or None, initial=initial),
                       f"مانده افتتاحیه حساب با مرکزی — شعبه {loc.name}",
                       "فاکتورها و پرداخت‌های بعدی تغییر نمی‌کنند؛ فقط مانده آغازین اصلاح و مانده جاری دوباره محاسبه می‌شود.",
                       act, back=reverse("owner:central"))


@owner_required
def owner_persons(request):
    return render(request, "finance/owner_persons.html", {"branches": [
        {"location": loc, "people": PersonAccount.objects.filter(location=loc).select_related("counterparty")
         .order_by("-is_active", "sort_order", "id")}
        for loc in _branches()]})


# ------------------------------------------------------------------ T-029: «کارت‌ها» (one page per card)

def _card_url(loc, source, day=None, anchor=""):
    url = reverse("finance:card", kwargs={"location_code": loc.code, "pk": source.pk})
    return (f"{url}?date={jalali.format_input(day)}" if day else url) + (f"#{anchor}" if anchor else "")


@branch_access()
def cards_home(request):
    """Menu «کارت‌ها» → the first card of the branch (the page has a tab per card)."""
    from . import cards
    loc = request.location
    found = cards.card_sources(loc)
    if not found:
        messages.error(request, "برای این شعبه هنوز کارتی (منبع اصلی) تعریف نشده است.")
        return redirect("branch:cash", location_code=loc.code)
    q = f"?date={request.GET['date']}" if request.GET.get("date") else ""
    return redirect(_card_url(loc, found[0]) + q)


def _render_card(request, source, day, post=None, errors=None, open_form="", duplicates=None, prewarn=None):
    from . import cards
    loc = request.location
    today = timezone.localdate()
    back = _card_url(loc, source, day)
    edit_day = request.can_write and can_edit_day(request.user, loc, day)
    pay_form = None
    if edit_day and source.is_active:
        pay_form = SupplierPaymentForm(post if open_form == "supplier" else None, location=loc, user=request.user,
                                       auto_id="id_card_pay_%s",
                                       initial={"day": day, "client_token": uuid.uuid4().hex})
        if open_form == "supplier":
            pay_form.is_valid()
    all_cards = cards.card_sources(loc)
    ledgers = services.ledgers_for(all_cards)      # T-071: every card of the branch read once for this page
    ledger = ledgers.get(source.pk) or services.SourceLedger(source)
    fig = services.card_day(source, day, ledger)
    return render(request, "finance/card.html", {
        "outflow": fig.outflow_for(request.user),        # T-090: no hidden exit amount for a user who sees none
        "source": source, "cards": all_cards, "day": day, "is_today": day >= today, "back": back,
        "prev_day": day - timedelta(days=1), "next_day": day + timedelta(days=1),
        "fig": fig, "entries": cards.entries(loc, source, day, back, user=request.user),
        "past": cards.past_days(source, day, ledger=ledger, today=today), "can_edit_day": edit_day,
        "exit_titles": services.exit_titles(loc, source=source, user=request.user) if edit_day else [],   # T-074
        **(_staff_context(loc, day) if edit_day and source.is_active else {}),
        "form_token": (post or {}).get("client_token") or once.new(),              # T-107a part 3 (one form = one record)
        "pay_form": pay_form, "post": post or {}, "errors": errors or {}, "open_form": open_form,
        "real_obj": services.current_real(source, day), "duplicates": duplicates or [], "prewarn": prewarn})


def _staff_context(loc, day):
    """T-039 (D-049): the «پرسنل» tab — people who can be paid and the salary months of a «تسویه حقوق»."""
    from apps.personnel import services as personnel
    return {"staff_people": personnel.staff_payment_people(loc),
            "staff_months": personnel.salary_month_choices(day, closed_only=True),
            "staff_kinds": personnel.STAFF_KIND_CHOICES,
            "staff_month_default": "%d/%02d" % personnel.default_salary_month(day)}


@branch_access()
def card_page(request, pk):
    loc = request.location
    source = get_object_or_404(PaymentSource, pk=pk, location=loc)
    day = _day(request)
    if not branch_services.future_allowed(request.user, day):   # T-040 (D-050): a future day = owner only
        messages.error(request, f"تاریخ آینده فقط برای {OWNER} قابل نمایش و ثبت است؛ امروز نمایش داده می‌شود.")
        day = timezone.localdate()
    return _render_card(request, source, day)


@branch_access(write=True)
@require_POST
def card_save(request, pk):
    """One form of the card's box: action = expense / supplier / exit / real. Each goes through the existing service;
    on an error nothing is saved and the same form opens again with the typed values."""
    from apps.core.money import parse_amount
    from apps.parties import services as parties_services
    from apps.parties.views import offer_soft
    from . import cards
    loc = request.location
    source = get_object_or_404(PaymentSource, pk=pk, location=loc)
    action = request.POST.get("action", "")
    try:
        day = jalali.parse(request.POST.get("date") or "")
    except ValueError:
        messages.error(request, "تاریخ نامعتبر است.")
        return redirect(_card_url(loc, source))
    if not branch_services.future_allowed(request.user, day):   # T-040 (D-050): future = owner only
        messages.error(request, branch_services.FUTURE_MESSAGE)
        return redirect(_card_url(loc, source))
    p = request.POST
    errors = {}

    def amount_of(name="amount", allow_zero=False):
        try:
            return parse_amount(p.get(name, ""), allow_zero=allow_zero)
        except ValueError as e:
            errors[name] = str(e)
            return None

    try:
        if action == "expense":
            amount = amount_of()           # T-037 (D-047): the category is optional for now
            if errors:
                raise BusinessError("موارد قرمز را اصلاح کنید؛ چیزی ذخیره نشد.")
            # T-104 part 3e (D-123): every warning BEFORE saving in ONE window (core.prewarn); the T-036 duplicate
            # warning is one of them now. Warn only, never blocks.
            cat = (p.get("category") or "").strip()
            gate = prewarn.Gate(request, prechecks.expense(request.user, loc, source, day, amount, cat),
                                {"a": action, "d": day, "m": amount, "c": cat, "s": source.pk})
            if not gate.passed and once.find(Expense, p.get("client_token"), request.user) is None:     # T-107a part 3
                return _render_card(request, source, day, post=p, open_form="expense", prewarn=gate)
            with transaction.atomic():
                e = cards.create_expense(request, loc, source=source, day=day, amount=amount,
                                         category=p.get("category", ""), description=p.get("description", ""),
                                         note=p.get("note", ""), client_token=p.get("client_token"))
                if not once.is_repeat(e):
                    gate.record(request, e, loc)
            messages.success(request, f"هزینه‌ی {format_amount(e.amount)} ریال ثبت شد ({e.category}).")
            if not any(w.code == "balance" for w in gate.warns):         # never two warnings for one thing
                _warn(request, services.expense_balance_warning(e))
        elif action == "supplier":
            form = SupplierPaymentForm(p, location=loc, user=request.user)
            if not form.is_valid():
                messages.error(request, "فرم «پرداخت به تأمین‌کننده» کامل نیست: " +
                               " ".join(str(e) for errs in form.errors.values() for e in errs))
                return _render_card(request, source, day, post=p, open_form="supplier")
            d = form.cleaned_data
            gate = prewarn.Gate(request, prechecks.supplier(request.user, loc, source, day, d["amount"]),
                                {"a": action, "d": day, "m": d["amount"], "p": d["counterparty"].pk, "s": source.pk})
            if not gate.passed:                                          # T-104 part 3e: warn before saving
                return _render_card(request, source, day, post=p, open_form="supplier", prewarn=gate)
            with transaction.atomic():                                   # finance review: save + its mark together
                kind, doc = parties_services.pay_supplier(
                    request, location=loc, source=source, counterparty=d["counterparty"], target=d["target"], day=day,
                    amount=d["amount"], note=d["note"], client_token=d["client_token"])
                gate.record(request, doc, loc)
            where = "مرکزی — از بدهی شعبه به مرکزی کم شد" if kind == "central" \
                else "شعبه — فقط از حساب شعبه با او کم شد، نه از بدهی به مرکزی"
            messages.success(request, f"پرداخت {format_amount(doc.amount)} ریال به «{d['counterparty'].name}» ثبت شد ({where}).")
            if not any(w.code == "balance" for w in gate.warns):
                _warn(request, services.source_balance_warning(source, day, "پرداخت"))
            if kind == "central":        # T-092b: neutral, only for a ticked counterparty; never blocks
                _warn(request, parties_services.central_debt_overpaid(request.user, loc, d["counterparty"]))
            offer_soft(request, doc.account)            # T-107b part 5b
        elif action == "staff":       # T-039 (D-049): «مساعده» / «تسویه حقوق» = one expense linked to the person
            from apps.personnel import services as personnel
            from apps.personnel.payment_views import read_full
            shown = None
            if p.get("kind") == "settlement_full":        # T-107a (D-126): only the figure the user SAW is saved
                amount, shown = read_full(p)
            else:
                amount = amount_of()
            # T-049 (D-058): own staff, or central staff when this branch is configured to pay them
            emp = personnel.payee_employees(loc).filter(pk=p.get("employee")).first() \
                if (p.get("employee") or "").isdigit() else None
            if emp is None:
                errors["employee"] = "کارمند را انتخاب کنید."
            if p.get("kind") not in personnel.STAFF_KINDS:
                errors["kind"] = "نوع پرداخت را انتخاب کنید."
            if errors:
                raise BusinessError("موارد قرمز را اصلاح کنید؛ چیزی ذخیره نشد.")
            month = personnel.parse_month(p.get("salary_month"))
            if p["kind"] == "settlement_full" and shown is None:
                q = personnel.full_settlement(emp, day, month)
                raise personnel.StaleFigure(f"مبلغ «تسویه حقوق کامل» {format_amount(q.amount)} ریال است. آن را ببینید و "
                                            "دوباره «ثبت پرداخت پرسنل» را بزنید. چیزی ذخیره نشد.", q)
            parts, msgs = personnel.record_staff_payment(
                request, location=loc, employee=emp, kind=p["kind"], source=source, day=day, amount=amount,
                salary_month=month, note=p.get("note", ""), shown=shown, client_token=p.get("client_token"))
            messages.success(request, "؛ ".join(f"{e.description}: {format_amount(e.amount)} ریال" for e in parts) +
                             f" ثبت شد — از «{source.card_label}» کم شد و در حساب حقوق او آمد.")
            for m in msgs:
                (messages.warning if m.startswith("هشدار") else messages.info)(request, m)
            _warn(request, services.expense_balance_warning(parts[-1]))
        elif action == "exit":
            amount = amount_of()
            title = p.get("title", "")
            if title not in dict(SourceExit.Title.choices):
                errors["title"] = "نوع خروج را انتخاب کنید."
            if errors:
                raise BusinessError("موارد قرمز را اصلاح کنید؛ چیزی ذخیره نشد.")
            services.check_exit_write(request.user, title)               # the existing block first (never a warning)
            gate = prewarn.Gate(request, prechecks.partner_exit(request.user, loc, source, day, amount, title),
                                {"a": action, "d": day, "m": amount, "t": title, "s": source.pk})
            if not gate.passed and once.find(SourceExit, p.get("client_token"), request.user) is None:
                return _render_card(request, source, day, post=p, open_form="exit", prewarn=gate)     # T-104 part 3e
            with transaction.atomic():
                ex = services.save_exit(request, location=loc, source=source, day=day, title=title, amount=amount,
                                        note=p.get("note", ""), client_token=p.get("client_token"))
                if not once.is_repeat(ex):
                    gate.record(request, ex, loc, texts=False)     # exit figures never kept in the log
            messages.success(request, "خروج ثبت شد و فقط از موجودی همین کارت کم شد.")
            if not any(w.code == "balance" for w in gate.warns):
                _warn(request, services.source_balance_warning(source, day, "خروج"))
        elif action == "real":
            amount = amount_of(allow_zero=True)
            if errors:
                raise BusinessError("مبلغ موجودی واقعی معتبر نیست.")
            current = services.current_real(source, day)
            if current is None or current.amount != amount:
                services.save_real_balance(request, source=source, day=day, amount=amount, note=p.get("note", ""))
                messages.success(request, f"موجودی واقعی «{source.card_label}» ثبت شد.")
            else:
                messages.info(request, "تغییری برای ذخیره نبود.")
        else:
            messages.error(request, "فرم نامعتبر است.")
    except BusinessError as e:
        messages.error(request, str(e))
        if getattr(e, "quote", None) is not None:              # T-107a: the form opens again with the new figure
            from apps.personnel.payment_views import refill
            p = refill(p, e.quote)
        if isinstance(e, once.FormUsed):                       # T-107a part 3: open again with a fresh token
            p = p.copy()
            p["client_token"] = once.new()
        return _render_card(request, source, day, post=p, errors=errors, open_form=action)
    # T-060 (owner, D-073): month-to-date card shortage above its allowance = a warning (never blocks); the owner sees
    # it live on the owner dashboard (replaces the daily card warning of D-066)
    # T-066 (owner, D-085): owner and partners only — managers no longer get it
    if request.user.sees_shortage_alerts:
        _warn(request, services.card_mtd_warning(source, day))
    anchor = "summary" if action == "real" else "entries"
    return redirect(_card_url(loc, source, day, anchor))
