"""T-107a part 3 (owner, D-126): ONE form = ONE record. THE ONE rule for a form's one-time token.

The page puts a fresh token (`new`) in the form; the record keeps it in `client_token` (unique in the database). The
saving service locks the branch FIRST and then calls `first_record`: of two simultaneous submits the second waits for the
lock, finds the first record and returns it (`is_repeat`), so the view shows its normal message — never an error, never a
second record. A form that was already used and comes back with OTHER figures (browser «back»), or whose record was
voided, is refused with a fresh token (`FormUsed`), so nothing typed is lost and nothing is silently dropped.
The same amount typed again in a fresh form is a new record as before (with the duplicate warning)."""
import hashlib
import uuid

from apps.branch.services import BusinessError

FIELD = "client_token"


class FormUsed(BusinessError):
    """The form was already saved with other figures: open it again with a new token."""


def new() -> str:
    return uuid.uuid4().hex


def clean(token):
    return (token or "").strip()[:64] or None


def digest(*figures) -> str:
    """What the user submitted, as one short mark kept beside the token (Expense.form_hash): saving may rewrite the
    description or the kind, so the record alone cannot tell a repeated tap from a changed form."""
    return hashlib.sha256("\x1f".join("" if f is None else str(f).strip() for f in figures).encode()).hexdigest()[:40]


def find(model, token, user):
    """The record this user already saved with `token`, or None (no lock: only to skip the warning window)."""
    token = clean(token)
    return model.objects.filter(client_token=token, created_by=user).first() if token else None


def first_record(model, token, user, same):
    """Call under the branch lock. The record already saved with `token` (marked `is_repeat`), or None = save now.
    same(record) -> bool: the submitted figures are the ones of that record."""
    token = clean(token)
    if token is None:
        return None
    old = model.objects.filter(client_token=token).first()
    if old is None:
        return None
    if old.created_by_id != user.pk or old.is_void or not same(old):
        raise FormUsed("این فرم قبلاً یک بار ثبت شده است و چیز تازه‌ای ذخیره نشد. اگر ثبت دیگری می‌خواهید، دوباره دکمه‌ی "
                       "ثبت را بزنید.")
    old.is_repeat = True
    return old


def is_repeat(obj) -> bool:
    return bool(getattr(obj, "is_repeat", False))
