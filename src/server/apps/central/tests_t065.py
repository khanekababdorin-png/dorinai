"""T-065 (owner, D-081, UI only — no business or money logic changed), all three branches + owner:
(1) «سوابق حساب» closed: ONE button at the very bottom of «حساب با مرکزی» opens the history;
(2) ONE «منتظر تأیید» button with the count of invoices waiting for MY confirmation; it opens them with تأیید /
    درخواست اصلاح (the other not-yet-confirmed ones read only);
(3) confirmed invoices as slim rows: items right, amount left, the date as a tab on top.
Invented test data only."""
from pathlib import Path

from django.conf import settings

from apps.core import jalali
from .models import CentralInvoice
from .tests_t012 import Base

S = CentralInvoice.Status
STATIC = Path(settings.BASE_DIR) / "static"


class CentralPageTests(Base):
    def page(self, loc):
        return self.client.get(f"/branch/{loc.code}/central/").content.decode()

    def test_one_pending_button_with_count_then_confirmed_row(self):
        for loc in self.branches:
            self.central_create(loc, "1,000,000", ref="F-1")
            self.central_create(loc, "2,000,000", ref="F-2")
            self.login(self.mgr[loc.code])
            page = self.page(loc)
            box = page.split('<details class="pending-box" id="awaiting"', 1)[1].split("</details>", 1)[0]
            btn = box.split("<summary", 1)[1].split("</summary>", 1)[0]
            self.assertIn("منتظر تأیید", btn)
            self.assertIn(f">{jalali.to_fa_digits('2')}</span>", btn)            # count badge
            self.assertEqual(box.count("/confirm/"), 2, loc.code)
            self.assertEqual(box.count("/reject/"), 2, loc.code)
            self.assertNotIn("فاکتورهای ورودی از مرکزی</h2>", page)                # old sections merged
            self.assertNotIn('<section class="card" id="awaiting">', page)
            inv = CentralInvoice.objects.filter(location=loc).order_by("id").first()
            self.client.post(f"/branch/{loc.code}/central/invoices/{inv.pk}/confirm/")
            page = self.page(loc)
            btn = page.split('id="awaiting"', 1)[1].split("</summary>", 1)[0]
            self.assertIn(f">{jalali.to_fa_digits('1')}</span>", btn)
            rows = page.split('<ul class="inv-list">', 1)[1].split("</ul>", 1)[0]
            row = rows.split('<a class="inv-row"', 1)[1].split("</a>", 1)[0]
            self.assertIn(f"/invoices/{inv.pk}/", row)
            # date tab first (on top), items, then ONLY the amount on the left
            self.assertLess(row.index("inv-row__date"), row.index("inv-row__items"))
            self.assertLess(row.index("inv-row__items"), row.index("inv-row__amt"))
            amt = row.split('class="inv-row__amt">', 1)[1].split("</span>", 1)[0]
            self.assertNotIn("ریال", amt)
            self.assertEqual(rows.count('class="inv-row"'), 1)                       # pending ones not listed

    def test_zero_badge_and_branch_made_pending_read_only(self):
        loc = self.branches[0]
        self.login(self.mgr[loc.code])
        r = self.client.post(f"/branch/{loc.code}/central/invoices/new/", {
            "invoice_date": self.d, "amount": "500,000", "category": CentralInvoice.Category.COLD, "description": "اقلام آزمون"})
        self.assertEqual(r.status_code, 302)
        inv = CentralInvoice.objects.get(location=loc)
        self.assertEqual((inv.status, inv.created_side), (S.PENDING, "branch"))     # waits for the central manager
        page = self.page(loc)
        btn = page.split('id="awaiting"', 1)[1].split("</summary>", 1)[0]
        self.assertIn("count-badge--zero", btn)
        box = page.split('id="awaiting"', 1)[1].split("</details>", 1)[0]
        other = box.split("تأییدنشده‌های دیگر", 1)[1]                           # read-only list is shown
        self.assertIn(f"/invoices/{inv.pk}/", other)
        self.assertNotIn("/confirm/", box)                                          # the creating side: no buttons
        self.assertNotIn("/reject/", box)
        self.login(self.owner)                                     # owner may confirm (can_review): buttons shown
        box = self.page(loc).split('id="awaiting"', 1)[1].split("</details>", 1)[0]
        self.assertIn(f"/invoices/{inv.pk}/confirm/", box)

    def test_history_is_one_button_at_the_very_bottom(self):
        for user in [self.owner] + [self.mgr[b.code] for b in self.branches]:
            self.login(user)
            loc = self.branches[0] if user == self.owner else user.location
            page = self.page(loc)
            self.assertEqual(page.count('id="history"'), 1)
            hist = page.split('id="history"', 1)[1]
            self.assertIn("<details", page.split('id="history"', 1)[0][-120:])       # closed panel (a button)
            self.assertIn("سوابق حساب", hist.split("</summary>", 1)[0])
            for later in ('id="payments"', 'id="returns"', 'id="invoices"', 'id="balance"'):
                self.assertLess(page.index(later), page.index('id="history"'), later)
            # (Superseded 1405/10/02 (2026-12-23), T-076 / D-096: «سوابق حساب» is the last part of «پرداخت‌ها به
            # مرکزی»; after it only the 4th title «قرض کالا» follows.)
            after = hist.split("</details>", 1)[1].split("</main>", 1)[0]
            self.assertTrue(after.lstrip().startswith("</details>"), after[:80])           # closes «پرداخت‌ها»
            self.assertIn('id="f-loans"', after)

    def test_owner_dashboard_link_opens_the_pending_box(self):
        js = (STATIC / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn('target.tagName === "DETAILS"', js)
        self.assertIn("details[data-keep-open]", js)
        css = (STATIC / "css" / "app.css").read_text(encoding="utf-8")
        for s in (".count-badge", ".inv-row__date", ".pending-box", ".history-box"):
            self.assertIn(s, css)
