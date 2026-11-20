from django.contrib import admin

from .models import Estimate, EstimateLine, EstimateRoom, PriceItem


@admin.register(PriceItem)
class PriceItemAdmin(admin.ModelAdmin):
    list_display = ["name", "trade", "kind", "unit", "unit_cost", "unit_price", "is_active"]
    list_filter = ["trade", "kind", "is_active"]
    list_editable = ["unit_cost", "unit_price", "is_active"]
    search_fields = ["name", "description"]


class RoomInline(admin.TabularInline):
    model = EstimateRoom
    extra = 0


@admin.register(Estimate)
class EstimateAdmin(admin.ModelAdmin):
    list_display = ["display_number", "title", "lead", "status", "created_at"]
    list_filter = ["status"]
    search_fields = ["title", "lead__customer__last_name"]
    raw_id_fields = ["lead"]
    inlines = [RoomInline]


@admin.register(EstimateLine)
class EstimateLineAdmin(admin.ModelAdmin):
    list_display = ["description", "room", "quantity", "unit_price"]
    raw_id_fields = ["room", "price_item"]
