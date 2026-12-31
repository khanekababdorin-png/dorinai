"""Supplier / counterparty accounts.

Owner pages (owner_required, /owner/parties/...): every identity, central account and branch account.
Branch pages (branch_access, /branch/<b>/suppliers/...): ONLY that branch's supplier accounts.
T-038 (owner, D-048): the barat pages (branch and owner) are removed from the UI; barats are still made automatically
(cash report «پوز X» of a central supplier, «بابت حساب مرکزی» on the cards page) by apps/parties/services.py. A central account is never reachable through a branch URL (404). Every operation is ALSO checked in
apps/parties/services.py. Both sides use the same helpers and templates.
"""
import uuid

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from apps.accounts.permissions import branch_access, owner_required
from apps.branch.forms import VoidForm
from apps.branch.models import PaymentSource, PersonAccount
from apps.branch.services import BusinessError, can_edit_day
from apps.core.nexturl import follow_next
from apps.core import jalali, once, prewarn
from apps.core.models import AuditLog, Location
from apps.core.money import format_amount
from . import services, soft
from .forms import (BranchAccountForm, CounterpartyEditForm, CounterpartyForm, EntryForm,
                    LedgerFilterForm, OpeningForm, ReasonForm)
from .models import Counterparty, CounterpartyEntry, CounterpartyOpening, PartyAccount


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

    def soft(self, acc):
        return self._r("party_soft", "supplier_soft", acc.pk)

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
    from apps.warehouse.returns import history_rows
    goods = history_rows([r.obj for r in led.rows if isinstance(r.obj, CounterpartyEntry)], request.user)      # T-107b part 6
    for r in led.rows:
        r.goods = goods.get(r.obj.pk, ()) if isinstance(r.obj, CounterpartyEntry) else ()
    can_write = (request.user.is_owner or (not acc.is_central and request.user.manages_branch(acc.location))) \
        and acc.is_active and acc.counterparty.is_active
    for r in led.rows:
        r.editable = (isinstance(r.obj, CounterpartyEntry) and not r.is_void and can_write
                      and (request.user.is_owner or can_edit_day(request.user, acc.location, r.day)))
        r.edit_url = urls.entry_edit(r.obj) if r.editable and not r.is_writeoff else ""
        # T-075: a write-off is never edited; only the owner may void it
        r.void_url = urls.entry_void(r.obj) if r.editable and (request.user.is_owner or not r.is_writeoff) else ""
        if r.is_soft:                       # T-107b: the owner always; a partner / manager only their own
            r.void_url = urls.entry_void(r.obj) if soft.can_void(request.user, r.obj) else ""
        if r.editable and r.is_return:      # T-088: «مرجوعی بار» has its own form (weight, delivery) on «خرید مرکزی»
            r.edit_url = reverse("office:purchase_edit", args=[r.obj.pk])
            r.void_url = reverse("office:purchase_void", args=[r.obj.pk])
    return render(request, "parties/ledger.html", {
        "acc": acc, "cp": acc.counterparty, "led": led, "form": form, "urls": urls, "can_write": can_write,
        # T-089 (owner): the balance shown with its sign only — «−» = DORIN owes (display only, same figure)
        "balance_signed": -led.account.balance if led.account.balance is not None else None,
        "timeline": list(reversed(led.rows)),
        "soft_url": "" if soft.refusal(request.user, acc, led.account.balance) else urls.soft(acc),      # T-107b (D-127)
        "can_manage": request.user.is_owner,          # opening / activate / deactivate: owner only (T-005)
        "filtered": bool(loc or date_from or date_to), "openings": acc.openings.select_related("created_by"),
        "before_label": services.balance_label(led.balance_before, acc),
        "end_label": services.balance_label(led.balance_end, acc),
        "open_problem": services.open_balance_problem(acc) if request.user.is_owner and acc.is_active else None,
        "names": services.name_history(acc.counterparty) if request.user.is_owner else (),
        "edit_name_url": reverse("owner:party_edit", args=[acc.counterparty_id]) if request.user.is_owner else "",
        "opening_url": urls.opening(acc), "entry_url": urls.entry_new(acc), "toggle_url": urls.toggle(acc),
        "back_url": urls.list() if not request.user.is_owner or urls.loc else reverse("owner:party_detail", args=[acc.counterparty_id])})


def _save_opening(request, acc, direction, amount, start_date, note):
    """T-107d (D-129): the one save of an opening with its warnings (far from the one before, the other side)."""
    from apps.finance import prechecks
    op = services.current_opening(acc)
    with transaction.atomic():
        row = services.set_opening(request, acc=acc, direction=direction, amount=amount, start_date=start_date, note=note)
        prewarn.saved(request, row, prechecks.opening(row.amount, op.amount if op else None,
                                                      bool(op and prechecks.turned(op.direction, row.direction))), acc.location)


def _opening_page(request, acc, urls):
    op = services.current_opening(acc)
    initial = ({"direction": op.direction, "amount": op.amount, "start_date": op.start_date} if op
               else {"direction": "settled", "start_date": timezone.localdate()})

    def act(d):
        _save_opening(request, acc, d["direction"], d["amount"], d["start_date"], d["note"])
        messages.success(request, f"مبلغ افتتاحیه‌ی {acc} ثبت شد.")
    return _form(request, OpeningForm(request.POST or None, initial=initial, acc=acc), f"مبلغ افتتاحیه — {acc}",
                 "سوابق قبلی تغییر نمی‌کنند؛ نسخه‌ی قبلی افتتاحیه نگه داشته می‌شود و فقط مانده دوباره محاسبه می‌شود. "
                 "ثبت‌های پیش از تاریخ شروع داخل همین مبلغ افتتاحیه حساب می‌شوند.", act, urls.ledger(acc))


def save_entry_asked(request, acc, entry=None, **data):
    """T-107d (D-129): services.save_entry of an invoice, a payment or a return of a supplier with its warnings asked before
    the commit; a correction is asked only about what it changes. The central pages use the same function."""
    from apps.finance import prechecks
    from apps.warehouse import prechecks as goods_checks
    K = CounterpartyEntry.Kind
    key = lambda e: {"amount": (e.amount, e.kind, e.payment_source_id), "date": e.entry_date,      # noqa: E731
                     "qty": (e.stock_item_id, e.stock_qty)}
    old = key(entry) if entry is not None else None
    repeat = entry is None and once.find(CounterpartyEntry, data.get("client_token"), request.user) is not None
    with transaction.atomic():
        e = services.save_entry(request, acc=acc, entry=entry, **data)
        if e.kind == K.INVOICE:
            warns = prechecks.supplier_invoice(acc, e.entry_date, e.amount, exclude=e.pk)
        elif e.kind == K.PAYMENT:
            warns = prechecks.supplier(request.user, acc.location, e.payment_source, e.entry_date, e.amount, acc, exclude=e.pk)
        else:
            warns = [w for w in (prechecks.supplier_side(acc, e.amount, "برگشت"), prewarn.old_day(e.entry_date)) if w]
            warns += goods_checks.supplier_return(request.user, e)
        prewarn.saved(request, e, prewarn.changed(old, key(e), warns) if old else warns, acc.location, repeat=repeat)
    return e


def _entry_page(request, acc, urls, entry=None):
    if entry is not None and entry.is_return:      # T-088: edited only with its own form
        return redirect("office:purchase_edit", entry.pk)
    if entry is not None and services.is_goods_entry(entry):     # T-093a: goods and debt together, on its own page
        return redirect("office:goods_edit", entry.goods.pk)
    if entry is not None:                                        # T-110 (D-130)
        from apps.warehouse.bought_views import made_redirect
        made = made_redirect(request, entry)
        if made is not None:
            return made
    kind = request.GET.get("kind")
    initial = ({"kind": entry.kind, "entry_date": entry.entry_date, "amount": entry.amount,
                "description": entry.description, "external_ref": entry.external_ref,
                "payment_source": entry.payment_source_id} if entry
               else {"kind": kind if kind in ("invoice", "payment") else "invoice",
                     "entry_date": timezone.localdate(), "client_token": uuid.uuid4().hex})
    sources = None if acc.is_central else PaymentSource.objects.filter(location=acc.location, is_active=True)
    form = EntryForm(request.POST or None, initial=initial, owner_scope=request.user.is_owner, sources=sources)
    back = urls.ledger(acc)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            e = save_entry_asked(request, acc, entry, kind=d["kind"], entry_date=d["entry_date"],
                                 amount=d["amount"], description=d["description"],
                                 external_ref=d["external_ref"], payment_source=d.get("payment_source"),
                                 client_token=(d.get("client_token") or None) if entry is None else None)
        except BusinessError as err:
            form.add_error(None, str(err))
        else:
            messages.success(request, f"{e.get_kind_display()} {format_amount(e.amount)} ریال در {acc} ثبت شد.")
            if entry is None and acc.location_id is not None:
                from apps.warehouse.bought_views import ask_same     # T-110 (D-130)
                asked = ask_same(request, e, back)
                if asked is not None:
                    return asked
            if e.kind == CounterpartyEntry.Kind.PAYMENT:
                offer_soft(request, acc, urls)                       # T-107b part 5b
            if not entry and request.POST.get("next") == "suppliers" and urls.loc is not None:   # T-008 inline
                return redirect(reverse("parties:suppliers", args=[urls.loc.code]))
            return redirect(back)
    title = f"اصلاح {entry.get_kind_display()} — {acc}" if entry else f"ثبت فاکتور یا پرداخت — {acc}"
    what = ("فاکتور بدهی دُرین را زیاد و پرداخت آن را کم می‌کند. هر پرداخت باید منبع داشته "
            "باشد و از موجودی همان منبع شعبه کم می‌شود. اصلاح‌ها با مقدار قبلی و جدید در سوابق عملیات ثبت می‌شوند. "
            "پرداخت از پوز X لازم نیست اینجا ثبت شود؛ از گزارش صندوق خودکار می‌آید." if not acc.is_central else
            "در حساب مرکزی فقط فاکتور ثبت می‌شود؛ پرداخت به تأمین‌کننده‌ی مرکزی از پوز X او (گزارش صندوق) یا «بابت حساب مرکزی» در کارت شعبه ثبت می‌شود.")
    return render(request, "finance/owner_form.html", {"form": form, "title": title, "what": what, "back_url": back})


def _entry_void_page(request, entry, urls):
    if services.is_goods_entry(entry):                           # T-093a
        return redirect("office:goods_void", entry.goods.pk)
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
        "form": form, "title": f"ابطال {entry.kind_name}", "back_url": back,
        "what": f"{entry.account} — {format_amount(entry.amount)} ریال — {jalali.format_date(entry.entry_date)}"})


def offer_soft(request, acc, urls=None):
    """T-107b part 5b: right after a payment, when only a small debt of ours is left and this user may close it: one
    line with a button. Never done by itself."""
    a = soft.offer_after_payment(request.user, acc)
    if a is None:
        return
    url = (urls or Urls(acc.location)).soft(acc) if not acc.is_central else central_soft_url(request.user, acc)
    messages.info(request, format_html('از بدهی ما به «{}» فقط {} تومان مانده است. <a class="btn btn--ghost btn--sm" href="{}">'
                                       'تسویه کامل نرم</a>', acc.counterparty.name, format_amount(a.balance // 10), url))


def central_soft_url(user, acc):
    return reverse("owner:party_soft" if user.is_owner else "office:soft_settle", args=[acc.pk])


def soft_page(request, acc, back):
    """T-107b part 5a: the exact amount, one sentence, one short reason, one confirm. The figure is read again when
    confirming; if it changed nothing is saved and the new one is shown."""
    if not soft.may_use(request.user, acc):
        raise PermissionDenied
    error, reason = "", ""
    if request.method == "POST":
        reason = request.POST.get("reason", "")
        raw = request.POST.get("shown", "")
        try:
            e = soft.settle(request, acc=acc, shown=int(raw) if raw.isascii() and raw.isdigit() else None, reason=reason,
                            client_token=request.POST.get("client_token"))
        except BusinessError as err:
            error = str(err)
        else:
            messages.success(request, f"تسویه نرم {format_amount(e.amount // 10)} تومان ثبت شد؛ بدهی ما به "
                                      f"«{acc.counterparty.name}» بسته شد. پولی جابه‌جا نشد.")
            return redirect(back)
    a = services.account(acc)
    return render(request, "parties/soft.html", {"acc": acc, "a": a, "problem": soft.refusal(request.user, acc, a.balance),
                                                 "error": error, "reason": reason, "token": once.new(), "back_url": back})


def _writeoff_page(request, *, cp=None, acc=None, back):
    """T-075 (owner): deactivation with an open balance. Lists the open accounts; the OWNER may write off the leftover
    (either direction) with a reason and a clear confirmation — one new entry each — and deactivate in one step."""
    accs = [acc] if acc is not None else list(PartyAccount.objects.filter(counterparty=cp).select_related("location", "counterparty"))
    figures = services.accounts(accs)
    rows = [{"acc": a, "a": figures[a.pk], "problem": services.open_balance_problem(a, figures[a.pk])} for a in accs]
    rows = [r for r in rows if r["problem"]]
    error = None
    if request.method == "POST" and request.user.is_owner:
        try:
            services.write_off_and_deactivate(request, cp=cp, acc=acc, reason=request.POST.get("reason", ""),
                                              confirm=request.POST.get("confirm") == "1")
        except BusinessError as e:
            error = str(e)
        else:
            messages.success(request, "اختلاف حذف شد (در گردش حساب ثبت شد) و " +
                             (f"{acc} غیرفعال شد." if acc is not None else f"طرف‌حساب «{cp.name}» غیرفعال شد."))
            return redirect(back)
    return render(request, "parties/writeoff.html", {
        "title": f"غیرفعال‌کردن {acc}" if acc is not None else f"غیرفعال‌کردن طرف‌حساب «{cp.name}»",
        "rows": rows, "error": error, "back_url": back, "can_write_off": request.user.is_owner,
        "missing": any(r["a"].balance is None for r in rows), "no_opening_msg": services.NO_OPENING_MSG})


def _toggle_page(request, acc, urls):
    if acc.is_active and services.open_balance_problem(acc):        # T-075: open balance -> write-off page
        return _writeoff_page(request, acc=acc, back=urls.ledger(acc))
    verb = "غیرفعال‌کردن" if acc.is_active else "فعال‌کردن"

    def act(d):
        services.set_account_active(request, acc=acc, active=not acc.is_active, reason=d["reason"])
        messages.success(request, f"{acc} {'فعال' if acc.is_active else 'غیرفعال'} شد.")
    return _form(request, ReasonForm(request.POST or None), f"{verb} {acc}",
                 "حساب غیرفعال سوابق و مانده‌اش را نگه می‌دارد، ولی ثبت جدید و پوز X جدید نمی‌گیرد.", act, urls.ledger(acc))


# ------------------------------------------------------------------ owner pages

@owner_required
def party_list(request):
    # T-075 (owner): two boxes — central counterparties and branch counterparties; first view = name + balance only
    # (with central / with each branch, labelled); details and history open from the name. Deactivated ones (or a
    # deactivated account) only in the separate «غیرفعال» list, where the owner can reactivate them.
    central, branch, inactive = [], [], []
    cps = list(Counterparty.objects.order_by("name"))
    overviews = services.overviews(cps)                 # T-109: every balance of the page read together
    for cp in cps:
        ov = overviews[cp.pk]
        accs = ([ov.central] if ov.central else []) + list(ov.branches)
        if not cp.is_active:
            inactive.append({"cp": cp, "what": "طرف‌حساب غیرفعال", "open": [a for a in accs if a.balance]})
            continue
        if ov.central and ov.central.acc.is_active:
            central.append({"cp": cp, "a": ov.central})
        live = [a for a in ov.branches if a.acc.is_active]
        if live:
            branch.append({"cp": cp, "accounts": live})
        for a in accs:
            if not a.acc.is_active:     # (accounts deactivated before T-075 may still hold a balance: shown here)
                inactive.append({"cp": cp, "what": f"{a.acc.scope_label} غیرفعال", "open": [a] if a.balance else []})
        if not any(a.acc.is_active for a in accs):
            inactive.append({"cp": cp, "what": "بدون حساب فعال", "open": []})
    return render(request, "parties/list.html", {"central": central, "branch": branch, "inactive": inactive})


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
                if cp.is_active and any(services.open_balance_problem(a) for a in PartyAccount.objects.filter(counterparty=cp)):
                    return redirect("owner:party_toggle", cp.pk)          # T-075: open balance -> write-off page
                services.set_active(request, cp=cp, active=not cp.is_active, reason=reason)
            elif act == "open_central":
                services.ensure_central_account(request, cp)
            elif act == "open_branch":
                services.open_account_from_branch(request, location=get_object_or_404(_branches(), pk=P.get("location")),
                                                  scope="branch", counterparty=cp)
            elif act in ("opening", "acc_toggle"):
                acc = get_object_or_404(PartyAccount, pk=P.get("account"), counterparty=cp)
                if act == "acc_toggle":
                    if acc.is_active and services.open_balance_problem(acc):
                        return redirect("owner:party_account_toggle", acc.pk)     # T-075: write-off page
                    services.set_account_active(request, acc=acc, active=not acc.is_active, reason=reason)
                else:
                    raw = (P.get("amount") or "").strip()
                    _save_opening(request, acc, P.get("direction") or "settled", parse_amount(raw) if raw else 0,
                                  _j.parse(P.get("start_date")) if P.get("start_date") else timezone.localdate(), reason)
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
    if cp.is_active and any(services.open_balance_problem(a) for a in PartyAccount.objects.filter(counterparty=cp)):
        return _writeoff_page(request, cp=cp, back=reverse("owner:party_detail", args=[cp.pk]))   # T-075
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
def party_soft(request, pk):
    return soft_page(request, _owner_acc(pk), Urls().ledger(_owner_acc(pk)))


@owner_required
def soft_list(request):
    """T-107b part 5e: every soft settlement made by others (partners too); «دیدم» clears the home line."""
    if request.method == "POST":
        raw = request.POST.get("upto", "")
        if raw.isascii() and raw.isdigit():
            soft.mark_seen(request, raw)
        return redirect("owner:soft_list")
    new = set(soft.unseen().values_list("pk", flat=True))
    rows = list(soft.by_others()[:100])
    for r in rows:
        r.is_new = r.pk in new
        r.url = Urls().ledger(r.account)
    return render(request, "parties/soft_list.html", {"rows": rows, "unseen": len(new), "upto": rows[0].pk if rows else 0})


@owner_required
def soft_limit(request):
    """T-107b part 5d (owner only): the managers' one limit, in toman; 0 = managers may not."""
    from apps.core.money import parse_amount
    raw, error = str(soft.manager_limit() // 10), ""
    if request.method == "POST":
        raw = request.POST.get("limit", "")
        try:
            toman = parse_amount(raw)
            parse_amount(toman * 10)
            changed = soft.set_manager_limit(request, toman * 10)
        except (ValueError, BusinessError) as e:
            error = str(e)
        else:
            messages.success(request, "سقف ذخیره شد و از همین حالا اعمال می‌شود." if changed else "سقف همان قبلی است.")
            return redirect("owner:soft_limit")
    return render(request, "parties/soft_limit.html", {"raw": raw, "error": error, "limit": soft.manager_limit()})


@owner_required
def owner_balances(request):
    """T-006: the balance of EVERY account (central + every branch) on one page, with a filter: all / central / one
    branch. Read-only; balances come from services.account (no new formula). Correction = a new opening version."""
    branches = list(_branches())
    code = request.GET.get("branch", "")
    # T-075 (owner): deactivated accounts / counterparties are only in the owner's «غیرفعال» list
    qs = PartyAccount.objects.filter(is_active=True, counterparty__is_active=True).select_related("counterparty", "location")
    if code == "central":
        qs = qs.filter(location__isnull=True)
    elif any(b.code == code for b in branches):
        qs = qs.filter(location__code=code)
    else:
        code = ""
    return render(request, "parties/balances.html", {
        "accounts": list(services.accounts(qs).values()), "branches": branches, "branch": code})


# ------------------------------------------------------------------ branch pages (own branch only)

def _branch_acc(request, pk):
    """An account WITH THIS BRANCH only; a central account or another branch's account -> 404."""
    return get_object_or_404(PartyAccount.objects.select_related("counterparty", "location"),
                             pk=pk, location=request.location)


@branch_access()
def suppliers(request):
    loc = request.location
    accounts = list(services.accounts(services.branch_accounts(loc)).values())
    # T-047 (owner): names only; «ثبت فاکتور» / «پرداخت» are at the top of each account's page (replaces the T-008
    # inline form in the list). The inactive accounts in one collapsed group.
    inactive = [a for a in accounts if not (a.acc.is_active and a.acc.counterparty.is_active)]
    active = sorted([a for a in accounts if a not in inactive], key=lambda a: a.acc.counterparty.name)
    if not request.user.is_owner:            # T-075 (owner): deactivated ones are listed for the owner only
        inactive = []
    return render(request, "parties/branch_list.html", {"accounts": accounts, "active": active, "inactive": inactive,
                                                        "urls": Urls(loc)})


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
def supplier_soft(request, pk):
    acc = _branch_acc(request, pk)
    return soft_page(request, acc, Urls(request.location).ledger(acc))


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
