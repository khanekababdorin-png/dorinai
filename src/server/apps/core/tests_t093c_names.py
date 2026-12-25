"""T-093c part B (owner, D-111): «نام نمایشی». The owner renames every person and the five exit letters; then EVERY page
every role can open (found from the URL list itself, all three branches) is read and must not show an old name — past
days, menus, messages, exits and the audit list included. Nothing but the shown text changes. Invented data only."""
import datetime
import re

from django.urls import URLPattern, URLResolver, get_resolver

from apps.accounts.models import Role, User
from apps.branch.models import Expense
from apps.branch.services import BusinessError
from apps.core import jalali, names
from apps.core.models import AuditLog
from apps.finance import services as finance
from apps.finance.models import ExitName, SourceExit
from apps.home.tests import HomeBase
from apps.parties.tests_t013_flow import BRANCHES, D, req

NEW = {"t_owner": "زرین", "t_cm": "کیانا", "t_partner84": "پرتو", "t_acc84": "رادین", "t_shahin": "سروناز",
       "t_shahrara": "شایان", "t_fatemi": "فرزام"}
LETTERS = {"A": "نیما", "F": "فرهاد", "M": "مهیار", "O": "امید", "H": "هومن"}
OLD = re.compile(r"(?<![\w‌])(مالک|مدیر مرکزی|حسابدار|خروج [AFMOH]|" + "|".join(NEW) + r")(?![\w‌])")
USER_PAGES = ("accounts:user",)                 # the role itself and the usernames belong there
SKIP = ("accounts:logout", "core:sw", "core:manifest")


def url_patterns(resolver=None, prefix="", ns=""):
    for p in (resolver or get_resolver()).url_patterns:
        if isinstance(p, URLResolver):
            yield from url_patterns(p, prefix + str(p.pattern), p.namespace or ns)
        elif isinstance(p, URLPattern):
            yield f"{ns}:{p.name}", prefix + str(p.pattern)


def visible_text(html):
    html = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S)
    attrs = " ".join(re.findall(r'(?:title|aria-label|placeholder|data-confirm)="([^"]*)"', html))
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)) + " | " + attrs


class DisplayNameTests(HomeBase):
    def setUp(self):
        super().setUp()
        for code in BRANCHES:                                                     # records of a past day, old names
            self.save_cash(code, "1,000,000", "1,100,000")
            for title in self.locs[code].exit_titles.replace("C", ""):
                self.add_exit(code, title, 1_000_000)
            Expense.objects.create(location=self.locs[code], expense_date=D, expense_time=datetime.time(20), amount=5_000, description="آزمون",
                                   created_by=self.mgr[code], payment_source=self.exit_source(code))

    def rename_all(self):
        self.login(self.owner)
        for username, name in NEW.items():
            u = User.objects.get(username=username)
            page = self.client.get(f"/accounts/users/{u.pk}/edit/")
            data = {k: v for k, v in page.context["form"].initial.items() if v not in (None, [])}
            if "location" in data:
                data["location"] = data["location"].pk
            r = self.client.post(f"/accounts/users/{u.pk}/edit/", {**data, "display_name": name})
            self.assertEqual(r.status_code, 302, username)
        r = self.client.post("/accounts/users/exit-names/", {f"exit_{c}": n for c, n in LETTERS.items()})
        self.assertEqual(r.status_code, 302)

    def test_no_page_shows_an_old_name(self):
        self.rename_all()
        opened, seen_new, found = 0, set(), []
        for user in (self.owner, self.partner, self.cm, self.accountant, *self.mgr.values()):
            self.login(user)
            codes = [user.location.code] if user.location_id else [*BRANCHES, "kitchen"]
            for name, pattern in sorted(set(url_patterns())):
                if name in SKIP or name.startswith(USER_PAGES):
                    continue
                if "<slug:location_code>" in pattern or "<str:location_code>" in pattern:
                    bases = [re.sub(r"<\w+:location_code>", c, pattern) for c in codes]
                else:
                    bases = [pattern]
                for base in bases:
                    if re.search(r"<(?!int:)", base):
                        continue
                    tries = [re.sub(r"<int:\w+>", str(i), base) for i in range(1, 9)] if "<int:" in base else [base]
                    for url in tries:
                        q = "?date=" + jalali.format_input(D) if re.search(r"(cash|cards|home|owner)/(\d+/)?$", url) else ""
                        r = self.client.get("/" + url.lstrip("/") + q)
                        if r.status_code != 200 or "text/html" not in r.get("Content-Type", ""):
                            continue
                        text = visible_text(r.content.decode())
                        text = re.sub(r"کاربر t_\w+", "کاربر", text)            # audit: a change of a USERNAME's account
                        found += [f"{user.username} {url}: …{text[max(0, b.start() - 50):b.end() + 50]}…"
                                  for b in OLD.finditer(text)]
                        opened += 1
                        seen_new |= {n for n in (*NEW.values(), *LETTERS.values()) if n in text}
                        break
        self.assertEqual(found, [], "\n".join(found[:40]))
        self.assertGreater(opened, 200)
        self.assertEqual(seen_new, set(NEW.values()) | set(LETTERS.values()))      # and every new name is really shown

    def test_exit_window_order_figures_and_past_days(self):
        before = finance.home_exits(self.owner, D, self.locs.values())
        self.rename_all()
        after = finance.home_exits(self.owner, D, self.locs.values())
        self.assertEqual([p[0] for p in after.people], ["A", "F", "M", "O", "H"])
        self.assertEqual([(p[0], p[2]) for p in after.people], [(p[0], p[2]) for p in before.people])
        self.assertEqual([p[1] for p in after.people], [f"خروج {LETTERS[c]}" for c in "AFMOH"])
        self.assertEqual(set(SourceExit.objects.values_list("title", flat=True)), set("AFMOH"))      # stored letters
        self.assertEqual(finance.home_exits(self.partner, D, self.locs.values()).others_label, "مجموع نیما و فرهاد و مهیار")

    def test_empty_is_the_old_label_and_access_never_changes(self):
        page = self.page(self.owner)
        self.assertIn('person-rows__name">A</span>', page)
        self.assertIn("داشبورد حسابدار", self.page(self.accountant, "/accountant/", day=None))
        User.objects.filter(pk=self.partner.pk).update(exit_access="full")       # what the form stores for a partner
        fields = ("username", "password", "role", "exit_access", "exit_letter", "location_id", "is_active")
        before = list(User.objects.order_by("pk").values_list(*fields))
        self.rename_all()
        self.assertEqual(list(User.objects.order_by("pk").values_list(*fields)), before)
        self.login(self.owner)
        self.client.post(f"/accounts/users/{self.owner.pk}/edit/", {"display_name": "", "role": "partner", "is_active": ""})
        self.owner.refresh_from_db()
        self.assertEqual((self.owner.role, self.owner.is_active, self.owner.display_name), (Role.OWNER, True, ""))
        self.client.post("/accounts/users/exit-names/", {f"exit_{c}": "" for c in LETTERS})
        self.assertIn('person-rows__name">A</span>', self.page(self.owner))
        self.assertTrue(AuditLog.objects.filter(action="exit.names").exists())

    def test_only_the_owner_and_no_confusing_letter_names(self):
        for user in (self.partner, self.cm, self.accountant, *self.mgr.values()):
            self.login(user)
            for url in ("/accounts/users/exit-names/", f"/accounts/users/{self.owner.pk}/edit/"):
                self.assertIn(self.client.get(url).status_code, (403, 404), (user, url))
                self.assertIn(self.client.post(url, {"exit_A": "x", "display_name": "x"}).status_code, (403, 404), (user, url))
            with self.assertRaises(BusinessError):
                finance.set_exit_names(req(user), {"A": "x"})
        self.assertFalse(ExitName.objects.exists())
        for bad in ({"A": "علی", "F": "علی"}, {"A": "F"}, {"A": "ن" * 31}, {"A": "مرکزی"}, {"A": "خروج مرکزی"}):
            with self.assertRaises(BusinessError):
                finance.set_exit_names(req(self.owner), bad)
        finance.set_exit_names(req(self.owner), {"A": " خروج  علی "})              # «خروج» is not doubled
        self.assertEqual(names.exit_label("A"), "خروج علی")

    def test_typed_data_is_never_changed(self):
        """A counterparty «مالک ساختمان» stays; other words («مالکیت») too."""
        User.objects.filter(pk=self.owner.pk).update(display_name="زرین")
        self.assertEqual(names.named_now("فقط مالک؛ مالکیت، مالک‌ها، (مالک)"), "فقط زرین؛ مالکیت، مالک‌ها، (زرین)")
        self.assertEqual(names.audit_text("حذف مالک: پرداخت به مالک ساختمان"), "حذف زرین: پرداخت به مالک ساختمان")
        self.assertEqual(names.template_source('<b title="مالک">{{ x }} {# مالک #}{% if a == "مالک" %}مالک'),
                         '<b title="{% person_word "owner" %}">{{ x }} {# مالک #}{% if a == "مالک" %}{% person_word "owner" %}')
