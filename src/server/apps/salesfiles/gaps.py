"""T-110 part B (owner, D-116 / D-130) — missing invoice numbers of a night's sales file.

* `find` is THE ONE rule for a missing number (also «تحلیل فروش» uses it): between the first and the last number of one
  night. A number that is not whole, or a jump of more than MAX_JUMP, is not listed: `broken` («شماره‌ها پیوسته نیست»).
* Nights: only a COUNTED night file (live, not held) of the layout with invoice numbers. A row without a number is skipped.
* An answer has an effect only while its number is still missing in the file it counts for (`in_force`), decided on every
  read: the file it was given for while that one is counted (also with another date), else the counted file of the same
  night. So an answer counts at most once, and replacing, voiding, restoring or re-dating a file needs no write.
* «پخته و برگشت خورد» = dish + count; `cooked` is added to the dishes of that night in warehouse.use.moves (the dish
  analysis). The stock page shows only the night's total, as before: no amount of the analysis is shown or logged here."""
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import audit, jalali
from .models import GapAnswer, GapDish, Kind, Layout, SalesFile, SalesRow

MAX_JUMP = 200
_LATIN = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def parse_count(raw):
    """A typed count («۲», «۰٫۵») or None."""
    text = str(raw or "").strip().translate(_LATIN).replace("٫", ".").replace("/", ".")
    if not re.fullmatch(r"\d{1,4}(\.\d{1,2})?", text):
        return None
    return Decimal(text)


@dataclass
class Gaps:
    first: int | None = None
    last: int | None = None
    missing: list = field(default_factory=list)
    broken: bool = False

    @property
    def missing_set(self):
        return set(self.missing)


def find(numbers) -> Gaps:
    """The missing numbers of ONE night from its invoice numbers (text or number)."""
    out, seen = Gaps(), set()
    for raw in numbers:
        text = str(raw if raw is not None else "").strip().translate(_LATIN)
        if not text:
            continue
        if text.isascii() and text.isdigit() and len(text) < 18:
            seen.add(int(text))
        else:
            out.broken = True
    if not seen:
        return out
    order = sorted(seen)
    out.first, out.last = order[0], order[-1]
    for a, b in zip(order, order[1:]):
        if b - a > MAX_JUMP:
            out.broken = True
        else:
            out.missing.extend(range(a + 1, b))
    return out


def night_files(loc=None, first=None, last=None):
    """The counted night files that have invoice numbers."""
    from .services import live_files
    qs = live_files(loc).filter(kind=Kind.DAY, layout=Layout.INVOICE)
    return qs.filter(period_start__range=(first, last)) if first is not None else qs


def of_files(files) -> dict:
    """{file id: Gaps} with one query for all of them."""
    ids = [f.pk for f in files]
    numbers = defaultdict(list)
    for pk, no in SalesRow.objects.filter(file__in=ids).order_by().values_list("file_id", "invoice_no").distinct():
        numbers[pk].append(no)
    return {pk: find(numbers[pk]) for pk in ids}


def in_force(files, gaps=None) -> dict:
    """{file id: {number: GapAnswer}} — the answers that count now for these COUNTED night files (see the module text)."""
    files = list(files)
    if not files:
        return {}
    gaps = gaps or of_files(files)
    by_night = {(f.location_id, f.period_start): f for f in files}
    out = {f.pk: {} for f in files}
    live = {pk: f for f in files for pk in (f.pk,)}
    from django.db.models import Q
    qs = (GapAnswer.objects.filter(is_void=False).filter(Q(file__in=list(live)) | Q(day__in={f.period_start for f in files},
                                                         file__location__in={f.location_id for f in files}))
          .select_related("file", "created_by").prefetch_related("dishes").order_by("id"))
    own, other = [], []
    for a in qs:
        if a.file_id in live:
            own.append((live[a.file_id], a))
        elif not (a.file.is_live and not a.file.held and a.file.kind == Kind.DAY):      # its own file counts elsewhere
            f = by_night.get((a.file.location_id, a.day))
            if f is not None:
                other.append((f, a))
    for f, a in [*other, *own]:                      # the answer given for the file itself wins
        if a.number in gaps[f.pk].missing_set:
            out[f.pk][a.number] = a
    return out


def cooked(loc, first, last) -> list:
    """[(day, dish code, count)] of the «پخته و برگشت خورد» answers that count now: joined to the night's sold dishes in
    warehouse.use.moves, once."""
    if not GapAnswer.objects.filter(is_void=False, what=GapAnswer.What.COOKED, file__location=loc).exists():
        return []
    files = list(night_files(loc, first, last))
    days = {f.pk: f.period_start for f in files}
    return [(days[pk], d.code, d.qty) for pk, answers in in_force(files).items() for a in answers.values()
            if a.what == GapAnswer.What.COOKED for d in a.dishes.all()]


@dataclass
class Night:
    """One night for the page and the box: the numbers still open and the answered ones."""
    file: SalesFile
    gaps: Gaps
    answers: dict

    @property
    def open(self):
        return [n for n in self.gaps.missing if n not in self.answers]

    @property
    def shown(self):
        return bool(self.gaps.missing or self.gaps.broken)


def nights(loc, first, last) -> list:
    """The nights of a branch with a gap (or with numbers that do not follow each other), newest first."""
    files = list(night_files(loc, first, last).select_related("location").order_by("-period_start"))
    gaps = of_files(files)
    said = in_force(files, gaps)
    return [n for f in files if (n := Night(f, gaps[f.pk], said[f.pk])).shown]


def night(loc, day):
    found = nights(loc, day, day)
    return found[0] if found else None


def can_answer(user, loc, day) -> bool:
    from apps.branch.services import can_edit_day
    from .services import can_upload
    return can_upload(user, loc) and can_edit_day(user, loc, day)


def dish_choices(loc) -> list:
    """[(code, name)] of the dishes this branch sold in the last 60 nights: names only, no amount of the analysis."""
    from .services import best_names, live_files
    names = best_names()
    codes = SalesRow.objects.filter(file__in=live_files(loc).filter(period_start__gte=timezone.localdate() - timedelta(days=60)))
    codes = set(codes.values_list("code", flat=True).distinct())
    from .analysis import shown_names
    own = shown_names()
    return sorted(((c, own.get(c) or names[c]) for c in codes if c in names), key=lambda x: x[1])


@transaction.atomic
def answer(request, loc, day, number, what, dishes=()):
    """Saves the answer for one missing number (`what` = "" takes it back). The one before it is voided, never deleted."""
    from apps.core.db import lock_location
    lock_location(loc)
    if not can_answer(request.user, loc, day):
        raise BusinessError("این شب بیرون از بازه‌ی مجاز ویرایش است.")
    n = night(loc, day)
    if n is None or number not in n.gaps.missing_set:
        raise BusinessError("این شماره دیگر در فایل این شب کم نیست.")
    if what and what not in GapAnswer.What.values:
        raise BusinessError("جواب نامعتبر است.")
    clean = []
    if what == GapAnswer.What.COOKED:
        known = dict(dish_choices(loc))
        for code, qty in dishes:
            if code not in known:
                raise BusinessError("غذا را از فهرست انتخاب کنید.")
            if qty is None or qty <= 0 or qty > 500 or qty % Decimal("0.5"):
                raise BusinessError("تعداد غذا را درست بنویسید (مثلاً ۱ یا ۰٫۵).")
            clean.append((code, qty))
        if not clean:
            raise BusinessError("بنویسید چه غذایی و چند تا پخته و برگشت خورد.")
    was = n.answers.get(number)
    if was is not None and was.what == what and sorted((d.code, d.qty) for d in was.dishes.all()) == sorted(clean):
        return was                                   # a second tap: nothing twice
    before = was.snapshot() if was is not None else None
    stale = GapAnswer.objects.filter(is_void=False, number=number, file=n.file)
    GapAnswer.objects.filter(pk__in=[*stale.values_list("pk", flat=True), *([was.pk] if was else [])]).update(
        is_void=True, voided_by=request.user, voided_at=timezone.now())
    label = jalali.format_date(day)
    if not what:
        audit.log(request, "sales.gap_clear", obj=n.file, location=loc, before=before,
                  summary=f"جواب شماره {number} شب {label} برداشته شد")
        return None
    new = GapAnswer.objects.create(file=n.file, day=n.file.period_start, number=number, what=what, created_by=request.user)
    GapDish.objects.bulk_create([GapDish(answer=new, code=c, qty=q) for c, q in clean])
    audit.log(request, "sales.gap_answer", obj=n.file, location=loc, before=before, after=new.snapshot(),
              summary=f"شماره {number} شب {label}: {new.get_what_display()}")
    return new


def by_month(loc, today=None, months=3) -> list:
    """OWNER: counts per Jalali month, newest first — nights read, missing, each answer, still open."""
    today = today or timezone.localdate()
    out, end = [], today
    for _ in range(months):
        start = jalali.month_start(end)
        found = nights(loc, start, end)
        row = {"start": start, "nights": night_files(loc, start, end).count(), "missing": 0, "wrong": 0, "cooked": 0, "open": 0,
               "broken": sum(1 for n in found if n.gaps.broken)}
        for n in found:
            row["missing"] += len(n.gaps.missing)
            row["open"] += len(n.open)
            for a in n.answers.values():
                row[a.what] += 1
        out.append(row)
        end = start - timedelta(days=1)
    return out
