from django.apps import AppConfig


class EstimatesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.estimates"
    label = "estimates"
    verbose_name = "Estimates and price list"
