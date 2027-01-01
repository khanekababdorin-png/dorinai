"""T-110 part D5: `manage.py sales_sums` compares the small sums of every sales file with its rows (writes nothing; exit code 1 when
one differs). `--write` fills only the files that have no sums yet."""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.salesfiles import sums
from apps.salesfiles.models import SalesFile


class Command(BaseCommand):
    help = "جمع‌های کوچک فایل‌های فروش را با ردیف‌هایشان مقایسه می‌کند (T-110)"

    def add_arguments(self, parser):
        parser.add_argument("--write", action="store_true")

    def handle(self, *args, write=False, **opts):
        filled = different = 0
        for f in SalesFile.objects.order_by("pk").iterator():
            if f.summed:
                if not sums.compare(f):
                    different += 1
                    self.stdout.write(f"file {f.pk} ({f.period_start}): different")
            elif write:
                with transaction.atomic():
                    sums.write(f, list(f.rows.all()))
                filled += 1
        none = SalesFile.objects.filter(summed=False).count()
        self.stdout.write(f"{different} different, {filled} filled, {none} without sums (read from their rows).")
        if different:
            raise CommandError("Some sums differ from the rows; nothing was changed.")
