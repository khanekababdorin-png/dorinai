"""/migration-dry-run snapshot (T-018). Run INSIDE `manage.py shell` against a COPY of the dev DB:

    DORIN_SQLITE_PATH=<copy> python manage.py shell -c "exec(open(r'<this file>', encoding='utf-8').read())"

Prints key figures as stable 'key = value' lines (diff-able): table counts, branch -> central balance per branch,
computed balance of every main source, balance of every supplier account. Each section is computed by the app's
own services; if the code needs a column this schema does not have yet, the section prints 'n/a (<error>)'.
Read-only: it never writes. Refuses to run on the live/dev database under data/."""
import os

from django.conf import settings
from django.db import connection
from django.utils import timezone

db = os.path.normcase(os.path.abspath(str(settings.DATABASES["default"]["NAME"])))
data_dir = os.path.normcase(os.path.abspath(os.path.join(str(settings.BASE_DIR), "..", "..", "data")))
if db.startswith(data_dir):
    raise SystemExit(f"REFUSED: {db} is under data/ (live/dev DB). Use a copy.")

today = timezone.localdate()
out = [f"# db = {db}", f"# day = {today.isoformat()}"]


def section(name, fn):
    try:
        out.extend(fn())
    except Exception as e:          # newer code on an older schema
        connection.close()
        out.append(f"{name} = n/a ({type(e).__name__}: {str(e).splitlines()[0][:120]})")


def counts():
    tables = connection.introspection.table_names()
    with connection.cursor() as c:
        rows = []
        for t in sorted(tables):
            if t.split("_")[0] in ("core", "accounts", "branch", "finance", "parties", "central", "personnel", "files"):
                c.execute(f'SELECT COUNT(*) FROM "{t}"')
                rows.append(f"count.{t} = {c.fetchone()[0]}")
        return rows


def central_balances():
    from apps.central import services as central
    from apps.core.models import Location
    return [f"central.{l.code} = {central.balance(l).balance}"
            for l in Location.objects.filter(branch_ops_enabled=True).order_by("code")]


def sources():
    from apps.branch.models import PaymentSource
    from apps.finance import services as finance
    return [f"source.{s.location.code}.{s.code} = {finance.computed_balance(s, today)}"
            for s in PaymentSource.objects.select_related("location").order_by("location__code", "code")]


def accounts():
    from apps.parties import services as parties
    from apps.parties.models import PartyAccount
    rows = []
    for a in PartyAccount.objects.select_related("counterparty", "location").order_by("counterparty__name", "location_id"):
        acc = parties.account(a)
        where = a.location.code if a.location_id else "central"
        rows.append(f"account.{a.counterparty.name}.{where} = active:{a.is_active} balance:{acc.balance} "
                    f"payments_all:{acc.payments_all} invoices:{acc.invoices}")
    return rows


section("counts", counts)
section("central", central_balances)
section("source", sources)
section("account", accounts)
print("\n".join(out))
