"""T-110 part H (D-130): the data of the 3D sales display. Invented data, results by hand."""
import datetime
import json
import re
from pathlib import Path
from unittest import mock

from django.test import TestCase

from apps.branch.cash import DayTotal, day_total
from apps.core.models import Location
from apps.home import stage
from apps.home.tests import BRANCHES, D, HomeBase, NAMES

M = 10_000_000                                       # rial = 1 million toman
DAY = datetime.date(2026, 12, 30)                    # Wednesday 9 Dey 1405: the week began on Saturday 26 December
STATIC = Path(__file__).resolve().parents[2] / "static"


def ago(n):
    return DAY - datetime.timedelta(days=n)


class Figures(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.locs = {c: Location.objects.get(code=c) for c in BRANCHES}

    def build(self, sales, *, boss=True, codes=BRANCHES):
        """sales = {(code, day): million toman, or None = no report, or ("half", n) = an incomplete report}; default 100."""
        def fake(loc, day, window=None):
            v = sales.get((loc.code, day), 100)
            if v is None:
                return DayTotal(day=day)
            half = isinstance(v, tuple)
            return DayTotal(day=day, has_report=True, complete=not half, sales=(v[1] if half else v) * M, over_short=0)
        locs = [self.locs[c] for c in codes]
        with mock.patch.object(stage, "day_total", fake):
            return stage.build(DAY, False, locs, {l.pk: None for l in locs}, boss)

    def test_night_and_percent(self):
        d = self.build({("fatemi", DAY): 120, ("shahin", DAY): 90})
        v = d["all"]["night"]
        self.assertEqual((v["big"], v["unit"], v["exact"]), ("۳۱۰", "میلیون تومان", "۳٬۱۰۰٬۰۰۰٬۰۰۰ ریال"))
        self.assertEqual(v["delta"]["text"], "▲ ۳٪ بیشتر از چهارشنبهٔ قبل")
        self.assertEqual({c["id"]: c["sub"]["text"] for c in v["cols"]}, {"fatemi": "▲ ۲۰٪", "shahin": "▼ ۱۰٪", "shahrara": "برابر"})
        self.assertEqual([len(f) for f in (v["foot"], d["all"]["week"]["foot"])], [3, 0])
        self.assertEqual(len(d["branches"]["fatemi"]["views"]["night"]["nights"]), 7)

    def test_missing_is_never_zero(self):
        d = self.build({("shahin", DAY): None})
        v = d["all"]["night"]
        self.assertEqual((v["big"], v["note"]), ("۲۰۰", "۱ گزارش کامل نیست یا ثبت نشده"))
        self.assertEqual(v["delta"]["text"], "برابر با چهارشنبهٔ قبل (فقط شب‌های کامل)")        # 200 against 200, never against 300
        col = next(c for c in v["cols"] if c["id"] == "shahin")
        self.assertEqual((col["v"], col["t"], col["sub"], col["p"]), (None, "ثبت نشده", None, None))
        night = d["branches"]["shahin"]["nights"][DAY.isoformat()]
        self.assertEqual((night["v"], night["big"], night["state"], night["delta"]), (None, "", "داده ثبت نشده", None))
        everything = self.build({(c, DAY): None for c in BRANCHES})["all"]["night"]
        self.assertEqual((everything["big"], everything["state"], everything["delta"]), ("", "داده ثبت نشده", None))

    def test_incomplete_is_shown_but_not_compared(self):
        d = self.build({("fatemi", DAY): ("half", 30)})
        night = d["branches"]["fatemi"]["nights"][DAY.isoformat()]
        self.assertEqual((night["big"], night["state"], night["delta"], night["p"]), ("۳۰", "ناقص", None, None))
        week = d["branches"]["fatemi"]["views"]["week"]["sum"]
        self.assertEqual((week["big"], week["delta"]["text"]), ("۴۳۰", "برابر با همین روزهای هفتهٔ قبل (فقط شب‌های کامل)"))
        # the other side missing: no comparison with zero either
        d = self.build({("fatemi", ago(7)): None})
        self.assertIsNone(d["branches"]["fatemi"]["nights"][DAY.isoformat()]["delta"])

    def test_week_and_month(self):
        d = self.build({("fatemi", ago(i)): 110 for i in range(0, 5)})
        v = d["branches"]["fatemi"]["views"]
        self.assertEqual((len(v["week"]["nights"]), v["week"]["sum"]["big"], v["week"]["sum"]["delta"]["short"]), (5, "۵۵۰", "▲ ۱۰٪"))
        self.assertEqual((len(v["month"]["nights"]), v["month"]["sum"]["big"]), (9, "۹۵۰"))
        self.assertEqual(v["month"]["sum"]["delta"]["text"], "▲ ۶٪ بیشتر از همین روزهای ماه قبل")
        self.assertEqual((d["all"]["month"]["big"], d["all"]["month"]["unit"]), ("۲٫۷۵", "میلیارد تومان"))

    def test_manager_gets_only_amounts_and_the_own_branch(self):
        d = self.build({("fatemi", DAY): 120}, boss=False, codes=("fatemi",))
        text = json.dumps(d, ensure_ascii=False)
        self.assertEqual((d["all"], list(d["branches"])), ({}, ["fatemi"]))
        for word in ("٪", "ماه قبل", "shahin", "shahrara", "شاهین", "شهرآرا"):
            self.assertNotIn(word, text)
        views = d["branches"]["fatemi"]
        self.assertEqual(views["nights"][DAY.isoformat()]["delta"]["text"], "▲ ۲۰ میلیون تومان بیشتر از چهارشنبهٔ قبل")
        self.assertIsNone(views["views"]["month"]["sum"]["delta"])
        self.assertEqual(views["nights"][DAY.isoformat()]["title"], "فروش دیشب شما")

    def test_rounding(self):
        for value, want in ((9_994_999_999, ("۹۹۹", "میلیون تومان")), (10_050_000_000, ("۱٫۰۱", "میلیارد تومان")), (14_999_999, ("۱", "میلیون تومان")),
                            (5_000_000, ("۵۰۰", "هزار تومان")), (0, ("۰", "ریال"))):
            u = stage.unit_of(value)
            self.assertEqual((stage.rounded(value, u), u[1]), want, value)


class OnThePage(HomeBase):
    def data(self, html):
        return json.loads(re.search(r'<script id="s3-data" type="application/json">(.*?)</script>', html, re.S).group(1))

    def test_each_role_and_the_same_figures_as_before(self):
        self.save_cash("shahin", "50,000,000", "54,000,000")
        self.save_cash("fatemi", "30,000,000", "30,000,000")
        t = {c: day_total(self.locs[c], D) for c in BRANCHES}
        for u in (self.owner, self.partner):
            html = self.page(u)
            d = self.data(html)
            self.assertEqual({c["id"]: c["v"] for c in d["all"]["night"]["cols"]}, {c: t[c].sales if t[c].has_report else None for c in BRANCHES})
            self.assertEqual(set(d["branches"]), set(BRANCHES))
            self.assertIn("کسر ", json.dumps(d["all"]["night"]["foot"], ensure_ascii=False))
            self.assertIn("data-s3-tiles", html)                                # the tiles stay in the page for no WebGL / no scripts
            self.assertIn("data-s3 hidden", html)
            self.assertNotIn('id="sales-shahin"', html)
            self.assertEqual(html.count('href="/sales-analysis/">تحلیل فروش'), 1)
        for code in BRANCHES:
            d = self.data(self.page(self.mgr[code]))
            text = json.dumps(d, ensure_ascii=False)
            self.assertEqual(list(d["branches"]), [code])
            self.assertEqual(d["branches"][code]["nights"][D.isoformat()]["v"], t[code].sales if t[code].has_report else None)
            for other in set(BRANCHES) - {code}:
                self.assertNotIn(other, text)
                self.assertNotIn(NAMES[other], text)
            self.assertNotIn("٪", text)

    def test_the_script_keeps_its_promises(self):
        js = (STATIC / "js" / "salestage.js").read_text(encoding="utf-8")
        self.assertIn("prefers-reduced-motion", js)
        self.assertIn("if(!Stage.probe($('stage')))return;", js)                # no WebGL: the page is not touched
        self.assertLess(js.index("if(!Stage.probe("), js.index("tiles.hidden=true"))
        self.assertIn("webglcontextlost", js)
        for bad in ("http://", "https://", "innerHTML", "setInterval", "import "):
            self.assertNotIn(bad, js)
