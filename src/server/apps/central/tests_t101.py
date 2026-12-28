"""T-101 PART A (owner, D-119): one change, every place — cards and cash -> both central debts.

A «پرداخت به تأمین‌کننده» with side «مرکزی» is ONE document: expense + barat + central payment always have the same
amount, date and void state, on every path (expense page, ✎, card page, central page, owner delete / restore), for the
manager and the owner of every branch. Temporary test database only; invented amounts and names."""
import io
from datetime import timedelta

from django.core.management import call_command
from django.core.management.base import CommandError
from django.forms.models import model_to_dict
from django.urls import reverse

from apps.branch import services as branch_services
from apps.branch.models import CashClosing, Expense, PaymentSource
from apps.central import services as central
from apps.central.link_check import cash_problems, central_problems
from apps.central.models import CentralPayment
from apps.core import jalali
from apps.core.models import AuditLog, DeletedRecord
from apps.finance import services as finance
from apps.owner import delete as od
from apps.owner import record_edit as re_
from apps.parties import services as parties
from apps.parties.models import Barat
from apps.parties.tests_t013_flow import BRANCHES, D, req
from apps.parties.tests_t014a import T014aBase

DI = jalali.format_input(D)
D2 = D + timedelta(days=1)
AMOUNT = 2_000_000


class Base(T014aBase):
    def setUp(self):
        super().setUp()
        self.src2 = {}
        for code, loc in self.locs.items():
            src, _ = self.bank_source(loc)
            finance.set_opening(req(self.owner), source=src, amount=50_000_000, start_date=D - timedelta(days=5),
                                note="آزمون")
            other = next(s for s in finance.sources_of(loc) if s.pk != src.pk and s.is_active
                         and s.kind != PaymentSource.Kind.OTHER)
            finance.set_opening(req(self.owner), source=other, amount=50_000_000, start_date=D - timedelta(days=5),
                                note="آزمون")
            self.src2[code] = other
        self.n = 0

    # ---- the document
    def pay(self, code, user=None, amount=AMOUNT):
        loc = self.locs[code]
        src, _ = self.bank_source(loc)
        self.n += 1
        _, b = parties.pay_supplier(req(user or self.mgr[code]), location=loc, source=src, counterparty=self.ghasemi,
                                    target="central", day=D, amount=amount, note="", client_token=f"t101-{self.n}")
        return Barat.objects.get(pk=b.pk)

    def figures(self, code):
        loc = self.locs[code]
        src, _ = self.bank_source(loc)
        return {"card": finance.computed_balance(src, D2), "card2": finance.computed_balance(self.src2[code], D2),
                "debt": self.branch_debt(loc), "supplier": parties.account(self.gc).balance}

    def assert_doc(self, b, amount, day, live=True, card=None):
        """The three records of the document: same amount, same date, same void state."""
        b.refresh_from_db()
        p = CentralPayment.objects.get(pk=b.central_payment_id)
        e = Expense.objects.get(pk=b.expense_id)
        self.assertEqual((e.amount, p.amount, b.amount), (amount, amount, amount))
        self.assertEqual((e.expense_date, p.paid_on, b.barat_date), (day, day, day))
        self.assertEqual((e.is_void, p.is_void, b.is_void), (not live,) * 3)
        if card is not None:
            self.assertEqual(e.payment_source, card)

    def assert_figures(self, code, base, amount, on_card2=False):
        """card (the chosen card goes down once), branch debt and supplier balance go down by `amount` once."""
        now = self.figures(code)
        self.assertEqual(now["card"], base["card"] - (0 if on_card2 else amount))
        self.assertEqual(now["card2"], base["card2"] - (amount if on_card2 else 0))
        self.assertEqual(now["debt"], base["debt"] - amount)
        self.assertEqual(now["supplier"], base["supplier"] - amount)

    # ---- the two edit paths
    def edit_page(self, user, code, e, amount=None, day=None, card=None):
        self.login(user)
        e.refresh_from_db()
        r = self.client.post(reverse("branch:expense_edit", args=[code, e.pk]), {
            "expense_date": jalali.format_input(day or e.expense_date), "expense_time": "10:00",
            "amount": str(amount if amount is not None else e.amount), "description": e.description,
            "payment_source": (card or e.payment_source).pk, "source_note": ""})
        self.assertEqual(r.status_code, 302, r.content.decode()[:900])

    def edit_pencil(self, user, obj, **changes):
        self.login(user)
        obj.refresh_from_db()
        data = {"save": "1", "next": "/"}
        for f in re_.editable_fields(type(obj)):
            v = changes.get(f, getattr(obj, f))
            import datetime as _dt
            if isinstance(v, _dt.datetime):
                from django.utils import timezone as _tz
                v = _tz.localtime(v).strftime("%Y-%m-%d %H:%M:%S")
            elif isinstance(v, _dt.date):
                v = v.isoformat()
            elif isinstance(v, _dt.time):
                v = v.strftime("%H:%M")
            if isinstance(v, bool):
                if v:
                    data[f] = "on"
                continue
            data[f] = "" if v is None else str(v)
        key = re_.key_for(obj)
        r = self.client.post(f"/owner/record/{key}/{obj.pk}/", data)
        if r.status_code != 302:
            import re
            page = r.content.decode()
            errors = re.findall(r'(?:errorlist[^>]*>|msg--error[^>]*>)(.*?)</', page, re.S)
            self.fail(f"✎ not saved: {errors or page[-1500:]}")
        return r

    def void_page(self, user, code, e):
        self.login(user)
        r = self.client.post(reverse("branch:expense_void", args=[code, e.pk]), {"reason": "اشتباه"})
        self.assertEqual(r.status_code, 302)

    def void_pencil(self, user, e):
        self.login(user)
        r = self.client.post(f"/owner/record/expense/{e.pk}/", {"delete": "1", "reason": "اشتباه", "next": "/"})
        self.assertEqual(r.status_code, 302)


class SupplierDocumentTableTests(Base):
    """3 branches × (manager, owner) × (expense page, ✎) × (raise, lower, date, card, void); owner delete + restore."""

    def test_every_branch_role_and_path(self):
        for code in BRANCHES:
            src, _ = self.bank_source(self.locs[code])
            for role in ("manager", "owner"):
                user = self.mgr[code] if role == "manager" else self.owner
                for path in ("page", "pencil"):
                    with self.subTest(code=code, role=role, path=path):
                        base = self.figures(code)
                        b = self.pay(code)
                        e = Expense.objects.get(pk=b.expense_id)
                        self.assert_doc(b, AMOUNT, D)
                        self.assert_figures(code, base, AMOUNT)
                        edit = (lambda **k: self.edit_page(user, code, e, **k)) if path == "page" else \
                            (lambda amount=None, day=None: self.edit_pencil(
                                user, e, **({"amount": amount} if amount else {}),
                                **({"expense_date": day} if day else {})))
                        edit(amount=2_600_000)                                 # raise
                        self.assert_doc(b, 2_600_000, D)
                        self.assert_figures(code, base, 2_600_000)
                        edit(amount=1_400_000)                                 # lower (was refused)
                        self.assert_doc(b, 1_400_000, D)
                        self.assert_figures(code, base, 1_400_000)
                        edit(day=D2)                                           # date (was refused)
                        self.assert_doc(b, 1_400_000, D2)
                        self.assert_figures(code, base, 1_400_000)
                        if path == "page":                                     # the card: page only (✎ has no links)
                            self.edit_page(user, code, e, card=self.src2[code])
                            self.assert_doc(b, 1_400_000, D2, card=self.src2[code])
                            self.assert_figures(code, base, 1_400_000, on_card2=True)
                        if path == "page":                                     # void (was refused for the manager)
                            self.void_page(user, code, e)
                        else:
                            self.void_pencil(user, e)
                        self.assert_doc(b, 1_400_000, D2, live=False)
                        self.assertEqual(self.figures(code), base)
            # owner delete + restore of the whole document
            base = self.figures(code)
            b = self.pay(code)
            e = Expense.objects.get(pk=b.expense_id)
            batch = od.delete_record(req(self.owner), e)
            self.assert_doc(b, AMOUNT, D, live=False)
            self.assertEqual(self.figures(code), base)
            od.restore(req(self.owner), batch)
            self.assert_doc(b, AMOUNT, D)
            self.assert_figures(code, base, AMOUNT)
            self.edit_page(self.mgr[code], code, e, amount=900_000)              # still one document after restore
            self.assert_doc(b, 900_000, D)
            od.delete_record(req(self.owner), e)
            self.assertEqual(self.figures(code), base)

    def test_card_page_row_has_edit_like_other_rows(self):
        code = "fatemi"
        loc = self.locs[code]
        src, _ = self.bank_source(loc)
        b = self.pay(code)
        for u in (self.mgr[code], self.owner):
            self.login(u)
            page = self.client.get(f"/branch/{code}/cards/{src.pk}/?date={DI}").content.decode()
            self.assertIn(reverse("branch:expense_edit", args=[code, b.expense_id]), page)

    def test_central_page_edit_and_void_follow_and_no_dead_end(self):
        for code in BRANCHES:
            base = self.figures(code)
            b = self.pay(code)
            p = b.central_payment
            self.assertEqual(central.direct_kind(p), central.DIRECT_SUPPLIER)
            self.login(self.mgr[code])
            r = self.client.post(f"/branch/{code}/central/payments/{p.pk}/edit/", {"amount": "1,700,000", "date": DI})
            self.assertEqual(r.status_code, 302)
            self.assert_doc(b, 1_700_000, D)
            self.assert_figures(code, base, 1_700_000)
            r = self.client.post(f"/branch/{code}/central/payments/{p.pk}/void/", {"reason": "اشتباه"})
            self.assertEqual(r.status_code, 302)
            self.assert_doc(b, 1_700_000, D, live=False)
            self.assertEqual(self.figures(code), base)


class OwnerPencilOnBaratAndPaymentTests(Base):
    def test_barat_and_payment_pencil_change_the_expense_and_the_card(self):
        for code in BRANCHES:
            base = self.figures(code)
            b = self.pay(code)
            self.edit_pencil(self.owner, b, amount=2_300_000)
            self.assert_doc(b, 2_300_000, D)
            self.assert_figures(code, base, 2_300_000)
            p = CentralPayment.objects.get(pk=b.central_payment_id)
            self.edit_pencil(self.owner, p, amount=1_100_000, paid_on=D2)
            self.assert_doc(b, 1_100_000, D2)
            self.assert_figures(code, base, 1_100_000)
            # the barat ✎ never makes the expense smaller than the payment, and one payment is counted once
            self.assertEqual(central.expense_used(b.expense_id), 1_100_000)
            # the owner's ✎ delete of the payment voids the whole document (was a dead end)
            self.login(self.owner)
            r = self.client.post(f"/owner/record/central_payment/{p.pk}/", {"delete": "1", "reason": "x", "next": "/"})
            self.assertEqual(r.status_code, 302)
            self.assert_doc(b, 1_100_000, D2, live=False)
            self.assertEqual(self.figures(code), base)


class PlainPaymentTests(Base):
    def plain(self, code, e, amount):
        return central.save_payments(req(self.mgr[code]), location=self.locs[code], day=D,
                                     lines=[central.PaymentLine(f"e:{e.pk}", amount, "")])[0]

    def test_full_plain_payment_follows_amount_date_and_void(self):
        for code in BRANCHES:
            loc = self.locs[code]
            src, _ = self.bank_source(loc)
            debt0 = self.branch_debt(loc)
            e = self.expense(loc, src, 3_000_000, "پرداخت به مرکزی با فیش")
            p = self.plain(code, e, 3_000_000)
            for path in ("page", "pencil"):
                if path == "page":
                    self.edit_page(self.mgr[code], code, e, amount=3_500_000, day=D2)
                else:
                    self.edit_pencil(self.owner, e, amount=3_200_000)
                p.refresh_from_db()
                e.refresh_from_db()
                self.assertEqual((p.amount, p.paid_on), (e.amount, e.expense_date))
                self.assertEqual(self.branch_debt(loc), debt0 - e.amount)
            self.void_page(self.mgr[code], code, e)
            p.refresh_from_db()
            self.assertTrue(p.is_void)
            self.assertEqual(self.branch_debt(loc), debt0)

    def test_partial_plain_payment_stays_and_keeps_the_guard(self):
        code = "shahin"
        loc = self.locs[code]
        src, _ = self.bank_source(loc)
        e = self.expense(loc, src, 3_000_000, "هزینه با پرداخت بخشی")
        p = self.plain(code, e, 1_000_000)
        self.edit_page(self.mgr[code], code, e, amount=3_400_000)            # raise: the partial payment stays
        p.refresh_from_db()
        self.assertEqual(p.amount, 1_000_000)
        with self.assertRaisesMessage(branch_services.BusinessError, "۱٬۰۰۰٬۰۰۰"):
            central.check_expense_change(e, new_amount=900_000, user=self.mgr[code])
        with self.assertRaisesMessage(branch_services.BusinessError, "باطل کنید"):
            central.check_expense_change(e, new_date=D2, user=self.mgr[code])
        with self.assertRaisesMessage(branch_services.BusinessError, "باطل کنید"):
            central.check_expense_change(e, voiding=True, user=self.owner)

    def test_second_payment_from_the_supplier_expense(self):
        code = "shahrara"
        b = self.pay(code)
        e = Expense.objects.get(pk=b.expense_id)
        # an old second payment from the same expense (written before D-119): the document's part = expense − it
        CentralPayment.objects.filter(pk=b.central_payment_id).update(amount=1_500_000)
        Barat.objects.filter(pk=b.pk).update(amount=1_500_000)
        other = CentralPayment.objects.create(location=e.location, paid_on=D, amount=500_000, source_kind="expense",
                                              expense=e, created_by=self.owner)
        self.assertEqual(central.doc_mismatch(e), [])
        self.edit_page(self.mgr[code], code, e, amount=3_000_000)
        b.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual((b.amount, b.central_payment.amount, other.amount), (2_500_000, 2_500_000, 500_000))
        self.assertEqual(central.expense_used(e.pk), 3_000_000)                    # counted once
        e.refresh_from_db()
        with self.assertRaisesMessage(branch_services.BusinessError, "صفر یا منفی"):
            central.check_expense_change(e, new_amount=500_000, user=self.owner)


class CashTests(Base):
    """The cash report → automatic settlement → both debts, after every kind of change."""

    def consistent(self, code, central_rows_total):
        loc = self.locs[code]
        self.assertEqual(cash_problems(loc), [])
        self.assertEqual(self.branch_debt(loc), self.debt0 - central_rows_total)

    def test_every_cash_change_every_branch(self):
        for code in BRANCHES:
            loc = self.locs[code]
            self.debt0 = self.branch_debt(loc)
            arsh, gh = self.pos(self.arsh, code), self.ghasemi_pos(loc)
            c = self.post_closing(code, [(gh, 4_000_000, "central")])
            self.consistent(code, 4_000_000)
            self.post_closing_edit(code, c, [(gh, 5_000_000, "central")])                      # raise
            self.consistent(code, 5_000_000)
            self.post_closing_edit(code, c, [(gh, 3_000_000, "central")])                      # lower
            self.consistent(code, 3_000_000)
            self.post_closing_edit(code, c, [(arsh, 3_000_000, "central")])                    # supplier
            self.consistent(code, 3_000_000)
            self.post_closing_edit(code, c, [(arsh, 3_000_000, "branch")])                     # side
            self.consistent(code, 0)
            self.post_closing_edit(code, c, [(gh, 2_000_000, "central")])
            self.consistent(code, 2_000_000)
            self.post_closing_edit(code, c, [])                                                # remove
            self.consistent(code, 0)
            self.post_closing_edit(code, c, [(gh, 2_000_000, "central")])
            # date move (owner ✎ on the report): the settlement takes the new date (was left on the old day)
            self.edit_pencil(self.owner, c, business_date=D2)
            c.refresh_from_db()
            self.assertEqual(c.business_date, D2)
            self.assertFalse(Barat.objects.filter(closing=c, is_void=False).exclude(barat_date=D2).exists())
            self.assertFalse(CentralPayment.objects.filter(closing=c, is_void=False).exclude(paid_on=D2).exists())
            self.consistent(code, 2_000_000)
            # column move, void, restore, clear day + undo
            branch_services.move_cash_column(req(self.owner), loc, D2, 3, 1)
            self.consistent(code, 2_000_000)
            c.refresh_from_db()
            branch_services.void_closing(req(self.mgr[code]), c, "آزمون")
            self.consistent(code, 0)
            branch_services.restore_closing(req(self.mgr[code]), c)
            self.consistent(code, 2_000_000)
            branch_services.clear_cash_day(req(self.owner), loc, D2)
            self.consistent(code, 0)
            branch_services.undo_clear_cash_day(req(self.owner), loc, D2)
            self.consistent(code, 2_000_000)
            branch_services.void_closing(req(self.owner), CashClosing.objects.get(pk=c.pk), "پایان")

    def post_closing_edit(self, code, c, rows):
        self.login(self.mgr[code])
        data = self.closing_data(code, rows)
        data["shift"] = str(c.shift)
        r = self.client.post(f"/branch/{code}/closings/{c.pk}/edit/", data)
        self.assertEqual(r.status_code, 302, r.content.decode()[:600])


class OldMismatchTests(Base):
    def make_mismatch(self, code):
        b = self.pay(code)
        CentralPayment.objects.filter(pk=b.central_payment_id).update(amount=1_800_000)   # an old record
        Barat.objects.filter(pk=b.pk).update(amount=1_800_000)
        return b, Expense.objects.get(pk=b.expense_id)

    def test_never_changed_silently_owner_picks_then_all_equal(self):
        code = "fatemi"
        b, e = self.make_mismatch(code)
        self.assertEqual([x.pk for x in central.mismatched_documents()], [e.pk])
        # a manager: a short message, nothing saved
        self.login(self.mgr[code])
        r = self.client.post(reverse("branch:expense_edit", args=[code, e.pk]), {
            "expense_date": DI, "expense_time": "10:00", "amount": "2,100,000", "description": e.description,
            "payment_source": e.payment_source_id, "source_note": ""})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "باید مبلغ درست را تأیید کند")
        e.refresh_from_db()
        self.assertEqual(e.amount, AMOUNT)
        self.assertNotContains(r, "expenses/%d/resolve/" % e.pk)
        # the owner: both amounts on the edit page and the short list on the home page
        self.login(self.owner)
        page = self.client.get(reverse("branch:expense_edit", args=[code, e.pk]))
        self.assertContains(page, "۲٬۰۰۰٬۰۰۰")
        self.assertContains(page, "۱٬۸۰۰٬۰۰۰")
        self.assertContains(self.client.get("/owner/"), "سند ناهمسان")
        with self.assertRaises(branch_services.BusinessError):                 # no silent change by the owner either
            central.check_expense_change(e, new_amount=2_100_000, user=self.owner)
        before = self.figures(code)
        r = self.client.post(reverse("branch:expense_resolve", args=[code, e.pk]), {"pick": f"p{b.central_payment_id}"})
        self.assertEqual(r.status_code, 302)
        self.assert_doc(b, 1_800_000, D)
        now = self.figures(code)
        self.assertEqual((now["debt"], now["supplier"]), (before["debt"], before["supplier"]))   # debts kept
        self.assertEqual(now["card"], before["card"] + 200_000)                                    # the card follows
        self.assertEqual(central.mismatched_documents(), [])
        self.assertNotContains(self.client.get("/owner/"), "سند ناهمسان")

    def test_note_only_edit_of_an_old_document_changes_nothing(self):
        """finance-reviewer T-101 BLOCKER: a save that changes only the note / time must not make the payment and
        the barat take the expense's figure."""
        code = "shahrara"
        b, e = self.make_mismatch(code)
        before = self.figures(code)
        for u in (self.mgr[code], self.owner):
            self.login(u)
            r = self.client.post(reverse("branch:expense_edit", args=[code, e.pk]), {
                "expense_date": DI, "expense_time": "11:00", "amount": str(AMOUNT), "description": e.description,
                "payment_source": e.payment_source_id, "source_note": "فقط توضیح"})
            self.assertEqual(r.status_code, 200)
        with self.assertRaises(branch_services.BusinessError):
            re_.save_edit(req(self.mgr[code]), e, re_.form_class(Expense)(
                {"expense_date": D.isoformat(), "expense_time": "11:00", "amount": str(AMOUNT),
                 "description": "تغییر شرح", "source_note": "", "category": ""}, instance=Expense.objects.get(pk=e.pk)))
        b.refresh_from_db()
        self.assertEqual((b.amount, b.central_payment.amount), (1_800_000, 1_800_000))
        self.assertEqual(self.figures(code), before)

    def test_command_lists_and_writes_nothing(self):
        out = io.StringIO()
        call_command("check_central_links", stdout=out)
        self.assertIn("0 different", out.getvalue())
        b, e = self.make_mismatch("shahin")
        counts = (AuditLog.objects.count(), Expense.objects.count(), CentralPayment.objects.count(),
                  Barat.objects.count(), DeletedRecord.objects.count())
        snap = model_to_dict(Expense.objects.get(pk=e.pk))
        out = io.StringIO()
        with self.assertRaises(CommandError):
            call_command("check_central_links", stdout=out)
        text = out.getvalue()
        self.assertIn("شاهین", text)
        self.assertIn("2,000,000".replace(",", "٬") if False else "اختلاف 200,000", text)
        self.assertEqual(counts, (AuditLog.objects.count(), Expense.objects.count(), CentralPayment.objects.count(),
                                  Barat.objects.count(), DeletedRecord.objects.count()))
        self.assertEqual(snap, model_to_dict(Expense.objects.get(pk=e.pk)))
        self.assertEqual(len(central_problems(self.locs["shahin"])), 1)
