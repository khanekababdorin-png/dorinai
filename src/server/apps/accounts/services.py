"""Account rules (T-035). One function per rule."""
import math
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import LoginAttempt


def _minutes_left(failures, limit, now):
    """failures: failed attempts, newest first. Locked when the newest failure closes a run of `limit` failures that
    all lie within LOGIN_LOCK_MINUTES of it; the lock then lasts LOGIN_LOCK_MINUTES from that newest failure.
    Attempts made while locked are not recorded, so waiting out the lock always ends it."""
    window = timedelta(minutes=settings.LOGIN_LOCK_MINUTES)
    times = list(failures.values_list("created_at", flat=True)[:limit])
    if len(times) < limit:
        return 0
    newest, oldest = times[0], times[-1]
    if newest - oldest > window or now >= newest + window:
        return 0
    return max(1, math.ceil((newest + window - now).total_seconds() / 60))


def login_lock_minutes_left(username, ip):
    """THE login-lockout rule (owner, T-035). Returns the whole minutes the sign-in stays locked, 0 = not locked.

    - LOGIN_MAX_FAILURES wrong passwords for this username FROM THIS IP → this username+IP pair is locked for
      LOGIN_LOCK_MINUTES. The same user (also the owner) can still sign in from another device / network, and
      other users from this IP are not affected. A successful sign-in of the pair starts the count again.
    - 4 × LOGIN_MAX_FAILURES failures from this IP for any usernames (password spraying) → the IP is locked.
    """
    now = timezone.now()
    since = now - timedelta(minutes=2 * settings.LOGIN_LOCK_MINUTES)
    recent = LoginAttempt.objects.filter(created_at__gte=since).order_by("-created_at", "-id")
    if not ip:
        pair = recent.filter(username__iexact=username, ip_address__isnull=True)
    else:
        pair = recent.filter(username__iexact=username, ip_address=ip)
    last_ok = pair.filter(success=True).values_list("created_at", flat=True).first()
    pair_failures = pair.filter(success=False)
    if last_ok:
        pair_failures = pair_failures.filter(created_at__gt=last_ok)
    left = _minutes_left(pair_failures, settings.LOGIN_MAX_FAILURES, now)
    if ip:
        left = max(left, _minutes_left(recent.filter(ip_address=ip, success=False), settings.LOGIN_MAX_FAILURES * 4, now))
    return left
