from django.urls import path

from . import views

app_name = "schedule"

urlpatterns = [
    path("", views.calendar, name="calendar"),
    path("new/", views.appointment_new, name="new"),
    path("<int:pk>/", views.appointment_edit, name="edit"),
    path("<int:pk>/cancel/", views.appointment_cancel, name="cancel"),
]
