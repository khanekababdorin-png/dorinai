"""T-093c part D (owner, D-111): uploading the Sepidz sales files. One function per rule.

* who may upload ........ `can_upload(user, loc)`: the branch's own manager, and the owner for every branch
* upload ................ T-105 (D-121): `upload` — the app finds the date itself (salesfiles.dating), no date field;
                          a doubtful file is held (no stock effect) for the owner (`owner_waiting`, `set_date`)
                          (Superseded 1405/10/09: «the date is always confirmed by a person» — T-093c / T-093f.)
* names on disk ......... salesfiles.names (sales/<branch>/<Jalali date>.xlsx), moved in the same transaction (`_run`)
* the same night again .. replaces the old file, never counted twice (also a database constraint)
* missing nights ........ `missing_nights` (from 1 Dey 1405 to last night), a neutral reminder only
* what is counted ....... `live_files`; a month file is never added to the night files (see analysis.month_source)

* «کل فیش» from a file .. T-107c (D-128): `night_totals`, read live by the cash report (branch.cash.day_total)

This module writes only its own tables, the audit log and (T-107c) the shortage alert of a day whose file changed; it
never writes a cash report, a card or an account.
(Superseded 1405/10/10 (2026-12-31): «NO EFFECT on stock, cash, cards or any account».)"""
import hashlib
import io
import logging
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import appsettings, audit, jalali
from apps.core.models import Location
from . import dating, intake, names, sepidz
from .models import DateSource, Kind, Layout, SalesDraft, SalesFile, SalesRow, SalesUploadRefusal

log = logging.getLogger(__name__)

START = date(2026, 12, 22)            # 1405/10/01 (owner): nights before this are never called missing
MAX_FILES = 20                        # in one upload (the web server takes 20 MB in one request)
DRAFT_KEEP = timedelta(days=2)
STORED_AS = "sales.xlsx"              # the stored file is always an .xlsx (its final name: salesfiles.names)
REFUSAL_DAYS = timedelta(days=30)


def can_upload(user, loc) -> bool:
    return bool(user.is_owner or (user.is_branch_manager and user.location_id == loc.pk))


def can_analyse(user) -> bool:
    """«تحلیل فروش»: owner and partners only."""
    return bool(user.is_active and (user.is_owner or user.is_partner))


def branches():
    return list(Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True, branch_ops_enabled=True))


def live_files(loc=None):
    """The COUNTED files: live and not waiting for the owner (T-105: a held file has no stock or analysis effect)."""
    qs = SalesFile.objects.filter(is_live=True, held=False)
    return qs.filter(location=loc) if loc is not None else qs


def add_draft(request, *, location, f) -> SalesDraft:
    """Reads one uploaded file completely; only a file without any problem is kept (waiting for its date). T-107c: the
    CONTENT decides (salesfiles.intake), never the name; stored as .xlsx."""
    if not can_upload(request.user, location):
        raise BusinessError("اجازه‌ی بارگذاری فایل فروش این شعبه را ندارید.")
    data, name = intake.unwrap(f)
    p = sepidz.parse(io.BytesIO(data))
    d = SalesDraft(location=location, original_name=name, size=len(data), layout=p.layout,
                   row_count=len(p.rows), invoice_count=p.invoice_count, total=p.total, created_by=request.user,
                   sha256=hashlib.sha256(data).hexdigest())
    d.file.save(STORED_AS, ContentFile(data), save=False)
    d.save()
    return d


def log_refusal(request, *, location, name, size, code, reason, kind=""):
    """T-107c: one line in the owner's log of refused uploads (no content of the file)."""
    clean = "".join(ch for ch in str(name or "") if ch.isprintable() or ch in "\u200c\u200e\u200f")
    return SalesUploadRefusal.objects.create(
        location=location, created_by=request.user, file_name=clean[:255], size=size, kind=kind[:40], code=code[:20],
        reason=reason[:300], browser=(getattr(request, "META", None) or {}).get("HTTP_USER_AGENT", "")[:300])


def refusals(user):
    """T-107c: the refused uploads of all branches, last 30 days, newest first — the OWNER only."""
    if not user.is_owner:
        return SalesUploadRefusal.objects.none()
    return (SalesUploadRefusal.objects.filter(created_at__gte=timezone.now() - REFUSAL_DAYS)
            .select_related("location", "created_by"))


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
    src = DateSource.OWNER if request.user.is_owner else DateSource.PERSON

    def work(journal, written):
        Location.objects.select_for_update().get(pk=location.pk)           # one confirmation of a branch at a time
        out = []
        for pk, kind, start in plan:
            d = drafts(request.user, location).select_for_update().filter(pk=pk).first()
            if d is None:
                raise BusinessError("یکی از فایل‌ها دیگر در انتظار ثبت نیست. صفحه را دوباره باز کنید.")
            old = live_files(location).select_for_update().filter(kind=kind, period_start=start).first()
            out.append(_store(request, d, kind, start, written, journal, replace=old, source=src))
        return out
    return _run(work)


def _run(work):
    """T-105: database changes and file moves together — all of it, or nothing (the files go back, a new file is
    removed again). `work(journal, written)` runs inside one transaction."""
    journal, written = names.Journal(), []
    try:
        with transaction.atomic():
            return work(journal, written)
    except BaseException:
        journal.undo()
        for storage, name in written:                                      # nothing was saved: no stray file either
            storage.delete(name)
        raise


def _store(request, d, kind, start, written, journal, *, replace=None, held=False, source=DateSource.AUTO,
           note="", suggest=None) -> SalesFile:
    with d.file.open("rb") as f:
        p = sepidz.parse(f)
        old = replace
        if old:
            before = old.snapshot()
            old.is_live = False
            old.save(update_fields=["is_live"])
        s = SalesFile(location=d.location, kind=kind, period_start=start, original_name=d.original_name, size=d.size,
                      layout=p.layout, row_count=len(p.rows), invoice_count=p.invoice_count, total=p.total,
                      created_by=request.user, sha256=d.sha256, held=held, date_source=source, date_note=note[:300],
                      suggest=suggest or {})
        f.seek(0)
        s.file.save(STORED_AS, f, save=False)
        written.append((s.file.storage, s.file.name))
        s.save()
    SalesRow.objects.bulk_create([SalesRow(file=s, **r) for r in p.rows], batch_size=500)
    if old:
        old.replaced_by = s
        old.save(update_fields=["replaced_by"])
    names.place(d.location, journal, kind=kind, start=start, files=[s] + ([old] if old else []))
    s.refresh_from_db()
    if old:
        old.refresh_from_db()
        audit.log(request, "sales.replace", obj=old, location=d.location, before=before, after=old.snapshot(),
                  summary=f"فایل فروش {sepidz.period_label(kind, start)} شعبه {d.location.name} با فایل تازه جایگزین شد")
    audit.log(request, "sales.upload", obj=s, location=d.location, after={**s.snapshot(), "date_note": s.date_note},
              summary=f"فایل فروش {sepidz.period_label(kind, start)} شعبه {d.location.name}: {s.original_name}"
                      + (" (منتظر تأیید تاریخ توسط مالک)" if held else ""))
    if kind == Kind.DAY:
        _cash_follows(d.location, start)
    storage, name = d.file.storage, d.file.name
    d.delete()
    transaction.on_commit(lambda: storage.delete(name))
    return s


def void(request, sales_file, reason) -> SalesFile:
    """A file saved for a wrong night: voided with a reason, kept, never counted. T-105: it leaves the live name at
    once (sales/<branch>/old/…); a file waiting for the owner on the same night takes the plain name."""
    reason = (reason or "").strip()[:300]

    def work(journal, written):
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
        names.place(s.location, journal, kind=s.kind, start=s.period_start, files=[s])
        s.refresh_from_db()
        if s.kind == Kind.DAY:
            _cash_follows(s.location, s.period_start)
        audit.log(request, "sales.void", obj=s, location=s.location, before=before, after=s.snapshot(),
                  summary=f"ابطال فایل فروش {sepidz.period_label(s.kind, s.period_start)} شعبه {s.location.name}: {reason}")
        return s
    return _run(work)


def restore(request, sales_file) -> SalesFile:
    """T-105: the owner brings back a VOIDED file (a replaced one stays history). Its night free → counted again with
    its plain name; the night has another counted file → it comes back waiting for the owner (no stock effect, «-2»)."""
    def work(journal, written):
        s = SalesFile.objects.select_for_update().select_related("location").get(pk=sales_file.pk)
        if not request.user.is_owner:
            raise BusinessError("فقط مالک فایل باطل‌شده را برمی‌گرداند.")
        if s.is_live or not s.voided_at or s.replaced_by_id:
            raise BusinessError("فقط فایل باطل‌شده برگردانده می‌شود.")
        before = s.snapshot()
        busy = live_files(s.location).filter(kind=s.kind, period_start=s.period_start).exists()
        s.is_live, s.held = True, busy
        s.void_reason, s.voided_by, s.voided_at = "", None, None
        if busy:
            s.date_note = "برگردانده شد؛ برای این روز فایل دیگری شمرده می‌شود."
            s.suggest = {"day": str(s.period_start), "days": []}
        s.save(update_fields=["is_live", "held", "void_reason", "voided_by", "voided_at", "date_note", "suggest"])
        names.place(s.location, journal, kind=s.kind, start=s.period_start, files=[s])
        s.refresh_from_db()
        if s.kind == Kind.DAY:
            _cash_follows(s.location, s.period_start)
        audit.log(request, "sales.restore", obj=s, location=s.location, before=before, after=s.snapshot(),
                  summary=f"بازگردانی فایل فروش {sepidz.period_label(s.kind, s.period_start)} شعبه {s.location.name}")
        return s
    return _run(work)


def set_date(request, sales_file, day) -> SalesFile:
    """T-105: the OWNER confirms or changes the date of a file (one tap in «منتظر شما», or on the file page). The name,
    folder, stock use and «تحلیل فروش» follow at once. A counted file already on that night is replaced (kept). A date
    the owner confirmed never changes by itself afterwards."""
    if day is None:
        raise BusinessError("تاریخ را انتخاب کنید.")
    if day > timezone.localdate():
        raise BusinessError("تاریخ فروش نمی‌تواند آینده باشد.")

    def work(journal, written):
        s = SalesFile.objects.select_for_update().select_related("location").get(pk=sales_file.pk)
        if not request.user.is_owner:
            raise BusinessError("فقط مالک تاریخ فایل فروش را تأیید می‌کند.")
        if not s.is_live:
            raise BusinessError("این فایل کنار گذاشته شده است؛ اول آن را برگردانید.")
        start = jalali.month_start(day) if s.kind == Kind.MONTH else day
        before, prev = s.snapshot(), s.period_start
        old = live_files(s.location).select_for_update().filter(kind=s.kind, period_start=start).exclude(pk=s.pk).first()
        if old:
            old_before = old.snapshot()
            old.is_live, old.replaced_by = False, s
            old.save(update_fields=["is_live", "replaced_by"])
        s.period_start, s.held, s.date_source, s.flag, s.suggest = start, False, DateSource.OWNER, "", {}
        s.date_note = "تاریخ را مالک تأیید کرد."
        s.save(update_fields=["period_start", "held", "date_source", "flag", "suggest", "date_note"])
        names.place(s.location, journal, kind=s.kind, start=prev, files=[s] + ([old] if old else []))
        s.refresh_from_db()
        if s.kind == Kind.DAY:
            _cash_follows(s.location, prev, start)
        if old:
            old.refresh_from_db()
            audit.log(request, "sales.replace", obj=old, location=s.location, before=old_before, after=old.snapshot(),
                      summary=f"فایل فروش {sepidz.period_label(s.kind, start)} شعبه {s.location.name} با تأیید مالک جایگزین شد")
        audit.log(request, "sales.set_date", obj=s, location=s.location, before=before, after=s.snapshot(),
                  summary=f"تاریخ فایل فروش شعبه {s.location.name}: {sepidz.period_label(s.kind, start)} (تأیید مالک)")
        return s
    return _run(work)


# ------------------------------------------------------------------ T-105: upload without a date (managers never enter it)

def fingerprint_rows(rows) -> str:
    """The CONTENT of a file (not its bytes): the same sales exported twice give the same fingerprint."""
    key = sorted((str(r["code"]), str(r.get("invoice_no", "")), str(Decimal(r["quantity"]).normalize()), int(r["total"]))
                 for r in rows)
    return hashlib.sha256(repr(key).encode()).hexdigest()


def fingerprint_file(s) -> str:
    return fingerprint_rows(SalesRow.objects.filter(file=s).values("code", "invoice_no", "quantity", "total"))


def duplicate_of(loc, sha, rows, total, layout):
    """A live file of this branch with the same bytes or the same content, or None (never stored twice, never deducted
    twice)."""
    same = SalesFile.objects.filter(location=loc, is_live=True)
    hit = same.filter(sha256=sha).first()
    if hit:
        return hit
    fp = None
    for s in same.filter(total=total, row_count=len(rows), layout=layout):
        fp = fp or fingerprint_rows(rows)
        if fingerprint_file(s) == fp:
            return s
    return None


@dataclass
class Uploaded:
    saved: list = field(default_factory=list)
    duplicates: list = field(default_factory=list)       # [(original name, the file already there)]
    errors: list = field(default_factory=list)


def upload(request, *, location, files) -> Uploaded:
    """T-105 (owner, D-121): the ONE upload path (page «فایل فروش» and the box in «گزارش صندوق»). Every file is read;
    the app finds its date (salesfiles.dating.decide, all files of one upload together) and saves it at once — sure →
    counted; doubtful → kept WITHOUT stock effect until the owner confirms. No date field, no question, no warning for
    the manager. The same content again is not stored a second time."""
    if not can_upload(request.user, location):
        raise BusinessError("اجازه‌ی بارگذاری فایل فروش این شعبه را ندارید.")
    res = Uploaded()
    parsed = []
    seen = {}
    for f in files:
        try:
            d = add_draft(request, location=location, f=f)
        except BusinessError as e:
            res.errors.append(f"{f.name}: {e}")
            head = b""
            if not getattr(e, "kind", ""):
                f.seek(0)
                head = f.read(16)
            log_refusal(request, location=location, name=f.name, size=f.size, code=getattr(e, "code", "row"),
                        reason=str(e), kind=getattr(e, "kind", "") or intake.kind_of(head))
            continue
        with d.file.open("rb") as fh:
            p = sepidz.parse(fh)
        fp = fingerprint_rows(p.rows)
        dup = duplicate_of(location, d.sha256, p.rows, p.total, p.layout)
        if dup or fp in seen:
            res.duplicates.append((d.original_name, dup))
            drop_draft(d)
            continue
        seen[fp] = d
        parsed.append((d, p))
    if not parsed:
        return res
    clues = [dating.clue_for(d.pk, original_name=d.original_name, uploaded_at=d.created_at, layout=p.layout,
                             total=p.total, invoices=[r["invoice_no"] for r in p.rows],
                             has_money=sepidz.has_money(p.layout)) for d, p in parsed]

    gone = []

    def work(journal, written):
        Location.objects.select_for_update().get(pk=location.pk)
        # T-107c: the same file sent again while the first answer was still on its way (a slow phone): seen under the lock
        again = {d.pk: dup for d, p in parsed if (dup := duplicate_of(location, d.sha256, p.rows, p.total, p.layout))}
        for d, _p in parsed:
            if d.pk in again:
                res.duplicates.append((d.original_name, again[d.pk]))
                gone.append(d)
        todo = [(d, p) for d, p in parsed if d.pk not in again]
        if not todo:
            return []
        verdicts = dating.decide(location, [c for c in clues if c.key not in again])
        out = []
        for d, p in sorted(todo, key=lambda dp: (verdicts[dp[0].pk].held, verdicts[dp[0].pk].day)):
            v = verdicts[d.pk]
            replace = v.replace if not v.held else None
            if v.kind == Kind.MONTH and not v.held:
                replace = live_files(location).filter(kind=Kind.MONTH, period_start=v.day).first()
            if replace is not None:
                replace = SalesFile.objects.select_for_update().get(pk=replace.pk)
            out.append(_store(request, d, v.kind, v.day, written, journal, replace=replace, held=v.held,
                              note=v.note, suggest=v.suggest))
        return out
    try:
        res.saved = _run(work)
    except BaseException:
        for d, _p in parsed:                       # nothing was saved: the read uploads go too
            if SalesDraft.objects.filter(pk=d.pk).exists():
                drop_draft(d)
        raise
    for d in gone:
        drop_draft(d)
    transaction.on_commit(lambda: recheck_safely(location))
    return res


def placed_text(s) -> str:
    """T-107c (owner, D-128): where a saved file went, said honestly (the manager is still never asked for a date)."""
    if s.held:
        return "رسید؛ مالک تاریخ آن را تأیید می‌کند."
    label = sepidz.period_label(s.kind, s.period_start)
    return f"ثبت شد برای ماه {label}." if s.kind == Kind.MONTH else f"ثبت شد برای شب {label}."


def duplicate_text(s) -> str:
    """The same file again: nothing stored a second time; where the first one is."""
    if s is None:
        return "این فایل دو بار انتخاب شده بود؛ یک بار ثبت شد."
    if s.held:
        return "این فایل قبلاً رسیده بود و دوباره ثبت نشد؛ مالک تاریخ آن را تأیید می‌کند."
    return ("این فایل قبلاً ثبت شده بود؛ دوباره ثبت نشد. "
            f"({'ماه' if s.kind == Kind.MONTH else 'شب'} {sepidz.period_label(s.kind, s.period_start)})")


def recheck_safely(loc, day=None):
    """recheck() after a commit: a problem there is logged and never breaks the upload or the cash report."""
    try:
        recheck(loc, day)
    except Exception:                                   # noqa: BLE001 — read-only extra; the owner can run the command
        log.exception("sales date recheck failed for %s %s", getattr(loc, "code", loc), day)


def recheck(loc, day=None):
    """T-105: the dates found WITHOUT a full proof are checked again by themselves — after a cash report of the branch
    is entered or edited (branch.services.refresh_day) and after an upload. A held file that is now proven gets its
    date (and its stock effect); a counted automatic date that is now contradicted is NOT changed: it is shown to the
    owner (`flag`). A date the owner confirmed, or one chosen by a person before T-105, is never touched. Read only
    towards cash."""
    qs = SalesFile.objects.filter(location=loc, kind=Kind.DAY, is_live=True).filter(
        Q(held=True) | Q(date_source=DateSource.AUTO)).select_related("location")
    if day is not None:
        qs = qs.filter(period_start__range=(day - timedelta(days=dating.WINDOW), day + timedelta(days=dating.WINDOW)))
    files = list(qs.order_by("period_start", "pk"))
    held = [s for s in files if s.held]
    if held:                                  # the held files together (several nights uploaded at once stay a group)
        verdicts = dating.decide(loc, [dating.clue_of_file(s) for s in held], skip={s.pk for s in held})
        for s in held:
            v = verdicts[s.pk]
            if not v.held and v.replace is None and v.day:
                _auto_place(s, v)
            elif (s.date_note, s.suggest) != (v.note[:300], v.suggest):
                SalesFile.objects.filter(pk=s.pk).update(date_note=v.note[:300], suggest=v.suggest)
    for s in files:
        if s.held:
            continue
        v = dating.decide(loc, [dating.clue_of_file(s)], skip={s.pk})[s.pk]
        flag = "" if (not v.held and v.day == s.period_start) else (
            f"پیشنهاد: {jalali.format_date(v.day, with_weekday=True)}. {v.note}"[:300])
        if flag != s.flag:
            SalesFile.objects.filter(pk=s.pk).update(flag=flag, suggest=v.suggest if flag else {})


def _auto_place(s, v):
    def work(journal, written):
        f = SalesFile.objects.select_for_update().get(pk=s.pk)
        if not (f.is_live and f.held) or live_files(f.location).filter(kind=Kind.DAY, period_start=v.day).exists():
            return None
        before, prev = f.snapshot(), f.period_start
        f.period_start, f.held, f.date_note, f.suggest = v.day, False, v.note[:300], {}
        f.save(update_fields=["period_start", "held", "date_note", "suggest"])
        names.place(f.location, journal, kind=f.kind, start=prev, files=[f])
        f.refresh_from_db()
        _cash_follows(f.location, prev, v.day)
        audit.log(None, "sales.auto_date", obj=f, location=f.location, before=before, after=f.snapshot(),
                  summary=f"تاریخ فایل فروش شعبه {f.location.name} با بررسی دوباره پیدا شد: "
                          f"{sepidz.period_label(f.kind, f.period_start)} — {v.note[:120]}")
        return f
    return _run(work)


def owner_waiting():
    """T-105: «منتظر شما» — files whose date waits for the owner (held) or was contradicted later (flag)."""
    out = list(SalesFile.objects.filter(is_live=True).filter(Q(held=True) | ~Q(flag=""))
               .select_related("location").order_by("location__name", "period_start", "pk"))
    for s in out:
        s.suggested = suggested_day(s)
        s.reason = s.flag or s.date_note
    return out


def near_days(s):
    """[(day, difference in rial or None)] — the nearest days the app compared (owner only)."""
    out = []
    for raw, diff in (s.suggest or {}).get("days", []):
        try:
            out.append((date.fromisoformat(raw), None if diff is None else abs(int(diff))))
        except (TypeError, ValueError):
            continue
    return out


def suggested_day(s):
    """The day offered to the owner for one tap."""
    raw = (s.suggest or {}).get("day")
    try:
        return date.fromisoformat(raw) if raw else s.period_start
    except ValueError:
        return s.period_start


def slips_since():
    """T-107c (owner, D-128): the first day whose «کل فیش» may come from the file (the day of the update), or None."""
    try:
        return date.fromisoformat(appsettings.get(appsettings.FILE_SLIPS_SINCE) or "")
    except ValueError:
        return None


def night_totals(loc, first: date, last: date) -> dict:
    """T-107c (owner, D-128) — THE ONE figure the cash report reads from the sales files: {day: total in rial} of the
    counted NIGHT files with money (never a held, replaced, voided, month or short-layout file), only from the day of
    the update on. Read live by branch.cash (never copied); who types «کل فیش» wins there."""
    return nights_totals([(loc, first, last)])[loc.pk]


def nights_totals(spans) -> dict:
    """T-109: {branch id: night_totals} for [(branch, first day, last day)], in two queries."""
    since, out = slips_since(), {loc.pk: {} for loc, _, _ in spans}
    wanted = {loc.pk: (max(first, since), last) for loc, first, last in spans if last >= since} if since else {}
    if not wanted:
        return out
    rows = live_files().filter(location__in=wanted, kind=Kind.DAY, total__gt=0, period_start__range=(
        min(f for f, _ in wanted.values()), max(t for _, t in wanted.values())))
    for pk, d, layout, t in rows.values_list("location_id", "period_start", "layout", "total"):
        first, last = wanted[pk]
        if first <= d <= last and sepidz.has_money(layout):
            out[pk][d] = t
    return out


def _cash_follows(loc, *days):
    """T-107c: a counted night file came, went or moved: the stored shortage alert of those days is worked out again in
    the same transaction (every other place reads the figure live)."""
    from apps.branch.services import refresh_shortage_alert
    for d in sorted(set(days)):
        refresh_shortage_alert(loc, d)


def night_file(loc, day):
    """T-093f: the live night file of this branch and day, or None (the box in «گزارش صندوق»)."""
    return live_files(loc).filter(kind=Kind.DAY, period_start=day).select_related("created_by").first()


# T-105: day_warnings / save_for_day (T-093f, notes and a choice for the person) removed — no question, no warning for
# the manager any more; the date comes from salesfiles.dating.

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
    return SalesRow.objects.filter(file__is_live=True, file__held=False, file__kind=Kind.DAY, file__location=loc,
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
