"""T-081 (owner, D-098): website comments + statistics on the owner dashboard. FAKE data only — the network is never
used (services._opener is replaced). Checks: owner only (server), «هنوز وصل نشده», HTTPS + key only in a header,
at most one fetch per 10 minutes, last good copy on failure, size limit, plain text only, seen after opening, charts
with «از تاریخ … ثبت شده», dashboard never fetches."""
import datetime
import json
import urllib.error
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.branch.tests import PW
from apps.core import jalali
from apps.core.models import Location
from . import services
from .models import SiteComment, SiteFeedState

KEY = "k" * 40
URL = "https://feed.example.invalid/site-feed.php"
CONF = override_settings(SITE_FEED_URL=URL, SITE_FEED_KEY=KEY)


class FakeResp:
    def __init__(self, body):
        self.body = body

    def read(self, n=-1):
        return self.body if n is None or n < 0 else self.body[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeOpener:
    def __init__(self, *bodies):
        self.bodies, self.calls = list(bodies), []

    def open(self, req, timeout=None):
        self.calls.append((req, timeout))
        b = self.bodies.pop(0)
        if isinstance(b, Exception):
            raise b
        return FakeResp(b)


def feed(items=(), days=None, first=None, total=None, has_more=False):
    today = timezone.localdate()
    return json.dumps({
        "ok": True, "version": 1, "generated_at": "x", "timezone": "Asia/Tehran",
        "comments": {"items": list(items), "total": total if total is not None else len(items), "has_more": has_more},
        "stats": {"first_event": (first or today - datetime.timedelta(days=10)).isoformat(),
                  "from": (today - datetime.timedelta(days=365)).isoformat(), "to": today.isoformat(),
                  "days": days if days is not None else [
                      {"date": (today - datetime.timedelta(days=2)).isoformat(), "visits": 41,
                       "clicks": {"shahrara": {"tel": 3, "gmaps": 1, "neshan": 0},
                                  "fatemi": {"tel": 2, "gmaps": 0, "neshan": 1},
                                  "shahin": {"tel": 0, "gmaps": 0, "neshan": 0},
                                  "unknown": {"tel": 5, "gmaps": 0, "neshan": 0}}},
                      {"date": today.isoformat(), "visits": 9, "clicks": {}}]},
    }, ensure_ascii=False).encode("utf-8")


def comment(i, msg="غذا عالی بود", **kw):
    return {"id": i, "time": "2026-12-22 21:14:03", "kind": "نظر", "branch": "شعبه فاطمی", "name": "", "phone": "",
            "message": msg, **kw}


class Base(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("t_owner81", password=PW, role=Role.OWNER)
        self.partner = User.objects.create_user("t_partner81", password=PW, role=Role.PARTNER)
        self.cm = User.objects.create_user("t_cm81", password=PW, role=Role.CENTRAL_MANAGER)
        self.acct = User.objects.create_user("t_acct81", password=PW, role=Role.ACCOUNTANT)
        loc = Location.objects.filter(kind=Location.Kind.BRANCH, branch_ops_enabled=True).first()
        self.mgr = User.objects.create_user("t_mgr81", password=PW, role=Role.BRANCH_MANAGER, location=loc)

    def login(self, user):
        self.client.logout()
        self.assertTrue(self.client.login(username=user.username, password=PW))

    def panel(self, opener=None, period="1m"):
        with mock.patch.object(services, "_opener", return_value=opener or FakeOpener()):
            return self.client.get(reverse("sitefeed:panel") + f"?period={period}").content.decode()


class AccessTests(Base):
    def test_owner_only_on_the_server(self):
        urls = [reverse("sitefeed:panel"), reverse("sitefeed:page"), reverse("sitefeed:comments")]
        for u in (self.partner, self.mgr, self.cm, self.acct):
            self.login(u)
            for url in urls:
                self.assertIn(self.client.get(url).status_code, (403, 404), (u.username, url))
        self.client.logout()
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 302)
        self.login(self.owner)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_not_configured_message_and_no_fetch(self):
        self.login(self.owner)
        op = FakeOpener()
        # T-088: one clear sentence (what is missing + the restart step), never the key
        NOT_CONNECTED = "برنامه‌ی در حال اجرا به سایت وصل نیست"
        with override_settings(SITE_FEED_URL="", SITE_FEED_KEY=""):
            self.assertIn(NOT_CONNECTED, self.panel(op))
            self.assertIn("systemctl restart dorin", self.panel(op))
        with override_settings(SITE_FEED_URL="http://feed.example.invalid/site-feed.php", SITE_FEED_KEY=KEY):
            self.assertIn(NOT_CONNECTED, self.panel(op))                  # never over plain HTTP
            self.assertNotIn(KEY, self.panel(op))
        with override_settings(SITE_FEED_URL=URL, SITE_FEED_KEY=""):
            self.assertIn(NOT_CONNECTED, self.panel(op))
        self.assertEqual(op.calls, [])


@CONF
class FetchTests(Base):
    def test_key_only_in_header_https_get_short_timeout_never_shown(self):
        self.login(self.owner)
        op = FakeOpener(feed([comment(2), comment(1)]))
        page = self.panel(op)
        self.assertEqual(len(op.calls), 1)
        req, timeout = op.calls[0]
        self.assertTrue(req.full_url.startswith("https://"))
        self.assertNotIn(KEY, req.full_url)
        self.assertEqual(req.get_method(), "GET")
        self.assertEqual(req.unredirected_hdrs.get("X-dorin-key"), KEY)      # not copied on a redirect
        self.assertNotIn("X-dorin-key", req.headers)
        self.assertLessEqual(timeout, 10)
        self.assertNotIn(KEY, page)
        self.assertEqual(SiteComment.objects.count(), 2)
        st = SiteFeedState.objects.get()
        self.assertNotIn(KEY, json.dumps(st.stats) + st.last_error)
        for url in (reverse("sitefeed:page"), reverse("sitefeed:comments"), reverse("owner:dashboard")):
            self.assertNotIn(KEY, self.client.get(url).content.decode())

    def test_at_most_once_every_10_minutes_then_only_newer(self):
        self.login(self.owner)
        op = FakeOpener(feed([comment(5), comment(4)]), feed([comment(7)]))
        self.panel(op)
        self.panel(op)
        self.client.get(reverse("sitefeed:comments"))
        self.assertEqual(len(op.calls), 1)                                   # within 10 minutes: no second fetch
        SiteFeedState.objects.update(last_attempt_at=timezone.now() - datetime.timedelta(minutes=11))
        self.panel(op)
        self.assertEqual(len(op.calls), 2)
        self.assertIn("after=5", op.calls[1][0].full_url)                     # only newer comments asked for
        self.assertEqual(sorted(SiteComment.objects.values_list("remote_id", flat=True)), [4, 5, 7])

    def test_failure_keeps_last_good_copy_with_its_date(self):
        self.login(self.owner)
        op = FakeOpener(feed([comment(1, "اولین نظر")]), urllib.error.URLError("down"))
        self.panel(op)
        SiteFeedState.objects.update(last_attempt_at=timezone.now() - datetime.timedelta(minutes=11))
        page = self.panel(op)
        st = SiteFeedState.objects.get()
        self.assertEqual(st.last_error, "unreachable")
        self.assertIn("آخرین داده‌ی دریافت‌شده", page)
        self.assertIn("اولین نظر", page)
        self.assertIn("رشد بازدید", page)                                    # stats still from the last copy

    def test_size_limit_bad_answer_and_redirect_refused(self):
        self.login(self.owner)
        big = b'{"ok": true, "x": "' + b"a" * (services.MAX_BYTES + 10) + b'"}'
        self.panel(FakeOpener(big))
        self.assertEqual(SiteFeedState.objects.get().last_error, "too_large")
        SiteFeedState.objects.update(last_attempt_at=None)
        self.panel(FakeOpener(b'{"ok": false, "error": "forbidden"}'))
        self.assertEqual(SiteFeedState.objects.get().last_error, "bad_data")
        SiteFeedState.objects.update(last_attempt_at=None)
        self.panel(FakeOpener(urllib.error.HTTPError(URL, 403, "Forbidden", {}, None)))
        self.assertEqual(SiteFeedState.objects.get().last_error, "http_403")
        with self.assertRaises(services.FeedError):
            services._NoRedirect().redirect_request(None, None, 302, "", {}, "http://evil.invalid/")
        self.assertEqual(SiteComment.objects.count(), 0)

    def test_paging_to_older_when_has_more(self):
        self.login(self.owner)
        op = FakeOpener(feed([comment(300), comment(299)], has_more=True), feed([comment(10)], has_more=False))
        self.panel(op)
        self.assertIn("before=299", op.calls[1][0].full_url)
        self.assertEqual(SiteComment.objects.count(), 3)


class CheckCommandTests(Base):
    def test_check_command_never_prints_the_key(self):
        from io import StringIO
        from django.core.management import call_command
        out = StringIO()
        with override_settings(SITE_FEED_URL="", SITE_FEED_KEY=""):
            call_command("site_feed_check", stdout=out)
        self.assertIn("NOT CONFIGURED", out.getvalue())
        out = StringIO()
        with CONF, mock.patch.object(services, "_opener", return_value=FakeOpener(feed([comment(1)]))):
            call_command("site_feed_check", stdout=out)
        self.assertIn("OK: comments total 1", out.getvalue())
        self.assertNotIn(KEY, out.getvalue())
        self.assertEqual(SiteComment.objects.count(), 0)                      # stores nothing
        out = StringIO()
        with CONF, mock.patch.object(services, "_opener", return_value=FakeOpener(urllib.error.URLError("x"))):
            call_command("site_feed_check", stdout=out)
        self.assertIn("FAILED: unreachable", out.getvalue())


@CONF
class CommentDisplayTests(Base):
    def test_plain_text_only_new_marked_then_seen(self):
        self.login(self.owner)
        evil = "<script>alert(1)</script> <a href=\"http://x.invalid\">بزنید</a> " + "ب" * 5000
        self.panel(FakeOpener(feed([comment(2, evil, name="<b>علی</b>"), comment(1, "قبلی")])))
        c = SiteComment.objects.get(remote_id=2)
        self.assertEqual(len(c.message), services.CUT["message"])            # size limited
        dash = self.client.get(reverse("owner:dashboard")).content.decode()
        note = dash.split('id="site-notice"', 1)[1].split("</li>", 1)[0]     # T-084: «منتظر شما» chip
        self.assertNotIn("hidden", note.split(">", 1)[0])
        self.assertIn(f">{jalali.to_fa_digits('2')}</b>", note)
        self.assertIn(reverse("sitefeed:comments"), note)                    # one tap opens the comments
        page = self.client.get(reverse("sitefeed:comments")).content.decode()
        self.assertNotIn("<script>alert", page)
        self.assertNotIn('href="http://x.invalid"', page)
        self.assertNotIn("<b>علی</b>", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertEqual(page.count('class="pill pill--warn">جدید'), 2)
        self.assertLess(page.index("&lt;script&gt;"), page.index("قبلی"))    # newest first
        self.assertIn(jalali.format_date(datetime.date(2026, 12, 22)), page)  # Jalali date
        page = self.client.get(reverse("sitefeed:comments")).content.decode()
        self.assertNotIn('class="pill pill--warn">جدید', page)              # seen after opening
        dash = self.client.get(reverse("owner:dashboard")).content.decode()
        self.assertIn("hidden", dash.split('id="site-notice"', 1)[1].split(">", 1)[0])

    def test_dashboard_itself_never_fetches(self):
        self.login(self.owner)
        op = FakeOpener()
        with mock.patch.object(services, "_opener", return_value=op), \
                mock.patch.object(services, "fetch", side_effect=AssertionError("no fetch on the dashboard")):
            r = self.client.get(reverse("owner:dashboard"))
        self.assertEqual(r.status_code, 200)
        self.assertIn(f'data-load-panel="{reverse("sitefeed:panel")}"', r.content.decode())


@CONF
class ChartTests(Base):
    def test_numbers_and_dates_are_readable(self):
        """T-107c part 4 (owner): 16px text; the columns are wide enough for it, so the chart scrolls and never shrinks."""
        from pathlib import Path
        from django.conf import settings
        css = (Path(settings.BASE_DIR) / "static/css/app.css").read_text(encoding="utf-8")
        for name in ("n", "d"):
            rule = css.split(f".site-bars__{name} {{", 1)[1].split("}", 1)[0]
            self.assertIn("font-size: var(--t-min)", rule)
        for visits in (7, 1234):
            days = [{"date": f"2026-12-{d:02d}", "visits": visits, "clicks": {}} for d in range(1, 24)]
            for p in ("1m", "3m", "6m", "1y"):
                ch = services.chart({"to": "2026-12-23", "first_event": "2026-12-01", "days": days}, p)
                xs = sorted(b["cx"] for b in ch["buckets"])
                step = min((b - a for a, b in zip(xs, xs[1:])), default=ch["width"])
                self.assertGreaterEqual(step, max(24, 10 * len(str(ch["peak"]))), (visits, p))
                self.assertEqual(ch["width"], step * len(xs))
                self.assertGreaterEqual(min(b["ty"] for b in ch["buckets"]), 16)          # the highest count is not cut
                self.assertGreaterEqual(ch["height"] - ch["base_y"], 100)                 # room for a turned «۱۴۰۵/۱۰/۰۵»

    def test_charts_periods_partial_note_and_branch_clicks(self):
        self.login(self.owner)
        page = self.panel(FakeOpener(feed()), period="3m")
        first = timezone.localdate() - datetime.timedelta(days=10)
        from apps.core.templatetags.fa import jdate
        self.assertIn(f"از تاریخ {jdate(first)} ثبت شده", page)
        st = SiteFeedState.objects.get().stats
        for p in services.PERIODS:
            ch = services.chart(st, p)
            self.assertEqual(ch["visits_total"], 50, p)
            self.assertEqual({c["code"]: c["total"] for c in ch["clicks"]}, {"shahin": 0, "shahrara": 4, "fatemi": 3})
            self.assertTrue(ch["partial"])
        self.assertEqual(len(services.chart(st, "1m")["buckets"]), 11)      # daily, only from the first event
        for key in services.PERIODS:
            self.assertIn(f"?period={key}", page)
        self.assertIn("<svg", page)
        self.assertNotIn("<script", page)
        self.assertNotIn("http", page.replace(reverse("sitefeed:page"), ""))  # no outside link / library
        self.assertIn("شهرآرا", page)

    def test_no_events_yet(self):
        self.assertTrue(services.chart({"to": "2026-12-23", "first_event": None, "days": []}, "1m")["empty"])
        self.assertIsNone(services.chart({}, "1m"))
