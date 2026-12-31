"""T-093c part C (owner, D-111) — messages between the people of DORIN. The rules, one function each, on the server:

* who may write to whom ....... `allowed_recipients(user)`
      branch manager .. owner, each partner, central manager (never another branch: not even listed)
      central manager . owner, each partner, each branch manager
      owner, partner .. everyone
      accountant ...... owner, each branch manager, central manager (D-130; «owner only» of D-111 is superseded)
* who sees a message .......... `visible_to(user)` / `can_see(user, message)`: its sender, its recipients, the owner;
                                the files of a message follow the same rule. T-100 (owner): the partners too — they
                                see EVERY message (owner, partners, central, branches) with all its replies; reading
                                one never changes anybody else's unread mark (only the reader's own recipient row).
                                Branch managers, the central manager and the accountant still see only their own.
                                (Superseded 1405/10/06 (2026-12-27): «only the owner sees all».) `sees_all(user)`
* a reply ..................... `reply()`: goes to the sender of the message, by one of its recipients
* unread mark ................. `unread_count(user)`: messages sent TO this user and not opened yet. The owner's
                                and the partners' «همه‌ی پیام‌ها» (messages between other people) has no unread mark."""
import os

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import Role
from apps.branch.services import BusinessError
from apps.core import audit
from .models import Message, MessageFile, MessageRecipient
from .services import check_upload

MAX_FILES = 5
_TO = {Role.BRANCH_MANAGER: (Role.OWNER, Role.PARTNER, Role.CENTRAL_MANAGER),
       Role.CENTRAL_MANAGER: (Role.OWNER, Role.PARTNER, Role.BRANCH_MANAGER),
       Role.OWNER: tuple(Role.values), Role.PARTNER: tuple(Role.values),
       Role.ACCOUNTANT: (Role.OWNER, Role.BRANCH_MANAGER, Role.CENTRAL_MANAGER)}      # T-110 part C (D-130)


def allowed_recipients(user):
    return (get_user_model().objects.filter(is_active=True, role__in=_TO.get(user.role, ())).exclude(pk=user.pk)
            .select_related("location").order_by("location__sort_order", "pk"))


def person_label(user, viewer=None):
    """The name; a branch manager with the branch, so two managers are never mixed up."""
    return f"{user.label} — شعبه {user.location.name}" if user.role == Role.BRANCH_MANAGER and user.location_id else user.label


def sees_all(user) -> bool:
    """T-100 (owner): the owner and the partners see every message (with replies); nobody else."""
    return bool(user.is_active and (user.is_owner or user.is_partner))


def visible_to(user):
    if not user.is_active:
        return Message.objects.none()
    if sees_all(user):
        return Message.objects.all()
    return Message.objects.filter(Q(sender=user) | Q(recipients__user=user)).distinct()


def can_see(user, message) -> bool:
    return visible_to(user).filter(pk=message.pk).exists()


def inbox(user):
    return MessageRecipient.objects.filter(user=user).select_related("message__sender__location").order_by("-message_id")


def sent(user):
    return Message.objects.filter(sender=user).prefetch_related("recipients__user__location")


def others(user):
    """The owner's and (T-100) the partners' «همه‌ی پیام‌ها»: messages between other people."""
    if not sees_all(user):
        return Message.objects.none()
    return (Message.objects.exclude(sender=user).exclude(recipients__user=user).select_related("sender__location")
            .prefetch_related("recipients__user__location"))


def unread_count(user) -> int:
    return MessageRecipient.objects.filter(user=user, read_at__isnull=True).count()


def _clean(text):
    text = (text or "").strip()
    if not text:
        raise BusinessError("متن پیام را بنویسید.")
    if len(text) > Message.TEXT_MAX:
        raise BusinessError("متن پیام حداکثر ۲۰۰۰ نویسه است.")
    return text


def _create(request, *, to, text, files, reply_to=None):
    text, files = _clean(text), list(files or ())
    if len(files) > MAX_FILES:
        raise BusinessError("حداکثر ۵ فایل با یک پیام فرستاده می‌شود.")
    types = [check_upload(f) for f in files]                      # every file is checked before anything is saved
    with transaction.atomic():
        m = Message.objects.create(sender=request.user, text=text, reply_to=reply_to,
                                   root=(reply_to.root or reply_to) if reply_to else None)
        MessageRecipient.objects.bulk_create([MessageRecipient(message=m, user=u) for u in to])
        for f, ct in zip(files, types):
            mf = MessageFile(message=m, original_name=os.path.basename(f.name)[:255], content_type=ct, size=f.size)
            mf.file.save(f.name, f, save=False)
            mf.save()
        audit.log(request, "message.reply" if reply_to else "message.create", obj=m,
                  after={"to": [u.username for u in to], "text": text, "files": [f.name for f in files],
                         "reply_to": reply_to.pk if reply_to else None},
                  summary=f"پیام به {'، '.join(u.label for u in to)}: {text[:80]}")
    return m


def send(request, *, to, text, files=()):
    """`to` = users; every one must be allowed for this sender (checked here, whatever the page sent)."""
    to = {u.pk: u for u in to}
    if not to:
        raise BusinessError("گیرنده را انتخاب کنید.")
    allowed = {u.pk: u for u in allowed_recipients(request.user)}
    if set(to) - set(allowed):
        raise BusinessError("فرستادن پیام به این گیرنده برای شما مجاز نیست.")
    return _create(request, to=[allowed[pk] for pk in allowed if pk in to], text=text, files=files)


def can_reply(user, message) -> bool:
    return (user.is_active and message.sender_id != user.pk and message.sender.is_active
            and message.recipients.filter(user=user).exists())


def reply(request, message, *, text, files=()):
    """«پاسخ» goes to the sender of the message only (also when the replier could not start a message to them, e.g. the
    accountant answering a partner: the sender wrote first)."""
    if not can_reply(request.user, message):
        raise BusinessError("پاسخ به این پیام برای شما ممکن نیست.")
    m = _create(request, to=[message.sender], text=text, files=files, reply_to=message)
    mark_read(request.user, message)
    return m


def mark_read(user, message):
    MessageRecipient.objects.filter(message=message, user=user, read_at__isnull=True).update(read_at=timezone.now())


def seen(user, message) -> list:
    """T-107c (owner, D-128) — «دیده شد»: for the SENDER of `message` only, one row per recipient in the order they were
    chosen: {name, at} (`at` None = not seen yet). Anybody else gets nothing. The time is the recipient's own
    MessageRecipient.read_at; the owner or a partner reading other people's messages has no such row, so it never counts."""
    if message.sender_id != user.pk:
        return []
    return [{"name": person_label(r.user), "at": r.read_at} for r in sorted(message.recipients.all(), key=lambda r: r.pk)]


def conversation(user, message):
    """The messages of the same conversation this user may see, oldest first."""
    root = message.root_id or message.pk
    return (visible_to(user).filter(Q(pk=root) | Q(root_id=root)).select_related("sender__location")
            .prefetch_related("files", "recipients__user__location").order_by("created_at", "id"))
