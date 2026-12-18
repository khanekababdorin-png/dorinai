"""Server-side access control. Every view goes through one of these decorators."""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import Http404
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404

from apps.core.models import Location


def owner_required(view):
    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if request.user.is_central_manager:     # T-012: the central manager sees only its own dashboard
            raise Http404
        if not request.user.is_owner:
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def central_office_required(view):
    """T-012: the central manager's dashboard (the owner may open it too). Everyone else: 404."""
    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not (request.user.is_central_manager or request.user.is_owner or request.user.is_partner):
            raise Http404
        request.user.acting_as = "central"      # T-059 (D-071): a partner here = the central manager's side
        return view(request, *args, **kwargs)
    return wrapper


def branch_access(write=False, allow_kitchen=False):
    """Resolves `location_code` from the URL into `request.location`.

    - Unknown branch, branch without an active dashboard, or a branch the user may not
      see -> 404 (we do not even confirm that another branch's page exists).
    - write=True additionally requires the branch's own manager.
    - allow_kitchen=True (T-049, personnel pages only): the active central kitchen is accepted too; there the central
      manager and the owner may view and write (User.can_view_location / can_write_location).
    """
    def decorator(view):
        @login_required
        @wraps(view)
        def wrapper(request, location_code, *args, **kwargs):
            q = Q(kind=Location.Kind.BRANCH, branch_ops_enabled=True)
            if allow_kitchen:
                q |= Q(kind=Location.Kind.KITCHEN)
            location = get_object_or_404(Location.objects.filter(q), code=location_code, is_active=True)
            if not request.user.can_view_location(location):
                raise Http404
            if write and not request.user.can_write_location(location):
                raise PermissionDenied
            request.location = location
            request.user.acting_as = "branch"       # T-059 (D-071): a partner here = this branch's manager
            request.can_write = request.user.can_write_location(location)
            from apps.branch.services import edit_window_start   # local import: avoids a circular import
            request.edit_from = edit_window_start(request.user, location) if request.can_write else None
            return view(request, *args, **kwargs)
        return wrapper
    return decorator
