"""T-104 part 3e (owner, D-123): the warnings BEFORE saving of the card page's money forms (core.prewarn — warn only,
never block, never change a figure). One function per form; each returns a list of core.prewarn.Warn.

* expense ....... amount far from the usual of the same category in this branch; probable duplicate (same branch, day,
                  card and amount — the T-036 rule, moved here: ONE warning); more than the card's balance; an
                  unusually old day.
* exit .......... amount far from the usual of the same person in this branch (for everyone but the owner WITHOUT the
                  figures: real exit amounts of persons are the owner's only, D-123); more than the card's balance;
                  an unusually old day.
* supplier ...... more than the card's balance; an unusually old day.
The balance check uses the same figure the card page shows (available_balance), only for a card with an opening."""
from apps.core import prewarn
from apps.core.money import format_amount
from apps.core.prewarn import Warn


def _balance(source, day, amount, what):
    from .services import available_balance, current_opening
    if source is None or amount is None or current_opening(source) is None:
        return None
    bal = available_balance(source, day)
    if bal - amount < 0:
        return Warn("balance", f"این {what} ({format_amount(amount)} ریال) بیشتر از موجودی «{source.name}» "
                               f"({format_amount(bal)} ریال) است؛ موجودی منفی می‌شود.", "amount")
    return None


def expense(user, location, source, day, amount, category=""):
    from apps.branch.models import Expense
    from apps.branch.services import likely_duplicate_expenses
    out = []
    if category:
        hist = prewarn.recent(Expense.objects.filter(location=location, category=category, is_void=False),
                              "expense_date", today=None)
        out.append(prewarn.far_from_usual(amount, hist, what=f"مبلغ «{category}»"))
    dups = likely_duplicate_expenses(location, day, source, amount)
    if dups:
        d = dups[0]
        out.append(Warn("duplicate", f"احتمالاً این هزینه قبلاً ثبت شده است: «{d.description}» {format_amount(d.amount)} "
                                     f"ریال، همان روز و همان کارت، ثبت {d.created_by.label if d.created_by else ''}.",
                        "amount"))
    out.append(_balance(source, day, amount, "هزینه"))
    out.append(prewarn.old_day(day))
    return [w for w in out if w]


def partner_exit(user, location, source, day, amount, title):
    from .models import SourceExit
    from . import exitshare
    out = []
    hist = prewarn.recent(SourceExit.objects.filter(location=location, title=title, is_void=False), "exit_date")
    out.append(prewarn.far_from_usual(amount, hist, what="مبلغ این خروج", hidden=not exitshare.real(user)))
    out.append(_balance(source, day, amount, "خروج"))
    out.append(prewarn.old_day(day))
    return [w for w in out if w]


def supplier(user, location, source, day, amount):
    return [w for w in (_balance(source, day, amount, "پرداخت"), prewarn.old_day(day)) if w]
