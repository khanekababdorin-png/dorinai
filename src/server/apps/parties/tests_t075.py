"""T-075 (owner): counterparties — real-name labels, two-box list with balances, no deactivation with an open balance
(owner-only write-off), central manager's purchase invoices (central only, once, edit / void, similar warning,
double click once). All three branches. Invented amounts only."""
from datetime import timedelta

from django.test import override_settings
from django.utils import timezone

from apps.core import jalali
from apps.core.models import AuditLog
from apps.core.templatetags.fa import rial
from apps.parties import services as parties
from apps.parties.forms import OpeningForm
from apps.parties.models import CounterpartyEntry
from .tests_t013_flow import BRANCHES, CROCKERY_INVOICE, D, Base, req

M = 1_000_000


class LabelTests(Base):
    def test_opening_labels_use_real_names_sign_unchanged(self):
        o = req(self.owner)
        for code in BRANCHES:
            loc = self.locs[code]
            acc = parties.open_branch_account(o, location=loc, name=f"تره‌بار آزمون {code}")
            labels = dict(OpeningForm(acc=acc).fields["direction"].choices)
            self.assertEqual(labels["we_owe"], f"{loc.name} به تره‌بار آزمون {code} بدهکار است")
            self.assertEqual(labels["party_owes"], f"{loc.name} از تره‌بار آزمون {code} طلبکار است")
            parties.set_opening(o, acc=acc, direction="we_owe", amount=5 * M, start_date=D, note="آزمون")
            a = parties.account(acc)
            self.assertEqual(a.balance, 5 * M)                                   # sign / amount unchanged
            self.assertEqual(a.balance_label, f"{loc.name} به تره‌بار آزمون {code} بدهکار است")
            parties.set_opening(o, acc=acc, direction="party_owes", amount=2 * M, start_date=D, note="آزمون")
            self.assertEqual(parties.account(acc).balance, -2 * M)
        labels = dict(OpeningForm(acc=self.crockery).fields["direction"].choices)
        self.assertEqual(labels["we_owe"], "مرکزی به ظروف X بدهکار است")


class ListTests(Base):
    def test_owner_two_boxes_name_and_balance(self):
        self.login(self.owner)
        page = self.client.get("/owner/parties/").content.decode()
        self.assertIn("طرف‌حساب‌های مرکزی", page)
        self.assertIn("طرف‌حساب‌های شعب", page)
        self.assertLess(page.index("طرف‌حساب‌های مرکزی"), page.index("طرف‌حساب‌های شعب"))
        self.assertIn("با مرکزی", page)
        self.assertIn("ظروف X", page)
        self.assertIn("مرکزی بدهکار", page)                                 # crockery: central owes 100M
        self.assertNotIn("گردش حساب", page)                                   # details only after the name

    def test_manager_list_own_branch_balance_no_inactive(self):
        o = req(self.owner)
        for code in BRANCHES:
            loc = self.locs[code]
            acc = parties.open_branch_account(o, location=loc, name=f"لبنیات {code}")
            parties.set_opening(o, acc=acc, direction="settled", amount=0, start_date=D, note="آزمون")
            gone = parties.open_branch_account(o, location=loc, name=f"قدیمی {code}")
            parties.set_account_active(o, acc=gone, active=False, reason="آزمون")      # no history -> allowed
            self.login(self.mgr[code])
            page = self.client.get(f"/branch/{code}/suppliers/").content.decode()
            self.assertIn(f"لبنیات {code}", page)
            self.assertIn(f"طرف‌حساب‌ها — شعبه {loc.name}", page)                # T-093c: the title once, tiles without it
            self.assertNotIn(f"قدیمی {code}", page)                            # deactivated: owner only
            self.assertNotIn("ظروف X", page)                                   # central accounts never
            self.login(self.owner)
            self.assertIn(f"قدیمی {code}", self.client.get(f"/branch/{code}/suppliers/").content.decode())


class DeactivateTests(Base):
    def test_open_balance_blocks_deactivation_even_for_owner(self):
        o = req(self.owner)
        cp = self.crockery.counterparty
        with self.assertRaises(parties.BusinessError):
            parties.set_active(o, cp=cp, active=False, reason="آزمون")
        with self.assertRaises(parties.BusinessError):
            parties.set_account_active(o, acc=self.crockery, active=False, reason="آزمون")
        cp.refresh_from_db()
        self.assertTrue(cp.is_active)

    def test_unknown_balance_with_history_blocks(self):
        o = req(self.owner)
        acc = parties.open_branch_account(o, location=self.locs["fatemi"], name="بدون افتتاحیه")
        parties.save_entry(o, acc=acc, kind=CounterpartyEntry.Kind.INVOICE, entry_date=D, amount=M)
        with self.assertRaises(parties.BusinessError):
            parties.set_account_active(o, acc=acc, active=False, reason="آزمون")
        with self.assertRaises(parties.BusinessError):                         # cannot write off an unknown balance
            parties.write_off_and_deactivate(o, acc=acc, reason="آزمون", confirm=True)
        acc.refresh_from_db()
        self.assertTrue(acc.is_active)
        self.login(self.owner)                                                 # owner answer (3): simple message
        page = self.client.get(f"/owner/parties/account/{acc.pk}/toggle/").content.decode()
        self.assertIn("اول مبلغ افتتاحیه را ثبت کنید (صفر هم مجاز است)", page)
        self.assertNotIn('name="confirm"', page)
        parties.set_opening(o, acc=acc, direction="settled", amount=0, start_date=D + timedelta(days=1), note="صفر")
        parties.set_account_active(o, acc=acc, active=False, reason="آزمون")      # zero opening -> allowed
        acc.refresh_from_db()
        self.assertFalse(acc.is_active)

    def test_owner_write_off_both_directions_then_deactivate(self):
        o = req(self.owner)
        cp = self.crockery.counterparty
        inv = CounterpartyEntry.objects.get(account=self.crockery, kind="invoice")
        with self.assertRaises(parties.BusinessError):                         # needs the clear confirmation
            parties.write_off_and_deactivate(o, cp=cp, reason="اختلاف جزئی", confirm=False)
        with self.assertRaises(parties.BusinessError):                         # owner only
            parties.write_off(req(self.mgr["fatemi"]), acc=self.crockery, reason="x", confirm=True)
        parties.write_off_and_deactivate(o, cp=cp, reason="اختلاف جزئی", confirm=True)
        cp.refresh_from_db()
        self.assertFalse(cp.is_active)
        self.assertEqual(parties.account(self.crockery).balance, 0)
        w = CounterpartyEntry.objects.get(account=self.crockery, kind="writeoff_down")
        self.assertEqual((w.amount, w.payment_source_id), (CROCKERY_INVOICE, None))  # its own entry, no money moves
        inv.refresh_from_db()
        self.assertEqual((inv.amount, inv.is_void), (CROCKERY_INVOICE, False))       # old records unchanged
        self.assertTrue(AuditLog.objects.filter(action="counterparty_entry.writeoff").exists())
        # the other direction: the supplier owes DORIN
        acc = parties.open_branch_account(o, location=self.locs["shahin"], name="بدهکار به ما")
        parties.set_opening(o, acc=acc, direction="party_owes", amount=300_000, start_date=D, note="آزمون")
        parties.write_off_and_deactivate(o, acc=acc, reason="گرد کردن", confirm=True)
        self.assertEqual(parties.account(acc).balance, 0)
        self.assertTrue(CounterpartyEntry.objects.filter(account=acc, kind="writeoff_up", amount=300_000).exists())

    def test_write_off_moves_no_money_and_void_is_owner_only(self):
        from apps.branch import services as branch_services
        from apps.finance import services as finance
        o = req(self.owner)
        for code in BRANCHES:
            loc = self.locs[code]
            src, _ = self.bank_source(loc)
            finance.set_opening(o, source=src, amount=50 * M, start_date=D, note="شمارش")
            acc = parties.open_branch_account(o, location=loc, name=f"اختلاف {code}")
            parties.set_opening(o, acc=acc, direction="we_owe", amount=400_000, start_date=D, note="آزمون")
            before = (finance.computed_balance(src, D), repr(branch_services.day_summary(loc, D)))
            w = parties.write_off(o, acc=acc, reason="گرد کردن", confirm=True)
            w.entry_date = D
            w.save(update_fields=["entry_date"])               # same day as the source figures
            after = (finance.computed_balance(src, D), repr(branch_services.day_summary(loc, D)))
            self.assertEqual(before, after)                       # no source / expense effect
            with self.assertRaises(parties.BusinessError):
                parties.void_entry(req(self.mgr[code]), w, "x")
            parties.void_entry(o, w, "اشتباه")
            self.assertEqual(parties.account(acc).balance, 400_000)

    def test_deactivated_hidden_everywhere_owner_can_reactivate(self):
        o = req(self.owner)
        cp = self.crockery.counterparty
        parties.write_off_and_deactivate(o, cp=cp, reason="آزمون", confirm=True)
        for code in BRANCHES:
            self.assertNotIn(cp, list(parties.supplier_choices(self.locs[code])))
            self.assertFalse(parties.pos_account_choices(self.locs[code]).filter(pk=self.crockery.pk).exists())
        self.assertFalse(parties.central_purchase_accounts().filter(pk=self.crockery.pk).exists())
        self.login(self.owner)
        page = self.client.get("/owner/parties/").content.decode()
        self.assertIn("غیرفعال (", page)
        self.assertIn("طرف‌حساب غیرفعال", page)
        parties.set_active(o, cp=cp, active=True, reason="برگشت")
        cp.refresh_from_db()
        self.assertTrue(cp.is_active)

    def test_owner_toggle_page_offers_write_off(self):
        self.login(self.owner)
        cp = self.crockery.counterparty
        page = self.client.get(f"/owner/parties/{cp.pk}/toggle/").content.decode()
        self.assertIn("حذف اختلاف و غیرفعال‌کردن", page)
        self.assertIn(str(rial(CROCKERY_INVOICE // 10)), page)                # large amount in toman
        self.assertIn("تومان", page)
        self.assertIn("مرکزی به ظروف X بدهکار است", page)                     # direction + name
        r = self.client.post(f"/owner/parties/{cp.pk}/toggle/", {"reason": "اختلاف جزئی", "confirm": "1"})
        self.assertEqual(r.status_code, 302)
        cp.refresh_from_db()
        self.assertFalse(cp.is_active)


class CentralPurchaseTests(Base):
    URL = "/central-office/purchases/"

    def post(self, acc, amount, token, day=None, **extra):
        return self.client.post(self.URL, {"account": str(acc.pk), "entry_date": jalali.format_input(day or self.today),
                                           "amount": f"{amount:,}", "client_token": token, **extra})

    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()

    def test_raises_central_debt_once_double_click_once(self):
        self.login(self.owner)          # T-107b (D-127): a plain invoice is the owner's now
        before = parties.account(self.gc).balance
        self.assertEqual(self.post(self.gc, 7 * M, "tok-1").status_code, 302)
        self.assertEqual(self.post(self.gc, 7 * M, "tok-1").status_code, 302)   # double click / resubmit
        self.assertEqual(CounterpartyEntry.objects.filter(client_token="tok-1").count(), 1)
        self.assertEqual(parties.account(self.gc).balance, before + 7 * M)
        e = CounterpartyEntry.objects.get(client_token="tok-1")
        self.assertEqual((e.kind, e.account_id, e.location_id), ("invoice", self.gc.pk, None))

    def test_only_central_counterparties(self):
        o = req(self.owner)
        branch_acc = parties.open_branch_account(o, location=self.locs["fatemi"], name="فقط فاطمی")
        self.login(self.owner)          # T-107b (D-127): a plain invoice is the owner's now
        page = self.client.get(self.URL).content.decode()
        self.assertIn("ظروف X", page)
        self.assertNotIn("فقط فاطمی", page)
        r = self.post(branch_acc, M, "tok-b")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(CounterpartyEntry.objects.filter(client_token="tok-b").exists())
        with self.assertRaises(parties.BusinessError):                         # service: no branch account, no payment
            parties.save_entry(req(self.cm), acc=self.gc, kind="payment", entry_date=self.today, amount=M)
        with self.assertRaises(parties.BusinessError):
            parties.save_entry(req(self.cm), acc=branch_acc, kind="invoice", entry_date=self.today, amount=M)

    def test_branch_manager_has_no_access(self):
        for code in BRANCHES:
            self.login(self.mgr[code])
            self.assertEqual(self.client.get(self.URL).status_code, 404)

    @override_settings(PREWARN_ENABLED=True)
    def test_similar_warning_never_blocks(self):
        self.login(self.owner)          # T-107b (D-127): a plain invoice is the owner's now
        self.post(self.gc, 10 * M, "tok-a")
        r = self.post(self.gc, 10_500_000, "tok-c")                            # within 10 % on the same date
        self.assertEqual(r.status_code, 200)
        page = r.content.decode()
        self.assertIn("برای این تأمین‌کننده امروز قبلاً فاکتور", page)
        self.assertIn("ثبت با همین مقدار", page)
        self.assertIn("اصلاح", page)
        self.assertFalse(CounterpartyEntry.objects.filter(client_token="tok-c").exists())
        self.assertEqual(self.post(self.gc, 10_500_000, "tok-c", warn_ok=r.prewarn_gate.token).status_code, 302)
        self.assertTrue(CounterpartyEntry.objects.filter(client_token="tok-c").exists())
        self.assertEqual(self.post(self.gc, 20 * M, "tok-d").status_code, 302)  # not close -> no warning
        # another invoice date -> no warning (the invoice date counts, not the day of entry)
        self.assertEqual(self.post(self.gc, 10 * M, "tok-e", day=self.today - timedelta(days=1)).status_code, 302)

    @override_settings(PREWARN_ENABLED=True)
    def test_owner_central_invoice_gets_same_warning(self):
        o = req(self.owner)
        parties.save_entry(o, acc=self.gc, kind="invoice", entry_date=D, amount=4 * M)
        self.login(self.owner)
        url = f"/owner/parties/account/{self.gc.pk}/entry/"
        data = {"kind": "invoice", "entry_date": jalali.format_input(D), "amount": "4,100,000", "description": "",
                "external_ref": "", "client_token": "own-1"}
        r = self.client.post(url, data)
        self.assertEqual(r.status_code, 200)
        self.assertIn("قبلاً فاکتور", r.content.decode())
        for _ in range(2):                                      # confirmed, then a double tap: recorded once
            self.assertEqual(self.client.post(url, {**data, "warn_ok": r.prewarn_gate.token}).status_code, 302)
        self.assertEqual(CounterpartyEntry.objects.filter(client_token="own-1").count(), 1)

    def test_edit_and_void_correct_the_debt_with_log(self):
        self.login(self.cm)
        before = parties.account(self.gc).balance
        parties.save_entry(req(self.cm), acc=self.gc, kind="invoice", entry_date=self.today, amount=6 * M, client_token="tok-e1")
        e = CounterpartyEntry.objects.get(client_token="tok-e1")
        r = self.client.post(f"{self.URL}{e.pk}/edit/", {"entry_date": jalali.format_input(self.today), "amount": "8,000,000"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(parties.account(self.gc).balance, before + 8 * M)
        self.assertTrue(AuditLog.objects.filter(action="counterparty_entry.update", object_id=str(e.pk)).exists())
        r = self.client.post(f"{self.URL}{e.pk}/void/", {"reason": "اشتباه"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(parties.account(self.gc).balance, before)
        e.refresh_from_db()
        self.assertTrue(e.is_void)                                             # voided, never deleted

    def test_central_manager_sees_supplier_debts_same_as_owner_view_only(self):
        """Owner answer T-075 (1): central's debt to each central supplier, view only, same numbers as the owner
        dashboard; branch managers never."""
        self.login(self.cm)
        parties.save_entry(req(self.cm), acc=self.gc, kind="invoice", entry_date=self.today, amount=3 * M, client_token="tok-debt")
        cm_page = self.client.get(self.URL).content.decode()
        self.assertIn("بدهی مرکزی به تأمین‌کنندگان مرکزی", cm_page)
        start = cm_page.index('id="supplier-debts"')
        cm_block = cm_page[start:cm_page.index("</section>", start)]
        debts = parties.central_supplier_debts(timezone.localdate())
        self.assertTrue(debts.rows)
        for a in debts.rows:
            self.assertIn(a.counterparty.name, cm_block)
        self.assertNotIn("<form", cm_block)                                    # view only: no change buttons
        self.assertNotIn("href=", cm_block)
        self.login(self.owner)
        # T-086: the former owner page is removed — the owner's home lists the same accounts with the same figures
        owner_rows = next(p for p in self.client.get("/owner/").context["party_lists"] if p.key == "central").rows
        self.assertEqual(sorted((a.acc.pk, a.balance) for a in owner_rows), sorted((a.acc.pk, a.balance) for a in debts.rows))
        cm_list = cm_block[cm_block.index('<ul class="debt-list">'):cm_block.index("</ul>") + 5]
        self.assertIn(str(rial(CROCKERY_INVOICE)), cm_list)
        for code in BRANCHES:                                                  # branch managers: never
            self.login(self.mgr[code])
            self.assertEqual(self.client.get(self.URL).status_code, 404)
            page = self.client.get(f"/branch/{code}/suppliers/").content.decode()
            self.assertNotIn("بدهی مرکزی به تأمین‌کنندگان مرکزی", page)
            self.assertNotIn("ظروف X", page)

    def test_central_manager_cannot_change_owner_invoice(self):
        inv = CounterpartyEntry.objects.get(account=self.crockery, kind="invoice")   # recorded by the owner
        self.login(self.cm)
        self.client.post(f"{self.URL}{inv.pk}/void/", {"reason": "x"})
        inv.refresh_from_db()
        self.assertFalse(inv.is_void)
        with self.assertRaises(parties.BusinessError):
            parties.void_entry(req(self.cm), inv, "x")
