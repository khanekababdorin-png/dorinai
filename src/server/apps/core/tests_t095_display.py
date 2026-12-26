"""T-095 (owner) part G — statements and charts, DISPLAY ONLY. Lunch + dinner POS of one branch on one day = one card
(other rows untouched, sums only for display); the charts in million toman with the unit; the site visits chart
(count above, exact date under every bar, Thursday / Friday marked, no zero before the first data); the site stats
(clicks per kind, per 100 visits, this week against the previous one). Invented data only."""
import datetime
from types import SimpleNamespace as NS

from django.test import SimpleTestCase

from apps.core.templatetags import ledger_merge as lm
from apps.home import charts
from apps.sitefeed import services as site


def pay(day, person, credit, kind="person_pos", void=False):
    return {"kind": "payment", "date": day, "credit": credit, "running": 0,
            "obj": NS(source_kind=kind, person_id=person, is_void=void)}


class PosMergeTests(SimpleTestCase):
    def test_lunch_and_dinner_one_card_others_separate(self):
        d1, d2 = datetime.date(2026, 12, 20), datetime.date(2026, 12, 21)
        rows = [pay(d2, 1, 300), pay(d2, 1, 200), pay(d2, 2, 50), pay(d1, 1, 100),
                pay(d2, 1, 70, kind="expense"), pay(d2, 1, 999, void=True)]
        out = lm.pos_days_central(rows)
        groups = [r for r in out if isinstance(r, dict) and r.get("group")]
        self.assertEqual(len(groups), 1)
        self.assertEqual((groups[0]["amount"], len(groups[0]["parts"])), (500, 2))
        self.assertEqual(len(out), 5)                     # 6 rows → the two POS of one day became one card
        self.assertEqual(sum(r["credit"] for r in rows), 1719)        # the records themselves never change

    def test_party_statement(self):
        loc_a, loc_b = NS(pk=1), NS(pk=2)
        d = datetime.date(2026, 12, 20)
        rows = [NS(kind="pos", day=d, location=loc_a, is_void=False, before_opening=False, amount=10),
                NS(kind="pos", day=d, location=loc_a, is_void=False, before_opening=False, amount=20),
                NS(kind="pos", day=d, location=loc_b, is_void=False, before_opening=False, amount=5)]
        out = lm.pos_days_party(rows)
        self.assertEqual(len(out), 2)
        self.assertEqual(out[0]["amount"], 30)


class ChartUnitTests(SimpleTestCase):
    def test_million_toman_axis(self):
        self.assertEqual(charts._million(120_000_000), "۱۲")         # 120 million rial = 12 million toman
        self.assertEqual(charts._million(15_000_000), "۱٫۵")
        self.assertEqual(charts._nice(95_000_000) % 10_000_000, 0)
        self.assertEqual(charts.UNIT, "میلیون تومان")

    def test_weekday_labels_one_line(self):
        ch = charts.Chart("weekday", "x")
        charts._layout(ch, 100_000_000, [charts.SHORT_WD[w] for w in charts.SAT_FIRST], one_line=True)
        self.assertEqual(len({y for _, y, _ in ch.xlabels}), 1)


class SiteChartTests(SimpleTestCase):
    def stats(self):
        to = datetime.date(2026, 12, 25)                 # a Friday
        days = []
        for n in range(20):
            d = to - datetime.timedelta(days=n)
            days.append({"date": d.isoformat(), "visits": 10,
                         "clicks": {"shahin": 3, "shahrara": 0, "fatemi": 1},
                         "kinds": {"shahin": {"tel": 1, "gmaps": 1, "neshan": 1},
                                   "shahrara": {"tel": 0, "gmaps": 0, "neshan": 0},
                                   "fatemi": {"tel": 1, "gmaps": 0, "neshan": 0}}})
        return {"to": to.isoformat(), "first_event": (to - datetime.timedelta(days=19)).isoformat(), "days": days}

    def test_last_30_days_no_zero_before_first_data_dates_and_weekend(self):
        ch = site.chart(self.stats(), "1m")
        self.assertEqual(len(ch["buckets"]), 20)                       # not 30: no zero days before the first data
        self.assertTrue(all("/" in b["label"] for b in ch["buckets"]))  # the exact date under every bar
        self.assertTrue(ch["buckets"][-1]["we"])                        # Friday
        self.assertEqual(site.PERIODS["1m"][0], 30)

    def test_clicks_split_per100_and_weeks(self):
        ch = site.chart(self.stats(), "1m")
        shahin = next(c for c in ch["clicks"] if c["code"] == "shahin")
        self.assertEqual((shahin["tel"], shahin["gmaps"], shahin["neshan"], shahin["total"]), (20, 20, 20, 60))
        self.assertEqual(ch["per100"], 40.0)                             # 80 clicks / 200 visits
        self.assertEqual(ch["week"]["visits"], (70, 70))
        self.assertEqual(ch["week"]["clicks"], (28, 28))

    def test_old_stored_copy_without_kinds(self):
        st = self.stats()
        for d in st["days"]:
            d.pop("kinds")
        shahin = next(c for c in site.chart(st, "1m")["clicks"] if c["code"] == "shahin")
        self.assertIsNone(shahin["tel"])                                 # «after the next update», never a zero
