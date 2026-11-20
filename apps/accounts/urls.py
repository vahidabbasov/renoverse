from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("login/", views.RenoverseLoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("password/", views.RenoversePasswordChangeView.as_view(), name="password_change"),
    path("login-as/", views.dev_login_as, name="dev_login_as"),
    path("team/", views.team_list, name="team"),
    path("team/new/", views.person_new, name="person_new"),
    path("team/<int:pk>/", views.person_edit, name="person_edit"),
    path("team/<int:pk>/active/", views.person_toggle_active, name="person_toggle_active"),
    path("team/<int:pk>/password/", views.person_reset_password, name="person_reset_password"),
]
