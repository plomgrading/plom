# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2023 Divy Patel
# Copyright (C) 2023 Julian Lapenna
# Copyright (C) 2023-2026 Colin B. Macdonald
# Copyright (C) 2023-2024 Andrew Rechnitzer
# Copyright (C) 2024 Elisa Pan

from django.shortcuts import render
from django.http import HttpRequest, HttpResponse

from plom_server.Base.base_group_views import ManagerRequiredView
from plom_server.Finish.services import (
    ReportPDFService,
    StudentMarkService,
    GRAPH_DETAILS,
)
from plom_server.Mark.services import MarkingTaskService
from plom_server.Papers.services import SpecificationService


class ReportLandingPageView(ManagerRequiredView):
    """View for downloading different reports."""

    def get(self, request: HttpRequest) -> HttpResponse:
        """Get a page for downloading different reports."""
        context = self.build_context()

        if not SpecificationService.is_there_a_spec():
            return render(request, "Finish/finish_no_spec.html", context=context)

        total_tasks = MarkingTaskService.get_n_valid_tasks()
        all_marked = StudentMarkService.are_all_papers_marked() and total_tasks > 0
        context.update(
            {
                "all_marked": all_marked,
                "graph_list": [
                    {"name": key, **value} for key, value in GRAPH_DETAILS.items()
                ],
            }
        )

        return render(request, "Reports/reports_landing.html", context=context)


class ReportDownloadView(ManagerRequiredView):
    """Download a PDF report; the options arrive as query parameters."""

    def get(self, request: HttpRequest) -> HttpResponse:
        """Download a PDF file of a report."""
        report_type = request.GET.get("report_type") or "brief"
        selected_graphs = {
            key: request.GET.get(key) == "on" for key in GRAPH_DETAILS.keys()
        }

        try:
            if report_type == "full":
                d = ReportPDFService.pdf_builder(versions=True, brief=False)
            else:
                d = ReportPDFService.pdf_builder(
                    versions=True, brief=True, selected_graphs=selected_graphs
                )
        except ValueError as e:
            response = HttpResponse(
                "Error building report: it is possible marking is incomplete?\n"
                f"Error msg: {e}",
                content_type="text/plain",
            )
            return response

        response = HttpResponse(d["bytes"], content_type="application/pdf")
        response["Content-Disposition"] = f"attachment; filename={d['filename']}"

        return response
