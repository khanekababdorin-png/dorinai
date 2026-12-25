"""T-085 (owner, D-100): the monthly sales-growth contest and the branch managers' sales targets — DISPLAY ONLY.

THE rules (one function each; see docs/DEVELOPER_GUIDE.md):
  * «فروش» of a day = «کل صندوق بعد از مرجوعی» of a COMPLETE cash report (branch.cash.day_total: complete + sales).
  * `base_average`  — a branch's «own past»: the period's earlier months, average daily sales = Σ month totals ÷ Σ days
    of those months (owner's number wins; a month without it = the app's complete days, average per day).
  * `live_standing` — during the month: Σ sales of complete days ÷ number of complete days; missing days counted;
    «موقت» until day 10.  `final_standing` — whole month total ÷ days of the month, only when every day is complete.
  * growth = month average ÷ base average − 1.
  * `plan_targets`  — a manager's target per night (see the function).
Nothing here writes anything; amounts are integer rial (Fractions only inside the calculation, rounded on output).
"""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from fractions import Fraction

from apps.core import jalali
from apps.core.names import named

PROVISIONAL_UNTIL = 10          # owner: «موقت» until day 10 of the month
CAP = Fraction(11, 10)          # owner: a target is never more than 10% above the branch's usual sales of that weekday
PATTERN_DAYS = 56               # weekday pattern: the branch's complete days of the last 8 weeks
MIN_SAMPLES = 2                 # fewer complete days of a weekday than this = too little data for that weekday
SHOW_NIGHTS = 4                 # owner: tonight + the next 3 days
STREAK_MAX = 31


# ------------------------------------------------------------------ Jalali months (pure)

def month_bounds(jy, jm):
    start = date(*jalali.jalali_to_gregorian(jy, jm, 1))
    ny, nm = (jy + 1, 1) if jm == 12 else (jy, jm + 1)
    return start, date(*jalali.jalali_to_gregorian(ny, nm, 1)) - timedelta(days=1)


def month_days(jy, jm) -> int:
    start, end = month_bounds(jy, jm)
    return (end - start).days + 1


def month_of(day):
    jy, jm, _ = jalali.to_jalali(day)
    return jy, jm


def shift_month(jy, jm, n):
    k = jy * 12 + (jm - 1) + n
    return k // 12, k % 12 + 1


def month_key(jy, jm):
    return jy * 12 + jm - 1


def months_between(first, last):
    """[(jy, jm)] from `first` to `last` inclusive (empty when last < first)."""
    out, cur = [], first
    while month_key(*cur) <= month_key(*last):
        out.append(cur)
        cur = shift_month(*cur, 1)
    return out


def month_label(jy, jm):
    return f"{jalali.MONTHS[jm - 1]} {jalali.to_fa_digits(jy)}"


# ------------------------------------------------------------------ the figures (pure; `daily` = {date: rial} of
# the branch's COMPLETE days only — an incomplete or missing day is simply absent)

@dataclass
class BaseMonth:
    jy: int
    jm: int
    days: int
    source: str                     # "owner" (owner's number) / "app" (complete cash reports) / "none"
    total: int | None = None        # owner's number, or Σ of the app's complete days
    counted: int = 0                # app: complete days used
    avg: Fraction | None = None

    @property
    def label(self):
        return month_label(self.jy, self.jm)

    @property
    def missing(self):
        return self.days - self.counted if self.source == "app" else 0


def base_month(jy, jm, entered, daily) -> BaseMonth:
    days = month_days(jy, jm)
    if entered is not None:
        return BaseMonth(jy, jm, days, "owner", entered, days, Fraction(entered, days))
    start, end = month_bounds(jy, jm)
    vals = [v for d, v in daily.items() if start <= d <= end]
    if not vals:
        return BaseMonth(jy, jm, days, "none")
    return BaseMonth(jy, jm, days, "app", sum(vals), len(vals), Fraction(sum(vals), len(vals)))


def base_average(months) -> Fraction | None:
    """Σ (month average × days of the month) ÷ Σ days = Σ totals ÷ Σ days when every month has the owner's number.
    None when there is no earlier month or one of them has no figure at all (the owner is asked to enter it)."""
    if not months or any(m.avg is None for m in months):
        return None
    return sum((m.avg * m.days for m in months), Fraction(0)) / sum(m.days for m in months)


def growth(avg, base) -> Fraction | None:
    if avg is None or not base:
        return None
    return avg / base - 1


@dataclass
class Standing:
    location: object
    base: Fraction | None
    base_months: list
    avg: Fraction | None = None
    total: int = 0                  # Σ sales of the days counted
    counted: int = 0                # complete days counted
    elapsed: int = 0                # days of the month up to the day shown
    final: bool = False

    @property
    def missing(self):
        return self.elapsed - self.counted

    @property
    def growth(self):
        return growth(self.avg, self.base)

    @property
    def percent(self):
        """Growth in percent, one decimal (display); None = cannot be calculated yet."""
        g = self.growth
        return None if g is None else round(float(g * 100), 1)

    @property
    def percent_fa(self):
        return pct_fa(self.percent)

    @property
    def avg_rial(self):
        return None if self.avg is None else _r(self.avg)

    @property
    def base_rial(self):
        return None if self.base is None else _r(self.base)


def pct_fa(p):
    """12.5 → «۱۲٫۵٪ رشد», −3.0 → «۳٪ افت», 0 → «بدون تغییر» (always a word with the number); None → ""."""
    if p is None:
        return ""
    if p == 0:
        return "بدون تغییر"
    txt = f"{abs(p):.1f}".rstrip("0").rstrip(".")
    return jalali.to_fa_digits(txt).replace(".", "٫") + "٪ " + ("رشد" if p > 0 else "افت")


def live_standing(location, daily, jy, jm, asof, base, base_months, open_day=None) -> Standing:
    """`open_day` = today: while its report is not in, the day is still running — not counted as missing."""
    start, end = month_bounds(jy, jm)
    last = min(asof, end)
    s = Standing(location, base, base_months, elapsed=max(0, (last - start).days + 1))
    if open_day is not None and open_day == last and last not in daily and s.elapsed:
        s.elapsed -= 1
    vals = [v for d, v in daily.items() if start <= d <= last]
    s.total, s.counted = sum(vals), len(vals)
    s.avg = Fraction(s.total, s.counted) if vals else None
    return s


def final_standing(location, daily, jy, jm, base, base_months) -> Standing:
    """The month's result: whole-month total ÷ days of the month. avg None while a day is not complete."""
    start, end = month_bounds(jy, jm)
    s = live_standing(location, daily, jy, jm, end, base, base_months)
    s.final = True
    if s.missing:
        s.avg = None
    else:
        s.avg = Fraction(s.total, month_days(jy, jm))
    return s


def ranked(standings):
    """Highest growth first; those without a figure last (never ranked)."""
    return sorted(standings, key=lambda s: (s.growth is None, -(s.growth or 0)))


def winners(standings):
    """Every branch with the highest growth (a tie = more than one); [] while a figure is missing."""
    if not standings or any(s.growth is None for s in standings):
        return []
    top = max(s.growth for s in standings)
    return [s for s in standings if s.growth == top]


# ------------------------------------------------------------------ targets (pure)

def weekday_usual(daily, before, days=PATTERN_DAYS):
    """{weekday: (average, count)} of the branch's complete days in the `days` days before `before`, and the overall
    average of those days (None = no complete day)."""
    first = before - timedelta(days=days)
    buckets = defaultdict(list)
    for d, v in daily.items():
        if first <= d < before:
            buckets[d.weekday()].append(v)
    usual = {wd: (Fraction(sum(v), len(v)), len(v)) for wd, v in buckets.items()}
    allv = [x for v in buckets.values() for x in v]
    return usual, (Fraction(sum(allv), len(allv)) if allv else None)


@dataclass
class Night:
    day: date
    amount: int                     # rial
    usual: int                      # the branch's usual sales of that weekday (or its average)
    capped: bool = False            # the 10% limit applied → «هدف امشب»

    @property
    def above_usual(self):
        return self.amount - self.usual


@dataclass
class TargetPlan:
    nights: list = field(default_factory=list)
    kind: str = ""                  # "win" (برای اول شدن) / "stay" (برای اول ماندن) / "plain" (هدف امشب)
    reason: str = ""                # why there is no plan (Persian), when nights is empty
    even: bool = False              # spread evenly (too little weekday data)

    @property
    def title(self):
        if not self.nights:
            return ""
        if self.kind == "plain" or self.nights[0].capped:
            return "هدف امشب"
        return "برای اول ماندن" if self.kind == "stay" else "برای اول شدن"


def plan_targets(daily, base, rival_growth, leader, jy, jm, t0) -> TargetPlan:
    """A branch's targets for the nights t0 … end of month (all of them; the page shows the first 4).

    * The bar: the best growth among the OTHER branches as of t0 (`rival_growth`; for the leader = the runner-up).
      The branch must end the month at base × (1 + bar) a day → month total needed = that × days of the month.
    * Known: Σ of its complete days before t0 in the month; a missing day before t0 is counted at its own month
      average so far (its report will come). Remaining = needed − known − estimated missing days.
    * Remaining is spread over the nights left by its own weekday pattern (complete days of the last 8 weeks);
      evenly when a weekday has fewer than 2 such days.
    * Each night is kept between the branch's usual sales of that weekday (so a large lead is never visible) and
      1.1 × usual (owner's limit; when the limit applies the night is «هدف امشب», not a winning target).
    * No other branch has a figure yet (start of the month) → «هدف امشب» = the usual sales of that weekday.
    """
    start, end = month_bounds(jy, jm)
    if not (start <= t0 <= end):
        return TargetPlan(reason="ماه مسابقه تمام شده است.")
    usual, overall = weekday_usual(daily, t0)
    if overall is None:
        return TargetPlan(reason="هنوز گزارش صندوق کامل کافی برای هدف ثبت نشده است.")
    left = [t0 + timedelta(days=i) for i in range((end - t0).days + 1)]

    def usual_of(d):
        u = usual.get(d.weekday())
        return u[0] if u and u[1] >= MIN_SAMPLES else overall

    even = any(usual.get(d.weekday(), (0, 0))[1] < MIN_SAMPLES for d in left)
    if base is None or rival_growth is None:
        nights = [Night(d, _r(usual_of(d)), _r(usual_of(d))) for d in left]
        return TargetPlan(nights, "plain", even=even)
    known = [v for d, v in daily.items() if start <= d < t0]
    missing = (t0 - start).days - len(known)
    est = Fraction(sum(known), len(known)) * missing if known else usual_of(t0) * missing
    remaining = base * (1 + rival_growth) * month_days(jy, jm) - sum(known) - est
    weights = [Fraction(1) if even else usual_of(d) for d in left]
    total_w = sum(weights)
    nights = []
    for d, w in zip(left, weights):
        u = usual_of(d)
        raw = remaining * w / total_w
        amount, capped = max(raw, u), False
        if amount > u * CAP:
            amount, capped = u * CAP, True
        nights.append(Night(d, _r(amount), _r(u), capped))
    return TargetPlan(nights, "stay" if leader else "win", even=even)


def _r(x) -> int:
    """Round a rial amount to a whole rial (half up)."""
    return int(Fraction(x) + Fraction(1, 2)) if x >= 0 else -int(-Fraction(x) + Fraction(1, 2))


# ------------------------------------------------------------------ database (read; the owner's three actions below)

def open_period():
    from .models import ContestPeriod
    return ContestPeriod.objects.filter(ended_at__isnull=True).first()


def entered_sales(period) -> dict:
    """{(location_id, jy, jm): rial} — the owner's live numbers of the period."""
    if period is None:
        return {}
    return {(r.location_id, r.jy, r.jm): r.amount for r in period.month_sales.filter(superseded_at__isnull=True)}


def daily_sales(loc, first, last, window=None) -> dict:
    """{date: «فروش»} of the branch's COMPLETE days first..last (the same day_total as the cash report / home)."""
    from apps.branch.cash import CashWindow, day_total
    if first > last:
        return {}
    w = window if window is not None and window.covers(first, last) else CashWindow(loc, first, last)
    out = {}
    for i in range((last - first).days + 1):
        t = day_total(loc, first + timedelta(days=i), w)
        if t.complete and t.sales is not None:
            out[t.day] = t.sales
    return out


def is_contest_month(period, jy, jm) -> bool:
    return period is not None and month_key(jy, jm) >= month_key(period.start_jy, period.start_jm)


def base_months_of(period, jy, jm):
    """The period's earlier months of contest month jy/jm: first month … the month before."""
    return months_between((period.first_jy, period.first_jm), shift_month(jy, jm, -1))


def standings_for(period, locs, jy, jm, asof, dailies, entered, final=False, open_day=None):
    out = []
    for loc in locs:
        bms = [base_month(by, bm, entered.get((loc.pk, by, bm)), dailies[loc.pk])
               for by, bm in base_months_of(period, jy, jm)]
        base = base_average(bms)
        if final:
            out.append(final_standing(loc, dailies[loc.pk], jy, jm, base, bms))
        else:
            out.append(live_standing(loc, dailies[loc.pk], jy, jm, asof, base, bms, open_day))
    return out


def plan_for(loc, period, locs, dailies, entered, t0) -> TargetPlan:
    """The plan of `loc` as of the night t0 (only the cash reports BEFORE t0 count). The other branches' figures are
    used here on the server only; the plan holds nothing but this branch's own amounts."""
    jy, jm = month_of(t0)
    if not is_contest_month(period, jy, jm):
        return TargetPlan(reason="ماه مسابقه هنوز شروع نشده است.")
    before = {k: {d: v for d, v in dd.items() if d < t0} for k, dd in dailies.items()}
    st = {s.location.pk: s for s in standings_for(period, locs, jy, jm, t0 - timedelta(days=1), before, entered)}
    me = st[loc.pk]
    others = [s.growth for k, s in st.items() if k != loc.pk and s.growth is not None]
    rival = max(others) if others else None
    leader = rival is not None and me.growth is not None and me.growth >= rival
    return plan_targets(before[loc.pk], me.base, rival, leader, jy, jm, t0)


def night_result(loc, period, locs, dailies, entered, night):
    """(target Night or None, sales or None, met True/False/None) of one past night, recomputed as it was before that
    night's report (nothing is stored)."""
    plan = plan_for(loc, period, locs, dailies, entered, night)
    if not plan.nights:
        return None, None, None
    sales = dailies[loc.pk].get(night)
    target = plan.nights[0]
    return target, sales, (None if sales is None else sales >= target.amount)


def streak(loc, period, locs, dailies, entered, last_night) -> int:
    """Nights in a row (ending last night, inside its month) on which the target was met."""
    n, d = 0, last_night
    start = month_bounds(*month_of(last_night))[0]
    while d >= start and n < STREAK_MAX:
        _, _, met = night_result(loc, period, locs, dailies, entered, d)
        if not met:
            break
        n, d = n + 1, d - timedelta(days=1)
    return n


def first_target_night(loc_daily, today):
    """Tonight = today; when today's report is already complete, the next night."""
    return today + timedelta(days=1) if today in loc_daily else today


def announcement(period, jy, jm):
    if period is None:
        return None
    return period.announcements.filter(jy=jy, jm=jm, is_void=False).first()


def latest_announcement(jy, jm):
    """The formal result shown to everyone during the month after it (any period)."""
    from .models import ContestAnnouncement
    py, pm = shift_month(jy, jm, -1)
    return ContestAnnouncement.objects.filter(jy=py, jm=pm, is_void=False).first()


def announced_rows(ann):
    """The announced rows, highest growth first (stored at the announcement; display only)."""
    rows = sorted(ann.result.get("rows", []), key=lambda r: (r["growth"] is None, -(r["growth"] or 0)))
    win = set(ann.result.get("winners", []))
    for r in rows:
        r["winner"] = r["location_id"] in win
        r["pct_fa"] = pct_fa(r["growth"])
    return rows


def finished_months(period, today):
    """Contest months of the period that are over (the last day is before today), oldest first."""
    if period is None:
        return []
    last = shift_month(*month_of(today), -1)
    return months_between((period.start_jy, period.start_jm), last)


def can_announce(standings) -> bool:
    return bool(standings) and all(s.final and s.growth is not None for s in standings)


def contest_locations():
    """The branches in the contest: every live branch (one engine, D-023)."""
    from apps.core.models import Location
    return list(Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True, branch_ops_enabled=True))


def load_dailies(period, locs, first, last, windows=None) -> dict:
    """{location_id: daily_sales}; `first` = one date for all, or {location_id: date}."""
    windows = windows or {}
    return {loc.pk: daily_sales(loc, first[loc.pk] if isinstance(first, dict) else first, last, windows.get(loc.pk))
            for loc in locs}


def needed_start(period, loc, entered, months, pattern=False):
    """First day one branch's figures are needed from the cash reports, for the contest months `months`: each month
    itself, its base months without the owner's number, and (pattern=True: the branch whose targets are worked out)
    the 8 weeks before the month (weekday pattern of every night of the month, also for the streak)."""
    first = min(month_bounds(*m)[0] for m in months)
    if pattern:
        first -= timedelta(days=PATTERN_DAYS)
    if period is not None:
        for m in months:
            for by, bm in base_months_of(period, *m):
                if (loc.pk, by, bm) not in entered:
                    first = min(first, month_bounds(by, bm)[0])
    return first


def month_result(period, locs, jy, jm, entered=None, dailies=None):
    """Final standings of a finished contest month (reads the reports when `dailies` is not given)."""
    entered = entered_sales(period) if entered is None else entered
    if dailies is None:
        start, end = month_bounds(jy, jm)
        first = min(needed_start(period, loc, entered, [(jy, jm)]) for loc in locs)
        dailies = load_dailies(period, locs, first, end)
    return ranked(standings_for(period, locs, jy, jm, None, dailies, entered, final=True))


# ------------------------------------------------------------------ the owner's actions (each with an AuditLog row)

def _owner(request):
    from apps.branch.services import BusinessError
    if not request.user.is_owner:
        raise BusinessError(named("فقط مالک."))


def set_month_sales(request, period, loc, jy, jm, amount):
    """The owner's total of one earlier month: supersedes the previous number (kept) and logs before / after."""
    from django.db import transaction
    from django.utils import timezone
    from apps.branch.services import BusinessError
    from apps.core import audit
    from .models import ContestMonthSales
    _owner(request)
    if amount is None or amount < 0:
        raise BusinessError("فروش ماه باید عدد صفر یا بیشتر باشد.")
    if month_key(jy, jm) >= month_key(*month_of(timezone.localdate())):
        raise BusinessError("فروش ماه جاری یا آینده را نمی‌شود وارد کرد.")
    with transaction.atomic():
        old = (ContestMonthSales.objects.select_for_update()
               .filter(period=period, location=loc, jy=jy, jm=jm, superseded_at__isnull=True).first())
        if old is not None and old.amount == amount:
            return old
        if old is not None:
            old.superseded_at = timezone.now()
            old.save(update_fields=["superseded_at"])
        row = ContestMonthSales.objects.create(period=period, location=loc, jy=jy, jm=jm, amount=amount,
                                               created_by=request.user)
        audit.log(request, "contest.month_sales", obj=row, location=loc,
                  before={"amount": old.amount} if old else None,
                  after={"amount": amount, "month": f"{jy}/{jm}", "period": period.pk},
                  summary=f"مسابقه: فروش {month_label(jy, jm)} شعبه {loc.name}")
    return row


def start_period(request, first, start):
    """«شروع دوره‌ی جدید»: ends the open period (kept with its numbers and announcements) and opens a new one."""
    from django.db import transaction
    from django.utils import timezone
    from apps.branch.services import BusinessError
    from apps.core import audit
    from .models import ContestPeriod
    _owner(request)
    if month_key(*first) >= month_key(*start):
        raise BusinessError("اولین ماه پایه باید قبل از اولین ماه مسابقه باشد.")
    with transaction.atomic():
        old = ContestPeriod.objects.select_for_update().filter(ended_at__isnull=True).first()
        if old is not None:
            old.ended_at = timezone.now()
            old.save(update_fields=["ended_at"])
            audit.log(request, "contest.period_end", obj=old, after=old.snapshot(), summary="مسابقه: پایان دوره")
        new = ContestPeriod.objects.create(first_jy=first[0], first_jm=first[1], start_jy=start[0], start_jm=start[1],
                                           prize=old.prize if old else ContestPeriod._meta.get_field("prize").default,
                                           created_by=request.user)
        audit.log(request, "contest.period_start", obj=new, after=new.snapshot(),
                  summary=f"مسابقه: دوره‌ی جدید از {month_label(*start)} (پایه از {month_label(*first)})")
    return new


def announce(request, period, jy, jm, locs=None):
    """«اعلام نتیجه»: only for a finished month whose every day is complete in every branch; stores the figures as
    they are now (the formal result) and logs it."""
    from django.db import transaction
    from django.utils import timezone
    from apps.branch.services import BusinessError
    from apps.core import audit
    from .models import ContestAnnouncement
    _owner(request)
    if (jy, jm) not in finished_months(period, timezone.localdate()):
        raise BusinessError("این ماه هنوز تمام نشده یا جزو این دوره نیست.")
    locs = contest_locations() if locs is None else locs
    rows = month_result(period, locs, jy, jm)
    if not can_announce(rows):
        raise BusinessError("هنوز همه‌ی گزارش‌های صندوق این ماه کامل نیست یا فروش ماه‌های قبل وارد نشده است.")
    result = {"rows": [{"location_id": s.location.pk, "name": s.location.name, "growth": s.percent,
                        "exact": str(s.growth), "avg": int(round(s.avg)), "base": int(round(s.base))} for s in rows],
              "winners": [s.location.pk for s in winners(rows)]}
    with transaction.atomic():
        if announcement(period, jy, jm) is not None:
            raise BusinessError("نتیجه‌ی این ماه قبلاً اعلام شده است.")
        ann = ContestAnnouncement.objects.create(period=period, jy=jy, jm=jm, result=result, created_by=request.user)
        audit.log(request, "contest.announce", obj=ann, after=result,
                  summary=f"مسابقه: اعلام نتیجه‌ی {month_label(jy, jm)}")
    return ann


def void_announcement(request, ann, reason):
    from apps.branch.services import BusinessError
    from apps.core import audit
    _owner(request)
    reason = (reason or "").strip()
    if not reason:
        raise BusinessError("دلیل لغو را بنویسید.")
    if ann.is_void:
        return ann
    ann.is_void, ann.void_reason = True, reason[:300]
    ann.save(update_fields=["is_void", "void_reason"])
    audit.log(request, "contest.announce_void", obj=ann, before=ann.result, after={"reason": reason},
              summary=f"مسابقه: لغو اعلام نتیجه‌ی {month_label(ann.jy, ann.jm)}")
    return ann
