"""T-102 (owner, D-120) — «سهم خروج‌ها»: the opening is money already WITHDRAWN (always added, never «مانده»), a start
date inside a month, the opening form's total amounts and its live preview (the same calculation as the page).
Invented amounts and fixed past dates only."""
import re
from unittest import mock

from django.urls import reverse

from apps.core import jalali
from apps.core.models import AuditLog
from apps.warehouse.tests_t093a import req
from . import shares
from .models import ShareOpening
from .tests_t100 import T100Base, jd

T = jd(1405, 9, 20)                    # «today» of these tests (Azar 20)
AZAR1, DEY1, ABAN1 = jd(1405, 9, 1), jd(1405, 10, 1), jd(1405, 8, 1)
NEXT = jd(1405, 10, 12)                # a day of the next month


def today(day=T):
    return mock.patch("django.utils.timezone.localdate", return_value=day)


def main_text(html):
    """The page's own content (the header menu and footer are not the share page)."""
    body = html.split('class="page-head', 1)[1]
    return re.sub(r"<[^>]+>", " ", body)


class Base(T100Base):
    def figures(self, group, day=T):
        v = shares.view(group, day)
        return v, {r.side.letters: (r.before, r.month, r.total, r.per_share, r.red, r.need) for r in v.rows}

    def amounts(self, group, **by_letters):
        return {s.pk: by_letters.get(s.letters, 0) for s in group.sides.all()}


class OpeningIsWithdrawnTests(Base):
    def test_group1_owner_example(self):
        """A 100, F 100, M 600, no exits: per share 100, 50, 200; M red; A 100 more, F 300 more. M takes 30: M 630,
        per share 210; A 110 more, F 320 more."""
        self.open_at(self.g1, AZAR1, {"A": 100, "F": 100, "M": 600})
        v, f = self.figures(self.g1)
        self.assertEqual([f[c][2:] for c in "AFM"], [(100, 100, False, 100), (100, 50, False, 300),
                                                     (600, 200, True, 0)])
        self.assertEqual([f[c][0] for c in "AFM"], [100, 100, 600])        # «برداشت ماه‌های قبل» = the opening
        self.ex(self.shahin, "M", 30, day=jd(1405, 9, 10))
        v, f = self.figures(self.g1)
        self.assertEqual(f["M"][1:4], (30, 630, 210))
        self.assertEqual((f["A"][5], f["F"][5]), (110, 320))

    def test_every_group_opening_exits_next_month_and_month_before(self):
        # each exit counts in ONE group only (Shahrara has no branch group), so the three cases do not mix
        cases = ((self.g1, {"A": 100, "F": 100, "M": 600}, ("M", self.br["shahrara"], 30)),
                 (self.g2, {"O": 50, "AFM": 300}, ("O", self.shahin, 20)),
                 (self.g3, {"H": 30, "AFM": 170}, ("H", self.fatemi, 15)))
        for g, op, (who, loc, amount) in cases:
            with self.subTest(group=g.code):
                self.open_at(g, AZAR1, op)
                v, f = self.figures(g)                                          # opening only
                for c, a in op.items():
                    self.assertEqual(f[c][:3], (a, 0, a))
                self.assertTrue(v.level or any(x[4] for x in f.values()))
                self.ex(loc, who if who != "AFM" else "A", amount, day=jd(1405, 9, 5))      # opening + exits
                v, f = self.figures(g)
                self.assertEqual(f[who][:3], (op[who], amount, op[who] + amount))
                v, f = self.figures(g, NEXT)                                     # next month: moved to «قبل»
                self.assertEqual(f[who][:3], (op[who] + amount, 0, op[who] + amount))
                v, f = self.figures(g, jd(1405, 8, 15))                          # the month before the start
                self.assertFalse(v.balanced)
                self.assertTrue(v.before_start)
                self.assertTrue(all(r.total is None and not r.red for r in v.rows))

    def test_mid_month_start_labels_and_gap(self):
        start = jd(1405, 9, 7)
        for g, who, loc in ((self.g1, "M", self.shahin), (self.g2, "O", self.shahin), (self.g3, "H", self.fatemi)):
            with self.subTest(group=g.code):
                self.open_at(g, start, {who: 100})
                self.ex(loc, who, 50, day=jd(1405, 9, 3))                       # before the start, same month
                self.ex(loc, who, 20, day=jd(1405, 9, 9))
                v, f = self.figures(g)
                self.assertEqual(v.mid_start, start)
                self.assertEqual(f[who][:3], (100, 20, 120))                     # the 50 is in no figure …
                gap = shares.start_gap(g)
                self.assertEqual((gap.first, gap.start), (AZAR1, start))
                self.assertEqual(dict(gap.rows)[shares.side_label(g.sides.get(letters=who))], 50)   # … and is shown
                self.assertIsNone(shares.view(g, NEXT).mid_start)
        self.open_at(self.g1, AZAR1, {"M": 100})                                 # a 1st: no gap, no split labels
        self.assertIsNone(shares.start_gap(self.g1))
        self.assertIsNone(shares.view(self.g1, T).mid_start)

    def test_live_update_of_gap_and_months(self):
        start = jd(1405, 9, 7)
        self.open_at(self.g1, start, {"M": 100})
        e = self.ex(self.shahin, "M", 50, day=jd(1405, 9, 3))
        self.assertEqual(dict(shares.start_gap(self.g1).rows)[shares.side_label(self.side(self.g1, "M"))], 50)
        e.exit_date = jd(1405, 9, 8)                                              # moved after the start
        e.save()
        self.assertIsNone(shares.start_gap(self.g1))
        self.assertEqual(self.figures(self.g1)[1]["M"][1], 50)
        e.is_void = True
        e.save()
        self.assertEqual(self.figures(self.g1)[1]["M"][1], 0)


class ExistingOpeningsUnchangedTests(Base):
    """Before / after: the same openings and exits give exactly the T-100 figures (this test also passes on the
    T-101 code of shares.py — checked in T-102 by running it against `git show 651e1b6:…/shares.py`)."""

    def test_figures_identical(self):
        self.open_at(self.g1, ABAN1, {"A": 100, "F": 100, "M": 600})
        self.open_at(self.g2, jd(1405, 8, 10), {"O": 40, "AFM": 90})
        self.open_at(self.g3, AZAR1, {"H": 0, "AFM": 0})
        self.ex(self.shahin, "M", 300, day=jd(1405, 8, 20))
        self.ex(self.shahin, "O", 70, day=jd(1405, 8, 25))
        self.ex(self.fatemi, "A", 45, day=jd(1405, 9, 2))
        self.ex(self.fatemi, "H", 15, day=jd(1405, 9, 4))
        self.ex(self.br["shahrara"], "F", 210, day=jd(1405, 9, 6))
        got = {}
        for g in (self.g1, self.g2, self.g3):
            for day in (jd(1405, 8, 15), T):
                v = shares.view(g, day)
                got[(g.code, day.isoformat())] = [(r.side.letters, r.before, r.month, r.total, r.per_share, r.red,
                                                   r.need) for r in v.rows]
        # by hand: group 1 Aban: M 600 + 300 (Shahin, Aban 20); Azar: before = opening + Aban. Group 2 (start Aban 10,
        # inside Aban): O 40 + 70 = 110 → 110 / 25 = 4.4; Dorin 90 + 300 = 390 → 5.2 red, O needs 130 − 110 = 20.
        # Group 3 (start Azar 1): Aban is before the start; Azar H 15 → 1 (red), Dorin 45 → 0.53, needs 85 − 45 = 40.
        self.assertEqual(got, {
            ("dorin", "2026-11-06"): [("A", 100, 0, 100, 100, False, 200), ("F", 100, 0, 100, 50, False, 500),
                                      ("M", 600, 300, 900, 300, True, 0)],
            ("dorin", "2026-12-11"): [("A", 100, 45, 145, 145, False, 155), ("F", 100, 210, 310, 155, False, 290),
                                      ("M", 900, 0, 900, 300, True, 0)],
            ("branch-o", "2026-11-06"): [("O", 40, 70, 110, 4, False, 20), ("AFM", 90, 300, 390, 5, True, 0)],
            ("branch-o", "2026-12-11"): [("O", 110, 0, 110, 4, False, 20), ("AFM", 390, 0, 390, 5, True, 0)],
            ("branch-h", "2026-11-06"): [("H", None, 0, None, None, False, None),
                                         ("AFM", None, 0, None, None, False, None)],
            ("branch-h", "2026-12-11"): [("H", 0, 15, 15, 1, True, 0), ("AFM", 0, 45, 45, 1, False, 40)],
        })


class PageTextTests(Base):
    def page(self, user, day=T):
        self.login(user)
        with today():
            r = self.client.get(reverse("exits:shares") + "?date=" + jalali.format_input(day))
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def test_labels_for_every_role_and_no_remaining_word(self):
        for g in (self.g1, self.g2, self.g3):
            self.open_at(g, jd(1405, 9, 7), {})
        self.ex(self.shahin, "A", 110, day=jd(1405, 9, 3))                       # a gap in groups 1 and 2
        self.ex(self.shahin, "F", 230, day=jd(1405, 9, 9))
        for u in (self.owner, self.partner, self.o_mgr, self.h_mgr):
            with self.subTest(user=u.username):
                html = self.page(u)
                text = main_text(html)
                self.assertNotIn("مانده", text)
                if u == self.owner:              # T-104 (D-123): the detailed lines are the owner's only
                    self.assertIn("جمع برداشت", text)
                    self.assertIn("برداشت پیش از", text)                       # the start is on the 7th
                    self.assertIn("برداشت از", text)
                else:
                    self.assertNotIn("جمع برداشت", text)
                    self.assertIn("برداشت این ماه (به نسبت سهم)", text)
                if u != self.h_mgr:                                              # Fatemi: all level (no exits)
                    self.assertIn("برای برابر شدن", text)
                if u in (self.o_mgr, self.h_mgr):
                    self.assertNotIn("بررسی</a>", html)                         # never the owner's line
                    self.assertNotIn("۱۱۰", html)                               # A's exit before the start
                    for name in ("A", "F", "M"):
                        self.assertNotIn(f'<p class="share-side__name">{shares.letter_name(name)}</p>', html)
                elif u == self.owner:
                    self.assertIn(reverse("exits:share_settings", args=["dorin"]), html)
                    self.assertIn("فقط اگر در مبلغ شروع آمده باشند", html)
                else:
                    self.assertNotIn("فقط اگر در مبلغ شروع آمده باشند", html)
        html = self.page(self.owner, NEXT)                                        # another month: normal labels
        self.assertIn("برداشت ماه‌های قبل", main_text(html))
        self.assertIn("برداشت این ماه", main_text(html))

    def test_settings_page_labels(self):
        self.login(self.owner)
        with today():
            html = self.client.get(reverse("exits:share_settings", args=["dorin"])).content.decode()
        self.assertIn("کل برداشت", html)
        self.assertIn("تقسیم‌نشده بر سهم", html)
        self.assertNotIn("مانده", main_text(html))
        self.assertIn(f'value="{jalali.format_input(AZAR1)}"', html)            # no opening: the 1st, editable


class PreviewTests(Base):
    def preview(self, user, group, start, **amounts):
        self.login(user)
        q = {"start_date": jalali.format_input(start) if start else ""}
        for s in group.sides.all():
            q[f"side_{s.pk}"] = amounts.get(s.letters, "")
        with today():
            return self.client.get(reverse("exits:share_preview", args=[group.code]), q)

    def test_preview_equals_page_after_saving_every_group(self):
        cases = ((self.g1, {"A": 100, "F": 100, "M": 600}, (self.shahin, "M", 30)),
                 (self.g2, {"O": 50, "AFM": 300}, (self.shahin, "O", 20)),
                 (self.g3, {"H": 30, "AFM": 170}, (self.fatemi, "F", 15)))
        for g, op, (loc, who, amount) in cases:
            with self.subTest(group=g.code):
                self.ex(loc, who, amount, day=jd(1405, 9, 9))                    # an exit since the start
                counts = (ShareOpening.objects.count(), AuditLog.objects.count())
                r = self.preview(self.owner, g, jd(1405, 9, 7), **{k: str(v) for k, v in op.items()})
                self.assertEqual(r.status_code, 200)
                self.assertEqual(counts, (ShareOpening.objects.count(), AuditLog.objects.count()))   # writes nothing
                pv = [(x.side.letters, x.before, x.month, x.total, x.per_share, x.red, x.need) for x in r.context["preview"]["v"].rows]
                self.open_at(g, jd(1405, 9, 7), op)
                saved = [(x.side.letters, x.before, x.month, x.total, x.per_share, x.red, x.need)
                         for x in shares.view(g, T).rows]
                self.assertEqual(pv, saved)
                with today():
                    page = self.client.get(reverse("exits:shares") + "?date=" + jalali.format_input(T))
                self.assertEqual([(x.side.letters, x.before, x.month, x.total, x.per_share, x.red, x.need) for x in
                                  next(v for v in page.context["views"] if v.group.pk == g.pk).rows], pv)

    def test_typed_per_dang_is_visible_before_saving(self):
        r = self.preview(self.owner, self.g1, AZAR1, A="100", F="50", M="200")
        rows = {x.side.letters: x for x in r.context["preview"]["v"].rows}
        self.assertEqual([rows[c].per_share for c in "AFM"], [100, 25, 67])
        self.assertTrue(rows["A"].red)
        self.assertFalse(ShareOpening.objects.exists())

    def test_empty_invalid_after_month_and_other_roles(self):
        r = self.preview(self.owner, self.g1, AZAR1, A="100", F="", M="abc")
        self.assertContains(r, "برای پیش‌نمایش بنویسید")
        self.assertContains(r, "کل برداشت")
        self.assertNotIn("v", r.context["preview"])
        r = self.preview(self.owner, self.g1, None, A="1", F="1", M="1")
        self.assertContains(r, "تاریخ شروع")
        r = self.preview(self.owner, self.g1, DEY1, A="1", F="1", M="1")         # after the current month
        self.assertContains(r, "بدون مقایسه")
        for u in (self.partner, self.o_mgr, self.h_mgr, self.cm, self.acct):
            self.assertEqual(self.preview(u, self.g2, AZAR1, O="1", AFM="1").status_code, 404, u.username)
        self.client.logout()
        self.assertNotEqual(self.client.get(reverse("exits:share_preview", args=["dorin"])).status_code, 200)

    def test_amounts_saved_exactly_as_typed(self):
        self.login(self.owner)
        data = {"form": "opening", "start_date": jalali.format_input(AZAR1), "note": ""}
        for s in self.g1.sides.all():
            data[f"side_{s.pk}"] = {"A": "1,000", "F": "2,000", "M": "3,000"}[s.letters]
        with today():
            r = self.client.post(reverse("exits:share_settings", args=["dorin"]), data)
        self.assertEqual(r.status_code, 302)
        op = shares.current_opening(self.g1)
        self.assertEqual({self.g1.sides.get(pk=int(k)).letters: v for k, v in op.amounts.items()},
                         {"A": 1000, "F": 2000, "M": 3000})


class StartFromMonthFirstTests(Base):
    def test_same_amounts_new_version_logged_undo_owner_only(self):
        self.open_at(self.g1, jd(1405, 9, 7), {"A": 100, "F": 100, "M": 600})
        self.ex(self.shahin, "M", 50, day=jd(1405, 9, 3))
        old = shares.current_opening(self.g1)
        self.login(self.owner)
        with today():
            page = self.client.get(reverse("exits:share_settings", args=["dorin"]))
        self.assertContains(page, "شروع از اول ماه")
        self.assertContains(page, "۵۰")
        for u in (self.partner, self.o_mgr):
            self.login(u)
            self.assertEqual(self.client.post(reverse("exits:share_settings", args=["dorin"]),
                                              {"form": "month_first"}).status_code, 404)
        self.assertEqual(shares.current_opening(self.g1).pk, old.pk)
        logs = AuditLog.objects.filter(action="share.opening").count()
        self.login(self.owner)
        r = self.client.post(reverse("exits:share_settings", args=["dorin"]), {"form": "month_first"})
        self.assertEqual(r.status_code, 302)
        new = shares.current_opening(self.g1)
        self.assertNotEqual(new.pk, old.pk)
        self.assertEqual((new.start_date, new.amounts, new.previous_id), (AZAR1, old.amounts, old.pk))
        self.assertEqual(AuditLog.objects.filter(action="share.opening").count(), logs + 1)
        self.assertEqual(self.figures(self.g1)[1]["M"][:3], (600, 50, 650))      # the 50 now counts
        self.assertIsNone(shares.start_gap(self.g1))
        shares.undo_opening(req(self.owner), self.g1)
        back = shares.current_opening(self.g1)
        self.assertEqual((back.start_date, back.amounts), (old.start_date, old.amounts))
        with self.assertRaises(shares.BusinessError):                            # no opening: nothing to move
            shares.start_from_month_first(req(self.owner), self.g2)
        self.open_at(self.g2, AZAR1, {})
        with self.assertRaises(shares.BusinessError):                            # already a 1st
            shares.start_from_month_first(req(self.owner), self.g2)
