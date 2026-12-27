"""T-093a (owner): warehouse stage 2, first half — item groups and additives (owner only), «ثبت خرید» (one purchase =
ONE supplier invoice entry, never a payment), the latest purchase price rule, the 25 % lock, packs from the yield,
the «second output», goods and debt always together on every path, and access per role. INVENTED numbers and NEUTRAL
names only («افزودنی ۱», «تأمین‌کننده ۱») — never a real recipe, additive name or price."""
import datetime
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.branch.services import BusinessError
from apps.central import services as central
from apps.central.models import CentralPayment
from apps.core import jalali
from apps.core.models import AuditLog, Location
from apps.owner import delete as od
from apps.parties import services as parties
from apps.parties.models import CounterpartyEntry
from . import pricing, purchases as wp, services
from .models import Item, ItemVersion, Purchase, PurchaseDraft, PurchaseLine

PW = "Dorin-Test-Pass-93!"
R = wp.RowInput
L = central.LineInput
BASE = {"price_type": "daily", "purchase_price": 1000, "yield_kg": Decimal("50"), "additives_cost": 5000,
        "overhead": 100, "screw_percent": Decimal("10"), "pack_kg": Decimal("10"), "pack_pieces": None, "piece_kg": None}


def req(user):
    return type("R", (), {"user": user, "META": {}})()


class Base(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.yday = self.today - datetime.timedelta(days=1)
        self.br = {c: Location.objects.get(code=c) for c in ("shahrara", "fatemi", "shahin")}
        mk = lambda name, role, loc=None: User.objects.create_user(name, password=PW, role=role, location=loc)  # noqa: E731
        self.owner = mk("t_owner93", Role.OWNER)
        self.cm = mk("t_cm93", Role.CENTRAL_MANAGER)
        self.partner = mk("t_partner93", Role.PARTNER)
        self.acct = mk("t_acct93", Role.ACCOUNTANT)
        self.mgr = {c: mk(f"t_mgr93_{c}", Role.BRANCH_MANAGER, loc) for c, loc in self.br.items()}
        self.loc = self.br["fatemi"]
        self.breast = Item.objects.get(key="breast-marinated")
        self.plain = Item.objects.get(key="breast-plain")
        self.chicken = Item.objects.get(key="chicken-bone")
        self.loin = Item.objects.get(key="loin")                  # «ثابت» in the starting data
        cp = parties.create_counterparty(req(self.owner), name="تأمین‌کننده ۱", scope="central")
        self.acc = parties.central_account(cp)
        cp2 = parties.create_counterparty(req(self.owner), name="تأمین‌کننده ۲", scope="central")
        self.acc2 = parties.central_account(cp2)

    def login(self, user):
        self.client.logout()
        self.assertTrue(self.client.login(username=user.username, password=PW))

    def version(self, item, day=None, rows=None, **over):
        return services.add_version(req(self.owner), item, effective_date=day or self.yday - datetime.timedelta(days=30),
                                    data={**BASE, **over}, additive_rows=rows)

    def additive(self, name="افزودنی ۱", price=200, unit=Item.BuyUnit.KG):
        a = services.save_item(req(self.owner), None, name=name, unit=Item.Unit.KG, group=Item.Group.ADDITIVE,
                               buy_unit=unit)
        services.add_version(req(self.owner), a, effective_date=self.yday - datetime.timedelta(days=30),
                             data={f: (price if f == "purchase_price" else None) for f in ItemVersion.DATA_FIELDS} | {"price_type": ""})
        return a

    def buy(self, rows, user=None, day=None, acc=None, purchase=None):
        return wp.save_purchase(req(user or self.cm), account=acc or self.acc, purchase=purchase, day=day or self.today,
                                rows=rows)

    def invoices(self, acc=None):
        return parties.account(acc or self.acc).invoices


class ItemsAndAdditivesTests(Base):
    def test_starting_items_are_cold_and_additives_stay_out_of_cold_lists(self):
        self.assertEqual(Item.objects.filter(group=Item.Group.COLD).count(), 12)
        a = self.additive()
        self.assertNotIn(a.pk, [c["id"] for c in pricing.catalog(self.today)])
        from . import parts
        self.assertNotIn(a.key, [r["key"] for r in parts.item_list()])
        self.assertIsNone(parts.item_name(a.key))
        with self.assertRaises(BusinessError):
            central.save_item_invoice(req(self.cm), location=self.loc, invoice_date=self.today,
                                      lines=[L(a.pk, 0, Decimal("1"))], typed_amount=1000)

    def test_owner_defines_additive_in_the_same_form_others_404(self):
        self.login(self.owner)
        r = self.client.post(reverse("warehouse:item_new") + "?group=additive", {
            "name": "افزودنی ۲", "buy_unit": "liter", "is_active": "on",
            "effective_date": jalali.format_input(self.today), "purchase_price": "300"})
        self.assertEqual(r.status_code, 302)
        a = Item.objects.get(name="افزودنی ۲")
        self.assertEqual((a.group_id, a.buy_unit), (Item.Group.ADDITIVE, "liter"))      # T-093g: group = a link by code
        self.assertEqual(pricing.version_for(a, self.today).purchase_price, 300)
        self.assertFalse(AuditLog.objects.filter(summary__contains="افزودنی ۲").exists())
        self.assertFalse(AuditLog.objects.filter(after__icontains="افزودنی ۲").exists())
        for u in (self.cm, self.partner, self.acct, self.mgr["fatemi"]):
            self.login(u)
            self.assertEqual(self.client.get(reverse("warehouse:item_new") + "?group=additive").status_code, 404)
            self.assertEqual(self.client.get(reverse("warehouse:item", args=[a.pk])).status_code, 404)
            self.assertEqual(self.client.get(reverse("warehouse:pending")).status_code, 404)

    def test_rows_replace_the_typed_cost_latest_price_and_missing_never_blocks(self):
        a1, a2 = self.additive("افزودنی ۱", 200), self.additive("افزودنی ۲", None)
        v = self.version(self.breast)
        self.assertEqual(pricing.inputs_for(self.breast, v, self.today).additives, 5000)      # no rows: typed cost
        v2 = self.version(self.breast, day=self.yday, rows=[(a1, Decimal("10"))])
        self.assertEqual(pricing.inputs_for(self.breast, v2, self.today).additives, 2000)     # 10 × 200
        v3 = self.version(self.breast, day=self.today, rows=[(a1, Decimal("10")), (a2, Decimal("1"))])
        self.assertIsNotNone(v3)                                                             # saved, not blocked
        inp = pricing.inputs_for(self.breast, v3, self.today)
        self.assertIsNone(inp.additives)
        self.assertEqual(inp.additives_missing, ["افزودنی ۲"])
        p, _ = pricing.priced(self.breast, v3, self.today)
        self.assertIsNone(p.per_kg)
        self.assertIn(pricing.ADDITIVES_MISSING, p.missing)
        self.assertNotIn("افزودنی ۲", " ".join(p.missing))
        # a purchase of the additive: its rows now use the latest purchase price
        self.buy([R(item_id=a1.pk, qty=Decimal("5"), price=240), R(item_id=a2.pk, qty=Decimal("2"), price=50)])
        inp = pricing.inputs_for(self.breast, v3, self.today)
        self.assertEqual(inp.additives, 10 * 240 + 50)

    def test_rows_are_logged_only_as_changed(self):
        a1 = self.additive()
        v = self.version(self.breast, rows=[(a1, Decimal("7.5"))])
        log = AuditLog.objects.get(action="warehouse.item.version", object_id=str(v.pk))
        self.assertEqual(log.after.get("additive_rows"), "تغییر کرد")
        text = str(log.after) + str(log.before) + log.summary
        self.assertNotIn("7.5", text)
        self.assertNotIn("افزودنی ۱", text)
        # the same data again: no new version
        self.assertIsNone(self.version(self.breast, rows=[(a1, Decimal("7.5"))]))

    def test_rows_never_reach_central_branch_partner_accountant(self):
        a1 = self.additive("افزودنی ۱")
        self.version(self.breast, rows=[(a1, Decimal("3"))])
        inv = central.save_item_invoice(req(self.cm), location=self.loc, invoice_date=self.today,
                                        lines=[L(self.breast.pk, 1, None)])
        for u in (self.cm, self.partner):
            rows = central.line_rows(inv, u)
            self.assertNotIn("additives", str(rows))
        self.login(self.cm)
        page = self.client.get(reverse("office:branch", args=[self.loc.code])).content.decode()
        self.assertNotIn("افزودنی ۱", page)
        for u in (self.mgr["fatemi"], self.acct):
            self.login(u)
            self.assertEqual(self.client.get(reverse("warehouse:item", args=[self.breast.pk])).status_code, 404)
        self.login(self.mgr["fatemi"])
        page = self.client.get(reverse("central:home", args=[self.loc.code])).content.decode()
        self.assertNotIn("افزودنی ۱", page)

    def test_second_output_link_rules(self):
        services.save_item(req(self.owner), self.breast, name=self.breast.name, unit="kg", second_output=self.plain)
        with self.assertRaises(BusinessError):          # one level only
            services.save_item(req(self.owner), self.plain, name=self.plain.name, unit="kg", second_output=self.chicken)
        a = self.additive()
        with self.assertRaises(BusinessError):
            services.save_item(req(self.owner), self.chicken, name=self.chicken.name, unit="piece", second_output=a)


class PurchaseTests(Base):
    def test_one_purchase_is_one_invoice_entry_and_never_a_payment(self):
        self.version(self.breast)
        pays = (CounterpartyEntry.objects.filter(kind="payment").count(), CentralPayment.objects.count())
        p = self.buy([R(item_id=self.breast.pk, qty=Decimal("45"), price=1100),
                      R(name="کالای تازه ۱", qty=Decimal("2"), price=500)])
        self.assertEqual(CounterpartyEntry.objects.filter(account=self.acc).count(), 1)
        e = p.entry
        self.assertEqual((e.kind, e.amount, e.account_id), ("invoice", 45 * 1100 + 1000, self.acc.pk))
        self.assertEqual(self.invoices(), e.amount)
        self.assertEqual(pays, (CounterpartyEntry.objects.filter(kind="payment").count(), CentralPayment.objects.count()))
        self.assertNotIn("کالای تازه ۱", e.description)          # only cold item names in the entry
        with self.assertRaises(BusinessError):
            parties.save_entry(req(self.owner), acc=self.acc, kind="payment", entry_date=self.today, amount=10, goods=True)

    def test_packs_from_yield_correction_kept_and_missing_yield_never_blocks(self):
        self.version(self.breast)                                    # yield 50, pack 10 kg
        p = self.buy([R(item_id=self.breast.pk, qty=Decimal("45"), price=1000, real_full=2, real_partial=Decimal("1.8"))])
        l = p.current_lines()[0]
        self.assertEqual((l.ready_kg, l.calc_full_packs, l.calc_partial), (Decimal("22.500"), 2, Decimal("2.500")))
        self.assertEqual((l.real_full_packs, l.real_partial), (2, Decimal("1.800")))
        self.version(self.chicken, yield_kg=Decimal("80"), pack_kg=None, pack_pieces=15, piece_kg=Decimal("0.8"))
        p2 = self.buy([R(item_id=self.chicken.pk, qty=Decimal("20"), price=900)], acc=self.acc2)
        l2 = p2.current_lines()[0]                                   # 16 ready kg ÷ 0.8 = 20 pieces = 1 pack + 5
        self.assertEqual((l2.calc_full_packs, l2.calc_partial, l2.real_full_packs), (1, Decimal("5"), 1))
        self.version(self.breast, day=self.today, yield_kg=None)
        p3 = self.buy([R(item_id=self.breast.pk, qty=Decimal("10"), price=1000)], day=self.today, acc=self.acc2)
        l3 = p3.current_lines()[0]
        self.assertIsNone(l3.calc_full_packs)
        self.assertIsNone(l3.real_full_packs)

    def test_second_output_one_price_own_packs(self):
        services.save_item(req(self.owner), self.breast, name=self.breast.name, unit="kg", second_output=self.plain)
        self.version(self.breast)
        self.version(self.plain, yield_kg=Decimal("90"), pack_kg=Decimal("1.3"))
        p = self.buy([R(item_id=self.breast.pk, qty=Decimal("50"), price=1000, second=Decimal("10"))])
        self.assertEqual(p.entry.amount, 50_000)
        parent, child = p.current_lines()
        self.assertEqual((parent.output_qty, child.output_qty, child.amount, child.price), (Decimal("40"), Decimal("10"), 0, 1000))
        self.assertEqual(child.ready_kg, Decimal("9.000"))
        self.assertEqual(child.calc_full_packs, 6)                   # 9 ÷ 1.3 = 6 full packs
        with self.assertRaises(BusinessError):
            self.buy([R(item_id=self.breast.pk, qty=Decimal("5"), price=1000, second=Decimal("6"))], acc=self.acc2)

    def test_fixed_price_is_the_owners_and_missing_owner_price_is_typed_with_notice(self):
        self.version(self.loin, price_type="fixed", purchase_price=3000)
        p = self.buy([R(item_id=self.loin.pk, qty=Decimal("2"), price=99)])
        self.assertEqual((p.entry.amount, p.current_lines()[0].price_kind), (6000, "fixed"))
        fish = Item.objects.get(key="fish")                          # «ثابت», no owner price
        p2 = self.buy([R(item_id=fish.pk, qty=Decimal("3"), price=700)], acc=self.acc2)
        self.assertEqual(p2.entry.amount, 2100)
        self.assertTrue(p2.current_lines()[0].owner_price_missing)
        self.assertEqual(list(wp.fixed_notices()), list(p2.current_lines()))

    def test_unknown_item_counts_in_debt_and_owner_connects_it(self):
        p = self.buy([R(name="کالای تازه ۲", qty=Decimal("4"), price=250)])
        self.assertEqual(self.invoices(), 1000)
        line = wp.unknown_lines().get()
        with self.assertRaises(Exception):
            wp.connect_line(req(self.cm), line, self.chicken)
        services.save_item(req(self.owner), self.chicken, name=self.chicken.name, unit="piece", buy_unit="piece")
        with self.assertRaises(BusinessError):          # another buying unit: refused
            wp.connect_line(req(self.owner), line, Item.objects.get(pk=self.chicken.pk))
        services.save_item(req(self.owner), self.chicken, name=self.chicken.name, unit="piece", buy_unit="kg")
        self.chicken.refresh_from_db()
        wp.connect_line(req(self.owner), line, self.chicken)
        self.assertEqual(p.current_lines()[0].item, self.chicken)
        self.assertEqual(self.invoices(), 1000)                      # the debt never changes on connect

    def test_late_purchase_corrects_following_days(self):
        parties.set_opening(req(self.owner), acc=self.acc, direction="settled", amount=0,
                            start_date=self.today - datetime.timedelta(days=60), note="شروع آزمایشی")
        self.buy([R(name="کالای تازه ۳", qty=Decimal("1"), price=500)], day=self.today)
        before = parties.account(self.acc, self.today).balance
        self.buy([R(name="کالای تازه ۴", qty=Decimal("1"), price=700)], day=self.yday - datetime.timedelta(days=5))
        self.assertEqual(parties.account(self.acc, self.today).balance, before + 700)


class LatestPriceTests(Base):
    def test_weighted_latest_day_and_stored_on_branch_lines(self):
        self.version(self.breast)                                    # starting purchase price 1000
        v = pricing.version_for(self.breast, self.today)
        self.assertEqual(pricing.inputs_for(self.breast, v, self.today).purchase, 1000)
        d1 = self.today - datetime.timedelta(days=3)
        self.buy([R(item_id=self.breast.pk, qty=Decimal("10"), price=1100)], day=d1)
        self.buy([R(item_id=self.breast.pk, qty=Decimal("30"), price=1200)], day=d1, acc=self.acc2)
        self.assertEqual(pricing.latest_purchase_price(self.breast, self.today), 1175)    # (11000 + 36000) ÷ 40
        self.assertEqual(pricing.latest_purchase_price(self.breast, d1 - datetime.timedelta(days=1)), None)
        inv = central.save_item_invoice(req(self.cm), location=self.loc, invoice_date=self.today,
                                        lines=[L(self.breast.pk, 1, None)])
        line = inv.current_lines()[0]
        self.assertEqual((line.purchase_price_used, line.additives_cost_used), (1175, 5000))
        live = {c["id"]: c for c in pricing.catalog(self.today, show_purchase=True)}[self.breast.pk]
        self.assertEqual(live["purchase"], 1175)
        self.assertEqual(live["unit_price"], line.unit_price)        # page and stored price: one calculation
        old_amount = inv.amount
        # a later purchase and a new owner version change only LATER invoices
        self.buy([R(item_id=self.breast.pk, qty=Decimal("10"), price=1300)], day=self.today)
        self.version(self.breast, day=self.today, yield_kg=Decimal("40"), purchase_price=500)
        inv = central.save_item_invoice(req(self.owner), location=self.loc, invoice=inv, invoice_date=self.today,
                                        lines=[L(self.breast.pk, 1, None)])
        line = inv.current_lines()[0]
        self.assertEqual((line.purchase_price_used, inv.amount), (1175, old_amount))
        # the new version (with another starting price) never brings back an old price: the latest purchase wins
        v = pricing.version_for(self.breast, self.today)
        self.assertEqual(pricing.inputs_for(self.breast, v, self.today).purchase, 1300)

    def test_fixed_items_always_use_the_owners_price(self):
        self.version(self.loin, price_type="fixed", purchase_price=3000)
        v = pricing.version_for(self.loin, self.today)
        self.buy([R(item_id=self.loin.pk, qty=Decimal("1"), price=1)])
        self.assertEqual(pricing.inputs_for(self.loin, v, self.today).purchase, 3000)


class LockTests(Base):
    def setUp(self):
        super().setUp()
        services.set_pilot_open(req(self.owner), False)      # T-094: the lock as it is with «دسترسی باز پایلوت» off

    def test_central_manager_blocked_owner_special_no_reference_no_check(self):
        self.version(self.breast, purchase_price=None)
        p = self.buy([R(item_id=self.breast.pk, qty=Decimal("10"), price=1000)], day=self.yday)   # no earlier price
        before = self.invoices()
        with self.assertRaises(wp.PriceLocked):
            self.buy([R(item_id=self.breast.pk, qty=Decimal("10"), price=1300)])
        self.assertEqual(self.invoices(), before)
        self.buy([R(item_id=self.breast.pk, qty=Decimal("10"), price=1250)])                 # exactly 25 %: ok
        sp = self.buy([R(item_id=self.breast.pk, qty=Decimal("1"), price=2000)], user=self.owner)
        self.assertTrue(sp.current_lines()[0].special_price)
        # editing a purchase leaves itself out of the comparison (only the starting price: none here)
        wp.save_purchase(req(self.cm), account=None, purchase=p, day=self.yday,
                         rows=[R(item_id=self.breast.pk, qty=Decimal("10"), price=5000)])

    def test_lock_against_starting_price_and_additives_send_to_owner(self):
        a = self.additive("افزودنی ۱", 200)
        with self.assertRaises(wp.PriceLocked):
            self.buy([R(item_id=a.pk, qty=Decimal("1"), price=300)])
        before = self.invoices()
        d = wp.send_to_owner(req(self.cm), account=self.acc, day=self.today, rows=[R(item_id=a.pk, qty=Decimal("1"), price=300)])
        self.assertEqual((d.status, self.invoices(), PurchaseLine.objects.count()), ("pending", before, 0))
        with self.assertRaises(Exception):
            wp.approve_draft(req(self.cm), d)
        p = wp.approve_draft(req(self.owner), d)
        self.assertEqual(self.invoices(), before + 300)
        self.assertTrue(p.current_lines()[0].special_price)
        d2 = wp.send_to_owner(req(self.cm), account=self.acc, day=self.today, rows=[R(item_id=a.pk, qty=Decimal("1"), price=900)])
        wp.reject_draft(req(self.owner), d2, "قیمت درست نیست")
        self.assertEqual(self.invoices(), before + 300)

    def test_lock_message_through_the_page(self):
        self.version(self.breast)
        self.login(self.cm)
        r = self.client.post(reverse("office:purchases"), {
            "form": "goods", "account": self.acc.pk, "purchase_date": jalali.format_input(self.today),
            "g_item": [self.breast.pk], "g_qty": ["5"], "g_price": ["2000"], "action": "save"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "فرستادن برای مالک")
        self.assertEqual(Purchase.objects.count(), 0)
        r = self.client.post(reverse("office:purchases"), {
            "form": "goods", "account": self.acc.pk, "purchase_date": jalali.format_input(self.today),
            "g_item": [self.breast.pk], "g_qty": ["5"], "g_price": ["2000"], "action": "send"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual((PurchaseDraft.objects.count(), Purchase.objects.count()), (1, 0))


class TogetherTests(Base):
    def setUp(self):
        super().setUp()
        self.version(self.breast)
        self.p = self.buy([R(item_id=self.breast.pk, qty=Decimal("10"), price=1000)])

    def live(self):
        return PurchaseLine.live().filter(purchase=self.p).count()

    def test_edit_and_void_change_goods_and_debt_together(self):
        wp.save_purchase(req(self.cm), account=None, purchase=self.p, day=self.today,
                         rows=[R(item_id=self.breast.pk, qty=Decimal("12"), price=1000)])
        self.p.entry.refresh_from_db()
        self.assertEqual((self.p.entry.amount, self.invoices(), self.live()), (12000, 12000, 1))
        self.assertEqual(PurchaseLine.objects.filter(purchase=self.p).count(), 2)          # old row kept, superseded
        wp.void_purchase(req(self.cm), self.p, "اشتباه")
        self.assertEqual((self.invoices(), self.live()), (0, 0))

    def test_owner_full_delete_and_restore(self):
        e = self.p.entry
        self.assertTrue(od.can_delete(self.owner, e))
        self.assertFalse(od.can_delete(self.cm, e))
        batch = od.delete_record(req(self.owner), e)
        self.assertEqual((self.invoices(), self.live()), (0, 0))
        self.assertNotIn(e.pk, [r.pk for r in parties.central_purchases()])     # gone from the list too
        with self.assertRaises(BusinessError):          # restorable: no full delete of the counterparty meanwhile
            parties.hard_delete_counterparty(req(self.owner), cp=self.acc.counterparty, reason="x",
                                             confirm_name=self.acc.counterparty.name)
        od.restore(req(self.owner), batch)
        self.assertEqual((self.invoices(), self.live()), (10000, 1))

    def test_every_other_path_refuses_or_leads_to_the_purchase(self):
        e = self.p.entry
        with self.assertRaises(BusinessError):
            parties.save_entry(req(self.owner), acc=self.acc, entry=e, kind="invoice", entry_date=self.today, amount=1)
        with self.assertRaises(BusinessError):
            parties.void_entry(req(self.owner), e, "x")
        self.login(self.owner)
        r = self.client.post(reverse("owner:record_edit", args=["party_entry", e.pk]),
                             {"amount": "1", "entry_date": jalali.format_input(self.today), "kind": "invoice"})
        e.refresh_from_db()
        self.assertEqual(e.amount, 10000)
        self.assertRedirects(self.client.get(reverse("owner:party_entry_edit", args=[e.pk])),
                             reverse("office:goods_edit", args=[self.p.pk]), fetch_redirect_response=False)
        self.assertRedirects(self.client.get(reverse("owner:party_entry_void", args=[e.pk])),
                             reverse("office:goods_void", args=[self.p.pk]), fetch_redirect_response=False)
        self.login(self.cm)
        self.assertRedirects(self.client.get(reverse("office:purchase_edit", args=[e.pk])),
                             reverse("office:goods_edit", args=[self.p.pk]), fetch_redirect_response=False)
        self.assertRedirects(self.client.get(reverse("office:purchase_void", args=[e.pk])),
                             reverse("office:goods_void", args=[self.p.pk]), fetch_redirect_response=False)
        with self.assertRaises(BusinessError):
            parties.hard_delete_counterparty(req(self.owner), cp=self.acc.counterparty, reason="x",
                                             confirm_name=self.acc.counterparty.name)
        self.assertEqual(self.invoices(), 10000)
        wp.void_purchase(req(self.owner), self.p, "x")             # only voided goods: the full delete works
        parties.hard_delete_counterparty(req(self.owner), cp=self.acc.counterparty, reason="x",
                                         confirm_name=self.acc.counterparty.name)
        self.assertFalse(Purchase.objects.filter(pk=self.p.pk).exists())

    def test_edit_rights(self):
        old = self.buy([R(name="کالای تازه ۵", qty=Decimal("1"), price=100)], day=self.today - datetime.timedelta(days=40),
                       user=self.owner, acc=self.acc2)
        self.assertFalse(wp.can_write(self.cm, old))                # owner's record
        self.login(self.cm)
        r = self.client.get(reverse("office:goods_edit", args=[old.pk]))
        self.assertEqual(r.status_code, 302)
        r = self.client.get(reverse("office:goods_edit", args=[self.p.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'class="history"')                # the edit log is the owner's only
        wp.save_purchase(req(self.owner), account=None, purchase=self.p, day=self.today - datetime.timedelta(days=90),
                         rows=[R(item_id=self.breast.pk, qty=Decimal("10"), price=1000)])     # owner: any day
        self.p = Purchase.objects.get(pk=self.p.pk)
        self.assertEqual(self.p.entry.entry_date, self.today - datetime.timedelta(days=90))
        self.login(self.owner)
        self.assertContains(self.client.get(reverse("office:goods_edit", args=[self.p.pk])), 'class="history"')


class AccessTests(Base):
    def test_roles_and_direct_addresses(self):
        self.version(self.breast)
        p = self.buy([R(item_id=self.breast.pk, qty=Decimal("1"), price=1000)])
        calc = reverse("office:goods_calc") + f"?purchase_date={jalali.format_input(self.today)}&g_item={self.breast.pk}&g_qty=45"
        for u in (self.mgr["fatemi"], self.mgr["shahin"], self.acct):
            self.login(u)
            for url in (reverse("office:purchases"), calc, reverse("office:goods_edit", args=[p.pk]),
                        reverse("office:goods_void", args=[p.pk]), reverse("warehouse:pending")):
                self.assertEqual(self.client.get(url).status_code, 404, (u.username, url))
            r = self.client.post(reverse("office:purchases"), {"form": "goods"})
            self.assertIn(r.status_code, (403, 404))
        for u in (self.owner, self.cm, self.partner):
            self.login(u)
            self.assertEqual(self.client.get(reverse("office:purchases")).status_code, 200)
            data = self.client.get(calc).json()
            self.assertEqual(data["rows"][0]["count"]["full"], 2)
            self.assertNotIn("yield", str(data))
        self.login(self.cm)
        page = self.client.get(reverse("office:purchases")).content.decode()
        self.assertNotIn("پرداخت</label>", page)
        self.assertNotIn('name="payment', page)


class OwnerPagesTests(Base):
    def setUp(self):
        super().setUp()
        services.set_pilot_open(req(self.owner), False)      # T-094: the lock as it is with «دسترسی باز پایلوت» off

    def test_owner_pages_render_and_actions(self):
        a = self.additive("افزودنی ۱", 200)
        self.version(self.breast, rows=[(a, Decimal("2"))])
        self.buy([R(name="کالای تازه ۶", qty=Decimal("1"), price=100)])
        wp.send_to_owner(req(self.cm), account=self.acc2, day=self.today, rows=[R(item_id=a.pk, qty=Decimal("1"), price=900)])
        self.login(self.owner)
        r = self.client.get(reverse("warehouse:items") + "?g=additive")     # T-093g: the groups first
        self.assertContains(r, "افزودنی ۱")
        self.assertContains(self.client.get(reverse("warehouse:home")), "برای بررسی شما")   # T-099: one box on top
        r = self.client.get(reverse("warehouse:item", args=[self.breast.pk]))
        self.assertContains(r, "wh-additives")
        self.assertContains(r, "افزودنی ۱")
        r = self.client.get(reverse("warehouse:pending"))
        self.assertContains(r, "کالای تازه ۶")
        self.assertContains(r, "تأیید و ثبت")
        line = wp.unknown_lines().get()
        r = self.client.post(reverse("warehouse:pending"), {"act": "connect", "line": line.pk, "item": self.chicken.pk})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(wp.unknown_lines().count(), 0)
        d = PurchaseDraft.objects.get()
        self.client.post(reverse("warehouse:pending"), {"act": "approve", "draft": d.pk})
        self.assertEqual(self.invoices(self.acc2), 900)
        # the item form keeps the rows when saved again from the page
        r = self.client.post(reverse("warehouse:item", args=[self.breast.pk]), {
            "name": self.breast.name, "unit": "kg", "buy_unit": "kg", "is_active": "on",
            "effective_date": jalali.format_input(self.today), "price_type": "daily", "purchase_price": "1000",
            "yield_kg": "50", "additives_cost": "5000", "overhead": "100", "screw_percent": "10", "pack_kg": "10",
            "add_item": [a.pk, ""], "add_amount": ["3", ""]})
        self.assertEqual(r.status_code, 302)
        v = pricing.version_for(self.breast, self.today)
        self.assertEqual([(x.additive_id, x.amount) for x in v.additive_rows.all()], [(a.pk, Decimal("3"))])
        # the average real yield from the corrections → one tap = new yield
        self.buy([R(item_id=self.breast.pk, qty=Decimal("40"), price=1000, real_full=1, real_partial=Decimal("8"))],
                 acc=self.acc2)
        st = wp.yield_stats(self.breast)
        self.assertEqual((st["avg"], st["n"]), (Decimal("45.00"), 1))      # 18 ready kg from 40
        self.client.post(reverse("warehouse:item_yield", args=[self.breast.pk]),
                         {"yield_kg": str(st["avg"]), "effective_date": jalali.format_input(self.today)})
        self.assertEqual(pricing.version_for(self.breast, self.today).yield_kg, Decimal("45.000"))
        self.assertEqual(pricing.version_for(self.breast, self.today).additive_rows.count(), 1)


class BackfillTests(Base):
    def test_existing_lines_get_exactly_their_version_prices(self):
        import importlib
        from django.apps import apps as django_apps
        from apps.central.models import CentralInvoiceLine
        self.version(self.breast)
        inv = central.save_item_invoice(req(self.cm), location=self.loc, invoice_date=self.today,
                                        lines=[L(self.breast.pk, 1, None)])
        amount = inv.amount
        CentralInvoiceLine.objects.update(purchase_price_used=None, additives_cost_used=None)   # as before T-093a
        m = importlib.import_module("apps.central.migrations.0012_t093a_line_purchase_price")
        m.backfill(django_apps, None)
        line = inv.current_lines()[0]
        self.assertEqual((line.purchase_price_used, line.additives_cost_used), (1000, 5000))
        inv.refresh_from_db()
        self.assertEqual(inv.amount, amount)
