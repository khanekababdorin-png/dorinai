"""T-105 (owner, D-121): the app finds the SALES DATE of a sales file itself — managers never enter it. One shared
function for all three branches: `decide(loc, clues)`. READ ONLY towards cash: it never changes a cash report, a sales
figure or a debt; it only says which night a file belongs to.

Evidence, strongest first
1. MAIN PROOF (owner's idea): the file's sales total (Σ «جمع کل» of its rows, the same `total` as the reader: with
   discount, service, tax at zero and the staff rows at zero it equals «کل فیش») against «کل فیش» of the branch's cash
   reports (role TOTAL_SLIPS, all shifts of one working day — branch.cash.day_total(...).slips).
   * an EXACT match with ONE free day sets the date by itself, even against 2 and 3; a group of files is matched
     together, each day used once;
   * a «کل فیش» that came from a file (T-107c: read live, DayTotal.from_file) is never proof (circular): only the typed
     figure (DayTotal.typed_slips) is compared;
   * a small difference (≤ SMALL) is never called exact: the nearest day and the difference are shown to the owner only;
   * no typed «کل فیش»: the money really collected that day (= «کل صندوق», the figure of the shortage formula
     کسر و اضافه = کل صندوق − کل فیش) — never exact; it decides only when ONE day is clearly the nearest AND the
     invoice numbers or the time agree. Never a day just because a shortage looks smaller.
2. TIME (rules a, b): a working day runs until 12:00 noon of the next day (Asia/Tehran). The date + time in the file
   name (the Sepidz export moment «… 1405_10_04 19_08», «14051003 - 2215») or else the upload time. A date WITHOUT a
   time in the name (written by a person, «shahin-1405-10-02») is that night.
3. INVOICE NUMBERS (rule c, layout «لیست اقلام فاکتور ها» only): they rise from night to night, so the file must fit
   between the neighbouring nights of the branch.
A file that the evidence does not prove is HELD (kept, no stock effect) and shown to the owner only («منتظر شما»).
"""
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from django.utils import timezone

from apps.core import jalali
from apps.core.money import format_amount
from .models import Kind, Layout, SalesFile, SalesRow

NOON = time(12, 0)
WINDOW = 45                   # days before the time clue that a file may belong to
SMALL = 0.05                  # «small difference» against «کل فیش»: at most 5 % of the file total
CLEAR_MAX = 0.15              # collected money: the nearest day at most 15 % away …
CLEAR_GAP = 0.03              # … and the second nearest clearly farther (≥ 2 × nearest + 3 % of the total)

_STAMP = re.compile(r"(?<!\d)(1[34]\d\d)[_-]?(\d\d)[_-]?(\d\d)\s*[ _T-]+\s*(\d\d)[_:.-]?(\d\d)(?![_-]?\d)")


# ------------------------------------------------------------------ rule a, b

def working_day(moment) -> date:
    """Rule a: the working day of a moment (aware → Asia/Tehran; naive = already Tehran time). Before 12:00 noon it is
    still the night before."""
    if timezone.is_aware(moment):
        moment = timezone.localtime(moment)
    return moment.date() - timedelta(days=1) if moment.time() < NOON else moment.date()


def name_clues(filename):
    """Rule b: (night written in the name without a time, working day of the export moment in the name, month start
    when the name is a whole month). Each may be None."""
    from .sepidz import guess_period
    text = jalali.to_ascii_digits(filename or "").rsplit(".", 1)[0]
    stamp_day = None
    for m in _STAMP.finditer(text):
        y, mo, d, hh, mm = (int(x) for x in m.groups())
        if hh > 23 or mm > 59:
            continue
        try:
            day = jalali.parse(f"{y}/{mo}/{d}")
        except ValueError:
            continue
        stamp_day = working_day(datetime.combine(day, time(hh, mm)))
        text = text[:m.start()] + " " + text[m.end():]
        break
    kind, start = guess_period(text + ".xlsx")
    return (start if kind == Kind.DAY else None), stamp_day, (start if kind == Kind.MONTH else None)


# ------------------------------------------------------------------ what one file brings

@dataclass
class Clue:
    key: object                       # a draft pk or a file pk
    kind: str = Kind.DAY
    total: int | None = None          # None: the short layout has no money
    layout: str = ""
    inv: tuple | None = None          # (lowest, highest) invoice number, layout INVOICE only
    named: date | None = None
    stamp_day: date | None = None
    upload_day: date | None = None
    month: date | None = None
    hint: date | None = None
    split: bool = False               # the name has a night AND an export moment on another working day

    def __hash__(self):
        return hash(self.key)


@dataclass
class Verdict:
    day: date | None
    kind: str = Kind.DAY
    held: bool = False
    note: str = ""
    suggest: dict = field(default_factory=dict)
    replace: SalesFile | None = None


def inv_range(numbers):
    nums = sorted({int(n) for n in numbers if str(n).isdigit()})
    return (nums[0], nums[-1]) if nums else None


def clue_for(key, *, original_name, uploaded_at, layout, total, invoices, has_money=True) -> Clue:
    named, stamp_day, month = name_clues(original_name)
    c = Clue(key=key, layout=layout, total=total if has_money else None, named=named, stamp_day=stamp_day,
             upload_day=working_day(uploaded_at), month=month,
             inv=inv_range(invoices) if layout == Layout.INVOICE else None)
    if month and not named and not stamp_day:
        c.kind = Kind.MONTH
    c.hint = stamp_day or named or c.upload_day
    c.split = bool(named and stamp_day and named != stamp_day)
    return c


def clue_of_file(s: SalesFile) -> Clue:
    from .sepidz import has_money
    nos = SalesRow.objects.filter(file=s).values_list("invoice_no", flat=True).distinct() if s.layout == Layout.INVOICE else ()
    return clue_for(s.pk, original_name=s.original_name, uploaded_at=s.created_at, layout=s.layout, total=s.total,
                    invoices=list(nos), has_money=has_money(s.layout))


# ------------------------------------------------------------------ the cash side (read only)

@dataclass
class CashDay:
    slips: int | None = None          # typed «کل فیش» of the whole day (None: not entered, partial, or from a file)
    register: int | None = None       # «کل صندوق» of the whole day (money really collected)
    from_file: bool = False


def cash_days(loc, first, last) -> dict:
    """{day: CashDay} of the complete live cash reports of one branch (both shifts or «کل شیفت»). Uses the same
    figures as the cash report (branch.cash.day_total) — nothing is computed twice, nothing is written."""
    from apps.branch import cash
    from apps.branch.models import CashClosingValue, CashFieldDef
    w = cash.CashWindow(loc, first, last)
    file_days = set(CashClosingValue.objects.filter(
        closing__location=loc, closing__business_date__range=(first, last), closing__is_void=False,
        field__role=CashFieldDef.Role.TOTAL_SLIPS, origin="file").values_list("closing__business_date", flat=True))
    out, d = {}, first
    while d <= last:
        t = cash.day_total(loc, d, w)
        if t.has_report and t.complete:
            # T-107c: `typed_slips` — a «کل فیش» read from a file is never proof of a file's own date
            # T-107d: nor is the figure of ONE shift only (the file is the whole night)
            out[d] = CashDay(slips=(t.typed_slips or None) if d not in file_days and not t.one_shift else None, register=t.register,
                             from_file=d in file_days)
        d += timedelta(days=1)
    return out


# ------------------------------------------------------------------ the sales side

@dataclass
class Taken:
    file: SalesFile
    inv: tuple | None
    upload_day: date


def taken_days(loc, first, last, skip=()) -> dict:
    """{night: Taken} of the counted night files of the branch (live, not waiting for the owner)."""
    files = list(SalesFile.objects.filter(location=loc, kind=Kind.DAY, is_live=True, held=False,
                                          period_start__range=(first, last)).exclude(pk__in=list(skip)))
    nos = {}
    for fid, no in (SalesRow.objects.filter(file__in=[f for f in files if f.layout == Layout.INVOICE])
                    .values_list("file_id", "invoice_no").distinct()):
        nos.setdefault(fid, []).append(no)
    return {f.period_start: Taken(f, inv_range(nos.get(f.pk, ())), working_day(f.created_at)) for f in files}


def _fa(d):
    return jalali.format_date(d, with_weekday=True)


def _money(n):
    return f"{format_amount(abs(n))} ریال"


class _Board:
    """The nights of one branch while a group of files is placed: taken nights + nights given in this run."""

    def __init__(self, loc, clues, skip, today):
        self.today = today
        hints = [c.hint for c in clues if c.hint] or [today]
        self.first = min(hints) - timedelta(days=WINDOW)
        self.last = min(today, max(hints) + timedelta(days=3))
        self.cash = cash_days(loc, self.first, self.last)
        self.taken = taken_days(loc, self.first - timedelta(days=60), self.last + timedelta(days=60), skip)
        self.given = {}                                         # night → clue

    def days(self):
        d = self.first
        while d <= self.last:
            yield d
            d += timedelta(days=1)

    def free(self, d):
        return d <= self.today and d not in self.taken and d not in self.given

    def corrected(self, d, c):
        """A clearly corrected re-upload of the same night: the night's file came in on the same working day, or their
        invoice numbers overlap."""
        t = self.taken.get(d)
        if t is None or d in self.given:
            return False
        if t.upload_day == c.upload_day and c.hint == d:
            return True
        return bool(t.inv and c.inv and max(t.inv[0], c.inv[0]) <= min(t.inv[1], c.inv[1]))

    def usable(self, d, c):
        return self.free(d) or self.corrected(d, c)

    def fits(self, c, d):
        """Rule c: the invoice numbers fit between the neighbouring nights (None = cannot be checked)."""
        if not c.inv:
            return None
        nights = {k: t.inv for k, t in self.taken.items() if t.inv and k != d}
        nights.update({k: g.inv for k, g in self.given.items() if g.inv and g is not c})
        before = [v for k, v in nights.items() if k < d]
        after = [v for k, v in nights.items() if k > d]
        lo_ok = not before or max(v[1] for v in before) < c.inv[0]
        hi_ok = not after or c.inv[1] < min(v[0] for v in after)
        return lo_ok and hi_ok

    def invoice_proof(self, c):
        """The ONE free night the invoice numbers allow, or None."""
        if not c.inv:
            return None
        ok = [d for d in self.days() if self.free(d) and self.fits(c, d)]
        return ok[0] if len(ok) == 1 else None


def decide(loc, clues, skip=(), today=None) -> dict:
    """{clue.key: Verdict} for a group of files of ONE branch (uploaded together, or one file on a recheck).
    `skip` = file ids that are not «taken» (the file being checked itself)."""
    today = today or timezone.localdate()
    out = {}
    days = []
    for c in clues:
        if c.kind == Kind.MONTH:
            out[c.key] = Verdict(c.month, Kind.MONTH, note="نام فایل یک ماه کامل را نشان می‌دهد.")
        else:
            c.hint = min(c.hint or today, today)
            days.append(c)
    if not days:
        return out
    b = _Board(loc, days, skip, today)

    # 1) MAIN PROOF: exact «کل فیش» (typed by a person), each night once
    exact = {c: [d for d, x in b.cash.items() if x.slips is not None and c.total is not None and x.slips == c.total]
             for c in days}
    open_ = [c for c in days if exact[c]]

    def cands(c):
        cs = [d for d in exact[c] if b.usable(d, c)]
        if len(cs) > 1 and c.inv:                            # two nights with the same total: rule c decides
            cs = [d for d in cs if b.fits(c, d)] or cs
        return cs

    changed = True
    while changed:
        changed = False
        now = {c: cands(c) for c in open_}
        for c in open_:
            cs = now[c]
            if len(cs) == 1 and not any(o is not c and now[o] == cs for o in open_):   # two equal files: no
                d = cs[0]
                out[c.key] = Verdict(d, note=f"جمع فایل دقیقاً برابر «کل فیش» {_fa(d)} است.",
                                     replace=b.taken[d].file if d in b.taken else None)
                b.given[d] = c
                open_.remove(c)
                changed = True
                break
    for c in open_:                                           # equal totals on two nights, or two equal files
        cs = cands(c)
        if cs:
            out[c.key] = Verdict(c.hint, held=True, note="جمع فایل با «کل فیش» چند روز برابر است و شماره فاکتورها هم "
                                                          "روز را معلوم نمی‌کند.",
                                 suggest={"day": str(cs[0]), "days": [[str(d), 0] for d in cs[:3]]})

    # 2) the rest: time (a, b) + invoice numbers (c) + collected money / small difference
    rest = sorted([c for c in days if c.key not in out], key=lambda c: (c.inv or (0, 0), c.hint, str(c.key)))
    same_hint = {}
    for c in rest:
        same_hint.setdefault(c.hint, []).append(c)
    _batch_by_invoices(b, same_hint)
    for c in rest:
        if c.key in out:
            continue
        out[c.key] = _one(b, c, same_hint, out)
    return out


def _batch_by_invoices(b, same_hint):
    """Several nights uploaded together (one working day for all): when the free nights between the last counted night
    before them and that working day are exactly as many as the files, and the invoice numbers put the files in that
    order between the neighbours, each file gets its night."""
    for hint, group in same_hint.items():
        if len(group) < 2 or not all(c.inv for c in group):
            continue
        before = [d for d in b.taken if d <= hint]
        start = (max(before) + timedelta(days=1)) if before else None
        if start is None:
            continue
        nights = [start + timedelta(days=i) for i in range((hint - start).days + 1)]
        if len(nights) != len(group) or not all(b.free(d) for d in nights):
            continue
        order = sorted(group, key=lambda c: c.inv)
        if any(order[i].inv[1] >= order[i + 1].inv[0] for i in range(len(order) - 1)):
            continue
        for c, d in zip(order, nights):
            b.given[d] = c
        if all(b.fits(c, d) for c, d in zip(order, nights)):
            for c, d in zip(order, nights):
                c.batch_day = d
        else:
            for d in nights:
                b.given.pop(d, None)


def _one(b, c, same_hint, out) -> Verdict:
    total = c.total
    notes, why_not = [], []
    # small difference against a typed «کل فیش» (never exact)
    typed = sorted(((abs(total - x.slips), d, total - x.slips) for d, x in b.cash.items()
                    if x.slips is not None and total is not None and b.usable(d, c)), key=lambda t: (t[0], t[1]))
    small = typed[0] if typed and typed[0][0] <= SMALL * total else None
    # collected money (no typed «کل فیش»)
    coll = sorted(((abs(total - x.register), d, total - x.register) for d, x in b.cash.items()
                   if x.slips is None and x.register is not None and total and b.usable(d, c)), key=lambda t: (t[0], t[1]))
    clear = None
    if coll and coll[0][0] <= CLEAR_MAX * total:
        if len(coll) == 1 or coll[1][0] >= 2 * coll[0][0] + CLEAR_GAP * total:
            clear = coll[0]
    suggest_days = ([[str(small[1]), small[2]]] if small else []) + [[str(d), diff] for _, d, diff in coll[:2]]

    batch_day = getattr(c, "batch_day", None)
    if batch_day:
        b.given.pop(batch_day, None)
    d = batch_day or c.hint
    how = ("شماره فاکتورهای چند شب که با هم آمد" if batch_day else
           "ساعت خروجی سپیدز در نام فایل" if c.stamp_day else "تاریخ نوشته‌شده در نام فایل" if c.named
           else "زمان بارگذاری")
    # contradictions of the time clue
    if c.split:
        why_not.append(f"نام فایل دو تاریخ دارد ({_fa(c.named)} و خروجی {_fa(c.stamp_day)}).")
    if not batch_day and len(same_hint.get(c.hint, ())) > 1:
        why_not.append("چند فایل با هم برای یک روز کاری آمده است.")
    if b.fits(c, d) is False:
        why_not.append("شماره فاکتورها با شب‌های کناری جور نیست.")
    x = b.cash.get(d)
    if x and x.slips is not None and total is not None and x.slips != total and not (small and small[1] == d):
        why_not.append(f"«کل فیش» آن روز {_money(x.slips)} است و جمع فایل {_money(total)}.")
    if x and x.slips is None and x.register is not None and total and not (clear and clear[1] == d):
        why_not.append("«کل فیش» آن روز تایپ نشده و پول دریافتی آن روز به‌روشنی نزدیک‌ترین نیست.")
    if small and small[1] != d:
        why_not.append(f"نزدیک‌ترین «کل فیش» مال {_fa(small[1])} است.")
    if clear and clear[1] != d:
        why_not.append(f"پول دریافتی {_fa(clear[1])} به جمع فایل نزدیک‌تر است.")
    replace = None
    if not b.free(d):
        if b.corrected(d, c):
            replace = b.taken[d].file
        else:
            why_not.append(f"برای {_fa(d)} فایل دیگری با فروش متفاوت ثبت شده است.")
    if not why_not:
        notes.append(f"از {how}: {_fa(d)}.")
        if small and small[1] == d:
            notes.append(f"اختلاف با «کل فیش» {_money(small[2])}.")
        if clear and clear[1] == d:
            notes.append(f"پول دریافتی آن روز نزدیک است (اختلاف {_money(clear[2])}).")
        b.given[d] = c
        return Verdict(d, note=" ".join(notes), replace=replace, suggest={"days": suggest_days} if suggest_days else {})
    # the invoice numbers alone may still prove one free night
    proof = b.invoice_proof(c)
    if proof and not (small and small[1] != proof) and not (clear and clear[1] != proof):
        b.given[proof] = c
        return Verdict(proof, note=f"شماره فاکتورها فقط با {_fa(proof)} جور است. ({' '.join(why_not)})")
    # collected money clearly nearest AND the time or the invoice numbers agree (never only a smaller shortage)
    if clear and not small and b.free(clear[1]) and (clear[1] == c.hint and not c.split or b.fits(c, clear[1]) is True):
        b.given[clear[1]] = c
        agree = "ساعت" if clear[1] == c.hint else "شماره فاکتورها"
        return Verdict(clear[1], note=f"پول دریافتی {_fa(clear[1])} به‌روشنی نزدیک‌ترین است (اختلاف "
                                      f"{_money(clear[2])}) و {agree} هم می‌خواند.", suggest={"days": suggest_days})
    best = small[1] if small else clear[1] if clear else (proof or d)
    if not suggest_days and best:
        suggest_days = [[str(best), None]]
    return Verdict(best, held=True, note=" ".join(why_not), suggest={"day": str(best), "days": suggest_days})
