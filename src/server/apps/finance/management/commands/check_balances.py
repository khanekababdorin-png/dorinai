"""T-071 (owner): READ-ONLY check that the fast page reading gives exactly the same figures as the day-by-day reading.

    python manage.py check_balances            # every branch, every card, every day from its opening to today
    python manage.py check_balances --days 90  # only the last 90 days (faster)

For every card: the daily closing balance, the card day (base, inflow, outflows, real balance) and the past-days
value from SourceLedger == computed_balance / card_day / card_balance; the card month strip == the same chain
computed day by day with computed_balance (_strip_direct, the pre-T-071 reading); every cash report day from the window == day_total day by day.
Nothing is written or "fixed": a difference is only reported (exit code 1). Nothing is stored by T-071, so there is
nothing to rebuild.
T-089 (owner, D-105): the card day and the past-days value now follow the real-balance chain (a day continues from the
last real balance, finance.services.expected_balance); both readings are compared here exactly as before, plus the
chain balance of each day (SourceLedger.expected == expected_balance). Still read only.
T-092 (owner): each branch is read inside ONE read-only snapshot (read_only_snapshot: PostgreSQL REPEATABLE READ READ
ONLY, always rolled back), so a record saved or deleted during the run is never a false difference; every DIFFERENT
line prints both values (fast / slow).
"""
from contextlib import contextmanager
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from apps.branch import cash
from apps.core import jalali
from apps.core.models import Location
from apps.finance import services


def _strip_direct(source, day):
    """Verification only: (total, counted, missing) of the card month strip read day by day with computed_balance —
    the pre-T-071 reading of finance.services.card_month_to_date (same chain), to compare the fast path against."""
    from apps.branch.services import mtd_days
    days = mtd_days(day)
    op = services.current_opening(source)
    start = op.start_date if op else None
    if start is not None:
        days = [d for d in days if d >= start]
    live = source.real_balances.filter(superseded_at__isnull=True)
    if start is not None:
        live = live.filter(day__gte=start)
    reals = dict(live.filter(day__gte=days[0], day__lte=day).values_list("day", "amount")) if days else {}
    prev = live.filter(day__lt=days[0]).order_by("-day").first() if days else None
    ref_amount, ref_day = (prev.amount, prev.day) if prev else (None, None)
    total = 0
    for d in sorted(reals):
        system = services.computed_balance(source, d)
        expected = system if ref_day is None else ref_amount + system - services.computed_balance(source, ref_day)
        total += reals[d] - expected
        ref_amount, ref_day = reals[d], d
    counted = len(reals)
    return (total if counted else None, counted, len(days) - counted)


class Command(BaseCommand):
    help = "بررسی فقط‌خواندنی: محاسبه‌ی سریع مانده‌ها دقیقاً برابر محاسبه‌ی روزبه‌روز است (T-071)"

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=0, help="only the last N days (0 = from each opening)")
        parser.add_argument("--changes", action="store_true",
                            help="T-089: list every card figure that differs between the old rule D-063 and D-105")

    def _changes(self, days):
        """T-089 (owner, D-105), READ ONLY: every card day whose shown «کسر / اضافه» (card page) or past-days balance
        differs between the replaced rule D-063 (after a day without a real balance: the pure system balance) and the
        new rule (the last real balance + entries since then). The month strip and every stored figure are unchanged;
        a difference not explained by «no real balance on the previous day» is reported as UNEXPECTED."""
        today = timezone.localdate()
        n, unexpected = 0, 0
        for loc in Location.objects.filter(kind=Location.Kind.BRANCH, branch_ops_enabled=True).order_by("pk"):
            sources = services.sources_of(loc)
            ledgers = services.ledgers_for(sources)
            for s in sources:
                led = ledgers[s.pk]
                first = led.start or (min(led._days) if led._days else today)
                if days:
                    first = max(first, today - timedelta(days=days - 1))
                d = first
                while d <= today:
                    prev = d - timedelta(days=1)
                    new = services.card_day(s, d, led)
                    # the D-063 base: last night's real, else the pure computed balance (opening = same as before)
                    old_base = new.base if new.base_kind in ("opening", "real") else led.computed(prev)
                    old_diff = None if new.real is None else new.real - (old_base + new.inflow - new.outflow)
                    old_past = led.real(d) if led.real(d) is not None else led.computed(d)
                    new_past = services.card_balance(s, d, led)[0]
                    for what, a, b in (("کسر/اضافه", old_diff, new.diff), ("مانده روز", old_past, new_past)):
                        if a != b:
                            n += 1
                            why = ("روز قبل موجودی واقعی ندارد؛ از آخرین موجودی واقعی "
                                   f"{jalali.format_date(new.base_day) if new.base_day else '—'} ادامه می‌دهد"
                                   if new.base_kind == "carried" or (what == "مانده روز" and led.real(d) is None)
                                   else "UNEXPECTED")
                            unexpected += why == "UNEXPECTED"
                            self.stdout.write(f"CHANGED: {loc.name} / {s.name} / {jalali.format_date(d)} / {what}: "
                                              f"{a} -> {b} ({why})")
                    d += timedelta(days=1)
        self.stdout.write(f"{n} figures change with D-105, {unexpected} unexpected. Nothing was written.")
        if unexpected:
            raise CommandError("Unexpected differences — nothing was changed; report this to the developer.")

    def handle(self, *args, days, changes=False, **opts):
        if changes:
            return self._changes(days)
        today = timezone.localdate()
        checked, diffs = 0, []
        for loc in Location.objects.filter(kind=Location.Kind.BRANCH, branch_ops_enabled=True).order_by("pk"):
            # T-092 (owner): both readings of ONE branch come from ONE read-only snapshot, so a record saved or deleted
            # while the check runs can never show up as a false difference. Nothing is ever written.
            with read_only_snapshot():
                checked += self._check_branch(loc, today, days, diffs)
            self.stdout.write(f"{loc.name}: done")
        for line in diffs[:50]:
            self.stdout.write(f"DIFFERENT: {line}")
        self.stdout.write(f"{checked} figures checked, {len(diffs)} different.")
        if diffs:
            raise CommandError("Some figures differ — nothing was changed; report this to the developer.")

    def _check_branch(self, loc, today, days, diffs):
        """Compare the fast and the day-by-day reading of one branch; a difference is appended to `diffs` WITH both
        values (T-092). Returns how many figures were compared."""
        checked = 0
        sources = services.sources_of(loc)
        ledgers = services.ledgers_for(sources)
        for s in sources:
            led = ledgers[s.pk]
            first = led.start or (min(led._days) if led._days else today)
            if days:
                first = max(first, today - timedelta(days=days - 1))
            d = first
            while d <= today:
                pairs = (("balance", led.computed(d), services.computed_balance(s, d)),
                         ("card", services.card_day(s, d, led), services.card_day(s, d)),
                         ("past", services.card_balance(s, d, led), services.card_balance(s, d)),
                         ("chain", led.expected(d), services.expected_balance(s, d)))     # T-089 (D-105)
                nxt = d + timedelta(days=1)
                if d == today or jalali.month_start(nxt) == nxt:     # month strip: today + each month's last day
                    cell = services.card_month_to_date(s, d, led)
                    pairs += (("strip", (cell.total, cell.counted, cell.missing), _strip_direct(s, d)),)
                for what, fast, slow in pairs:
                    checked += 1
                    if fast != slow:
                        diffs.append(f"{loc.name} / {s.name} / {jalali.format_date(d)} / {what}: "
                                     f"fast={fast!r} slow={slow!r}")
                d += timedelta(days=1)
        first = today - timedelta(days=(days or 400) - 1)
        w = cash.CashWindow(loc, first, today)
        d = first
        while d <= today:
            checked += 1
            fast, slow = cash.day_total(loc, d, w), cash.day_total(loc, d)
            if fast != slow:
                diffs.append(f"{loc.name} / گزارش صندوق / {jalali.format_date(d)}: fast={fast!r} slow={slow!r}")
            d += timedelta(days=1)
        return checked


class _ReadOnlyDone(Exception):
    """Raised at the end of a snapshot so its transaction is always rolled back (nothing can ever be written)."""


@contextmanager
def read_only_snapshot():
    """T-092 (owner): ONE consistent read-only snapshot. PostgreSQL: REPEATABLE READ + READ ONLY (every query of the
    block sees the same committed data; any write is refused by the database). SQLite (dev): one transaction — a
    reader keeps one consistent view until it ends. The block is always rolled back."""
    outer = not connection.in_atomic_block          # SET TRANSACTION must be the first statement of a real transaction
    try:
        with transaction.atomic():
            if connection.vendor == "postgresql" and outer:
                with connection.cursor() as c:
                    c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            yield
            raise _ReadOnlyDone
    except _ReadOnlyDone:
        pass
