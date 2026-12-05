from django.contrib import admin

from .models import Category, Product


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "slug"]
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ["name", "category", "price", "ticket_price", "ticket_count", "stock", "is_active", "is_featured"]
    list_filter = ["is_active", "is_featured", "ticket_count", "category"]
    search_fields = ["name", "description"]
    prepopulated_fields = {"slug": ("name",)}
