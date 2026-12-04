"""Auth URL 路由。"""

from django.urls import path
from . import views

app_name = "accounts_auth"

urlpatterns = [
    path("captcha", views.captcha_view, name="captcha"),
    path("login", views.login_view, name="login"),
    path("logout", views.logout_view, name="logout"),
    path("activate", views.activate_view, name="activate"),
    path("change-password", views.change_password_view, name="change-password"),
    path("password-reset/request", views.password_reset_request_view, name="password-reset-request"),
    path("password-reset/confirm", views.password_reset_confirm_view, name="password-reset-confirm"),
]
