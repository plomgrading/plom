# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2024-2026 Colin B. Macdonald
# Copyright (C) 2024 Aden Chan
# Copyright (C) 2026 Aidan Murphy

from django.urls import path
from .views import TroublesAfootGenericErrorView
from .views import (
    ExternalServiceStatusView,
    Home,
    HueyTaskView,
    HueyPendingTaskBulkView,
    ServerStatusView,
    ResetView,
)

urlpatterns = [
    path("", Home.as_view(), name="home"),
    path(
        "troubles_afoot/<str:hint>",
        TroublesAfootGenericErrorView.as_view(),
        name="troubles_afoot",
    ),
    path("reset/", ResetView.as_view(), name="reset"),
    path("server_status", ServerStatusView.as_view(), name="server_status"),
    path(
        "huey_task_manage/<str:task_id>",
        HueyTaskView.as_view(),
        name="huey_task_manage",
    ),
    path(
        "huey_bulk_task_manage/<str:task_name>",
        HueyPendingTaskBulkView.as_view(),
        name="huey_pending_task_bulk_manage",
    ),
    path(
        "external_service_status/<str:service_name>",
        ExternalServiceStatusView.as_view(),
        name="external_service_status",
    ),
]
