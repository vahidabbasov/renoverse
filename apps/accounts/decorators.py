from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from .permissions import Action, Area, can


def require(area: Area | str, action: Action | str = Action.VIEW):
    """Allow the view only for users whose role can do `action` in `area`."""

    def decorator(view):
        @login_required
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not can(request.user, area, action):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return wrapped

    return decorator
