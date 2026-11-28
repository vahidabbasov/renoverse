from django.urls import path

from . import views

app_name = "projects"

urlpatterns = [
    path("", views.project_list, name="list"),
    path("from-estimate/<int:estimate_pk>/", views.create_from_estimate, name="from_estimate"),
    path("<int:pk>/", views.project_detail, name="detail"),
    path("<int:pk>/update/", views.project_update, name="update"),
    path("<int:pk>/scope/assign/", views.scope_assign, name="scope_assign"),
    path("<int:pk>/scope/<int:line_pk>/", views.scope_toggle, name="scope_toggle"),
    path("<int:pk>/tasks/", views.task_add, name="task_add"),
    path("<int:pk>/tasks/<int:task_pk>/", views.task_status, name="task_status"),
    path("<int:pk>/log/", views.log_add, name="log_add"),
    path("<int:pk>/photos/", views.photo_add, name="photo_add"),
    path("<int:pk>/punch/", views.punch_add, name="punch_add"),
    path("<int:pk>/punch/<int:item_pk>/", views.punch_toggle, name="punch_toggle"),
]
