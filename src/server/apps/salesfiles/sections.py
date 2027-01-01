"""T-110 part D: sections 1–8 of «تحلیل فروش» (9–16: sections_more.py). Each function: (Data, sort) → Section. The rules are in
report.py; here they are only put together."""
from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal

from apps.core import jalali
from . import gaps, plots
from .analysis import trend
from .blocks import NONE, Block, Row, Section, Table, change, mt, pct, qty, rial, width
from .models import SalesRow
from .plots import fa
from .report import (DAY, IS_DISCOUNTED, MONTH, WEEK, Sum, codes_of, common, half_up, is_drink, is_side, median, number_of)

NO_NIGHTS = "این بخش فایل شبانه لازم دارد."
NO_RECEIPTS = "فایل‌های این دوره شماره فاکتور ندارند."
SHORT = ("د", "س", "چ", "پ", "ج", "ش", "ی")                 # weekday() → one letter


def legend(d):
    return [(d.css[l.pk], l.name) for l in d.locs]


def night_label(d, day):
    return fa(jalali.to_jalali(day)[2]) if d.period == MONTH else f"{SHORT[day.weekday()]} {fa(jalali.to_jalali(day)[2])}"


def nights_note(d, files=None):
    """«از ۵ شب» per branch: a night without a file is named, never counted as zero."""
    files = files or d.files
    return "؛ ".join(f"{l.name} از {fa(len(files(l)))} شب" for l in d.locs)


def than(d):
    return {DAY: "همین شب در هفته‌ی قبل", WEEK: "۷ شب قبل", MONTH: "همان روزهای ماه قبل"}[d.period]


def _ids(files):
    return [f.pk for f in files]


def _stat(values):
    """(low, average, high) of the nights with a file."""
    return (min(values), sum(values, Decimal(0)) / len(values), max(values)) if values else None


# ------------------------------------------------------------------ 1

def nights(d, sort=""):
    s = Section("nights", "فروش هر شب")
    totals = {l.pk: d.total(l) for l in d.locs}
    known = [v for v in totals.values() if v is not None]
    if not known:
        s.sentence = NONE
        return s
    now = old = 0
    for l in d.locs:
        for a, b in d.pairs(l):
            now, old = now + a.total, old + b.total
    diff = change(now, old)
    s.sentence = f"جمع فروش {mt(sum(known))}" + (f"؛ نسبت به {than(d)} {diff}" if diff else "") + "."
    last_week = lambda l, day: d.money(d.night(l, day - timedelta(days=7)))
    series = [(d.css[l.pk], l.name, [d.money(d.night(l, x)) for x in d.days]) for l in d.locs]
    marks = [(d.css[l.pk], l.name, [last_week(l, x) for x in d.days]) for l in d.locs]
    ch = plots.columns("فروش هر شب", [night_label(d, x) for x in d.days], series, marks=marks)
    if ch and ch.bars:
        s.blocks.append(Block("columns", data=ch, key=legend(d)))
        s.note("خط باریک: همان روز در هفته‌ی قبل")
    full = {x: sum(v) for i, x in enumerate(d.days) if None not in (v := [r[2][i] for r in series])}
    if len(full) > 1:
        best, weak = max(full, key=full.get), min(full, key=full.get)
        s.blocks.append(Block("rows", rows=[
            Row("بهترین شب", mt(full[best]), jalali.format_date(best, with_weekday=True)),
            Row("کم‌فروش‌ترین شب", mt(full[weak]), jalali.format_date(weak, with_weekday=True))]))
    if len(d.locs) > 1:
        s.blocks.append(Block("stack", "سهم هر شعبه", rows=[("", plots.stack([(d.css[l.pk], totals[l.pk] or 0, l.name) for l in d.locs]),
                        "، ".join(f"{l.name} {pct(totals[l.pk], sum(known)) if totals[l.pk] is not None else NONE}" for l in d.locs))]))
    passed = [x for x in d.days if x < d.today]
    for l in d.locs:
        fs, month = d.sources[l.pk]
        missing = sum(d.night(l, x) is None for x in passed)
        text = "از فایل یک‌ماهه" if month else NONE if not fs else f"از {fa(len(fs))} شب" + (f"، {fa(missing)} شب بدون فایل" if missing else "")
        s.note(f"{l.name}: {text}")
    s.tables.append(Table("فروش (ریال)", ["شب", *(l.name for l in d.locs)],
                          [[jalali.format_date(x), *(rial(r[2][i]) for r in series)] for i, x in enumerate(d.days)]
                          + [["جمع", *(rial(totals[l.pk]) for l in d.locs)]]))
    s.note("جمع کل فایل‌های سپیدز است و با گزارش صندوق جمع نمی‌شود.")
    return s


# ------------------------------------------------------------------ 2

def receipts(d, sort=""):
    s = Section("receipts", "تعداد و مبلغ فیش")
    files = d.receipts_files()
    if not files:
        s.sentence = NO_RECEIPTS if d.files() else NO_NIGHTS
        return s
    per_file, money = Counter(), defaultdict(list)
    for f, _, t in d.receipts(files):
        per_file[f] += 1
        money[d.loc_of[f].pk].append(t)
    have = {f.pk for f in files}
    of = lambda l, x: (per_file[f.pk] if (f := d.night(l, x)) is not None and f.pk in have else None)
    series = [(d.css[l.pk], l.name, [of(l, x) for x in d.days]) for l in d.locs]
    everything = [t for v in money.values() for t in v]
    s.sentence = (f"{fa(len(everything))} فیش، میانگین هر فیش {mt(half_up(sum(everything), len(everything)))}." if everything
                  else "فیشی با مبلغ نیست.")
    if ch := plots.columns("تعداد فیش", [night_label(d, x) for x in d.days], series, money=False, unit="فیش"):
        s.blocks.append(Block("columns", data=ch, key=legend(d)))
    rows, table = [], []
    for l in d.locs:
        v = money.get(l.pk, [])
        small = [t for t in v if t <= d.big]
        if not v:
            rows.append(Row(l.name, NONE))
            table.append([l.name, NONE, NONE, NONE, NONE])
            continue
        avg, mid, rest = half_up(sum(v), len(v)), median(v), half_up(sum(small), len(small)) if small else None
        rows.append(Row(l.name, f"{fa(len(v))} فیش", lines=[
            ("میانگین هر فیش", mt(avg)), ("فیش وسط (نصف فیش‌ها کمتر از این)", mt(mid)), ("میانگین بدون سفارش‌های بزرگ", mt(rest))]))
        table.append([l.name, fa(len(v)), rial(avg), rial(mid), rial(rest)])
    s.blocks.append(Block("rows", rows=rows))
    s.tables.append(Table("فیش‌ها (ریال)", ["شعبه", "تعداد", "میانگین", "وسط", "بدون سفارش بزرگ"], table))
    s.note(nights_note(d, d.receipts_files))
    return s


# ------------------------------------------------------------------ 3

def _ranked(d):
    """{code: {branch id: [quantity, rial]}} of the sources of the period (a month file counts here)."""
    found, out = d.by_item([f for fs, _ in d.sources.values() for f in fs]), defaultdict(lambda: defaultdict(lambda: [Decimal(0), 0]))
    for f, c, _, q, t in found:
        cell = out[c][d.loc_of[f].pk]
        cell[0] += q
        cell[1] += t
    return out, d.names(found)


def top(d, sort=""):
    by_qty = sort == "qty"
    s = Section("top", "پرفروش‌ها", switch=[("", "مبلغ", not by_qty), ("qty", "تعداد", by_qty)])
    items, names = _ranked(d)
    with_money = {l.pk for l in d.locs if d.total(l) is not None}
    have = {l.pk for l in d.locs if d.sources[l.pk][0]}
    if not items:
        s.sentence = "فروشی ثبت نشده است." if have else NONE
        return s
    amount = {c: (sum((v[0] for v in b.values()), Decimal(0)), sum(v[1] for v in b.values())) for c, b in items.items()}
    order = sorted((c for c in amount if amount[c][0] > 0), key=lambda c: (-amount[c][0], -amount[c][1], c) if by_qty else (-amount[c][1], -amount[c][0], c))
    whole = sum(t for _, t in amount.values())
    now, old = defaultdict(Decimal), defaultdict(Decimal)
    pairs = [p for l in d.locs for p in d.pairs(l)]
    for side, box in ((0, now), (1, old)):
        for f, c, _, q, t in d.by_item([p[side] for p in pairs]):
            box[c] += q if by_qty else t
    k = 0 if by_qty else 1
    peak = max([b[pk][k] for c, b in items.items() for pk in b] or [0])
    rows, table = [], []
    for c in order:
        b, (q, t) = items[c], amount[c]
        diff = change(now[c], old[c]) if pairs else ""
        arrow = "▲ " if "بیشتر" in diff else "▼ " if "کمتر" in diff else ""
        rows.append(Row(names[c], qty(q) if by_qty else mt(t), " ".join(x for x in (f"{pct(t, whole)} فروش" if whole else "", f"{arrow}{diff}" if diff else "") if x),
                        bars=[(d.css[l.pk], width(b[l.pk][k] if l.pk in b else 0, peak)) for l in d.locs],
                        lines=[(l.name, NONE if l.pk not in have else f"{qty(b[l.pk][0] if l.pk in b else 0)} عدد"
                                + (f"، {rial(b[l.pk][1] if l.pk in b else 0)} ریال" if l.pk in with_money else "")) for l in d.locs]
                        + [("کد", fa(c))]))
        table.append([names[c], fa(c), qty(q), rial(t) if with_money else NONE])
    s.sentence = f"اول: {names[order[0]]}" + (f"، {pct(amount[order[0]][1], whole)} فروش" if whole else "") + "."
    s.blocks.append(Block("rows", rows=rows[:10], key=legend(d)))
    if rows[10:20]:
        s.blocks.append(Block("tap", "تا ۲۰", blocks=[Block("rows", rows=rows[10:20])]))
    if rows[20:]:
        s.blocks.append(Block("tap", f"همه ({fa(len(rows))})", blocks=[Block("rows", rows=rows[20:])]))
    if len(rows) > 10:
        s.blocks.append(Block("tap", "کم‌فروش‌ترین‌ها", blocks=[Block("rows", rows=rows[:-6:-1])]))
    if pairs:
        s.note(f"▲▼ در برابر {than(d)}، فقط شب‌هایی که در هر دو هست")
    s.blocks.append(Block("lazy", "تغییر ناگهانی فروش", data="trend"))
    s.tables.append(Table("همه‌ی کالاها", ["کالا", "کد", "تعداد", "ریال"], table))
    return s


def sudden(d, sort=""):
    """Today's «تغییر ناگهانی فروش», unchanged: the last 7 nights against the 28 before (analysis.trend)."""
    s = Section("trend", "تغییر ناگهانی فروش", "میانگین هر شب در ۷ شب آخر، در برابر ۲۸ شب پیش از آن")
    for t in trend(d.locs, min(d.last, d.today)):
        rows = [Row(n, f"{w}، از {qty(a)} به {qty(b)}") for w, xs in (("بیشتر", t.rises), ("کمتر", t.falls)) for n, a, b in xs]
        s.blocks.append(Block("rows", t.location.name, rows=rows) if rows else
                        Block("note", f"{t.location.name}: " + ("تغییر ناگهانی دیده نشد." if t.enough else "هنوز فایل شبانه‌ی کافی نیست.")))
    return s


# ------------------------------------------------------------------ 4

SIZES = (110, 150, 180)
PORTIONS = (("برگ", "1 101"), ("بره", "2 102"), ("سینه زعفرانی", "7 109"), ("ران", "8 110 513 515"), ("جوجه سرآشپز", "9 112"),
            ("جوجه با استخوان", "6 111 125 512"), ("بال", "15 16"), ("کتف", "17 35"), ("قزل‌آلا", "18 118"))


def prepare(d, sort=""):
    s = Section("prepare", "سیخ و پرس برای آماده‌سازی")
    files = d.files()
    if not files:
        s.sentence = NO_NIGHTS
        return s
    ids, unknown = _ids(files), {}
    sold, staff = defaultdict(lambda: defaultdict(Decimal)), defaultdict(lambda: defaultdict(Decimal))
    portions = defaultdict(lambda: defaultdict(Decimal))
    group_of = {c: g for g, codes in PORTIONS for c in codes.split()}
    found = d.by_item(files)
    free = SalesRow.objects.filter(file__in=ids, is_free=True).order_by().values_list("file_id", "code", "name").annotate(q=Sum("quantity"))

    def count(box, f, code, name, q):
        each, known = d.skewers.of(code, d.day_of[f])
        for size, n in each.items():
            box[f][size] += n * q
        if not known and not is_side(code):
            unknown[code] = name

    for f, c, name, q, _ in found:
        count(sold, f, c, name, q)
        if c in group_of:
            portions[group_of[c]][f] += q
    for f, c, name, q in free:
        count(staff, f, c, name, q)
    big = defaultdict(lambda: defaultdict(Decimal))
    for (f, _), rows in d.rows_of(d.big_receipts()).items():
        for c, _, q, _ in rows:
            for size, n in d.skewers.of(c, d.day_of[f])[0].items():
                big[f][size] += n * q
    with_receipts = {f.pk for f in d.receipts_files()}
    drawn, labels, table = [], [], []
    for size in SIZES:
        for l in d.locs:
            mine = d.files(l)
            st = _stat([sold[f.pk][size] for f in mine])
            no_big = _stat([sold[f.pk][size] - big[f.pk][size] for f in mine if f.pk in with_receipts])
            if st is None:
                table.append([f"{fa(size)} — {l.name}", *[NONE] * 5])
                continue
            kilo = st[1] * size / 1000
            drawn.append((d.css[l.pk], *st))
            labels.append((f"{fa(size)} گرمی، {l.name}", f"کم {qty(st[0])}، میانگین {qty(st[1])}، زیاد {qty(st[2])}"))
            table.append([f"{fa(size)} — {l.name}", qty(st[0]), qty(st[1]), qty(st[2]),
                          "، ".join(qty(x) for x in no_big) if no_big else NONE, qty(kilo)])
    whole = {size: sum((sold[f][size] for f in ids), Decimal(0)) for size in SIZES}
    s.sentence = "جمع سیخ کوبیده: " + "، ".join(f"{fa(size)} گرمی {qty(whole[size])}" for size in SIZES) + "."
    s.blocks.append(Block("ranges", "سیخ کوبیده در هر شب", rows=list(zip(labels, plots.ranges(drawn))), key=legend(d)))
    given = {size: sum((staff[f][size] for f in ids), Decimal(0)) for size in SIZES}
    if any(given.values()):
        s.note("سیخ غذای پرسنل (جدا): " + "، ".join(f"{fa(z)} گرمی {qty(n)}" for z, n in given.items() if n))
    rows, more = [], []
    peak = max([_stat([portions[g][f.pk] for f in d.files(l)])[1] for g, _ in PORTIONS for l in d.locs if d.files(l)] or [0])
    for g, codes in PORTIONS:
        st = {l.pk: _stat([portions[g][f.pk] for f in d.files(l)]) for l in d.locs}
        rows.append(Row(g, "", "میانگین هر شب", [(d.css[l.pk], width(st[l.pk][1], peak) if st[l.pk] else 0) for l in d.locs],
                        [(l.name, f"کم {qty(st[l.pk][0])}، میانگین {qty(st[l.pk][1])}، زیاد {qty(st[l.pk][2])}" if st[l.pk] else NONE) for l in d.locs]
                        + [("کدها", fa("، ".join(codes.split())))]))
        rows[-1].value = qty(sum((v[1] for v in st.values() if v), Decimal(0)))
        more.append([g, *(qty(st[l.pk][1]) if st[l.pk] else NONE for l in d.locs)])
    s.blocks.append(Block("tap", "پرس غذاهای دیگر در هر شب", blocks=[Block("rows", rows=rows[:10], key=legend(d))]))
    if unknown:
        names = d.names([(0, c, n) for c, n in unknown.items()])
        s.blocks.append(Block("tap", f"بدون آنالیز ({fa(len(unknown))})", blocks=[
            Block("note", "سیخ این غذاها حساب نشده است، چون آنالیز کامل ندارند."), Block("rows", rows=[Row(names[c], f"کد {fa(c)}") for c in sorted(unknown)])]))
    s.tables.append(Table("سیخ کوبیده در هر شب", ["اندازه و شعبه", "کم", "میانگین", "زیاد", "بدون سفارش بزرگ (کم، میانگین، زیاد)", "کیلوی اسمی میانگین"], table))
    s.tables.append(Table("سیخ هر شب", ["شب و شعبه", *(f"{fa(z)} گرمی" for z in SIZES)],
                          [[f"{jalali.format_date(d.day_of[f.pk])} {d.loc_of[f.pk].name}", *(qty(sold[f.pk][z]) for z in SIZES)] for f in files]))
    s.tables.append(Table("پرس در هر شب (میانگین)", ["غذا", *(l.name for l in d.locs)], more))
    s.note(nights_note(d) + ". کیلوی اسمی = سیخ × ۱۱۰ / ۱۵۰ / ۱۸۰ گرم.")
    return s


# ------------------------------------------------------------------ 5

def _order_row(d, f, no, total, rows, names):
    return Row(f"{d.loc_of[f].name}، فیش {fa(no)}", mt(total), jalali.format_date(d.day_of[f], with_weekday=True),
               lines=[(names[c], f"{qty(q)} عدد، {rial(t)} ریال") for c, _, q, t in rows])


def big(d, sort=""):
    s = Section("big", "سفارش‌های بزرگ")
    files = d.receipts_files()
    if not files:
        s.sentence = NO_RECEIPTS if d.files() else NO_NIGHTS
        return s
    found = sorted(d.big_receipts(), key=lambda r: (-r[2], r[0], r[1]))
    every = d.receipts(files)
    whole, money = sum(t for *_, t in every), sum(t for *_, t in found)
    s.sentence = (f"{fa(len(found))} سفارش بالای {mt(d.big)}، {pct(money, whole)} فروش." if found else f"سفارشی بالای {mt(d.big)} نبود.")
    per, count = defaultdict(int), Counter()
    for f, _, t in found:
        per[f] += t
        count[f] += 1
    have = {f.pk for f in files}
    of = lambda l, x: per[f.pk] if (f := d.night(l, x)) is not None and f.pk in have else None
    if found and (ch := plots.columns("سفارش‌های بزرگ هر شب", [night_label(d, x) for x in d.days],
                                      [(d.css[l.pk], l.name, [of(l, x) for x in d.days]) for l in d.locs])):
        s.blocks.append(Block("columns", data=ch, key=legend(d)))
    table = []
    for l in d.locs:
        mine = {f.pk for f in d.receipts_files(l)}
        a, b = sum(t for f, _, t in found if f in mine), sum(t for f, _, t in every if f in mine)
        table.append([l.name, *([fa(sum(count[f] for f in mine)), rial(a), pct(a, b)] if mine else [NONE] * 3)])
    if found:
        content = d.rows_of(found)
        names, dishes = d.names(*[[(f, c, n) for c, n, *_ in rows] for (f, _), rows in content.items()]), defaultdict(Decimal)
        for rows in content.values():
            for c, _, q, _ in rows:
                if not is_side(c):
                    dishes[c] += q
        best = sorted(dishes, key=lambda c: (-dishes[c], c))
        if best:
            s.blocks.append(Block("rows", "بیشترین غذاها در این سفارش‌ها", rows=[
                Row(names[c], qty(dishes[c]), bars=[("g1", width(dishes[c], dishes[best[0]]))]) for c in best[:10]]))
        s.blocks.append(Block("tap", "خود سفارش‌ها", blocks=[Block("rows", rows=[
            _order_row(d, f, no, t, content[(f, no)], names) for f, no, t in found])]))
    s.tables.append(Table("سفارش‌های بزرگ (ریال)", ["شعبه", "تعداد", "مبلغ", "سهم از فروش"], table))
    s.tables.append(Table("هر شب", ["شب و شعبه", "تعداد", "ریال"], [
        [f"{jalali.format_date(d.day_of[f.pk])} {d.loc_of[f.pk].name}", fa(count[f.pk]), rial(per[f.pk])] for f in files]))
    return s


# ------------------------------------------------------------------ 6

WITH = (("نوشیدنی", None), ("گوجه", "202 203 204"), ("نان یا سرویس", "205 206 207"), ("برنج جدا", "209 124"), ("هر نوع برنج", None),
        ("دورچین", "222"))


def along(d, sort=""):
    s = Section("along", "همراه غذا")
    files = d.receipts_files()
    if not files:
        s.sentence = NO_RECEIPTS if d.files() else NO_NIGHTS
        return s
    from .sepidz import norm
    sums_, with_rice = d.item_sums(files), {"209", "124"}
    with_rice |= {c for _, c, _, g, *_ in sums_ if "چلوکباب" in norm(g)}
    tests = [{c for _, c, *_ in sums_ if is_drink(c)} if name == "نوشیدنی" else with_rice if name == "هر نوع برنج" else set(codes.split())
             for name, codes in WITH]
    got, all_of = defaultdict(Counter), Counter()
    for f, _, _, _, codes in d.receipt_sums(files):
        pk, inside = d.loc_of[f].pk, codes_of(codes)
        all_of[pk] += 1
        got[pk].update(i for i, x in enumerate(tests) if not x.isdisjoint(inside))
    n = sum(all_of.values())
    if not n:
        s.sentence = "فیشی با مبلغ نیست."
        return s
    rows, table = [], []
    for i, (name, _) in enumerate(WITH):
        whole = sum(got[l.pk][i] for l in d.locs)
        rows.append(Row(f"{name}", pct(whole, n), "", [(d.css[l.pk], width(got[l.pk][i], all_of[l.pk]) if all_of[l.pk] else 0) for l in d.locs],
                        [(l.name, f"{pct(got[l.pk][i], all_of[l.pk])}، {fa(got[l.pk][i])} از {fa(all_of[l.pk])} فیش" if all_of[l.pk] else NONE) for l in d.locs]))
        table.append([name, *(f"{pct(got[l.pk][i], all_of[l.pk])}" if all_of[l.pk] else NONE for l in d.locs), fa(whole)])
    s.sentence = f"از هر ۱۰۰ فیش، {pct(sum(got[l.pk][0] for l in d.locs), n).rstrip('٪')} فیش نوشیدنی دارد."
    s.blocks.append(Block("rows", rows=rows, key=legend(d)))
    s.tables.append(Table("درصد فیش‌ها", ["همراه", *(l.name for l in d.locs), "تعداد فیش"], table))
    s.note("نوشیدنی = کدهای ۳۰۰ تا ۳۹۹. " + nights_note(d, d.receipts_files))
    return s


# ------------------------------------------------------------------ 7

MANY_SIDES, TWIN_NEAR, BIG_NEAR = 15, 3, 10


def _clear_difference(a, b):
    from difflib import SequenceMatcher
    from .sepidz import norm
    x, y = norm(a), norm(b)
    return bool(x and y) and x not in y and y not in x and SequenceMatcher(None, x, y).ratio() < 0.5


def look(d, sort=""):
    s = Section("look", "نیاز به نگاه")
    files, rf = d.files(), d.receipts_files()
    if not files:
        s.sentence = NO_NIGHTS
        return s
    ids, kinds = _ids(files), []
    where = lambda f: f"{d.loc_of[f].name}، {jalali.format_date(d.day_of[f])}"

    def add(title, rows):
        if rows:
            kinds.append((title, rows))

    add("شماره‌ی فاکتور کم", [Row(where(pk), f"{fa(len(g.missing))} شماره" if g.missing else "شماره‌ها پیوسته نیست",
                                  lines=[("شماره‌ها", fa("، ".join(map(str, g.missing[:60]))))] if g.missing else [])
                               for pk, g in gaps.of_files(rf).items() if g.missing or g.broken] if rf else [])
    off = list(SalesRow.objects.filter(file__in=ids).filter(IS_DISCOUNTED).order_by("file_id", "line")
               .values_list("file_id", "invoice_no", "code", "name", "quantity", "amount"))
    sold = {(f, n) for f, n, _ in d.receipts(rf)}
    names = d.names([(f, c, n) for f, _, c, n, *_ in off], d.by_item(files))
    whole = defaultdict(list)
    for f, no, c, _, q, a in off:
        if no and (f, no) not in sold:
            whole[(f, no)].append((c, q, a))
    add("فیش با تخفیف ۱۰۰٪", [Row(f"{where(f)}، فیش {fa(no)}", f"{rial(sum(a for *_, a in r))} ریال", "پیش از تخفیف",
                                  lines=[(names[c], f"{qty(q)} عدد") for c, q, _ in r]) for (f, no), r in whole.items()])
    add("ردیف با تخفیف ۱۰۰٪", [Row(names[c], f"{qty(q)} عدد", where(f) + (f"، فیش {fa(no)}" if no else ""))
                               for f, no, c, _, q, _ in off if (f, no) not in whole])
    same, near_big, sides = [], [], []
    if rf:
        box = defaultdict(list)
        for f, no, t, q, codes in d.receipt_sums(rf):
            if q >= MANY_SIDES and all(is_side(c) for c in codes_of(codes)):
                sides.append((f, no, t))
            if codes.count("|") > 2:                                  # at least two different items
                box[(f, t, q, codes)].append(no)
        close = []
        for (f, t, *_), found in box.items():
            if len(found) > 1:
                v = sorted((k, no) for no in found if (k := number_of(no)) is not None)
                for i, a in enumerate(v):
                    for b in v[i + 1:]:
                        if b[0] - a[0] > TWIN_NEAR:
                            break
                        close.append(((f, a[1], t), (f, b[1], t)))
        content = d.rows_of([r for p in close for r in p])

        def what(r):
            out = defaultdict(lambda: [Decimal(0), 0])
            for c, _, q, t in content[(r[0], r[1])]:
                out[c][0] += q
                out[c][1] += t
            return dict(out)
        same = [(a, b) for a, b in close if what(a) == what(b)]
        add("دو فیش کاملاً یکسان و نزدیک هم", [Row(where(a[0]), f"فیش {fa(a[1])} و {fa(b[1])}", f"{rial(a[2])} ریال",
                                                lines=[(names[c], f"{qty(q)} عدد") for c, (q, _) in what(a).items()]) for a, b in same])
        large = d.big_receipts()
        inside = {k: {c for c, *_ in r} for k, r in d.rows_of(large).items()}
        by_file = defaultdict(list)
        for f, no, t in large:
            if (k := number_of(no)) is not None:
                by_file[f].append((k, no, t))
        for f, v in by_file.items():
            v.sort()
            for i, a in enumerate(v):
                for b in v[i + 1:]:
                    x, y = inside[(f, a[1])], inside[(f, b[1])]
                    if b[0] - a[0] <= BIG_NEAR and max(len(x - y), len(y - x)) <= 1:
                        near_big.append((f, a, b))
        add("دو سفارش بزرگ نزدیک و خیلی شبیه", [Row(where(f), f"فیش {fa(a[1])} و {fa(b[1])}", f"{mt(a[2])} و {mt(b[2])}") for f, a, b in near_big])
        add("نوشیدنی و مخلفات زیاد بدون غذای اصلی", [Row(f"{where(f)}، فیش {fa(no)}", mt(t)) for f, no, t in sides])
    fed = set(SalesRow.objects.filter(file__in=ids, is_free=True).order_by().values_list("file_id", flat=True).distinct())
    add("شب بدون غذای پرسنل", [Row(where(f.pk)) for f in files if d.money(f) is not None and f.pk not in fed])
    add("یک کالا با دو قیمت در یک شب", [Row(names[c], "، ".join(rial(x) for x in sorted(p)) + " ریال", where(f))
                                       for (f, c), p in d.by_price(files).items() if len(p) > 1])
    latest = {}
    for f, c, n, *_ in d.by_item(files):
        key = (c, d.loc_of[f].pk)
        if n and (key not in latest or d.day_of[f] >= latest[key][0]):
            latest[key] = (d.day_of[f], n, d.loc_of[f].name)
    by_code = defaultdict(list)
    for (c, _), (_, n, l) in latest.items():
        by_code[c].append((n, l))
    add("یک کد با نام‌های متفاوت", [Row(f"کد {fa(c)}", "", "؛ ".join(f"{l}: {n}" for n, l in v)) for c, v in sorted(by_code.items())
                                  if any(_clear_difference(a[0], b[0]) for i, a in enumerate(v) for b in v[i + 1:])])
    s.sentence = f"{fa(len(kinds))} موضوع برای نگاه کردن هست." if kinds else "موردی پیدا نشد."
    for title, rows in kinds:
        s.blocks.append(Block("tap", f"{title} ({fa(len(rows))})", blocks=[Block("rows", rows=rows[:200])]))
    if kinds:
        s.note("هیچ‌کدام به‌تنهایی نشانهٔ خطا نیست.")
    s.tables.append(Table("تعداد هر موضوع", ["موضوع", "تعداد"], [[t, fa(len(r))] for t, r in kinds]))
    return s


# ------------------------------------------------------------------ 8

PRICE_BACK = 28


def growth(d, sort=""):
    s = Section("growth", "رشد واقعی")
    pairs = {l.pk: d.pairs(l) for l in d.locs}
    if not any(pairs.values()):
        s.sentence = NO_NIGHTS if not d.files() else f"برای مقایسه با {than(d)} فایل دو طرف لازم است."
        return s
    from .services import live_files
    past = {f.pk: f for f in live_files().filter(
        kind="day", location__in=d.locs, period_start__range=(d.first - timedelta(days=PRICE_BACK), d.first - timedelta(days=1)))}
    before, when = {}, {}
    for (f, c), prices in d.by_price(list(past.values())).items():
        pk, day = past[f].location_id, past[f].period_start
        if day > when.get((pk, c), d.first - timedelta(days=PRICE_BACK + 1)):
            before[(pk, c)], when[(pk, c)] = common(prices), day
    rows, table, sums = [], [], [0, 0, 0, 0, 0]
    drawn = []
    for l in d.locs:
        now, old = sum(a.total for a, _ in pairs[l.pk]), sum(b.total for _, b in pairs[l.pk])
        effect, known, worth = Decimal(0), 0, 0
        for (f, c), prices in d.by_price([a for a, _ in pairs[l.pk]]).items():
            was = before.get((l.pk, c))
            for p, q in prices.items():
                worth += int(p * q)
                if was is not None:
                    effect += q * (p - was)
                    known += int(p * q)
        if not pairs[l.pk]:
            table.append([l.name, *[NONE] * 5])
            continue
        effect = int(effect.quantize(Decimal(1)))
        more = now - old - effect
        table.append([l.name, rial(old), rial(now), rial(effect), rial(more), pct(known, worth)])
        rows.append(Row(l.name, change(now, old) or "—", f"از {fa(len(pairs[l.pk]))} شب", lines=[
            ("گرانی", signed(effect)), ("فروش بیشتر یا کمتر", signed(more)), ("سهم قابل مقایسه از فروش", pct(known, worth))]))
        drawn.append((l, effect, more))
        sums = [a + b for a, b in zip(sums, (old, now, effect, known, worth))]
    old, now, effect, known, worth = sums
    s.sentence = f"فروش نسبت به {than(d)} {change(now, old) or '—'}؛ اثر گرانی {signed(effect)}، اثر فروش بیشتر یا کمتر {signed(now - old - effect)}."
    peak = max([abs(v) for _, a, b in drawn for v in (a, b)] or [0])
    s.blocks.append(Block("rows", "گرانی (بالا) و فروش بیشتر یا کمتر (پایین)", rows=[
        Row(l.name, signed(a + b), f"گرانی {signed(a)}، تعداد {signed(b)}", [(d.css[l.pk], width(abs(a), peak)), (d.css[l.pk], width(abs(b), peak))])
        for l, a, b in drawn]))
    s.blocks.append(Block("rows", rows=rows))
    s.note(f"{pct(known, worth)} فروش با قیمت قبل مقایسه شد؛ بقیه کالای تازه است و گرانی حساب نشده.")
    s.tables.append(Table("رشد (ریال)", ["شعبه", "قبل", "حالا", "اثر گرانی", "اثر تعداد", "قابل مقایسه"], table))
    return s


def signed(v):
    return f"{'+' if v > 0 else '−' if v < 0 else ''}{mt(abs(v))}"
