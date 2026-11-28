from django.urls import path

from . import changes, messages, views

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
    path("<int:pk>/messages/", messages.message_add, name="message_add"),
    path("<int:pk>/messages/feed/", messages.message_feed, name="message_feed"),
    path("<int:pk>/changes/", changes.change_new, name="change_new"),
    path("<int:pk>/changes/<int:co_pk>/", changes.change_detail, name="change_detail"),
    path("<int:pk>/changes/<int:co_pk>/edit/", changes.change_edit, name="change_edit"),
    path("<int:pk>/changes/<int:co_pk>/lines/", changes.change_line_add, name="change_line_add"),
    path(
        "<int:pk>/changes/<int:co_pk>/lines/<int:line_pk>/delete/",
        changes.change_line_delete,
        name="change_line_delete",
    ),
    path("<int:pk>/changes/<int:co_pk>/action/", changes.change_action, name="change_action"),
    path("<int:pk>/changes/<int:co_pk>/sign/", changes.change_sign, name="change_sign"),
    path("<int:pk>/changes/<int:co_pk>/print/", changes.change_print, name="change_print"),
]
