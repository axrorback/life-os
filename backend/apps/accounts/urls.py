from django.urls import path

from . import views

urlpatterns = [
    path("auth/login/", views.LoginView.as_view(), name="login"),
    path("auth/telegram-webapp/", views.TelegramWebAppLoginView.as_view(), name="telegram-webapp"),
    path("auth/refresh/", views.RefreshView.as_view(), name="refresh"),
    path("auth/logout/", views.LogoutView.as_view(), name="logout"),
    path("me/", views.MeView.as_view(), name="me"),
    path("change-password/", views.ChangePasswordView.as_view(), name="change-password"),
    path("telegram/link-code/", views.TelegramLinkCodeView.as_view(), name="telegram-link-code"),
    path("telegram/link/", views.TelegramLinkView.as_view(), name="telegram-link"),
]
