"""T-099 (owner) part A — the simple warehouse pages: menus («انبار» a main item once), the owner's home (review box,
four jobs), «موجودی همه‌جا», «کسری و اضافه» (rial for owner / partners only), «تنظیمات انبار», job tiles of each place.
Invented data only."""
from decimal import Decimal as D

from django.urls import reverse

from apps.central.models import CentralInvoice  # noqa: F401  (models load)

from . import stock
from .tests_t093a import req
from .tests_t093b import T1
from .tests_t094 import Base


def labels(r):
    return [i["label"] for i in r.context["nav_items"]]


class MenuTests(Base):
    def test_warehouse_is_a_main_item_once_for_every_role(self):
        cases = ((self.owner, "/owner/"), (self.mf, f"/branch/{self.f.code}/cash/"), (self.cm, "/warehouse/"),
                 (self.acct, "/warehouse/"))
        for u, url in cases:
            self.login(u)
            r = self.client.get(url)
            self.assertEqual(labels(r).count("انبار"), 1, u.username)
        self.login(self.mf)
        r = self.client.get(f"/branch/{self.f.code}/more/")
        self.assertNotIn(f'href="/warehouse/{self.f.code}/"', r.content.decode())   # not under «بیشتر» any more

    def test_central_manager_menu_is_four_items(self):
        self.login(self.cm)
        r = self.client.get("/warehouse/")
        self.assertEqual(labels(r), ["شعبه‌ها", "خرید", "انبار", "بیشتر"])
        self.assertEqual([i["label"] for i in r.context["nav_items"] if i["active"]], ["انبار"])
        more = self.client.get(reverse("office:more"))
        self.assertEqual(more.status_code, 200)
        self.assertIn("پرسنل مرکزی", more.content.decode())
        self.assertIn("قرض کالا", more.content.decode())
        page = self.client.get(reverse("office:branch", args=[self.f.code]))
        self.assertEqual([i["label"] for i in page.context["nav_items"] if i["active"]], ["شعبه‌ها"])
        self.assertIn('aria-label="شعب"', page.content.decode())                   # the branch with one tap

    def test_partner_sees_it_once_in_the_switcher(self):
        self.login(self.partner)
        r = self.client.get(reverse("office:branch", args=[self.f.code]))
        names = labels(r) + [i["label"] for i in r.context["partner_switch"]]
        self.assertEqual(names.count("انبار"), 1)

    def test_short_words_for_the_phone(self):
        self.login(self.owner)
        page = self.client.get("/owner/").content.decode()
        self.assertIn('data-short="صندوق"', page)


class OwnerHomeTests(Base):
    def test_four_jobs_and_less_needed(self):
        self.login(self.owner)
        page = self.client.get("/warehouse/").content.decode()
        for t in ("موجودی همه‌جا", "کسری و اضافه", "کالاها و قیمت‌ها", "آنالیز غذاها", "تنظیمات انبار", "کباب کوبیده"):
            self.assertIn(t, page)
        self.assertEqual(page.count("wh-job__name"), 4)
        self.assertIn("مقایسهٔ شعبه‌ها", page.split("wh-less", 1)[1])            # T-110 part G: built, among «کمتر لازم»

    def test_settings_owner_only_and_switch_returns_there(self):
        for u in (self.cm, self.partner, self.acct, self.mf):
            self.login(u)
            self.assertEqual(self.client.get(reverse("warehouse:settings")).status_code, 404)
        self.login(self.owner)
        page = self.client.get(reverse("warehouse:settings")).content.decode()
        self.assertIn("شروع رسمی", page)
        self.assertIn("دسترسی باز پایلوت", page)
        r = self.client.post(reverse("warehouse:switches"), {"place": self.f.code, "on": "1"})
        self.assertEqual(r.url, reverse("warehouse:settings"))
        r = self.client.post(reverse("warehouse:items"), {"pilot": "0", "back": "settings"})
        self.assertEqual(r.url, reverse("warehouse:settings"))


class AllStockTests(Base):
    def test_one_table_with_every_place(self):
        stock.save_counts(req(self.owner), self.kitchen, self.d[2], {self.plain: T1(2, "0")})
        for u in (self.owner, self.partner):
            self.login(u)
            r = self.client.get(reverse("warehouse:all_stock"))
            self.assertEqual(r.status_code, 200, u.username)
            self.assertEqual(len(r.context["places"]), 4)
        for u in (self.cm, self.mf, self.acct):
            self.login(u)
            self.assertEqual(self.client.get(reverse("warehouse:all_stock")).status_code, 404)
        self.assertEqual(self.client.get(reverse("warehouse:diffs")).status_code, 404)   # the accountant


class DiffTests(Base):
    def setUp(self):
        super().setUp()
        stock.save_counts(req(self.owner), self.kitchen, self.d[3], {self.plain: T1(2, "0")})
        stock.save_counts(req(self.owner), self.kitchen, self.d[1], {self.plain: T1(1, "0")})   # one pack short (d[1] is later)

    def test_shortage_red_and_rial_only_for_owner_and_partner(self):
        self.login(self.owner)
        r = self.client.get(reverse("warehouse:diffs"))
        box = next(b for b in r.context["boxes"] if b["place"] == "مرکزی")
        row = next(x for x in box["rows"] if x["item"] == self.plain)
        self.assertTrue(row.get("bad"), row)
        self.assertEqual(row["word"], "کسری")
        self.assertIn("value", row)
        self.login(self.cm)
        r = self.client.get(reverse("warehouse:diffs"))
        self.assertEqual([b["place"] for b in r.context["boxes"]], ["مرکزی"])     # own place only
        row = next(x for x in r.context["boxes"][0]["rows"] if x["item"] == self.plain)
        self.assertNotIn("value", row)                                             # quantity only
        self.assertNotIn("ریال", r.content.decode().split('class="page-head')[1])


class PlaceJobTests(Base):
    def test_branch_manager_jobs(self):
        self.login(self.mf)
        page = self.client.get("/warehouse/").content.decode()
        for t in ("بار رسیده از مرکزی", "شمارش", "ضایعات و پشت‌چرخی", "فایل فروش شب", "موجودی"):
            self.assertIn(t, page)

    def test_central_manager_jobs(self):
        self.login(self.cm)
        page = self.client.get("/warehouse/").content.decode()
        for t in ("ارسال بار به شعبه", "خرید کالا", "شمارش", "ضایعات و برگشت"):
            self.assertIn(t, page)
        self.assertEqual(D(0), D(0))


class DiffAccessTests(Base):
    def test_a_branch_manager_never_sees_another_place_or_rial(self):
        stock.save_counts(req(self.owner), self.kitchen, self.d[3], {self.plain: T1(2, "0")})
        self.login(self.mf)
        r = self.client.get(reverse("warehouse:diffs") + f"?p={self.kitchen.code}")
        self.assertEqual([b["place"] for b in r.context["boxes"]], [f"شعبه {self.f.name}"])
        self.assertFalse(r.context["money"])
