from django.urls import path

from . import views

app_name = "estimates"

urlpatterns = [
    path("price-list/", views.price_list, name="price_list"),
    path("price-list/new/", views.price_item_new, name="price_item_new"),
    path("price-list/<int:pk>/", views.price_item_edit, name="price_item_edit"),
    path("price-list/changes/<int:pk>/", views.price_change_review, name="price_change_review"),
    path("new/<int:lead_pk>/", views.estimate_new, name="new"),
    path("<int:pk>/", views.estimate_detail, name="detail"),
    path("<int:pk>/print/", views.estimate_print, name="print"),
    path("<int:pk>/rooms/", views.room_add, name="room_add"),
    path("<int:pk>/rooms/<int:room_pk>/delete/", views.room_delete, name="room_delete"),
    path("<int:pk>/rooms/<int:room_pk>/lines/", views.line_add, name="line_add"),
    path("<int:pk>/lines/<int:line_pk>/", views.line_update, name="line_update"),
    path("<int:pk>/lines/<int:line_pk>/delete/", views.line_delete, name="line_delete"),
    path("<int:pk>/discount/", views.discount_set, name="discount_set"),
    path("<int:pk>/discount/approve/", views.discount_approve, name="discount_approve"),
    path("<int:pk>/send/", views.estimate_send, name="send"),
    path("<int:pk>/sign/", views.estimate_sign, name="sign"),
    path("<int:pk>/status/", views.estimate_status, name="status"),
]
