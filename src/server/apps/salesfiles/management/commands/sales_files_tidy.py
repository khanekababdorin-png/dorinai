"""T-093f (owner): give sales files saved before T-093f (sales/<code>/<Gregorian yyyy/mm>/<random>.xlsx) the tidy name
sales/<code>/<Jalali yyyy-mm>/<code>_<Jalali date>.xlsx.

* Default = rehearsal: only prints what would happen; nothing is written.
* --apply: each file is COPIED to its tidy name, the copy is checked byte for byte (SHA-256), and only then the record
  points to it (one audit entry per file). The original is NEVER deleted or changed: it stays where it was.
* Files already tidy are skipped, so a second run does nothing. A file whose original is missing stops the run with a
  clear message before anything is written.
Run on a COPY of the data first (DORIN_UPLOAD_DIR / database of the copy), then on the real data with the owner."""
import hashlib

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.core import audit
from apps.salesfiles.models import SalesFile, sales_name


def is_tidy(s) -> bool:
    base = sales_name(s.location.code, s.kind, s.period_start)[:-len(".xlsx")]
    return s.file.name == base + ".xlsx" or (s.file.name.startswith(base + "_v") and s.file.name.endswith(".xlsx"))


def digest(storage, name):
    with storage.open(name, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


class Command(BaseCommand):
    help = "Tidy names for sales files saved before T-093f (rehearsal unless --apply; originals are never deleted)."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="really copy and point the records to the copies")

    def handle(self, *args, apply=False, **opts):
        todo = [s for s in SalesFile.objects.select_related("location").order_by("created_at", "pk") if not is_tidy(s)]
        for s in todo:
            if not s.file.storage.exists(s.file.name):
                raise CommandError(f"original missing, nothing changed: #{s.pk} {s.file.name}")
        done, planned = 0, set()
        for s in todo:
            storage, old = s.file.storage, s.file.name
            n = 1                                           # the next free tidy name (never an existing file)
            while (new := sales_name(s.location.code, s.kind, s.period_start, n)) in planned or storage.exists(new):
                n += 1
            planned.add(new)
            self.stdout.write(f"#{s.pk} {old} -> {new}")
            if not apply:
                continue
            with storage.open(old, "rb") as f:
                saved = storage.save(new, f)
            if saved != new or digest(storage, saved) != digest(storage, old):
                raise CommandError(f"copy differs, record #{s.pk} not changed (copy left at {saved})")
            with transaction.atomic():
                SalesFile.objects.filter(pk=s.pk, file=old).update(file=saved)
                audit.log(None, "sales.tidy_name", obj=s, location=s.location, before={"file": old}, after={"file": saved},
                          summary=f"manage.py sales_files_tidy — نام مرتب برای فایل فروش #{s.pk}: {saved} (فایل اصلی سر جایش ماند)")
            done += 1
        mode = "applied" if apply else "rehearsal (nothing written; add --apply)"
        self.stdout.write(f"{len(todo)} file(s) to tidy, {done} done — {mode}")
