"""T-101 (owner, D-119): READ-ONLY check of the links between cards, cash reports and both central debts.

    python manage.py check_central_links

Lists every live document where the amount, date or void state differs between an expense, its central payment and
its barat («پرداخت به تأمین‌کننده‌ی مرکزی», a card payment to central), and every cash report whose «پوز X» rows
«بابت حساب مرکزی» differ from their central payments: branch, date, supplier, each amount, difference, dates, other
live payments from the same expense, who changed it last and when, and whether it lies before the branch's current
start date («قبل از شروع» = it does not change today's balance). Exit code 1 when anything is found.
Each branch is read inside ONE read-only snapshot (finance check_balances.read_only_snapshot); nothing is written.
"""
from django.core.management.base import BaseCommand, CommandError

from apps.core import jalali
from apps.core.models import Location


def print_rows(out, title, rows):
    for r in rows:
        day = jalali.format_input(r["date"]) if r.get("date") else "بدون تاریخ"
        out.write(f"DIFFERENT [{title}]: {r['branch']} / {day} / {r['kind']}"
                  + (f" / {r['supplier']}" if r.get("supplier") else "")
                  + f" / {r['why']} / {r['amounts']} / اختلاف {r['difference']:,}"
                  + f" / تاریخ‌ها {r['dates']}"
                  + (f" / پرداخت‌های دیگر از همین هزینه {r['others']}" if r.get("others") else "")
                  + f" / آخرین تغییر: {r['last']}"
                  + (" / قبل از شروع" if r.get("before_start") else ""))


def collect(parts):
    """Runs every (title, function(location)) part for every branch, each branch in one read-only snapshot."""
    from apps.finance.management.commands.check_balances import read_only_snapshot
    found = []
    for loc in Location.objects.filter(kind=Location.Kind.BRANCH).order_by("pk"):
        with read_only_snapshot():
            for title, fn in parts:
                found += [(title, r) for r in fn(loc)]
    return found


class Command(BaseCommand):
    help = "بررسی فقط‌خواندنی: هزینه، تسویه و پرداخت به مرکزی و ردیف‌های گزارش صندوق یکی هستند (T-101)"

    def handle(self, *args, **opts):
        from apps.central.link_check import central_problems
        found = collect([("مرکزی", central_problems)])
        for title, r in found:
            print_rows(self.stdout, title, [r])
        self.stdout.write(f"{len(found)} different. Nothing was written.")
        if found:
            raise CommandError("Some linked records differ — nothing was changed; the owner picks the right figure.")
