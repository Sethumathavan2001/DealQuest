from django.urls import path

from . import views

app_name = "wallet"

urlpatterns = [
    path("", views.wallet_home, name="home"),
    path("add-money/", views.add_money, name="add_money"),
    path("add-money/<int:pk>/", views.topup_detail, name="topup"),
    path("add-money/<int:pk>/cancel/", views.topup_cancel, name="topup_cancel"),
    path("add-money/<int:pk>/proof/", views.topup_proof, name="topup_proof"),
    path("withdraw/", views.withdraw, name="withdraw"),
]
