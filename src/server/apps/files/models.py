"""
Uploaded files (photos, invoices, documents) of a branch (owner request 1405/09/21).

Security notes
- Files are stored on DORIN's own server under settings.MEDIA_ROOT (data/<env>/uploads), never in a public
  folder and never on an external service. There is no public URL: every download goes through
  apps/files/views.py, which checks the user's access to the file's branch.
- The stored file name is random; the original name is kept only as data.
- Records are never deleted. A file uploaded by mistake is voided (hidden from lists) with a reason; the audit
  log records every upload and void.
"""
import os
import uuid

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.utils import timezone

from apps.branch.models import VoidableModel
from apps.core.models import Location


def upload_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()
    return f"{instance.location.code}/{timezone.localdate():%Y/%m}/{uuid.uuid4().hex}{ext}"


class Attachment(VoidableModel):
    """created_by / created_at (from VoidableModel) are the uploader and the upload time."""
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="attachments")
    file = models.FileField(upload_to=upload_path, max_length=255)
    original_name = models.CharField("نام فایل", max_length=255)
    content_type = models.CharField(max_length=100)
    size = models.PositiveIntegerField("حجم (بایت)")
    title = models.CharField("توضیح فایل", max_length=200, blank=True)
    # Optional link to the record the file belongs to (expense, cash closing, central invoice or payment).
    linked_type = models.ForeignKey(ContentType, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    linked_id = models.CharField(max_length=32, blank=True, db_index=True)
    linked = GenericForeignKey("linked_type", "linked_id")

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["linked_type", "linked_id"])]

    @property
    def is_image(self):
        return self.content_type.startswith("image/") and self.content_type != "image/heic"

    def snapshot(self):
        return {"original_name": self.original_name, "size": self.size, "content_type": self.content_type,
                "title": self.title, "linked": f"{self.linked_type.model}:{self.linked_id}" if self.linked_type_id else None,
                "is_void": self.is_void, "void_reason": self.void_reason}


def message_path(instance, filename):
    return f"messages/{timezone.localdate():%Y/%m}/{uuid.uuid4().hex}{os.path.splitext(filename)[1].lower()}"


class Message(models.Model):
    """T-093c (owner, D-111): a message from one person to one or several people they chose. Who may write to whom, who
    sees it and the replies: apps.files.messaging (one function per rule). Never edited, never deleted."""
    TEXT_MAX = 2000

    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="sent_messages")
    created_at = models.DateTimeField("زمان ارسال", auto_now_add=True)
    text = models.TextField("متن پیام", max_length=TEXT_MAX)
    # a reply: the message it answers, and the first message of the conversation (None = this one is the first)
    reply_to = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="replies")
    root = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="thread")

    class Meta:
        ordering = ["-created_at", "-id"]


class MessageRecipient(models.Model):
    message = models.ForeignKey(Message, on_delete=models.PROTECT, related_name="recipients")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="received_messages")
    read_at = models.DateTimeField("زمان خواندن", null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["message", "user"], name="message_recipient_once")]
        indexes = [models.Index(fields=["user", "read_at"])]


class MessageFile(models.Model):
    """A file sent with a message. NOT a branch file (Attachment): it is in no branch's file list and is served only to
    the people who may see the message (messaging.can_see)."""
    message = models.ForeignKey(Message, on_delete=models.PROTECT, related_name="files")
    file = models.FileField(upload_to=message_path, max_length=255)
    original_name = models.CharField("نام فایل", max_length=255)
    content_type = models.CharField(max_length=100)
    size = models.PositiveIntegerField("حجم (بایت)")

    @property
    def is_image(self):
        return self.content_type.startswith("image/") and self.content_type != "image/heic"


class BranchMessage(models.Model):
    """OLD messages (until T-093c): kept as they are, only the owner sees them («پیام‌های قدیمی شعب»); nothing new is
    written here. New messages: Message above.

    A text message from a branch manager to the owner (T-009, owner 1405/09/23), with the owner's reply.

    - Never deleted (no delete path; PROTECT foreign keys). Create, read and reply are written to the AuditLog.
    - `kind` is "text" for now. Voice messages come later (after the HTTPS server): they will add kind "audio" and a
      new NULLABLE audio file field in a new migration, so existing rows and code keep working unchanged.
    - `attachment` optionally points to a file already uploaded for the SAME branch (checked in services)."""

    class Kind(models.TextChoices):
        TEXT = "text", "متن"

    TEXT_MAX = 2000

    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="messages")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField("زمان ارسال", auto_now_add=True)
    kind = models.CharField("نوع پیام", max_length=10, choices=Kind.choices, default=Kind.TEXT)
    text = models.TextField("متن پیام", max_length=TEXT_MAX)
    attachment = models.ForeignKey(Attachment, null=True, blank=True, on_delete=models.PROTECT, related_name="messages")
    read_by_owner_at = models.DateTimeField("زمان خواندن مالک", null=True, blank=True)
    owner_reply = models.TextField("پاسخ مالک", max_length=TEXT_MAX, blank=True)
    owner_replied_at = models.DateTimeField("زمان پاسخ مالک", null=True, blank=True)
    replied_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["location", "-created_at"]), models.Index(fields=["read_by_owner_at"])]

    @property
    def is_read(self):
        return self.read_by_owner_at is not None

    def snapshot(self):
        return {"kind": self.kind, "text": self.text, "attachment": self.attachment_id,
                "read_by_owner_at": self.read_by_owner_at.isoformat() if self.read_by_owner_at else None,
                "owner_reply": self.owner_reply,
                "owner_replied_at": self.owner_replied_at.isoformat() if self.owner_replied_at else None}
