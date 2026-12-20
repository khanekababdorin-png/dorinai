"""T-067 (owner, D-087): a person's documents (کارت ملی، کارت شناسایی، شناسنامه، عکس پرسنلی).

Where: MEDIA_ROOT/پرسنل/<نام کامل>/<نوع مدرک>.<ext> — readable names, so the owner can search a person's name in the
nightly backup and open their folder. Two people with the same name: the later folder gets the person's id,
e.g. «علی احمدی (12)». A renamed person: the folder is renamed AFTER the database change is committed; if the
rename cannot be done (target exists, disk error) the old folder simply stays in use (nothing is lost).

Security: MEDIA_ROOT is outside the code and outside any public folder (settings: no MEDIA_URL route); every file
is streamed by personnel.views.document_file after branch_access (owner, that branch's manager / central manager for
the central kitchen). Never in Git (data/ is ignored). Documents are never deleted: void with a reason.

Size: photos are shrunk on the phone before sending (static/js/app.js «data-compress»); the server only checks the
type, the first bytes and UPLOAD_MAX_MB (no image library is installed)."""
import logging
import os
import re
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import audit
from apps.files.services import ALLOWED, check_upload
from .models import Employee, EmployeeDocument

log = logging.getLogger(__name__)

ROOT = "پرسنل"
DOC_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".pdf")
ACCEPT_ATTR = "image/*,.pdf"
_BAD = re.compile(r'[\x00-\x1f\x7f/\\:*?"<>|]+')


def root_dir() -> Path:
    return Path(settings.MEDIA_ROOT) / ROOT


def safe_name(text: str) -> str:
    """A folder / file name safe on Linux and Windows; Persian letters, spaces and ZWNJ kept."""
    s = _BAD.sub(" ", str(text or ""))
    s = re.sub(r"\s+", " ", s).strip(" .")
    return s[:100]


def _base(employee) -> str:
    return safe_name(employee.full_name) or f"کارمند {employee.pk}"


def _free_folder(employee, base: str) -> str:
    """`base` when no other person uses it (in the database or on disk), else `base (id)`."""
    def taken(name):
        if Employee.objects.exclude(pk=employee.pk).filter(doc_folder=name).exists():
            return True
        return (root_dir() / name).exists() and name != employee.doc_folder
    if not taken(base):
        return base
    with_id = f"{base} ({employee.pk})"
    return with_id if not taken(with_id) else f"{base} ({employee.pk}-{timezone.now():%H%M%S})"


def folder_for(employee) -> str:
    """The person's folder name; chosen (and stored) at the first upload."""
    if not employee.doc_folder:
        employee.doc_folder = _free_folder(employee, _base(employee))
        Employee.objects.filter(pk=employee.pk).update(doc_folder=employee.doc_folder)
    return employee.doc_folder


def _file_name(folder: Path, label: str, ext: str) -> str:
    name, n = f"{label}{ext}", 2
    while (folder / name).exists():
        name, n = f"{label} ({n}){ext}", n + 1
    return name


def check_document(f):
    ext = os.path.splitext(f.name or "")[1].lower()
    if ext not in DOC_EXTS:
        raise BusinessError("برای مدارک فقط عکس (jpg، png، webp، heic) یا PDF مجاز است.")
    return check_upload(f), (".jpg" if ext == ".jpeg" else ext)


def can_manage(user, employee) -> bool:
    """Upload / void: the owner, or a user who may write this person's place (branch manager, central manager)."""
    return user.is_owner or user.can_write_location(employee.location)


@transaction.atomic
def save_document(request, *, employee, kind, f) -> EmployeeDocument:
    if kind not in EmployeeDocument.Kind.values:
        raise BusinessError("نوع مدرک نامعتبر است.")
    if not can_manage(request.user, employee):
        raise BusinessError("اجازه‌ی بارگذاری مدرک برای این کارمند را ندارید.")
    content_type, ext = check_document(f)
    folder = root_dir() / folder_for(employee)
    folder.mkdir(parents=True, exist_ok=True)
    name = _file_name(folder, EmployeeDocument.Kind(kind).label, ext)
    path = folder / name
    with open(path, "xb") as out:
        for chunk in f.chunks():
            out.write(chunk)
    written = getattr(request, "_docs_written", None)   # the view removes these if its transaction rolls back
    if isinstance(written, list):
        written.append(path)
    if os.name != "nt":
        os.chmod(path, settings.FILE_UPLOAD_PERMISSIONS or 0o640)
    doc = EmployeeDocument(employee=employee, kind=kind, content_type=content_type, size=f.size,
                           created_by=request.user)
    doc.file.name = f"{ROOT}/{employee.doc_folder}/{name}"
    try:
        doc.save()
    except Exception:
        path.unlink(missing_ok=True)
        raise
    audit.log(request, "employee_document.upload", obj=doc, location=employee.location, after=doc.snapshot(),
              summary=f"بارگذاری «{doc.get_kind_display()}» برای «{employee.full_name}»")
    return doc


def save_uploads(request, employee, files) -> int:
    """All files of the form fields «doc_<kind>» (camera and gallery inputs share the name). Returns the count."""
    n = 0
    for kind in EmployeeDocument.Kind.values:
        for f in files.getlist(f"doc_{kind}"):
            if f and f.size:
                save_document(request, employee=employee, kind=kind, f=f)
                n += 1
    return n


@transaction.atomic
def void_document(request, doc: EmployeeDocument, reason: str):
    reason = (reason or "").strip()
    if doc.is_void:
        raise BusinessError("این مدرک قبلاً باطل شده است.")
    if not reason:
        raise BusinessError("دلیل ابطال را بنویسید.")
    if not can_manage(request.user, doc.employee):
        raise BusinessError("اجازه‌ی ابطال این مدرک را ندارید.")
    before = doc.snapshot()
    doc.is_void, doc.voided_by, doc.voided_at, doc.void_reason = True, request.user, timezone.now(), reason[:300]
    doc.save(update_fields=["is_void", "voided_by", "voided_at", "void_reason"])
    audit.log(request, "employee_document.void", obj=doc, location=doc.employee.location, before=before,
              after=doc.snapshot(), summary=f"ابطال «{doc.get_kind_display()}» از مدارک «{doc.employee.full_name}»: {reason}")


def discard_written(request):
    """A failed save (transaction rolled back): remove the files this request already wrote (no row points to them)."""
    for p in getattr(request, "_docs_written", None) or []:
        try:
            Path(p).unlink(missing_ok=True)
            if not any(Path(p).parent.iterdir()):
                Path(p).parent.rmdir()                  # an empty new folder would force «(id)» next time
        except OSError:
            log.warning("personnel documents: could not remove %s after a failed save", p)
    request._docs_written = []


def schedule_rename(employee, request=None):
    """After a name change: rename the folder once the database change is committed."""
    if employee.doc_folder:
        pk = employee.pk
        transaction.on_commit(lambda: sync_folder(pk, request))


def sync_folder(pk, request=None) -> bool:
    """Rename the person's folder to the current full name. True = renamed. Safe: the database is changed only
    after the folder was moved; if that fails the folder is moved back."""
    e = Employee.objects.get(pk=pk)
    old = e.doc_folder
    if not old:
        return False
    base = _base(e)
    if old == base or old.startswith(f"{base} ("):
        return False
    new = _free_folder(e, base)
    src, dst = root_dir() / old, root_dir() / new
    if dst.exists():
        return False
    try:
        if src.exists():
            os.rename(src, dst)
    except OSError:
        log.warning("personnel documents: folder rename %s -> %s failed; old folder kept", old, new)
        return False
    try:
        with transaction.atomic():
            for d in EmployeeDocument.objects.filter(employee=e).select_for_update():
                d.file.name = f"{ROOT}/{new}/{d.file_name}"
                d.save(update_fields=["file"])
            Employee.objects.filter(pk=pk).update(doc_folder=new)
            audit.log(request, "employee_document.rename", obj=e, location=e.location,
                      before={"folder": old}, after={"folder": new},
                      summary=f"تغییر نام پوشه‌ی مدارک «{old}» به «{new}»")
    except Exception:
        if dst.exists() and not src.exists():
            os.rename(dst, src)
        raise
    return True


def documents_of(employee, include_void=False):
    qs = employee.documents.select_related("created_by")
    return list(qs if include_void else qs.filter(is_void=False))


assert all(ext in ALLOWED for ext in DOC_EXTS)
