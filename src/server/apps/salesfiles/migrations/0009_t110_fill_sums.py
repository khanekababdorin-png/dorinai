"""T-110 part D5: the small sums of the files saved before version 2.2, worked out from their rows (data only; the rows and files are
not changed). The same rule as salesfiles.sums.work_out, written here because a migration reads the historical models."""
from collections import defaultdict
from decimal import Decimal

from django.db import migrations


def fill(apps, schema_editor):
    File, Row = apps.get_model("salesfiles", "SalesFile"), apps.get_model("salesfiles", "SalesRow")
    Item, Receipt = apps.get_model("salesfiles", "SalesItemSum"), apps.get_model("salesfiles", "SalesReceiptSum")
    for pk, layout in list(File.objects.filter(summed=False).order_by("pk").values_list("pk", "layout")):
        rows = Row.objects.filter(file_id=pk, is_free=False)
        rows = rows if layout == "short" else rows.exclude(total=0)
        rows = list(rows.order_by("line").values_list("invoice_no", "code", "name", "group", "unit_price", "quantity", "total"))
        receipts = {}
        if layout == "invoice":
            for no, code, _, _, _, q, t in rows:
                x = receipts.setdefault(no, [0, Decimal(0), set()])
                x[0], x[1] = x[0] + t, x[1] + q
                x[2].add(code)
            receipts = {no: x for no, x in receipts.items() if x[0] != 0}
            rows = [r for r in rows if r[0] in receipts]
        items = defaultdict(lambda: [Decimal(0), 0])
        for _, code, name, group, price, q, t in rows:
            x = items[(code, name, group, price)]
            x[0], x[1] = x[0] + q, x[1] + t
        Item.objects.bulk_create([Item(file_id=pk, code=c, name=n, group=g, unit_price=p, quantity=q, total=t)
                                  for (c, n, g, p), (q, t) in items.items()], batch_size=500)
        Receipt.objects.bulk_create([Receipt(file_id=pk, invoice_no=no, total=t, quantity=q, codes="|" + "|".join(sorted(c)) + "|")
                                     for no, (t, q, c) in receipts.items()], batch_size=500)
        File.objects.filter(pk=pk).update(summed=True)


def empty(apps, schema_editor):
    """Back: the sums are only derived figures."""
    apps.get_model("salesfiles", "SalesItemSum").objects.all().delete()
    apps.get_model("salesfiles", "SalesReceiptSum").objects.all().delete()
    apps.get_model("salesfiles", "SalesFile").objects.update(summed=False)


class Migration(migrations.Migration):
    dependencies = [("salesfiles", "0008_t110_file_sums")]
    operations = [migrations.RunPython(fill, empty)]
