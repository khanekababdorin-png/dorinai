"""T-024: remembers when each signed-in user was last active, so the owner sees who is online now."""
from datetime import timedelta

from django.utils import timezone

THROTTLE = timedelta(seconds=60)


class LastSeenMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            now = timezone.now()
            if user.last_seen is None or now - user.last_seen >= THROTTLE:
                # one small UPDATE at most once a minute per user; no audit (not business data)
                from .models import User          # request.user is a lazy wrapper: use the model directly
                User.objects.filter(pk=user.pk).update(last_seen=now)
        return response
