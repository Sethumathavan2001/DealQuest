from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import Profile, User


class ProfileInline(admin.StackedInline):
    model = Profile
    can_delete = False


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    @admin.display(description="Phone")
    def full_phone(self, obj):
        return obj.full_phone

    inlines = [ProfileInline]
    ordering = ["-date_joined"]
    list_display = ["email", "full_phone", "role", "is_active", "is_staff", "date_joined"]
    list_filter = ["role", "is_active", "is_staff"]
    search_fields = ["email", "phone", "profile__full_name"]
    readonly_fields = ["country_code"]
    fieldsets = (
        (None, {"fields": ("email", "phone_country", "phone", "country_code", "password")}),
        ("Role & permissions", {"fields": ("role", "is_active", "is_staff", "is_superuser",
                                           "groups", "user_permissions")}),
        ("Dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (None, {"classes": ("wide",), "fields": ("email", "phone_country", "phone", "role", "password1", "password2")}),
    )


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ["user", "full_name", "city", "pincode"]
    search_fields = ["user__email", "full_name", "city"]
