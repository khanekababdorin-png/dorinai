"""T-085 (owner): the charts at the bottom of the home page — drawing only (inline SVG built here, no library, no
script). Every figure comes from contest.daily_sales (complete cash reports) and branch.services.daily_expenses; a day
without a complete report is a gap, never zero. Right to left: the first day / month is on the right.

T-092b (owner): the amount axis has its OWN column on the right, outside the bars and the grid (the labels used to be
drawn inside the plot under the bars: an SVG `text-anchor="end"` inside a right-to-left page points the other way).
The labels are centred in that column (`text-anchor="middle"` does not depend on the writing direction) and the
column is as wide as the longest label, so very large amounts never reach the bars. Owner and partners see the three
branches in ONE chart (three bars per day / month); every branch has ONE fixed colour in every chart (`BRANCH_SLOT`,
a colour-blind-safe set, always with a legend and a table). A branch manager's chart holds only their own branch."""
from dataclasses import dataclass, field
from datetime import timedelta

from apps.core import jalali
from apps.core.money import format_amount

from . import contest as C

# viewBox: 360 wide so the 18-unit text is ≥ 16px on a 390px phone (UI rule 5); the page caps the width on desktop
W, H = 360, 236
PAD_T, PAD_B, PAD_L = 34, 34, 4            # T-095: room on top for the unit of the amount axis
FONT = 18                           # = .chart__tick / .chart__x font size in the CSS (viewBox units)
CHAR = 10.5                         # width of one Persian digit / letter at FONT (estimate, a little generous)
STAGGER = 22                        # second row of x labels when they do not fit side by side
GAP = 2                             # surface gap between the bars of one group
SHORT_WD = {5: "شنبه", 6: "یک", 0: "دو", 1: "سه", 2: "چهار", 3: "پنج", 4: "جمعه"}
SAT_FIRST = [5, 6, 0, 1, 2, 3, 4]   # Python weekday() in Iranian order: شنبه … جمعه
MIN_WEEKDAY_DAYS = 14               # fewer complete days than this in 8 weeks = «داده کافی نیست»
MONTHS_BACK = 5                     # monthly chart: up to this many months before the current one

# T-092b: one fixed colour per branch in every chart (CSS .chart__bar--b1…b3 / .key--b1…b3)
BRANCH_SLOT = {"shahrara": "b1", "fatemi": "b2", "shahin": "b3"}
SLOTS = ("b1", "b2", "b3")


def branch_css(locs) -> dict:
    """{location pk: css slot} — the fixed slot of a known branch; a new branch takes the first free slot (never a
    generated colour; a fourth one would be grey «b0»)."""
    out = {l.pk: BRANCH_SLOT[l.code] for l in locs if l.code in BRANCH_SLOT}
    free = [s for s in SLOTS if s not in out.values()]
    for l in locs:
        if l.pk not in out:
            out[l.pk] = free.pop(0) if free else "b0"
    return out


@dataclass
class Series:
    label: str                       # branch name (the legend)
    css: str                         # b1 / b2 / b3


UNIT = "میلیون تومان"               # T-095 (owner): the axis and the tables in million toman; stored values stay rial


def _million(v):
    """rial → million toman (toman = rial ÷ 10), one decimal only when needed. Display only."""
    t = v / 10_000_000
    s = f"{t:,.1f}" if abs(t - round(t)) >= 0.05 else f"{round(t):,}"
    return jalali.to_fa_digits(s.replace(".0", "") if s.endswith(".0") else s).replace(",", "٬").replace(".", "٫")


def _mt(v):
    """A table cell in million toman (one decimal), «داده ثبت نشده» when missing."""
    if v is None:
        return "داده ثبت نشده"
    return jalali.to_fa_digits(f"{v / 10_000_000:,.1f}").replace(",", "٬").replace(".", "٫")


def _nice(v):
    """A round top of the axis IN RIAL whose four steps are round in million toman."""
    if v <= 0:
        return 10_000_000
    return int(_nice_units(v / 10_000_000) * 10_000_000)


def _nice_units(v):
    if v <= 0:
        return 1
    mag = 10 ** (len(str(int(v))) - 1) if v >= 1 else 1
    for m in (0.4, 0.8, 1, 1.2, 1.6, 2, 2.4, 3, 4, 5, 6, 8, 10):     # each ÷ 4 gives round tick labels
        if v <= m * mag:
            return m * mag
    return 10 * mag


@dataclass
class Chart:
    key: str
    title: str
    note: str = ""
    enough: bool = True
    empty_text: str = "داده‌ی کافی ثبت نشده است."
    series: list = field(default_factory=list)       # [Series] — the legend (≥ 2 series)
    ticks: list = field(default_factory=list)        # [(y, label)]
    xlabels: list = field(default_factory=list)      # [(x, y, label)]
    bars: list = field(default_factory=list)         # [(css, x, y, w, h, title)]
    table_head: list = field(default_factory=list)
    table: list = field(default_factory=list)        # rows of display strings
    switch: str = ""                                 # charts of one window shown one at a time (e.g. «فروش / هزینه»)
    switch_label: str = ""
    table_title: str = ""                            # the table window's title (default: the chart title)
    w: int = W
    h: int = H
    unit: str = UNIT                                 # T-095: written above the amount column (right edge)
    unit_x: float = round(W - len(UNIT) * CHAR * 0.8 / 2 - 2, 1)   # centred so the whole word stays inside
    plot_l: float = PAD_L                            # the plot (bars + grid) runs from plot_l to plot_r
    plot_r: float = W
    axis_x: float = W                                # centre of the amount column (right of plot_r)
    base_y: int = H - PAD_B


def _y(v, top):
    return round(PAD_T + (H - PAD_B - PAD_T) * (1 - float(v) / top), 1)


def _layout(ch, top, labels, one_line=False):
    """The amount column (right, as wide as its longest label), the slots of the plot (slot 0 on the RIGHT) and the
    x labels (a second row when they would touch). Returns (centres, span)."""
    ticks = [_million(top * k / 4) for k in range(5)]
    aw = max(max(len(t) for t in ticks) * CHAR + 12, 40)
    ch.plot_r = round(W - aw, 1)
    ch.axis_x = round(W - aw / 2, 1)
    ch.ticks = [(_y(top * k / 4, top), t) for k, t in enumerate(ticks)]
    n = len(labels)
    span = (ch.plot_r - PAD_L) / n
    xs = [round(ch.plot_r - span * (i + 0.5), 1) for i in range(n)]
    # T-095 (owner): weekday names stay on ONE straight line, each centred under its own bars
    stagger = not one_line and any(len(t) * CHAR > span - 6 for t in labels)
    ch.h = H + (STAGGER if stagger else 0)
    ch.xlabels = [(x, H - PAD_B + 24 + (STAGGER if stagger and i % 2 else 0), t) for i, (x, t) in enumerate(zip(xs, labels))]
    return xs, span


def _group(ch, x, span, top, values):
    """The bars of one slot: values = [(css, value or None, title)], first one on the right (RTL, legend order)."""
    k = len(values)
    bw = min(32, span * 0.55) if k == 1 else min(20, (span * 0.82 - GAP * (k - 1)) / k)
    right = x + (k * bw + GAP * (k - 1)) / 2
    for j, (css, v, title) in enumerate(values):
        if v is None:
            continue                 # a gap, never a zero bar
        y = _y(v, top)
        ch.bars.append((css, round(right - (j + 1) * bw - j * GAP, 1), y, round(bw, 1), round(H - PAD_B - y, 1), title))


def _fmt(v):
    return format_amount(v) if v is not None else "داده ثبت نشده"


# T-088 (owner): the daily chart «this month beside last month» was removed from every dashboard.


def weekday_chart(sets, today_day):
    """Average sales of each weekday over the last 8 weeks of complete days (amounts only, no percentage).
    sets = [(Series, daily)] — one per branch the user may see (a manager: only their own). A branch with fewer than
    two weeks of complete reports has no bars (its legend says so); no branch with enough → «داده کافی نیست»."""
    ch = Chart("weekday", "میانگین فروش هر روز هفته", note="هشت هفته‌ی اخیر، فقط روزهای با گزارش کامل")
    usual = []
    for s, daily in sets:
        u, _ = C.weekday_usual(daily, today_day + timedelta(days=1))
        usual.append((s, u if sum(c for _, c in u.values()) >= MIN_WEEKDAY_DAYS else None))
    ch.series = [Series(s.label + ("" if u is not None else " (داده کافی نیست)"), s.css) for s, u in usual]
    if all(u is None for _, u in usual):
        ch.enough = False
        ch.empty_text = "برای این نمودار دست‌کم دو هفته گزارش صندوق کامل لازم است."
        return ch
    vals = [v for _, u in usual if u for v, _ in u.values()]
    top = _nice(float(max(vals)))
    xs, span = _layout(ch, top, [SHORT_WD[wd] for wd in SAT_FIRST], one_line=True)
    one = len(sets) == 1
    for i, wd in enumerate(SAT_FIRST):
        name = jalali.WEEKDAYS[wd]
        group = []
        for s, u in usual:
            if u is None:
                continue
            v, cnt = u.get(wd, (None, 0))
            who = "" if one else f"{s.label}، "
            group.append((s.css, v, f"{who}{name}: {_fmt(round(v))} ریال ({jalali.to_fa_digits(cnt)} روز)"
                          if v is not None else ""))
        _group(ch, xs[i], span, top, group)
    if one:
        u = usual[0][1]
        ch.table_head = ["روز هفته", f"میانگین فروش ({UNIT})", "تعداد روز"]
        ch.table = [[jalali.WEEKDAYS[wd], _mt(round(u[wd][0])) if wd in u else "داده ثبت نشده",
                     jalali.to_fa_digits(u[wd][1]) if wd in u else "۰"] for wd in SAT_FIRST]
    else:
        ch.table_head = ["روز هفته"] + [f"{s.label} ({UNIT})" for s, _ in usual]
        ch.table = [[jalali.WEEKDAYS[wd]] + [_mt(round(u[wd][0])) if u and wd in u else "داده ثبت نشده"
                                             for _, u in usual] for wd in SAT_FIRST]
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


def money_charts(sets):
    """Monthly sales and monthly expenses (owner + partners), three bars per month, behind ONE «فروش / هزینه» switch.
    sets = [(Series, month_rows)] with the same months. Both charts share ONE rial scale, so switching never changes
    the size of a bar. Returns [sales chart, expenses chart] (both «not enough» when no month has sales)."""
    note = "هزینه = هزینه‌های روزانه‌ی شعبه (همان عدد گزارش‌ها)"
    sales = Chart("money-sales", "فروش و هزینه‌ی هر ماه", note=note, switch="money", switch_label="فروش")
    cost = Chart("money-cost", "فروش و هزینه‌ی هر ماه", note=note, switch="money", switch_label="هزینه")
    series = [s for s, _ in sets]
    sales.series = cost.series = series
    rows0 = sets[0][1] if sets else []
    vals = [v for _, rows in sets for r in rows for v in (r[2], r[4]) if v is not None]
    if not vals or not any(r[2] for _, rows in sets for r in rows):
        sales.enough = cost.enough = False
        return [sales, cost]
    top = _nice(float(max(vals)))
    labels = [jalali.MONTHS[jm - 1] for jy, jm, *_ in rows0]
    for ch, idx, what in ((sales, 2, "فروش"), (cost, 4, "هزینه")):
        xs, span = _layout(ch, top, labels)
        for i, (jy, jm, *_) in enumerate(rows0):
            group = []
            for s, rows in sets:
                r = rows[i]
                v = r[idx]
                extra = f" ({jalali.to_fa_digits(r[3])} روز بدون گزارش کامل)" if idx == 2 and r[3] and v is not None else ""
                group.append((s.css, v, f"{s.label}، {what} {C.month_label(jy, jm)}: {_fmt(v)} ریال{extra}"))
            _group(ch, xs[i], span, top, group)
        ch.table_head = ["ماه"] + [f"{s.label} ({UNIT})" for s in series]
        ch.table = [[C.month_label(jy, jm)] + [
            _mt(rows[i][idx]) + (f" ({jalali.to_fa_digits(rows[i][3])} روز بدون گزارش کامل)"
                                  if idx == 2 and rows[i][3] and rows[i][idx] is not None else "")
            for _, rows in sets] for i, (jy, jm, *_) in enumerate(rows0)]
    sales.table_title, cost.table_title = "فروش هر ماه", "هزینه‌ی هر ماه"
    return [sales, cost]
