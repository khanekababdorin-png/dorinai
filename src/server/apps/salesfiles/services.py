"""T-093c part D (owner, D-111): uploading the Sepidz sales files. One function per rule.

* who may upload ........ `can_upload(user, loc)`: the branch's own manager, and the owner for every branch
* read, check, confirm .. `add_draft` → the page shows the check → `confirm` (the date is always confirmed by a person)
* the same night again .. replaces the old file (`confirm`), never counted twice (also a database constraint)
* missing nights ........ `missing_nights` (from 1 Dey 1405 to last night), a neutral reminder only
* what is counted ....... `live_files`; a month file is never added to the night files (see analysis.month_source)

NO EFFECT on stock, cash, cards or any account: this module writes only its own three tables and the audit log."""
import hashlib
import os
from datetime import date, timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import audit, jalali
from apps.core.models import Location
from . import sepidz
from .models import Kind, Layout, SalesDraft, SalesFile, SalesRow

START = date(2026, 12, 22)            # 1405/10/01 (owner): nights before this are never called missing
MAX_FILES = 20                        # in one upload (the web server takes 20 MB in one request)
DRAFT_KEEP = timedelta(days=2)
XLSX_MAGIC = b"PK\x03\x04"


def can_upload(user, loc) -> bool:
    return bool(user.is_owner or (user.is_branch_manager and user.location_id == loc.pk))


def can_analyse(user) -> bool:
    """«تحلیل فروش»: owner and partners only."""
    return bool(user.is_active and (user.is_owner or user.is_partner))


def branches():
    return list(Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True, branch_ops_enabled=True))


def live_files(loc=None):
    qs = SalesFile.objects.filter(is_live=True)
    return qs.filter(location=loc) if loc is not None else qs


def _check_file(f):
    ext = os.path.splitext(f.name or "")[1].lower()
    if ext == ".xls":
        raise BusinessError("این فایل با قالب قدیمی اکسل (xls) است. آن را در اکسل باز کنید و با قالب xlsx ذخیره کنید.")
    if ext != ".xlsx":
        raise BusinessError("فقط فایل اکسل (xlsx) پذیرفته می‌شود.")
    if f.size > settings.UPLOAD_MAX_MB * 1024 * 1024:
        raise BusinessError(f"حجم فایل بیشتر از {jalali.to_fa_digits(settings.UPLOAD_MAX_MB)} مگابایت است.")
    head = f.read(4)
    f.seek(0)
    if head != XLSX_MAGIC:
        raise BusinessError(sepidz.BAD_FILE)


def add_draft(request, *, location, f) -> SalesDraft:
    """Reads one uploaded file completely; only a file without any problem is kept (waiting for its date)."""
    if not can_upload(request.user, location):
        raise BusinessError("اجازه‌ی بارگذاری فایل فروش این شعبه را ندارید.")
    _check_file(f)
    p = sepidz.parse(f)
    f.seek(0)
    d = SalesDraft(location=location, original_name=os.path.basename(f.name)[:255], size=f.size, layout=p.layout,
                   row_count=len(p.rows), invoice_count=p.invoice_count, total=p.total, created_by=request.user,
                   sha256=hashlib.file_digest(f, "sha256").hexdigest())
    f.seek(0)
    d.file.save(f.name, f, save=False)
    d.save()
    return d


def drafts(user, loc):
    return SalesDraft.objects.filter(location=loc, created_by=user)


def drop_draft(draft):
    """An unconfirmed upload is not a record yet: it is simply removed."""
    storage, name = draft.file.storage, draft.file.name
    draft.delete()
    storage.delete(name)


def drop_old_drafts():
    for d in SalesDraft.objects.filter(created_at__lt=timezone.now() - DRAFT_KEEP):
        drop_draft(d)


def existing_for(loc, kind, day):
    """The live file that a new file of this kind and day would replace, or None."""
    if day is None or kind not in Kind.values:
        return None
    start = jalali.month_start(day) if kind == Kind.MONTH else day
    return live_files(loc).filter(kind=kind, period_start=start).first()


def same_file(draft, old=None):
    """The same file was already given for ANOTHER period of this branch: (saved live file or None, also waiting now?).
    A warning only — the person decides; without it the same sales could be counted on two nights."""
    if not draft.sha256:
        return None, False
    saved = live_files(draft.location).filter(sha256=draft.sha256).exclude(pk=old.pk if old else None).first()
    twin = drafts(draft.created_by, draft.location).filter(sha256=draft.sha256).exclude(pk=draft.pk).exists()
    return saved, twin


def _check_period(kind, day):
    if kind not in Kind.values:
        raise BusinessError("نوع فایل را انتخاب کنید: یک شب یا یک ماه کامل.")
    if day is None:
        raise BusinessError("تاریخ فروش را انتخاب کنید.")
    if day > timezone.localdate():
        raise BusinessError("تاریخ فروش نمی‌تواند آینده باشد.")
    return jalali.month_start(day) if kind == Kind.MONTH else day


def confirm(request, *, location, choices) -> list:
    """choices = [(draft pk, kind, day)] — the dates the person confirmed. All of them together or none. The original file
    is stored once under sales/ and never changed; a live file of the same branch and period is replaced (kept)."""
    if not can_upload(request.user, location):
        raise BusinessError("اجازه‌ی بارگذاری فایل فروش این شعبه را ندارید.")
    plan, seen = [], set()
    for pk, kind, day in choices:
        start = _check_period(kind, day)
        if (kind, start) in seen:
            raise BusinessError(f"دو فایل برای «{sepidz.period_label(kind, start)}» انتخاب شده است. فقط یکی را نگه دارید.")
        seen.add((kind, start))
        plan.append((pk, kind, start))
    if not plan:
        raise BusinessError("فایلی برای ثبت نیست.")
    out, written = [], []
    try:
        with transaction.atomic():
            Location.objects.select_for_update().get(pk=location.pk)       # one confirmation of a branch at a time
            for pk, kind, start in plan:
                d = drafts(request.user, location).select_for_update().filter(pk=pk).first()
                if d is None:
                    raise BusinessError("یکی از فایل‌ها دیگر در انتظار ثبت نیست. صفحه را دوباره باز کنید.")
                out.append(_store(request, d, kind, start, written))
    except BaseException:
        for storage, name in written:                                      # nothing was saved: no stray file either
            storage.delete(name)
        raise
    return out


def _store(request, d, kind, start, written) -> SalesFile:
    with d.file.open("rb") as f:
        p = sepidz.parse(f)
        old = live_files(d.location).select_for_update().filter(kind=kind, period_start=start).first()
        if old:
            before = old.snapshot()
            old.is_live = False
            old.save(update_fields=["is_live"])
        s = SalesFile(location=d.location, kind=kind, period_start=start, original_name=d.original_name, size=d.size,
                      layout=p.layout, row_count=len(p.rows), invoice_count=p.invoice_count, total=p.total,
                      created_by=request.user, sha256=d.sha256)
        f.seek(0)
        s.file.save(d.original_name, f, save=False)
        written.append((s.file.storage, s.file.name))
        s.save()
    SalesRow.objects.bulk_create([SalesRow(file=s, **r) for r in p.rows], batch_size=500)
    if old:
        old.replaced_by = s
        old.save(update_fields=["replaced_by"])
        audit.log(request, "sales.replace", obj=old, location=d.location, before=before, after=old.snapshot(),
                  summary=f"فایل فروش {sepidz.period_label(kind, start)} شعبه {d.location.name} با فایل تازه جایگزین شد")
    audit.log(request, "sales.upload", obj=s, location=d.location, after=s.snapshot(),
              summary=f"فایل فروش {sepidz.period_label(kind, start)} شعبه {d.location.name}: {s.original_name}")
    storage, name = d.file.storage, d.file.name
    d.delete()
    transaction.on_commit(lambda: storage.delete(name))
    return s


@transaction.atomic
def void(request, sales_file, reason) -> SalesFile:
    """A file saved for a wrong night: voided with a reason, kept, never counted."""
    reason = (reason or "").strip()[:300]
    s = SalesFile.objects.select_for_update().get(pk=sales_file.pk)
    if not can_upload(request.user, s.location):
        raise BusinessError("اجازه‌ی این کار را ندارید.")
    if not s.is_live:
        raise BusinessError("این فایل از قبل کنار گذاشته شده است.")
    if not reason:
        raise BusinessError("دلیل ابطال را بنویسید.")
    before = s.snapshot()
    s.is_live, s.void_reason, s.voided_by, s.voided_at = False, reason, request.user, timezone.now()
    s.save(update_fields=["is_live", "void_reason", "voided_by", "voided_at"])
    audit.log(request, "sales.void", obj=s, location=s.location, before=before, after=s.snapshot(),
              summary=f"ابطال فایل فروش {sepidz.period_label(s.kind, s.period_start)} شعبه {s.location.name}: {reason}")
    return s


def night_file(loc, day):
    """T-093f: the live night file of this branch and day, or None (the box in «گزارش صندوق»)."""
    return live_files(loc).filter(kind=Kind.DAY, period_start=day).select_related("created_by").first()


def day_warnings(draft, day, replace_pk=None) -> list:
    """T-093f: what a person should see before a file read in the box of «گزارش صندوق» is saved for `day`. Neutral
    notes, never a block: [(code, text, other day or None)]. Empty = saved at once. The same checks as the check page."""
    out = []
    kind, named = sepidz.guess_period(draft.original_name)
    if kind == Kind.DAY and named != day:
        out.append(("name_day", f"نام فایل تاریخ «{jalali.format_date(named, with_weekday=True)}» را نشان می‌دهد.", named))
    elif kind == Kind.MONTH:
        out.append(("name_month", f"نام فایل یک ماه کامل («{sepidz.period_label(Kind.MONTH, named)}») را نشان می‌دهد. "
                                  "فایل ماه از صفحه‌ی «فایل فروش» فرستاده می‌شود.", None))
    other = sepidz.branch_in_name(draft.original_name, branches())
    if other and other.pk != draft.location_id:
        out.append(("branch", f"نام فایل شعبه‌ی «{other.name}» را نشان می‌دهد.", None))
    old = existing_for(draft.location, Kind.DAY, day)
    if old and str(old.pk) != str(replace_pk or ""):
        out.append(("replace", f"برای این روز فایل «{old.original_name}» ثبت شده است و جایگزین می‌شود.", None))
    if loses_invoices(old, draft.layout):
        out.append(("invoices", "فایل فعلی فاکتورها را دارد و فایل تازه («لیست کالاها») ندارد.", None))
    saved, _ = same_file(draft, old)
    if saved:
        out.append(("same", f"همین فایل قبلاً برای «{sepidz.period_label(saved.kind, saved.period_start)}» ثبت شده است.", None))
    return out


def save_for_day(request, *, location, draft_pk, day) -> SalesFile:
    """T-093f: a draft of the box saved as the night file of `day` (replaces that night's live file, as on the check
    page). The one writer stays `confirm`."""
    return confirm(request, location=location, choices=[(draft_pk, Kind.DAY, day)])[0]


def no_staff_meal(sales_file) -> bool:
    """T-094 (owner): a night file with prices but without any zero-price row (staff meal) — a small neutral reminder
    for the manager, never a block. The short layout has no prices, so it is never asked."""
    from .sepidz import has_money
    return bool(sales_file and sales_file.kind == Kind.DAY and has_money(sales_file.layout)
                and not sales_file.rows.filter(is_free=True).exists())


def missing_nights(loc, today=None) -> list:
    """Nights from 1 Dey 1405 to last night without a live night file, newest first. A month file does not fill them."""
    today = today or timezone.localdate()
    have = set(live_files(loc).filter(kind=Kind.DAY, period_start__gte=START).values_list("period_start", flat=True))
    return [d for i in range(1, (today - START).days + 1) if (d := today - timedelta(days=i)) not in have]


def night_rows(loc, first: date, last: date):
    """THE ONE source for whoever needs the sold goods of nights (T-094: warehouse.use, quantities only): the rows of the live NIGHT
    files only — never a month file, never a replaced or voided one."""
    return SalesRow.objects.filter(file__is_live=True, file__kind=Kind.DAY, file__location=loc,
                                   file__period_start__range=(first, last))


def codes_seen() -> dict:
    """T-094: {dish code: newest name} of every row of a live file (any branch) — for «آنالیز غذاها» (owner). Codes and
    names only, never an amount."""
    from django.db.models import Max
    last = dict(SalesRow.objects.filter(file__is_live=True).values("code").annotate(last=Max("id")).values_list("code", "last"))
    return dict(SalesRow.objects.filter(pk__in=list(last.values())).values_list("code", "name"))


def _is_number(name, code):
    t = (name or "").strip().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    return not t or t.isdigit() or t == str(code)


def best_names() -> dict:
    """T-095 (owner): {dish code: the best name of the stored live files} — the newest name that is not only a number
    (a row named «30» is not a name); a code whose every name is a number is left out (the page writes «کد ۳۰، بدون
    نام»). Codes and names only, never an amount."""
    from django.db.models import Max
    out, newest = {}, {}
    for code, name, last in (SalesRow.objects.filter(file__is_live=True).values("code", "name")
                             .annotate(last=Max("id")).values_list("code", "name", "last")):
        if _is_number(name, code):
            continue
        if last > newest.get(code, 0):
            out[code], newest[code] = name.strip(), last
    return out


def loses_invoices(old, layout) -> bool:
    """The live file has the invoices and the new one does not: the page says so before the person confirms."""
    return bool(old and old.layout == Layout.INVOICE and layout == Layout.ITEMS)
