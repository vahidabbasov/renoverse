from django.contrib import admin

from .models import Activity, Customer, Lead, Property


class PropertyInline(admin.TabularInline):
    model = Property
    extra = 0


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ["name", "phone", "email", "store", "source", "created_at"]
    list_filter = ["store", "source"]
    search_fields = ["first_name", "last_name", "phone", "email"]
    inlines = [PropertyInline]


class ActivityInline(admin.TabularInline):
    model = Activity
    extra = 0
    fields = ["kind", "body", "author", "created_at"]


@admin.register(Lead)
class LeadAdmin(admin.ModelAdmin):
    list_display = ["customer", "stage", "store", "designer", "estimated_value", "updated_at"]
    list_filter = ["stage", "store", "designer"]
    search_fields = ["customer__first_name", "customer__last_name", "customer__phone"]
    raw_id_fields = ["customer", "home"]
    inlines = [ActivityInline]
