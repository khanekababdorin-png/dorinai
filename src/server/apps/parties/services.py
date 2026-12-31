"""
The ONE calculation of supplier / counterparty accounts and barats, and every write operation on them.

ACCOUNTS (PartyAccount): central (location NULL, owner only) or with one branch (that branch's manager + owner).

    مانده = افتتاحیه (علامت‌دار) + Σ فاکتورها − Σ پرداخت‌ها      = بدهی دُرین به تأمین‌کننده
    > 0 «دُرین به تأمین‌کننده بدهکار است»   < 0 «تأمین‌کننده به دُرین بدهکار است»   0 «تسویه»

  Payments of an account:
    - CURRENT «اشخاص» rows (CashClosingPersonLine, superseded_at NULL) of every «پوز X» linked to it (read, never copied);
    - its non-void PAYMENT entries;
    - (central accounts) non-void barats paid from an EXPENSE (a barat paid from a «پوز X» row is already that row).
  Invoices: non-void INVOICE entries. Records dated before the current opening's start date are inside the opening.
  No opening -> balance None («افتتاحیه ثبت نشده»), never zero.

BARAT: see apps/parties/models.py. Effect 1 (supplier) is the «پوز X» row / the expense barat row above; effect 2
(branch -> central) is the CentralPayment created with it, counted by apps/central like any payment, so the same
money can never be used twice (sources capped inside a locked transaction, closing/expense guards in apps/central).

ACCESS (checked here AND in the views):
    owner           every account, every barat
    branch manager  only accounts WITH ITS OWN BRANCH (view; invoices / payments within the edit window) and the
                    barats of its own branch (create / void within the edit window); NEVER central accounts.
                    Opening, activating / deactivating accounts and opening balances: OWNER ONLY (T-005)
    others          nothing
"""
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from django.db import IntegrityError, transaction
from django.db.models import Max, Q, Sum
from django.utils import timezone

from apps.branch.models import CashClosing, CashClosingPersonLine, PersonAccount
from apps.branch.services import BusinessError, soft, check_edit_day, check_future_day, edit_window_message
from apps.central import services as central_services
from apps.central.models import CentralPayment
from apps.core import audit, jalali
from apps.core.db import lock_location
from apps.core.deleted import hide_deleted
from apps.core.models import Location
from apps.core.money import format_amount
from apps.core.names import OWNER, named
from .models import Barat, Counterparty, CounterpartyEntry, CounterpartyOpening, PartyAccount


# ------------------------------------------------------------------ access

def can_view_account(user, acc) -> bool:
    if user.is_owner:
        return True
    return bool(not acc.is_central and acc.location is not None and user.manages_branch(acc.location))   # T-059


def _check_account_write(user, acc, *days):
    """Owner: always. Branch manager: only an account with its own branch, dated records within the edit window."""
    if user.is_owner:
        return
    if not can_view_account(user, acc):
        raise BusinessError("دسترسی به این حساب مجاز نیست.")
    for d in days:
        if d is not None:
            check_edit_day(user, acc.location, d)


def _require_owner(user):
    if not user.is_owner:
        raise BusinessError(named("این کار فقط از داشبورد مالک مجاز است."))


# ------------------------------------------------------------------ reading

def central_account(cp):
    return PartyAccount.objects.filter(counterparty=cp, location__isnull=True).first()


def branch_accounts(location, include_inactive=True):
    qs = PartyAccount.objects.filter(location=location).select_related("counterparty", "location")
    return qs if include_inactive else qs.filter(is_active=True, counterparty__is_active=True)


def current_opening(acc):
    return acc.openings.filter(superseded_at__isnull=True).first()


def _counted_lines():
    """T-014a: a row pays the account stored on the row (branch or central), not the POS's default account."""
    from apps.branch.services import counted_q            # T-024: rows of deleted / covered reports never count
    return CashClosingPersonLine.objects.filter(counted_q(), superseded_at__isnull=True)


def _payment_lines(acc):
    return _counted_lines().filter(account=acc).select_related("closing__location", "person", "created_by")


def _entries(acc):
    return CounterpartyEntry.objects.filter(account=acc, is_void=False).select_related("location", "created_by")


def _live_expense_barats():
    """Barats paid from an expense: their own row is the payment to the supplier (central accounts only)."""
    return Barat.objects.filter(is_void=False, source_kind=Barat.SourceKind.EXPENSE)


def _expense_barats(acc):
    return _live_expense_barats().filter(account=acc).select_related("location", "created_by", "expense")


def balance_label(value, acc=None):
    """With `acc` (T-075, owner): the real names, e.g. «فاطمی به آرش بدهکار است». Wording only, same sign."""
    if value is None:
        return "افتتاحیه ثبت نشده"
    if acc is not None and value:
        return acc.direction_label("we_owe" if value > 0 else "party_owes")
    if value > 0:
        return "دُرین به تأمین‌کننده بدهکار است"
    if value < 0:
        return "تأمین‌کننده به دُرین بدهکار است"
    return "تسویه"


@dataclass
class Account:
    acc: PartyAccount
    opening: CounterpartyOpening | None
    payments: int            # Σ payments counted in the balance (from the opening's start date)
    invoices: int            # Σ invoices counted in the balance
    payments_all: int        # Σ every payment, also those before the opening's start date
    writeoffs: int = 0       # T-075: Σ signed owner write-offs counted in the balance (+ raises what DORIN owes)
    returns: int = 0         # T-088: Σ «مرجوعی بار» counted in the balance (lowers the debt; NOT a payment)

    @property
    def counterparty(self):
        return self.acc.counterparty

    @property
    def balance(self):
        """None when no opening is recorded (never shown as zero)."""
        if self.opening is None:
            return None
        return self.opening.signed_amount + self.invoices - self.payments + self.writeoffs - self.returns

    @property
    def balance_label(self):
        return balance_label(self.balance, self.acc)

    # T-077 (owner, D-097) — display only: «حذف اختلاف (مالک)» with its direction in words, not only a sign
    @property
    def writeoffs_abs(self):
        return abs(self.writeoffs)

    @property
    def writeoffs_label(self):
        return writeoff_direction(self.writeoffs)

    @property
    def balance_abs(self):
        return None if self.balance is None else abs(self.balance)

    @property
    def balance_toman(self):
        """T-075 (owner): display only — (whole toman, leftover rial digit) of the absolute balance; rial stays stored."""
        b = self.balance_abs
        return None if b is None else (b // 10, b % 10)

    @property
    def balance_short(self):
        """T-075 list chip: «بدهکار» / «طلبکار» / «تسویه» seen from DORIN's side (مرکزی / the branch)."""
        b = self.balance
        return "" if b is None else "بدهکار" if b > 0 else "طلبکار" if b < 0 else "تسویه"


def _from_start(date_field, starts):
    """Q of the records inside the current opening's period: `starts` = {opening start date or None: [account ids]}
    (None = no opening: every record). One OR per DISTINCT start date."""
    q = Q(pk__in=[])
    for start, ids in starts.items():
        part = Q(account_id__in=ids)
        q |= part & Q(**{f"{date_field}__gte": start}) if start is not None else part
    return q


def accounts(accs, as_of: date | None = None) -> dict:
    """THE ONE calculation of supplier accounts: {account id: Account} for a list of accounts on one date, read together
    (T-109: 4 queries whatever the number of accounts). Totals straight from the database; `account` below is this for
    one account, so a list and a single page can never differ. Nothing is stored or kept between requests."""
    accs = list(accs)
    if not accs:
        return {}
    ids = [a.pk for a in accs]
    openings = {}
    for op in CounterpartyOpening.objects.filter(account_id__in=ids, superseded_at__isnull=True):   # = current_opening
        openings.setdefault(op.account_id, op)
    starts = {}
    for pk in ids:
        starts.setdefault(openings[pk].start_date if pk in openings else None, []).append(pk)

    def sums(qs, date_field, *by):
        """{(account id, *by): (Σ from the opening's start on, Σ of every record)} up to `as_of`."""
        if as_of:
            qs = qs.filter(**{f"{date_field}__lte": as_of})
        rows = (qs.filter(account_id__in=ids).order_by().values("account_id", *by)
                .annotate(counted=Sum("amount", filter=_from_start(date_field, starts)), every=Sum("amount")))
        return {tuple(r[k] for k in ("account_id", *by)): (r["counted"] or 0, r["every"] or 0) for r in rows}

    lines = sums(_counted_lines(), "closing__business_date")
    entries = sums(CounterpartyEntry.objects.filter(is_void=False), "entry_date", "kind")
    barats = sums(_live_expense_barats(), "barat_date")
    K, none = CounterpartyEntry.Kind, (0, 0)
    out = {}
    for a in accs:
        def kind(k):
            return entries.get((a.pk, k), none)
        paid = [lines.get((a.pk,), none), kind(K.PAYMENT), barats.get((a.pk,), none)]
        op = openings.get(a.pk)
        if op is not None:
            op.account = a
        out[a.pk] = Account(a, op, payments=sum(p[0] for p in paid), invoices=kind(K.INVOICE)[0],
                            payments_all=sum(p[1] for p in paid),
                            writeoffs=kind(K.WRITEOFF_UP)[0] - kind(K.WRITEOFF_DOWN)[0],      # T-075
                            returns=kind(K.SUPPLIER_RETURN)[0])                                # T-088 «مرجوعی بار»
    return out


def account(acc, as_of: date | None = None) -> Account:
    """One account: `accounts` for a single account (a page with several accounts calls `accounts` ONCE)."""
    return accounts([acc], as_of)[acc.pk]


@dataclass
class Overview:
    """One identity for the owner: its central account and its branch accounts, never merged."""
    counterparty: Counterparty
    central: Account | None
    branches: list

    @property
    def branch_total(self):
        """Σ of the branch balances (owner's combined view). None if any branch account has no opening."""
        if not self.branches or any(a.balance is None for a in self.branches):
            return None
        return sum(a.balance for a in self.branches)


def overviews(cps) -> dict:
    """T-109: {counterparty id: Overview} for a list page, every account read together."""
    accs = {}
    for a in PartyAccount.objects.filter(counterparty__in=[cp.pk for cp in cps]).select_related("location", "counterparty"):
        accs.setdefault(a.counterparty_id, []).append(a)
    figures = accounts([a for rows in accs.values() for a in rows])
    out = {}
    for cp in cps:
        rows = accs.get(cp.pk, [])
        out[cp.pk] = Overview(cp, next((figures[a.pk] for a in rows if a.is_central), None),
                              [figures[a.pk] for a in rows if not a.is_central])
    return out


def overview(cp) -> Overview:
    return overviews([cp])[cp.pk]


def writeoff_direction(signed) -> str:
    """T-077 (owner, D-097): the direction of a write-off in words (− lowers what DORIN owes, + lowers what it is owed)."""
    return "کم‌شدن بدهی ما" if signed < 0 else "کم‌شدن طلب ما"


@dataclass
class Row:
    day: date
    recorded_at: datetime
    location: object         # Location or None
    kind: str                # "pos" | "barat" | CounterpartyEntry.Kind
    kind_label: str
    description: str
    amount: int              # always positive
    signed: int              # effect on the balance (+ increases what DORIN owes)
    by: str
    before_opening: bool = False
    running: int | None = None
    obj: object = None
    barats: list = field(default_factory=list)     # barat documents linked to this «پوز X» row
    is_void: bool = False                          # listed for traceability, never counted
    is_soft: bool = False                          # T-107b: «تسویه نرم» (a write-off of our debt, never a payment)

    @property
    def is_writeoff(self):
        return self.kind in CounterpartyEntry.WRITEOFFS

    @property
    def writeoff_label(self):
        """T-077 (D-097): the write-off's direction in words (the one rule: writeoff_direction)."""
        return writeoff_direction(self.signed)

    @property
    def is_return(self):
        """T-088: «مرجوعی بار» — lowers the debt but is never a payment (own line, own total)."""
        return self.kind == CounterpartyEntry.Kind.SUPPLIER_RETURN

    @property
    def is_payment(self):
        return self.signed < 0 and not self.is_writeoff and not self.is_return

    @property
    def is_invoice(self):
        return self.signed > 0 and not self.is_writeoff


@dataclass
class Ledger:
    account: Account
    rows: list = field(default_factory=list)
    balance_before: int | None = None
    show_running: bool = True
    location: object = None
    date_from: date | None = None
    date_to: date | None = None

    @property
    def payments(self):
        return sum(r.amount for r in self.rows if r.is_payment and not r.is_void)

    @property
    def invoices(self):
        return sum(r.amount for r in self.rows if r.is_invoice and not r.is_void)

    @property
    def writeoffs(self):
        """T-077 (D-097): Σ signed write-offs of the listed rows — shown on their own line, never in the payment /
        invoice columns or totals (display only; the balance already counts them once)."""
        return sum(r.signed for r in self.rows if r.is_writeoff and not r.is_void)

    @property
    def returns(self):
        """T-088: Σ «مرجوعی بار» of the listed rows (display only; the balance already counts them once)."""
        return sum(r.amount for r in self.rows if r.is_return and not r.is_void)

    @property
    def writeoffs_abs(self):
        return abs(self.writeoffs)

    @property
    def writeoffs_label(self):
        return writeoff_direction(self.writeoffs)

    @property
    def balance_end(self):
        if not self.show_running:
            return None
        counted = [r for r in self.rows if r.running is not None]
        return counted[-1].running if counted else self.balance_before

    def by_branch(self):
        totals = {}
        for r in self.rows:
            if r.is_payment and not r.is_void and r.location is not None:
                totals[r.location] = totals.get(r.location, 0) + r.amount
        return sorted(totals.items(), key=lambda kv: kv[0].pk)


def return_details(e) -> str:
    """T-088: the information-only parts of a «مرجوعی بار» (weight, the delivery it belongs to); "" otherwise."""
    if e.kind != CounterpartyEntry.Kind.SUPPLIER_RETURN:
        return ""
    parts = []
    if e.stock_item_id:                          # T-093b: the same goods also left central's stock
        parts.append(e.stock_item.name)
    if e.weight_kg is not None:
        parts.append(f"{e.weight_kg.normalize():f} کیلوگرم")
    elif e.stock_item_id and e.stock_qty is not None:                  # T-107b: a counted item
        parts.append(f"{e.stock_qty.normalize():f} {e.stock_item.unit_word}")
    if e.return_of_id:
        parts.append(f"مربوط به بار {jalali.format_date(e.return_of.entry_date)} ({format_amount(e.return_of.amount)} ریال"
                     + ("، آن فاکتور باطل‌شده" if e.return_of.is_void else "") + ")")
    return " — ".join(parts)


def _all_rows(acc, op):
    shifts = dict(CashClosing.Shift.choices)
    barat_by_line = {}
    for b in Barat.objects.filter(account=acc, is_void=False, source_kind=Barat.SourceKind.PERSON_POS):
        barat_by_line.setdefault((b.closing_id, b.person_id), []).append(b)
    rows = []
    for l in _payment_lines(acc):
        c = l.closing
        desc = f"گزارش صندوق {shifts[c.shift]} — {l.person.pos_label}" + (f" — {c.note}" if c.note else "")
        rows.append(Row(day=c.business_date, recorded_at=l.created_at, location=c.location, kind="pos",
                        kind_label="پرداخت از پوز X", description=desc, amount=l.amount, signed=-l.amount,
                        by=l.created_by.label, obj=c, barats=barat_by_line.get((c.pk, l.person_id), [])))
    # T-090: list only — a hidden (owner-deleted) row is always voided and never counted in `running` / account()
    for e in hide_deleted(CounterpartyEntry.objects.filter(account=acc)).select_related("location", "created_by", "payment_source",
                                                                          "return_of", "stock_item"):
        desc = " — ".join(x for x in (e.description, e.external_ref and f"سند {e.external_ref}",
                                     e.payment_source and f"از منبع {e.payment_source.name}",
                                     return_details(e)) if x)
        rows.append(Row(day=e.entry_date, recorded_at=e.created_at, location=e.location, kind=e.kind,
                        kind_label=e.kind_name + (" (باطل)" if e.is_void else ""),
                        description=desc + (f" — دلیل ابطال: {e.void_reason}" if e.is_void else ""),
                        amount=e.amount, signed=e.signed_amount, by=e.created_by.label, obj=e, is_void=e.is_void, is_soft=e.soft))
    for b in _expense_barats(acc):
        rows.append(Row(day=b.barat_date, recorded_at=b.created_at, location=b.location, kind="barat",
                        kind_label=f"پرداخت شعبه {b.location.name} (تسویه مرکزی)",
                        description=" — ".join(x for x in (f"هزینه: {b.expense.description}", b.description) if x),
                        amount=b.amount, signed=-b.amount, by=b.created_by.label, obj=b, barats=[b]))
    rows.sort(key=lambda r: (r.day, r.recorded_at))
    running = op.signed_amount if op else None
    for r in rows:
        if r.is_void:
            continue
        if op and r.day < op.start_date:
            r.before_opening = True
        elif running is not None:
            running += r.signed
            r.running = running
    return rows


def ledger(acc, *, location=None, date_from: date | None = None, date_to: date | None = None) -> Ledger:
    """History (گردش حساب) of ONE account, oldest first. The running balance always covers the whole account; with a
    branch filter (central accounts) it is hidden because it would mix in other branches' rows."""
    acc_t = account(acc)
    rows = _all_rows(acc, acc_t.opening)
    out = Ledger(account=acc_t, show_running=acc_t.opening is not None and location is None,
                 location=location, date_from=date_from, date_to=date_to)
    if out.show_running:
        before = [r for r in rows if date_from and r.day < date_from and r.running is not None]
        out.balance_before = before[-1].running if before else acc_t.opening.signed_amount
    out.rows = [r for r in rows
                if (location is None or (r.location is not None and r.location.pk == location.pk))
                and (date_from is None or r.day >= date_from) and (date_to is None or r.day <= date_to)]
    return out


def account_has_history(acc) -> bool:
    return (CashClosingPersonLine.objects.filter(account=acc).exists()
            or CentralPayment.objects.filter(person__account=acc).exists()
            or CounterpartyEntry.objects.filter(account=acc).exists()
            or CounterpartyOpening.objects.filter(account=acc).exists()
            or Barat.objects.filter(account=acc).exists())


def has_history(cp) -> bool:
    return any(account_has_history(a) for a in PartyAccount.objects.filter(counterparty=cp)) or \
        CashClosingPersonLine.objects.filter(person__counterparty=cp).exists()


def pos_account_choices(location):
    """Accounts a «پوز X» of this branch may pay into: active central accounts and this branch's active accounts."""
    return (PartyAccount.objects.filter(Q(location__isnull=True) | Q(location=location), is_active=True,
                                        counterparty__is_active=True)
            .select_related("counterparty", "location").order_by("location_id", "counterparty__name"))


# ------------------------------------------------------------------ owner: identities and central accounts

def _clean_name(name):
    name = " ".join((name or "").split())
    if not name:
        raise BusinessError("نام تأمین‌کننده / طرف‌حساب را بنویسید.")
    return name[:100]


def _new_counterparty(request, name, note=""):
    sort = (Counterparty.objects.aggregate(m=Max("sort_order"))["m"] or 0) + 1
    cp = Counterparty.objects.create(name=name, note=note.strip()[:300], sort_order=sort, created_by=request.user)
    audit.log(request, "counterparty.create", obj=cp, after=cp.snapshot(), summary=f"طرف‌حساب جدید «{cp.name}»")
    return cp


def _new_account(request, cp, location):
    acc = PartyAccount.objects.create(counterparty=cp, location=location, created_by=request.user)
    audit.log(request, "party_account.create", obj=acc, location=location, after=acc.snapshot(),
              summary=f"افتتاح {acc.scope_label} برای «{cp.name}»")
    if cp.is_active:
        sync_supplier_pos(request, cp)          # T-014/T-014a: the supplier's POS appears where it has an account
    return acc


@transaction.atomic
def create_counterparty(request, *, name, note="", scope, location=None):
    """Owner: a new identity with ONE account by the required choice (T-006a, owner 1405/09/23, D-025), the same
    choice as the branch form: scope "central" = «طرف حساب مرکزی» (location NULL); scope "branch" = «طرف حساب خود
    شعبه» (an account with `location`). Existing records are not touched."""
    _require_owner(request.user)
    if scope not in ("central", "branch"):
        raise BusinessError("نوع طرف حساب را انتخاب کنید: مرکزی یا خود شعبه.")
    if scope == "branch" and (location is None or location.kind != Location.Kind.BRANCH):
        raise BusinessError("برای «طرف حساب خود شعبه» شعبه را انتخاب کنید.")
    name = _clean_name(name)
    if Counterparty.objects.filter(name=name).exists():
        raise BusinessError("طرف‌حسابی با این نام وجود دارد.")
    cp = _new_counterparty(request, name, note)
    _new_account(request, cp, location if scope == "branch" else None)
    return cp


@transaction.atomic
def ensure_central_account(request, cp):
    _require_owner(request.user)
    return central_account(cp) or _new_account(request, cp, None)


@transaction.atomic
def update_counterparty(request, *, cp, name, note, reason):
    """Rename / change the note. Linked «پوز X» rows of every branch take the new name; history is untouched."""
    _require_owner(request.user)
    if not reason.strip():
        raise BusinessError("دلیل تغییر را بنویسید.")
    name = _clean_name(name)
    if Counterparty.objects.filter(name=name).exclude(pk=cp.pk).exists():
        raise BusinessError("طرف‌حساب دیگری با این نام وجود دارد.")
    linked = list(PersonAccount.objects.filter(counterparty=cp).select_related("location"))
    for p in linked:
        if PersonAccount.objects.filter(location=p.location_id, name=name).exclude(pk=p.pk).exists():
            raise BusinessError(f"در شعبه {p.location.name} پوز X دیگری با نام «{name}» هست.")
    before = cp.snapshot()
    cp.name, cp.note = name, note.strip()[:300]
    cp.save(update_fields=["name", "note"])
    for p in linked:
        if p.name != name:
            pb = p.snapshot()
            p.name = name
            p.save(update_fields=["name"])
            audit.log(request, "person.update", obj=p, location=p.location, before=pb, after=p.snapshot(),
                      summary=f"نام صاحب «{p.pos_label}» با طرف‌حساب هماهنگ شد.")
    audit.log(request, "counterparty.update", obj=cp, before=before, after=cp.snapshot(),
              summary=f"ویرایش طرف‌حساب «{cp.name}». دلیل: {reason}")
    return cp


def name_history(cp):
    """T-010: earlier names of an identity, read from its immutable audit records (`counterparty.update` with a
    changed name), newest first. Nothing is copied; the audit log stays the only record."""
    from apps.core.models import AuditLog
    out = []
    for a in AuditLog.objects.filter(action="counterparty.update", object_type="Counterparty",
                                     object_id=str(cp.pk)).select_related("actor"):
        old, new = (a.before or {}).get("name"), (a.after or {}).get("name")
        if old and new and old != new:
            out.append({"old": old, "new": new, "at": a.created_at, "by": a.actor.label if a.actor else a.actor_username, "summary": a.summary})
    return out


def open_balance_problem(acc, a=None):
    """T-075 (owner): why `acc` may NOT be deactivated now, or None. An account with a non-zero balance, or with
    records but no opening (balance unknown, «ناقص»), is open. Read only. `a` = its Account, when already read."""
    a = account(acc) if a is None else a
    if a.balance is None:
        return f"{acc}: {NO_OPENING_MSG}" if account_has_history(acc) else None
    if a.balance:
        return f"{acc}: {format_amount(abs(a.balance))} ریال — {a.balance_label}"
    return None


NO_OPENING_MSG = "اول مبلغ افتتاحیه را ثبت کنید (صفر هم مجاز است)"     # T-075 owner answer


DEACTIVATE_HINT = named("اول حساب را تسویه کنید. اگر فقط اختلاف جزئی مانده، مالک می‌تواند آن را با دلیل حذف کند "
                        "(«حذف اختلاف و غیرفعال‌کردن»).")


def _check_can_deactivate(accs):
    accs = list(accs)
    figures = accounts(accs)
    problems = [p for p in (open_balance_problem(a, figures[a.pk]) for a in accs) if p]
    if problems:
        raise BusinessError("مانده‌ی باز دارد و غیرفعال نمی‌شود: " + "؛ ".join(problems) + ". " + DEACTIVATE_HINT)


def writeoff_entry(request, a, reason, *, day, soft=False, client_token=None):
    """THE ONE entry that closes the whole balance of Account `a` without money (write_off and parties.soft.settle)."""
    kind = CounterpartyEntry.Kind.WRITEOFF_DOWN if a.balance > 0 else CounterpartyEntry.Kind.WRITEOFF_UP
    return CounterpartyEntry.objects.create(counterparty=a.acc.counterparty, account=a.acc, location=a.acc.location,
                                            kind=kind, entry_date=day, amount=abs(a.balance), description=reason[:300],
                                            created_by=request.user, soft=soft, client_token=client_token)


@transaction.atomic
def write_off(request, *, acc, reason, confirm):
    """T-075 (owner): OWNER ONLY, together with deactivating. (T-107b, D-127: closing only OUR small debt while the
    account stays active is parties.soft.settle — same entry, its own rule of who and how much.)
    Writes off the WHOLE remaining balance of `acc` (either direction) as ONE new entry of its own (kind writeoff_down / writeoff_up, no source, no money moves, never an expense), so the balance becomes
    0 and the account can be deactivated. Old records never change; the entry is in the history and the audit log."""
    _require_owner(request.user)
    reason = (reason or "").strip()
    if not reason:
        raise BusinessError("دلیل حذف اختلاف را بنویسید.")
    if not confirm:
        raise BusinessError("برای حذف اختلاف، تأیید را علامت بزنید.")
    a = account(acc)
    if a.balance is None:
        raise BusinessError(f"{acc}: {NO_OPENING_MSG}.")
    if not a.balance:
        return None
    day = max(timezone.localdate(), a.opening.start_date)
    label_before = a.balance_label
    e = writeoff_entry(request, a, reason, day=day)
    audit.log(request, "counterparty_entry.writeoff", obj=e, location=acc.location, after=e.snapshot(),
              summary=f"حذف اختلاف جزئی {acc}: {format_amount(e.amount)} ریال ({label_before}) توسط مالک. دلیل: {reason}")
    return e


@transaction.atomic
def write_off_and_deactivate(request, *, cp=None, acc=None, reason, confirm):
    """T-075: the owner's «حذف اختلاف و غیرفعال‌کردن» — write off every open account (of the counterparty, or the one
    account), then deactivate. One transaction: if any account cannot be written off nothing is saved."""
    _require_owner(request.user)
    accs = [acc] if acc is not None else list(PartyAccount.objects.filter(counterparty=cp).select_related("location", "counterparty"))
    done = [e for e in (write_off(request, acc=a, reason=reason, confirm=confirm) for a in accs) if e]
    if acc is not None:
        set_account_active(request, acc=acc, active=False, reason=reason)
    else:
        set_active(request, cp=cp, active=False, reason=reason)
    return done


@transaction.atomic
def set_active(request, *, cp, active, reason):
    _require_owner(request.user)
    if not reason.strip():
        raise BusinessError("دلیل را بنویسید.")
    if not active:                      # T-075 (owner): never with an open balance (owner included)
        _check_can_deactivate(PartyAccount.objects.filter(counterparty=cp).select_related("location", "counterparty"))
    before = cp.snapshot()
    cp.is_active = active
    cp.save(update_fields=["is_active"])
    audit.log(request, "counterparty.activate" if active else "counterparty.deactivate", obj=cp, before=before,
              after=cp.snapshot(), summary=f"طرف‌حساب «{cp.name}» {'فعال' if active else 'غیرفعال'} شد. دلیل: {reason}")
    if active:
        sync_supplier_pos(request, cp)          # T-014/T-014a


@transaction.atomic
def delete_counterparty(request, *, cp, reason):
    """Only an identity with NO history in any account and no linked «پوز X»; otherwise deactivate it."""
    _require_owner(request.user)
    if not reason.strip():
        raise BusinessError("دلیل را بنویسید.")
    if has_history(cp):
        raise BusinessError("این طرف‌حساب سابقه‌ی مالی یا افتتاحیه دارد و حذف نمی‌شود؛ آن را غیرفعال کنید.")
    from apps.central.models import CentralPayment as _CP
    persons = PersonAccount.objects.filter(counterparty=cp)
    if _CP.objects.filter(person__in=persons).exists() or Barat.objects.filter(person__in=persons).exists():
        raise BusinessError("این طرف‌حساب به پوز X شعبه‌ای با سابقه وصل است و حذف نمی‌شود؛ آن را غیرفعال کنید.")
    before, pk = cp.snapshot(), cp.pk
    for p in persons:          # T-014: «پوز X» rows never used (e.g. added automatically for a central supplier)
        audit.log(request, "person.delete", obj=p, location=p.location, before=p.snapshot(),
                  summary=f"حذف «{p.pos_label}» بدون سابقه همراه با طرف‌حساب «{cp.name}»")
    persons.delete()
    PartyAccount.objects.filter(counterparty=cp).delete()          # empty accounts only (checked above)
    cp.delete()
    cp.pk = pk
    audit.log(request, "counterparty.delete", obj=cp, before=before, summary=f"حذف طرف‌حساب «{before['name']}». دلیل: {reason}")


# ------------------------------------------------------------------ T-029: owner deletes a counterparty with its records

def deletion_preview(cp):
    """T-029 (owner decision D-044, replaces «delete only at balance 0»): everything that leaves accounting when the
    owner deletes `cp`, so it can be re-entered elsewhere first. Read only. Returns a dict of lists."""
    from apps.central.models import CentralPayment as _CP
    accounts = list(PartyAccount.objects.filter(counterparty=cp).select_related("location"))
    entries = list(CounterpartyEntry.objects.filter(counterparty=cp)
                   .select_related("account__location", "payment_source").order_by("entry_date", "id"))
    barats = list(Barat.objects.filter(account__counterparty=cp)
                  .select_related("location", "central_payment", "expense__payment_source", "closing", "person")
                  .order_by("barat_date", "id"))
    for b in barats:
        if b.closing_id:
            b.where = f"گزارش صندوق {jalali.format_date(b.closing.business_date)} ({b.closing.get_shift_display()})"
        elif b.expense_id:
            b.where = f"{b.expense.payment_source.card_label} — هزینه {jalali.format_date(b.expense.expense_date)}"
        else:
            b.where = "—"
        b.deletes_expense = bool(b.origin == Barat.Origin.SUPPLIER and b.expense_id)
    persons = list(PersonAccount.objects.filter(counterparty=cp).select_related("location"))
    for p in persons:
        p.rows = CashClosingPersonLine.objects.filter(person=p, superseded_at__isnull=True).count()
    return {"accounts": accounts, "openings": list(CounterpartyOpening.objects.filter(counterparty=cp)
                                                   .select_related("account__location").order_by("start_date", "id")),
            "invoices": [e for e in entries if e.kind == CounterpartyEntry.Kind.INVOICE],
            "payments": [e for e in entries if e.kind == CounterpartyEntry.Kind.PAYMENT],
            "writeoffs": [e for e in entries if e.is_writeoff],                   # T-075
            "returns": [e for e in entries if e.is_return],                       # T-088 «مرجوعی بار»
            "barats": barats, "persons": persons,
            "payment_count": sum(1 for e in entries if e.kind == CounterpartyEntry.Kind.PAYMENT) + len(barats),
            "central_payments": _CP.objects.filter(barat__in=barats).count()}


@transaction.atomic
def hard_delete_counterparty(request, *, cp, reason, confirm_name):
    """T-029 (owner decision D-044): the OWNER may always delete a counterparty. The counterparty and its records are
    removed from accounting for good (a real delete — the only one in the project, by owner decision):
      its accounts, openings, invoices and payments (incl. voided ones), its barats with their central payments, and
      the card expense of a «پرداخت به تأمین‌کننده‌ی مرکزی» (that expense and its barat are one document).
    Kept: the cash-report «پوز X» rows (real till money) — their link to this supplier is removed and the «پوز X» is
    deactivated; files stay, unlinked. Balances are read, so every page shows the new figures at once.
    ONE audit entry holds the full snapshot of everything removed (before)."""
    from apps.branch.models import Expense, ExpenseReview
    from apps.central.models import CentralPayment as _CP
    from apps.files.models import Attachment
    from django.contrib.contenttypes.models import ContentType
    _require_owner(request.user)
    reason = (reason or "").strip()
    if not reason:
        raise BusinessError("دلیل حذف را بنویسید.")
    if (confirm_name or "").strip() != cp.name.strip():
        raise BusinessError("برای تأیید، نام طرف‌حساب را دقیقاً همان‌طور که نوشته شده وارد کنید.")
    pv = deletion_preview(cp)
    from apps.warehouse.models import Purchase, PurchaseDraft, PurchaseLine
    goods = Purchase.objects.filter(entry__counterparty=cp)
    if goods.filter(entry__is_void=False).exists() or PurchaseDraft.objects.filter(account__counterparty=cp).exists():
        # T-093a (owner): goods and debt always together — a live goods purchase is never removed from here
        raise BusinessError("این طرف‌حساب خرید کالا دارد؛ حذف کامل از اینجا ممکن نیست. اول هر خرید را در «خرید مرکزی» "
                            "← «ثبت خرید» باطل کنید (کالا و بدهی با هم).")
    from apps.warehouse.models import BranchInvoice
    from django.db.models import Q
    if BranchInvoice.objects.filter(Q(account__counterparty=cp) | Q(entry__counterparty=cp)).exists():      # T-110 (D-130)
        raise BusinessError("این طرف‌حساب در یک شعبه فاکتور خرید کالا دارد (زنده یا باطل)؛ حذف کامل ممکن نیست، غیرفعالش کنید.")
    from apps.core.models import DeletedRecord
    if DeletedRecord.objects.filter(model="parties.counterpartyentry", restored_at__isnull=True,
                                    object_id__in=list(goods.values_list("entry_id", flat=True))).exists():
        raise BusinessError("یکی از خریدهای کالای این طرف‌حساب در «حذف‌شده‌ها» است (قابل برگشت)؛ حذف کامل ممکن نیست.")
    returns = CounterpartyEntry.objects.filter(counterparty=cp, kind=CounterpartyEntry.Kind.SUPPLIER_RETURN)
    if DeletedRecord.objects.filter(model="parties.counterpartyentry", restored_at__isnull=True,
                                    object_id__in=list(returns.values_list("pk", flat=True))).exists():      # T-093b
        raise BusinessError("یکی از «مرجوعی بار»های این طرف‌حساب در «حذف‌شده‌ها» است (قابل برگشت)؛ حذف کامل ممکن نیست.")
    locs = {a.location_id for a in pv["accounts"] if a.location_id} | {b.location_id for b in pv["barats"]}
    for loc_id in sorted(locs):
        lock_location(Location.objects.get(pk=loc_id))
    barats = pv["barats"]
    expenses = [b.expense for b in barats if b.deletes_expense]
    payments = [b.central_payment for b in barats]
    before = {
        "counterparty": cp.snapshot() | {"id": cp.pk},
        "accounts": [a.snapshot() | {"id": a.pk} for a in pv["accounts"]],
        "openings": [o.snapshot() | {"id": o.pk} for o in pv["openings"]],
        "entries": [e.snapshot() | {"id": e.pk} for e in pv["invoices"] + pv["payments"] + pv["writeoffs"]
                    + list(pv["returns"])],
        "barats": [b.snapshot() | {"id": b.pk} for b in barats],
        "central_payments": [p.snapshot() | {"id": p.pk} for p in payments],
        "expenses": [e.snapshot() | {"id": e.pk, "location": e.location_id} for e in expenses],
        "pos_x_unlinked": [p.snapshot() | {"id": p.pk} for p in pv["persons"]],
        "goods_lines": [l.snapshot() | {"id": l.pk, "purchase": l.purchase_id}
                        for l in PurchaseLine.objects.filter(purchase__in=goods)],      # T-093a (voided purchases only)
    }
    acc_ids = [a.pk for a in pv["accounts"]]
    other = _CP.objects.filter(expense__in=expenses).exclude(pk__in=[p.pk for p in payments])
    if other.exists():         # finance-reviewer: never a 500 — the expense is also used by another payment
        raise BusinessError("هزینه‌ی یکی از تسویه‌های مرکزی این طرف‌حساب در پرداخت دیگری به مرکزی هم استفاده شده است؛ "
                            "اول آن پرداخت را در «حساب با مرکزی» باطل کنید.")

    def unlink_files(objs):
        for o in objs:
            Attachment.objects.filter(linked_type=ContentType.objects.get_for_model(type(o)),
                                      linked_id=str(o.pk)).update(linked_type=None, linked_id="")

    unlink_files(pv["invoices"] + pv["payments"] + pv["writeoffs"] + list(pv["returns"]) + barats + payments
                 + expenses + pv["accounts"] + pv["openings"] + [cp])
    Barat.objects.filter(pk__in=[b.pk for b in barats]).delete()
    _CP.objects.filter(pk__in=[p.pk for p in payments]).delete()
    ExpenseReview.objects.filter(expense__in=expenses).delete()
    Expense.objects.filter(pk__in=[e.pk for e in expenses]).delete()
    # T-093a: only VOIDED goods purchases can be here (checked above); their rows go with their entries (in `before`)
    PurchaseLine.objects.filter(purchase__in=goods, parent__isnull=False).delete()
    PurchaseLine.objects.filter(purchase__in=goods).delete()
    goods.delete()
    CounterpartyEntry.objects.filter(counterparty=cp).delete()
    CounterpartyOpening.objects.filter(counterparty=cp).delete()
    CashClosingPersonLine.objects.filter(account_id__in=acc_ids).update(account=None)
    PersonAccount.objects.filter(counterparty=cp).update(counterparty=None, account=None, is_active=False)
    PersonAccount.objects.filter(account_id__in=acc_ids).update(account=None, is_active=False)
    PartyAccount.objects.filter(pk__in=acc_ids).delete()
    pk, name = cp.pk, cp.name
    cp.delete()
    cp.pk = pk
    audit.log(request, "counterparty.hard_delete", obj=cp, before=before,
              summary=f"حذف کامل طرف‌حساب «{name}» با {len(before['entries'])} فاکتور/پرداخت، "
                      f"{len(barats)} تسویه مرکزی، {len(expenses)} هزینه‌ی کارت و {len(pv['openings'])} افتتاحیه. دلیل: {reason}")
    return before


# ------------------------------------------------------------------ branch accounts (owner opens/manages; manager records)

@transaction.atomic
def open_branch_account(request, *, location, counterparty=None, name=""):
    """A supplier account with ONE branch. The identity is an existing counterparty or a new name (created here).
    OWNER ONLY since T-005 (owner decision 1405/09/22): branch managers no longer open accounts."""
    _require_owner(request.user)
    if counterparty is None:
        name = _clean_name(name)
        counterparty = Counterparty.objects.filter(name=name).first() or _new_counterparty(request, name)
    if not counterparty.is_active:
        soft("این طرف‌حساب غیرفعال است.")
    if PartyAccount.objects.filter(counterparty=counterparty, location=location).exists():
        raise BusinessError(f"«{counterparty.name}» در شعبه {location.name} حساب دارد.")
    return _new_account(request, counterparty, location)


@transaction.atomic
def open_account_from_branch(request, *, location, scope, counterparty=None, name=""):
    """OWNER ONLY (T-005): the «حساب تأمین‌کننده‌ی جدید» form of a branch page with its required choice:
    scope "central" = «طرف حساب مرکزی» (the identity's central account, location NULL);
    scope "branch"  = «طرف حساب خود شعبه» (an account with this branch). Uses the existing account kinds only."""
    _require_owner(request.user)
    if scope == "branch":
        return open_branch_account(request, location=location, counterparty=counterparty, name=name)
    if scope != "central":
        raise BusinessError("نوع طرف حساب را انتخاب کنید: مرکزی یا خود شعبه.")
    if counterparty is None:
        name = _clean_name(name)
        counterparty = Counterparty.objects.filter(name=name).first() or _new_counterparty(request, name)
    if not counterparty.is_active:
        soft("این طرف‌حساب غیرفعال است.")
    if central_account(counterparty):
        raise BusinessError(f"«{counterparty.name}» حساب مرکزی دارد.")
    return _new_account(request, counterparty, None)


@transaction.atomic
def set_account_active(request, *, acc, active, reason):
    _require_owner(request.user)          # every account, central or branch: owner only (T-005)
    if not reason.strip():
        raise BusinessError("دلیل را بنویسید.")
    if not active:                      # T-075 (owner): never with an open balance (owner included)
        _check_can_deactivate([acc])
    before = acc.snapshot()
    acc.is_active = active
    acc.save(update_fields=["is_active"])
    audit.log(request, "party_account.activate" if active else "party_account.deactivate", obj=acc, location=acc.location,
              before=before, after=acc.snapshot(),
              summary=f"{acc} {'فعال' if active else 'غیرفعال'} شد. دلیل: {reason}")
    if active and acc.counterparty.is_active:
        sync_supplier_pos(request, acc.counterparty)          # T-014/T-014a


@transaction.atomic
def set_opening(request, *, acc, direction, amount, start_date, note):
    """New version of an account's opening; the previous one is kept (superseded). Records are untouched.
    OWNER ONLY for every account, central or branch (T-005, owner decision 1405/09/22)."""
    _require_owner(request.user)
    if direction not in CounterpartyOpening.Direction.values:
        raise BusinessError("وضعیت حساب نامعتبر است.")
    amount = 0 if direction == CounterpartyOpening.Direction.SETTLED else (amount or 0)
    if amount < 0:
        soft("مبلغ افتتاحیه نمی‌تواند منفی باشد.")
    if direction != CounterpartyOpening.Direction.SETTLED and amount == 0:
        raise BusinessError("مبلغ را وارد کنید یا «حساب تسویه است» را انتخاب کنید.")
    if not note.strip():
        raise BusinessError("دلیل یا توضیح را بنویسید.")
    old = current_opening(acc)
    if old:
        old.superseded_at, old.superseded_by = timezone.now(), request.user
        old.save(update_fields=["superseded_at", "superseded_by"])
    new = CounterpartyOpening.objects.create(counterparty=acc.counterparty, account=acc, direction=direction,
                                             amount=amount, start_date=start_date, note=note.strip()[:300],
                                             created_by=request.user)
    audit.log(request, "counterparty_opening.update" if old else "counterparty_opening.create", obj=new,
              location=acc.location, before=old.snapshot() if old else None, after=new.snapshot(),
              summary=f"افتتاحیه {acc}: {new.get_direction_display()} {format_amount(amount)} ریال از "
                      f"{jalali.format_date(start_date)}. {note}")
    return new


ENTRY_FIELDS = ("kind", "entry_date", "amount", "description", "external_ref", "payment_source")


def _check_payment_source(acc, source, day, amount, exclude_entry=None):
    """A manual payment (owner decision 1405/09/23) always leaves ONE main source of the account's branch. Central
    accounts have no branch source: their payments are the «پوز X» rows and barats only. D-034 (T-016a): the
    source's balance never blocks the payment; the window before saving says it (finance.prechecks.balance)."""
    if acc.is_central:
        raise BusinessError("پرداخت به تأمین‌کننده‌ی مرکزی فقط از راه پوز X (گزارش صندوق) یا «بابت حساب مرکزی» در کارت ثبت می‌شود؛ "
                            "مرکزی هنوز منبع مالی ثبت‌شده‌ای ندارد.")
    if source is None:
        raise BusinessError("منبع پرداخت را انتخاب کنید؛ پرداخت بدون منبع ثبت نمی‌شود.")
    if source.location_id != acc.location_id or not source.is_active:
        raise BusinessError("منبع پرداخت باید یکی از منابع فعال همین شعبه باشد.")


def can_write_central_purchase(user, entry=None) -> bool:
    """T-075 (owner): who may record / edit / void a PURCHASE invoice on a CENTRAL account: the owner (any), the
    central manager (or a partner on a central-office page) — only invoices the central side recorded, within THE
    one central edit window (central.services.can_edit_invoice_day). Branch managers never."""
    if user.is_owner:
        return True
    if not user.acts_central:
        return False
    if entry is None:
        return True
    return (entry.kind in CENTRAL_WRITE_KINDS and not entry.is_void and entry.created_by_id is not None
            and not entry.created_by.is_owner
            and central_services.can_edit_invoice_day(user, None, entry.entry_date))


# T-088 (owner): «مرجوعی بار» follows exactly the same record / edit / void rules as the central purchase invoice.
CENTRAL_WRITE_KINDS = (CounterpartyEntry.Kind.INVOICE, CounterpartyEntry.Kind.SUPPLIER_RETURN)


def _check_central_write(user, kind, entry, *days):
    if user.is_owner:
        return
    if kind not in CENTRAL_WRITE_KINDS or not can_write_central_purchase(user, entry):
        raise BusinessError(named("در حساب مرکزی، مدیر مرکزی فقط فاکتور خرید یا مرجوعی بار خودش را ثبت یا اصلاح می‌کند."))
    for d in days:
        if d is not None:
            check_future_day(user, d)                       # T-040: future = owner only
            if not central_services.can_edit_invoice_day(user, None, d):
                raise BusinessError(edit_window_message())


def similar_purchases(acc, day, amount, exclude_pk=None):
    """T-075 (owner): live purchase invoices of the SAME central supplier on the SAME invoice date whose amount is equal
    or within 10 % of `amount` (of the earlier invoice). Warning only — the caller asks «باز هم ثبت شود» / «انصراف»
    and never blocks. Read only."""
    if not (acc and day and amount):
        return []
    qs = _entries(acc).filter(kind=CounterpartyEntry.Kind.INVOICE, entry_date=day)
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    return [e for e in qs.order_by("created_at") if abs(e.amount - amount) * 10 <= e.amount]


def already_saved(client_token) -> bool:
    """T-075: the form was already saved once (double click / resubmit) — no warning, save_entry returns it."""
    return bool(client_token) and CounterpartyEntry.objects.filter(client_token=client_token).exists()


def similar_purchase_message(rows, day):
    if not rows:
        return ""
    amounts = "، ".join(f"{format_amount(e.amount)} ریال" for e in rows)
    when = "امروز" if day == timezone.localdate() else f"در تاریخ {jalali.format_date(day)}"
    return f"برای این تأمین‌کننده {when} قبلاً فاکتور {amounts} ثبت شده است."


def central_purchase_accounts():
    """Active central accounts of active counterparties — the only choice in the central purchase form (T-075)."""
    return (PartyAccount.objects.filter(location__isnull=True, is_active=True, counterparty__is_active=True)
            .select_related("counterparty").order_by("counterparty__name"))


def central_purchases(limit=50):
    """Recent purchase invoices and «مرجوعی بار» (T-088) on central accounts (both voided and live, newest first) for
    the central dashboard."""
    from apps.core.deleted import hide_deleted       # T-093a: an owner-deleted goods purchase leaves the list
    return (hide_deleted(CounterpartyEntry.objects.filter(account__location__isnull=True, kind__in=CENTRAL_WRITE_KINDS))
            .select_related("account__counterparty", "created_by", "return_of", "stock_item").order_by("-entry_date", "-id")[:limit])


def return_deliveries(days=60):
    """T-088: live purchase invoices of central accounts of the last `days` days — the optional «مربوط به کدام بار»
    choice of a return (a queryset, not sliced, so the form can validate the choice)."""
    return (CounterpartyEntry.objects.filter(account__location__isnull=True, kind=CounterpartyEntry.Kind.INVOICE,
                                             is_void=False, entry_date__gte=timezone.localdate() - timedelta(days=days))
            .select_related("account__counterparty").order_by("-entry_date", "-id"))


def _check_return(acc, entry_date, weight_kg, return_of, kept_link=False):
    """T-088: a «مرجوعی بار» belongs to a CENTRAL supplier account; the optional delivery must be a live purchase
    invoice of the SAME account, not after the return; the optional weight is above zero."""
    if not acc.is_central:
        raise BusinessError("مرجوعی بار فقط برای تأمین‌کننده‌ی مرکزی ثبت می‌شود.")
    if weight_kg is not None and weight_kg <= 0:
        raise BusinessError("وزن باید بیشتر از صفر باشد (یا خالی بماند).")
    if return_of is not None:
        # an unchanged link may point to a delivery voided later (information only; shown «باطل‌شده»)
        if (return_of.account_id != acc.pk or return_of.kind != CounterpartyEntry.Kind.INVOICE
                or (return_of.is_void and not kept_link)):
            raise BusinessError("بار انتخاب‌شده فاکتور خرید همین تأمین‌کننده نیست.")
        if return_of.entry_date > entry_date:
            raise BusinessError("تاریخ مرجوعی نمی‌تواند قبل از تاریخ همان بار باشد.")


def _return_amount(item, weight_kg, count, unit_price, amount):
    """T-107b part 7: checks the figures of a return and gives its total: the agreed amount as typed, else weight / count ×
    unit price. A missing price is never zero."""
    from apps.warehouse import returns
    if count is not None:
        if item is None or not returns.by_count(item):
            raise BusinessError("تعداد فقط برای کالایی است که عددی خریده می‌شود؛ وزن را بنویسید.")
        if weight_kg is not None:
            raise BusinessError("یا وزن را بنویسید یا تعداد را، نه هر دو.")
        if count <= 0 or count != int(count):
            raise BusinessError(f"«{item.name}»: تعداد باید عدد صحیح و بیشتر از صفر باشد.")
    if unit_price is not None and unit_price <= 0:
        raise BusinessError("قیمت واحد باید بیشتر از صفر باشد (یا خالی بماند).")
    if amount is not None:
        return amount
    if item is not None and returns.by_count(item) and count is None:
        raise BusinessError(f"«{item.name}»: تعداد را بنویسید.")
    out = returns.total(count if count is not None else weight_kg, unit_price)
    if out is None:
        raise BusinessError("مقدار و قیمت واحد را بنویسید، یا مبلغ توافقی را.")
    return out


GOODS_MSG = "این فاکتور از «ثبت خرید» کالا آمده است؛ کالا و بدهی با هم فقط در صفحهٔ همان خرید اصلاح یا باطل می‌شوند."


def is_goods_entry(entry) -> bool:
    """T-093a: this supplier invoice belongs to a goods purchase (warehouse.Purchase) — its amount is the sum of the
    purchase rows and changes ONLY through warehouse.purchases (goods and debt always together)."""
    from apps.warehouse.purchases import is_goods
    return is_goods(entry)


@transaction.atomic
def save_entry(request, *, acc, entry=None, kind, entry_date, amount, description="", external_ref="",
               payment_source=None, client_token=None, weight_kg=None, return_of=None, goods=False,
               stock_item=None, count=None, unit_price=None):
    """Create or correct an invoice / manual payment of ONE account. A correction keeps the before/after values in the
    audit log; the date limits apply to both the old and the new date. A payment needs a main source of the branch.
    T-075: a central PURCHASE invoice may also be recorded by the central manager (can_write_central_purchase); it
    raises central's debt to that supplier once (the one `account` calculation); edit / void correct it.
    T-088: «مرجوعی بار» (SUPPLIER_RETURN, central accounts only) — same writers and rules as the purchase invoice;
    lowers central's debt to that supplier once; no payment source, never a payment (touches no card or cash).
    T-093b (D-112): a «مرجوعی بار» may name the item (`stock_item`) + its kg: the same goods also leave central's stock
    (warehouse.stock reads the entry). Without an item: exactly as before. The debt effect never depends on it.
    T-107b (D-127): a return may carry `unit_price` (one kg / piece): without a typed `amount` the total is calculated HERE,
    weight (or `count` of a counted item) × unit price (warehouse.returns.total). A typed amount is the agreed total.
    T-093a: `goods=True` only from warehouse.purchases (the goods purchase writes its ONE entry here); every other
    caller is refused for an entry that belongs to a goods purchase."""
    if entry is not None and not goods and is_goods_entry(entry):
        raise BusinessError(GOODS_MSG)
    if not goods:                      # T-110 (D-130): the branch's own goods invoices (warehouse.bought)
        from apps.warehouse import bought
        bought.refuse_made(entry)
        if kind == CounterpartyEntry.Kind.INVOICE and acc.location_id:
            lock_location(acc.location)          # one paper typed here and in «فاکتورهای خرید» at the same moment = one debt
            bought.check_entry_number(acc, external_ref, entry)
    if goods and kind != CounterpartyEntry.Kind.INVOICE:
        raise BusinessError("خرید کالا فقط فاکتور خرید می‌سازد؛ هیچ پرداختی از فرم خرید ثبت نمی‌شود.")
    if kind not in (CounterpartyEntry.Kind.INVOICE, CounterpartyEntry.Kind.PAYMENT,
                    CounterpartyEntry.Kind.SUPPLIER_RETURN):                          # write-offs: write_off() only
        raise BusinessError("نوع رویداد نامعتبر است.")
    if entry is not None and entry.is_writeoff:
        raise BusinessError("حذف اختلاف اصلاح نمی‌شود؛ در صورت نیاز آن را باطل کنید.")
    if entry is not None and entry.kind != kind and CounterpartyEntry.Kind.SUPPLIER_RETURN in (entry.kind, kind):
        raise BusinessError("نوع این رویداد عوض نمی‌شود؛ آن را باطل کنید و دوباره ثبت کنید.")
    if kind == CounterpartyEntry.Kind.SUPPLIER_RETURN:
        amount = _return_amount(stock_item, weight_kg, count, unit_price, amount)
        from apps.warehouse.returns import by_count
        if stock_item is not None and count is None and by_count(stock_item):
            unit_price = None                # an old return of a counted item by weight: a price per piece is not «فی» of a kg
    else:
        count = unit_price = None
    if not amount or amount <= 0:
        raise BusinessError("مبلغ باید بیشتر از صفر باشد.")
    if kind == CounterpartyEntry.Kind.SUPPLIER_RETURN:
        _check_return(acc, entry_date, weight_kg, return_of,
                      kept_link=entry is not None and return_of is not None and entry.return_of_id == return_of.pk)
    else:
        weight_kg, return_of, stock_item = None, None, None
    stock_qty = None
    if stock_item is not None:
        if not stock_item.is_goods:          # T-093g: every stocked group (never an additive)
            raise BusinessError("کالای مرجوعی را از فهرست کالاهای انبار انتخاب کنید.")
        if weight_kg is None and count is None:
            raise BusinessError("برای کم شدن از موجودی، وزن کالا را هم بنویسید (یا کالا را خالی بگذارید).")
        if count is not None:            # T-107b: a counted item — the pieces as typed
            stock_qty = count
        elif entry is not None and (entry.stock_item_id, entry.weight_kg) == (stock_item.pk, weight_kg):
            stock_qty = entry.stock_qty          # unchanged goods keep the amount they were saved with
        if stock_qty is None:
            from apps.warehouse.stock import return_qty
            stock_qty = return_qty(stock_item, weight_kg, entry_date)
    if not acc.is_active or not acc.counterparty.is_active:
        soft("این حساب غیرفعال است.")
    if acc.is_central:
        _check_central_write(request.user, kind, entry, entry_date, entry.entry_date if entry else None)
    else:
        _check_account_write(request.user, acc, entry_date, entry.entry_date if entry else None)
    if entry is None and client_token:          # T-075: a double click / resubmit records only once (after access)
        existing = CounterpartyEntry.objects.filter(client_token=client_token).first()
        if existing:
            if existing.account_id != acc.pk or existing.created_by_id != request.user.pk:
                raise BusinessError("فرم نامعتبر است؛ صفحه را دوباره باز کنید.")
            return existing
    if kind == CounterpartyEntry.Kind.PAYMENT:
        if acc.is_central:
            _check_payment_source(acc, payment_source, entry_date, amount)       # always refused, with the reason
        lock_location(acc.location)      # serialises every outflow of this branch's sources
        _check_payment_source(acc, payment_source, entry_date, amount, exclude_entry=entry.pk if entry else None)
    else:
        payment_source = None
    data = {"kind": kind, "entry_date": entry_date, "amount": amount, "description": description.strip()[:300],
            "external_ref": external_ref.strip()[:60], "payment_source": payment_source,
            "weight_kg": weight_kg, "return_of": return_of, "stock_item": stock_item, "stock_qty": stock_qty,
            "unit_price": unit_price}
    if entry is None:
        entry = CounterpartyEntry(counterparty=acc.counterparty, account=acc, location=acc.location,
                                  created_by=request.user, client_token=client_token or None)
        before, action = None, "counterparty_entry.create"
    else:
        if entry.is_void:
            raise BusinessError("این رویداد باطل شده است.")
        if entry.account_id != acc.pk:
            raise BusinessError("این رویداد متعلق به حساب دیگری است.")
        before, action = entry.snapshot(), "counterparty_entry.update"
        entry.updated_by, entry.updated_at = request.user, timezone.now()
    for k, v in data.items():
        setattr(entry, k, v)
    entry.save()
    audit.log(request, action, obj=entry, location=acc.location, before=before, after=entry.snapshot(),
              summary=f"{entry.get_kind_display()} {acc}: {format_amount(amount)} ریال — {jalali.format_date(entry_date)}")
    return entry


@transaction.atomic
def void_entry(request, entry, reason, goods=False):
    """T-093a: an entry of a goods purchase is voided only through warehouse.purchases.void_purchase (goods=True)."""
    if not goods and is_goods_entry(entry):
        raise BusinessError(GOODS_MSG)
    if not goods:
        from apps.warehouse.bought import refuse_made
        refuse_made(entry)                      # T-110 (D-130)
    acc = entry.account
    if entry.soft:
        from .soft import check_void
        check_void(request.user, entry)         # T-107b (D-127): the owner; a partner / manager only their own
    elif entry.is_writeoff:
        _require_owner(request.user)            # T-075: write-offs are owner only, also their void
    if entry.soft:
        pass
    elif acc.is_central:
        _check_central_write(request.user, entry.kind, entry, entry.entry_date)
    else:
        _check_account_write(request.user, acc, entry.entry_date)
    if entry.is_void:
        raise BusinessError("این رویداد قبلاً باطل شده است.")
    if not reason.strip():
        raise BusinessError("دلیل ابطال را بنویسید.")
    before = entry.snapshot()
    entry.is_void, entry.voided_by, entry.voided_at, entry.void_reason = True, request.user, timezone.now(), reason.strip()[:300]
    entry.save()
    audit.log(request, "counterparty_entry.void", obj=entry, location=acc.location, before=before, after=entry.snapshot(),
              summary=f"ابطال {entry.kind_name} {acc}. دلیل: {reason}")


# ------------------------------------------------------------------ barats

@dataclass
class BaratSource:
    src: object                       # apps.central.services.Source
    account: PartyAccount | None      # the supplier's central account for a «پوز X» row (fixed); None for an expense

    @property
    def key(self):
        return self.src.key

    @property
    def label(self):
        return self.src.label + (f" — {self.account.counterparty.name}" if self.account else "")


def barat_sources(location, day, only_available=True) -> list[BaratSource]:
    """Real payments a barat can point to: the day's «پوز X» rows whose POS pays into a CENTRAL account, and the day's
    recorded expenses. The remaining amount is shared with ordinary central payments (one cap per source)."""
    persons = {p.pk: p for p in PersonAccount.objects.filter(location=location).select_related("counterparty")}
    out = []
    for s in central_services.sources_for_day(location, day, only_available=only_available):
        if s.kind == CentralPayment.SourceKind.PERSON_POS:
            p = persons.get(s.person_id)
            acc = p and p.counterparty_id and central_account(p.counterparty)
            if acc:
                out.append(BaratSource(s, acc))
        else:
            out.append(BaratSource(s, None))
    return out


def _check_barat_write(user, location, *days):
    if not (user.is_owner or user.manages_branch(location)):
        raise BusinessError("ثبت پرداخت به تأمین‌کننده‌ی مرکزی فقط برای شعبه‌ی خود مجاز است.")
    for d in days:
        check_edit_day(user, location, d)


def _make_barat(request, *, location, account, day, amount, src, client_token, description="",
                origin=Barat.Origin.MANUAL):
    """Creates the barat AND its central payment (the two effects). Callers have checked access, cap and lock."""
    pay = CentralPayment.objects.create(
        location=location, paid_on=day, amount=amount, note=f"تسویه مرکزی — {account.counterparty.name}"[:300],
        source_kind=src.kind, closing_id=src.closing_id, person_id=src.person_id,
        expense_id=src.expense_id, created_by=request.user)
    try:
        with transaction.atomic():
            barat = Barat.objects.create(
                location=location, account=account, barat_date=day, amount=amount, description=description[:300],
                source_kind=src.kind, closing_id=src.closing_id, person_id=src.person_id,
                expense_id=src.expense_id, central_payment=pay, client_token=client_token, origin=origin,
                created_by=request.user)
    except IntegrityError:            # the same form submitted twice at the same moment
        transaction.set_rollback(True)
        raise BusinessError("این تسویه‌ی مرکزی قبلاً ثبت شده است.")
    pay.note = f"تسویه مرکزی {barat.number} — {account.counterparty.name}"[:300]   # T-038: no «برات» in the UI
    pay.save(update_fields=["note"])
    audit.log(request, "central_payment.create", obj=pay, location=location, after=pay.snapshot(),
              summary=f"پرداخت به مرکزی {format_amount(amount)} ریال با تسویه مرکزی {barat.number}")
    audit.log(request, "barat.create", obj=barat, location=location, after=barat.snapshot(),
              summary=f"تسویه مرکزی {barat.number}: شعبه {location.name} ← {account.counterparty.name} (مرکزی) "
                      f"{format_amount(amount)} ریال از «{src.label}» ({barat.get_origin_display()})")
    return barat


@transaction.atomic
def create_barat(request, *, location, day, source_key, amount, client_token, account=None, description=""):
    """Records ONE barat. Returns (barat, created). A resubmitted form (same client_token) returns the existing
    document instead of a second one."""
    if not client_token or len(client_token) > 64:
        raise BusinessError("فرم نامعتبر است؛ صفحه را دوباره باز کنید.")
    existing = Barat.objects.filter(client_token=client_token).first()
    if existing:
        if existing.location_id != location.pk:
            raise BusinessError("فرم نامعتبر است؛ صفحه را دوباره باز کنید.")
        return existing, False
    _check_barat_write(request.user, location, day)
    if not amount or amount <= 0:
        raise BusinessError("مبلغ باید بیشتر از صفر باشد.")
    lock_location(location)            # serialises every use of this branch's payment sources
    sources = {s.key: s for s in barat_sources(location, day, only_available=False)}
    bs = sources.get(source_key)
    if bs is None:
        raise BusinessError("منبع پرداخت انتخاب‌شده برای این روز ثبت نشده یا پوز آن متعلق به تأمین‌کننده‌ی مرکزی نیست.")
    if bs.account is not None:
        if account is not None and account.pk != bs.account.pk:
            raise BusinessError("این پوز متعلق به تأمین‌کننده‌ی دیگری است.")
        account = bs.account
    if account is None or not account.is_central:
        raise BusinessError("تأمین‌کننده‌ی مرکزی را انتخاب کنید.")
    if not account.is_active or not account.counterparty.is_active:
        soft("حساب این تأمین‌کننده غیرفعال است.")
    if amount > bs.src.remaining:     # KEPT blocking (T-024): double-use guard, one payment never counted twice
        raise BusinessError(f"مبلغ از مانده‌ی قابل استفاده‌ی «{bs.src.label}» "
                            f"({format_amount(max(bs.src.remaining, 0))} ریال) بیشتر است.")
    return _make_barat(request, location=location, account=account, day=day, amount=amount, src=bs.src,
                       client_token=client_token, description=description.strip()), True


# ------------------------------------------------------------------ T-014: automatic barat from the cash closing

def _follow_closing_date(request, closing):
    """T-101: live hand-made central payments (and their barats) from this report take the report's date."""
    day = closing.business_date
    for p in (CentralPayment.objects.filter(closing=closing, is_void=False).exclude(paid_on=day)
              .exclude(barat__origin=Barat.Origin.CLOSING)):
        before = p.snapshot()
        p.paid_on = day
        p.save(update_fields=["paid_on"])
        audit.log(request, "central_payment.update", obj=p, location=closing.location, before=before,
                  after=p.snapshot(), summary=f"تاریخ پرداخت به مرکزی هم‌گام با تاریخ گزارش صندوق: "
                                              f"{jalali.format_date(day)}")
    for b in Barat.objects.filter(closing=closing, is_void=False).exclude(barat_date=day).exclude(
            origin=Barat.Origin.CLOSING):
        before = b.snapshot()
        b.barat_date = day
        b.save(update_fields=["barat_date"])
        audit.log(request, "barat.update", obj=b, location=closing.location, before=before, after=b.snapshot(),
                  summary=f"تاریخ تسویه مرکزی {b.number} هم‌گام با تاریخ گزارش صندوق: {jalali.format_date(day)}")


def sync_closing_barats(request, closing):
    """T-014 (owner 1405/09/23, D-032): every amount on a CENTRAL supplier's «پوز X» in a cash closing is ALWAYS a
    payment of the branch's debt to central. Called by apps/branch save_closing after the «اشخاص» rows are replaced:
    per (closing, person) ONE automatic barat (origin «closing») = Σ current rows − what earlier manual barats /
    payments already use. A changed amount voids the automatic barat (with its central payment) and records a new
    one; a removed row voids it. Never for historic closings (auto_barat False).
    T-101 (D-119): a report moved to another date takes its automatic barat (and central payment) with it, and the
    hand-made payments / barats from its «پوز X» rows follow the report's date (their day IS the report's day)."""
    location = closing.location
    lock_location(location)
    _follow_closing_date(request, closing)
    if not closing.auto_barat:
        return
    totals = {}
    accounts = {}
    # T-024: a soft-deleted report, or a shift report covered by «کل شیفت» (its rows are inside the full report),
    # has NO automatic barat — the full report's rows pay central once.
    lines = (closing.person_lines.filter(superseded_at__isnull=True).select_related("account__counterparty")
             if closing.counted else [])
    for l in lines:
        if l.account_id and l.account.is_central:          # T-014a: only rows «بابت حساب مرکزی»
            totals[l.person_id] = totals.get(l.person_id, 0) + l.amount
            accounts[l.person_id] = l.account
    autos = {b.person_id: b for b in Barat.objects.filter(closing=closing, origin=Barat.Origin.CLOSING, is_void=False)
             .select_related("central_payment", "account")}
    persons = {p.pk: p for p in PersonAccount.objects.filter(pk__in=set(totals) | set(autos))}
    for pid in sorted(set(totals) | set(autos)):
        auto = autos.get(pid)
        other = CentralPayment.objects.filter(closing=closing, person_id=pid, is_void=False)
        if auto:
            other = other.exclude(pk=auto.central_payment_id)
        target = max(totals.get(pid, 0) - (other.aggregate(s=Sum("amount"))["s"] or 0), 0)
        if auto and auto.amount == target and auto.barat_date == closing.business_date \
                and auto.central_payment.paid_on == closing.business_date:      # T-101: the date too
            continue
        if auto:
            _void_barat_record(request, auto, "اصلاح خودکار پس از ویرایش گزارش صندوق")
        if target > 0:
            p = persons[pid]
            src = central_services.Source(
                key=f"p:{closing.pk}:{pid}", kind=CentralPayment.SourceKind.PERSON_POS,
                label=f"{p.pos_label} — {closing.get_shift_display()}", amount=totals[pid], used=0,
                closing_id=closing.pk, person_id=pid)
            _make_barat(request, location=location, account=accounts[pid], day=closing.business_date, amount=target,
                        src=src, client_token=f"auto-{closing.pk}-{pid}-{uuid.uuid4().hex[:12]}",
                        description="خودکار از گزارش صندوق", origin=Barat.Origin.CLOSING)


def supplier_accounts(counterparty, location):
    """T-014a (D-033): (own account of `location` with the supplier, its central account) — each None when missing or
    inactive. One supplier may have both; the manager then chooses «بابت حساب شعبه» (default) or «بابت حساب مرکزی»."""
    return (None, None) if counterparty is None else suppliers_accounts([counterparty], location)[counterparty.pk]


def suppliers_accounts(counterparties, location) -> dict:
    """T-109: {counterparty id: (own account of `location`, central account)} of several suppliers, in one query."""
    accs = {}
    ids = [cp.pk for cp in counterparties if cp.is_active]
    for a in (PartyAccount.objects.filter(counterparty__in=ids, is_active=True)
              .filter(Q(location=location) | Q(location__isnull=True)) if ids else ()):
        accs[a.counterparty_id, a.location_id] = a
    return {cp.pk: (accs.get((cp.pk, location.pk)), accs.get((cp.pk, None))) for cp in counterparties}


def resolve_accounts(counterparties, location) -> dict:
    """T-109: {counterparty id: resolve_account(…) without a choice} of several suppliers, in one query."""
    return {pk: branch_acc or central_acc
            for pk, (branch_acc, central_acc) in suppliers_accounts(counterparties, location).items()}


def resolve_account(counterparty, location, target=""):
    """The account a payment goes to: «central» only when chosen AND the supplier has a central account; otherwise
    the branch's own account; a supplier with one account needs no choice. None = no usable account."""
    branch_acc, central_acc = supplier_accounts(counterparty, location)
    if target == "central" and central_acc:
        return central_acc
    return branch_acc or central_acc


def account_for_target(counterparty, location, target):
    """T-057 (owner, D-067): the account of the side the user CHOSE — «central» = the supplier's central account,
    «branch» = the branch's own account with them. Strict: None when that side has no active account (never swapped
    to the other side, unlike resolve_account, whose fallback stays for the cash report's POS rows, D-032)."""
    branch_acc, central_acc = supplier_accounts(counterparty, location)
    return {"central": central_acc, "branch": branch_acc}.get(target)


def supplier_sides(location, counterparty_ids):
    """T-057: {counterparty id: {"central", "branch"}} — the sides each supplier has an active account on (UI filter)."""
    sides = {}
    for cp_id, loc_id in PartyAccount.objects.filter(counterparty_id__in=counterparty_ids, is_active=True,
                                                    counterparty__is_active=True).filter(
            Q(location=location) | Q(location__isnull=True)).values_list("counterparty_id", "location_id"):
        sides.setdefault(cp_id, set()).add("branch" if loc_id else "central")
    return sides


def suppliers_with_both(location, counterparty_ids):
    """Ids of the counterparties that have BOTH an own account with `location` and a central account (UI choice)."""
    rows = PartyAccount.objects.filter(counterparty_id__in=counterparty_ids, is_active=True, counterparty__is_active=True)
    branch = set(rows.filter(location=location).values_list("counterparty_id", flat=True))
    central = set(rows.filter(location__isnull=True).values_list("counterparty_id", flat=True))
    return branch & central


def sync_supplier_pos(request, counterparty=None):
    """T-014 / T-014a (D-032, D-033): ONE «پوز X» per supplier per branch, in every branch with a dashboard where the
    supplier has an active own account with that branch or an active central account; its default account = the
    branch's own account when it exists, else the central one (each row stores its own account, so changing the
    default never moves history). Adds missing rows only; a POS a branch deactivated stays deactivated; a name
    already used by another POS of the branch is skipped."""
    cps = Counterparty.objects.filter(is_active=True)
    if counterparty is not None:
        cps = cps.filter(pk=counterparty.pk)
    changed = []
    for loc in Location.objects.filter(branch_ops_enabled=True):
        for cp in cps:
            default = resolve_account(cp, loc)
            if default is None:
                continue
            p = PersonAccount.objects.filter(location=loc, counterparty=cp).first()
            if p is None:
                if PersonAccount.objects.filter(location=loc, name=cp.name).exists():
                    continue
                sort = (PersonAccount.objects.filter(location=loc).aggregate(m=Max("sort_order"))["m"] or 0) + 1
                p = PersonAccount.objects.create(location=loc, name=cp.name, sort_order=sort, counterparty=cp,
                                                 account=default)
                audit.log(request, "person.create", obj=p, location=loc, after=p.snapshot(),
                          summary=f"«{p.pos_label}» ({cp.name}) — خودکار برای حساب تأمین‌کننده")
                changed.append(p)
            elif p.account_id != default.pk and (p.account is None or not p.account.is_active or
                                                 (p.account.is_central and not default.is_central)):
                before = p.snapshot()
                p.account = default
                p.save(update_fields=["account"])
                audit.log(request, "person.update", obj=p, location=loc, before=before, after=p.snapshot(),
                          summary=f"«{p.pos_label}»: حساب پیش‌فرض = حساب خود شعبه")
                changed.append(p)
    return changed


# ------------------------------------------------------------------ T-014: one form «پرداخت به تأمین‌کننده مرکزی»

@transaction.atomic
def pay_central_supplier(request, *, location, source, account, day, amount, note="", client_token):
    """T-014 (owner 1405/09/23, D-032): a branch pays a CENTRAL supplier by bank from one of its main sources.
    ONE save = an expense from the source (source −amount; listed with the badge «تسویه مرکزی» and COUNTED in the
    branch's expenses, owner decision: central invoices are not in any cost total) + a barat from that expense
    (branch -> central −amount, central -> supplier −amount). Never blocked by the source's balance (D-034, T-016a): the
    view shows a warning. Returns (barat, created)."""
    from apps.branch import review
    from apps.branch.models import Expense
    if not client_token or len(client_token) > 64:
        raise BusinessError("فرم نامعتبر است؛ صفحه را دوباره باز کنید.")
    existing = Barat.objects.filter(client_token=client_token).first()
    if existing:
        if existing.location_id != location.pk:
            raise BusinessError("فرم نامعتبر است؛ صفحه را دوباره باز کنید.")
        return existing, False
    _check_barat_write(request.user, location, day)
    if not amount or amount <= 0:
        raise BusinessError("مبلغ باید بیشتر از صفر باشد.")
    if source is None or source.location_id != location.pk or not source.is_active:
        raise BusinessError("منبع پرداخت باید یکی از منابع فعال همین شعبه باشد.")
    if account is None or not account.is_central or not account.is_active or not account.counterparty.is_active:
        raise BusinessError("تأمین‌کننده‌ی مرکزی فعال را انتخاب کنید.")
    lock_location(location)        # D-034 (T-016a): no balance block; the window before saving says it (finance.prechecks.balance)
    note = (note or "").strip()[:300]
    e = Expense.objects.create(location=location, expense_date=day,
                               expense_time=timezone.localtime().time().replace(second=0, microsecond=0),
                               amount=amount, description=f"پرداخت به تأمین‌کننده‌ی مرکزی {account.counterparty.name}"[:200],
                               payment_source=source, source_note=note, created_by=request.user)
    audit.log(request, "expense.create", obj=e, location=location, after=e.snapshot(),
              summary=f"هزینه {format_amount(e.amount)} ریال — {e.description} (تسویه مرکزی)")
    review.on_expense_saved(request, e)
    src = central_services.Source(key=f"e:{e.pk}", kind=CentralPayment.SourceKind.EXPENSE,
                                  label=f"هزینه: {e.description} ({source.name})", amount=amount, used=0, expense_id=e.pk)
    return _make_barat(request, location=location, account=account, day=day, amount=amount, src=src,
                       client_token=client_token, description=note, origin=Barat.Origin.SUPPLIER), True


def supplier_choices(location):
    """Suppliers the bank form of `location` offers: an active own account with the branch or an active central one."""
    return (Counterparty.objects.filter(is_active=True, accounts__is_active=True)
            .filter(Q(accounts__location=location) | Q(accounts__location__isnull=True)).distinct().order_by("name"))


@transaction.atomic
def pay_supplier(request, *, location, source, counterparty, target, day, amount, note="", client_token):
    """T-014a (D-033): form «پرداخت به تأمین‌کننده» in a source card. «بابت حساب مرکزی» = pay_central_supplier
    (expense + barat: source, branch -> central and central -> supplier); «بابت حساب شعبه» = a PAYMENT entry on the
    branch's own account from the source (existing save_entry: source and that account only). Both count as a branch
    expense once (branch.services.day_summary). Returns (kind, document)."""
    # T-057 (D-067): the side is required and strict. Before T-057 resolve_account silently swapped a «شعبه» payment
    # to a central-only supplier onto the central account (lowering the branch's debt to central) and ignored a
    # «مرکزی» choice for a branch-only supplier; now such a payment is refused with a Persian reason.
    if target not in ("central", "branch"):
        raise BusinessError("اول «مرکزی» یا «شعبه» را انتخاب کنید.")
    acc = account_for_target(counterparty, location, target)
    if acc is None:
        raise BusinessError(f"این شخص حساب فعالی {'با مرکزی' if target == 'central' else 'با این شعبه'} ندارد؛ "
                            f"طرف دیگر را انتخاب کنید یا از {OWNER} بخواهید حساب را بسازد.")
    if acc.is_central:
        barat, _ = pay_central_supplier(request, location=location, source=source, account=acc, day=day,
                                        amount=amount, note=note, client_token=client_token)
        return "central", barat
    if not (request.user.is_owner or request.user.manages_branch(location)):
        raise BusinessError("ثبت پرداخت فقط برای شعبه‌ی خود مجاز است.")
    if not client_token or len(client_token) > 64:
        raise BusinessError("فرم نامعتبر است؛ صفحه را دوباره باز کنید.")
    lock_location(location)
    existing = CounterpartyEntry.objects.filter(client_token=client_token).first()
    if existing:                     # T-016: the same form submitted again -> the payment already recorded
        if existing.account.location_id != location.pk:
            raise BusinessError("فرم نامعتبر است؛ صفحه را دوباره باز کنید.")
        return "branch", existing
    if source is None or source.location_id != location.pk or not source.is_active:
        raise BusinessError("منبع پرداخت باید یکی از منابع فعال همین شعبه باشد.")
    entry = save_entry(request, acc=acc, kind=CounterpartyEntry.Kind.PAYMENT, entry_date=day, amount=amount,
                       description=(note or "").strip() or "پرداخت بانکی", payment_source=source,
                       client_token=client_token)
    return "branch", entry


def _void_barat_record(request, barat, reason):
    """Voids the barat AND its central payment together (both effects disappear, the source is free again)."""
    now, reason = timezone.now(), reason.strip()[:300]
    pay = barat.central_payment
    pb = pay.snapshot()
    pay.is_void, pay.voided_by, pay.voided_at, pay.void_reason = True, request.user, now, f"ابطال تسویه مرکزی {barat.number}: {reason}"[:300]
    pay.save()
    before = barat.snapshot()
    barat.is_void, barat.voided_by, barat.voided_at, barat.void_reason = True, request.user, now, reason
    barat.save()
    audit.log(request, "central_payment.void", obj=pay, location=barat.location, before=pb, after=pay.snapshot(),
              summary=f"ابطال پرداخت به مرکزی همراه با تسویه مرکزی {barat.number}")
    audit.log(request, "barat.void", obj=barat, location=barat.location, before=before, after=barat.snapshot(),
              summary=f"ابطال تسویه مرکزی {barat.number}. دلیل: {reason}")


@transaction.atomic
def void_barat(request, barat, reason):
    """Voids the barat AND its central payment together. T-014: an automatic barat of a cash closing follows the
    closing (edit the «اشخاص» row instead); a «پرداخت به تأمین‌کننده مرکزی» also voids its expense (one document)."""
    if barat.is_void:
        raise BusinessError("این تسویه‌ی مرکزی قبلاً باطل شده است.")
    if not reason.strip():
        raise BusinessError("دلیل ابطال را بنویسید.")
    if barat.origin == Barat.Origin.CLOSING:
        raise BusinessError("این تسویه‌ی مرکزی خودکار از گزارش صندوق ساخته شده است؛ برای تغییر یا حذف آن، ردیف «اشخاص» همان "
                            "گزارش صندوق را ویرایش کنید.")
    _check_barat_write(request.user, barat.location, barat.barat_date)
    lock_location(barat.location)
    if barat.origin == Barat.Origin.SUPPLIER and barat.expense_id and not barat.expense.is_void:
        # T-101 (D-119): the expense goes with it — not while another payment still uses it (double-use guard)
        central_services.check_expense_change(barat.expense, voiding=True, user=request.user)
    _void_barat_record(request, barat, reason)
    if barat.origin == Barat.Origin.SUPPLIER and barat.expense_id:
        e = barat.expense
        if not e.is_void:
            before = e.snapshot()
            e.is_void, e.voided_by, e.voided_at = True, request.user, timezone.now()
            e.void_reason = f"ابطال تسویه مرکزی {barat.number}: {reason.strip()}"[:300]
            e.save()
            audit.log(request, "expense.void", obj=e, location=e.location, before=before, after=e.snapshot(),
                      summary=f"ابطال هزینه {format_amount(e.amount)} ریال همراه با تسویه مرکزی {barat.number}")


def pending_barat_lines(location=None):
    """«پوز X» rows paid to a CENTRAL supplier whose amount is not (fully) covered by a barat / central payment:
    the supplier got the money but the branch's debt to central has not been reduced yet. Control list only."""
    from apps.branch.services import counted_q
    qs = (CashClosingPersonLine.objects.filter(counted_q(), superseded_at__isnull=True, account__location__isnull=True,
                                               account__isnull=False)
          .values("closing_id", "closing__business_date", "closing__shift", "closing__location_id",
                  "closing__location__name", "closing__location__code", "person_id", "person__name", "person__pos_name")
          .annotate(total=Sum("amount")).order_by("-closing__business_date", "closing__shift"))
    if location is not None:
        qs = qs.filter(closing__location=location)
    shifts = dict(CashClosing.Shift.choices)
    out = []
    for r in qs:
        used = central_services.person_pos_used(r["closing_id"], r["person_id"])
        if r["total"] > used:
            out.append({**r, "used": used, "remaining": r["total"] - used, "shift_label": shifts[r["closing__shift"]],
                        "pos_label": r["person__pos_name"] or f"پوز {r['person__name']}"})
    return out


# ------------------------------------------------------------------ T-025 owner card (display only)

@dataclass
class SupplierDebts:
    rows: list               # [Account] of the central accounts

    @property
    def missing(self):
        """Accounts without an opening: their balance is unknown, so the total is «ناقص» (never zero)."""
        return [a for a in self.rows if a.balance is None]

    @property
    def total(self):
        known = [a.balance for a in self.rows if a.balance is not None]
        return sum(known) if known else None


def central_supplier_debts(as_of: date | None = None) -> SupplierDebts:
    """Central's debt to each central supplier, from THE ONE `account` calculation above. Active accounts, plus
    inactive ones that still have a non-zero balance (so no debt disappears from the owner's card)."""
    accs = list(PartyAccount.objects.filter(location__isnull=True).select_related("counterparty")
                .order_by("counterparty__name"))
    figures = accounts(accs, as_of)
    return SupplierDebts([figures[a.pk] for a in accs
                          if (a.is_active and a.counterparty.is_active) or figures[a.pk].balance])


def manager_central_debts(user, location) -> dict:
    """T-092b (owner): THE ONE rule of «central's debt to its counterparties, shown to a branch manager». Returns
    {counterparty id: Account} — ONLY the central accounts the owner ticked for this manager in the user form
    (User.central_debt_accounts; default none), active, and only on the manager's OWN branch. Everyone else (owner,
    partner, central manager, accountant, another branch's manager) gets {} here, so an unticked amount is never
    read for the page. The figure is THE ONE `account` calculation as of today — the same as central_supplier_debts
    (owner's home, central's «خرید مرکزی»). Name + current debt only; no invoice, history or other branch's payment."""
    if (location is None or not getattr(user, "is_branch_manager", False) or user.location_id != location.pk
            or not location.branch_ops_enabled):
        return {}
    accs = list(user.central_debt_accounts.filter(location__isnull=True, is_active=True, counterparty__is_active=True)
                .select_related("counterparty").order_by("counterparty__name"))
    figures = accounts(accs, timezone.localdate())
    return {a.counterparty_id: figures[a.pk] for a in accs}


def central_debt_text(a) -> str:
    """T-092b: the words beside a ticked counterparty's name (display only, same sign as the balance)."""
    b = a.balance
    if b is None:
        return "افتتاحیه ثبت نشده"
    if b > 0:
        return f"بدهی مرکزی: {format_amount(b)} ریال"
    if b < 0:
        return f"طلب مرکزی از او: {format_amount(-b)} ریال"
    return "مرکزی با او تسویه است"


def central_debt_overpaid(user, location, counterparty) -> str:
    """T-092b (owner): the neutral warning after a manager's payment to a TICKED central counterparty when the payment
    was larger than the debt shown (= central's balance is now below zero). "" for an unticked counterparty (a warning
    would reveal the debt), for an account without an opening, and when the debt still covers it. Never blocks."""
    a = manager_central_debts(user, location).get(getattr(counterparty, "pk", counterparty))
    if a is None or a.balance is None or a.balance >= 0:
        return ""
    return (f"پرداخت به «{a.counterparty.name}» از بدهی مرکزی بیشتر است؛ اکنون مرکزی {format_amount(-a.balance)} ریال "
            "از او طلب دارد. ثبت انجام شد؛ اگر اشتباه است اصلاح کنید.")


def branch_supplier_debts(location, *, with_inactive_balances=False) -> SupplierDebts:
    """T-084 (owner): one branch's balance with each of its OWN counterparties, from THE ONE `account` calculation
    (today's balance, the same figure as the branch's «طرف‌حساب‌ها» page). Active accounts; with
    `with_inactive_balances` (owner) also inactive ones that still have a non-zero balance — the same rule as
    central_supplier_debts. Read only."""
    return branches_supplier_debts([location], with_inactive_balances=with_inactive_balances)[location.pk]


def branches_supplier_debts(locations, *, with_inactive_balances=False) -> dict:
    """T-109: {branch id: SupplierDebts} of several branches, read together (the rule of branch_supplier_debts)."""
    accs = [a for a in PartyAccount.objects.filter(location__in=[l.pk for l in locations])
            .select_related("counterparty", "location").order_by("counterparty__name")
            if with_inactive_balances or (a.is_active and a.counterparty.is_active)]
    figures, rows = accounts(accs), {l.pk: [] for l in locations}
    for a in accs:
        if (a.is_active and a.counterparty.is_active) or figures[a.pk].balance:
            rows[a.location_id].append(figures[a.pk])
    return {pk: SupplierDebts(r) for pk, r in rows.items()}


def largest_debt_first(rows):
    """T-084 (owner): the home list order — what DORIN owes, largest first; then the ones that owe DORIN; accounts
    without an opening («افتتاحیه ثبت نشده», never zero) last. Order only, no figure changes."""
    return sorted(rows, key=lambda a: (a.balance is None, -(a.balance or 0), a.counterparty.name))
