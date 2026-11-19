from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.home, name="home"),
    path("design/", views.design_system, name="design"),
    path("<slug:slug>/", views.module, name="module"),
]
