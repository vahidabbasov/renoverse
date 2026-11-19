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
    from django.urls import reverse

    from apps.accounts.permissions import Action, Area, can
    from apps.crm.panels import panel_items

    quick_url = reverse("crm:lead_new") if can(user, Area.LEADS, Action.CREATE) else None
    return {
        "quick_url": quick_url,
        "nav_items": nav_for(user, request.path),
        "panel_items": panel_items(user),
        "shell": ROLE_SHELL[user.effective_role],
        "store_label": store_label,
        "debug_tools": settings.DEBUG,
    }
