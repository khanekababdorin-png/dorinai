"""T-104 part 3e, T-107d (owner, D-123, D-129): the warnings BEFORE saving of the MONEY forms (core.prewarn — warn only,
never block, never change a figure). One function per kind of form; each returns a list of core.prewarn.Warn. The limits:
core.prewarn.LIMITS. The table of every warning: docs/DEVELOPER_GUIDE.md §13. Warehouse forms: apps/warehouse/prechecks.py.

Every function is called right AFTER the service saved, inside the same transaction (core.prewarn.saved): it reads the real
new figures from the one existing calculation, and an unconfirmed warning undoes the save. `exclude` = the record itself.
Hidden figures: a sentence never holds a figure the user may not see — a person's usual exit (owner only, D-123), the debt
of central to a supplier (owner, the central side, or a manager for the ticked ones, T-092b), the salary account of central
staff paid from a branch (who may open that person's page)."""
from apps.core import jalali, prewarn
from apps.core.money import format_amount
from apps.core.prewarn import LIMITS, Warn, against, rial


def _some(*warns):
    return [w for w in warns if w]


def _rial(n):
    return f"{format_amount(n)} ریال"


def balance(source, day, amount, what):
    """The money leaves a card that does not have it (only a card with an opening; the figure the card page shows)."""
    from .services import available_balance, current_opening
    if source is None or not amount or current_opening(source) is None:
        return None
    left = available_balance(source, day)
    if left < 0:
        return Warn("balance", f"این {what} ({_rial(amount)}) بیشتر از موجودی «{source.name}» ({_rial(left + amount)}) "
                               f"است؛ موجودی منفی می‌شود.", "amount",
                    ((f"این {what}", rial(amount)), (f"موجودی «{source.name}» در آن لحظه", rial(left + amount)),
                     ("بیشتر از موجودی", rial(-left))))
    return None


def _duplicate(location, day, source, amount, exclude):
    from apps.branch.services import likely_duplicate_expenses
    dups = likely_duplicate_expenses(location, day, source, amount, exclude_pk=exclude)
    if not dups:
        return None
    d = dups[0]
    return Warn("duplicate", f"احتمالاً این هزینه قبلاً ثبت شده است: «{d.description}» {_rial(d.amount)}، همان روز و همان "
                             f"کارت، ثبت {d.created_by.label if d.created_by else ''}.", "amount",
                (("این مبلغ", rial(amount)), ("ثبت قبلی", f"«{d.description}»، {rial(d.amount)}"),
                 ("ثبت‌کننده‌ی قبلی", d.created_by.label if d.created_by else "—")))


def expense(location, source, day, amount, category="", description="", exclude=None):
    """The usual of the same category in this branch; without a category, of the same description."""
    from apps.branch.models import Expense
    qs = Expense.objects.filter(location=location, is_void=False).exclude(pk=exclude)
    name = (category or description or "").strip()
    qs = qs.filter(category=category) if category else qs.filter(description=name)
    return _some(
        prewarn.far_from_usual(amount, prewarn.recent(qs, "expense_date"), what=f"مبلغ «{name}»") if name else None,
        _duplicate(location, day, source, amount, exclude), balance(source, day, amount, "هزینه"), prewarn.old_day(day))


def partner_exit(user, location, source, day, amount, title, exclude=None):
    from .models import SourceExit
    from . import exitshare
    hist = prewarn.recent(SourceExit.objects.filter(location=location, title=title, is_void=False).exclude(pk=exclude),
                          "exit_date")
    return _some(prewarn.far_from_usual(amount, hist, what="مبلغ این خروج", hidden=not exitshare.real(user)),
                 balance(source, day, amount, "خروج"), prewarn.old_day(day))


def _over(what, amount, label, before, over):
    """The facts of «more than the debt»: no debt before (or a credit) is said as such."""
    had = rial(before) if before > 0 else "بدهی نبود" + (f" ({rial(-before)} طلب)" if before < 0 else "")
    return (f"این {what}", rial(amount)), (label, had), ("بیشتر از بدهی", rial(over))


def supplier_side(acc, amount, what="پرداخت", sees=True):
    """A payment / return larger than our debt to the supplier (the ONE account calculation)."""
    from apps.parties.services import account
    if not sees or acc is None or not amount:
        return None
    after = account(acc).balance
    if after is None or after >= 0:
        return None
    before, name = after + amount, acc.counterparty.name
    facts = _over(what, amount, f"بدهی ما به «{name}» در آن لحظه", before, -after)
    if before > 0:
        return Warn("over_debt", f"این {what} ({_rial(amount)}) بیشتر از بدهی ما به «{name}» ({_rial(before)}) است.", "amount", facts)
    return Warn("over_debt", f"ما به «{name}» بدهی نداریم؛ با این {what} او {_rial(-after)} به ما بدهکار می‌شود.", "amount", facts)


def sees_debt(user, location, acc):
    """May this user see our debt to the supplier of `acc`? (branch account = everyone on that branch's page)."""
    from apps.parties.services import manager_central_debts
    return (not acc.is_central or user.is_owner or user.acts_central
            or acc.counterparty_id in manager_central_debts(user, location))


def _same_day(what, amount, old):
    who = getattr(old, "created_by", None)
    return (f"این {what}", rial(amount)), (f"{what} قبلی همان روز", rial(old.amount)), ("ثبت‌کننده‌ی قبلی", who.label if who else "—")


def supplier(user, location, source, day, amount, acc, exclude=None):
    """A payment to a supplier: from a card, on the branch's own account or on the central one."""
    from apps.parties.models import CounterpartyEntry
    dup = None
    if not acc.is_central:
        old = (CounterpartyEntry.objects.filter(account=acc, kind=CounterpartyEntry.Kind.PAYMENT, entry_date=day,
                                                amount=amount, is_void=False, soft=False).exclude(pk=exclude).first())
        dup = old and Warn("duplicate", f"همین روز یک پرداخت {_rial(amount)} به «{acc.counterparty.name}» ثبت شده است.", "amount",
                          _same_day("پرداخت", amount, old))
    return _some(supplier_side(acc, amount, sees=sees_debt(user, location, acc)), dup,
                 central_debt(location, amount) if acc.is_central else None,
                 balance(source, day, amount, "پرداخت"), prewarn.old_day(day))


def central_debt(location, amount, what="پرداخت"):
    """The branch pays / gives back more than it owes central (central.services.balance, shown on its own page)."""
    from apps.central.services import balance as central_balance
    after = central_balance(location).balance
    if not amount or after >= 0:
        return None
    before = after + amount
    facts = _over(what, amount, "بدهی شعبه به مرکزی در آن لحظه", before, -after)
    if before > 0:
        return Warn("over_debt", f"این {what} ({_rial(amount)}) بیشتر از بدهی شعبه به مرکزی ({_rial(before)}) است.", "amount", facts)
    return Warn("over_debt", f"شعبه به مرکزی بدهی ندارد؛ با این {what} طلب شعبه {_rial(-after)} می‌شود.", "amount", facts)


def central_payment(location, day, amount, expense=None):
    dup = None
    if expense is not None:
        dup = _duplicate(location, day, expense.payment_source, expense.amount, expense.pk)
    return _some(central_debt(location, amount), dup,
                 balance(expense.payment_source, day, amount, "پرداخت") if expense is not None else None, prewarn.old_day(day))


def central_invoice(location, inv, day, amount, ref=""):
    """An invoice between central and a branch, amount typed by hand (an item invoice: warehouse.prechecks)."""
    from apps.central.models import CentralInvoice
    qs = CentralInvoice.objects.filter(location=location, is_void=False).exclude(pk=inv.pk if inv else None)
    hist = prewarn.recent(qs.exclude(origin=CentralInvoice.Origin.ITEMS), "invoice_date")
    dup = qs.filter(invoice_date=day, amount=amount).first()
    ref = (ref or "").strip()
    same = qs.filter(external_ref=ref).first() if ref and dup is None else None
    return _some(prewarn.far_from_usual(amount, hist, what="مبلغ این فاکتور"),
                 dup and Warn("duplicate", f"همین روز یک فاکتور {_rial(amount)} برای این شعبه ثبت شده است.", "amount",
                             _same_day("فاکتور", amount, dup)),
                 same and Warn("duplicate", f"فاکتور شماره‌ی «{ref}» قبلاً برای این شعبه ثبت شده است ({_rial(same.amount)}، "
                                            f"{jalali.format_date(same.invoice_date)}).", "external_ref",
                              ((f"این فاکتور، شماره «{ref}»", rial(amount)),
                               ("فاکتور قبلی با همین شماره", f"{rial(same.amount)}، {jalali.format_date(same.invoice_date)}"))),
                 prewarn.old_day(day))


def central_return(location, ret):
    from apps.central.models import CentralReturn
    hist = prewarn.recent(CentralReturn.objects.filter(location=location, is_void=False).exclude(pk=ret.pk), "return_date")
    dup = CentralReturn.objects.filter(location=location, is_void=False, return_date=ret.return_date, amount=ret.amount,
                                       stock_item=ret.stock_item).exclude(pk=ret.pk).first()
    return _some(prewarn.far_from_usual(ret.amount, hist, what="مبلغ این برگشت"),
                 dup and Warn("duplicate", f"همین روز یک برگشت {_rial(ret.amount)} ثبت شده است.", "amount",
                             _same_day("برگشت", ret.amount, dup)),
                 central_debt(location, ret.amount, "برگشت"), prewarn.old_day(ret.return_date))


def supplier_invoice(acc, day, amount, exclude=None):
    """An invoice of a supplier: far from his usual one; the same document twice (T-075 rule: same day, within 10 %)."""
    from apps.parties import services as parties
    from apps.parties.models import CounterpartyEntry
    qs = CounterpartyEntry.objects.filter(account=acc, kind=CounterpartyEntry.Kind.INVOICE, is_void=False).exclude(pk=exclude)
    same = parties.similar_purchase_message(parties.similar_purchases(acc, day, amount, exclude_pk=exclude), day)
    return _some(prewarn.far_from_usual(amount, prewarn.recent(qs, "entry_date"), what="مبلغ این فاکتور"),
                 Warn("duplicate", same, "amount") if same else None, prewarn.old_day(day))


def staff(user, employee, rows, notes):
    """A staff payment: what the payment service itself says about the person's account (more than the payable salary, too
    little left after an advance) — before saving instead of after; the same payment twice; the card; an old day."""
    first, total = rows[0], sum(r.amount for r in rows)
    sees = user.can_view_location(employee.location)
    said = [n for n in notes if n.startswith(ALERT)]
    out = [Warn("staff", _before(n) if sees else "این پرداخت بیشتر از حقوق قابل پرداخت این شخص است، یا بعد از آن چیز کمی "
                                                 "از حقوقش می‌ماند.", "amount",
                (("این پرداخت", rial(total)),) + tuple(("حساب حقوق در آن لحظه", _before(x)) for x in ([n] if sees else said)))
           for n in (said if sees else said[:1])]
    return out + _some(_duplicate(first.location, first.expense_date, first.payment_source, first.amount, first.pk),
                       balance(first.payment_source, first.expense_date, total, "پرداخت"), prewarn.old_day(first.expense_date))


ALERT = "هشدار"


def _before(text):
    """The after-save sentence of a service, said before saving."""
    for cut in ("هشدار: ", " ذخیره شد.", " در دوره‌ی آزمایشی ثبت شد؛ بعد از آن چنین مساعده‌ای ثبت نمی‌شود."):
        text = text.replace(cut, "")
    return text


def real_balance(source, day, amount):
    """«موجودی واقعی» far from the computed one shown beside it."""
    from .services import computed_balance, current_opening
    if current_opening(source) is None:
        return []
    return _some(prewarn.far_from_one(amount, computed_balance(source, day), what=f"موجودی واقعی «{source.name}»",
                                      than="موجودی حقیقی"), prewarn.old_day(day))


def turned(before, now):
    """The debtor is the other side now («تسویه» is no side)."""
    return before != now and "settled" not in (before, now)


def opening(amount, before, turned=False):
    """A new opening far from the one it replaces, or on the other side (who owes whom)."""
    return _some(prewarn.far_from_one(amount, before, what="این مبلغ شروع", than="مبلغ شروع قبلی"),
                 turned and Warn("side", "طرف بدهکار با شروع قبلی فرق دارد؛ درست انتخاب شده؟", "direction"))


def salary(user, employee, before):
    """A salary far from the person's own one before; the first one: from the usual of the colleagues (no figure)."""
    from apps.personnel.models import Employee
    now, t = employee.monthly_salary, LIMITS["salary_times"]
    if now is None or now == before:
        return []
    if before:
        return _some(prewarn.far_from_one(now, before, what="حقوق ماهانه", field="monthly_salary", times=t, than="حقوق قبلی"))
    others = Employee.objects.filter(location=employee.location, is_active=True).exclude(pk=employee.pk)
    w = prewarn.usual(others.values_list("monthly_salary", flat=True))
    w = prewarn.far_from_one(now, w, what="حقوق ماهانه", field="monthly_salary", times=t, hidden=True,
                             than="حقوق معمول همین محل")
    return _some(w)


def new_person(user, employee):
    from apps.personnel.models import Employee
    twin = Employee.objects.filter(location=employee.location, first_name=employee.first_name,
                                   last_name=employee.last_name).exclude(pk=employee.pk).exists()
    return _some(twin and Warn("similar", f"کارمندی با نام «{employee.full_name}» از قبل هست.", "last_name")) \
        + salary(user, employee, None)


def adjustment(row):
    """«پاداش» / «جریمه» as large as a whole monthly salary, or the same one twice on one day."""
    from apps.personnel.models import SalaryAdjustment
    pay = row.employee.monthly_salary
    twin = SalaryAdjustment.objects.filter(employee=row.employee, kind=row.kind, day=row.day, amount=row.amount,
                                           is_void=False).exclude(pk=row.pk).exists()
    return _some(row.amount and pay and row.amount >= pay and Warn(
                     "amount_far", f"این {row.get_kind_display()} ({_rial(row.amount)}) از حقوق یک ماه او ({_rial(pay)}) کمتر "
                                   f"نیست؛ شاید یک صفر اضافه.", "amount",
                     against(f"این {row.get_kind_display()}", row.amount, "حقوق یک ماه او", pay)),
                 twin and Warn("duplicate", f"همین {row.get_kind_display()} برای همین روز ثبت شده است.", "amount"))


def receivable(r):
    from apps.branch.models import Receivable
    qs = Receivable.objects.filter(location=r.location, is_void=False).exclude(pk=r.pk)
    twin = qs.filter(customer_name=r.customer_name, amount=r.amount).exists()
    return _some(prewarn.far_from_usual(r.amount, prewarn.recent(qs, "created_on"), what="مبلغ این طلب"),
                 twin and Warn("duplicate", f"طلب {_rial(r.amount)} از «{r.customer_name}» قبلاً ثبت شده است.", "amount"))


# ------------------------------------------------------------------ cash report

def cash_state(location, day) -> dict:
    """{column: («کل صندوق», «کل فیش»)} of the day as the page shows it now (with the sales file)."""
    from apps.branch import cash
    out = {}
    for shift, c in cash._day_closings(location, day).items():
        t = cash.closing_view(c)[1]
        reg, over = t.get("total_register"), t.get("over_short")
        out[shift] = (reg, None if reg is None or over is None else reg - over)
    d = cash.day_total(location, day)
    if d.from_file and cash.FULL not in out and d.register is not None:      # lunch + dinner against the file
        out[cash.FULL] = (d.register, d.slips)
    return out


def cash_report(location, day, before):
    """«کل صندوق» far from «کل فیش» (typed, or of the sales file) in a column that changed; a first report of an old day."""
    from apps.branch.cash import COL_LABELS
    out = []
    for shift, (reg, slips) in sorted(cash_state(location, day).items()):
        if before.get(shift) == (reg, slips) or reg is None or not slips or slips < 0:
            continue
        if abs(reg - slips) * LIMITS["cash_part"] >= slips:
            facts = against(f"کل صندوق، {COL_LABELS[shift]}", reg, "کل فیش", slips)
            out.append(Warn("cash_far", f"{COL_LABELS[shift]}: «کل صندوق» ({_rial(reg)}) با «کل فیش» ({_rial(slips)}) خیلی فرق "
                                        f"دارد؛ شاید یک مبلغ جا مانده یا یک صفر اشتباه است.", "cash", facts))
    return out + _some(prewarn.old_day(day) if not before else None)


# ------------------------------------------------------------------ ✎ of any record

_MONEY = ("amount", "price", "salary", "cost", "value")


def record_edit(old, new, names, typed):
    """✎: a money figure far from the one it replaces; a date moved to an unusually old day."""
    import datetime
    out = []
    for n in names:
        a, b = getattr(old, n, None), typed.get(n, getattr(new, n, None))
        if a == b:
            continue
        label = str(new._meta.get_field(n).verbose_name).replace(" (ریال)", "")
        if type(a) is int and type(b) is int and any(m in n for m in _MONEY):
            out.append(prewarn.far_from_one(b, a, what=f"«{label}»", field=n,
                                            times=LIMITS["salary_times"] if "salary" in n else None))
        elif isinstance(b, datetime.date) and not isinstance(b, datetime.datetime):
            out.append(prewarn.old_day(b, field=n))
    return _some(*out)
