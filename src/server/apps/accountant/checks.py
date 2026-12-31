"""T-110 part C1 (owner, D-130) — «بررسی شد» of the accountant.

* `figures_of(loc, kind, first, last)` reads the figures of a section with the SAME readers as the pages (branch.cash
  CashWindow, finance.services ledgers), for one day or many at once. {day: {key: [label, amount]}}
* A mark keeps that as a fingerprint. `state` compares it with today's figures: «بعد از بررسی تغییر کرد» comes by itself.
* EXITS (T-077): the accountant knows only one total. A changed exit is one line without a figure, a name or a person: a
  difference of two totals would be the amount of one exit.
* Nothing here writes to a checked record. Only the accountant marks and takes back; owner and partners see it; managers
  get nothing at all."""
from dataclasses import dataclass
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from apps.branch.models import CashClosing, CashFieldDef, Expense
from apps.branch.services import BusinessError
from apps.core import audit, jalali
from apps.core.db import lock_location
from apps.core.money import format_amount
from .models import Check

K = Check.Kind
DAY_KINDS = (K.CASH, K.CARDS, K.EXPENSES)
WINDOW = 92                                     # days back the dashboard compares; an older day compares on its own page
START_KEY = "accountant_check_start"
EXITS = "exits"
R = CashFieldDef.Role
_CALCULATED = (R.TOTAL_REGISTER, R.TOTAL_AFTER_RETURNS, R.OVER_SHORT)


def sees_marks(user) -> bool:
    return bool(user.is_accountant or user.is_owner or user.is_partner)


# ------------------------------------------------------------------ the figures

def _cash(loc, first, last):
    from apps.branch.cash import CashWindow, day_total
    w, out = CashWindow(loc, first, last), {}
    for n in range((last - first).days + 1):
        day, lines = first + timedelta(days=n), {}
        for shift, c in sorted(w.closings(day).items()):
            amounts, over = w.figures(c)[0], w.overrides(c)
            for f in w.fields_for(c):
                v = amounts.get(f.code)
                if (f.role in _CALCULATED and f.code not in over) or not v:
                    continue
                lines[f"{shift}:{f.code}"] = [f"{f.label} — {c.get_shift_display()}", v]
            lines[f"{shift}:persons"] = [f"جمع پوز اشخاص — {c.get_shift_display()}", w._persons.get(c.pk) or 0]
        t = day_total(loc, day, w) if lines else None
        if t is not None and t.from_file:
            lines["file"] = ["کل فیش از فایل فروش", t.file_total]
        out[day] = lines
    return out


def _cards(loc, first, last, only=None):
    from apps.finance.services import ledgers_for, source_totals, sources_of
    sources = list(sources_of(loc))
    ledgers, out = ledgers_for(sources), {}
    for n in range((last - first).days + 1):
        day, lines, exits = first + timedelta(days=n), {}, 0
        for s in sources:
            if only is not None and day not in only:
                continue
            g = ledgers[s.pk]                    # a day before the card's start is read directly, like the card page (card_day)
            inflow, spent, gone, supplier = source_totals(s, day, day) if g.start and day < g.start else g.day_moves(day)
            exits += gone
            for key, label, v in (("in", "ورودی", inflow), ("spent", "هزینه‌ها", spent), ("supplier", "پرداخت به تأمین‌کننده", supplier),
                                  ("real", "موجودی واقعی", ledgers[s.pk].real(day))):
                if v:
                    lines[f"{s.pk}:{key}"] = [f"{s.card_label} — {label}", v]
        if exits:
            lines[EXITS] = ["مجموع خروج‌ها", exits]
        out[day] = lines
    return out


def _expenses(loc, first, last):
    out = {first + timedelta(days=n): {} for n in range((last - first).days + 1)}
    for e in Expense.objects.filter(location=loc, is_void=False, expense_date__range=(first, last)).select_related("payment_source"):
        out[e.expense_date][str(e.pk)] = [f"{e.description or e.category} — {e.payment_source.card_label}", e.amount]
    return out


_READ = {K.CASH: _cash, K.CARDS: _cards, K.EXPENSES: _expenses}


def figures_of(loc, kind, first, last=None, only=None) -> dict:
    """`only` = the days that are wanted (cards: the others stay empty)."""
    if kind == K.CARDS:
        return _cards(loc, first, last or first, only)
    return _READ[kind](loc, first, last or first)


def invoice_figures(inv) -> dict:
    """An invoice that is void or owner-deleted has no figures; its date and status are part of the fingerprint."""
    if inv.is_void:
        return {}
    return {"amount": ["مبلغ", inv.amount], "day": [f"تاریخ {jalali.format_date(inv.invoice_date)}", inv.invoice_date.toordinal()],
            "place": [f"شعبه {inv.location.name}", inv.location_id],
            "status": [f"وضعیت «{inv.get_status_display()}»", list(inv.Status.values).index(inv.status)]}


# ------------------------------------------------------------------ changes

@dataclass
class Change:
    label: str
    old: int | None = None
    new: int | None = None
    by: str = ""
    at: object = None
    plain: bool = False             # no figures: an exit, or a text (date, status)


def _differs(old, new):
    return [k for k in {**old, **new} if (old.get(k) or [0, None])[1] != (new.get(k) or [0, None])[1]]


def changed(check, now) -> bool:
    return bool(_differs(check.figures, now))


def changes(check, now) -> list:
    """What is different since the mark, with who and when — exits without either (see the module text)."""
    out = []
    for key in _differs(check.figures, now):
        was, is_ = check.figures.get(key), now.get(key)
        if key == EXITS:
            out.append(Change("مجموع خروج‌ها تغییر کرد", plain=True))
            continue
        by, at = _touched(check, key)
        if check.kind == K.INVOICE and key != "amount":
            out.append(Change(f"{(was or ['—'])[0]} ← {(is_ or ['باطل شد'])[0]}", by=by, at=at, plain=True))
        else:
            out.append(Change((is_ or was)[0], was[1] if was else None, is_[1] if is_ else None, by, at))
    return out


def _last(objs):
    best = None
    for o in objs:
        for who, at in ((o.created_by, o.created_at), (getattr(o, "updated_by", None), getattr(o, "updated_at", None)),
                        (getattr(o, "voided_by", None), getattr(o, "voided_at", None))):
            if at is not None and who is not None and (best is None or at > best[1]):
                best = (who.label, at)
    return best or ("", None)


def _touched(check, key):
    """(who, when) of the newest writing behind one line."""
    from apps.finance.models import SourceRealBalance
    from apps.parties.models import CounterpartyEntry
    loc, day = check.location, check.day
    if check.kind == K.INVOICE:
        return _last([check.invoice])
    closings = CashClosing.objects.filter(location=loc, business_date=day)
    if check.kind == K.CASH:
        return _last(closings.filter(shift=int(key.split(":")[0]))) if ":" in key else ("", None)
    if check.kind == K.EXPENSES:
        return _last(Expense.objects.filter(pk=int(key)))
    pk, what = key.split(":")
    if what == "in":
        return _last(closings)
    if what == "real":
        return _last(SourceRealBalance.objects.filter(source=pk, day=day))
    if what == "spent":
        return _last(Expense.objects.filter(payment_source=pk, expense_date=day))
    return _last(CounterpartyEntry.objects.filter(payment_source=pk, entry_date=day, kind=CounterpartyEntry.Kind.PAYMENT))


# ------------------------------------------------------------------ marks

def live(**kw):
    return Check.objects.filter(is_void=False, **kw).select_related("created_by", "location", "invoice__location")


@dataclass
class Mark:
    """What a page shows: not checked / checked / changed after checking."""
    check: Check | None = None
    changes: list = None

    @property
    def state(self):
        return "open" if self.check is None else "changed" if self.changes else "ok"


def mark_of(loc, day, kind) -> Mark:
    c = live(location=loc, day=day, kind=kind).first()
    return Mark(c, changes(c, figures_of(loc, kind, day)[day])) if c else Mark()


def invoice_mark(inv, check) -> Mark:
    return Mark(check, changes(check, invoice_figures(inv))) if check else Mark()


def _need(user):
    if not user.is_accountant:
        raise PermissionDenied


@transaction.atomic
def mark(request, loc, kind, *, day=None, inv=None):
    """«بررسی شد» (also again after a change: the older mark is kept, voided)."""
    _need(request.user)
    lock_location(loc)
    if inv is None and (kind not in DAY_KINDS or day is None or day > timezone.localdate()):
        raise BusinessError("این روز را نمی‌شود بررسی‌شده زد.")
    now = invoice_figures(inv) if inv is not None else figures_of(loc, kind, day)[day]
    old = live(invoice=inv) if inv is not None else live(location=loc, day=day, kind=kind)
    first = old.first()
    if first is not None:
        if not changed(first, now):
            return first                                       # a second tap
        old.update(is_void=True, voided_by=request.user, voided_at=timezone.now())
    c = Check.objects.create(kind=K.INVOICE if inv is not None else kind, location=loc, day=inv.invoice_date if inv is not None else day,
                             invoice=inv, figures=now, created_by=request.user)
    audit.log(request, "accountant.check", obj=c, location=loc, summary=f"بررسی شد: {_text(c)}")
    return c


@transaction.atomic
def unmark(request, check):
    _need(request.user)
    c = Check.objects.select_for_update(of=("self",)).select_related("location").get(pk=check.pk)
    if c.is_void:
        return c
    if c.created_by_id != request.user.pk:
        raise BusinessError("این علامت را شما نزده‌اید.")
    c.is_void, c.voided_by, c.voided_at = True, request.user, timezone.now()
    c.save(update_fields=["is_void", "voided_by", "voided_at"])
    audit.log(request, "accountant.uncheck", obj=c, location=c.location, summary=f"«بررسی شد» برداشته شد: {_text(c)}")
    return c


def _text(c):
    if c.invoice_id:
        return f"فاکتور مرکزی {format_amount(c.invoice.amount)} ریال، شعبه {c.location.name}، {jalali.format_date(c.day)}"
    return f"{c.get_kind_display()} شعبه {c.location.name}، {jalali.format_date(c.day)}"


# ------------------------------------------------------------------ the first check day

def start_day():
    from datetime import date

    from apps.core.models import AppSetting
    v = AppSetting.objects.filter(key=START_KEY).values_list("value", flat=True).first()
    return date.fromisoformat(v) if v else None


@transaction.atomic
def set_start(request, day):
    from apps.core.models import AppSetting
    _need(request.user)
    if day is None or day > timezone.localdate():
        raise BusinessError("تاریخ شروع بررسی را درست انتخاب کنید.")
    before = start_day()
    obj, _ = AppSetting.objects.update_or_create(key=START_KEY, defaults={"value": day.isoformat(), "updated_by": request.user})
    audit.log(request, "accountant.start", obj=obj, before={"day": before.isoformat() if before else None}, after={"day": day.isoformat()},
              summary=f"شروع بررسی {request.user.label}: {jalali.format_date(day)}")


# ------------------------------------------------------------------ the lists behind the dashboard

@dataclass
class DayRow:
    loc: object
    day: object
    marks: dict                      # kind → "open" / "ok" / "changed"

    @property
    def waits(self):
        return "open" in self.marks.values()

    @property
    def is_changed(self):
        return "changed" in self.marks.values()

    @property
    def listed(self):
        """THE ONE condition of the tile's number and of the list it opens."""
        return self.waits or self.is_changed


def days(loc, today=None) -> list:
    """The days of a branch from the first check day (at most WINDOW back) up to yesterday that have a cash report or an
    expense, or a mark: newest first. The dashboard counts exactly these rows."""
    today, start = today or timezone.localdate(), start_day()
    if start is None:
        return []
    first, last = max(start, today - timedelta(days=WINDOW)), today - timedelta(days=1)
    if first > last:
        return []
    span = (first, last)
    have = set(CashClosing.objects.filter(location=loc, is_void=False, business_date__range=span).values_list("business_date", flat=True))
    have |= set(Expense.objects.filter(location=loc, is_void=False, expense_date__range=span).values_list("expense_date", flat=True))
    marks = {}
    for c in live(location=loc, invoice__isnull=True, day__range=span):
        marks.setdefault(c.day, {})[c.kind] = c
    now = {}
    if marks:
        low, high = min(marks), max(marks)
        now = {k: figures_of(loc, k, low, high, only=set(marks)) for k in {k for m in marks.values() for k in m}}
    return [DayRow(loc, d, {k: "open" if k not in marks.get(d, {}) else "changed" if changed(marks[d][k], now[k][d]) else "ok"
                            for k in DAY_KINDS}) for d in sorted(have | set(marks), reverse=True)]


def central_open(today=None):
    """The confirmed central invoices from the first check day on without a mark."""
    from apps.central.models import CentralInvoice
    from apps.core.deleted import hide_deleted
    start = start_day()
    if start is None:
        return CentralInvoice.objects.none()
    done = Check.objects.filter(is_void=False, invoice__isnull=False).values("invoice")
    return (hide_deleted(CentralInvoice.objects).filter(is_void=False, status=CentralInvoice.Status.CONFIRMED,
                                                         invoice_date__gte=start).exclude(pk__in=done).select_related("location"))
