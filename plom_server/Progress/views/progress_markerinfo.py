# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2023 Brennen Chiu
# Copyright (C) 2023-2026 Colin B. Macdonald
# Copyright (C) 2024 Elisa Pan
# Copyright (C) 2025-2026 Aidan Murphy
# Copyright (C) 2025 Bryan Tanady

from typing import Any

from django.contrib.auth.models import User
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

from plom_server.Base.base_group_views import ManagerRequiredView
from plom_server.UserManagement.models import Quota
from plom_server.UserManagement.services import QuotaService
from plom_server.UserManagement.services import UsersService
from ..forms import AnnotationFilterForm
from ..services import UserInfoService


class ProgressMarkerInfoHome(ManagerRequiredView):
    def get(self, request: HttpRequest) -> HttpResponse:
        filter_form = AnnotationFilterForm(request.GET)

        uis = UserInfoService()
        user_groups = UsersService.get_user_info()
        lead_marker_usernames = [user.username for user in user_groups["lead_markers"]]

        latest_annotation_human_time = uis.get_time_of_latest_updated_annotation()
        request_time_filter_seconds = request.GET.get("time_filter_seconds")

        context: dict[str, Any] = {}
        if filter_form.is_valid():
            time_filter_seconds = filter_form.cleaned_data["time_filter_seconds"]
            if not time_filter_seconds:
                time_filter_seconds = 0
            filtered_annotations = uis.filter_annotations_by_time_delta_seconds(
                time_delta_seconds=int(time_filter_seconds)
            )
        else:
            # TODO: is it weird we continue with an invalid form?
            if request_time_filter_seconds.isnumeric():
                filtered_annotations = uis.filter_annotations_by_time_delta_seconds(
                    time_delta_seconds=int(request_time_filter_seconds)
                )
            else:
                filtered_annotations = uis.filter_annotations_by_time_delta_seconds(
                    time_delta_seconds=0
                )
                context.update({"error": "Invalid input."})

        annotations_grouped_by_user = uis.get_annotations_based_on_user(
            filtered_annotations
        )

        usernames_with_quota = QuotaService.get_list_of_usernames_with_quotas()

        # Fetch user objects
        users_with_quota_as_objects = User.objects.filter(
            username__in=usernames_with_quota
        )
        users_with_quota_count = users_with_quota_as_objects.count()

        default_quota_limit = Quota.default_limit

        context.update(
            {
                "annotations_grouped_by_user": annotations_grouped_by_user,
                "annotation_filter_form": filter_form,
                "latest_updated_annotation_human_time": latest_annotation_human_time,
                "default_quota_limit": default_quota_limit,
                "users_with_quota_as_objects": users_with_quota_as_objects,
                "users_with_quota_count": users_with_quota_count,
                "users_progress": UserInfoService.get_all_user_progress(),
                "lead_marker_usernames": lead_marker_usernames,
            }
        )
        return render(request, "Progress/User_Info/user_info_home.html", context)
