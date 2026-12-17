"""T-011b (owner 1405/09/23): «تابعیت» ایرانی / اتباع on the personnel tab of all three branches. Invented data only."""
import datetime

from apps.branch.services import BusinessError
from apps.core import jalali
from apps.core.models import AuditLog
from apps.personnel import services as ps
from apps.personnel.models import Employee
from apps.personnel.tests import Base, data, nid, post_data, req


def foreign_post(first="کارگر", last="آزمایشی", **over):
    d = {"first_name": first, "last_name": last, "nationality": "foreign",
         "hire_date": jalali.format_input(datetime.date(2026, 1, 1)), "monthly_salary": "25,000,000"}
    d.update(over)
    return d


class NationalityTests(Base):
    def test_iranian_rules_unchanged_and_default(self):
        d = ps.clean_employee_data(data())                       # no nationality given -> ایرانی
        self.assertEqual(d["nationality"], Employee.Nationality.IRANIAN)
        # T-049 (D-058): only the national ID (and the name) stays required for «ایرانی»
        with self.assertRaises(BusinessError) as cm:
            ps.clean_employee_data(data(nationality="iranian", national_id=""))
        self.assertIn("national_id", cm.exception.fields)
        for k in ("address", "phone", "relative_phone", "card_number", "sheba"):
            ps.clean_employee_data(data(nationality="iranian", **{k: ""}))
        with self.assertRaises(BusinessError):
            ps.clean_employee_data(data(national_id="1234567890"))
        # document fields are ignored for an Iranian
        d = ps.clean_employee_data(data(doc_type="passport", doc_number="X123", country="کشور"))
        self.assertEqual((d["doc_type"], d["doc_number"], d["country"]), ("", "", ""))

    def test_foreign_minimum_and_optional_formats(self):
        d = ps.clean_employee_data({"first_name": "الف", "last_name": "ب", "nationality": "foreign",
                                    "hire_date": datetime.date(2026, 1, 1), "monthly_salary": 1_000_000,
                                    "national_id": nid("123456789")})
        self.assertEqual(d["national_id"], "")                   # not asked, never stored
        for k in ("first_name", "last_name"):                   # T-049: hire date / salary now optional
            with self.assertRaises(BusinessError, msg=k):
                ps.clean_employee_data({"first_name": "الف", "last_name": "ب", "nationality": "foreign",
                                        "hire_date": datetime.date(2026, 1, 1), "monthly_salary": 1_000_000,
                                        k: None if k in ("hire_date", "monthly_salary") else ""})
        base = {"first_name": "الف", "last_name": "ب", "nationality": "foreign",
                "hire_date": datetime.date(2026, 1, 1), "monthly_salary": 1_000_000}
        for k, v in (("card_number", "123"), ("sheba", "IR1"), ("phone", "12"), ("doc_type", "x"),
                     ("doc_number", "@@")):
            with self.assertRaises(BusinessError, msg=k) as cm:
                ps.clean_employee_data({**base, k: v})
            self.assertIn(k, cm.exception.fields)
        d = ps.clean_employee_data({**base, "doc_type": "amayesh", "doc_number": "ab ۱۲۳۴۵", "card_number": "۱۱۱۱۲۲۲۲۳۳۳۳۴۴۴۴",
                                    "sheba": "0" * 24, "country": " افغانستان "})
        self.assertEqual((d["doc_number"], d["card_number"], d["sheba"], d["country"]),
                         ("AB12345", "1111222233334444", "IR" + "0" * 24, "افغانستان"))

    def test_both_types_in_all_three_branches(self):
        for code in self.locs:
            self.login(self.mgr[code])
            r = self.client.post(f"/branch/{code}/personnel/new/", post_data(first=f"ایرانی {code}"))
            self.assertEqual(r.status_code, 302, code)
            r = self.client.post(f"/branch/{code}/personnel/new/", foreign_post(first=f"تبعه {code}"))
            self.assertEqual(r.status_code, 302, code)
            f = Employee.objects.get(location=self.locs[code], first_name=f"تبعه {code}")
            self.assertTrue(f.is_foreign)
            self.assertEqual((f.national_id, f.card_number, f.sheba, f.phone), ("", "", "", ""))
            self.assertEqual(f.periods.count(), 1)
            # T-047: the list shows names only; the «اتباع» / «اطلاعات ناقص» marks are in the person's window
            self.assertIn(f"تبعه {code}", self.client.get(f"/branch/{code}/personnel/").content.decode())
            page = self.client.get(f"/branch/{code}/personnel/{f.pk}/").content.decode()
            self.assertIn("اتباع", page)
            self.assertEqual(page.count("اطلاعات ناقص"), 1)       # only the incomplete foreign record
            # T-049 (D-058): an Iranian with missing optional fields is saved, with the badge
            r = self.client.post(f"/branch/{code}/personnel/new/", post_data(first=f"ناقص {code}", card_number=""))
            self.assertEqual(r.status_code, 302)
            self.assertEqual(Employee.objects.get(first_name=f"ناقص {code}").missing_info, ["شماره کارت"])
            # completing the foreign record removes the badge; edit audited
            r = self.client.post(f"/branch/{code}/personnel/{f.pk}/edit/", foreign_post(
                first=f"تبعه {code}", doc_type="passport", doc_number="P1234567", country="کشور آزمایشی",
                phone="09000000002", relative_phone="09000000003", address="نشانی", card_number="5555666677778888",
                sheba="IR" + "1" * 24))
            self.assertEqual(r.status_code, 302)
            self.assertNotIn("اطلاعات ناقص", self.client.get(f"/branch/{code}/personnel/{f.pk}/").content.decode())
            page = self.client.get(f"/branch/{code}/personnel/").content.decode()
            self.assertNotIn("P1234567", page)                     # T-047: names only in the list
            self.assertIn("P1234567", self.client.get(f"/branch/{code}/personnel/{f.pk}/").content.decode())
            other = next(c for c in self.locs if c != code)
            self.assertEqual(self.client.get(f"/branch/{other}/personnel/{f.pk}/").status_code, 404)
        log = AuditLog.objects.filter(action="employee.update").last()
        self.assertEqual(log.after["nationality"], "foreign")
        self.assertEqual(AuditLog.objects.filter(action="employee.create").count(), 9)   # T-049: + 3 «ناقص» saved
        self.login(self.owner)
        self.assertNotIn("P1234567", self.client.get("/owner/personnel/").content.decode())

    def test_change_nationality_and_salary_works_for_foreign(self):
        e = ps.create_employee(req(self.owner), location=self.locs["shahrara"], data={
            "first_name": "ب", "last_name": "ج", "nationality": "foreign",
            "hire_date": datetime.date(2026, 1, 1), "monthly_salary": 30_000_000})
        self.assertEqual(e.missing_info.__len__(), 8)
        ps.update_employee(req(self.owner), employee=e, data={**data(first="ب", last="ج"), "nationality": "iranian"})
        e.refresh_from_db()
        self.assertFalse(e.is_foreign)
        self.assertEqual(e.missing_info, [])
        ps.save_attendance(req(self.owner), employee=e, jy=1404, jm=12, off_days=2, leave_days=2, absence_days=0)
        self.assertIsNotNone(ps.month_salary(e, 1404, 12).payable)
