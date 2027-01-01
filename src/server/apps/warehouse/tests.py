"""T-091 (owner): the «انبار» preview — look only. Who opens which page (server side, direct addresses), no server
path accepts warehouse data, every number is a dash, every input is switched off, the window and the menu entry.
T-093b (owner, D-112): stock, count and waste are LIVE for Central only (apps/warehouse/tests_t093b.py); this file keeps
checking every branch, compare and dishes as the preview.
T-092 (owner, D-108): the parts «items» (owner) and «sale» (central side) are ON; every other part stays as in T-091
(apps/warehouse/tests_t092.py tests the two live parts).
T-094 (owner): stock / count / waste are live per place (owner switch: Central and Fatemi on) and «آنالیز غذاها» is on
(apps/warehouse/tests_t094.py); Shahin, Shahrara and «مقایسهٔ شعبه‌ها» stay the preview checked here."""
import re

from django.test import TestCase

from apps.accounts.models import Role, User
from apps.core.models import AuditLog, Location

from . import access, parts

PW = "Dorin-Test-Pass-91!"
OWNER_ONLY = ["/warehouse/items/", "/warehouse/items/new/", "/warehouse/items/changed/", "/warehouse/compare/",
              "/warehouse/dishes/"]
LIVE = ("/warehouse/items/", "/warehouse/fatemi/", "/warehouse/dishes/", "/warehouse/compare/")   # T-092, T-094: pages of a part that is ON
INPUT = re.compile(r"<(input|select|textarea|button)\b", re.I)
DIGITS = re.compile(r"[0-9۰-۹]")


class Base(TestCase):
    def setUp(self):
        self.br = {c: Location.objects.get(code=c) for c in ("shahrara", "fatemi", "shahin")}
        self.kitchen = Location.objects.filter(kind=Location.Kind.KITCHEN, is_active=True).first()
        mk = lambda name, role, loc=None: User.objects.create_user(name, password=PW, role=role, location=loc)  # noqa: E731
        self.owner = mk("t_owner91", Role.OWNER)
        self.partner = mk("t_partner91", Role.PARTNER)
        self.central = mk("t_central91", Role.CENTRAL_MANAGER)
        self.acct = mk("t_acct91", Role.ACCOUNTANT)
        self.mgr = {c: mk(f"t_mgr91_{c}", Role.BRANCH_MANAGER, loc) for c, loc in self.br.items()}

    def login(self, user):
        self.client.logout()
        self.assertTrue(self.client.login(username=user.username, password=PW))

    def place_pages(self, code):
        return [f"/warehouse/{code}/", f"/warehouse/{code}/stock/", f"/warehouse/{code}/stock/fish/",
                f"/warehouse/{code}/count/", f"/warehouse/{code}/waste/"]

    def everything(self):
        from .models import Item
        urls = ["/warehouse/", "/warehouse/places/", *OWNER_ONLY, f"/warehouse/items/{Item.objects.get(key='loin').pk}/"]
        for code in [self.kitchen.code, *self.br]:
            urls += self.place_pages(code)
        return urls

    def switched_off(self):
        """Pages of the parts still OFF (T-092: not «کالاها و قیمت‌ها»; T-093b: not Central, nor the two pages that hold it)."""
        live = (*LIVE, f"/warehouse/{self.kitchen.code}/")
        return [u for u in self.everything() if not u.startswith(live) and u not in ("/warehouse/", "/warehouse/places/")]


class SwitchTests(Base):
    def test_every_part_is_off_and_nobody_may_enter(self):
        self.assertTrue(parts.PARTS)
        self.assertEqual({k for k, v in parts.PARTS.items() if v is True}, {"items", "sale", "purchase", "dishes", "compare"})   # T-092, T-093b, T-094
        self.assertEqual({k for k, v in parts.PARTS.items() if v == parts.PLACE}, {"stock", "count", "waste"})       # T-094
        off = [self.br["shahrara"], self.br["shahin"]]
        self.assertFalse(any(parts.is_on(p, b) for p in ("stock", "count", "waste") for b in [None, *off]))
        self.assertTrue(all(parts.is_on(p, b) for p in ("stock", "count", "waste") for b in (self.kitchen, self.br["fatemi"])))
        for u in (self.owner, self.partner, self.central, self.acct, *self.mgr.values()):
            for part in parts.PARTS:
                for place in [None, self.kitchen, *self.br.values()]:
                    allowed = (part in ("items", "dishes", "compare") and u is self.owner) or (
                        part in ("sale", "purchase", "stock", "count", "waste") and place == self.kitchen and u in (self.owner, self.central)) or (
                        part in ("stock", "count", "waste") and place == self.br["fatemi"] and u in (self.owner, self.mgr["fatemi"]))
                    self.assertEqual(access.can_enter(u, part, place), allowed, (u.username, part, place))

    def test_items_are_names_only(self):
        self.assertEqual(len(parts.ITEMS), 12)
        for _, name in parts.ITEMS:
            self.assertIsNone(DIGITS.search(name))


class OwnerTests(Base):
    def test_owner_opens_every_page(self):
        self.login(self.owner)
        for url in self.everything():
            self.assertEqual(self.client.get(url).status_code, 200, url)
        page = self.client.get("/warehouse/").content.decode()
        for label in ("کالاها و قیمت‌ها", "موجودی همه‌جا", "کسری و اضافه", "آنالیز غذاها"):   # T-099: «مقایسه» → «کسری و اضافه»
            self.assertIn(label, page)

    def test_item_form_has_every_field(self):
        from .models import Item
        self.login(self.owner)
        page = self.client.get(f"/warehouse/items/{Item.objects.get(key='breast-plain').pk}/").content.decode()
        for label in ("نوع قیمت", "ثابت", "روز", "قیمت خرید", "کیلوی آماده از ۱۰۰ کیلو", "وزن هر بسته",
                      "هزینهٔ افزودنی‌ها", "سهم هزینهٔ مرکزی", "پیچ تنظیم", "قیمت فروش"):
            self.assertIn(label, page)
        self.assertNotIn('<fieldset class="wh-off" disabled>', page)                     # T-092: live
        self.assertEqual(self.client.get("/warehouse/items/999999/").status_code, 404)


class RefusedTests(Base):
    def test_owner_only_pages_refused_for_everyone_else(self):
        for u in (self.partner, self.central, self.acct, *self.mgr.values()):
            self.login(u)
            for url in OWNER_ONLY:
                self.assertEqual(self.client.get(url).status_code, 404, (u.username, url))

    def test_branch_manager_only_own_branch(self):
        for code, u in self.mgr.items():
            self.login(u)
            for url in self.place_pages(code):
                self.assertEqual(self.client.get(url).status_code, 200, url)
            self.assertEqual(self.client.get("/warehouse/places/").status_code, 404)
            for other in [self.kitchen.code, *(c for c in self.br if c != code)]:
                for url in self.place_pages(other):
                    self.assertEqual(self.client.get(url).status_code, 404, (code, url))

    def test_central_manager_only_central(self):
        self.login(self.central)
        for url in self.place_pages(self.kitchen.code):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        page = self.client.get("/warehouse/").content.decode()
        for label in ("خرید کالا", "ارسال بار به شعبه", "موجودی", "شمارش", "ضایعات"):  # T-093g; T-099: job names
            self.assertIn(label, page)
        main = page.split("<main", 1)[1]
        self.assertIn('href="/central-office/purchases/"', main)             # T-093b: «خرید کالا» is on
        self.assertIn('href="/central-office/"', main)                       # T-092: «فروش به شعبه» is on
        for code in self.br:
            for url in self.place_pages(code):
                self.assertEqual(self.client.get(url).status_code, 404, url)

    def test_partner_sees_every_place_view_only(self):
        self.login(self.partner)
        self.assertEqual(self.client.get("/warehouse/").status_code, 200)
        for code in [self.kitchen.code, *self.br]:
            for url in self.place_pages(code):
                self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_accountant_stock_pages_only(self):
        self.login(self.acct)
        for url in ("/warehouse/", "/warehouse/places/"):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        for code in [self.kitchen.code, *self.br]:
            self.assertEqual(self.client.get(f"/warehouse/{code}/stock/").status_code, 200)
            self.assertEqual(self.client.get(f"/warehouse/{code}/stock/wing/").status_code, 200)
            for url in (f"/warehouse/{code}/", f"/warehouse/{code}/count/", f"/warehouse/{code}/waste/"):
                self.assertEqual(self.client.get(url).status_code, 404, url)

    def test_signed_out_goes_to_login(self):
        self.client.logout()
        r = self.client.get("/warehouse/")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/accounts/login/", r["Location"])

    def test_no_server_path_accepts_warehouse_data(self):
        before = AuditLog.objects.exclude(action__startswith="auth.").count()
        for u in (self.owner, self.partner, self.central, self.acct, *self.mgr.values()):
            self.login(u)
            for url in self.switched_off():
                r = self.client.post(url, {"item": "fish", "amount": "5", "reason": "آزمون"})
                self.assertIn(r.status_code, (403, 404), (u.username, url))
        self.assertEqual(AuditLog.objects.exclude(action__startswith="auth.").count(), before)


class LookTests(Base):
    def test_pages_show_dashes_and_every_control_is_off(self):
        self.login(self.owner)
        for url in self.switched_off():
            page = self.client.get(url).content.decode()
            main = page.split("<main", 1)[1].split("</main>", 1)[0]
            self.assertNotIn('method="post"', main, url)
            self.assertIn("به‌زودی", main, url)
            for m in INPUT.finditer(main):
                tag = main[m.start():main.index(">", m.start()) + 1]
                inside_off = main.rfind('<fieldset class="wh-off" disabled>', 0, m.start()) > main.rfind(
                    "</fieldset>", 0, m.start())
                self.assertTrue("disabled" in tag or inside_off, (url, tag))
        page = self.client.get(f"/warehouse/{self.br['shahin'].code}/stock/").content.decode()
        self.assertEqual(page.count('wh-dash" aria-label="ثبت نشده">—<'), 12)

    def test_count_fields_differ_between_central_and_branch(self):
        self.login(self.owner)
        central = self.client.get(f"/warehouse/{self.kitchen.code}/count/").content.decode()
        branch = self.client.get("/warehouse/shahin/count/").content.decode()
        for page in (central, branch):
            self.assertIn("بستهٔ کامل", page)
            self.assertIn("بستهٔ نیمه‌کاره", page)
            self.assertIn("موجودی سیستم", page)
        self.assertNotIn("بن‌ماری", central)
        self.assertIn("بن‌ماری", branch)
        self.assertIn("تعداد سیخ", branch)

    def test_window_and_menu_entry_for_the_six_roles(self):
        for u, home in ((self.owner, "/owner/"), (self.partner, "/home/"), (self.mgr["fatemi"], "/home/"),
                        (self.acct, "/accountant/")):
            self.login(u)
            page = self.client.get(home).content.decode()
            self.assertIn('href="/warehouse/"', page, u.username)
        self.login(self.central)
        page = self.client.get("/", follow=True).content.decode()
        self.assertIn('href="/warehouse/"', page)                            # T-093b: central is live, no «به‌زودی» there
