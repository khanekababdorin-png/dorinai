"""T-085 (owner): the three charts at the bottom of the home page — drawing only (inline SVG built here, no library, no
script). Every figure comes from contest.daily_sales (complete cash reports) and branch.services.daily_expenses; a day
without a complete report is a gap, never zero. Right to left: the first day / month is on the right."""
from dataclasses import dataclass, field
from datetime import timedelta

from apps.core import jalali
from apps.core.money import format_amount

from . import contest as C

W, H = 420, 220                     # viewBox (small, so the 15-unit text stays ≥ 12px on a 390px phone)
PAD_T, PAD_B, PAD_L, PAD_R = 12, 28, 44, 6
SHORT_WD = {5: "شنبه", 6: "یک", 0: "دو", 1: "سه", 2: "چهار", 3: "پنج", 4: "جمعه"}
SAT_FIRST = [5, 6, 0, 1, 2, 3, 4]   # Python weekday() in Iranian order: شنبه … جمعه
MIN_WEEKDAY_DAYS = 14               # fewer complete days than this in 8 weeks = «داده کافی نیست»
MONTHS_BACK = 5                     # monthly chart: up to this many months before the current one


def _million(v):
    return jalali.to_fa_digits(f"{round(v / 1_000_000):,}").replace(",", "٬")


def _nice(v):
    if v <= 0:
        return 1_000_000
    mag = 10 ** (len(str(int(v))) - 1)
    for m in (1, 1.2, 1.6, 2, 2.4, 3, 4, 5, 6, 8, 10):        # each ÷ 4 gives round tick labels
        if v <= m * mag:
            return int(m * mag)
    return int(10 * mag)


@dataclass
class Chart:
    key: str
    title: str
    note: str = ""
    enough: bool = True
    empty_text: str = "داده‌ی کافی ثبت نشده است."
    series: list = field(default_factory=list)       # [(label, css class)] — the legend
    ticks: list = field(default_factory=list)        # [(y, label)]
    xlabels: list = field(default_factory=list)      # [(x, label)]
    lines: list = field(default_factory=list)        # [(css, "points" str)] (one per unbroken run)
    dots: list = field(default_factory=list)         # [(css, x, y, title)]
    bars: list = field(default_factory=list)         # [(css, x, y, w, h, title)]
    table_head: list = field(default_factory=list)
    table: list = field(default_factory=list)        # rows of display strings
    w: int = W
    h: int = H
    base_y: int = H - PAD_B


def _y(v, top):
    return round(PAD_T + (H - PAD_T - PAD_B) * (1 - float(v) / top), 1)


def _axis(ch, top):
    ch.ticks = [(_y(top * k / 4, top), _million(top * k / 4)) for k in range(5)]


def _x_slots(n):
    """Centre x of n slots, slot 0 on the RIGHT."""
    span = (W - PAD_L - PAD_R) / n
    return [round(W - PAD_R - span * (i + 0.5), 1) for i in range(n)], span


def _fmt(v):
    return format_amount(v) if v is not None else "داده ثبت نشده"


# T-088 (owner): the daily chart «this month beside last month» was removed from every dashboard.


def weekday_chart(daily, today_day):
    """Average sales of each weekday over the last 8 weeks of complete days (amounts only, no percentage)."""
    usual, _ = C.weekday_usual(daily, today_day + timedelta(days=1))
    ch = Chart("weekday", "میانگین فروش هر روز هفته", note="هشت هفته‌ی اخیر، فقط روزهای با گزارش کامل، میلیون ریال",
               series=[("میانگین", "s1")])
    if sum(c for _, c in usual.values()) < MIN_WEEKDAY_DAYS:
        ch.enough = False
        ch.empty_text = "برای این نمودار دست‌کم دو هفته گزارش صندوق کامل لازم است."
        return ch
    vals = [usual[wd][0] for wd in usual]
    top = _nice(float(max(vals)))
    _axis(ch, top)
    xs, span = _x_slots(7)
    bw = min(32, span * 0.55)
    for i, wd in enumerate(SAT_FIRST):
        name = jalali.WEEKDAYS[wd]
        ch.xlabels.append((xs[i], SHORT_WD[wd]))
        if wd in usual:
            v, cnt = usual[wd]
            y = _y(v, top)
            ch.bars.append(("s1", round(xs[i] - bw / 2, 1), y, round(bw, 1), round(H - PAD_B - y, 1),
                            f"{name}: {_fmt(round(v))} ریال ({jalali.to_fa_digits(cnt)} روز)"))
    ch.table_head = ["روز هفته", "میانگین فروش", "تعداد روز"]
    ch.table = [[jalali.WEEKDAYS[wd], _fmt(round(usual[wd][0])) if wd in usual else "داده ثبت نشده",
                 jalali.to_fa_digits(usual[wd][1]) if wd in usual else "۰"] for wd in SAT_FIRST]
    return ch


def podium(rows):
    """The contest stage (owner / partners, and everyone after the announcement): a static three-block podium, first in
    the middle, second on the right, third on the left. rows = [(name, percent or None, winner)] highest first.
    Heights only show the order and size of the growth; the words carry the figures. No motion."""
    slots = [(180, "gold"), (290, "silver"), (70, "bronze")]          # x centres of a 360-wide stage
    top = max([p for _, p, _ in rows if p is not None and p > 0] or [1])
    out = []
    for i, (name, p, win) in enumerate(rows[:3]):
        x, css = slots[i]
        h = 8 if p is None or p <= 0 else round(8 + 92 * p / top)
        y = 186 - 34 - h                                              # plinth 34 high, floor at 186
        out.append({"x": x - 46, "cx": x, "y": y, "h": h, "css": css if p is not None else "none", "name": name,
                    "label": C.pct_fa(p) if p is not None else "—", "top": y - 10, "rank": i + 1, "win": win,
                    "plinth": 186 - 34})
    return out


def month_rows(daily, expenses, months, today_day):
    """[(jy, jm, sales, missing days, expenses or None)] — sales = Σ complete days; days without a complete report
    are counted (so a month is never shown as complete when it is not)."""
    out = []
    for jy, jm in months:
        s, e = C.month_bounds(jy, jm)
        e = min(e, today_day)
        days = (e - s).days + 1
        if days <= 0:
            continue
        sv = [v for d, v in daily.items() if s <= d <= e]
        ev = [v for d, v in expenses.items() if s <= d <= e]
        out.append((jy, jm, sum(sv) if sv else None, days - len(sv), sum(ev) if ev else None))
    return out


def money_chart(rows):
    """Monthly sales against expenses (owner + partners): two bars per month on ONE rial axis."""
    ch = Chart("money", "فروش و هزینه‌ی هر ماه", note="هزینه = هزینه‌های روزانه‌ی شعبه (همان عدد گزارش‌ها)، میلیون ریال",
               series=[("فروش", "s1"), ("هزینه", "s3")])
    vals = [v for r in rows for v in (r[2], r[4]) if v is not None]
    if not vals or not any(r[2] for r in rows):
        ch.enough = False
        return ch
    top = _nice(float(max(vals)))
    _axis(ch, top)
    xs, span = _x_slots(len(rows))
    bw = min(26, span * 0.32)
    for i, (jy, jm, sales, missing, exp) in enumerate(rows):
        ch.xlabels.append((xs[i], jalali.MONTHS[jm - 1]))
        for css, v, dx, what in (("s1", sales, bw / 2 + 1, "فروش"), ("s3", exp, -bw / 2 - 1, "هزینه")):
            if v is None:
                continue
            y = _y(v, top)
            extra = f" ({jalali.to_fa_digits(missing)} روز بدون گزارش کامل)" if what == "فروش" and missing else ""
            ch.bars.append((css, round(xs[i] + dx - bw / 2, 1), y, round(bw, 1), round(H - PAD_B - y, 1),
                            f"{what} {C.month_label(jy, jm)}: {_fmt(v)} ریال{extra}"))
    ch.table_head = ["ماه", "فروش", "هزینه", "روز بدون گزارش کامل"]
    ch.table = [[C.month_label(jy, jm), _fmt(s), _fmt(e), jalali.to_fa_digits(m)] for jy, jm, s, m, e in rows]
    return ch
