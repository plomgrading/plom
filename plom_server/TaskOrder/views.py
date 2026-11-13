# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2023 Julian Lapenna
# Copyright (C) 2023-2026 Colin B. Macdonald
# Copyright (C) 2024-2025 Bryan Tanady

import csv
from io import StringIO

from django.contrib import messages
from django.shortcuts import render, redirect
from django.http import HttpRequest, HttpResponse

from plom_server.Base.base_group_views import ManagerRequiredView
from plom_server.Mark.services import MarkingPriorityService
from plom_server.Papers.services import SpecificationService
from .forms import TaskOrderForm, UploadFileForm
from .services import TaskOrderService


class TaskOrderPageView(ManagerRequiredView):
    """A page for setting the task marking priorities."""

    def get(self, request: HttpRequest) -> HttpResponse:
        """Get the main page for task ordering."""
        template_name = "TaskOrder/task_order_landing.html"

        context = self.build_context()
        order_form = TaskOrderForm()
        upload_form = UploadFileForm()

        order_form.fields["order_tasks_by"].initial = request.session.get(
            "order_tasks_by",
        )
        paper_to_priority_dict = TaskOrderService.get_paper_number_to_priority_list()

        context.update(
            {
                "order_form": order_form,
                "upload_form": upload_form,
                "qlabels": SpecificationService.get_question_html_label_triples(),
                "paper_to_priority_dict": paper_to_priority_dict,
            }
        )

        return render(request, template_name, context=context)


class TaskOrderUploadView(ManagerRequiredView):
    """Upload the task priorities as a CSV file and update the database."""

    def post(self, request: HttpRequest) -> HttpResponse:
        order_form = TaskOrderForm(request.POST)
        if not order_form.is_valid():
            messages.error(request, order_form.errors.as_text())
            return redirect("task_order_landing")

        order_by = order_form.cleaned_data["order_tasks_by"]
        request.session["order_tasks_by"] = order_by

        custom_order: dict[tuple[int, int], int | float] = {}
        if order_by == "custom":
            upload_form = UploadFileForm(request.POST, request.FILES)
            if not upload_form.is_valid():
                messages.error(request, upload_form.errors.as_text())
                return redirect("task_order_landing")
            csv_data = upload_form.cleaned_data.get("file")
            if csv_data is None:
                messages.error(request, "Custom order requires a CSV file upload")
                return redirect("task_order_landing")
            try:
                custom_order = TaskOrderService.handle_file_upload(csv_data)
            except ValueError as e:
                messages.error(request, str(e))
                return redirect("task_order_landing")

        try:
            MarkingPriorityService.update_priority_ordering(
                order_by, custom_order=custom_order
            )
        except ValueError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "Task order updated successfully")

        return redirect("task_order_landing")


class TaskOrderDownloadView(ManagerRequiredView):
    """Download the task priorities."""

    def get(self, request: HttpRequest) -> HttpResponse:
        shortname = SpecificationService.get_short_name_slug()
        keys = TaskOrderService.get_csv_header()
        priorities = TaskOrderService.get_task_priorities_download()

        f = StringIO()
        w = csv.DictWriter(f, keys)
        w.writeheader()
        w.writerows(priorities)
        f.seek(0)

        filename = f"task-order--{shortname}.csv"

        response = HttpResponse(f, content_type="text/csv")
        response["Content-Disposition"] = "attachment; filename={filename}".format(
            filename=filename
        )

        return response
