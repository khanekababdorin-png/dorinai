"""T-081 (owner, D-098): one READ-ONLY test of the website feed — `manage.py site_feed_check`.
Prints only: is it configured, the host name, the result code and counts. NEVER prints the key or the answer text.
Stores nothing (no comment, no state change)."""
import urllib.parse

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.sitefeed import services


class Command(BaseCommand):
    help = "T-081: test the website feed once (read only; the key is never printed)."

    def handle(self, *args, **opts):
        if not services.configured():
            self.stdout.write("NOT CONFIGURED: DORIN_SITE_FEED_URL (https://...) and DORIN_SITE_FEED_KEY are needed in .env")
            return
        host = urllib.parse.urlsplit(settings.SITE_FEED_URL).hostname or "?"
        self.stdout.write(f"address host: {host} (key set: yes, {len(settings.SITE_FEED_KEY)} characters)")
        try:
            data = services.fetch({"limit": 1, "days": 7})
        except services.FeedError as e:
            self.stdout.write(f"FAILED: {e.code}")
            return
        comments = data.get("comments") or {}
        stats = services.clean_stats(data.get("stats"))
        self.stdout.write(f"OK: comments total {services._int(comments.get('total'))}, "
                          f"first event {stats.get('first_event') or 'none'}, days with events (7) {len(stats.get('days', []))}")
        # T-088: this command reads .env itself; the running service read it when it started
        self.stdout.write("NOTE: if the dashboard still says the app is not connected, restart the service once: "
                          "systemctl restart dorin")
