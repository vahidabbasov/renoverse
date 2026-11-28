from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "Renoverse admin"
admin.site.site_title = "Renoverse admin"
admin.site.index_title = "Manage the portal"
admin.site.site_url = "/"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("apps.accounts.urls")),
    path("leads/", include("apps.crm.urls")),
    path("estimates/", include("apps.estimates.urls")),
    path("projects/", include("apps.projects.urls")),
    path("calendar/", include("apps.schedule.urls")),
    path("", include("apps.core.urls")),
]

if settings.DEBUG:
    # Photos are served by the dev server only; production uses cloud storage.
    urlpatterns = static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT) + urlpatterns
