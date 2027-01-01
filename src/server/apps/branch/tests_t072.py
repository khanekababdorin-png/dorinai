"""T-072 (owner), all three branches + owner / partner / central:
(1) login page: only the Nastaliq title + the form (errors still shown) + the small footer version;
(2) header: the user's name instead of the dashboard title, the version under it, branch name kept, no clock time,
    date without the year;
(3) «مصرف ذغال» typed in «کیلوگرم» or «حلب» (1 حلب = 3.5 kg), converted on the server, stored and shown in kg
    (rounded to 2 decimals); saved kg values unchanged; never part of any money figure;
(4) moving between the cash report and the card pages (and between branches) keeps the chosen day; no day chosen →
    today as before. Display only. Invented values only."""
from decimal import Decimal

from apps.accounts.models import Role, User
from apps.core import jalali
from apps.core.models import AuditLog
from apps.finance.tests_t037 import field_code, grid_post
from apps.parties.tests_t013_flow import BRANCHES, D, PW, Base
from . import cash, services
from .models import CashFieldDef, CharcoalUsage

R = CashFieldDef.Role
K = Decimal
DI = jalali.format_input(D)


def header(page):
    return page.split('<header class="topbar">', 1)[1].split("</header>", 1)[0]


class LoginAndHeaderTests(Base):
    def test_login_page_title_form_and_footer_version_only(self):
        from apps.core.version import app_version_label
        page = self.client.get("/accounts/login/").content.decode()
        self.assertIn('alt="خانه کباب دُرین"', page)
        self.assertNotIn("img/logo.jpg", page)
        self.assertNotIn('<span class="ver-badge">', page)
        self.assertNotIn("حساب کاربری فقط توسط مالک", page)
        self.assertIn(f'<footer class="app-footer"><small>{app_version_label()}</small></footer>', page)
        bad = self.client.post("/accounts/login/", {"username": "t_owner", "password": "wrong-password"})
        self.assertIn('role="alert"', bad.content.decode())                   # errors still shown

    def test_header_name_version_branch_no_clock_no_year(self):
        partner = User.objects.create_user("t_partner72", password=PW, role=Role.PARTNER)
        cases = [(self.owner, "/owner/", None), (self.cm, "/", None), (partner, "/branch/fatemi/cash/", "شعبه فاطمی")]
        cases += [(self.mgr[c], f"/branch/{c}/cash/", f"شعبه {self.locs[c].name}") for c in BRANCHES]
        for user, url, ctx in cases:
            self.login(user)
            h = header(self.client.get(url, follow=True).content.decode())
            who = h.split('<div class="topbar__who">', 1)[1].split("</div>", 1)[0]
            self.assertNotIn("داشبورد", who, user.username)
            self.assertNotIn("شریک", who)
            self.assertLess(who.index(f'<span class="topbar__name">{user.label}</span>'), who.index("ver-badge"))
            if ctx:
                self.assertIn(ctx, who, user.username)
            self.assertNotIn("data-clock-time", h)
            self.assertNotIn("۱۴۰", h.split("data-clock-date>", 1)[1].split("<", 1)[0])   # no year


class CharcoalUnitTests(Base):
    def post(self, code, user=None, **extra):
        loc = self.locs[code]
        self.login(user or self.mgr[code])
        data = grid_post(loc, D, **{f"c1_f_{field_code(loc, R.POS)}": "1,000,000"})
        data.update(extra)
        return self.client.post(f"/branch/{code}/cash/save/", data)

    def row(self, code):
        return CharcoalUsage.objects.get(location=self.locs[code], business_date=D)

    def test_halab_converted_to_kg_every_branch(self):
        for code in BRANCHES:
            self.assertEqual(self.post(code, cc_unit="halab", cc_1="2", cc_2="1", cc_3="").status_code, 302, code)
            self.assertEqual(self.row(code).values(), (K("7"), K("3.5"), K("10.5")))       # stored in kg
            page = self.client.get(f"/branch/{code}/cash/?date={DI}").content.decode()
            self.assertIn('name="cc_1" value="۷"', page)                                    # shown in kg
            self.assertIn('name="cc_3" value="۱۰٫۵"', page)
            self.assertIn('<option value="halab">حلب</option>', page)
            self.assertIn("هر حلب = ۳٫۵ کیلو", page)                  # T-089 (owner): only this sentence stays
            log = AuditLog.objects.filter(action="charcoal.save", location=self.locs[code]).first()
            self.assertIn("حلب", log.summary)

    def test_rounding_to_two_decimals_and_three_values(self):
        services_ = services
        self.assertEqual(services_.to_kg(K("1.25"), "halab"), K("4.38"))                     # owner: round, 2 dec
        self.assertEqual(services_.charcoal_from_post({"cc_unit": "halab", "cc_1": "1.25", "cc_2": "1.25",
                                                       "cc_3": "2.5"}), (K("4.38"), K("4.38"), K("8.76")))
        self.assertEqual(services_.charcoal_from_post({"cc_unit": "halab", "cc_1": "1.25", "cc_2": "",
                                                       "cc_3": "2.5"}), (K("4.38"), K("4.37"), K("8.75")))
        self.assertEqual(services_.charcoal_from_post({"cc_unit": "halab", "cc_1": "", "cc_2": "",
                                                       "cc_3": "2"}), (None, None, K("7")))
        with self.assertRaises(services.BusinessError):                                    # disagree in حلب
            services_.charcoal_from_post({"cc_unit": "halab", "cc_1": "1", "cc_2": "1", "cc_3": "3"})
        with self.assertRaises(services.BusinessError):                                    # above 9999.99 kg
            services_.charcoal_from_post({"cc_unit": "halab", "cc_1": "3000", "cc_2": "", "cc_3": ""})
        with self.assertRaises(services.BusinessError):                                    # total above the limit
            services_.charcoal_from_post({"cc_unit": "halab", "cc_1": "2857", "cc_2": "2857", "cc_3": ""})
        self.assertEqual(services_.charcoal_from_post({"cc_unit": "bogus", "cc_1": "2", "cc_2": "3", "cc_3": ""}),
                         (K("2"), K("3"), K("5")))                                         # unknown unit = kg

    def test_saved_kg_values_unchanged_and_no_money_effect(self):
        code = "shahin"
        self.post(code, cc_1="12.5", cc_2="20", cc_3="")
        before = self.row(code).values()
        money = cash.day_total(self.locs[code], D)
        # the page shows kg and posts it back in kg (default unit): nothing changes, no new log row
        logs = AuditLog.objects.filter(action="charcoal.save").count()
        self.post(code, cc_1="۱۲٫۵", cc_2="۲۰", cc_3="۳۲٫۵")
        self.assertEqual(self.row(code).values(), before)
        self.assertEqual(AuditLog.objects.filter(action="charcoal.save").count(), logs)
        self.post(code, cc_unit="halab", cc_1="10", cc_2="", cc_3="")          # halab changes only kilograms
        self.assertEqual(self.row(code).values(), (K("35"), None, None))
        self.assertEqual(cash.day_total(self.locs[code], D), money)

    def test_error_keeps_the_chosen_unit(self):
        r = self.post("shahin", cc_unit="halab", cc_1="1", cc_2="1", cc_3="5")
        page = r.content.decode()
        self.assertIn('<option value="halab" selected>حلب</option>', page)
        self.assertFalse(CharcoalUsage.objects.filter(location=self.locs["shahin"], business_date=D).exists())


class KeepDayTests(Base):
    def links(self, page):
        import re
        return re.findall(r'href="([^"]+)"', header_and_navs(page))

    def test_manager_cash_to_cards_and_back_keep_the_day_every_branch(self):
        for code in BRANCHES:
            self.login(self.mgr[code])
            page = self.client.get(f"/branch/{code}/cash/?date={DI}").content.decode()
            links = self.links(page)
            self.assertIn(f"/branch/{code}/cards/?date={DI}", links, code)
            self.assertIn(f"/branch/{code}/cash/?date={DI}", links)
            self.assertIn(f"/branch/{code}/more/", links)                      # other pages unchanged (T-086: «بیشتر»)
            r = self.client.get(f"/branch/{code}/cards/?date={DI}")             # «کارت‌ها» → first card, same day
            self.assertEqual(r.status_code, 302)
            from urllib.parse import unquote
            self.assertTrue(unquote(r["Location"]).endswith(f"?date={DI}"), r["Location"])
            card = self.client.get(r["Location"]).content.decode()
            self.assertIn(f"/branch/{code}/cash/?date={DI}", self.links(card))  # back to the cash report
            self.assertIn(f'?date={DI}"', card.split('class="subtabs"', 1)[1].split("</nav>", 1)[0])  # card → card

    def test_no_day_chosen_opens_today(self):
        self.login(self.mgr["shahin"])
        links = self.links(self.client.get("/branch/shahin/cash/").content.decode())
        self.assertIn("/branch/shahin/cards/", links)
        self.assertFalse(any("?date=" in l for l in links))

    def test_owner_and_partner_change_branch_keep_the_day(self):
        self.login(self.owner)
        page = self.client.get(f"/branch/fatemi/cash/?date={DI}").content.decode()
        links = self.links(page)
        for code in BRANCHES:                                              # «گزارش صندوق» → each branch
            self.assertIn(f"/branch/{code}/cash/?date={DI}", links, code)
        card = self.client.get(f"/branch/shahin/cards/?date={DI}", follow=True).content.decode()
        self.assertIn(f"/branch/shahin/cash/?date={DI}", self.links(card))
        dash = self.client.get(f"/owner/?date={DI}").content.decode()       # owner dashboard button
        from apps.home.services import report_day           # T-110 part H: the sales display links the nights it shows
        self.assertIn(f'/branch/shahin/cash/?date={jalali.format_input(report_day())}#cash"', dash)
        partner = User.objects.create_user("t_partner72k", password=PW, role=Role.PARTNER)
        self.login(partner)
        links = self.links(self.client.get(f"/branch/fatemi/cash/?date={DI}").content.decode())
        for code in BRANCHES:                                              # the partner's branch switcher
            self.assertIn(f"/branch/{code}/cash/?date={DI}", links, code)
        self.assertIn(f"/branch/fatemi/cards/?date={DI}", links)

    def test_invalid_date_adds_nothing(self):
        self.login(self.mgr["shahin"])
        links = self.links(self.client.get("/branch/shahin/cash/?date=abc").content.decode())
        self.assertFalse(any("?date=" in l for l in links))


def header_and_navs(page):
    """The header and every menu bar (main menu, owner tabs, branch tabs, partner switcher) — not the page body."""
    start = page.index('<header class="topbar">')
    end = page.index('<main class="page">')
    return page[start:end]
