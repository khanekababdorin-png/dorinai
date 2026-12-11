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
