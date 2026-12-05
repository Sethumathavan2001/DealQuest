from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "Dealquest administration"
admin.site.site_title = "Dealquest admin"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("wallet/", include("wallet.urls")),
    path("products/", include("catalog.urls")),
    path("orders/", include("orders.urls")),
    path("panel/", include("panel.urls")),
    path("delivery/", include("delivery.urls")),
    path("", include("coupons.urls")),
    path("", include("core.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
