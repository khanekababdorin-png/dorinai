"""T-066 (owner, D-083): «حدس هوشمند» for a BIG surplus / shortage — a hint only. It never blocks, never changes a
stored figure and never saves anything (read-only advisor, CLAUDE.md §3).

When it runs: ONLY when the difference is above the owner-set threshold (below it: no hint at all) —
    card         its month-to-date «کسر / اضافه» (finance.services.card_month_to_date, D-072) above the card's allowance
                 (daily allowance × day of the month, D-073/D-074; the same rule as the card alert);
    cash report  the day's «کسر و اضافه» of the «جمع» column (branch.cash.day_total, «کل فیش» entered) above the branch's
                 «سقف کسری روزانه» of the cash (branch.services.shortage_threshold, D-065/D-074).
What it looks for: ONE entered amount whose likely typing mistake explains the difference —
    a missing / extra zero (also toman typed instead of rial = 10×), two neighbouring digits swapped, or (cash report)
    one row's lunch / dinner values swapped —
allowing for the NORMAL small difference of that card / cash learned from its own past days (the median of its daily
differences, e.g. POS fees). If no single amount explains it, or two different ones would, there is no hint.

Effect of correcting an entered amount `a` to `t` (the formulas of the ONE calculations, read-only):
    card  T = last real − (reference real + inflow − outflow)  →  real: T + (t − a); outflow: T + (t − a);
          inflow: T − (t − a)
    cash  کسر و اضافه = Σ sign(role) × amount  (pos / deposit / cash / وجه مانده / مرجوعی +, پرداختی وجه مانده and
          کل فیش −; D-047)  →  os + sign × (t − a)"""
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median

from apps.core import jalali
from apps.core.money import format_amount

MIN_AMOUNT = 1_000          # amounts below this are never suspected
TOL_FLOOR = 50_000          # rial: the smallest tolerance around the normal difference
HISTORY_DAYS = 30           # past daily differences used for «normal»


@dataclass
class Hint:
    text: str
    label: str
    wrong: int
    right: int | None
    residual: int
    kind: str               # "card" / "cash"
    location: object = None
    source: object = None
    day: date | None = None


def variants(a: int) -> set[int]:
    """Likely intended values of an entered amount: one zero inserted / removed anywhere (10× toman ↔ rial and an
    extra / missing zero) and two neighbouring different digits swapped. Never a leading zero."""
    s, out = str(abs(int(a))), set()
    for i in range(1, len(s) + 1):
        out.add(int(s[:i] + "0" + s[i:]))
    for i, ch in enumerate(s):
        if ch == "0":
            rest = s[:i] + s[i + 1:]
            if rest and rest[0] != "0":
                out.add(int(rest))
    for i in range(len(s) - 1):
        if s[i] != s[i + 1]:
            sw = s[:i] + s[i + 1] + s[i] + s[i + 2:]
            if sw[0] != "0":
                out.add(int(sw))
    out.discard(abs(int(a)))
    return out


def tolerance(diff: int, normal: int) -> int:
    return max(abs(normal), abs(diff) // 100, TOL_FLOOR)


def _normal(values) -> int:
    vals = [v for v in values if v is not None]
    return int(median(vals)) if len(vals) >= 3 else 0


def _search(diff, normal, entries):
    """entries: [(label, amount, sign)] where correcting amount a → t changes the difference by sign × (t − a).
    Returns (label, wrong, right, residual) when exactly ONE amount pair explains it, else None."""
    tol = tolerance(diff, normal)
    found = {}
    for label, a, sign in entries:
        if a is None or abs(a) < MIN_AMOUNT:
            continue
        for t in variants(a):
            residual = diff + sign * (t - abs(a))
            if abs(residual - normal) <= tol:
                found.setdefault((abs(a), t), []).append((label, residual))
    if len(found) != 1:
        return None
    (a, t), hits = next(iter(found.items()))
    labels = sorted({h[0] for h in hits})
    label = labels[0] if len(labels) == 1 else f"یکی از ردیف‌های {format_amount(a)} ریالی"
    return label, a, t, hits[0][1]


def _text(label, wrong, right, residual, what):
    return (f"احتمالاً «{label}» را {format_amount(wrong)} ریال وارد کرده‌اید، نه {format_amount(right)} ریال. "
            f"با اصلاح آن، اختلاف {format_amount(residual)} ریال می‌ماند که در حد معمول این {what} است.")


# ------------------------------------------------------------------ cards

def _card_daily_diffs(source, day, ledger=None):
    """The card's past daily differences (real − (previous real + movements)), newest HISTORY_DAYS, from the ONE
    balance calculation (finance.services.computed_balance). Days before the current opening never count."""
    from .services import SourceLedger
    ledger = ledger or SourceLedger(source)  # T-071: one read of the card's records (was: one per day)
    op = ledger.opening_obj
    live = source.real_balances.filter(superseded_at__isnull=True, day__lte=day)
    if op is not None:
        live = live.filter(day__gte=op.start_date)
    reals = list(live.order_by("-day").values_list("day", "amount")[:HISTORY_DAYS + 1])[::-1]
    c = ledger.computed
    return [r - (pr + c(d) - c(pd)) for (pd, pr), (d, r) in zip(reals, reals[1:])]


def card_guess(source, day, ledger=None, user=None) -> Hint | None:
    from apps.branch.models import CashClosingValue, Expense
    from apps.branch.services import covered_split_q
    from apps.parties.models import CounterpartyEntry
    from .models import SourceExit
    from .services import SourceLedger, can_see_exit, card_month_to_date, card_shortage_applies
    if not card_shortage_applies(source):           # T-061 (D-077): the cash source = the cash report's guess
        return None
    ledger = ledger or SourceLedger(source)         # T-071: one read for the strip cell and the past differences
    cell = card_month_to_date(source, day, ledger)
    if cell.total is None or abs(cell.total) <= (cell.allowed or 0):
        return None                                 # below the owner's threshold: no hint at all
    start = jalali.month_start(day)
    op = ledger.opening_obj
    if op is not None and op.start_date > start:
        start = op.start_date
    normal = _normal(_card_daily_diffs(source, day, ledger)) * cell.counted
    entries = []
    for v in (CashClosingValue.objects.filter(field__source=source, closing__location=source.location_id,
                                              closing__business_date__gte=start, closing__business_date__lte=day)
              .exclude(covered_split_q()).exclude(amount=0).select_related("field", "closing")):
        entries.append((f"{v.field.label} — {v.closing.get_shift_display()} {jalali.format_date(v.closing.business_date)}",
                        v.amount, -1))
    for e in Expense.objects.filter(payment_source=source, is_void=False, expense_date__gte=start, expense_date__lte=day):
        entries.append((f"هزینه «{e.description}» {jalali.format_date(e.expense_date)}", e.amount, +1))
    for x in SourceExit.objects.filter(source=source, is_void=False, exit_date__gte=start, exit_date__lte=day):
        if user is not None and not can_see_exit(user, x.title):     # T-074 (D-093): never name a hidden exit
            continue
        entries.append((f"خروج {x.get_title_display()} {jalali.format_date(x.exit_date)}", x.amount, +1))
    for p in (CounterpartyEntry.objects.filter(payment_source=source, is_void=False, kind="payment",
                                               entry_date__gte=start, entry_date__lte=day).select_related("counterparty")):
        entries.append((f"پرداخت به «{p.counterparty.name}» {jalali.format_date(p.entry_date)}", p.amount, +1))
    last = (source.real_balances.filter(superseded_at__isnull=True, day__gte=start, day__lte=day)
            .order_by("-day").first())
    if last is not None:
        entries.append((f"موجودی واقعی {jalali.format_date(last.day)}", last.amount, +1))
    hit = _search(cell.total, normal, entries)
    if hit is None:
        return None
    label, a, t, residual = hit
    return Hint(text=_text(label, a, t, residual, "کارت"), label=label, wrong=a, right=t, residual=residual,
                kind="card", location=source.location, source=source, day=day)


# ------------------------------------------------------------------ cash report

SIGN = {"pos": 1, "deposit": 1, "cash": 1, "receivable_created": 1, "returned": 1,
        "receivable_paid": -1, "total_slips": -1}


def _cash_entries(closing, col_label):
    """[(label, amount, sign, field code)] of one saved report: typed amounts only (never calculated ones)."""
    from apps.branch import services as bs
    from apps.branch.models import CashFieldDef
    K = CashFieldDef.Kind
    fields = bs.closing_fields_for(closing)
    by_code = {f.code: f for f in fields}
    out = []
    for v in closing.values.select_related("field"):
        f = by_code.get(v.field.code)
        if f is not None and f.kind == K.MANUAL and f.role in SIGN and v.amount:
            out.append((f"{f.label} — {col_label}", v.amount, SIGN[f.role], f.code))
    person_role = next((f.role for f in fields if f.kind == K.PERSON_LINES), None)
    if person_role in SIGN:
        for l in bs.current_person_lines(closing):
            if l.amount:
                name = getattr(l.person, "pos_label", "") or str(l.person)
                out.append((f"{name} — {col_label}", l.amount, SIGN[person_role], f"p{l.person_id}"))
    for r in closing.receivables_created.filter(is_void=False):
        out.append((f"وجه مانده «{r.customer_label}» — {col_label}", r.amount, 1, f"rc{r.pk}"))
    for p in closing.receivable_payments.filter(is_void=False).select_related("receivable"):
        out.append((f"پرداختی وجه مانده «{p.receivable.customer_label}» — {col_label}", p.amount, -1, f"rp{p.pk}"))
    return out


def cash_guess(location, day, window=None) -> Hint | None:
    from apps.branch import services as bs
    from apps.branch.cash import COL_LABELS, FULL, SPLIT, CashWindow, _day_closings, day_total
    first = day - timedelta(days=HISTORY_DAYS * 2)        # T-071: the days read once (or the page's window)
    w = window if window is not None and window.covers(first, day) else CashWindow(location, first, day)
    t = day_total(location, day, w)
    if not t.has_report or t.over_short is None or not t.slips:
        return None
    closings = _day_closings(location, day)
    if any(bs.current_overrides(c) for c in closings.values()):
        return None                                  # the owner set figures by hand: never second-guessed
    limit = bs.shortage_threshold(location)
    past = []
    for i in range(1, HISTORY_DAYS * 2 + 1):
        p = day_total(location, day - timedelta(days=i), w)
        if p.over_short is not None and p.slips:
            past.append(p.over_short)
        if len(past) >= HISTORY_DAYS:
            break
    normal = _normal(past)
    parts = [closings[FULL]] if FULL in closings else [closings[s] for s in SPLIT if s in closings]
    if abs(t.over_short) > limit:
        entries = [e[:3] for c in parts for e in _cash_entries(c, COL_LABELS[c.shift])]
        hit = _search(t.over_short, normal, entries)
        if hit is None:
            return None
        label, a, right, residual = hit
        return Hint(text=_text(label, a, right, residual, "صندوق"), label=label, wrong=a, right=right,
                    residual=residual, kind="cash", location=location, day=day)
    # lunch / dinner swap: the day total is normal, but each shift is far off in opposite directions
    if FULL in closings or not all(s in closings for s in SPLIT):
        return None
    first, second = closings[SPLIT[0]], closings[SPLIT[1]]
    os1, os2 = bs.closing_figures(first)[1]["over_short"], bs.closing_figures(second)[1]["over_short"]
    if os1 is None or os2 is None or max(abs(os1), abs(os2)) <= limit:
        return None
    half = normal // 2
    a1 = {e[3]: e for e in _cash_entries(first, COL_LABELS[first.shift])}
    a2 = {e[3]: e for e in _cash_entries(second, COL_LABELS[second.shift])}
    found = []
    for code in set(a1) & set(a2):
        (l1, v1, s, _), (_, v2, _, _) = a1[code], a2[code]
        if v1 == v2:
            continue
        n1, n2 = os1 + s * (v2 - v1), os2 + s * (v1 - v2)
        if abs(n1 - half) <= tolerance(os1, half) and abs(n2 - half) <= tolerance(os2, half):
            found.append((l1.rsplit(" — ", 1)[0], v1, v2, n1 + n2))
    if len(found) != 1:
        return None
    label, v1, v2, residual = found[0]
    text = (f"احتمالاً «{label}» ناهار و شام جابه‌جا وارد شده است (ناهار {format_amount(v1)}، شام "
            f"{format_amount(v2)} ریال). با جابه‌جا کردن، کسر و اضافه‌ی هر شیفت در حد معمول می‌شود.")
    return Hint(text=text, label=label, wrong=v1, right=v2, residual=residual, kind="cash", location=location, day=day)


# ------------------------------------------------------------------ lists for the dashboards

def branch_hints(location, day, ledgers=None, window=None) -> list[Hint]:
    """Every hint of one branch on `day`: the cash report, then each card. Read only.
    T-071: `ledgers` = finance.services.ledgers_for(...) already read for the page (else each card reads its own)."""
    from .cards import card_sources
    out = []
    h = cash_guess(location, day, window)
    if h is not None:
        out.append(h)
    for s in card_sources(location):
        h = card_guess(s, day, (ledgers or {}).get(s.pk))
        if h is not None:
            out.append(h)
    return out
