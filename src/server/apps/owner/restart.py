"""T-020 B (owner-approved 1405/09/22): «شروع از صفر» per account — OWNER ONLY, all three branches + central.

An account restarts from a chosen START DATE with balance 0 (or an owner-entered opening). It is THE EXISTING
versioned opening of each account kind, so no balance formula changes:
    branch main source      finance.SourceOpening      finance.services.set_opening / computed_balance
    supplier account        parties.CounterpartyOpening parties.services.set_opening / account / ledger
    branch <-> central      central.CentralOpening      central.services.set_opening / balance / ledger
Records dated BEFORE the start date stay in the database untouched; every calculation already leaves them out of the
current balance (they are "inside the opening"). They are shown read-only as «سوابق قبلی» (archived_records).

Restart needs the typed confirmation «شروع از صفر»; undo needs «برگشت». Both are audited (`account.restart`,
`account.restart_undo`, plus the opening's own audit). Undo restores the opening that was current before the restart
as a NEW version (nothing is deleted); if there was none, the restart opening is superseded without a successor.
Undo is possible only while the restart's opening is still the current one."""
from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone

from apps.branch.models import CashClosingValue, Expense, PaymentSource
from apps.branch.services import BusinessError
from apps.central import services as central
from apps.central.models import CentralOpening
from apps.core import audit, jalali
from apps.core.models import AuditLog, Location
from apps.core.money import format_amount
from apps.finance import services as finance
from apps.finance.models import SourceExit, SourceOpening
from apps.parties import services as parties
from apps.parties.models import CounterpartyEntry, CounterpartyOpening, PartyAccount

CONFIRM_RESTART = "شروع از صفر"
CONFIRM_UNDO = "برگشت"
KINDS = ("source", "party", "central")


@dataclass
class Target:
    kind: str
    obj: object
    location: object

    @property
    def key(self):
        return f"{self.kind}:{self.obj.pk}"

    @property
    def label(self):
        if self.kind == "source":
            return f"منبع «{self.obj.name}» — شعبه {self.obj.location.name}"
        if self.kind == "party":
            where = f"شعبه {self.obj.location.name}" if self.obj.location_id else "مرکزی"
            return f"طرف‌حساب «{self.obj.counterparty.name}» — حساب {where}"
        return f"حساب شعبه {self.obj.name} با مرکزی"

    @property
    def has_direction(self):
        return self.kind != "source"

    def current(self):
        if self.kind == "source":
            return finance.current_opening(self.obj)
        if self.kind == "party":
            return parties.current_opening(self.obj)
        return central.current_opening(self.obj)

    def balance(self):
        """The account's current balance from its ONE existing calculation (None = no opening, «ناقص»)."""
        if self.kind == "source":
            return finance.computed_balance(self.obj, timezone.localdate())
        if self.kind == "party":
            return parties.account(self.obj).balance
        return central.balance(self.obj).balance

    def set_opening(self, request, *, start_date, amount, direction, note):
        if self.kind == "source":
            return finance.set_opening(request, source=self.obj, amount=amount, start_date=start_date, note=note)
        if self.kind == "party":
            return parties.set_opening(request, acc=self.obj, direction=direction, amount=amount,
                                       start_date=start_date, note=note)
        return central.set_opening(request, location=self.obj, direction=direction, amount=amount,
                                   start_date=start_date, note=note)

    def opening_model(self):
        return {"source": SourceOpening, "party": CounterpartyOpening, "central": CentralOpening}[self.kind]


def get_target(kind, pk) -> Target:
    if kind == "source":
        s = PaymentSource.objects.select_related("location").get(pk=pk)
        return Target(kind, s, s.location)
    if kind == "party":
        a = PartyAccount.objects.select_related("counterparty", "location").get(pk=pk)
        return Target(kind, a, a.location)
    if kind == "central":
        loc = Location.objects.get(pk=pk, branch_ops_enabled=True)
        return Target(kind, loc, loc)
    raise PartyAccount.DoesNotExist


def all_targets():
    out = [Target("source", s, s.location) for s in PaymentSource.objects.select_related("location")
           .filter(location__branch_ops_enabled=True).order_by("location_id", "sort_order", "id")]
    out += [Target("central", l, l) for l in Location.objects.filter(branch_ops_enabled=True).order_by("id")]
    out += [Target("party", a, a.location) for a in PartyAccount.objects.select_related("counterparty", "location")
            .order_by("counterparty__name", "location_id")]
    return out


def _last_restart(t: Target):
    return (AuditLog.objects.filter(action="account.restart", object_type=type(t.obj).__name__,
                                    object_id=str(t.obj.pk)).order_by("-id").first())


def can_undo(t: Target) -> bool:
    log = _last_restart(t)
    cur = t.current()
    return bool(log and cur and (log.after or {}).get("opening") == cur.pk)


def _require_owner(user):
    if not user.is_owner:
        raise BusinessError("این کار فقط از داشبورد مالک مجاز است.")


def _norm(text):
    """Typed confirmations: ZWNJ / «ٔ» / «ي» / extra spaces never make a correct phrase fail."""
    import re
    t = (text or "").replace("‌", " ").replace("ٔ", "").replace("ي", "ی").replace("ك", "ک")
    t = re.sub(r"ه\s+ی(?=\s|$)", "ه", t)            # «مانده‌ی» / «مانده ی» = «ماندهٔ» = «مانده»
    return " ".join(t.split())


@transaction.atomic
def restart(request, t: Target, *, start_date, amount=0, direction="settled", reason, confirm,
            phrase=CONFIRM_RESTART, mode="restart"):
    _require_owner(request.user)
    if _norm(confirm) != _norm(phrase):
        raise BusinessError(f"برای تأیید، عبارت «{phrase}» را دقیقاً بنویسید.")
    if not start_date:
        raise BusinessError("تاریخ شروع را انتخاب کنید.")
    from apps.branch.services import check_future_day
    check_future_day(request.user, start_date)       # T-040 (D-050): owner only page -> a warning, never a block
    reason = (reason or "").strip()
    if not reason:
        raise BusinessError("دلیل شروع از صفر را بنویسید.")
    before_balance, old = t.balance(), t.current()
    new = t.set_opening(request, start_date=start_date, amount=amount or 0,
                        direction=direction if t.has_direction else None, note=f"شروع از صفر: {reason}")
    audit.log(request, "account.restart", obj=t.obj, location=t.location if isinstance(t.location, Location) else None,
              before={"opening": old.pk if old else None, "balance": before_balance},
              after={"kind": t.kind, "pk": t.obj.pk, "opening": new.pk, "previous": old.pk if old else None,
                     "start_date": start_date.isoformat(), "balance": t.balance(), "mode": mode,
                     "amount": amount or 0},
              summary=f"{RESET_LABELS.get(mode, 'شروع از صفر')} — {t.label} از {jalali.format_date(start_date)}"
                      f"{f' با مانده‌ی {format_amount(amount)} ریال' if amount else ''}. دلیل: {reason}")
    return new


# ------------------------------------------------------------------ T-066 (owner, D-082): two reset buttons per card
# Owner dashboard, each card: «ریست کامل» (from an owner-chosen date, balance 0) and «ریست با ماندهٔ واقعی» (from TODAY,
# opening = last night's REAL balance entered by the manager). Both ARE restart() above (a new version of the card's
# opening): nothing is deleted or voided, earlier records stay read-only in «سوابق قبلی», undo = undo_restart().

RESET_FULL, RESET_REAL = "reset_full", "reset_real"
RESET_LABELS = {"restart": "شروع از صفر", RESET_FULL: "ریست کامل", RESET_REAL: "ریست با ماندهٔ واقعی"}
CONFIRM_RESET = {RESET_FULL: "ریست کامل", RESET_REAL: "ریست با مانده واقعی"}


@dataclass
class ResetPreview:
    """What a card reset would do — read only, from the card's ONE existing calculation (finance.computed_balance /
    source_totals). `start` / `amount` = the new opening; `archived` = records that move to «سوابق قبلی»;
    `new_balance` = the card's computed balance today after the reset; `missing` = why it is not possible."""
    mode: str
    start: object = None
    amount: int | None = None
    current_balance: int | None = None
    new_balance: int | None = None
    archived: int = 0
    archived_amount: int = 0
    real_day: object = None
    missing: str = ""


def _between(model_qs, field, start, end):
    qs = model_qs.filter(**{f"{field}__lt": end})
    return qs.filter(**{f"{field}__gte": start}) if start else qs


def reset_preview(t: Target, mode, start_date=None) -> ResetPreview:
    """Preview of «ریست کامل» (`start_date` chosen, amount 0) or «ریست با ماندهٔ واقعی» (today, last night's real)."""
    from datetime import timedelta
    from apps.branch.services import counted_q
    if t.kind != "source":
        raise BusinessError("ریست فقط برای کارت‌ها است.")
    s, today = t.obj, timezone.localdate()
    p = ResetPreview(mode=mode, current_balance=t.balance())
    if mode == RESET_REAL:
        p.start, p.real_day = today, today - timedelta(days=1)
        real = finance.current_real(s, p.real_day)
        if real is None:
            p.missing = f"موجودی واقعی دیشب ({jalali.format_date(p.real_day)}) ثبت نشده است؛ این ریست ممکن نیست."
            return p
        p.amount = real.amount
    else:
        if not start_date:
            p.missing = "تاریخ شروع را انتخاب کنید."
            return p
        p.start, p.amount = start_date, 0
    if p.start > today:
        p.missing = "تاریخ شروع نمی‌تواند بعد از امروز باشد."
        return p
    inflow, expenses, exits, supplier = finance.source_totals(s, today, p.start)
    p.new_balance = p.amount + inflow - expenses - exits - supplier
    op = t.current()
    old_start = op.start_date if op else None
    if old_start is None or old_start < p.start:          # records between the current start and the new one
        rows = [CashClosingValue.objects.filter(field__source=s).filter(counted_q()).exclude(amount=0),
                Expense.objects.filter(payment_source=s, is_void=False),
                SourceExit.objects.filter(source=s, is_void=False),
                CounterpartyEntry.objects.filter(payment_source=s, is_void=False, kind="payment")]
        fields = ("closing__business_date", "expense_date", "exit_date", "entry_date")
        for qs, f in zip(rows, fields):
            part = _between(qs, f, old_start, p.start)
            p.archived += part.count()
            p.archived_amount += sum(part.values_list("amount", flat=True))
    return p


def card_reset(request, t: Target, *, mode, start_date=None, reason, confirm):
    """Do the reset previewed by reset_preview (owner only, typed confirmation, audited as `account.restart`)."""
    p = reset_preview(t, mode, start_date)
    if p.missing:
        raise BusinessError(p.missing)
    return restart(request, t, start_date=p.start, amount=p.amount, reason=reason, confirm=confirm,
                   phrase=CONFIRM_RESET[mode], mode=mode)


def reset_log(t: Target):
    """The card's reset / restart / undo history (newest first) from the audit log."""
    return (AuditLog.objects.filter(action__in=("account.restart", "account.restart_undo"),
                                    object_type=type(t.obj).__name__, object_id=str(t.obj.pk))
            .select_related("actor").order_by("-id"))


@transaction.atomic
def undo_restart(request, t: Target, *, reason, confirm):
    _require_owner(request.user)
    if _norm(confirm) != _norm(CONFIRM_UNDO):
        raise BusinessError(f"برای تأیید، عبارت «{CONFIRM_UNDO}» را دقیقاً بنویسید.")
    reason = (reason or "").strip()
    if not reason:
        raise BusinessError("دلیل برگشت را بنویسید.")
    log = _last_restart(t)
    if not can_undo(t):
        raise BusinessError("برگشت ممکن نیست: بعد از «شروع از صفر» افتتاحیه‌ی این حساب دوباره تغییر کرده یا "
                            "شروع از صفری ثبت نشده است.")
    cur = t.current()
    prev_id = log.after.get("previous")
    if prev_id:
        prev = t.opening_model().objects.get(pk=prev_id)
        restored = t.set_opening(request, start_date=prev.start_date, amount=prev.amount,
                                 direction=getattr(prev, "direction", None), note=f"برگشت شروع از صفر: {reason}")
    else:                                     # there was no opening before: supersede without a successor
        cur.superseded_at, cur.superseded_by = timezone.now(), request.user
        cur.save(update_fields=["superseded_at", "superseded_by"])
        restored = None
    audit.log(request, "account.restart_undo", obj=t.obj,
              location=t.location if isinstance(t.location, Location) else None,
              before={"opening": cur.pk, "opening_snapshot": cur.snapshot()},
              after={"kind": t.kind, "pk": t.obj.pk, "restart_log": log.pk, "superseded": cur.pk,
                     "opening": restored.pk if restored else None,
                     "opening_snapshot": restored.snapshot() if restored else None, "balance": t.balance()},
              summary=f"برگشت شروع از صفر — {t.label}. دلیل: {reason}")
    return restored


def archived_records(t: Target):
    """«سوابق قبلی»: records dated before the current opening's start date — kept, read-only, NOT in the balance.
    Each row: {date, kind, description, amount, void}. Read from the existing tables / ledgers."""
    op = t.current()
    if op is None:
        return []
    start = op.start_date
    rows = []
    if t.kind == "party":
        for r in parties.ledger(t.obj).rows:
            if r.day < start:
                rows.append({"date": r.day, "kind": r.kind_label, "description": r.description, "amount": r.amount,
                             "void": r.is_void})
    elif t.kind == "central":
        labels = {"invoice": "فاکتور مرکزی", "payment": "پرداخت به مرکزی", "return": "برگشت کالا",
                  "central_expense": "هزینه‌ی مرکزی (خروج)"}
        for r in central.ledger(t.obj):
            if r["kind"] != "opening" and r["date"] < start:
                o = r["obj"]
                kind = labels.get(r["kind"], r["kind"])
                if r.get("unconfirmed"):
                    kind += f" ({o.status_label})"           # not confirmed: was never in the balance either
                rows.append({"date": r["date"], "kind": kind,
                             "description": getattr(o, "description", "") or getattr(o, "note", ""),
                             "amount": r["debit"] or r["credit"], "void": getattr(o, "is_void", False)})
    else:
        s = t.obj
        for v in CashClosingValue.objects.filter(field__source=s, closing__business_date__lt=start,
                                                closing__is_void=False, closing__covered=False).select_related(
                "closing", "field"):
            if v.amount:
                rows.append({"date": v.closing.business_date, "kind": "ورودی گزارش صندوق",
                             "description": f"{v.field.label} — {v.closing.get_shift_display()}", "amount": v.amount,
                             "void": False})
        for e in Expense.objects.filter(payment_source=s, expense_date__lt=start):
            rows.append({"date": e.expense_date, "kind": "هزینه", "description": e.description, "amount": e.amount,
                         "void": e.is_void})
        for x in SourceExit.objects.filter(source=s, exit_date__lt=start):
            rows.append({"date": x.exit_date, "kind": "خروج", "description": x.get_title_display(),
                         "amount": x.amount, "void": x.is_void})
        for p in CounterpartyEntry.objects.filter(payment_source=s, kind="payment", entry_date__lt=start) \
                .select_related("counterparty"):
            rows.append({"date": p.entry_date, "kind": "پرداخت به تأمین‌کننده", "description": p.counterparty.name,
                         "amount": p.amount, "void": p.is_void})
    rows.sort(key=lambda r: r["date"])
    return rows
