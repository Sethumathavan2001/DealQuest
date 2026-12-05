from django.urls import path

from . import views

app_name = "coupons"

urlpatterns = [
    path("tickets/", views.my_tickets, name="mine"),
    path("tickets/order/<int:order_id>/", views.share, name="share"),
    path("tickets/<str:code>/send/", views.send, name="send"),
    path("tickets/<str:code>/take-back/", views.revoke, name="revoke"),
    path("cart/", views.cart, name="cart"),
]
