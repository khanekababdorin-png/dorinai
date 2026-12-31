"""T-099 (owner) part A — the flows: a count is the stock at the END of its day (a waste of that day is inside it, the
message says so), an empty bain-marie / skewer box = «نداریم», waste with one tap (reason, day), the central purchase as
one job per page (supplier chips, last price prefilled), late load «دیروز / پریروز». Invented data only."""
from decimal import Decimal as D

from django.contrib.messages import get_messages
from django.urls import reverse
from django.utils import timezone

from apps.core import jalali

from . import purchases as wp, stock
from .models import StockWaste
from .tests_t093a import req
from .tests_t093b import T1
from .tests_t094 import Base


class WasteTests(Base):
    def waste_url(self):
        return f"/warehouse/{self.kitchen.code}/waste/?g=cold"

    def post(self, **data):
        self.login(self.owner)
        body = {"kind": "waste", "item": self.plain.pk, "qty": "0.5", "reason": "", "day": jalali.format_input(self.today)}
        body.update(data)
        return self.client.post(self.waste_url(), body)

    def test_a_waste_of_a_counted_day_does_not_lower_again_and_says_so(self):
        stock.save_counts(req(self.owner), self.kitchen, self.today, {self.plain: T1(2, "0")})
        before = stock.load(self.kitchen, [self.plain])[self.plain.pk].state(self.today).total
        r = self.post(reason_pick="خراب شد", day_pick="today")
        self.assertEqual(r.status_code, 302)
        text = " ".join(str(m) for m in get_messages(r.wsgi_request))
        self.assertIn("از قبل در بر دارد", text)
        self.assertNotIn("از موجودی کم شد", text)
        after = stock.load(self.kitchen, [self.plain])[self.plain.pk].state(self.today).total
        self.assertEqual(before, after)

    def test_a_waste_after_the_count_lowers_and_says_so(self):
        stock.save_counts(req(self.owner), self.kitchen, self.d[2], {self.plain: T1(2, "0")})
        r = self.post(reason_pick="افتاد", day_pick="today")
        text = " ".join(str(m) for m in get_messages(r.wsgi_request))
        self.assertIn("از موجودی کم شد", text)
        w = StockWaste.objects.get()
        self.assertEqual((w.reason, w.day, w.qty), ("افتاد", self.today, D("0.5")))

    def test_reason_and_day_with_one_tap_typed_text_wins(self):
        self.post(reason_pick="افتاد", reason="ریخت روی زمین", day_pick="yesterday")
        w = StockWaste.objects.get()
        self.assertEqual(w.reason, "ریخت روی زمین")
        self.assertEqual(w.day, timezone.localdate() - timezone.timedelta(days=1))

    def test_the_page_has_tiles_chips_and_back_waste_at_a_branch(self):
        self.login(self.mf)
        page = self.client.get(f"/warehouse/{self.f.code}/waste/?g=cold").content.decode()
        self.assertIn('class="wh-pick"', page)
        self.assertIn('name="reason_pick"', page)
        self.assertIn("?kind=back", page)                       # «پشت‌چرخی» on the same page


class BainTests(Base):
    def test_empty_bain_and_skewer_boxes_mean_none(self):
        self.plain.skewers_per_kg = D("3")
        self.plain.save()
        t = T1(2, "0")
        t.extras, t.factor = True, D("3")
        stock.save_counts(req(self.mf), self.f, self.d[2], {self.plain: t})
        c = stock.StockCount.objects.get(location=self.f, item=self.plain, day=self.d[2])
        self.assertFalse(stock.open_fields(c))
        self.assertIsNotNone(self.btotal())


class PurchasePageTests(Base):
    def test_one_job_per_page(self):
        self.login(self.cm)
        page = self.client.get(reverse("office:purchases")).content.decode()
        self.assertNotIn(reverse("office:purchase_amount"), page)          # T-107b (D-127): the owner only
        self.assertIn(reverse("office:purchase_return"), page)
        self.assertNotIn('id="amount-only"', page)
        self.assertNotIn('id="supplier-return"', page)
        self.assertIn('name="account" value=', page)              # supplier chips (radio)
        self.assertEqual(self.client.get(reverse("office:purchase_return")).status_code, 200)
        self.assertEqual(self.client.get(reverse("office:purchase_amount")).status_code, 403)
        self.login(self.owner)
        self.assertIn(reverse("office:purchase_amount"), self.client.get(reverse("office:purchases")).content.decode())
        self.assertEqual(self.client.get(reverse("office:purchase_amount")).status_code, 200)
        for code in ("fatemi",):
            self.login(self.mgr[code])
            self.assertEqual(self.client.get(reverse("office:purchase_amount")).status_code, 404)

    def test_last_price_is_in_the_catalog(self):
        cat = {c["id"]: c for c in wp.form_catalog(self.today)}
        self.assertIn("last", cat[self.plain.pk])
        self.assertIn("last_day", cat[self.plain.pk])

    def test_central_waste_return_choice_opens_the_one_return_page(self):
        self.login(self.cm)
        r = self.client.get(f"/warehouse/{self.kitchen.code}/waste/?g=cold&kind=return")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.url, reverse("office:purchase_return"))


class SaleFormTests(Base):
    def test_day_buttons_and_pack_steppers(self):
        self.login(self.cm)
        page = self.client.get(reverse("office:branch", args=[self.f.code])).content.decode()
        for word in ("امروز", "دیروز", "پریروز"):
            self.assertIn(f">{word}</button>", page)
        self.assertIn(jalali.format_input(timezone.localdate() - timezone.timedelta(days=2)), page)
        self.assertIn("data-step-for", page)
