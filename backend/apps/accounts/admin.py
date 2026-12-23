from django.contrib import admin

from .models import TelegramAccount, User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ["email", "display_name", "timezone", "is_active", "last_login"]
    readonly_fields = ["password", "last_login", "date_joined"]


admin.site.register(TelegramAccount)
