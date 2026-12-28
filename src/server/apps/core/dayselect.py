"""T-100 item 1 (owner): THE ONE rule of the selected date — moving between pages never changes the day the user chose,
in every dashboard and every role.

Cause of the old bug: the chosen day lived only in the address («?date=…») and only the menu links of the cash report and
the card pages carried it on (context_processors.with_day). Every other link — newer pages, the branch / place switchers
of other pages, «بازگشت» buttons, a redirect after saving, the browser's back to an address without «date» — opened
today again.

The rule (one place, a middleware, so a new page needs nothing):
* a GET address with a valid «date» = the user chose that day: it is remembered in the session;
* a GET address WITHOUT «date» gets the remembered day, exactly as if «?date=…» were in the address;
* the remembered day lasts until the calendar day changes (the next morning every page opens on its own default again);
* choosing another day on any page simply replaces it (today included).

* T-102 (owner, D-120) — the ONE exception: the two main dashboard addresses (home:dashboard, owner:dashboard) neither
  read nor change the remembered day, also with «date» in their address (`is_dashboard`); they always show the current
  state. A dashboard CARD link carries an explicit «date» (the card's day), so a tap on it counts as choosing that day.

Display only: no data, no calculation, no permission. A form being saved (POST) is never touched: its own day field
decides, as before."""
from datetime import date

from django.utils import timezone

from apps.core import jalali

SESSION_KEY = "sel_day"
_SKIP = ("/static/", "/media/", "/sw.js", "/manifest", "/accounts/login", "/accounts/logout", "/healthz")


def remembered(request):
    """The day the user chose today, else None."""
    s = getattr(request, "session", None)
    raw = s.get(SESSION_KEY) if s is not None else None
    if not isinstance(raw, dict) or raw.get("on") != timezone.localdate().isoformat():
        return None
    try:
        return date.fromisoformat(raw.get("d") or "")
    except (TypeError, ValueError):
        return None


def remember(request, day):
    s = getattr(request, "session", None)
    if s is None:
        return
    val = {"d": day.isoformat(), "on": timezone.localdate().isoformat()}
    if s.get(SESSION_KEY) != val:
        s[SESSION_KEY] = val


def forget(request):
    s = getattr(request, "session", None)
    if s is not None and SESSION_KEY in s:
        del s[SESSION_KEY]


def is_dashboard(path) -> bool:
    """T-102 (owner, D-120): the two main dashboard addresses (home:dashboard, owner:dashboard) always show the current
    state — they neither read nor change the chosen day, also with «date» in the address."""
    from django.urls import reverse
    return path in (reverse("home:dashboard"), reverse("owner:dashboard"))


def apply(request):
    """Remember a chosen day, or put the remembered one into request.GET. Returns the day in force (None = default)."""
    if request.method not in ("GET", "HEAD") or request.path.startswith(_SKIP) or is_dashboard(request.path):
        return None
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return None
    raw = request.GET.get("date")
    if raw:
        try:
            day = jalali.parse(raw)
        except ValueError:
            return None                      # the page shows its own «تاریخ نامعتبر» message; nothing remembered
        remember(request, day)
        return day
    day = remembered(request)
    if day is not None:
        q = request.GET.copy()
        q["date"] = jalali.format_input(day)
        q._mutable = False
        request.GET = q
    return day


class SelectedDayMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        apply(request)
        return self.get_response(request)
