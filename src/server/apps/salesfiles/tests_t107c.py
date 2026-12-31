"""T-107c part 1 (owner, D-128): a sales file sent from a phone — the content decides, honest messages, the owner's log of
refused uploads. INVENTED files and figures only."""
import io
import zipfile
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase, override_settings

from apps.core import jalali
from apps.salesfiles import intake, services
from apps.salesfiles.models import SalesDraft, SalesFile, SalesUploadRefusal
from apps.salesfiles.tests import BASIC, BASIC_TOTAL, BOX, BRANCHES, Base, _tehran, book, inv, invoice_book, items_book, up

J = jalali.parse
XLS = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600
PDF = b"%PDF-1.7\n" + b"x" * 300
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 300
JPG = b"\xff\xd8\xff\xe0" + b"0" * 300
NAMES = ("a.xlsx.zip", "a.zip", "a", "a.xlsx.bin", "a.xlsx (1)", "a.xlsx ", "a.xlsx\u200f", "a.xls", "a.XLSX")


def zipped(**files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name.replace("__", "."), data)
    return buf.getvalue()


class RawFile(io.BytesIO):
    """An uploaded file with exactly this name (SimpleUploadedFile tidies some names itself)."""

    def __init__(self, data, name):
        super().__init__(data)
        self.name, self.size = name, len(data)


class ContentTests(SimpleTestCase):
    def refused(self, data, name="a.xlsx"):
        with self.assertRaises(intake.Refused) as cm:
            intake.unwrap(RawFile(data, name))
        return cm.exception.code

    def test_a_healthy_workbook_under_every_name(self):
        good = invoice_book(*BASIC)
        for name in NAMES:
            data, clean = intake.unwrap(RawFile(good, name))
            self.assertEqual((data, clean), (good, "a.xlsx"), repr(name))

    def test_names_keep_their_words_and_dates(self):
        for raw, want in (("sales (2).xlsx", "sales (2).xlsx"), ("1405.10.02", "1405.10.02.xlsx"),
                          ("InvoiceSalesItem - 1405_10_05 19_08.xlsx.zip", "InvoiceSalesItem - 1405_10_05 19_08.xlsx"),
                          ("فروش\u200cشب.xlsx", "فروش\u200cشب.xlsx"), ("", "sales.xlsx"), (".xlsx", "sales.xlsx"),
                          ("C:\\x\\a.xlsx", "a.xlsx"), ("x" * 400 + ".xlsx", "x" * 250 + ".xlsx")):
            self.assertEqual(intake.clean_name(raw), want, raw)

    def test_each_wrong_file_has_its_own_code_and_sentence(self):
        good = invoice_book(*BASIC)
        two = zipped(a__xlsx=good, b__xlsx=items_book(("7", "x", 1, 1)))
        cases = {"empty": b"", "incomplete": good[:len(good) // 2], "xls": XLS, "pdf": PDF, "picture": PNG,
                 "zip_other": zipped(a__txt=b"hello"), "zip_many": two, "not_excel": b"hello, world",
                 "macro": invoice_book(*BASIC, extra={"xl/vbaProject.bin": b"x"})}
        for code, data in cases.items():
            self.assertEqual(self.refused(data), code)
        self.assertEqual(self.refused(JPG), "picture")
        self.assertEqual(self.refused(b"\x00" * 500), "incomplete")
        self.assertEqual(len({intake.MESSAGES[c] for c in cases if c not in ("empty",)}), len(cases) - 1)

    def test_a_zip_with_exactly_one_workbook(self):
        good = invoice_book(*BASIC)
        for z in (zipped(sales__xlsx=good), zipped(sales=good, note__txt=b"x"),
                  zipped(sales__xlsx=good, half__xlsx=good[:len(good) // 2])):
            data, name = intake.unwrap(RawFile(z, "whatever.zip"))
            self.assertEqual((data, name), (good, "sales.xlsx"))
        # the date stays useful whichever of the two names has it
        self.assertEqual(intake.unwrap(RawFile(zipped(s__xlsx=good), "fatemi-1405-10-02.zip"))[1], "fatemi-1405-10-02.xlsx")

    @override_settings(UPLOAD_MAX_MB=1)
    def test_size_limits_and_a_zip_bomb(self):
        self.assertEqual(self.refused(b"PK\x03\x04" + b"0" * 1_100_000), "too_large")
        bomb = b"PK\x03\x04" + b"\x00" * 3_000_000                       # tiny packed, over the limit unpacked
        z = zipped(bomb__xlsx=bomb)
        self.assertLess(len(z), 100_000)
        self.assertEqual(self.refused(z, "a.zip"), "too_large")
        self.assertEqual(self.refused(zipped(**{f"f{i}__txt": b"x" for i in range(60)})), "zip_other")
        with mock.patch("apps.salesfiles.xlsx.MAX_XML", 5000):          # the reader's own limit stays
            big = invoice_book(*[inv(1, i, "x" * 50, 1000, 1) for i in range(500)])
            self.assertEqual(self.refused(zipped(a__xlsx=big)), "zip_other")


class PhoneBase(Base):
    def day_url(self, code):
        return f"/branch/{code}/sales-files/day/"

    def send(self, code, data, name="sales.xlsx", day="1405/10/04", when=("1405/10/04", 23, 0), box=True, **extra):
        body = {"date": day, **extra}
        if data is not None:
            body["file"] = up(data, name)
        with mock.patch("django.utils.timezone.now", return_value=_tehran(*when)), \
                self.captureOnCommitCallbacks(execute=True):
            self.client.force_login(self.current)
            return self.client.post(self.day_url(code), body, **(BOX if box else {}))


class BoxTests(PhoneBase):
    def test_every_name_in_every_branch_is_stored_as_xlsx(self):
        for code in BRANCHES:
            self.current = self.mgr[code]
            for i, name in enumerate(n for n in NAMES if n.strip() == n):
                r = self.send(code, items_book(("7", "کالا", 1000 + i, 1)), name=name)
                self.assertContains(r, "msg--success")
                self.assertEqual(r["X-Dorin-Box"], "1")
        self.assertFalse(SalesUploadRefusal.objects.exists() or SalesDraft.objects.exists())
        self.assertEqual({Path(p).suffix for p in self.stored()}, {".xlsx"})
        self.assertEqual(set(SalesFile.objects.values_list("original_name", flat=True)), {"a.xlsx"})

    def test_the_answer_says_where_the_file_went(self):
        self.current = self.mgr["fatemi"]
        r = self.send("fatemi", invoice_book(*BASIC))
        self.assertContains(r, "ثبت شد برای شب")
        self.assertContains(r, "۴ دی")
        self.assertNotContains(r, "دیدن آن شب")
        r = self.send("fatemi", items_book(("7", "x", 5, 1)), name="fatemi-1405-10-02.xlsx")
        self.assertContains(r, "۲ دی")
        self.assertContains(r, "دیدن آن شب")
        r = self.send("fatemi", items_book(("7", "x", 9, 1)), name="fatemi-1405-10-02 - 1405_10_04 19_08.xlsx")
        self.assertContains(r, "رسید؛ مالک تاریخ آن را تأیید می‌کند")                    # two dates in the name: held
        self.assertNotContains(r, 'name="day')                                      # still no date question
        self.assertTrue(SalesFile.objects.get(total=9).held)

    def test_the_same_file_twice_is_one_file(self):
        self.current = self.mgr["shahin"]
        data = invoice_book(*BASIC)
        self.send("shahin", data)
        r = self.send("shahin", data, name="دوباره.xlsx (1)")
        self.assertContains(r, "قبلاً ثبت شده بود")
        real, calls = services.duplicate_of, []

        def late(*a):                       # the second request looked before the first one was saved
            calls.append(a)
            return None if len(calls) == 1 else real(*a)
        with mock.patch.object(services, "duplicate_of", late):
            self.assertContains(self.send("shahin", data), "قبلاً ثبت شده بود")
        self.assertEqual((SalesFile.objects.count(), SalesDraft.objects.count()), (1, 0))
        self.assertEqual(len(self.stored()), 1)

    def test_wrong_files_are_refused_and_logged_without_content(self):
        good, who = invoice_book(*BASIC), self.mgr["shahrara"]
        self.current = who
        secret = book([["ستون محرمانه"], [987654321]])
        for data, code, text in ((good[:300], "incomplete", "ناقص"), (XLS, "xls", "قدیمی"), (PDF, "pdf", "PDF"), (PNG, "picture", "عکس"),
                                 (secret, "columns", "سپیدز"), (zipped(a__txt=b"x"), "zip_other", "زیپ")):
            r = self.send("shahrara", data, name="فایل من.xlsx")
            self.assertContains(r, "msg--error")
            self.assertContains(r, text)
            row = SalesUploadRefusal.objects.order_by("-pk").first()
            self.assertEqual((row.code, row.created_by, row.location.code, row.size), (code, who, "shahrara", len(data)))
            self.assertEqual(row.file_name, "فایل من.xlsx")
        every = str(list(SalesUploadRefusal.objects.values()))
        self.assertNotIn("987654321", every)
        self.assertNotIn("محرمانه", every)
        self.assertFalse(SalesFile.objects.exists() or SalesDraft.objects.exists() or self.stored())

    def test_what_the_phone_itself_could_not_read(self):
        self.current = self.mgr["fatemi"]
        r = self.send("fatemi", None, client_error="unreadable", file_name="s.xlsx", file_size="123")
        self.assertContains(r, "فایل روی گوشی کامل نیست")
        self.send("fatemi", None, client_error="too_large", file_name="s.xlsx", file_size="x")
        self.assertContains(self.send("fatemi", None, client_error="anything"), "فایلی انتخاب نشده")
        self.assertEqual(sorted(SalesUploadRefusal.objects.values_list("code", "size")),
                         [("too_large", None), ("unreadable", 123)])

    def test_expired_login_and_other_people(self):
        n = SalesFile.objects.count()
        self.client.logout()
        r = self.client.post(self.day_url("fatemi"), {"date": "1405/10/04", "file": up(invoice_book(*BASIC))}, **BOX)
        self.assertEqual(r.status_code, 302)
        self.assertIn("/accounts/login/", r["Location"])
        self.assertFalse(r.has_header("X-Dorin-Box"))                               # the page never puts it into the box
        for u, status in ((self.mgr["shahin"], 404), (self.partner, 404), (self.cm, 404), (self.acct, 403)):
            self.current = u
            r = self.send("fatemi", invoice_book(*BASIC))
            self.assertEqual((r.status_code, r.has_header("X-Dorin-Box")), (status, False))
        self.assertEqual((SalesFile.objects.count(), SalesUploadRefusal.objects.count()), (n, 0))

    def test_a_server_error_never_looks_like_a_box(self):
        self.current = self.mgr["fatemi"]
        self.client.raise_request_exception = False
        with mock.patch.object(services, "upload", side_effect=RuntimeError("x")):
            r = self.send("fatemi", invoice_book(*BASIC))
        self.assertEqual((r.status_code, r.has_header("X-Dorin-Box")), (500, False))


class PageTests(PhoneBase):
    def test_no_type_filter_and_one_line_of_help(self):
        self.client.force_login(self.mgr["fatemi"])
        for url in ("/branch/fatemi/cash/", "/branch/fatemi/sales-files/"):
            r = self.client.get(url)
            self.assertNotContains(r, "accept=")
            self.assertContains(r, "ذخیره در فایل‌ها / دانلودها", count=1)

    def test_several_files_from_the_script(self):
        self.client.force_login(self.mgr["fatemi"])
        url = "/branch/fatemi/sales-files/"
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(url, {"files": [up(invoice_book(*BASIC), "fatemi-1405-10-04.zip"), up(PDF, "x.pdf")]}, **BOX)
        self.assertEqual((r.status_code, r["X-Dorin-Box"], r.content), (204, "1", b""))
        page = self.client.get(url)
        self.assertContains(page, "ثبت شد برای شب")
        self.assertContains(page, "PDF است")

    def test_the_log_is_for_the_owner_only_last_30_days(self):
        req = self.req(self.mgr["shahin"])
        new = services.log_refusal(req, location=self.locs["shahin"], name="<b>n.xlsx", size=5, code="pdf", reason="دلیل آزمون")
        old = services.log_refusal(req, location=self.locs["shahin"], name="old-one.xlsx", size=5, code="pdf", reason="r")
        SalesUploadRefusal.objects.filter(pk=old.pk).update(created_at=new.created_at - services.REFUSAL_DAYS * 1.1)
        for u in (self.mgr["shahin"], self.partner):
            self.client.force_login(u)
            r = self.client.get("/branch/shahin/sales-files/")
            self.assertNotContains(r, "دلیل آزمون")
            self.assertNotContains(r, "پذیرفته‌نشده")
        self.client.force_login(self.owner)
        r = self.client.get("/branch/fatemi/sales-files/")                              # all branches in one list
        self.assertContains(r, "دلیل آزمون")
        self.assertContains(r, "&lt;b&gt;n.xlsx")
        self.assertNotContains(r, "old-one.xlsx")

    def test_total_is_read_the_same(self):
        self.current = self.mgr["fatemi"]
        self.send("fatemi", zipped(s__xlsx=invoice_book(*BASIC)), name="s.zip")
        self.assertEqual(SalesFile.objects.get().total, BASIC_TOTAL)
