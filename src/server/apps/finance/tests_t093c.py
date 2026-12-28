"""T-093c part A (owner, D-111), all three branches, every role. Invented data only.
(1) a shortage, however small, is shown as it is, in red; no guess box, no text that calls a shortage allowed / normal;
    calculations and alert limits unchanged. (2) «پوزهای X» = owner only, also by direct address; managers keep the cash
report and payments. (3) suppliers page: title once, the state on its own line in every tile. (4) password page text."""
import re
from pathlib import Path

from django.conf import settings

from apps.accounts.models import Role, User
from apps.branch.models import CashFieldDef, PersonAccount
from apps.branch.tests import PW
from apps.core import jalali
from apps.parties import services as parties
from apps.parties.tests_t013_flow import BRANCHES, D, req

from . import services
from .tests_t037 import field_code, grid_post
from .tests_t060 import M1, M3, OPENING, MtdBase

R = CashFieldDef.Role
FORBIDDEN = ("حدس هوشمند", "کسری احتمالی", "سقف کسری", "کسری مجاز", "ریال مجاز", "حد مجاز", "/ مجاز", "سقف کارمزد", "حتی مالک")
QM3 = jalali.format_input(M3)


class ShortageAlwaysRedTests(MtdBase):
    def save_cash(self, code, pos, slips):
        loc = self.locs[code]
        self.login(self.mgr[code])
        r = self.client.post(f"/branch/{code}/cash/save/", grid_post(loc, M3, **{
            f"c3_f_{field_code(loc, R.POS)}": pos, f"c3_f_{field_code(loc, R.TOTAL_SLIPS)}": slips}))
        self.assertEqual(r.status_code, 302)

    def test_one_rial_short_is_red_on_every_page_and_role(self):
        for code in BRANCHES:
            src = self.card(code)
            self.save_cash(code, "1,000,000", "1,000,001")                       # one rial short
            self.real(code, src, M3, OPENING + 1_000_000 - 1 if src == self.bank_source(self.locs[code])[0]
                      else OPENING - 1)
            c = services.card_month_to_date(src, M3)
            self.assertEqual((c.total, c.over), (-1, False), code)               # the calculation / limit is unchanged
            for user in (self.mgr[code], self.partner, self.owner):
                self.login(user)
                page = self.client.get(f"/branch/{code}/cash/?date={QM3}").content.decode()
                self.assertIn('data-sign="minus"', page)
                self.assertRegex(page, r'pill--bad">\s*کسری')
                self.assertNotIn("حدس", page)
                page = self.client.get(f"/branch/{code}/cards/{src.pk}/?date={QM3}").content.decode()
                self.assertIn("is-bad", page)
                self.assertNotIn("حدس", page)
        self.login(self.partner)
        dash = self.client.get(f"/branch/shahin/?date={QM3}").content.decode()   # partner: every shortage, no limit
        self.assertIn("گزارش کسری", dash)
        self.assertEqual(dash.count('<strong class="is-bad">'), 3)              # cash; the card: this day and since the 1st
        for user, url in ((self.owner, "/owner/"),):
            self.login(user)
            from apps.home.tests import on_day          # T-102: the dashboard ignores «date»; the clock stands on M3
            with on_day(M3):
                page = self.client.get(url).content.decode()
            strip = page.split('<section class="mtd mtd--owner"', 1)[1].split("</section>", 1)[0]
            self.assertEqual(strip.count("mtd__cell--bad"), 2 * len(BRANCHES))   # cash + card of each branch
            self.assertNotIn('id="h-alarm"', page)                               # the alert limit itself is unchanged
            self.assertNotIn("حدس", page)

    def partner_box(self, code, day):
        self.login(self.partner)
        page = self.client.get(f"/branch/{code}/?date={jalali.format_input(day)}").content.decode()
        return page.split('aria-label="گزارش کسری"', 1)[1].split("</section>", 1)[0]

    def test_partner_box_day_shortage_inside_a_month_surplus_and_missing_data(self):
        for code in BRANCHES:
            src = self.card(code)
            box = self.partner_box(code, M3)                                     # nothing entered: not «no shortage»
            self.assertIn("داده ثبت نشده", box)
            self.assertNotIn("کسری ندارد", box)
            services.save_real_balance(req(self.owner), source=src, day=M1, amount=OPENING + 900_000, note="")
            services.save_real_balance(req(self.owner), source=src, day=M3, amount=OPENING + 500_000, note="")
            self.assertEqual(services.card_month_to_date(src, M3).total, 500_000)     # the month: a surplus
            box = self.partner_box(code, M3)
            self.assertIn("در این روز", box)
            self.assertIn("۴۰۰٬۰۰۰", box)                                         # the day's own shortage is still shown
            self.assertNotIn("از اول ماه", box)

    def test_old_open_shortage_is_red_on_the_sources_pages(self):
        for code in BRANCHES:
            src = self.card(code)
            services.save_real_balance(req(self.owner), source=src, day=M1, amount=OPENING - 7, note="")
            services.save_real_balance(req(self.owner), source=src, day=M3, amount=OPENING - 7, note="")
            st = services.source_status(src, M3)
            self.assertEqual((st.new_diff, st.diff), (0, -7), code)
            self.login(self.owner)
            page = self.client.get(f"/branch/{code}/sources/?date={QM3}").content.decode()
            self.assertIn('<span class="is-bad">اختلاف', page)
            if st.is_pos:
                self.assertIn('<div class="small is-bad">اختلاف تجمعی', page)

    def test_no_text_calls_a_shortage_allowed_or_normal(self):
        """Every template and every app module (tests and migrations aside)."""
        base = Path(settings.BASE_DIR)
        files = list((base / "templates").rglob("*.html")) + [
            p for p in (base / "apps").rglob("*.py") if not p.name.startswith("tests") and "migrations" not in p.parts]
        self.assertGreater(len(files), 100)
        for p in files:
            text = p.read_text(encoding="utf-8")
            for bad in FORBIDDEN:
                self.assertNotIn(bad, text, f"{bad} in {p.name}")


class PosXOwnerOnlyTests(MtdBase):
    def test_managers_partner_central_accountant_refused_by_address(self):
        acct = User.objects.create_user("t_acct93c", password=PW, role=Role.ACCOUNTANT)
        for code in BRANCHES:
            loc = self.locs[code]
            pa = PersonAccount.objects.filter(location=loc).first() or self.ghasemi_pos(loc)
            before = (pa.is_active, pa.pos_name, PersonAccount.objects.count())
            for user in (self.mgr[code], self.partner, self.cm, acct):
                self.login(user)
                for path in ("", "new/", f"{pa.pk}/edit/"):
                    self.assertIn(self.client.get(f"/branch/{code}/pos-x/{path}").status_code, (403, 404), (user, path))
                for path in ("new/", f"{pa.pk}/edit/", f"{pa.pk}/toggle/"):
                    r = self.client.post(f"/branch/{code}/pos-x/{path}", {"account": str(self.gc.pk), "pos_name": "x"})
                    self.assertIn(r.status_code, (403, 404), (user, path))
                for path in ("suppliers/new/",):
                    self.assertIn(self.client.get(f"/branch/{code}/{path}").status_code, (403, 404), (user, path))
                self.assertIn(self.client.get(f"/owner/record/pos_x/{pa.pk}/").status_code, (403, 404), user)
            pa.refresh_from_db()
            self.assertEqual((pa.is_active, pa.pos_name, PersonAccount.objects.count()), before, code)
            self.login(self.owner)
            self.assertEqual(self.client.get(f"/branch/{code}/pos-x/").status_code, 200)

    def test_no_button_for_managers_and_cash_report_still_records_pos_x(self):
        for code in BRANCHES:
            loc = self.locs[code]
            pa = self.ghasemi_pos(loc)
            self.login(self.mgr[code])
            for url in (f"/branch/{code}/suppliers/", f"/branch/{code}/closings/", f"/branch/{code}/more/"):
                self.assertNotIn("/pos-x/", self.client.get(url).content.decode(), url)
            before = parties.account(self.gc).balance
            self.save_closing(loc, pa)                                           # the manager's cash report, «پوز X» row
            self.assertLess(parties.account(self.gc).balance, before)            # the payment is recorded as before
            self.login(self.owner)
            self.assertIn("/pos-x/", self.client.get(f"/branch/{code}/suppliers/").content.decode())


class SuppliersTilesTests(MtdBase):
    def test_title_once_and_same_lines_in_every_tile(self):
        o = req(self.owner)
        for code in BRANCHES:
            loc = self.locs[code]
            for name, amount, direction in (("الف", 0, "settled"), ("ب " * 30, 999_999_999_999, "we_owe"), ("پ", 5, "party_owes")):
                acc = parties.open_branch_account(o, location=loc, name=f"{name.strip()} {code}")
                parties.set_opening(o, acc=acc, direction=direction, amount=amount, start_date=D, note="آزمون")
            parties.open_branch_account(o, location=loc, name=f"بدون افتتاحیه {code}")
            self.login(self.mgr[code])
            page = self.client.get(f"/branch/{code}/suppliers/").content.decode()
            self.assertEqual(len(re.findall(r"<h[12][ >]", page.split("<main", 1)[-1])), 1)
            tiles = page.count("party-list__name")
            self.assertGreaterEqual(tiles, 4)
            self.assertEqual((page.count('class="party-tile__amt'), page.count("party-tile__state")), (tiles, tiles))
            self.assertIn("۹۹۹٬۹۹۹٬۹۹۹٬۹۹۹", page)
            for state in ("تسویه</span>", "بدهکار</span>", "طلبکار</span>", "افتتاحیه ثبت نشده</span>"):
                self.assertIn(state, page)


class PasswordTextTests(MtdBase):
    def test_text_every_role(self):
        for user in (self.owner, self.partner, self.cm, self.mgr["shahin"]):
            self.login(user)
            page = self.client.get("/accounts/password/").content.decode()
            self.assertIn("این صفحه فقط رمز خود شما را تغییر می‌دهد. رمز به‌صورت رمزنگاری‌شده ذخیره می‌شود و دیده نمی‌شود.", page)
            self.assertNotIn("حتی مالک", page)
