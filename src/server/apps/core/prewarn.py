"""T-104 part 3e (owner, 1405/10/09 (2026-12-30), D-123) — ONE warning-before-saving mechanism for the whole app.

PILOT: it only WARNS, it never blocks and never changes a figure. Blocks that existed before stay as they are.

How a form uses it (server side, every check on the server):
    warns = [...]                                   # Warn(...) from the check functions below / the app's own checks
    gate = prewarn.Gate(request, warns, figures)    # figures = the exact values the warnings are about
    if not gate.passed:                             # warnings not confirmed yet -> NOTHING is saved
        return render(... "prewarn": gate ...)      # the page shows ONE window with every warning (core/_prewarn.html)
    obj = save(...)                                 # the normal service (its own rules unchanged)
    gate.record(request, obj, location)             # saved in spite of a warning -> edit log + row mark + owner line

* the confirmation (`warn_ok`) is a signature of exactly the warnings and figures shown: change a figure and the check
  runs again; a double tap is stopped by the form's own duplicate guard (client token / duplicate warning).
* an ✎ warns only about what changed (`changed`).
* «usual» = the median of the app's own recent records of the same kind and place, only with at least
  LIMITS["min_history"] of them (`usual`); otherwise only the fixed checks.
* a warning never shows a figure the user may not see: pass hidden=True and the sentence has no number.
* the owner gets ONE line in «منتظر شما» with the count (`unseen_count`), opening the list; «دیدم» clears it.
The table of every warning (place, condition, limit, sentence) is in docs/DEVELOPER_GUIDE.md §13."""
import hashlib
import hmac
from dataclasses import dataclass
from datetime import timedelta
from statistics import median

from django.conf import settings
from django.utils import timezone

from apps.core import audit
from apps.core.money import format_amount

# THE one settings place (careful starting values: a manager's normal work gives no warning)
LIMITS = {
    "times": 8,            # «حدود ۱۰ برابر»: amount ≥ 8 × usual (or ≤ usual ÷ 8) of the same title / person / supplier
    "min_history": 5,      # «usual» needs at least this many recent records of the same kind and place
    "history_days": 120,   # … from this many days back
    "history_max": 40,     # … at most this many (the newest)
    "old_days": 30,        # a business day older than this = «unusually old»
    "qty_times": 8,        # warehouse: quantity ≥ 8 × the usual quantity of the same item and place
    "price_times": 3,      # warehouse: price per unit ≥ 3 × (or ≤ ÷ 3) the last purchase price
}

ACCEPTED, SEEN = "warning.accepted", "warning.seen"


@dataclass
class Warn:
    code: str              # stable id, e.g. "amount_far"
    text: str              # ONE short simple sentence (Persian), with the typed and the usual figure when allowed
    field: str = ""        # the form field to go back to on «اصلاح می‌کنم»


# ------------------------------------------------------------------ the checks shared by every form

def usual(values):
    """The median of `values` (ints), or None when there are fewer than LIMITS["min_history"]."""
    vals = [int(v) for v in values if v is not None and v > 0]
    if len(vals) < LIMITS["min_history"]:
        return None
    return int(median(vals))


def recent(qs, date_field, value_field="amount", today=None):
    """The `value_field` of the newest LIMITS["history_max"] records of `qs` from the last LIMITS["history_days"]."""
    today = today or timezone.localdate()
    since = today - timedelta(days=LIMITS["history_days"])
    return list(qs.filter(**{f"{date_field}__gte": since}).order_by(f"-{date_field}", "-pk")
                .values_list(value_field, flat=True)[:LIMITS["history_max"]])


def far_from_usual(amount, history, *, what="این مبلغ", field="amount", hidden=False, code="amount_far",
                   times=None, unit="ریال"):
    """«این مبلغ حدود ۱۰ برابر همیشه است …» — None when normal or when there is no usual."""
    u = usual(history)
    if amount is None or u is None or amount <= 0:
        return None
    t = times or LIMITS["times"]
    if amount >= u * t:
        ratio = round(amount / u)
        tail = "؛ شاید تومان به‌جای ریال یا یک صفر اضافه" if unit == "ریال" else "؛ شاید بسته به‌جای واحد"
        if hidden:
            return Warn(code, f"{what} خیلی بیشتر از همیشه است{tail}.", field)
        return Warn(code, f"{what} ({format_amount(amount)} {unit}) حدود {_fa(ratio)} برابر همیشه "
                          f"({format_amount(u)} {unit}) است{tail}.", field)
    if amount * t <= u:
        tail = "؛ شاید یک صفر کم است" if unit == "ریال" else "؛ شاید واحد به‌جای بسته"
        if hidden:
            return Warn(code, f"{what} خیلی کمتر از همیشه است{tail}.", field)
        return Warn(code, f"{what} ({format_amount(amount)} {unit}) خیلی کمتر از همیشه "
                          f"({format_amount(u)} {unit}) است{tail}.", field)
    return None


def old_day(day, *, field="date", today=None):
    today = today or timezone.localdate()
    if day is not None and (today - day).days > LIMITS["old_days"]:
        return Warn("old_day", f"این تاریخ بیش از {_fa(LIMITS['old_days'])} روز پیش است؛ تاریخ درست است؟", field)
    return None


def changed(old: dict, new: dict, warns):
    """✎: keep only the warnings about a field whose value changed (old / new = {field: value})."""
    moved = {k for k in new if old.get(k) != new.get(k)}
    return [w for w in warns if not w.field or w.field in moved]


def _fa(n):
    from apps.core.jalali import to_fa_digits
    return to_fa_digits(str(n))


# ------------------------------------------------------------------ the gate (confirm once, exactly these figures)

def token(warns, figures) -> str:
    raw = "|".join(sorted(w.code + ":" + w.text for w in warns)) + "||" + repr(sorted(
        (str(k), str(v)) for k, v in dict(figures).items()))
    return hmac.new(settings.SECRET_KEY.encode(), raw.encode(), hashlib.sha256).hexdigest()[:24]


class Gate:
    def __init__(self, request, warns, figures):
        self.warns = [w for w in warns if w] if getattr(settings, "PREWARN_ENABLED", True) else []
        self.figures = dict(figures)
        self.token = token(self.warns, self.figures) if self.warns else ""
        sent = request.POST.get("warn_ok", "") if request.method == "POST" else ""
        self.passed = not self.warns or hmac.compare_digest(sent, self.token)
        self.show = bool(self.warns) and not self.passed

    @property
    def first_field(self):
        return next((w.field for w in self.warns if w.field), "")

    def record(self, request, obj, location=None, texts=True):
        """Saved in spite of warnings: the fact (which, who, when) in the edit log — the row mark and the owner's line
        read it. Nothing else changes. texts=False (exits of persons): only figure-free sentences are kept, so the log
        never holds a hidden figure (finance review)."""
        if not self.warns or obj is None:
            return
        from apps.core.models import AuditLog
        if AuditLog.objects.filter(action=ACCEPTED, object_type=obj.__class__.__name__, object_id=str(obj.pk)).exists():
            return                                   # a double tap returned the first record: noted once
        said = [w.text if texts else PLAIN.get(w.code, "هشدار") for w in self.warns]
        audit.log(request, ACCEPTED, obj=obj, location=location,
                  after={"codes": [w.code for w in self.warns], "warnings": said},
                  summary=("ثبت با وجود هشدار: " + " / ".join(said))[:290])


PLAIN = {"amount_far": "مبلغ خیلی دور از همیشه بود.", "balance": "بیشتر از موجودی منبع بود.",
         "old_day": "تاریخ خیلی قدیمی بود.", "duplicate": "احتمال تکراری بودن.",
         "stock_negative": "موجودی منفی می‌شد.", "qty_far": "مقدار خیلی بیشتر از همیشه بود."}


# ------------------------------------------------------------------ the owner's line and the row mark

def _seen_upto():
    from apps.core.models import AuditLog
    last = AuditLog.objects.filter(action=SEEN).order_by("-id").first()
    return int((last.after or {}).get("upto", 0)) if last else 0


def unseen(qs=None):
    from apps.core.models import AuditLog
    return AuditLog.objects.filter(action=ACCEPTED, id__gt=_seen_upto()).order_by("-id")


def unseen_count() -> int:
    return unseen().count()


def mark_seen(request):
    """«دیدم» (owner): every warning saved so far leaves «منتظر شما» (the list itself stays in the edit log)."""
    from apps.core.models import AuditLog
    upto = AuditLog.objects.filter(action=ACCEPTED).order_by("-id").values_list("id", flat=True).first() or 0
    audit.log(request, SEEN, after={"upto": upto}, summary="هشدارهای ثبت‌شده دیده شد")


def warned_ids(object_type) -> set:
    """ids (str) of the records of `object_type` (the model class name, as audit.log stores it) saved in spite of a
    warning (for the small mark on their row)."""
    from apps.core.models import AuditLog
    return set(AuditLog.objects.filter(action=ACCEPTED, object_type=object_type).values_list("object_id", flat=True))
