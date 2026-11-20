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
    path("", include("apps.core.urls")),
]
