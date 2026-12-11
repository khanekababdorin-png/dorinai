"""Write the latest published website version (or --release N) as a static site folder, e.g. for upload to the host.
It only writes files locally; it never uploads anything."""
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.website import services
from apps.website.models import SiteRelease


class Command(BaseCommand):
    help = "Export a published website release to a folder (no upload)."

    def add_arguments(self, parser):
        parser.add_argument("--release", type=int)
        parser.add_argument("--out", required=True)

    def handle(self, *args, **opts):
        rel = (SiteRelease.objects.filter(number=opts["release"]).first() if opts["release"]
               else services.latest_release())
        if rel is None:
            raise CommandError("هیچ نسخه‌ی منتشرشده‌ای وجود ندارد.")
        out = services.export_release(rel, Path(opts["out"]))
        self.stdout.write(f"نسخه‌ی {rel.number} در {out} نوشته شد.")
