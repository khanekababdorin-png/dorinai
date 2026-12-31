"""The Sepidz layouts, read by their header row (T-093c item 10), and the date in a file name (item 9).
T-094 (owner): a third, short layout — only «کد»، «کالا»، «تعداد» (no money). Its rows keep 0 in the money columns only
because the columns are required; `has_money(layout)` is False, so no page shows or adds an amount of such a file.

Neither layout has a date, a branch or a total row. Amounts are rial. A row that cannot be read stops the whole file with
its row number: a file is taken completely or not at all."""
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from apps.branch.services import BusinessError
from apps.core import jalali
from .models import Kind, Layout
from .xlsx import BadWorkbook, read_sheets

BAD_FILE = "این فایل خوانده نشد؛ خراب است. از سپیدز دوباره خروجی بگیرید و بفرستید. چیزی ثبت نشد."
BAD_LAYOUT = ("ستون‌های این فایل با خروجی سپیدز («لیست اقلام فاکتور ها»، «لیست کالاها» یا «کد، کالا، تعداد») یکی نیست. "
              "چیزی ثبت نشد.")
HEADER_SCAN = 25                      # the header row is looked for in the first rows only
MAX_MONEY = 10 ** 15
MAX_QTY = Decimal(10) ** 9

# field: header text. Optional ones may be missing; any other missing column = not this layout.
COLUMNS = {
    Layout.INVOICE: {"code": "کد کالا", "invoice_no": "شماره فاکتور", "daily_no": "شماره روزانه", "name": "عنوان کالا",
                     "group": "عنوان گروه کالا", "note": "مخلفات/توضیحات", "unit_price": "قیمت واحد", "quantity": "تعداد",
                     "amount": "جمع کالا", "discount": "تخفیف", "service": "سرویس", "tax": "مالیات", "total": "جمع کل"},
    Layout.ITEMS: {"code": "کد", "name": "کالا", "unit_price": "قیمت پیشفرض", "amount": "جمع کالا",
                   "quantity": "تعداد کالا", "service": "جمع سرویس", "tax": "جمع مالیات", "discount": "جمع تخفیف",
                   "club_credit": "اعتبار مصرفی باشگاه", "total": "جمع کل"},
    Layout.SHORT: {"code": "کد", "name": "کالا", "quantity": "تعداد"},        # T-094: checked last (the others first)
}


def has_money(layout):
    """T-094: the short layout has no amounts (never read as zero)."""
    return layout != Layout.SHORT
# T-093b: the real export of the invoice layout writes these three titles with «جمع»
ALSO = {Layout.INVOICE: {"discount": "جمع تخفیف", "service": "جمع سرویس", "tax": "جمع مالیات"}}
OPTIONAL = {"daily_no", "group", "note", "club_credit"}
MONEY = ("unit_price", "amount", "discount", "service", "tax", "club_credit", "total")
LENGTHS = {"code": 40, "name": 200, "group": 200, "invoice_no": 40, "daily_no": 40, "note": 500}


@dataclass
class Parsed:
    layout: str
    rows: list = field(default_factory=list)       # dicts with the fields of SalesRow

    @property
    def total(self):
        return sum(r["total"] for r in self.rows)

    @property
    def invoice_count(self):
        return len({r["invoice_no"] for r in self.rows}) if self.layout == Layout.INVOICE else None


def norm(text):
    """Header text without the differences of Arabic letters, half-spaces, spaces and marks."""
    s = str(text or "").replace("ي", "ی").replace("ك", "ک").replace("ۀ", "ه")
    return re.sub(r"[\s​-‏‪-‮⁦-⁩﻿ـً-ْ ]+", "", s)


def _find_header(rows):
    for i, (_, cells) in enumerate(rows[:HEADER_SCAN]):
        seen = {}
        for col, text in sorted(cells.items()):
            seen.setdefault(norm(text), col)
        for layout, cols in COLUMNS.items():
            found = {f: seen[norm(h)] for f, h in cols.items() if norm(h) in seen}
            found.update({f: seen[norm(h)] for f, h in ALSO.get(layout, {}).items() if f not in found and norm(h) in seen})
            if all(f in found or f in OPTIONAL for f in cols):
                return i, layout, found
    return None


def _number(text, line, what):
    s = jalali.to_ascii_digits(str(text if text is not None else "")).strip()
    s = s.replace("٬", "").replace(",", "").replace("٫", ".").replace(" ", "").replace("‏", "").replace("‎", "")
    if not s:
        return None
    m = re.fullmatch(r"\((.+)\)", s)
    if m:
        s = "-" + m.group(1)
    try:
        d = Decimal(s)
    except InvalidOperation:
        d = None
    if d is None or not d.is_finite():
        raise BusinessError(f"ردیف {jalali.to_fa_digits(line)}: «{what}» عدد نیست. چیزی ثبت نشد.")
    return d


def _text(value):
    """Codes and numbers may come as numbers: 101.0 → 101. Persian digits → Latin, so one code is always one code."""
    s = jalali.to_ascii_digits(str(value if value is not None else "")).strip()
    return s[:-2] if re.fullmatch(r"\d+\.0", s) else s


def _coded(code, message):
    """T-107c: the short code goes into the owner's log of refused uploads."""
    e = BusinessError(message)
    e.code = code
    return e


def parse(f) -> Parsed:
    """Reads the file. BusinessError (clear Persian message) when it is damaged, another layout, or has a bad row."""
    try:
        sheets = read_sheets(f)
    except BadWorkbook as e:
        raise _coded("damaged", BAD_FILE) from e
    for rows in sheets:
        head = _find_header(rows)
        if head:
            break
    else:
        raise _coded("columns", BAD_LAYOUT)
    start, layout, cols = head
    titles = COLUMNS[layout]
    out = Parsed(layout)
    for line, cells in rows[start + 1:]:
        if not any(str(cells.get(c) or "").strip() for c in cols.values()):
            continue
        row = {"line": line, "note": "", "group": "", "daily_no": "", "invoice_no": "", "club_credit": 0}
        if layout == Layout.SHORT:          # T-094: no money columns (has_money() is False for this layout)
            row.update({"unit_price": 0, "amount": 0, "discount": 0, "service": 0, "tax": 0, "total": 0})
        for name, col in cols.items():
            raw = cells.get(col)
            if name == "quantity":
                q = _number(raw, line, titles[name])
                if q is None or abs(q) > MAX_QTY:
                    raise BusinessError(f"ردیف {jalali.to_fa_digits(line)}: «{titles[name]}» درست نیست. چیزی ثبت نشد.")
                row[name] = q.quantize(Decimal("0.001"), ROUND_HALF_UP)
            elif name in MONEY:
                v = _number(raw, line, titles[name])
                if v is None and name in ("amount", "total"):       # missing data is never read as zero (a free row)
                    raise BusinessError(f"ردیف {jalali.to_fa_digits(line)}: «{titles[name]}» خالی است. چیزی ثبت نشد.")
                v = v or Decimal(0)
                if abs(v) > MAX_MONEY:
                    raise BusinessError(f"ردیف {jalali.to_fa_digits(line)}: «{titles[name]}» درست نیست. چیزی ثبت نشد.")
                row[name] = int(v.quantize(Decimal(1), ROUND_HALF_UP))
            else:
                text = str(raw or "").strip() if name in ("name", "group", "note") else _text(raw)
                row[name] = text[:LENGTHS[name]]
        if not row["code"]:
            raise BusinessError(f"ردیف {jalali.to_fa_digits(line)}: کد کالا خالی است. چیزی ثبت نشد.")
        if layout == Layout.INVOICE and not row["invoice_no"]:
            raise BusinessError(f"ردیف {jalali.to_fa_digits(line)}: شماره فاکتور خالی است. چیزی ثبت نشد.")
        # zero-price row (staff meals), shown separately; the short layout has no prices, so it is never «free»
        row["is_free"] = layout != Layout.SHORT and row["amount"] == 0 and row["total"] == 0
        out.rows.append(row)
    if not out.rows:
        raise BusinessError("این فایل هیچ ردیف فروشی ندارد. چیزی ثبت نشد.")
    return out


# ------------------------------------------------------------------ the file name

# Sepidz puts the time of the EXPORT in its own file names («… - 1405_10_04 19_08.xlsx»): that is not the night of the sales
_EXPORT_STAMP = re.compile(r"1[34]\d\d[_-]\d\d[_-]\d\d[ _T-]+\d\d[_:.-]\d\d(?!\d)")
_DATE = re.compile(r"(?<!\d)(1[34]\d\d)([-_./]?)(\d{1,2})(?:[-_./]?(\d{1,2}))?(?!\d)")


def guess_period(filename):
    """(kind, start) from the name, or (None, None): fatemi-1405-10-05 = one night, fatemi-1405-08 = the whole month."""
    name = _EXPORT_STAMP.sub(" ", jalali.to_ascii_digits(filename or "").rsplit(".", 1)[0])
    for m in _DATE.finditer(name):
        y, sep, mo, d = m.groups()
        if not sep and (len(mo) != 2 or (d and len(d) != 2)):
            continue
        try:
            start = jalali.parse(f"{y}/{mo}/{d or 1}")
        except ValueError:
            continue
        return (Kind.DAY if d else Kind.MONTH), start
    return None, None


def branch_in_name(filename, locations):
    """The branch named in the file name (code or Persian name), or None. Only for a warning — never decides the branch."""
    name = norm(filename).lower()
    return next((l for l in locations if l.code.lower() in name or norm(l.name) in name), None)


def period_label(kind, start: date):
    if kind == Kind.MONTH:
        jy, jm, _ = jalali.to_jalali(start)
        return f"{jalali.MONTHS[jm - 1]} {jalali.to_fa_digits(jy)}"
    return jalali.format_date(start, with_weekday=True)
