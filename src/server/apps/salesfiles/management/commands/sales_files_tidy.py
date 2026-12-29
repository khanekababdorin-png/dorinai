"""T-105 (owner, D-121) — replaces the T-093f version: give EVERY stored sales file the name of its sales date in its
branch folder (sales/<branch>/1405-10-02.xlsx, month 1405-08.xlsx, a second live file of the same date -2, replaced /
voided files sales/<branch>/old/…), and list the dates the app would find for the files already uploaded.

* Default = REHEARSAL: prints what would happen; nothing is written, nothing is moved.
* --apply: the files are MOVED (renamed) to their names — only names and folders change, never the bytes — and the
  record follows in the same transaction (salesfiles.names; an error puts the files back). One audit entry per file.
  - a record whose file is not at its path is first found by its SHA-256 in the branch folder (repair); a record whose
    file is nowhere stops the run before anything is moved;
  - files in sales/ that no record points to (the originals the T-093f command left behind, half-finished moves) are
    moved to sales-old-names/ — never deleted (they stay in the nightly uploads backup), so the tidy folders and the PC
    copy have no duplicate under an old name;
  - the DATE CHECK only marks a disagreement for the owner («منتظر شما», `flag`); it never changes a date: a date
    change of a file with a stock effect needs the owner's confirmation.
* Safe to run twice: a second run finds nothing to move.
Run on a COPY of the data first (DORIN_UPLOAD_DIR / database of the copy), then on the real data with the owner."""
import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.core import audit, jalali
from apps.core.money import format_amount
from apps.salesfiles import dating, names
from apps.salesfiles.models import DateSource, Kind, SalesFile

OLD_NAMES = "sales-old-names"


def _fa(d):
    return jalali.to_ascii_digits(jalali.format_input(d)) if d else "-"


class Command(BaseCommand):
    help = "Sales files: names by sales date + date check (rehearsal unless --apply; nothing is ever deleted)."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="really move the files and mark date disagreements")

    def handle(self, *args, apply=False, **opts):
        self.apply = apply
        files = list(SalesFile.objects.select_related("location").order_by("location__code", "period_start", "pk"))
        self._repair(files)
        moved = self._names(files)
        leftovers = self._leftovers()
        flagged = self._dates(files)
        mode = "applied" if apply else "rehearsal (nothing written; add --apply)"
        self.stdout.write(f"names: {moved} file(s) to move; leftovers: {leftovers}; dates to check: {flagged} — {mode}")

    # -------------------------------------------------------------- 1. a record whose file is not at its path
    def _repair(self, files):
        lost = []
        for s in files:
            if s.file.name and os.path.exists(names._abs(s.file.name)):
                continue
            found = names.repair(s)
            if not found:
                lost.append(s)
                continue
            self.stdout.write(f"repair #{s.pk}: {s.file.name} -> {found} (same SHA-256)")
            if self.apply:
                with transaction.atomic():
                    SalesFile.objects.filter(pk=s.pk).update(file=found)
                    audit.log(None, "sales.tidy_name", obj=s, location=s.location, before={"file": s.file.name},
                              after={"file": found}, summary=f"manage.py sales_files_tidy — مسیر فایل فروش #{s.pk} درست شد")
            s.file.name = found
        if lost:
            raise CommandError("file missing, nothing changed: " + ", ".join(f"#{s.pk} {s.file.name}" for s in lost))

    # -------------------------------------------------------------- 2. names by sales date
    def _names(self, files):
        groups = {}
        for s in files:
            groups.setdefault(s.location_id, (s.location, []))[1].append(s)
        total = 0
        for loc, items in groups.values():
            plan = {}
            keys = {(s.kind, s.period_start) for s in items if s.is_live}
            for kind, start in keys:
                plan.update(names.targets(loc, kind, start))
            plan.update(names.targets(loc, extra=[s for s in items if not s.is_live]))
            todo = [(s, plan[s.pk]) for s in items if plan.get(s.pk) and plan[s.pk] != s.file.name]
            for s, new in todo:
                self.stdout.write(f"#{s.pk} {s.file.name} -> {new}")
            total += len(todo)
            if not self.apply or not todo:
                continue
            journal = names.Journal()
            try:
                with transaction.atomic():
                    for kind, start in keys:
                        names.place(loc, journal, kind=kind, start=start)
                    names.place(loc, journal, files=[s for s in items if not s.is_live])
                    for s, new in todo:
                        audit.log(None, "sales.tidy_name", obj=s, location=loc, before={"file": s.file.name},
                                  after={"file": new}, summary=f"manage.py sales_files_tidy — نام فایل فروش #{s.pk}: {new}")
            except BaseException:
                journal.undo()
                raise
        return total

    # -------------------------------------------------------------- 3. files no record points to
    def _leftovers(self):
        root = names._abs("sales")
        if not os.path.isdir(root):
            return 0
        used = names.referenced()
        n = 0
        for folder, _dirs, files in os.walk(root):
            for f in files:
                p = os.path.join(folder, f)
                rel = os.path.relpath(p, settings.MEDIA_ROOT).replace(os.sep, "/")
                if rel in used:
                    continue
                n += 1
                dst = os.path.join(settings.MEDIA_ROOT, OLD_NAMES, os.path.relpath(p, root))
                self.stdout.write(f"leftover {rel} -> {OLD_NAMES}/{os.path.relpath(p, root).replace(os.sep, '/')}")
                if self.apply:
                    base, i = dst, 2
                    while os.path.exists(dst):                       # never overwrite
                        dst = f"{base}.{i}"
                        i += 1
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    os.rename(p, dst)
        return n

    # -------------------------------------------------------------- 4. the date the app would find (never changed here)
    def _dates(self, files):
        n = 0
        for s in files:
            if not (s.is_live and s.kind == Kind.DAY) or s.date_source == DateSource.OWNER:
                continue
            v = dating.decide(s.location, [dating.clue_of_file(s)], skip={s.pk})[s.pk]
            cash = dating.cash_days(s.location, s.period_start, s.period_start).get(s.period_start)
            diff = ("کل فیش ثبت نشده" if not cash or cash.slips is None
                    else f"diff {format_amount(s.total - cash.slips)}")
            same = (not v.held) and v.day == s.period_start
            self.stdout.write(f"date #{s.pk} {s.location.code} {s.original_name}: now {_fa(s.period_start)}, "
                              f"suggested {_fa(v.day)}{' (doubtful)' if v.held else ''}, {diff} — {v.note}")
            if same:
                continue
            n += 1
            if self.apply:
                flag = f"پیشنهاد: {jalali.format_date(v.day, with_weekday=True)}. {v.note}"[:300]
                SalesFile.objects.filter(pk=s.pk).update(flag=flag, suggest={**v.suggest, "day": str(v.day)})
        return n
