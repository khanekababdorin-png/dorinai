"""Supplier / counterparty accounts and barats.

Owner pages (owner_required, /owner/parties/...): every identity, central account, branch account and barat.
Branch pages (branch_access, /branch/<b>/suppliers/... and /branch/<b>/barats/...): ONLY that branch's supplier accounts
and barats. A central account is never reachable through a branch URL (404). Every operation is ALSO checked in
apps/parties/services.py. Both sides use the same helpers and templates.
"""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.accounts.permissions import branch_access, owner_required
from apps.branch.forms import VoidForm
from apps.branch.models import PaymentSource, PersonAccount
from apps.branch.services import BusinessError, can_edit_day
from apps.core.nexturl import follow_next
from apps.central import services as central_services
from apps.core import jalali
from apps.core.models import AuditLog, Location
from apps.core.money import format_amount
from apps.files import services as file_services
from . import services
from .forms import (BaratEditForm, BaratForm, BranchAccountForm, CounterpartyEditForm, CounterpartyForm, EntryForm,
                    LedgerFilterForm, OpeningForm, ReasonForm)
from .models import Barat, Counterparty, CounterpartyEntry, CounterpartyOpening, PartyAccount


def _branches():
    return Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True).order_by("id")


def _form(request, form, title, what, action, back):
    """Runs an action; BusinessError messages are shown on the form."""
    if request.method == "POST" and form.is_valid():
        try:
            result = action(form.cleaned_data)
        except BusinessError as e:
            form.add_error(None, str(e))
        else:
            return redirect(result or back)
    return render(request, "finance/owner_form.html", {"form": form, "title": title, "what": what, "back_url": back})


def _history(obj):
    return AuditLog.objects.filter(object_type=obj.__class__.__name__, object_id=str(obj.pk)).select_related("actor")


# ------------------------------------------------------------------ shared account pages

class Urls:
    """URL builder for one side (owner or a branch), so templates stay the same."""

    def __init__(self, loc=None):
        self.loc = loc

    def _r(self, owner_name, branch_name, *args):
        if self.loc is None:
            return reverse(f"owner:{owner_name}", args=args)
        return reverse(f"parties:{branch_name}", args=[self.loc.code, *args])

    def list(self):
        return reverse("owner:parties") if self.loc is None else reverse("parties:suppliers", args=[self.loc.code])

    def ledger(self, acc):
        return self._r("party_account", "supplier", acc.pk)

    def opening(self, acc):
        return self._r("party_account_opening", "supplier_opening", acc.pk)

    def entry_new(self, acc):
        return self._r("party_entry_new", "supplier_entry_new", acc.pk)

    def entry_edit(self, e):
        return self._r("party_entry_edit", "supplier_entry_edit", e.pk)

    def entry_void(self, e):
        return self._r("party_entry_void", "supplier_entry_void", e.pk)

    def toggle(self, acc):
        return self._r("party_account_toggle", "supplier_toggle", acc.pk)


def _ledger_page(request, acc, urls):
    branches = list(_branches())
    form = LedgerFilterForm(request.GET or None, branches=branches if acc.is_central else ())
    loc = date_from = date_to = None
    if form.is_bound and form.is_valid():
        code = form.cleaned_data["branch"]
        loc = next((b for b in branches if b.code == code), None) if acc.is_central else None
        date_from, date_to = form.cleaned_data["date_from"], form.cleaned_data["date_to"]
    led = services.ledger(acc, location=loc, date_from=date_from, date_to=date_to)
    can_write = (request.user.is_owner or (not acc.is_central and request.user.location_id == acc.location_id)) \
        and acc.is_active and acc.counterparty.is_active
    for r in led.rows:
        r.editable = (isinstance(r.obj, CounterpartyEntry) and not r.is_void and can_write
                      and (request.user.is_owner or can_edit_day(request.user, acc.location, r.day)))
        r.edit_url = urls.entry_edit(r.obj) if r.editable else ""
        r.void_url = urls.entry_void(r.obj) if r.editable else ""
    return render(request, "parties/ledger.html", {
        "acc": acc, "cp": acc.counterparty, "led": led, "form": form, "urls": urls, "can_write": can_write,
        "can_manage": request.user.is_owner,          # opening / activate / deactivate: owner only (T-005)
        "filtered": bool(loc or date_from or date_to), "openings": acc.openings.select_related("created_by"),
        "before_label": services.balance_label(led.balance_before), "end_label": services.balance_label(led.balance_end),
        "names": services.name_history(acc.counterparty) if request.user.is_owner else (),
        "edit_name_url": reverse("owner:party_edit", args=[acc.counterparty_id]) if request.user.is_owner else "",
        "opening_url": urls.opening(acc), "entry_url": urls.entry_new(acc), "toggle_url": urls.toggle(acc),
        "back_url": urls.list() if not request.user.is_owner or urls.loc else reverse("owner:party_detail", args=[acc.counterparty_id])})


def _opening_page(request, acc, urls):
    op = services.current_opening(acc)
    initial = ({"direction": op.direction, "amount": op.amount, "start_date": op.start_date} if op
               else {"direction": "settled", "start_date": timezone.localdate()})

    def act(d):
        services.set_opening(request, acc=acc, direction=d["direction"], amount=d["amount"], start_date=d["start_date"],
                             note=d["note"])
        messages.success(request, f"مبلغ افتتاحیه‌ی {acc} ثبت شد.")
    return _form(request, OpeningForm(request.POST or None, initial=initial), f"مبلغ افتتاحیه — {acc}",
                 "سوابق قبلی تغییر نمی‌کنند؛ نسخه‌ی قبلی افتتاحیه نگه داشته می‌شود و فقط مانده دوباره محاسبه می‌شود. "
                 "ثبت‌های پیش از تاریخ شروع داخل همین مبلغ افتتاحیه حساب می‌شوند.", act, urls.ledger(acc))


def _entry_page(request, acc, urls, entry=None):
    kind = request.GET.get("kind")
    initial = ({"kind": entry.kind, "entry_date": entry.entry_date, "amount": entry.amount,
                "description": entry.description, "external_ref": entry.external_ref,
                "payment_source": entry.payment_source_id} if entry
               else {"kind": kind if kind in CounterpartyEntry.Kind.values else "invoice",
                     "entry_date": timezone.localdate()})
    sources = None if acc.is_central else PaymentSource.objects.filter(location=acc.location, is_active=True)
    form = EntryForm(request.POST or None, initial=initial, owner_scope=request.user.is_owner, sources=sources)

    def act(d):
        e = services.save_entry(request, acc=acc, entry=entry, kind=d["kind"], entry_date=d["entry_date"],
                                amount=d["amount"], description=d["description"], external_ref=d["external_ref"],
                                payment_source=d.get("payment_source"))
        messages.success(request, f"{e.get_kind_display()} {format_amount(e.amount)} ریال در {acc} ثبت شد.")
        if e.payment_source_id:            # D-034 (T-016a): never blocked; warning only
            from apps.finance.services import source_balance_warning
            msg = source_balance_warning(e.payment_source, e.entry_date, "پرداخت")
            if msg:
                messages.warning(request, msg)
        if not entry and request.POST.get("next") == "suppliers" and urls.loc is not None:   # T-008 inline form
            return reverse("parties:suppliers", args=[urls.loc.code])
    title = f"اصلاح {entry.get_kind_display()} — {acc}" if entry else f"ثبت فاکتور یا پرداخت — {acc}"
    return _form(request, form, title, "فاکتور بدهی دُرین را زیاد و پرداخت آن را کم می‌کند. هر پرداخت باید منبع داشته "
                 "باشد و از موجودی همان منبع شعبه کم می‌شود. اصلاح‌ها با مقدار قبلی و جدید در سوابق عملیات ثبت می‌شوند. "
                 "پرداخت از پوز X لازم نیست اینجا ثبت شود؛ از گزارش صندوق خودکار می‌آید." if not acc.is_central else
                 "در حساب مرکزی فقط فاکتور ثبت می‌شود؛ پرداخت به تأمین‌کننده‌ی مرکزی از پوز X او یا با برات شعبه ثبت می‌شود.",
                 act, urls.ledger(acc))


def _entry_void_page(request, entry, urls):
    back = urls.ledger(entry.account)
    form = VoidForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.void_entry(request, entry, form.cleaned_data["reason"])
        except BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "رویداد باطل شد؛ سابقه‌ی آن باقی است.")
        return redirect(back)
    return render(request, "branch/void_confirm.html", {
        "form": form, "title": f"ابطال {entry.get_kind_display()}", "back_url": back,
        "what": f"{entry.account} — {format_amount(entry.amount)} ریال — {jalali.format_date(entry.entry_date)}"})


def _toggle_page(request, acc, urls):
    verb = "غیرفعال‌کردن" if acc.is_active else "فعال‌کردن"

    def act(d):
        services.set_account_active(request, acc=acc, active=not acc.is_active, reason=d["reason"])
        messages.success(request, f"{acc} {'فعال' if acc.is_active else 'غیرفعال'} شد.")
    return _form(request, ReasonForm(request.POST or None), f"{verb} {acc}",
                 "حساب غیرفعال سوابق و مانده‌اش را نگه می‌دارد، ولی ثبت جدید و پوز X جدید نمی‌گیرد.", act, urls.ledger(acc))


# ------------------------------------------------------------------ owner pages

@owner_required
def party_list(request):
    rows = [{"ov": services.overview(cp),
             "pos": list(PersonAccount.objects.filter(counterparty=cp).select_related("location", "account"))}
            for cp in Counterparty.objects.all()]
    return render(request, "parties/list.html", {"rows": rows, "pending": len(services.pending_barat_lines())})


@owner_required
def party_new(request):
    def act(d):
        cp = services.create_counterparty(request, name=d["name"], note=d["note"], scope=d["scope"],
                                          location=d["branch"])
        messages.success(request, f"طرف‌حساب «{cp.name}» ثبت شد.")
        return reverse("owner:party_detail", args=[cp.pk])
    return _form(request, CounterpartyForm(request.POST or None, branches=_branches()), "طرف‌حساب / تأمین‌کننده‌ی جدید",
                 "نوع طرف حساب را حتماً انتخاب کنید. هویت شخص یک بار ثبت می‌شود. حساب مرکزی و حساب هر شعبه جدا از هم نگه داشته می‌شوند و هرگز ادغام نمی‌شوند.",
                 act, reverse("owner:parties"))


@owner_required
def party_detail(request, pk):
    """T-024 (B9): ONE window per counterparty — identity (name, note), every account with its opening balance,
    activation, ledger and new entry, opening a central or branch account, its «پوز X», name history. Every action
    calls the existing service (audited); a missing reason is filled in, never blocking the owner."""
    from apps.core import jalali as _j
    from apps.core.money import parse_amount
    cp = get_object_or_404(Counterparty, pk=pk)
    if request.method == "POST":
        P, act = request.POST, request.POST.get("action")
        reason = (P.get("reason") or P.get("note") or "").strip() or "از پنجره‌ی طرف‌حساب (مالک)"
        try:
            if act == "edit":
                services.update_counterparty(request, cp=cp, name=P.get("name", cp.name).strip() or cp.name,
                                             note=P.get("cp_note", ""), reason=reason)
            elif act == "toggle":
                services.set_active(request, cp=cp, active=not cp.is_active, reason=reason)
            elif act == "open_central":
                services.ensure_central_account(request, cp)
            elif act == "open_branch":
                services.open_account_from_branch(request, location=get_object_or_404(_branches(), pk=P.get("location")),
                                                  scope="branch", counterparty=cp)
            elif act in ("opening", "acc_toggle"):
                acc = get_object_or_404(PartyAccount, pk=P.get("account"), counterparty=cp)
                if act == "acc_toggle":
                    services.set_account_active(request, acc=acc, active=not acc.is_active, reason=reason)
                else:
                    raw = (P.get("amount") or "").strip()
                    services.set_opening(request, acc=acc, direction=P.get("direction") or "settled",
                                         amount=parse_amount(raw) if raw else 0,
                                         start_date=_j.parse(P.get("start_date")) if P.get("start_date")
                                         else timezone.localdate(), note=reason)
            else:
                raise BusinessError("درخواست نامعتبر است.")
        except (BusinessError, ValueError) as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "ذخیره شد (در سوابق عملیات ثبت شد).")
        return redirect("owner:party_detail", cp.pk)
    ov = services.overview(cp)
    rows = ([ov.central] if ov.central else []) + list(ov.branches)
    has_branch = {a.acc.location_id for a in ov.branches}
    return render(request, "parties/detail.html", {
        "cp": cp, "ov": ov, "rows": rows, "names": services.name_history(cp),
        "directions": CounterpartyOpening.Direction.choices, "today": timezone.localdate(),
        "free_branches": [b for b in _branches() if b.pk not in has_branch],
        "pos": PersonAccount.objects.filter(counterparty=cp).select_related("location", "account__location")})


@owner_required
def party_central_open(request, pk):
    cp = get_object_or_404(Counterparty, pk=pk)
    if request.method == "POST":
        acc = services.ensure_central_account(request, cp)
        messages.success(request, f"حساب مرکزی «{cp.name}» باز شد.")
        return redirect("owner:party_account", acc.pk)
    return redirect("owner:party_detail", cp.pk)


@owner_required
def party_edit(request, pk):
    cp = get_object_or_404(Counterparty, pk=pk)

    def act(d):
        services.update_counterparty(request, cp=cp, name=d["name"], note=d["note"], reason=d["reason"])
        messages.success(request, "طرف‌حساب ویرایش شد.")
    return _form(request, CounterpartyEditForm(request.POST or None, initial={"name": cp.name, "note": cp.note}),
                 f"ویرایش طرف‌حساب «{cp.name}»", "نام پوزهای X وصل‌شده در شعب هم به‌روز می‌شود؛ سوابق مالی تغییر نمی‌کند.",
                 act, reverse("owner:party_detail", args=[cp.pk]))


@owner_required
def party_opening(request, pk):
    """Opening of the identity's CENTRAL account (kept URL of 1405/09/22)."""
    cp = get_object_or_404(Counterparty, pk=pk)
    acc = services.central_account(cp) or services.ensure_central_account(request, cp)
    return _opening_page(request, acc, Urls())


@owner_required
def party_toggle(request, pk):
    cp = get_object_or_404(Counterparty, pk=pk)
    verb = "غیرفعال‌کردن" if cp.is_active else "فعال‌کردن"

    def act(d):
        services.set_active(request, cp=cp, active=not cp.is_active, reason=d["reason"])
        messages.success(request, f"طرف‌حساب «{cp.name}» {'فعال' if cp.is_active else 'غیرفعال'} شد.")
    return _form(request, ReasonForm(request.POST or None), f"{verb} طرف‌حساب «{cp.name}»",
                 "طرف‌حساب غیرفعال در هیچ شعبه‌ای برای ثبت جدید انتخاب نمی‌شود؛ سوابق و مانده‌ی همه‌ی حساب‌هایش باقی است.",
                 act, reverse("owner:parties"))


@owner_required
def party_delete(request, pk):
    """T-029 (owner decision D-044): the owner can ALWAYS delete a counterparty. The page first lists every linked
    record (invoices with date / amount; payments with date, card or cash-report day, amount) so they can be
    re-entered elsewhere; on confirm (reason + the name typed again) the counterparty and those records are removed."""
    cp = get_object_or_404(Counterparty, pk=pk)
    error = None
    if request.method == "POST":
        try:
            name = cp.name
            services.hard_delete_counterparty(request, cp=cp, reason=request.POST.get("reason", ""),
                                              confirm_name=request.POST.get("confirm_name", ""))
        except BusinessError as e:
            error = str(e)
        else:
            messages.success(request, f"طرف‌حساب «{name}» و سوابق آن از حساب‌ها حذف شد؛ همه‌ی مانده‌ها دوباره حساب شد.")
            return redirect("owner:parties")
    return render(request, "parties/delete.html", {"cp": cp, "pv": services.deletion_preview(cp), "error": error,
                                                   "back_url": reverse("owner:party_detail", args=[cp.pk])})


@owner_required
def party_ledger(request, pk):
    """Kept URL (1405/09/22): the identity's central account history, or its overview when it has none."""
    cp = get_object_or_404(Counterparty, pk=pk)
    acc = services.central_account(cp)
    if acc is None:
        return redirect("owner:party_detail", cp.pk)
    return _ledger_page(request, acc, Urls())


def _owner_acc(pk):
    return get_object_or_404(PartyAccount.objects.select_related("counterparty", "location"), pk=pk)


@owner_required
def party_account(request, pk):
    return _ledger_page(request, _owner_acc(pk), Urls())


@owner_required
def party_account_opening(request, pk):
    return _opening_page(request, _owner_acc(pk), Urls())


@owner_required
def party_entry_new(request, pk):
    return _entry_page(request, _owner_acc(pk), Urls())


@owner_required
def party_entry_edit(request, pk):
    e = get_object_or_404(CounterpartyEntry, pk=pk)
    return _entry_page(request, e.account, Urls(), entry=e)


@owner_required
def party_entry_void(request, pk):
    return _entry_void_page(request, get_object_or_404(CounterpartyEntry, pk=pk), Urls())


@owner_required
def party_account_toggle(request, pk):
    return _toggle_page(request, _owner_acc(pk), Urls())


@owner_required
def owner_balances(request):
    """T-006: the balance of EVERY account (central + every branch) on one page, with a filter: all / central / one
    branch. Read-only; balances come from services.account (no new formula). Correction = a new opening version."""
    branches = list(_branches())
    code = request.GET.get("branch", "")
    qs = PartyAccount.objects.select_related("counterparty", "location")
    if code == "central":
        qs = qs.filter(location__isnull=True)
    elif any(b.code == code for b in branches):
        qs = qs.filter(location__code=code)
    else:
        code = ""
    return render(request, "parties/balances.html", {
        "accounts": [services.account(a) for a in qs], "branches": branches, "branch": code})


@owner_required
def owner_barats(request):
    branches = list(_branches())
    code = request.GET.get("branch", "")
    loc = next((b for b in branches if b.code == code), None)
    qs = Barat.objects.select_related("location", "account__counterparty", "central_payment", "created_by")
    if loc:
        qs = qs.filter(location=loc)
    return render(request, "parties/barats.html", {
        "barats": qs[:300], "pending": services.pending_barat_lines(loc), "branches": branches, "branch": code,
        "is_owner_page": True})


# ------------------------------------------------------------------ branch pages (own branch only)

def _branch_acc(request, pk):
    """An account WITH THIS BRANCH only; a central account or another branch's account -> 404."""
    return get_object_or_404(PartyAccount.objects.select_related("counterparty", "location"),
                             pk=pk, location=request.location)


@branch_access()
def suppliers(request):
    loc = request.location
    accounts = [services.account(a) for a in services.branch_accounts(loc)]
    # T-008: an inline «ثبت فاکتور» form per active account. It posts to the existing supplier_entry_new view of
    # THAT account (account in the URL; another branch's account = 404) and is saved by services.save_entry.
    today = timezone.localdate()
    rows = []
    for a in accounts:
        form = None
        if request.can_write and a.acc.is_active and a.acc.counterparty.is_active:
            form = EntryForm(initial={"kind": "invoice", "entry_date": today}, auto_id=f"id_inv{a.acc.pk}_%s",
                             owner_scope=request.user.is_owner, sources=None)   # sources=None: invoice fields only
        rows.append({"a": a, "form": form})
    return render(request, "parties/branch_list.html", {
        "accounts": accounts, "rows": rows, "urls": Urls(loc), "pending": len(services.pending_barat_lines(loc))})


def _owner_only(request):
    """T-005 (owner decision 1405/09/22): opening accounts, activating / deactivating them and opening balances are
    OWNER ONLY. A branch manager gets 403 (also checked in apps/parties/services.py)."""
    if not request.user.is_owner:
        raise PermissionDenied


@branch_access(write=True)
def supplier_new(request):
    _owner_only(request)
    loc = request.location
    qs = Counterparty.objects.filter(is_active=True).order_by("name")

    def act(d):
        acc = services.open_account_from_branch(request, location=loc, scope=d["scope"], counterparty=d["counterparty"],
                                                name=d["new_name"])
        messages.success(request, f"{acc} باز شد. مبلغ افتتاحیه را ثبت کنید.")
        if acc.is_central:
            return reverse("owner:party_account", args=[acc.pk])
        return reverse("parties:supplier", args=[loc.code, acc.pk])
    return _form(request, BranchAccountForm(request.POST or None, queryset=qs), f"طرف حساب جدید — شعبه {loc.name}",
                 "نوع طرف حساب را حتماً انتخاب کنید. حساب مرکزی و حساب هر شعبه جدا از هم نگه داشته می‌شوند و هرگز "
                 "ادغام نمی‌شوند.", act, reverse("parties:suppliers", args=[loc.code]))


@branch_access()
def supplier(request, pk):
    return _ledger_page(request, _branch_acc(request, pk), Urls(request.location))


@branch_access(write=True)
def supplier_opening(request, pk):
    acc = _branch_acc(request, pk)      # a central / other branch's account -> 404 first
    _owner_only(request)
    return _opening_page(request, acc, Urls(request.location))


@branch_access(write=True)
def supplier_entry_new(request, pk):
    return _entry_page(request, _branch_acc(request, pk), Urls(request.location))


@follow_next
@branch_access(write=True)
def supplier_entry_edit(request, pk):
    e = get_object_or_404(CounterpartyEntry, pk=pk, account__location=request.location)
    return _entry_page(request, e.account, Urls(request.location), entry=e)


@follow_next
@branch_access(write=True)
def supplier_entry_void(request, pk):
    e = get_object_or_404(CounterpartyEntry, pk=pk, account__location=request.location)
    return _entry_void_page(request, e, Urls(request.location))


@branch_access(write=True)
def supplier_toggle(request, pk):
    acc = _branch_acc(request, pk)      # a central / other branch's account -> 404 first
    _owner_only(request)
    return _toggle_page(request, acc, Urls(request.location))


@branch_access()
def barats(request):
    loc = request.location
    qs = Barat.objects.filter(location=loc).select_related("account__counterparty", "created_by", "central_payment")
    return render(request, "parties/barats.html", {"barats": qs[:300], "pending": services.pending_barat_lines(loc)})


def _parse_day(request):
    raw = request.GET.get("date") or request.POST.get("date")
    if raw:
        try:
            return jalali.parse(raw)
        except ValueError:
            messages.error(request, "تاریخ نامعتبر بود؛ امروز نمایش داده می‌شود.")
    return timezone.localdate()


@branch_access(write=True)
def barat_new(request):
    loc = request.location
    token = request.POST.get("client_token", "")
    if request.method == "POST" and token:
        done = Barat.objects.filter(client_token=token, location=loc).first()
        if done:                 # the same form sent again: show the document already recorded, never a second one
            messages.info(request, f"این فرم قبلاً ثبت شده بود (برات {done.number})؛ سند دوم ساخته نشد.")
            return redirect("parties:barat_detail", loc.code, done.pk)
    day = _parse_day(request)
    sources = services.barat_sources(loc, day)
    form = BaratForm(request.POST or None, sources=sources, accounts=services.central_supplier_accounts())
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            barat, created = services.create_barat(
                request, location=loc, day=day, source_key=d["source"], amount=d["amount"], account=d["account"],
                description=d["description"], client_token=d["client_token"])
        except BusinessError as e:
            form.add_error(None, str(e))
        else:
            if created:
                messages.success(request, f"برات {barat.number} ثبت شد: هم بدهی مرکزی به تأمین‌کننده و هم بدهی شعبه به "
                                          f"مرکزی به مبلغ {format_amount(barat.amount)} ریال کم شد.")
            else:
                messages.info(request, f"این فرم قبلاً ثبت شده بود (برات {barat.number}); سند دوم ساخته نشد.")
            return redirect("parties:barat_detail", loc.code, barat.pk)
    return render(request, "parties/barat_form.html", {
        "form": form, "day": day, "sources": sources, "can_edit_day": can_edit_day(request.user, loc, day),
        "warnings": central_services.day_warnings(loc, day)})


@branch_access()
def barat_detail(request, pk):
    loc = request.location
    b = get_object_or_404(Barat.objects.select_related("account__counterparty", "central_payment", "closing", "person",
                                                       "expense__payment_source", "created_by", "voided_by"),
                          pk=pk, location=loc)
    can_change = not b.is_void and request.can_write and can_edit_day(request.user, loc, b.barat_date)
    return render(request, "parties/barat_detail.html", {
        "b": b, "can_change": can_change, "history": _history(b),
        "files": file_services.attachments_for(b.central_payment), "link": file_services.link_key(b.central_payment)})


@branch_access(write=True)
def barat_edit(request, pk):
    b = get_object_or_404(Barat, pk=pk, location=request.location)
    back = reverse("parties:barat_detail", args=[request.location.code, b.pk])

    def act(d):
        services.update_barat(request, b, description=d["description"])
        messages.success(request, "شرح برات اصلاح شد.")
    return _form(request, BaratEditForm(request.POST or None, initial={"description": b.description}),
                 f"اصلاح شرح برات {b.number}", "مبلغ، منبع یا تأمین‌کننده اصلاح نمی‌شود؛ برای آن برات را باطل و دوباره ثبت کنید.",
                 act, back)


@branch_access(write=True)
def barat_void(request, pk):
    b = get_object_or_404(Barat, pk=pk, location=request.location)
    back = reverse("parties:barat_detail", args=[request.location.code, b.pk])
    form = VoidForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.void_barat(request, b, form.cleaned_data["reason"])
        except BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, f"برات {b.number} و پرداخت به مرکزی آن باطل شد؛ منبع دوباره آزاد است.")
        return redirect(back)
    return render(request, "branch/void_confirm.html", {
        "form": form, "title": f"ابطال برات {b.number}", "back_url": back,
        "what": f"{b.account.counterparty.name} — {format_amount(b.amount)} ریال. هر دو اثر حسابداری برات برداشته می‌شود."})
