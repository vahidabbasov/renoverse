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
    from apps.crm.panels import panel_items as lead_panel
    from apps.projects.models import Project
    from apps.projects.panels import panel_items as project_panel

    quick_url = None
    if can(user, Area.LEADS, Action.CREATE):
        quick_url = reverse("crm:lead_new")
    elif can(user, Area.PROJECTS):
        current = Project.objects.visible_to(user).active().first()
        if current:
            quick_url = reverse("projects:detail", args=[current.pk]) + "?tab=photos"
    items = project_panel(user)
    return {
        "quick_url": quick_url,
        "nav_items": nav_for(user, request.path),
        "panel_items": items if items is not None else lead_panel(user),
        "shell": ROLE_SHELL[user.effective_role],
        "store_label": store_label,
        "debug_tools": settings.DEBUG,
    }
