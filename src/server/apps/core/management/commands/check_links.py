"""T-101 (owner, D-119): ONE read-only check of every linked place.

    python manage.py check_links

= check_central_links (cards / cash ↔ both central debts) + the other places: staff payments whose text names a
person but none / another is linked, inactive employees with an open period, open proposals / purchase requests older
than the last edit of their record, invoices sent from confirmed to pending by the ✎ editor, cash reports whose
customer debts have another date, branch goods invoices that differ from the money they made (T-110). Each with branch, date, amount and who changed it last. Never a salary. Each branch
is read inside ONE read-only snapshot; nothing is written. Exit code 1 when anything is found.
"""
from django.core.management.base import BaseCommand, CommandError

from apps.central.management.commands.check_central_links import collect, print_rows


class Command(BaseCommand):
    help = "بررسی فقط‌خواندنی همه‌ی پیوندها: کارت، صندوق، بدهی‌ها، پرسنل، پیشنهادها، فاکتورها (T-101)"

    def handle(self, *args, **opts):
        from apps.central.link_check import central_problems
        from apps.core.link_check import draft_problems, other_problems
        from apps.warehouse.bought import problems as bought_problems
        from apps.finance.management.commands.check_balances import read_only_snapshot
        found = collect([("مرکزی", central_problems), ("سایر", other_problems), ("فاکتور خرید", bought_problems)])
        from apps.core.link_check import employee_problems
        from apps.core.models import Location
        with read_only_snapshot():
            found += [("انبار", r) for r in draft_problems()]
            for kitchen in Location.objects.filter(kind=Location.Kind.KITCHEN):     # central staff (T-049)
                found += [("سایر", r) for r in employee_problems(kitchen)]
        for title, r in found:
            print_rows(self.stdout, title, [r])
        self.stdout.write(f"{len(found)} different. Nothing was written.")
        if found:
            raise CommandError("Some linked records differ — nothing was changed; the owner picks the right one.")
