"""T-110 part D5 (owner, D-130): small sums per sales file, so «تحلیل فروش» of a month opens fast. Written by ONE function (`write`)
in the same transaction as the rows of the file. The rows of a file never change after saving (a correction is a new file), so
a sum cannot go stale; which files count is still decided live (services.live_files). `manage.py sales_sums` rebuilds them in
memory and compares; `--write` fills the files that have none.

`work_out` is THE ONE definition of a sale: not a staff row, not a row whose total is 0 (100 % discount; the short layout has no
amounts, its rows are sales by quantity), and not a receipt whose rows cancel each other out."""
from collections import defaultdict
from decimal import Decimal

from .models import Layout, SalesFile, SalesItemSum, SalesReceiptSum, SalesRow

SEP = "|"
FIELDS = ("invoice_no", "code", "name", "group", "unit_price", "quantity", "total", "is_free")


def work_out(file_id, layout, rows):
    """(item sums, receipt sums) of one file, not saved. rows = tuples of FIELDS."""
    short, invoices = layout == Layout.SHORT, layout == Layout.INVOICE
    sales = [r for r in rows if not r[7] and (short or r[6] != 0)]
    receipts = {}
    if invoices:
        for no, code, _, _, _, q, t, _ in sales:
            x = receipts.setdefault(no, [0, Decimal(0), set()])
            x[0] += t
            x[1] += q
            x[2].add(code)
        receipts = {no: x for no, x in receipts.items() if x[0] != 0}
        sales = [r for r in sales if r[0] in receipts]
    items = defaultdict(lambda: [Decimal(0), 0])
    for _, code, name, group, price, q, t, _ in sales:
        x = items[(code, name, group, price)]
        x[0] += q
        x[1] += t
    return ([SalesItemSum(file_id=file_id, code=c, name=n, group=g, unit_price=p, quantity=q, total=t) for (c, n, g, p), (q, t) in items.items()],
            [SalesReceiptSum(file_id=file_id, invoice_no=no, total=t, quantity=q, codes=SEP + SEP.join(sorted(c)) + SEP)
             for no, (t, q, c) in receipts.items()])


def of_rows(files):
    """{file id: work_out} read from the rows (files without stored sums, and the check)."""
    layouts, rows = {f.pk: f.layout for f in files}, defaultdict(list)
    for f, *r in SalesRow.objects.filter(file__in=list(layouts)).order_by("file_id", "line").values_list("file_id", *FIELDS).iterator(chunk_size=5000):
        rows[f].append(r)
    return {pk: work_out(pk, layout, rows[pk]) for pk, layout in layouts.items()}


def write(f, rows) -> None:
    """THE ONE writer: with the rows of a new file, in its transaction."""
    items, receipts = work_out(f.pk, f.layout, [tuple(getattr(r, k) for k in FIELDS) for r in rows])
    SalesItemSum.objects.bulk_create(items, batch_size=500)
    SalesReceiptSum.objects.bulk_create(receipts, batch_size=500)
    SalesFile.objects.filter(pk=f.pk).update(summed=True)
    f.summed = True


def items(files):
    """[(file, code, name, group, unit price, quantity, rial)]; a file without stored sums is worked out from its rows."""
    done, rest = [f.pk for f in files if f.summed], [f for f in files if not f.summed]
    out = list(SalesItemSum.objects.filter(file__in=done).order_by().values_list(
        "file_id", "code", "name", "group", "unit_price", "quantity", "total")) if done else []
    for pk, (found, _) in (of_rows(rest) if rest else {}).items():
        out += [(pk, x.code, x.name, x.group, x.unit_price, x.quantity, x.total) for x in found]
    return out


def receipts(files):
    """[(file, invoice number, rial, quantity, codes)]."""
    done, rest = [f.pk for f in files if f.summed], [f for f in files if not f.summed]
    out = list(SalesReceiptSum.objects.filter(file__in=done).order_by().values_list(
        "file_id", "invoice_no", "total", "quantity", "codes")) if done else []
    for pk, (_, found) in (of_rows(rest) if rest else {}).items():
        out += [(pk, x.invoice_no, x.total, x.quantity, x.codes) for x in found]
    return out


def compare(f) -> bool:
    """True when the stored sums of a file are exactly what its rows give."""
    a, b = of_rows([f])[f.pk]
    key_i = lambda x: (x.code, x.name, x.group, x.unit_price, Decimal(x.quantity), x.total)
    key_r = lambda x: (x.invoice_no, x.total, Decimal(x.quantity), x.codes)
    return (sorted(map(key_i, a)) == sorted(map(key_i, SalesItemSum.objects.filter(file=f)))
            and sorted(map(key_r, b)) == sorted(map(key_r, SalesReceiptSum.objects.filter(file=f))))
