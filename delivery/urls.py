from django.urls import path

from . import views

app_name = "delivery"

urlpatterns = [
    path("", views.home, name="home"),
    path("login/", views.DeliveryLoginView.as_view(), name="login"),
    path("orders/<int:pk>/", views.order, name="order"),
    path("delivered/", views.delivered, name="delivered"),
    path("password/", views.PasswordChangeView.as_view(), name="password"),
]
