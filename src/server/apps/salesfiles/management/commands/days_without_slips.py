"""T-107c (owner, D-128), READ ONLY: how many days before the update have a cash report without «کل فیش», per branch.
Nothing is filled for them; the days are only listed (dates, no amounts).  manage.py days_without_slips [--days]"""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.branch.cash import CashWindow, day_total
from apps.branch.models import CashClosing
from apps.core import jalali
from apps.salesfiles import services


class Command(BaseCommand):
    help = "Read only: older days whose cash report has no «کل فیش» (never filled from a sales file)."

    def add_arguments(self, parser):
        parser.add_argument("--days", action="store_true", help="also print the dates")

    def handle(self, *args, **opts):
        since = services.slips_since() or timezone.localdate()
        self.stdout.write(f"before {jalali.to_ascii_digits(jalali.format_input(since))}")
        for loc in services.branches():
            first = (CashClosing.objects.filter(location=loc, is_void=False).order_by("business_date")
                     .values_list("business_date", flat=True).first())
            days = []
            if first and first < since:
                w, d = CashWindow(loc, first, since - timedelta(days=1)), first
                while d < since:
                    t = day_total(loc, d, w)
                    if t.has_report and not t.typed:
                        days.append(d)
                    d += timedelta(days=1)
            self.stdout.write(f"{loc.code}: {len(days)}")
            if opts["days"]:
                for d in days:
                    self.stdout.write("  " + jalali.to_ascii_digits(jalali.format_input(d)))
