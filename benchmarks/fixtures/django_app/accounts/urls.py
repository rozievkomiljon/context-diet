"""URL routes for accounts app."""

from django.urls import path
from . import password_reset

urlpatterns = [
    path("password-reset/request/", password_reset.request_password_reset, name="password-reset-request"),
    path("password-reset/confirm/", password_reset.confirm_password_reset, name="password-reset-confirm"),
]
