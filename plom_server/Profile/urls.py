# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2022 Brennen Chiu
# Copyright (C) 2023-2024, 2026 Colin B. Macdonald
# Copyright (C) 2024 Aden Chan
# Copyright (C) 2025 Aidan Murphy

from django.urls import path

from .views import ProfileView, PrivateProfileView, PasswordChangeRedirectView

urlpatterns = [
    path(
        "profile/password",
        PasswordChangeRedirectView.as_view(),
        name="self-password-reset",
    ),
    path("profile/<str:username>", ProfileView.as_view(), name="profile"),
    path("profile/", PrivateProfileView.as_view(), name="private_profile"),
]
