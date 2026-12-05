from django.urls import path

from . import views

app_name = "panel"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    # products & categories
    path("products/", views.product_list, name="product_list"),
    path("products/add/", views.product_add, name="product_add"),
    path("products/<int:pk>/edit/", views.product_edit, name="product_edit"),
    path("products/<int:pk>/toggle/", views.product_toggle, name="product_toggle"),
    path("products/<int:pk>/delete/", views.product_delete, name="product_delete"),
    path("categories/", views.category_list, name="category_list"),
    path("categories/<int:pk>/edit/", views.category_edit, name="category_edit"),
    path("categories/<int:pk>/delete/", views.category_delete, name="category_delete"),
    # tickets
    path("tickets/", views.coupon_list, name="coupon_list"),
    path("tickets/<str:code>/", views.coupon_detail, name="coupon_detail"),
    path("tickets/<str:code>/<slug:action>/", views.coupon_action, name="coupon_action"),
    # orders
    path("orders/", views.order_list, name="order_list"),
    path("orders/<int:pk>/", views.order_detail, name="order_detail"),
    path("orders/<int:pk>/status/", views.order_status, name="order_status"),
    path("orders/<int:pk>/reassign/", views.order_reassign, name="order_reassign"),
    path("delivery/", views.delivery_list, name="delivery_list"),
    path("delivery-partners/", views.partner_list, name="partner_list"),
    path("delivery-partners/<int:pk>/", views.partner_detail, name="partner_detail"),
    path("delivery-partners/<int:pk>/password/", views.partner_set_password, name="partner_set_password"),
    path("ticket-details/", views.ticket_details, name="ticket_details"),
    # users & money
    path("users/", views.user_list, name="user_list"),
    path("users/<int:pk>/", views.user_detail, name="user_detail"),
    path("users/<int:pk>/toggle/", views.user_toggle, name="user_toggle"),
    path("users/<int:pk>/password/", views.user_set_password, name="user_set_password"),
    path("users/<int:pk>/password/email-link/", views.user_send_reset, name="user_send_reset"),
    path("users/<int:pk>/wallet/<str:direction>/", views.wallet_adjust, name="wallet_adjust"),
    path("transactions/", views.transaction_list, name="transaction_list"),
    path("withdrawals/", views.withdrawal_list, name="withdrawal_list"),
    path("add-money/", views.topup_list, name="topup_list"),
    path("add-money/<int:pk>/", views.topup_detail, name="topup_detail"),
    path("add-money/<int:pk>/process/", views.topup_process, name="topup_process"),
    path("payment-details/", views.payment_method_list, name="payment_method_list"),
    path("payment-details/<int:pk>/edit/", views.payment_method_edit, name="payment_method_edit"),
    path("payment-details/<int:pk>/delete/", views.payment_method_delete, name="payment_method_delete"),
    path("withdrawals/<int:pk>/process/", views.withdrawal_process, name="withdrawal_process"),
]
