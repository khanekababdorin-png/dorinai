"""Upload checks and helpers for branch files. Access is decided by the branch (Location) of the file."""
import os

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.utils import timezone

from apps.branch.models import CashClosing, Expense
from apps.branch.services import BusinessError, can_edit_day
from apps.central.models import CentralInvoice, CentralPayment, CentralReturn
from apps.core import audit
from apps.core.names import named
from .models import Attachment, BranchMessage

# Allowed types: photos, PDF, Word, Excel, plain text. The content type stored and served is decided here from
# the extension (never taken from the browser), and the first bytes must match the type.
_ZIP, _OLE = (b"PK\x03\x04",), (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",)
ALLOWED = {
    ".jpg": ("image/jpeg", (b"\xff\xd8\xff",)), ".jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".png": ("image/png", (b"\x89PNG\r\n\x1a\n",)), ".webp": ("image/webp", (b"RIFF",)),
    ".heic": ("image/heic", None), ".pdf": ("application/pdf", (b"%PDF",)),
    ".doc": ("application/msword", _OLE),
    ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", _ZIP),
    ".xls": ("application/vnd.ms-excel", _OLE),
    ".xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", _ZIP),
    ".txt": ("text/plain; charset=utf-8", None),
}
ACCEPT_ATTR = ",".join(ALLOWED)
INLINE_TYPES = {"image/jpeg", "image/png", "image/webp", "application/pdf"}

# Records a file may be attached to: key used in URLs -> model. Every one has a `location` field.
LINKABLE = {"expense": Expense, "closing": CashClosing, "invoice": CentralInvoice, "central_payment": CentralPayment,
            "central_return": CentralReturn}
LINK_LABELS = {"expense": "هزینه", "closing": "گزارش صندوق", "invoice": "فاکتور مرکزی", "central_payment": "پرداخت به مرکزی",
               "central_return": "برگشت کالا به مرکزی"}


def max_bytes():
    return settings.UPLOAD_MAX_MB * 1024 * 1024


def check_upload(f):
    """Returns the content type to store, or raises BusinessError (Persian)."""
    ext = os.path.splitext(f.name or "")[1].lower()
    if ext not in ALLOWED:
        raise BusinessError("نوع فایل مجاز نیست. فقط عکس (jpg، png، webp، heic)، PDF، Word، Excel و txt.")
    if f.size == 0:
        raise BusinessError("فایل خالی است.")
    if f.size > max_bytes():
        raise BusinessError(f"حجم فایل بیشتر از {settings.UPLOAD_MAX_MB} مگابایت است.")
    content_type, magic = ALLOWED[ext]
    if magic:
        head = f.read(16)
        f.seek(0)
        if not any(head.startswith(m) for m in magic):
            raise BusinessError("محتوای فایل با پسوند آن هم‌خوانی ندارد.")
    return content_type


def resolve_link(location, raw):
    """'invoice:5' -> the CentralInvoice 5 of THIS branch, or None. Another branch's record is never linkable."""
    if not raw or ":" not in raw:
        return None
    key, _, pk = raw.partition(":")
    model = LINKABLE.get(key)
    if model is None or not pk.isdigit():
        return None
    return model.objects.filter(pk=int(pk), location=location).first()


def link_key(obj):
    for key, model in LINKABLE.items():
        if isinstance(obj, model):
            return f"{key}:{obj.pk}"
    return ""


def link_label(att):
    if not att.linked_type_id:
        return ""
    for key, model in LINKABLE.items():
        if att.linked_type.model_class() is model:
            return f"{LINK_LABELS[key]} #{att.linked_id}"
    return ""


@transaction.atomic
def save_upload(request, *, location, f, title="", linked=None) -> Attachment:
    content_type = check_upload(f)
    att = Attachment(location=location, original_name=os.path.basename(f.name)[:255], content_type=content_type,
                     size=f.size, title=title.strip()[:200], created_by=request.user)
    if linked is not None:
        att.linked_type = ContentType.objects.get_for_model(linked)
        att.linked_id = str(linked.pk)
    att.file.save(f.name, f, save=False)
    att.save()
    audit.log(request, "file.upload", obj=att, location=location, after=att.snapshot(),
              summary=f"بارگذاری فایل «{att.original_name}»" + (f" برای {link_label(att)}" if linked else ""))
    return att


def can_void(user, att):
    """The owner always; the branch manager within the edit window of the upload day."""
    return can_edit_day(user, att.location, timezone.localtime(att.created_at).date())


@transaction.atomic
def void_attachment(request, att: Attachment, reason: str):
    if att.is_void:
        raise BusinessError("این فایل قبلاً باطل شده است.")
    if not can_void(request.user, att):
        raise BusinessError("امکان ابطال این فایل برای شما نیست.")
    before = att.snapshot()
    att.is_void, att.voided_by, att.voided_at, att.void_reason = True, request.user, timezone.now(), reason
    att.save()   # the stored file is kept (records are never deleted)
    audit.log(request, "file.void", obj=att, location=att.location, before=before, after=att.snapshot(),
              summary=f"ابطال فایل «{att.original_name}». دلیل: {reason}")


def attachments_for(obj):
    """Non-void files linked to a record."""
    ct = ContentType.objects.get_for_model(obj)
    return list(Attachment.objects.filter(linked_type=ct, linked_id=str(obj.pk), is_void=False).select_related("created_by"))


# ------------------------------------------------------------------ OLD messages to the owner (T-009; look only)
# T-093c: nothing new is written to BranchMessage; new messages and replies: apps.files.messaging

@transaction.atomic
def mark_message_read(request, message):
    if not request.user.is_owner:
        raise BusinessError(named("فقط مالک."))
    m = BranchMessage.objects.select_for_update().get(pk=message.pk)
    if m.read_by_owner_at is None:
        before = m.snapshot()
        m.read_by_owner_at = timezone.now()
        m.save(update_fields=["read_by_owner_at"])
        audit.log(request, "message.read", obj=m, location=m.location, before=before, after=m.snapshot(),
                  summary=f"پیام شعبه {m.location.name} خوانده شد")
    return m


def unread_message_count():
    return BranchMessage.objects.filter(read_by_owner_at__isnull=True).count()
