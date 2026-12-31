"""T-077 (owner, D-097): the accountant «حسابدار» — VIEW ONLY of the 3 branches and Central, exits only as ONE total
«مجموع خروج‌ها». Every allowed page opens; every other page and every change request is refused on the server; no
exit detail leaks; the numbers equal the owner's. Plus the T-075 display fix of write-offs. Invented data only."""
import re

from django.urls import reverse

from apps.accounts.models import Role, User
from apps.branch.models import Expense
from apps.branch.tests import PW
from apps.central.models import CentralInvoice
from apps.core import jalali
from apps.core.models import AuditLog, Location
from apps.finance.models import SourceExit
from apps.finance.tests_t074 import T074Base, req
from apps.loans.models import GoodsLoan
from apps.parties import services as parties
from apps.parties.models import CounterpartyEntry
from apps.personnel.models import Employee

NUM = re.compile(r'<span class="num" dir="ltr">([^<]*)</span>')
WRITE_LINK = re.compile(r'href="[^"]*/(edit|void|delete|new|save|toggle|approve|reject|confirm|opening|entry|exit|'
                        r'real|record|supplier-payment|day-tools|return)/')


class AccountantBase(T074Base):
    def setUp(self):
        super().setUp()
        self.acct = User.objects.create_user("t_acct77", password=PW, role=Role.ACCOUNTANT)
        self.kitchen = Location.objects.filter(kind=Location.Kind.KITCHEN, is_active=True).first()
        o = req(self.owner)
        self.acc = {}
        for code, loc in self.locs.items():
            acc = parties.open_branch_account(o, location=loc, name=f"لبنیات آزمون {code}")
            parties.set_opening(o, acc=acc, direction="we_owe", amount=3_000_000, start_date=self.today, note="آزمون")
            self.acc[code] = acc
        CentralInvoice.objects.create(location=self.locs["shahin"], invoice_date=self.today, description="اقلام آزمون",
                                      amount=4_400_000, created_by=self.owner, status=CentralInvoice.Status.PENDING,
                                      created_side=CentralInvoice.Side.CENTRAL)

    def pages(self, code):
        d = jalali.format_input(self.today)
        return [f"/branch/{code}/cash/?date={d}", f"/branch/{code}/cards/{self.src[code].pk}/?date={d}",
                f"/branch/{code}/expenses/?date={d}", f"/branch/{code}/suppliers/",
                f"/branch/{code}/suppliers/{self.acc[code].pk}/"]


class AllowedPagesTests(AccountantBase):
    def test_role_sees_all_branches_and_central_view_only(self):
        self.assertTrue(self.acct.is_accountant)
        for loc in list(self.locs.values()) + [self.kitchen]:
            self.assertTrue(self.acct.can_view_location(loc))
            self.assertFalse(self.acct.can_write_location(loc))

    def test_allowed_pages_open_without_any_change_button(self):
        self.login(self.acct)
        self.assertRedirects(self.client.get("/"), "/accountant/", fetch_redirect_response=False)
        urls = ["/accountant/", "/accountant/central-debts/", "/accountant/invoices/",
                "/accountant/invoices/?branch=shahin"]
        for code in self.locs:
            urls += self.pages(code)
            self.assertEqual(self.client.get(f"/branch/{code}/cards/").status_code, 302)
        for url in urls:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            page = r.content.decode()
            main = page.split("<main", 1)[1]
            forms = re.findall(r'<form[^>]*method="post"[^>]*>', main, flags=re.I)
            # no change form but the accountant's own marks and start date (T-110 part C, D-130)
            self.assertEqual([f for f in forms if 'action="/accountant/' not in f], [], url)
            main = re.sub(r'href="/warehouse/\w+/invoices/new/"', "", main)      # the accountant's own main button (T-110 part C)
            self.assertIsNone(WRITE_LINK.search(main), (url, WRITE_LINK.search(main) and WRITE_LINK.search(main).group(0)))
            self.assertNotIn("✎", main, url)
            self.assertNotIn("🗑", main, url)
        page = self.client.get("/accountant/invoices/?branch=shahin").content.decode()
        self.assertIn("اقلام آزمون", page)
        self.assertIn("در انتظار تأیید", page)                               # with its status
        page = self.client.get("/accountant/central-debts/").content.decode()
        self.assertIn("جمع بدهی مرکزی", page)

    def test_owner_creates_the_role_others_cannot(self):
        self.login(self.owner)
        page = self.client.get(reverse("accounts:user_create")).content.decode()
        self.assertIn('value="accountant"', page)
        r = self.client.post(reverse("accounts:user_create"), {
            "username": "t_acct_new", "display_name": "حسابدار آزمون", "role": "accountant",
            "password1": "Dorin-Test-Pass-77!", "password2": "Dorin-Test-Pass-77!"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(User.objects.get(username="t_acct_new").role, Role.ACCOUNTANT)
        for u in (self.partner, self.fatemi, self.acct):
            self.login(u)
            self.assertIn(self.client.get(reverse("accounts:user_create")).status_code, (403, 404))
            self.assertIn(self.client.post(reverse("accounts:user_create"), {
                "username": "t_bad", "role": "accountant", "password1": "x", "password2": "x"}).status_code, (403, 404))
        self.assertFalse(User.objects.filter(username="t_bad").exists())


class RefusedTests(AccountantBase):
    def test_every_other_page_is_closed(self):
        self.login(self.acct)
        emp = Employee.objects.filter(location=self.locs["shahin"]).first()
        x = next(iter(self.ex.values()))
        urls = ["/owner/", "/owner/central/", "/owner/parties/", "/owner/audit/", "/owner/personnel/",
                "/owner/messages/", "/owner/files/", "/owner/restart/", "/accounts/users/", "/accounts/users/new/",
                "/owner/website/", "/central-office/", "/central-office/shahin/", "/central-office/purchases/",
                "/loans/", "/loans/shahin/", f"/loans/{self.kitchen.code}/",
                f"/branch/{self.kitchen.code}/personnel/", "/branch/shahin/personnel/", "/branch/shahin/files/",
                "/branch/shahin/central/", "/branch/shahin/sources/", "/branch/shahin/pos-x/",
                "/branch/shahin/closings/", "/branch/shahin/receivables/", "/branch/shahin/",
                f"/branch/shahin/exits/{x.pk}/edit/", f"/branch/shahin/exits/{x.pk}/void/",
                "/branch/shahin/suggest/exit.note/", "/owner/suggest/exit.note/",
                f"/record/source_exit/{x.pk}/", "/branch/shahin/expenses/new/"]
        if emp is not None:
            urls.append(f"/branch/shahin/personnel/{emp.pk}/")
        for url in urls:
            self.assertIn(self.client.get(url).status_code, (403, 404), url)

    def test_every_change_request_is_refused_and_nothing_changes(self):
        def counts():
            return (Expense.objects.count(), SourceExit.objects.count(), CounterpartyEntry.objects.count(),
                    CentralInvoice.objects.count(), GoodsLoan.objects.count(), User.objects.count(),
                    sorted(CentralInvoice.objects.values_list("status", flat=True)))
        before = counts()
        self.login(self.acct)
        audit_before = AuditLog.objects.exclude(action__startswith="auth.").count()
        inv = CentralInvoice.objects.get()
        x = next(iter(self.ex.values()))
        d = jalali.format_input(self.today)
        for code in self.locs:
            src = self.src[code].pk
            posts = [
                (f"/branch/{code}/cash/save/", {"date": d}),
                (f"/branch/{code}/cards/{src}/save/", {"action": "expense", "date": d, "amount": "100,000"}),
                (f"/branch/{code}/cards/{src}/save/", {"action": "exit", "date": d, "title": "A", "amount": "1"}),
                (f"/branch/{code}/cards/{src}/save/", {"action": "real", "date": d, "amount": "1"}),
                (f"/branch/{code}/expenses/new/", {"expense_date": d, "amount": "1"}),
                (f"/branch/{code}/sources/{src}/exit/", {"amount": "1"}),
                (f"/branch/{code}/suppliers/{self.acc[code].pk}/entry/", {"kind": "payment", "amount": "1"}),
                (f"/branch/{code}/suppliers/{self.acc[code].pk}/opening/", {"amount": "1"}),
                (f"/branch/{code}/suppliers/", {}), (f"/branch/{code}/cash/", {"date": d}),
                (f"/branch/{code}/central/invoices/{inv.pk}/confirm/", {}),
                (f"/loans/{code}/new/", {"borrower": "fatemi", "goods": "x", "quantity": "1", "unit": "عدد"}),
            ]
            for url, data in posts:
                self.assertEqual(self.client.post(url, data).status_code, 403, url)
        for url in (f"/branch/shahin/exits/{x.pk}/void/", "/accounts/users/new/", "/owner/allowances/",
                    "/central-office/shahin/", f"/central-office/shahin/invoices/{inv.pk}/confirm/",
                    "/accountant/", "/accountant/invoices/", f"/record/source_exit/{x.pk}/"):
            self.assertEqual(self.client.post(url, {"reason": "آزمون", "amount": "1"}).status_code, 403, url)
        self.assertEqual(counts(), before)
        self.assertEqual(AuditLog.objects.exclude(action__startswith="auth.").count(), audit_before)
        # own password change and sign out stay possible (account security, not business data)
        self.assertNotEqual(self.client.post(reverse("accounts:password_change"), {}).status_code, 403)
        self.assertEqual(self.client.post(reverse("accounts:logout")).status_code, 302)


class ExitsTotalOnlyTests(AccountantBase):
    def test_only_one_total_line_no_exit_detail_anywhere(self):
        self.login(self.acct)
        for code, src in self.src.items():
            mine = [x for (c, _), x in self.ex.items() if c == code]
            if not mine:
                continue
            page = self.client.get(f"/branch/{code}/cards/{src.pk}/").content.decode()
            main = page.split("<main", 1)[1]
            self.assertEqual(main.count("مجموع خروج‌ها"), 1, code)
            from apps.core.templatetags.fa import rial
            self.assertIn(str(rial(sum(x.amount for x in mine))), main)
            for x in mine:
                self.assertNotIn(x.note, page, code)                         # no description
                self.assertNotIn(x.get_title_display(), page, code)          # no name / letter
                self.assertNotIn(str(rial(x.amount)), main.replace(str(rial(sum(y.amount for y in mine))), ""), code)
                self.assertNotIn(f"/exits/{x.pk}/", page)
            self.assertNotIn("خروج درین", page)
            for url in self.pages(code):
                body = self.client.get(url).content.decode()
                for x in mine:
                    self.assertNotIn(x.note, body, url)


class SameNumbersTests(AccountantBase):
    def test_numbers_equal_the_owners(self):
        for code, src in self.src.items():
            self.login(self.owner)
            o_card = self.client.get(f"/branch/{code}/cards/{src.pk}/").context["fig"]
            o_cash = NUM.findall(self.client.get(f"/branch/{code}/cash/").content.decode().split('class="dg-grid', 1)[-1])
            o_exp = self.client.get(f"/branch/{code}/expenses/").context["summary"]
            o_led = self.client.get(f"/branch/{code}/suppliers/{self.acc[code].pk}/").context["led"]
            self.login(self.acct)
            a_card = self.client.get(f"/branch/{code}/cards/{src.pk}/").context["fig"]
            a_cash = NUM.findall(self.client.get(f"/branch/{code}/cash/").content.decode().split('class="dg-grid', 1)[-1])
            a_exp = self.client.get(f"/branch/{code}/expenses/").context["summary"]
            a_led = self.client.get(f"/branch/{code}/suppliers/{self.acc[code].pk}/").context["led"]
            for k in ("outflow", "base", "inflow", "computed", "real", "diff"):
                self.assertEqual(getattr(a_card, k), getattr(o_card, k), (code, k))
            self.assertEqual(a_cash, o_cash, code)
            self.assertEqual(vars(a_exp), vars(o_exp), code)
            self.assertEqual((a_led.account.balance, a_led.payments, a_led.invoices),
                             (o_led.account.balance, o_led.payments, o_led.invoices))
        self.login(self.owner)
        # T-086: the former owner page is removed — the owner's home shows the same central list (largest debt first)
        owner_rows = next(p for p in self.client.get("/owner/").context["party_lists"] if p.key == "central").rows
        self.login(self.acct)
        acct_debts = self.client.get("/accountant/central-debts/").context["supplier_debts"]
        self.assertEqual(sorted((a.acc.pk, a.balance) for a in acct_debts.rows),
                         sorted((a.acc.pk, a.balance) for a in owner_rows))
        from apps.parties.services import central_supplier_debts
        from django.utils import timezone as _tz
        self.assertEqual(acct_debts.total, central_supplier_debts(_tz.localdate()).total)


class WriteOffDisplayTests(AccountantBase):
    def test_writeoff_direction_in_words_and_apart_from_totals(self):
        o = req(self.owner)
        acc = self.acc["shahin"]
        parties.write_off(o, acc=acc, reason="آزمون", confirm=True)          # 3,000,000 we owe -> written off
        bal_after = parties.account(acc).balance
        self.assertEqual(bal_after, 0)
        self.login(self.owner)
        r = self.client.get(f"/branch/shahin/suppliers/{acc.pk}/")
        page = r.content.decode()
        led = r.context["led"]
        self.assertEqual(led.payments, 0)                                     # not counted as a payment
        self.assertEqual(led.writeoffs, -3_000_000)
        # T-089 (owner): a write-off is its own card in the timeline, with its direction in words
        card = page.split('class="tl tl--off', 1)[1].split("</li>", 1)[0]
        self.assertIn("حذف اختلاف", card)
        self.assertIn("کم‌شدن بدهی ما", card)
        self.assertIn("جدا از جمع پرداخت‌ها و فاکتورها", page)
        self.assertEqual(parties.account(acc).balance, bal_after)             # display only
