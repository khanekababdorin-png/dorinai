"""T-110 part D: sections 9–16 of «تحلیل فروش» and THE ONE list of all sections (`ALL`). Rules: report.py."""
from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal
from itertools import combinations

from django.urls import reverse

from apps.core import jalali
from . import plots, sections as one
from .analysis import PAIR_MAX_ITEMS, PAIR_MIN
from .blocks import NONE, Block, Row, Section, Table, mt, pct, qty, rial, width
from .models import Kind, Layout, SalesFile, SalesRow
from .plots import fa
from .report import DAY, IS_DISCOUNTED, Count, Sum, codes_of, common
from .sections import NO_NIGHTS, NO_RECEIPTS, _ids, _ranked, legend, nights_note
from .services import live_files

FEW_PER_WEEK, SEEN_BACK = 10, 60


# ------------------------------------------------------------------ 9

def slow(d, sort=""):
    s = Section("slow", "کم‌فروش‌ها")
    if d.period == DAY:
        s.sentence = "برای یک شب حساب نمی‌شود؛ «۷ شب» یا «ماه» را انتخاب کنید."
        return s
    files = d.files()
    if not files:
        s.sentence = NO_NIGHTS
        return s
    n = len({d.day_of[f.pk] for f in files})
    limit = -(-FEW_PER_WEEK * n // 7)                                     # rounded up
    found = d.by_item(files)
    sold, per = defaultdict(Decimal), defaultdict(lambda: defaultdict(Decimal))
    for f, c, _, q, _ in found:
        sold[c] += q
        per[c][d.loc_of[f].pk] += q
    names = d.names(found)
    few = sorted((c for c, q in sold.items() if 0 < q <= limit), key=lambda c: (sold[c], c))
    past = live_files().filter(kind=Kind.DAY, location__in=d.locs, period_start__range=(d.first - timedelta(days=SEEN_BACK), d.first - timedelta(days=1)))
    gone = {c: n for _, c, n, *_ in d.item_sums(list(past)) if c not in sold}
    s.sentence = f"{fa(len(few))} کالا حداکثر {fa(limit)} عدد در {fa(n)} شب فروخته‌اند؛ {fa(len(gone))} کالا که قبلاً فروش داشت، اصلاً."
    have = {l.pk for l in d.locs if d.files(l)}
    if few:
        s.blocks.append(Block("rows", "کمترین فروش", rows=[
            Row(names[c], qty(sold[c]), bars=[(d.css[l.pk], width(per[c][l.pk], limit)) for l in d.locs],
                lines=[(l.name, qty(per[c][l.pk]) if l.pk in have else NONE) for l in d.locs]) for c in few], key=legend(d)))
    if gone:
        shown = {c: d.shown.get(c) or n or c for c, n in gone.items()}
        s.blocks.append(Block("tap", f"در ۶۰ شب قبل بود، در این دوره نیست ({fa(len(gone))})", blocks=[
            Block("rows", rows=[Row(shown[c], f"کد {fa(c)}") for c in sorted(gone, key=lambda c: shown[c])])]))
    s.tables.append(Table("کم‌فروش‌ها", ["کالا", "کد", "تعداد"], [[names[c], fa(c), qty(sold[c])] for c in few]))
    s.note(nights_note(d))
    return s


# ------------------------------------------------------------------ 10

def groups(d, sort=""):
    s = Section("groups", "سهم گروه‌ها")
    got, rows = {}, []
    for l in d.locs:
        mine, got[l.pk] = [f for f in d.sources[l.pk][0] if f.layout == Layout.INVOICE], Counter()
        for _, _, _, g, _, _, t in d.item_sums(mine):
            got[l.pk][g or "بدون گروه"] += t
        if d.sources[l.pk][0] and not mine:
            s.note(f"{l.name}: فایل این دوره گروه ندارد.")
    whole = Counter()
    for v in got.values():
        whole.update(v)
    if not whole:
        s.sentence = "فایل‌های این دوره گروه ندارند." if any(fs for fs, _ in d.sources.values()) else NONE
        return s
    order = sorted(whole, key=lambda g: (-whole[g], g))
    css = {g: f"g{i + 1}" for i, g in enumerate(order[:6])}
    s.sentence = f"بیشترین سهم: {order[0]}، {pct(whole[order[0]], sum(whole.values()))} فروش."
    for l in d.locs:
        v, total = got[l.pk], sum(got[l.pk].values())
        parts = [(css[g], v.get(g, 0), g) for g in order[:6]] + [("g0", sum(t for g, t in v.items() if g not in css), "بقیه")]
        rows.append((l.name, plots.stack(parts), "، ".join(f"{g} {pct(t, total)}" for _, t, g in parts if t > 0) or NONE))
    s.blocks.append(Block("stack", rows=rows, key=[(css[g], g) for g in order[:6]] + ([("g0", "بقیه")] if len(order) > 6 else [])))
    s.tables.append(Table("فروش هر گروه (ریال)", ["گروه", *(l.name for l in d.locs)],
                          [[g, *(f"{rial(got[l.pk].get(g, 0))} ({pct(got[l.pk].get(g, 0), sum(got[l.pk].values()))})" if got[l.pk] else NONE for l in d.locs)] for g in order]))
    return s


# ------------------------------------------------------------------ 11

def together(d, sort=""):
    s = Section("together", "با هم سفارش می‌شوند")
    files = d.receipts_files()
    if not files:
        s.sentence = NO_RECEIPTS if d.files() else NO_NIGHTS
        return s
    alone, both, n = Counter(), Counter(), 0
    for *_, inside in d.receipt_sums(files):
        codes = codes_of(inside)
        if len(codes) > PAIR_MAX_ITEMS:
            continue
        n += 1
        alone.update(codes)
        if len(codes) > 1:
            both.update(combinations(codes, 2))
    names = d.names(d.by_item(files))
    often = sorted((p for p, k in both.items() if k >= PAIR_MIN), key=lambda p: (-both[p], p))[:15]
    lift = lambda p: Decimal(both[p] * n) / (alone[p[0]] * alone[p[1]])
    close = sorted((p for p, k in both.items() if k >= 5 and k * 200 >= n), key=lambda p: (-lift(p), -both[p], p))[:15]
    s.sentence = (f"بیشتر از همه: {names[often[0][0]]} و {names[often[0][1]]}، در {fa(both[often[0]])} فیش از {fa(n)} فیش."
                  if often else "هیچ دو کالایی دست‌کم در ۳ فیش با هم نبوده‌اند.")
    if often:
        s.blocks.append(Block("rows", "بیشترین جفت‌ها", rows=[
            Row(f"{names[a]} و {names[b]}", f"{fa(both[(a, b)])} فیش", bars=[("g1", width(both[(a, b)], both[often[0]]))]) for a, b in often]))

    def said(p):
        a, b = p if alone[p[0]] <= alone[p[1]] else p[::-1]
        ten = (Decimal(10 * both[p]) / alone[a]).quantize(Decimal(1))
        return Row(f"از هر ۱۰ خریدار {names[a]}، {fa(ten) if ten else 'کمتر از ۱'} نفر {names[b]} هم گرفته‌اند",
                   f"{qty(lift(p))} برابر", f"{fa(both[p])} فیش")
    if close:
        s.blocks.append(Block("tap", "جفت‌هایی که بیشتر از اتفاقی با هم‌اند", blocks=[
            Block("note", "«برابر» یعنی چند برابر وقتی که اتفاقی با هم سفارش می‌شدند."), Block("rows", rows=[said(p) for p in close])]))
    s.tables.append(Table("جفت‌ها", ["کالای اول", "کالای دوم", "تعداد فیش", "چند برابر اتفاقی"],
                          [[names[a], names[b], fa(both[(a, b)]), qty(lift((a, b)))] for a, b in often]))
    s.note("فیش با بیشتر از ۴۰ کالای مختلف حساب نشده است. " + nights_note(d, d.receipts_files))
    return s


# ------------------------------------------------------------------ 12

def prices(d, sort=""):
    s = Section("prices", "قیمت‌ها")
    files = d.files()
    if not files:
        s.sentence = NO_NIGHTS
        return s
    names, found = d.names(d.by_item(files)), d.by_price(files)
    at = defaultdict(lambda: defaultdict(dict))                         # code → night → branch → price
    for (f, c), p in found.items():
        at[c][d.day_of[f]][d.loc_of[f].pk] = common(p)
    differ = []
    for c, by_day in at.items():
        both = [x for x, p in by_day.items() if len(p) > 1]
        if both and len(set(by_day[max(both)].values())) > 1:
            differ.append((c, max(both), by_day[max(both)]))
    differ.sort(key=lambda x: (-(max(x[2].values()) - min(x[2].values())), x[0]))
    rows, table = [], []
    for c, x, p in differ:
        top = max(p.values())
        rows.append(Row(names.get(c, c), f"{rial(max(p.values()) - min(p.values()))} ریال فاصله", jalali.format_date(x),
                        [(d.css[l.pk], width(p.get(l.pk), top)) for l in d.locs], [(l.name, f"{rial(p[l.pk])} ریال" if l.pk in p else "در این شب نفروخته") for l in d.locs]))
        table.append([names.get(c, c), jalali.format_date(x), *(rial(p[l.pk]) if l.pk in p else "—" for l in d.locs)])
    items, _ = _ranked(d)
    best = sorted(items, key=lambda c: (-sum(v[1] for v in items[c].values()), c))[:15]
    moved = []
    for c in best:
        for l in d.locs:
            seq = [(x, at[c][x][l.pk]) for x in sorted(at.get(c, {})) if l.pk in at[c][x]]
            lines = [(jalali.format_date(x), f"از {rial(was)} به {rial(p)} ریال") for (_, was), (x, p) in zip(seq, seq[1:]) if p != was]
            if lines:
                moved.append(Row(names.get(c, c), f"{fa(len(lines))} بار", l.name, lines=lines))
    s.sentence = (f"{fa(len(differ))} کالا در شعبه‌ها قیمت متفاوت دارند." if differ else "قیمت کالاها در شعبه‌ها یکی است.") + \
        (f" {fa(len(moved))} تغییر قیمت در پرفروش‌ها." if moved else " قیمت پرفروش‌ها در این دوره عوض نشده است.")
    if rows:
        s.blocks.append(Block("rows", "قیمت متفاوت در شعبه‌ها", rows=rows, key=legend(d)))
        s.note("بعضی تفاوت‌ها عمدی است.")
    if moved:
        s.blocks.append(Block("tap", "تغییر قیمت ۱۵ کالای پرفروش", blocks=[Block("rows", rows=moved)]))
    s.tables.append(Table("قیمت در آخرین شبی که دست‌کم دو شعبه فروخته‌اند (ریال)", ["کالا", "شب", *(l.name for l in d.locs)], table))
    return s


# ------------------------------------------------------------------ 13

TWIN = {"500": "5", "501": "7", "502": "8", "503": "28", "504": "209", "505": "300", "508": "203"}


def staff(d, sort=""):
    s = Section("staff", "غذای پرسنل")
    files = [f for fs, _ in d.sources.values() for f in fs if d.money(f) is not None]
    if not files:
        s.sentence = "فایل‌های این دوره قیمت ندارند." if any(fs for fs, _ in d.sources.values()) else NONE
        return s
    ids = _ids(files)
    found = list(SalesRow.objects.filter(file__in=ids, is_free=True).order_by().values_list("file_id", "code", "name").annotate(q=Sum("quantity")))
    off = list(SalesRow.objects.filter(file__in=ids).filter(IS_DISCOUNTED).order_by().values_list("file_id", "code", "name").annotate(
        q=Sum("quantity"), a=Sum("amount")))
    names = d.names(found, off)
    per = defaultdict(lambda: defaultdict(Decimal))
    for f, c, _, q in found:
        per[c][d.loc_of[f].pk] += q
    price = defaultdict(lambda: defaultdict(Decimal))
    for (f, c), p in d.by_price(files).items():
        for k, q in p.items():
            price[(d.loc_of[f].pk, c)][k] += q
    worth, rows, table = 0, [], []
    order = sorted(per, key=lambda c: (-sum(per[c].values()), c))
    top = max([q for c in per for q in per[c].values()] or [0])
    for c in order:
        values = [int(q * common(price[(pk, TWIN[c])])) for pk, q in per[c].items() if c in TWIN and price.get((pk, TWIN[c]))]
        full = len(values) == len(per[c])
        worth += sum(values)
        about = f"{rial(sum(values))} ریال" + ("" if full else " (ناقص)") if values else ""
        rows.append(Row(names[c], qty(sum(per[c].values())), f"تخمین {about}" if about else "", [(d.css[l.pk], width(per[c].get(l.pk), top)) for l in d.locs],
                        [(l.name, qty(per[c].get(l.pk, 0)) if any(d.money(f) is not None for f in d.sources[l.pk][0]) else NONE) for l in d.locs] + [("کد", fa(c))]))
        table.append([names[c], fa(c), qty(sum(per[c].values())), about or "—"])
    s.sentence = (f"{qty(sum(q for v in per.values() for q in v.values()))} عدد غذای پرسنل" + (f"، حدود {mt(worth)} با قیمت منو" if worth else "") + "."
                  if per else "غذای پرسنلی در این فایل‌ها نیست.")
    if rows:
        s.blocks.append(Block("rows", rows=rows, key=legend(d)))
        s.note("مبلغ‌ها تخمین با قیمت منو است، نه هزینه.")
    fed = set(SalesRow.objects.filter(file__in=_ids(d.files()), is_free=True).order_by().values_list("file_id", flat=True).distinct())
    for l in d.locs:
        mine = [f for f in d.files(l) if d.money(f) is not None]
        if mine:
            k = sum(f.pk in fed for f in mine)
            s.note(f"{l.name}: {fa(k)} شب با غذای پرسنل، {fa(len(mine) - k)} شب بدون آن")
    if off:
        s.blocks.append(Block("tap", f"تخفیف ۱۰۰٪ ({fa(len(off))})", blocks=[Block("rows", rows=[
            Row(names[c], f"{qty(q)} عدد", d.loc_of[f].name, lines=[("مبلغ پیش از تخفیف", f"{rial(a)} ریال")]) for f, c, _, q, a in off])]))
    s.tables.append(Table("غذای پرسنل", ["کالا", "کد", "تعداد", "تخمین با قیمت منو"], table))
    return s


# ------------------------------------------------------------------ 14

STEPS = [(5_000_000, "تا ۵۰۰ هزار تومان"), (10_000_000, "تا ۱ میلیون"), (20_000_000, "تا ۲ میلیون"), (30_000_000, "تا ۳ میلیون"),
         (50_000_000, "تا ۵ میلیون"), (100_000_000, "تا ۱۰ میلیون"), (None, "بیشتر از ۱۰ میلیون")]


def sizes(d, sort=""):
    s = Section("sizes", "اندازهٔ فیش‌ها")
    items, _ = _ranked(d)
    money = sorted((sum(v[1] for v in b.values()) for b in items.values()), reverse=True)
    whole, run, k = sum(money), 0, 0
    while whole > 0 and run * 10 < whole * 8:
        run, k = run + money[k], k + 1
    if k:
        s.sentence = f"{fa(k)} کالا از {fa(len(money))} کالا ۸۰٪ فروش را می‌سازند."
    files = d.receipts_files()
    if not files:
        s.sentence = (s.sentence + " " if s.sentence else "") + (NO_RECEIPTS if d.files() else NO_NIGHTS)
        return s
    count, amount, per = Counter(), Counter(), defaultdict(Counter)
    found = d.receipts(files)
    for f, _, t in found:
        i = next(i for i, (top, _) in enumerate(STEPS) if top is None or t <= top)
        count[i] += 1
        amount[i] += t
        per[d.loc_of[f].pk][i] += 1
    n, total = len(found), sum(amount.values())
    peak = max([per[l.pk][i] for l in d.locs for i in count] or [0])
    s.blocks.append(Block("rows", rows=[Row(label, f"{fa(count[i])} فیش", f"{pct(count[i], n)} فیش‌ها، {pct(amount[i], total)} فروش",
                                            [(d.css[l.pk], width(per[l.pk][i], peak)) for l in d.locs],
                                            [(l.name, f"{fa(per[l.pk][i])} فیش" if d.receipts_files(l) else NONE) for l in d.locs]) for i, (_, label) in enumerate(STEPS)], key=legend(d)))
    s.tables.append(Table("اندازهٔ فیش‌ها", ["اندازه", "تعداد", "سهم فیش‌ها", "ریال", "سهم فروش"],
                          [[label, fa(count[i]), pct(count[i], n), rial(amount[i]), pct(amount[i], total)] for i, (_, label) in enumerate(STEPS)]))
    s.note(nights_note(d, d.receipts_files))
    return s


# ------------------------------------------------------------------ 15

def notes(d, sort=""):
    s = Section("notes", "توضیح‌های مشتری")
    files = d.receipts_files()
    if not files:
        s.sentence = "فایل‌های این دوره توضیح ندارند." if d.files() else NO_NIGHTS
        return s
    per = defaultdict(Counter)
    for f, text, n in (SalesRow.objects.filter(file__in=_ids(files), is_free=False).exclude(note="").order_by()
                       .values_list("file_id", "note").annotate(n=Count("id"))):
        if clean := " ".join(text.split()):
            per[clean][d.loc_of[f].pk] += n
    order = sorted(per, key=lambda t: (-sum(per[t].values()), t))[:50]
    if not order:
        s.sentence = "توضیحی ثبت نشده است."
        return s
    top = max(n for t in order for n in per[t].values())
    s.sentence = f"بیشتر از همه: «{order[0]}»، {fa(sum(per[order[0]].values()))} بار."
    s.blocks.append(Block("rows", rows=[Row(t, f"{fa(sum(per[t].values()))} بار", bars=[(d.css[l.pk], width(per[t][l.pk], top)) for l in d.locs],
                                            lines=[(l.name, fa(per[t][l.pk]) if d.receipts_files(l) else NONE) for l in d.locs]) for t in order], key=legend(d)))
    s.tables.append(Table("توضیح‌ها", ["توضیح", *(l.name for l in d.locs)], [[t, *(fa(per[t][l.pk]) for l in d.locs)] for t in order]))
    return s


# ------------------------------------------------------------------ 16

def files(d, sort=""):
    s = Section("files", "فایل‌ها")
    held = defaultdict(list)
    for f in SalesFile.objects.filter(is_live=True, held=True, kind=Kind.DAY, location__in=d.locs, period_start__range=(d.first, d.last)):
        held[(f.location_id, f.period_start)].append(f)
    table, there, passed = [], 0, [x for x in d.days if x < d.today or any(d.night(l, x) for l in d.locs)]
    for l in d.locs:
        states, rows = [], []
        for x in passed:
            f, wait = d.night(l, x), held.get((l.pk, x))
            state = "in" if f else "wait" if wait else "none"
            word = {"in": "هست", "none": NONE, "wait": "منتظر تاریخ"}[state]
            states.append((state, f"{jalali.format_date(x)}: {word}"))
            there += state == "in"
            rows.append(Row(jalali.format_date(x, with_weekday=True), word, lines=[
                ("فیش", fa(f.invoice_count) if f.invoice_count is not None else "در فایل نیست"), ("ردیف", fa(f.row_count)),
                ("جمع", f"{rial(d.money(f))} ریال" if d.money(f) is not None else NONE)] if f else []))
            table.append([l.name, jalali.format_date(x), word, fa(f.invoice_count) if f and f.invoice_count is not None else "—",
                          fa(f.row_count) if f else "—", rial(d.money(f)) if f else NONE])
        if states:
            s.blocks.append(Block("squares", l.name, data={**plots.squares(states), "css": d.css[l.pk]}))
            s.blocks.append(Block("tap", f"شب‌های {l.name}", blocks=[Block("rows", rows=rows)]))
        s.blocks.append(Block("rows", rows=[Row(f"فایل‌های فروش {l.name}", "←", url=reverse("sales:files", args=[l.code]))]))
    s.sentence = f"{fa(there)} فایل از {fa(len(passed) * len(d.locs))} شب و شعبه."
    s.note("✓ هست، × داده ثبت نشده، ؟ منتظر تاریخ")
    odd = []
    ids = _ids([f for f in d.files() if d.money(f) is not None])
    if ids:
        from django.db.models import DecimalField, ExpressionWrapper, F
        diff = ExpressionWrapper(F("unit_price") * F("quantity") - F("amount"), output_field=DecimalField(max_digits=30, decimal_places=3))
        for f, c, n, p, q, a, line in (SalesRow.objects.filter(file__in=ids, unit_price__gt=0).annotate(x=diff).exclude(x__gt=-1, x__lt=1)
                                       .order_by("file_id", "line").values_list("file_id", "code", "name", "unit_price", "quantity", "amount", "line")[:200]):
            odd.append(Row(d.shown.get(c) or n or c, f"{rial(a)} ریال", f"{d.loc_of[f].name}، {jalali.format_date(d.day_of[f])}، ردیف {fa(line)}",
                           lines=[("قیمت × تعداد", f"{rial(int(p * q))} ریال")]))
    if odd:
        s.blocks.append(Block("tap", f"ردیف‌هایی که قیمت × تعداد با مبلغ یکی نیست ({fa(len(odd))})", blocks=[Block("rows", rows=odd)]))
    s.tables.append(Table("فایل‌ها", ["شعبه", "شب", "وضعیت", "فیش", "ردیف", "جمع (ریال)"], table))
    return s


# ------------------------------------------------------------------ THE list

ALL = [("nights", "فروش هر شب", one.nights), ("receipts", "تعداد و مبلغ فیش", one.receipts), ("top", "پرفروش‌ها", one.top),
       ("prepare", "سیخ و پرس برای آماده‌سازی", one.prepare), ("big", "سفارش‌های بزرگ", one.big), ("along", "همراه غذا", one.along),
       ("look", "نیاز به نگاه", one.look), ("growth", "رشد واقعی", one.growth), ("slow", "کم‌فروش‌ها", slow), ("groups", "سهم گروه‌ها", groups),
       ("together", "با هم سفارش می‌شوند", together), ("prices", "قیمت‌ها", prices), ("staff", "غذای پرسنل", staff),
       ("sizes", "اندازهٔ فیش‌ها", sizes), ("notes", "توضیح‌های مشتری", notes), ("files", "فایل‌ها", files)]
OPEN = 4                                       # sections of the first view
WORK = {k: f for k, _, f in ALL}
INNER = {"trend": ("top", one.sudden)}         # behind a tap inside a section: off together with it


def work_of(key, off):
    """The function of an address, or None when the key is unknown or its section is off."""
    parent, fn = INNER.get(key, (key, WORK.get(key)))
    return None if fn is None or parent in off else fn
