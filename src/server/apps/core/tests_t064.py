"""T-064 (owner, UI only — no business or money logic changed), all three branches + central + owner:
(1) card page, saved rows: only the title on the right (no expense category), ONE ✎, the amount at the far left with a
    small 🗑 under it;
(2) return to the same place after save / edit / delete / leaving an edit page (app.js, every page via base.html);
(3) D-080: cash page and card page — the month-to-date strip sits BELOW the entry box; on the card page the card
    selector is on top and the chosen card's box right under it; the supplier-form hint sits below the form.
Invented test data only."""
from pathlib import Path
from urllib.parse import unquote

from django.conf import settings
from django.utils import timezone

from apps.branch.models import Expense
from apps.core import jalali
from apps.finance.tests_t060 import MtdBase
from apps.parties.tests_t013_flow import BRANCHES

STATIC = Path(settings.BASE_DIR) / "static"
CAT, DESC = "دسته آزمون", "شرح آزمون"


class CardRowTests(MtdBase):
    def add_expense(self, code, src, day, amount=1250000):
        r = self.client.post(f"/branch/{code}/cards/{src.pk}/save/",
                             {"action": "expense", "date": jalali.format_input(day), "category": CAT,
                              "description": DESC, "amount": str(amount)})
        self.assertEqual(r.status_code, 302)
        return Expense.objects.filter(payment_source=src, description=DESC).latest("id")

    def rows(self, code, src, day):
        page = self.client.get(f"/branch/{code}/cards/{src.pk}/?date={jalali.format_input(day)}").content.decode()
        return page.split('<ul class="entry-list">', 1)[1].split("</ul>", 1)[0]

    def test_title_only_one_pencil_amount_left_with_small_bin(self):
        today = timezone.localdate()
        for code in BRANCHES:
            src = self.card(code)
            for n, user in enumerate((self.mgr[code], self.owner)):
                self.login(user)
                e = self.add_expense(code, src, today, 1250000 + n * 10000)     # different: no duplicate warning
                rows = self.rows(code, src, today)
                row = next(x for x in rows.split('<li class="entry-row">') if f"/expenses/{e.pk}/edit/" in x)
                row = row.split("</li>", 1)[0]
                title = row.split('class="entry-row__title">', 1)[1].split("</bdi>", 1)[0]
                self.assertIn(DESC, title, user.username)
                self.assertNotIn(CAT, row, user.username)                  # category not shown
                self.assertEqual(row.count("✎"), 1, user.username)        # one pencil only
                self.assertNotIn('class="pencil"', row, user.username)
                amt = row.split('class="entry-row__amt', 1)[1]
                # T-090 (D-106): the bin under the amount = the owner's «حذف مالک»; a manager has none
                self.assertEqual("🗑" in amt, user == self.owner, user.username)
                self.assertEqual('class="del-btn"' in amt, user == self.owner, user.username)
                # RTL order: title (right), ✎, amount (far left)
                self.assertLess(row.index("entry-row__title"), row.index("entry-row__act"))
                self.assertLess(row.index("entry-row__act"), row.index("entry-row__amt"))

    def test_outside_window_keeps_general_editor_pencil(self):
        """A manager's day outside the edit window: no edit page ✎, the general editor ✎ (if allowed) stays the ONE."""
        code = "shahin"
        src = self.card(code)
        old = jalali.parse("1405/01/05")
        self.login(self.owner)
        self.add_expense(code, src, old)
        self.login(self.mgr[code])
        rows = self.rows(code, src, old)
        self.assertLessEqual(rows.count("✎"), 1)
        self.assertNotIn("/edit/?next=", rows)


class LayoutTests(MtdBase):
    def test_strip_below_entry_box_cash_and_card(self):
        # T-089 (owner): the month strip is no longer on the cash or card page (owner / partner home only)
        for code in BRANCHES:
            src = self.card(code)
            self.login(self.mgr[code])
            cash = self.client.get(f"/branch/{code}/cash/").content.decode()
            self.assertNotIn('<section class="mtd"', cash)
            card = self.client.get(f"/branch/{code}/cards/{src.pk}/").content.decode()
            self.assertLess(card.index('class="subtabs"'), card.index('id="card"'))       # selector on top
            self.assertNotIn('<section class="mtd"', card)

    def test_supplier_hint_below_its_form(self):
        for code in BRANCHES:
            src = self.card(code)
            self.login(self.mgr[code])
            card = self.client.get(f"/branch/{code}/cards/{src.pk}/").content.decode()
            if "+ پرداخت به تأمین‌کننده" not in card:
                continue
            part = card.split("+ پرداخت به تأمین‌کننده", 1)[1].split("</details>", 1)[0]
            self.assertLess(part.index("</form>"), part.index('class="hint"'))


class ReturnToSamePlaceTests(MtdBase):
    def test_script_and_style(self):
        js = (STATIC / "js" / "app.js").read_text(encoding="utf-8")
        css = (STATIC / "css" / "app.css").read_text(encoding="utf-8")
        for s in ("dorin.return", "function rememberSubmit", "rememberSubmit(f);", "function restoreReturn",
                  "restoreReturn();", "function isEditLink", "details.entry-form, details.inline-form",
                  "messages--float"):
            self.assertIn(s, js)
        for s in (".messages--float", ".entry-row__del"):
            self.assertIn(s, css)

    def test_every_role_page_loads_the_script(self):
        cases = [self.owner, self.cm] + [self.mgr[c] for c in BRANCHES]
        for user in cases:
            self.login(user)
            page = self.client.get("/", follow=True).content.decode()
            self.assertIn("js/app.js", page, user.username)

    def test_edit_and_delete_return_to_the_same_card_and_date(self):
        """The server half of «same page, same date»: ✎ / 🗑 carry ?next=<card page + date>; saving goes back there."""
        today = timezone.localdate()
        code = "fatemi"
        src = self.card(code)
        self.login(self.mgr[code])
        self.client.post(f"/branch/{code}/cards/{src.pk}/save/",
                         {"action": "expense", "date": jalali.format_input(today), "category": "",
                          "description": DESC, "amount": "500000"})
        e = Expense.objects.filter(payment_source=src, description=DESC).latest("id")
        back = f"/branch/{code}/cards/{src.pk}/?date={jalali.format_input(today)}"
        # T-090 (D-106): the delete is the owner's «حذف مالک»; managers are refused
        self.assertEqual(self.client.post(f"/branch/{code}/expenses/{e.pk}/delete/?next={back}",
                                          {"confirm": "1"}).status_code, 403)
        self.login(self.owner)
        from urllib.parse import quote
        r = self.client.post(f"/owner/delete/expense/{e.pk}/?next={quote(back)}", {"confirm": "1"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(unquote(r["Location"]), back)
