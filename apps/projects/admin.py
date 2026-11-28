from django.contrib import admin

from .models import Photo, Project, PunchItem, ScopeLine, Task, Update


class ScopeInline(admin.TabularInline):
    model = ScopeLine
    extra = 0
    fields = ["room", "trade", "description", "quantity", "unit", "assigned_to", "done"]


class TaskInline(admin.TabularInline):
    model = Task
    extra = 0


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ["name", "stage", "store", "project_manager", "start_date", "target_end_date"]
    list_filter = ["stage", "store", "project_manager"]
    search_fields = ["name"]
    raw_id_fields = ["lead", "estimate"]
    inlines = [ScopeInline, TaskInline]


admin.site.register([Photo, PunchItem, Update])
