# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2023 Julian Lapenna
# Copyright (C) 2026 Colin B. Macdonald

from django.urls import path

from .views import TaskOrderPageView, TaskOrderUploadView, TaskOrderDownloadView

urlpatterns = [
    path("", TaskOrderPageView.as_view(), name="task_order_landing"),
    path(
        "upload_task_priorities/",
        TaskOrderUploadView.as_view(),
        name="upload_task_priorities",
    ),
    path(
        "download_priorities/",
        TaskOrderDownloadView.as_view(),
        name="download_priorities",
    ),
]
