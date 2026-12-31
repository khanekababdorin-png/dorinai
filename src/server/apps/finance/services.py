"""
The ONE calculation of main-source balances, used by the branch dashboard and the owner dashboard alike.

    موجودی محاسباتی = موجودی افتتاحیه + Σ ورودی (گزارش صندوق) − Σ خرج‌کرد (هزینه‌ها) − Σ خروج‌ها
                      − Σ پرداخت دستی به تأمین‌کنندگان (apps/parties CounterpartyEntry.payment_source; 1405/09/23)
    اختلاف          = موجودی واقعی − موجودی محاسباتی            (only when a real balance is recorded for that day)

Counted from the opening's start date up to the day asked for. Every transaction belongs to exactly one source:
  - inflow  = CashClosingValue of a cash-closing field whose `source` is this source
  - expense = non-void Expense whose payment_source is this source (an expense later used as a payment to central
              is still ONE outflow of this source; the central payment is not deducted again)
  - exit    = non-void SourceExit of this source
«پوزهای X», cash-closing returns (فیش مرجوعی) and receivables never enter these balances.

Shaparak fee (POS sources, owner decision 1405/09/21): the fee is never recorded automatically. The day's NEW
difference is (today's difference − the difference on the last earlier day with a recorded real balance). A new
shortfall up to 1,500,000 rial (150,000 toman) per elapsed day keeps the internal status "fee"; more is a mismatch.
For non-POS sources any shortfall is a mismatch. A surplus is shown as «اضافه». T-093c (owner, D-111): on the page
EVERY shortfall is a plain red «کسری»; no text calls a part of it expected, allowed or normal.
"""
from dataclasses import dataclass, field
from datetime import date, timedelta

from django.db import transaction
from django.db.models import Max, Sum
from django.utils import timezone

from apps.branch.models import CashClosingValue, CashFieldDef, Expense, PaymentSource
from apps.branch.services import BusinessError, soft, check_edit_day
from apps.core.db import lock_location, sum_amount
from apps.core import audit, jalali, once
from apps.core.models import Location
from apps.core.money import format_amount
from apps.core.names import LETTERS, OWNER, exit_label, exit_labels, letter_name, named
from .models import ExitName, SourceExit, SourceOpening, SourceRealBalance

SHAPARAK_FEE_LIMIT_PER_DAY = 1_500_000   # rial (= 150,000 toman). Owner decision 1405/09/21.
KIND_ROLE = {PaymentSource.Kind.POS: CashFieldDef.Role.POS, PaymentSource.Kind.DEPOSIT: CashFieldDef.Role.DEPOSIT,
             PaymentSource.Kind.CASH: CashFieldDef.Role.CASH}


# ------------------------------------------------------------------ reading

def current_opening(source):
    return source.openings.filter(superseded_at__isnull=True).first()


def current_real(source, day):
    return source.real_balances.filter(day=day, superseded_at__isnull=True).first()


def source_totals(source, day: date, start: date | None, exclude_exit=None, exclude_supplier=None):
    """(inflow, expenses, exits, supplier) of one source for records dated start..day. `supplier` = manual payments to
    suppliers paid from this source (never an operating expense)."""
    from apps.parties.models import CounterpartyEntry      # local import: apps.parties depends on this app's neighbours
    inflow = CashClosingValue.objects.filter(field__source=source, closing__location=source.location_id,
                                             closing__business_date__lte=day)
    from apps.branch.services import covered_split_q      # local import: avoids a cycle
    inflow = inflow.exclude(covered_split_q())  # T-024: deleted reports and shifts inside «کل شیفت» never count
    expenses = Expense.objects.filter(payment_source=source, is_void=False, expense_date__lte=day)
    exits = SourceExit.objects.filter(source=source, is_void=False, exit_date__lte=day)
    supplier = CounterpartyEntry.objects.filter(payment_source=source, is_void=False, entry_date__lte=day,
                                                kind=CounterpartyEntry.Kind.PAYMENT)
    if start:
        inflow = inflow.filter(closing__business_date__gte=start)
        expenses = expenses.filter(expense_date__gte=start)
        exits = exits.filter(exit_date__gte=start)
        supplier = supplier.filter(entry_date__gte=start)
    if exclude_exit:
        exits = exits.exclude(pk=exclude_exit)
    if exclude_supplier:
        supplier = supplier.exclude(pk=exclude_supplier)
    return sum_amount(inflow), sum_amount(expenses), sum_amount(exits), sum_amount(supplier)


class SourceLedger:
    """T-071 (owner, speed): the card's chain of daily closing balances, read ONCE per page instead of once per day.
    Same rule as source_totals / computed_balance (one grouped-by-date query per table, the SAME filters), then a
    running sum: the closing balance of day N = the closing balance of the previous day + day N's own movements
    (opening + every movement from the opening's start date up to N). Accounts never restart at a month start; a day
    without movements carries the last closing balance forward. Nothing is stored: every page builds a fresh ledger
    from the current records, so an edit / void / clear / undo / reset of an earlier day shows at once on every later
    day, and a stale balance can never be shown. Also holds the live real balances (same pick as current_real)."""

    def __init__(self, source, _data=None):
        self.source = source
        self.opening_obj, moves, real_rows = _data if _data is not None else _ledger_data([source])[source.pk]
        self.start = self.opening_obj.start_date if self.opening_obj else None
        self.opening = self.opening_obj.amount if self.opening_obj else 0
        self._moves = moves                                   # day -> [inflow, expenses, exits, supplier]
        self._days = sorted(moves)
        self._cum = []                                        # running [inflow, expenses, exits, supplier]
        run = [0, 0, 0, 0]
        for d in self._days:
            run = [a + b for a, b in zip(run, moves[d])]
            self._cum.append(tuple(run))
        reals, last = {}, {}
        # current_real() = filter(...).first() in the model's ordering: the first of each day wins in `reals`.
        # `reals_mtd` keeps the month strip's former dict(values_list) pick (the last one) — the two differ only if a
        # day ever had two live real balances (save_real_balance supersedes the old one), kept so no figure moves.
        for d, amount in real_rows:
            reals.setdefault(d, amount)
            last[d] = amount
        self.reals, self.reals_mtd = reals, last

    def totals(self, day: date):
        """(inflow, expenses, exits, supplier) from the opening's start up to `day` = source_totals(source, day, start)."""
        from bisect import bisect_right
        i = bisect_right(self._days, day)
        return self._cum[i - 1] if i else (0, 0, 0, 0)

    def day_moves(self, day: date):
        """(inflow, expenses, exits, supplier) of `day` alone = source_totals(source, day, day), from the opening's
        start on (records before the start are not read; card_day reads such a day directly)."""
        if self.start and day < self.start:
            return (0, 0, 0, 0)
        return tuple(self._moves[day]) if day in self._moves else (0, 0, 0, 0)

    def computed(self, day: date) -> int:
        """= computed_balance(source, day): the day's closing balance (0 before the opening's start)."""
        if self.start and day < self.start:
            return 0
        inflow, expenses, exits, supplier = self.totals(day)
        return self.opening + inflow - expenses - exits - supplier

    def real(self, day: date):
        """= current_real(source, day).amount, or None."""
        return self.reals.get(day)

    def last_real(self, day: date):
        """T-089 (owner, D-105): (day, amount) of the last live real balance ON or before `day` (from the opening's start
        on), or None = last_real_balance(source, day)."""
        from bisect import bisect_right
        if not hasattr(self, "_real_days"):
            self._real_days = sorted(d for d in self.reals if self.start is None or d >= self.start)
        i = bisect_right(self._real_days, day)
        if not i:
            return None
        d = self._real_days[i - 1]
        return d, self.reals[d]

    def expected(self, day: date) -> int:
        """T-089 (D-105): the day's closing balance by the real-balance chain = expected_balance(source, day)."""
        if self.start and day < self.start:
            return 0
        last = self.last_real(day - timedelta(days=1))
        if last is None:
            return self.computed(day)
        return last[1] + self.computed(day) - self.computed(last[0])


def _ledger_data(sources):
    """T-071: the records behind SourceLedger for several sources at once — one query per table for ALL of them
    (grouped by source and date), with exactly the filters of source_totals / current_opening / current_real:
    {source pk: (current opening, {day: [inflow, expenses, exits, supplier]}, [(day, real amount)] in model order)}."""
    from collections import defaultdict
    from apps.branch.services import covered_split_q      # local import: avoids a cycle
    from apps.parties.models import CounterpartyEntry
    pks = [s.pk for s in sources]
    loc_of = {s.pk: s.location_id for s in sources}
    openings = {}
    for op in SourceOpening.objects.filter(source_id__in=pks, superseded_at__isnull=True):   # model order: newest first
        openings.setdefault(op.source_id, op)
    start = {pk: (op.start_date if op else None) for pk, op in ((pk, openings.get(pk)) for pk in pks)}
    moves = {pk: defaultdict(lambda: [0, 0, 0, 0]) for pk in pks}
    inflow = (CashClosingValue.objects.filter(field__source_id__in=pks).exclude(covered_split_q())
              .order_by().values("field__source_id", "closing__location_id", "closing__business_date")
              .annotate(s=Sum("amount")))
    for r in inflow:                       # source_totals: closing__location = the source's own branch
        pk = r["field__source_id"]
        if r["closing__location_id"] == loc_of[pk]:
            _add_move(moves[pk], start[pk], r["closing__business_date"], 0, r["s"])
    tables = ((Expense.objects.filter(is_void=False), "payment_source_id", "expense_date"),
              (SourceExit.objects.filter(is_void=False), "source_id", "exit_date"),
              (CounterpartyEntry.objects.filter(is_void=False, kind=CounterpartyEntry.Kind.PAYMENT),
               "payment_source_id", "entry_date"))
    for i, (qs, src_col, date_col) in enumerate(tables, start=1):
        for pk, d, total in (qs.filter(**{f"{src_col}__in": pks}).order_by().values(src_col, date_col)
                             .annotate(s=Sum("amount")).values_list(src_col, date_col, "s")):
            _add_move(moves[pk], start[pk], d, i, total)
    reals = {pk: [] for pk in pks}
    for pk, d, amount in (SourceRealBalance.objects.filter(source_id__in=pks, superseded_at__isnull=True)
                          .values_list("source_id", "day", "amount")):        # model order (-day, -created_at)
        reals[pk].append((d, amount))
    return {pk: (openings.get(pk), moves[pk], reals[pk]) for pk in pks}


def _add_move(moves, start, day, i, amount):
    if start is None or day >= start:      # source_totals counts from the opening's start date
        moves[day][i] += amount or 0


def ledgers_for(sources) -> dict:
    """T-071: {source pk: SourceLedger} for the cards of one page, read together (6 queries for all of them)."""
    sources = list(sources)
    data = _ledger_data(sources) if sources else {}
    return {s.pk: SourceLedger(s, data[s.pk]) for s in sources}


def computed_balance(source, day: date, exclude_exit=None, exclude_supplier=None) -> int:
    op = current_opening(source)
    start = op.start_date if op else None
    if start and day < start:
        return 0
    inflow, expenses, exits, supplier = source_totals(source, day, start, exclude_exit, exclude_supplier)
    return (op.amount if op else 0) + inflow - expenses - exits - supplier


def last_real_balance(source, day: date):
    """T-089 (owner, D-105): (day, amount) of the last live real balance on or before `day`, from the current opening's
    start on (a real balance before a new start belongs to the old records), or None."""
    op = current_opening(source)
    live = source.real_balances.filter(superseded_at__isnull=True, day__lte=day)
    if op is not None:
        live = live.filter(day__gte=op.start_date)
    r = live.order_by("-day", "-created_at").first()
    return (r.day, r.amount) if r else None


def expected_balance(source, day: date) -> int:
    """T-089 (owner, D-105) — THE ONE rule for a card / cash source's balance at the END of `day` WITHOUT that day's own
    real balance: once a real balance is recorded, the following days are calculated FROM IT (last real balance before
    `day` + every entry after it up to `day`), never from the older computed balance. No real balance yet (since the
    opening): the computed balance (opening + every entry). The day's «کسر / اضافه» = its real balance − this.
    Replaces the D-063 carry-over (after a day without a real balance the next day started from the pure system
    balance, which repeated every earlier shortage)."""
    op = current_opening(source)
    if op is not None and day < op.start_date:
        return 0
    last = last_real_balance(source, day - timedelta(days=1))
    if last is None:
        return computed_balance(source, day)
    return last[1] + computed_balance(source, day) - computed_balance(source, last[0])


def available_balance(source, day: date, exclude_exit=None, exclude_supplier=None) -> int:
    """What may still leave the source on `day`: never more than its balance that day, nor than today's."""
    return min(computed_balance(source, day, exclude_exit, exclude_supplier),
               computed_balance(source, max(day, timezone.localdate()), exclude_exit, exclude_supplier))


def source_balance_warning(source, day, what="هزینه") -> str | None:
    """D-034 (owner 1405/09/22, extended in T-016a): NO money-out entry is ever blocked by the source's balance
    (expense, partner exit, «خروج مرکزی», supplier payment). After saving, if the source's computed balance on that
    day or today is negative, the user sees this warning. Only for a source with an opening (else unknown)."""
    if source is None or current_opening(source) is None:
        return None
    bal = available_balance(source, day)
    if bal >= 0:
        return None
    return (f"هشدار: با این {what} موجودی محاسباتی «{source.name}» منفی شد ({format_amount(bal)} ریال). "
            f"{what} ثبت شد؛ لطفاً موجودی واقعی این منبع را بررسی کنید.")


def expense_balance_warning(expense) -> str | None:
    """T-016 / D-034: warning only for an expense above its source's balance."""
    if expense.is_void:
        return None
    return source_balance_warning(expense.payment_source, expense.expense_date, "هزینه")


@dataclass
class SourceStatus:
    source: PaymentSource
    day: date
    opening: int = 0
    start_date: date | None = None
    inflow: int = 0
    expenses: int = 0
    exits: int = 0
    supplier: int = 0                   # manual payments to suppliers from this source
    computed: int = 0
    real: int | None = None             # None = «موجودی واقعی ثبت نشده»
    diff: int | None = None             # real − computed (cumulative)
    new_diff: int | None = None         # the part of the difference that is new since the last recorded real balance
    fee_allowance: int = 0
    status: str = "no_real"             # no_real / ok / surplus / fee / mismatch
    has_history: bool = False

    @property
    def is_pos(self):
        return self.source.kind == PaymentSource.Kind.POS

    @property
    def status_label(self):
        return {"no_real": "موجودی واقعی ثبت نشده", "ok": "برابر", "surplus": "اضافه موجودی",
                "fee": "کسری", "mismatch": "هشدار مغایرت"}[self.status]

    @property
    def shortfall(self):
        return -self.new_diff if self.new_diff is not None and self.new_diff < 0 else 0


def source_status(source, day: date, ledger=None) -> SourceStatus:
    """T-109: read from the card's ledger (SourceLedger, the same rule as source_totals / computed_balance); a page
    with several cards passes each its own (ledgers_for)."""
    ledger = ledger or SourceLedger(source)
    op = ledger.opening_obj
    st = SourceStatus(source=source, day=day, opening=op.amount if op else 0, start_date=op.start_date if op else None)
    if not (st.start_date and day < st.start_date):
        st.inflow, st.expenses, st.exits, st.supplier = ledger.totals(day)
        st.computed = st.opening + st.inflow - st.expenses - st.exits - st.supplier
    st.has_history = bool(op or st.inflow or st.expenses or st.exits or st.supplier or has_history(source))
    st.real = ledger.real(day)
    if st.real is None:
        return st
    st.diff = st.real - st.computed
    # Difference that appeared since the last earlier day with a recorded real balance (T-089, D-105: the same chain
    # for every kind — the day's real balance − (last real balance + entries since then)).
    prev = ledger.last_real(day - timedelta(days=1))
    if prev:
        prev_day, prev_amount = prev
        prev_diff = prev_amount - ledger.computed(prev_day)
        days = (day - prev_day).days
    else:
        prev_diff = 0
        days = (day - st.start_date).days + 1 if st.start_date else 1
    st.new_diff = st.diff - prev_diff
    if st.is_pos:
        st.fee_allowance = SHAPARAK_FEE_LIMIT_PER_DAY * max(days, 1)
    if st.new_diff > 0:
        st.status = "surplus"
    elif st.new_diff == 0:
        st.status = "ok"
    elif st.is_pos and -st.new_diff <= st.fee_allowance:
        st.status = "fee"
    else:
        st.status = "mismatch"
    return st


def has_history(source) -> bool:
    """True when the source has any financial record (then it can only be deactivated, never deleted)."""
    from apps.parties.models import CounterpartyEntry
    return (Expense.objects.filter(payment_source=source).exists()
            or CounterpartyEntry.objects.filter(payment_source=source).exists()
            or CashClosingValue.objects.filter(field__source=source).exists()
            or SourceExit.objects.filter(source=source).exists()
            or SourceOpening.objects.filter(source=source).exists()
            or SourceRealBalance.objects.filter(source=source).exists())


def sources_of(location, include_inactive_with_history=True):
    out = []
    for s in PaymentSource.objects.filter(location=location).order_by("sort_order", "id"):
        if s.is_active or (include_inactive_with_history and has_history(s)):
            out.append(s)
    return out


@dataclass
class BranchSources:
    location: Location
    day: date
    rows: list = field(default_factory=list)

    def _total(self, attr):
        return sum(getattr(r, attr) for r in self.rows)

    @property
    def opening(self): return self._total("opening")
    @property
    def inflow(self): return self._total("inflow")
    @property
    def expenses(self): return self._total("expenses")
    @property
    def exits(self): return self._total("exits")
    @property
    def supplier(self): return self._total("supplier")
    @property
    def computed(self): return self._total("computed")

    @property
    def real(self):
        """Total real balance, or None when any source has no real balance for the day (never a partial total)."""
        if not self.rows or any(r.real is None for r in self.rows):
            return None
        return self._total("real")

    @property
    def real_count(self):
        return sum(1 for r in self.rows if r.real is not None)

    @property
    def diff(self):
        return None if self.real is None else self.real - self.computed

    @property
    def warnings(self):
        return [r for r in self.rows if r.status in ("mismatch", "fee")]


def branch_sources(location, day: date | None = None) -> BranchSources:
    day = day or timezone.localdate()
    sources = sources_of(location)
    ledgers = ledgers_for(sources)
    return BranchSources(location, day, [source_status(s, day, ledgers[s.pk]) for s in sources])


# ------------------------------------------------------------------ exits

# T-074 (owner, D-093) — WHO records and sees WHICH exit. A per-user setting the owner changes in the user form
# (accounts.User.exit_access / exit_letter); enforced here, on the server, for every page and save:
#   owner, partner ............ every exit, separately (partners' recording rights unchanged)
#   manager «همه»  ............. every exit, separately (as before T-074)
#   manager «فقط خودش» ......... records / sees separately only their own letter (Fatemi «H», Shahin «O») and the
#                                branch's central-expense title («خروج مرکزی», Fatemi, unchanged); every other exit
#                                only as ONE total «خروج درین» (no names, no single amounts)
#   manager «هیچ» .............. records nothing, sees no exit at all (Shahrara, Shahin's second manager)
# Balances never change: computed balances, «مجموع خرج‌کرد» and «کسر / اضافه» always include every exit (owner,
# 1405/10/02: only the rows are hidden; a day's hidden total may be worked out from those figures — accepted).
EXITS_TOTAL_LABEL = "خروج درین"
EXIT_PEOPLE = ("A", "F", "M", "O", "H")     # T-089 / T-092b: the owner's exits window, always all five, this order


def exit_scope(user):
    """None = every exit separately; else the frozenset of letters `user` records and sees separately (empty = none)."""
    if user is None:                                       # finance-reviewer WARN: no user = nothing, never everything
        return frozenset()
    if getattr(user, "is_owner", False) or getattr(user, "is_partner", False):
        return None
    if not getattr(user, "is_branch_manager", False):
        return frozenset()
    from apps.accounts.models import ExitAccess
    access = getattr(user, "exit_access", ExitAccess.NONE)
    if access == ExitAccess.FULL:
        return None
    if access == ExitAccess.OWN and user.exit_letter:
        return frozenset({user.exit_letter}) | SourceExit.CENTRAL_EXPENSE_TITLES
    return frozenset()


def can_see_exit(user, title) -> bool:
    scope = exit_scope(user)
    return scope is None or title in scope


ACCOUNTANT_EXITS_LABEL = "مجموع خروج‌ها"     # T-077 (owner, D-097)


def shows_exits_total(user) -> bool:
    """The user sees the other exits as ONE total «خروج درین» (manager «فقط خودش»); T-077 (D-097): the accountant
    sees EVERY exit only as one total «مجموع خروج‌ها» (no row, name, letter or note anywhere)."""
    if getattr(user, "is_accountant", False):
        return True
    scope = exit_scope(user)
    return bool(scope)


def exits_total_label(user) -> str:
    return ACCOUNTANT_EXITS_LABEL if getattr(user, "is_accountant", False) else EXITS_TOTAL_LABEL


def check_exit_write(user, title):
    """Refuses (BusinessError) recording, editing or voiding an exit of a title the user may not see."""
    if not can_see_exit(user, title):
        raise BusinessError("ثبت یا تغییر این خروج برای شما مجاز نیست.")


def visible_exits(user, qs):
    """The exits of `qs` the user sees one by one."""
    scope = exit_scope(user)
    return qs if scope is None else qs.filter(title__in=scope)


def hidden_exits_total(user, qs):
    """«خروج درین»: Σ of the non-void exits of `qs` the user does not see one by one — only for a manager «فقط خودش»
    (None for everyone else: they see all rows, or nothing at all). T-077 (D-097): the accountant — Σ of EVERY exit."""
    if getattr(user, "is_accountant", False):
        return sum_amount(qs.filter(is_void=False))
    scope = exit_scope(user)
    if not scope:
        return None
    return sum_amount(qs.filter(is_void=False).exclude(title__in=scope))


def restrict_exit_rows(qs, user, location):
    """T-074: the «exit.note» suggestions — a user who does not see every exit gets only the notes of the exits they
    see, of their own branch (never a hidden exit's note, never another branch's)."""
    scope = exit_scope(user)
    return qs if scope is None else qs.filter(title__in=scope, location=location)


def exit_titles(location, keep=None, source=None, user=None):
    """[(code, label)] of the partners («خروج شرکا») who may withdraw: those of the branch (Location.exit_titles), and
    when `source` is given only those allowed for that source (PaymentSource.exit_titles), in the branch's order.
    A letter is the SAME person in every branch (A, F, M shared; O only Shahin; H only Fatemi).
    `keep` = the current title of an exit being edited, kept selectable even if no longer allowed."""
    labels = exit_labels()                                 # T-093c: with the owner's display names
    codes = [c for c in (location.exit_titles or "") if c in labels]
    if source is not None:
        codes = [c for c in codes if c in (source.exit_titles or "")]
    if keep and keep not in codes:
        codes.append(keep)
    if user is not None:                                   # T-074 (D-093): only the titles this user may record
        codes = [c for c in codes if can_see_exit(user, c)]
    return [(c, labels[c]) for c in codes]


def shared_exit_titles(locations):
    """Partners present in EVERY given branch (A, F, M): the owner's combined «خروج شرکا» box counts only these."""
    sets = [set(l.exit_titles or "") for l in locations]
    common = set.intersection(*sets) if sets else set()
    return [c for c, _ in SourceExit.Title.choices if c in common]


@dataclass
class PartnerExitBox:
    title: str
    titles: list                      # letters counted in this box
    by_title: dict                    # letter -> amount
    location: object = None           # None = the combined box

    @property
    def total(self):
        return sum(self.by_title.values())

    @property
    def rows(self):
        """[(label, amount)] with each title's own label (e.g. «خروج A», «خروج مرکزی»; T-010)."""
        return [(exit_label(c), v) for c, v in self.by_title.items()]


def counted_exits(qs):
    """T-087 (owner, D-102): THE ONE rule of which partner exits count in the exit totals (partner_exits, the home
    «خروج‌ها» window, a partner's own total): every live (not voided) exit as soon as it is recorded — also old ones that
    were «در انتظار تأیید» or had no review row. Only an exit the owner had REJECTED before T-087 is left out (listed
    for the owner's later decision, rejected_exits). Card / cash balances never use this: an exit always leaves its
    source (computed_balance, CardDay read SourceExit directly)."""
    from .models import ExitReview
    return qs.filter(is_void=False).exclude(review__status=ExitReview.Status.REJECTED)


def rejected_exits(locations):
    """T-087 (owner): live exits the owner REJECTED before the approval step was removed — not counted in any exit
    total (counted_exits), still deducted from their source. Owner only (home «خروج‌ها» sheet)."""
    from .models import ExitReview
    return list(SourceExit.objects.filter(is_void=False, location__in=locations,
                                          review__status=ExitReview.Status.REJECTED)
                .select_related("location", "source", "created_by", "review").order_by("-exit_date", "-id"))


def partner_exits(day: date, locations):
    """Owner dashboard; T-084 (D-099): also the partner's home (its combined A + F + M box). Partners' withdrawals from the first day of the Jalali month of `day` up to `day`,
    by the exits' own dates, non-void exits only. One box per branch with its own partners, and a combined box that
    counts only the partners shared by all branches (A + F + M; O and H are left out)."""
    start = jalali.month_start(day)
    rows = (counted_exits(SourceExit.objects.filter(exit_date__gte=start, exit_date__lte=day, location__in=locations))
            .values("location_id", "title").annotate(s=Sum("amount")))
    sums = {(r["location_id"], r["title"]): r["s"] for r in rows}
    boxes = []
    for loc in locations:
        titles = [c for c, _ in exit_titles(loc) if c not in SourceExit.CENTRAL_EXPENSE_TITLES]   # T-010a
        boxes.append(PartnerExitBox(f"شعبه {loc.name}", titles, {c: sums.get((loc.pk, c), 0) for c in titles}, loc))
    shared = [c for c in shared_exit_titles(locations) if c not in SourceExit.CENTRAL_EXPENSE_TITLES]
    combined = PartnerExitBox(f"مجموع {jalali.to_fa_digits(len(locations))} شعبه", shared,
                              {c: sum(sums.get((l.pk, c), 0) for l in locations) for c in shared})
    return start, boxes, combined


@dataclass
class HomeExits:
    """T-084 (owner): the «خروج‌ها» window of the home page — partners' exits («خروج شرکا», never «خروج مرکزی») from the
    1st of the Jalali month of `day` to `day`, by the T-074 rules (exit_scope). Read only; every figure comes from the
    functions above (partner_exits, visible_exits, hidden_exits_total), never stored."""
    start: date
    day: date
    mode: str                            # "owner" | "partner" | "all" (manager «همه») | "own" (manager «فقط خودش»)
    total: int | None                    # the big figure (None = partner without a letter: no own figure)
    by_title: list                       # [(label, amount)] shown under the figure
    letter: str = ""                     # partner / manager «فقط خودش»: their own letter
    others_label: str = ""               # «مجموع A و F و M» (partner) / «خروج درین» (manager «فقط خودش»)
    others_total: int | None = None
    rejected: list = field(default_factory=list)      # owner: old exits the owner had rejected (T-087, not counted)
    rows: list = field(default_factory=list)          # the statement: exits the user may see, newest first
    can_record: bool = False                          # manager who already records exits (cards page)
    people: list = field(default_factory=list)        # T-089 owner: [(code, label, amount, rows)] in the order A F M O H
    unpriced: int = 0                                 # T-100: goods exits without a price («بدون قیمت», not counted)
    goods_record: bool = False                        # T-100: the user may record a goods exit (finance.goods)
    per_share: bool = False                           # T-104 (D-123): every figure ÷ the share (finance.exitshare)


def _goods_rows(user, start, day, locations):
    """T-100 (owner): the goods exits of the month this user may see (finance.goods.visible) — from central (A, F, M)
    and from the shown branches — marked for the statement: is_goods, amount = the stored value (None = «بدون قیمت»)."""
    from django.db.models import Q
    from apps.core.models import Location as Loc
    from . import goods
    from .models import GoodsExit
    qs = goods.visible(user, GoodsExit.objects.filter(is_void=False, exit_date__gte=start, exit_date__lte=day)
                       .filter(Q(location__kind=Loc.Kind.KITCHEN) | Q(location__in=locations)))
    rows = list(qs.select_related("item", "location", "created_by").order_by("-exit_date", "-id"))
    for g in rows:
        g.is_goods, g.amount, g.source = True, g.value, None
    return rows


def _merged(rows, goods_rows):
    return sorted([*rows, *goods_rows], key=lambda x: (x.exit_date, x.created_at), reverse=True)


def _gsum(goods_rows, letters=None):
    return sum(g.value for g in goods_rows if g.value is not None and (letters is None or g.title in letters))


def home_exits(user, day: date, locations) -> HomeExits | None:
    """T-104 (owner, D-123): the owner gets the real amounts; everyone else every figure ÷ the share (`_as_share`) —
    the real amounts are never put into their page."""
    hx = _home_exits(user, day, locations)
    if hx is None:
        return None
    from . import exitshare
    if exitshare.real(user):
        for x in hx.rows:
            x.shown = x.amount
            x.value_known = getattr(x, "value", None) is not None
        return hx
    return _as_share(hx, list(locations))


def _as_share(hx, locations):
    """T-104 (D-123): the SAME window with every person figure divided by its share (finance.exitshare.Units) — the
    real amounts are dropped from the object, so no template can show them. Display only."""
    from . import exitshare
    u = exitshare.Units()
    loc = locations[0] if len(locations) == 1 else None
    branch_letters = "".join(c for c in ((loc.exit_titles or "") if loc else "")
                             if c not in SourceExit.CENTRAL_EXPENSE_TITLES)
    for x in hx.rows:
        place = getattr(x, "location", None)
        x.shown = u.per_share(x.amount, x.title, None if getattr(x, "is_goods", False) else place)
        x.amount = None                                   # never sent (finance-reviewer: no real amount in the page)
        if getattr(x, "is_goods", False):
            x.value_known = x.value is not None
            x.value = x.unit_price = None
    if hx.mode == "partner":
        hx.total = u.per_share(hx.total, hx.letter) if hx.letter else None
        hx.others_total = u.per_share(hx.others_total, "AFM")       # = «مجموع A و F و M» (partner_exits combined)
    elif hx.mode == "all":
        hx.total = u.per_share(hx.total, branch_letters, loc) if loc else None
        hx.by_title = [(lab, u.per_share(v, code, loc)) for lab, v, code in getattr(hx, "_codes", [])]
    elif hx.mode == "own":
        hx.total = u.per_share(hx.total, hx.letter, loc)
        others = "".join(c for c in branch_letters if c not in hx.letter)
        hx.others_total = u.per_share(hx.others_total, others, loc) if hx.others_total is not None else None
        hx.by_title = [(lab, u.per_share(v, code, loc)) for lab, v, code in getattr(hx, "_codes", [])]
    hx.people = []
    hx.rejected = []
    hx.__dict__.pop("_codes", None)                      # finance review: no real per-title sum left on the object
    hx.per_share = True
    return hx


def _home_exits(user, day: date, locations) -> HomeExits | None:
    """T-084 (owner): None = no window (manager «هیچ», central manager, accountant). Owner: every partner exit of the
    branches (= the partner_exits boxes) + the old rejected exits (not counted). Partner: their own exits (letter
    chosen by the owner in the user form) and the month's A + F + M (= the partner_exits combined box); details: every
    exit (partners see every exit, D-093). Manager: only what exit_scope allows, of their own branch.
    T-087 (D-102): no approval step — every exit counts as soon as it is recorded (counted_exits)."""
    locations = list(locations)
    if not locations or getattr(user, "is_accountant", False) or getattr(user, "is_central_manager", False):
        return None
    scope = exit_scope(user)
    if scope is not None and not scope:
        return None
    start = jalali.month_start(day)
    month = (counted_exits(SourceExit.objects.filter(exit_date__gte=start, exit_date__lte=day, location__in=locations))
             .exclude(title__in=SourceExit.CENTRAL_EXPENSE_TITLES))                 # T-087: no approval step
    labels = exit_labels()
    order = [c for c, _ in SourceExit.Title.choices]

    from . import goods as goods_rules
    grows = _goods_rows(user, start, day, locations)                          # T-100: goods, marked as goods
    unpriced = sum(1 for g in grows if g.value is None)
    may_goods = bool(goods_rules.choices_for(user))

    def statement(qs, letters=None):
        cash = list(qs.select_related("location", "source", "created_by").order_by("-exit_date", "-id"))
        return _merged(cash, [g for g in grows if letters is None or g.title in letters])

    def per_code(qs):
        sums = dict(qs.order_by().values("title").annotate(s=Sum("amount")).values_list("title", "s"))
        for g in grows:
            if g.value is not None:
                sums[g.title] = (sums.get(g.title) or 0) + g.value
        return [(labels.get(c, c), sums[c], c) for c in order if sums.get(c)]

    def per_title(qs):
        return [(lab, v) for lab, v, _ in per_code(qs)]

    if user.is_owner or user.is_partner:
        _, boxes, combined = partner_exits(day, locations)
        from django.db.models import Q
        same = Q(pk__in=[])                     # finance-reviewer WARN: the statement lists exactly the boxes' titles
        for b in boxes:
            same |= Q(location=b.location, title__in=b.titles)
        month = month.filter(same)
        if user.is_owner:
            by = {}
            for b in boxes:
                for c, v in b.by_title.items():
                    by[c] = by.get(c, 0) + v
            for g in grows:                                    # T-100: + the priced goods of each person
                if g.value is not None:
                    by[g.title] = by.get(g.title, 0) + g.value
            rows = statement(month)
            # T-089 (owner): one row per person in the order A, F, M, O, H (same figures as the boxes); a tap opens
            # only that person's records (date, amount, source), newest first
            # T-092b (owner): ALWAYS all five, 0 for a person without exits (the tap then opens an empty list)
            people = [(c, labels.get(c, c), by.get(c, 0), [x for x in rows if x.title == c])
                      for c in EXIT_PEOPLE]
            return HomeExits(start, day, "owner", sum(b.total for b in boxes) + _gsum(grows),
                             [(labels.get(c, c), by[c]) for c in order if by.get(c)],
                             rejected=rejected_exits(locations), rows=rows, people=people, unpriced=unpriced,
                             goods_record=may_goods)
        letter = user.exit_letter if user.exit_letter in ("A", "F", "M") else ""
        own = month.filter(title=letter) if letter else month.none()              # T-087: every counted exit
        return HomeExits(start, day, "partner", sum_amount(own) + _gsum(grows, {letter}) if letter else None, [],
                         letter=letter,
                         others_label="مجموع " + " و ".join(letter_name(c) for c in combined.titles),
                         others_total=combined.total + _gsum(grows, set(combined.titles)),
                         rows=statement(month), unpriced=unpriced, goods_record=may_goods)
    # branch manager: «همه» (scope None) or «فقط خودش»
    seen = visible_exits(user, month)
    if scope is None:
        hx = HomeExits(start, day, "all", sum_amount(seen) + _gsum(grows), per_title(seen), rows=statement(seen),
                       can_record=True, unpriced=unpriced, goods_record=may_goods)
        hx._codes = per_code(seen)
        return hx
    own = [c for c in sorted(scope) if c not in SourceExit.CENTRAL_EXPENSE_TITLES]
    hx = HomeExits(start, day, "own", sum_amount(seen) + _gsum(grows), per_title(seen), letter="".join(own),
                   others_label=EXITS_TOTAL_LABEL, others_total=hidden_exits_total(user, month),
                   rows=statement(seen), can_record=True, unpriced=unpriced, goods_record=may_goods)
    hx._codes = per_code(seen)
    return hx


def central_expense_exits(day: date, locations):
    """T-010a, OWNER ONLY: exits whose title is a central expense («خروج مرکزی»), per branch that has such a title,
    same period as partner_exits (1st of the Jalali month of `day` to `day`, non-void). Never summed with partners."""
    start = jalali.month_start(day)
    rows = (SourceExit.objects.filter(is_void=False, exit_date__gte=start, exit_date__lte=day, location__in=locations,
                                      title__in=SourceExit.CENTRAL_EXPENSE_TITLES)
            .values("location_id", "title").annotate(s=Sum("amount")))
    sums = {(r["location_id"], r["title"]): r["s"] for r in rows}
    boxes = []
    for loc in locations:
        titles = [c for c, _ in exit_titles(loc) if c in SourceExit.CENTRAL_EXPENSE_TITLES]
        if titles:
            boxes.append(PartnerExitBox(f"هزینه‌های مرکزی (پرداخت از {loc.name})", titles,
                                        {c: sums.get((loc.pk, c), 0) for c in titles}, loc))
    return boxes


@transaction.atomic
def save_exit(request, *, location, source, exit_obj=None, day, title, amount, note="", client_token=None):
    if source.location_id != location.id:
        raise BusinessError("این منبع متعلق به این شعبه نیست.")
    check_exit_write(request.user, title)                  # T-074 (D-093): hard block, never a pilot warning
    if exit_obj is not None:
        check_exit_write(request.user, exit_obj.title)
    keep = exit_obj.title if exit_obj is not None and exit_obj.source_id == source.pk else None
    if title not in dict(exit_titles(location, keep=keep, source=source)):
        # T-089 (owner): blocking on the server for everyone except the owner (was a pilot warning, PILOT B6)
        # a title the BRANCH does not have at all (e.g. «خروج مرکزی» outside Fatemi) is refused for everyone
        if not getattr(request.user, "is_owner", False) or title != keep and title not in (location.exit_titles or ""):
            raise BusinessError("این شخص برای برداشت از این منبع مجاز نیست.")
        soft("این شخص برای برداشت از این منبع مجاز نیست.", user=request.user)
    if exit_obj is None and not source.is_active:
        soft("این منبع غیرفعال است.")
    if amount <= 0:
        raise BusinessError("مبلغ خروج باید بیشتر از صفر باشد.")
    check_edit_day(request.user, location, day)
    lock_location(location)
    if exit_obj is None:                    # T-107a part 3 (D-126): one form = one record
        old = once.first_record(SourceExit, client_token, request.user, lambda x: (
            x.source_id == source.pk and x.exit_date == day and x.title == title and x.amount == amount
            and x.note == note.strip()[:300]))
        if old is not None:
            return old
    if exit_obj is not None:
        if exit_obj.is_void:
            raise BusinessError("این خروج باطل شده است.")
        check_edit_day(request.user, location, exit_obj.exit_date)
    # D-034 (T-016a): an exit above the source balance is saved; the view shows source_balance_warning
    if exit_obj is None:
        exit_obj = SourceExit(location=location, source=source, created_by=request.user,
                              client_token=once.clean(client_token))
        before, action = None, "source_exit.create"
    else:
        before, action = exit_obj.snapshot(), "source_exit.update"
        exit_obj.updated_by, exit_obj.updated_at = request.user, timezone.now()
    exit_obj.exit_date, exit_obj.title, exit_obj.amount, exit_obj.note = day, title, amount, note.strip()[:300]
    exit_obj.save()
    audit.log(request, action, obj=exit_obj, location=location, before=before, after=exit_obj.snapshot(),
              summary=f"{exit_obj.get_title_display()} از «{source.name}»: {format_amount(amount)} ریال")
    return exit_obj


@transaction.atomic
def void_exit(request, exit_obj, reason):
    if exit_obj.is_void:
        raise BusinessError("این خروج قبلاً باطل شده است.")
    check_exit_write(request.user, exit_obj.title)         # T-074 (D-093)
    check_edit_day(request.user, exit_obj.location, exit_obj.exit_date)
    before = exit_obj.snapshot()
    exit_obj.is_void, exit_obj.voided_by, exit_obj.voided_at, exit_obj.void_reason = True, request.user, timezone.now(), reason
    exit_obj.save()
    audit.log(request, "source_exit.void", obj=exit_obj, location=exit_obj.location, before=before,
              after=exit_obj.snapshot(), summary=f"ابطال {exit_obj.get_title_display()} از «{exit_obj.source.name}». دلیل: {reason}")


# ------------------------------------------------------------------ real balance (manager within the edit window, owner)

@transaction.atomic
def save_real_balance(request, *, source, day, amount, note=""):
    check_edit_day(request.user, source.location, day)
    if amount < 0:
        soft("موجودی واقعی نمی‌تواند منفی باشد.")
    # T-074 (owner, D-093): ONE live value per source and day (database constraint uniq_live_real_balance). The branch
    # row is locked so two saves run one after the other; the new value replaces the old one, both stay in history.
    # If another save still won the race (IntegrityError), read again and replace that one — never a second live row.
    from django.db import IntegrityError
    for attempt in range(3):
        try:
            with transaction.atomic():
                lock_location(source.location)
                now = timezone.now()
                old = current_real(source, day)
                if old:
                    old.superseded_at, old.superseded_by = now, request.user
                    old.save(update_fields=["superseded_at", "superseded_by"])
                new = SourceRealBalance.objects.create(source=source, day=day, amount=amount, note=note.strip()[:300],
                                                       created_by=request.user)
            break
        except IntegrityError:
            if attempt == 2:
                raise BusinessError("موجودی واقعی هم‌زمان توسط کاربر دیگری ثبت شد؛ صفحه را تازه کنید و دوباره ثبت کنید.")
    audit.log(request, "source_real.update" if old else "source_real.create", obj=new, location=source.location,
              before=old.snapshot() if old else None, after=new.snapshot(),
              summary=f"موجودی واقعی «{source.name}» در {jalali.format_date(day)}: {format_amount(amount)} ریال")
    return new


# ------------------------------------------------------------------ owner only: sources and openings

def _require_owner(user):
    if not user.is_owner:
        raise BusinessError(named("این کار فقط از داشبورد مالک مجاز است."))


@transaction.atomic
def set_opening(request, *, source, amount, start_date, note):
    _require_owner(request.user)
    if amount < 0:
        soft("موجودی افتتاحیه نمی‌تواند منفی باشد.")
    if not note.strip():
        raise BusinessError("دلیل یا توضیح را بنویسید.")
    old = current_opening(source)
    if old:
        old.superseded_at, old.superseded_by = timezone.now(), request.user
        old.save(update_fields=["superseded_at", "superseded_by"])
    new = SourceOpening.objects.create(source=source, amount=amount, start_date=start_date, note=note.strip()[:300],
                                       created_by=request.user)
    audit.log(request, "source_opening.update" if old else "source_opening.create", obj=new, location=source.location,
              before=old.snapshot() if old else None, after=new.snapshot(),
              summary=f"موجودی افتتاحیه «{source.name}»: {format_amount(amount)} ریال از {jalali.format_date(start_date)}. {note}")
    return new


def _source_snapshot(s):
    return {"code": s.code, "name": s.name, "kind": s.kind, "is_active": s.is_active, "exit_titles": s.exit_titles}


@transaction.atomic
def add_source(request, *, location, name, kind, reason):
    """A new main source of ONE branch. pos / deposit / cash sources also get their own input row in that branch's
    cash closing (with the matching role), so their inflow is recorded there. No code change is needed."""
    _require_owner(request.user)
    name = name.strip()
    if not name or not reason.strip():
        raise BusinessError("نام منبع و دلیل را بنویسید.")
    if kind not in KIND_ROLE:
        raise BusinessError("نوع منبع را انتخاب کنید.")
    if PaymentSource.objects.filter(location=location, name=name).exists():
        raise BusinessError("منبعی با این نام در این شعبه وجود دارد.")
    lock_location(location)
    n = PaymentSource.objects.filter(location=location).count() + 1
    code = f"src{n}"
    while PaymentSource.objects.filter(location=location, code=code).exists():
        n += 1
        code = f"src{n}"
    sort = (PaymentSource.objects.filter(location=location).aggregate(m=Max("sort_order"))["m"] or 0) + 1
    src = PaymentSource.objects.create(location=location, code=code, name=name, kind=kind, sort_order=sort,
                                       exit_titles=location.exit_titles or "")   # all the branch's partners at first
    # Cash-closing row: placed right after the branch's last source-linked field (before «اشخاص», receivables…).
    last = CashFieldDef.objects.filter(location=location, source__isnull=False).aggregate(m=Max("sort_order"))["m"]
    pos = (last or 0) + 1
    for f in CashFieldDef.objects.filter(location=location, sort_order__gte=pos).order_by("-sort_order"):
        f.sort_order += 1
        f.save(update_fields=["sort_order"])
    fcode = f"f_{code}"
    CashFieldDef.objects.create(location=location, code=fcode, label=name, sort_order=pos, kind=CashFieldDef.Kind.MANUAL,
                                role=KIND_ROLE[kind], source=src)
    audit.log(request, "source.create", obj=src, location=location, after=_source_snapshot(src),
              summary=f"افزودن منبع «{name}» ({src.get_kind_display()}) به شعبه {location.name}. دلیل: {reason}")
    return src


@transaction.atomic
def set_exit_names(request, names):
    """T-093c (owner, D-111): the display names of the five exit letters ({letter: name}, empty = «خروج A» as before).
    Display only; the stored letters, their order, access and every calculation stay the same."""
    _require_owner(request.user)
    names = {c: " ".join((names.get(c) or "").split()).removeprefix("خروج ").strip() for c in LETTERS}
    given = [n.casefold() for n in names.values() if n]
    if any(len(n) > ExitName._meta.get_field("name").max_length for n in names.values()):
        raise BusinessError("نام خیلی بلند است (حداکثر ۳۰ حرف).")
    if len(given) != len(set(given)):
        raise BusinessError("دو خروج نمی‌توانند یک نام داشته باشند.")
    if any(n.upper() in LETTERS and n.upper() != c for c, n in names.items()):
        raise BusinessError("نام یک خروج نمی‌تواند حرف خروج دیگری باشد.")
    if str(SourceExit.Title.C.label).removeprefix("خروج ").casefold() in given:
        raise BusinessError(f"«{SourceExit.Title.C.label}» نام یک خروج دیگر است. نام دیگری بنویسید.")
    before = {n.letter: n.name for n in ExitName.objects.all()}
    if {c: before.get(c, "") for c in LETTERS} == names:
        return False
    for c in LETTERS:
        ExitName.objects.update_or_create(letter=c, defaults={"name": names[c], "updated_by": request.user})
    audit.log(request, "exit.names", before=before, after=names, summary="نام نمایشی خروج‌ها تغییر کرد.")
    return True


@transaction.atomic
def set_source_exit_titles(request, *, source, titles, reason):
    """Owner only: which partners may withdraw from this source (only partners of its branch). Past exits stay."""
    _require_owner(request.user)
    if not reason.strip():
        raise BusinessError("دلیل را بنویسید.")
    allowed = [c for c in (source.location.exit_titles or "") if c in titles]
    before = _source_snapshot(source)
    source.exit_titles = "".join(allowed)
    source.save(update_fields=["exit_titles"])
    audit.log(request, "source.exit_titles", obj=source, location=source.location, before=before,
              after=_source_snapshot(source),
              summary=f"افراد مجاز خروج از «{source.name}»: {'، '.join(letter_name(c) for c in allowed) or 'هیچ‌کس'}. دلیل: {reason}")


@transaction.atomic
def rename_source(request, *, source, name, reason):
    _require_owner(request.user)
    name = name.strip()
    if not name or not reason.strip():
        raise BusinessError("نام جدید و دلیل را بنویسید.")
    if PaymentSource.objects.filter(location=source.location, name=name).exclude(pk=source.pk).exists():
        raise BusinessError("منبعی با این نام در این شعبه وجود دارد.")
    before = _source_snapshot(source)
    old = source.name
    source.name = name
    source.save(update_fields=["name"])
    # A cash-closing row created together with the source carries the source's name.
    source.cash_fields.filter(label=old).update(label=name)
    audit.log(request, "source.update", obj=source, location=source.location, before=before, after=_source_snapshot(source),
              summary=f"تغییر نام منبع «{old}» به «{name}». دلیل: {reason}")


@transaction.atomic
def set_source_active(request, *, source, active, reason):
    """Deactivating hides the source from new expenses, exits and the cash-closing form. Its history (and the amounts
    already stored in earlier cash closings) stays and is still counted."""
    _require_owner(request.user)
    if not reason.strip():
        raise BusinessError("دلیل را بنویسید.")
    before = _source_snapshot(source)
    source.is_active = active
    source.save(update_fields=["is_active"])
    source.cash_fields.update(is_active=active)
    audit.log(request, "source.activate" if active else "source.deactivate", obj=source, location=source.location,
              before=before, after=_source_snapshot(source),
              summary=f"{'فعال' if active else 'غیرفعال'}‌سازی منبع «{source.name}». دلیل: {reason}")


@transaction.atomic
def delete_source(request, *, source, reason):
    """Only a source with NO financial record at all may be deleted; otherwise it can only be deactivated."""
    _require_owner(request.user)
    if not reason.strip():
        raise BusinessError("دلیل را بنویسید.")
    if has_history(source):
        raise BusinessError("این منبع سابقه‌ی مالی دارد و حذف نمی‌شود؛ فقط می‌توانید آن را غیرفعال کنید.")
    from apps.central.models import CentralPayment
    if CentralPayment.objects.filter(expense__payment_source=source).exists():
        raise BusinessError("این منبع سابقه‌ی مالی دارد و حذف نمی‌شود.")
    snap, loc = _source_snapshot(source), source.location
    audit.log(request, "source.delete", obj=source, location=loc, before=snap,
              summary=f"حذف منبع بدون سابقه‌ی «{source.name}». دلیل: {reason}")
    source.cash_fields.all().delete()
    source.delete()


# ------------------------------------------------------------------ owner review of exits (T-005) — REMOVED in T-087
# (owner, D-102): no owner approval of exits any more. New exits get no ExitReview row; the old rows are kept as they
# are (nothing deleted). Only an old REJECTED decision still matters: counted_exits leaves such an exit out of the exit
# totals until the owner decides about it.


# ------------------------------------------------------------------ T-029: one card for one day (paper form card-*.jpg)

# T-090 (owner): the card summary's inflow line says what it is for that card (display only)
INFLOW_LABELS = {PaymentSource.Kind.POS: "گزارش پوز", PaymentSource.Kind.DEPOSIT: "واریزی",
                 PaymentSource.Kind.CASH: "نقدی"}


@dataclass
class CardDay:
    """The card's day like docs/forms/card-gf.jpg / card-bh-ah.jpg. NOTHING is stored: every figure is read.
        موجودی حقیقی (محاسبه‌ی سیستم) = پایه + ورودی امروز − مجموع خرج‌کرد امروز
        پایه = موجودی واقعی دیشب؛ اگر دیشب ثبت نشده: آخرین موجودی واقعی + گردش روزهای بعد از آن (T-089, D-105)؛
               هیچ موجودی واقعی‌ای از شروع نیست: موجودی محاسباتی دیشب؛ روز شروع: افتتاحیه
        کسر / اضافه = موجودی واقعی − موجودی حقیقی
    The difference is exactly the day's NEW difference of source_status and the day's part of the month strip, so a
    shortage is counted ONCE. Editing an earlier day changes the first later day with a real balance, on read."""
    source: PaymentSource
    day: date
    inflow: int
    expenses: int
    exits: int
    supplier: int
    base: int
    base_kind: str               # real / carried (T-089) / computed / opening
    real: int | None
    base_day: date | None = None  # T-089: the day of the real balance the base comes from
    start_after: int | None = None  # T-089: «شروع از این موجودی» — the owner's amount at the END of this day

    @property
    def outflow(self):
        return self.expenses + self.exits + self.supplier

    @property
    def computed(self):
        return self.base + self.inflow - self.outflow

    @property
    def diff(self):
        return None if self.real is None else self.real - self.computed

    @property
    def inflow_label(self):
        return INFLOW_LABELS.get(self.source.kind, "ورودی از گزارش صندوق")

    @property
    def base_label(self):
        if self.base_kind == "carried":
            return f"آخرین موجودی واقعی ({jalali.format_date(self.base_day)}) + گردش روزهای بعد"
        return {"real": "موجودی واقعی دیشب", "opening": "موجودی شروع (پایان دیروز)",
                "computed": "موجودی دیشب (محاسبه‌ی سیستم)"}[self.base_kind]

    def outflow_for(self, user) -> int:
        """T-090 (owner) — «مجموع خرج‌کرد» of the card summary AS `user` MAY SEE IT: expenses + supplier payments + the
        exits, except for a user who sees no exit at all (manager «هیچ», central manager): expenses + supplier payments
        only. Display only — `computed` (موجودی حقیقی) and `diff` always subtract every exit."""
        if exit_scope(user) is None or shows_exits_total(user):
            return self.outflow
        return self.expenses + self.supplier


def card_day(source, day: date, ledger: SourceLedger | None = None) -> CardDay:
    """T-071: with `ledger` (the past-days list) every figure comes from the one ledger read for the page; without it
    the single day is read directly. Same rule both ways."""
    from datetime import timedelta
    prev = day - timedelta(days=1)
    if ledger is not None:
        op = ledger.opening_obj
        # a day before the opening's start is not in the ledger: read directly (same as without a ledger)
        inflow, expenses, exits, supplier = (source_totals(source, day, day) if op and day < op.start_date
                                             else ledger.day_moves(day))
        real = ledger.real(day)
        last = ledger.last_real(prev) if not (op and prev < op.start_date) else None
    else:
        op = current_opening(source)
        inflow, expenses, exits, supplier = source_totals(source, day, day)
        real = current_real(source, day)
        real = real.amount if real else None
        last = last_real_balance(source, prev) if not (op and prev < op.start_date) else None
    base_day = None
    if op and op.start_date == day:
        base, kind = op.amount, "opening"
    elif last is not None:
        # T-089 (owner, D-105): the last real balance + every entry after it (replaces the D-063 carry-over)
        base_day = last[0]
        if base_day == prev:
            base, kind = last[1], "real"
        else:
            cp = ledger.computed if ledger is not None else (lambda d: computed_balance(source, d))
            base, kind = last[1] + cp(prev) - cp(base_day), "carried"
    else:
        base = ledger.computed(prev) if ledger is not None else computed_balance(source, prev)
        kind = "computed"
    start_after = op.amount if op and op.start_date == day + timedelta(days=1) and _is_start_balance(op) else None
    return CardDay(source=source, day=day, inflow=inflow, expenses=expenses, exits=exits, supplier=supplier,
                   base=base, base_kind=kind, real=real, base_day=base_day, start_after=start_after)


def _is_start_balance(op) -> bool:
    """T-089: the opening was made by the owner's «شروع از این موجودی» (an end-of-day amount, stored as the next day's
    opening)."""
    return (op.note or "").startswith(START_BALANCE_NOTE)


START_BALANCE_NOTE = "شروع از این موجودی"


def card_balance(source, day: date, ledger: SourceLedger | None = None):
    """Past-days list: (amount, is_real) = the real balance of that day, else the system's computed balance."""
    # T-089 (D-105): a day without a real balance continues from the last real balance (expected_balance)
    if ledger is not None:
        real = ledger.real(day)
        return (real, True) if real is not None else (ledger.expected(day), False)
    real = current_real(source, day)
    return (real.amount, True) if real is not None else (expected_balance(source, day), False)


# ------------------------------------------------------------------ T-060: month-to-date card shortage (owner, D-072/D-073)
# (Superseded 1405/09/27 (2026-12-18), T-060 / D-073: the DAILY card alert of T-055 / D-066 — card_shortage,
#  refresh_card_shortage_alert, refresh_card_alerts, card_shortage_warning — is removed; the card alert is now the
#  month-to-date one below, computed on read. Old CashShortageAlert card rows stay stored, no longer shown.)

def card_shortage_applies(source) -> bool:
    """T-061 (owner, D-077): the card-shortage rule covers bank cards / POS / deposits only. The cash source («کارت
    نقدی», kind CASH) is physical cash: no cell in the month-to-date card strip, no card-shortage alert or warning and no
    card allowance — its shortage is covered only by the cash report (cash_month_to_date / D-065). Its balance and
    expenses are unchanged. Same rule for every branch and the central kitchen (by kind, never per branch)."""
    return source.kind != PaymentSource.Kind.CASH


def card_month_to_date(source, day, ledger: SourceLedger | None = None, allowance: int | None = None):
    """T-060 (owner, D-072/D-073): the card's cumulative «کسر / اضافه» from the 1st of the Jalali month to `day`, over
    the days whose real balance is entered; other days are skipped (never 0) and counted as missing (days before the
    card's opening do not exist and are not missing).
    Money counted ONCE: each counted day's figure = its real balance − (the previous real balance + the system's
    movements since then) — with the previous real balance = last night's, this IS the card page's «کسر / اضافه»
    (CardDay.diff). After a day without a real balance the card page compares with the pure system balance (D-063),
    which repeats earlier shortages; summing that would count them twice, so the chain uses the last real balance
    instead (before the first counted day: the last real balance at any date, else the opening). The sum telescopes to
    last real − reference − movements, so a shortage is counted once.
    allowed = the card's daily allowance (branch.services.daily_allowance) × the day number of the month; over =
    cumulative shortage above it. Surplus never alerts. Read only.
    T-071: the system balances come from ONE SourceLedger (built here unless the caller passes one); the strip stays
    MONTHLY (it restarts on the 1st) — only the reading is faster. T-109: the last real balance before the month comes
    from the same ledger; `allowance` = the card's daily allowance already read (branch.services.card_allowances)."""
    from apps.branch.services import MtdCell, daily_allowance, mtd_days
    led = ledger if ledger is not None else SourceLedger(source)
    days = mtd_days(day)
    start = led.start
    if start is not None:
        days = [d for d in days if d >= start]
    reals = {d: a for d, a in led.reals_mtd.items() if days[0] <= d <= day and (start is None or d >= start)} \
        if days else {}
    prev = led.last_real(days[0] - timedelta(days=1)) if days else None
    ref_day, ref_amount = prev if prev else (None, None)
    total = 0
    for d in sorted(reals):
        system = led.computed(d)                          # opening + every movement up to d (no real balances)
        expected = system if ref_day is None else ref_amount + system - led.computed(ref_day)
        total += reals[d] - expected
        ref_amount, ref_day = reals[d], d
    counted = len(reals)
    day_no = jalali.to_jalali(day)[2]
    allowed = (daily_allowance(source.location, source) if allowance is None else allowance) * day_no
    cell = MtdCell(label=source.card_label, total=total if counted else None, counted=counted,
                   missing=len(days) - counted, source=source, allowed=allowed)
    cell.over = cell.shortage > allowed
    return cell


def month_to_date(location, day, ledgers=None, window=None):
    """T-060 (D-072): the strip of one branch — the cash report first, then every card (active ones, and inactive ones
    with a real balance in the month). T-061 (D-077): the cash source («کارت نقدی») has no cell. Read only.
    T-071: `ledgers` = ledgers_for(the branch's cards) and `window` = the cash reports (branch.cash.CashWindow)
    already read for the page; else read here (all cards at once, the month's reports at once)."""
    from apps.branch.services import card_allowances, cash_month_to_date
    from .cards import card_sources
    cells = [cash_month_to_date(location, day, window)]
    sources = [s for s in card_sources(location) if card_shortage_applies(s)]      # T-061 (D-077)
    if ledgers is None:
        ledgers = ledgers_for(sources)
    allowed = card_allowances(sources)
    for s in sources:
        c = card_month_to_date(s, day, ledgers.get(s.pk), allowed[s.pk])
        if s.is_active or c.counted:
            cells.append(c)
    return cells


def card_mtd_alerts(strips):
    """T-060 (D-073): the owner dashboard's card alerts — every card cell above its allowance, from the strips
    already built ([(location, cells)]); live, so an allowance change applies at once."""
    return [(loc, c) for loc, cells in strips for c in cells
            if c.source is not None and card_shortage_applies(c.source) and c.over]


def card_mtd_warning(source, day):
    """T-060 (D-073): the manager's Persian warning after a save on the card, or "". T-061 (D-077): never for the
    cash source («کارت نقدی»)."""
    if not card_shortage_applies(source):
        return ""
    c = card_month_to_date(source, day)
    if not c.over:
        return ""
    return (f"هشدار کسری کارت: کسری تجمعی «{source.card_label}» از اول ماه تا {jalali.format_date(day)} "
            f"{format_amount(c.shortage)} ریال است. "
            f"ذخیره شد و {OWNER} در داشبورد می‌بیند.")

