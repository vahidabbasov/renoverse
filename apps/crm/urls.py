from django.urls import path

from . import views

app_name = "crm"

urlpatterns = [
    path("", views.board, name="board"),
    path("new/", views.lead_create, name="lead_new"),
    path("<int:pk>/", views.lead_detail, name="lead"),
    path("<int:pk>/edit/", views.lead_edit, name="lead_edit"),
    path("<int:pk>/move/", views.lead_move, name="lead_move"),
    path("<int:pk>/activity/", views.activity_add, name="activity_add"),
]
