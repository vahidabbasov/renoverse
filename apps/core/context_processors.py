from django.conf import settings

from .navigation import ROLE_SHELL, nav_for


def app_shell(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {"debug_tools": settings.DEBUG}
    stores = list(user.stores.all())
    if len(stores) == 1:
        store_label = stores[0].short_name
    elif stores:
        store_label = f"{len(stores)} stores"
    else:
        store_label = "All stores"
    return {
        "nav_items": nav_for(user, request.path),
        "shell": ROLE_SHELL[user.effective_role],
        "store_label": store_label,
        "debug_tools": settings.DEBUG,
    }
