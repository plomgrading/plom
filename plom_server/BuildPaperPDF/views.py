# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2022-2023 Edith Coates
# Copyright (C) 2022 Brennen Chiu
# Copyright (C) 2023-2024 Andrew Rechnitzer
# Copyright (C) 2023-2026 Colin B. Macdonald
# Copyright (C) 2024 Aden Chan
# Copyright (C) 2024 Aidan Murphy

from typing import Any
from io import BytesIO

from django.shortcuts import render
from django.template.loader import render_to_string

from django.http import HttpRequest, HttpResponse
from django.http import FileResponse, StreamingHttpResponse, Http404
from django_htmx.http import HttpResponseClientRedirect
from django.urls import reverse

from django.contrib import messages

from plom_server.Base.base_group_views import ManagerRequiredView
from plom_server.Papers.services import SpecificationService, PaperInfoService
from .services import BuildPapersService

from plom.common.exceptions import PlomDependencyConflict


def _task_context_and_status() -> tuple[dict[str, Any], int]:
    db_initialised = PaperInfoService.is_paper_database_populated()
    bps = BuildPapersService()
    n_complete = bps.get_n_complete_tasks()
    n_papers = bps.get_n_papers()
    # Note: task_context could be longer if we include obsoletes
    task_context = bps.get_task_context()
    # task_context = bps.get_task_context(include_obsolete=True)

    if not db_initialised:
        msg = "Nothing to build; have you initialised the database?"
    elif n_papers == 0:
        msg = f"There are {n_papers} papers to be built (none triggered)."
    else:
        _percent = n_complete / n_papers * 100
        msg = f"Progress: {n_complete} papers of {n_papers} built ({_percent:.0f}%)"

    zip_enabled = False
    if db_initialised and n_complete == n_papers:
        zip_enabled = True

    status = 200
    if n_complete == n_papers:
        status = 286

    n_running = bps.get_n_tasks_started_but_not_complete()
    poll = n_running > 0

    d = {
        "tasks": task_context,
        "pdf_errors": bps.are_there_errors(),
        "message": msg,
        "zip_enabled": zip_enabled,
        "poll": poll,
        "db_initialised": db_initialised,
        "papers_built": n_complete > 0,
    }
    return d, status


class BuildPaperPDFs(ManagerRequiredView):
    """View of the main landing page for building PDF files of the papers."""

    def get(self, request: HttpRequest) -> HttpResponse:
        """Render the main landing page for building PDF files of the papers."""
        # Here we build an initial version of the table, which is likely to be updated
        # later via various HTMX or other refresh calls.

        context, _ = _task_context_and_status()
        table_fragment = render_to_string(
            "BuildPaperPDF/fragments/pdf_table.html",
            context,
            request=request,
        )

        context = self.build_context()
        context.update(
            {
                "pdf_table": table_fragment,
            }
        )
        return render(request, "BuildPaperPDF/build_paper_pdfs.html", context)


class UpdatePDFTable(ManagerRequiredView):
    """View to get an updated pdf-building-progress table."""

    def get(self, request: HttpRequest) -> HttpResponse:
        """Render a table of the built PDF files."""
        context = self.build_context()
        d, status = _task_context_and_status()
        context.update(d)
        return render(
            request, "BuildPaperPDF/fragments/pdf_table.html", context, status=status
        )


class GetPDFFile(ManagerRequiredView):
    def get(self, request: HttpRequest, paper_number: int) -> HttpResponse:
        try:
            pdf_filename, pdf_bytes = (
                BuildPapersService.get_paper_recommended_name_and_bytes(paper_number)
            )
        except ValueError:
            # TODO: Issue #3157 why do we need this?  Can we just 404?
            return render(request, "BuildPaperPDF/cannot_find_pdf.html")

        return FileResponse(
            BytesIO(pdf_bytes), filename=pdf_filename, content_type="application/pdf"
        )


class GetStreamingZipOfPDFs(ManagerRequiredView):
    """Get the generated papers as PDFs in one zip file."""

    # using zipfly python package.  see django example here
    # https://github.com/sandes/zipfly/blob/master/examples/streaming_django.py
    def get(self, request: HttpRequest) -> HttpResponse:
        short_name = SpecificationService.get_short_name_slug()
        try:
            zgen = BuildPapersService.get_zipfly_generator(short_name)
        except ValueError as e:
            raise Http404(e)
        response = StreamingHttpResponse(zgen, content_type="application/octet-stream")
        response["Content-Disposition"] = f"attachment; filename={short_name}.zip"
        return response


class StartAllPDFs(ManagerRequiredView):
    """View to start building all PDF files."""

    def post(self, request: HttpRequest) -> HttpResponse:
        """Posting here starts building all PDF files."""
        try:
            BuildPapersService.send_all_tasks()
        except PlomDependencyConflict as err:
            messages.add_message(request, messages.ERROR, f"{err}")
            return HttpResponseClientRedirect(reverse("prep_conflict"))

        context = self.build_context()
        d, status = _task_context_and_status()
        context.update(d)
        return render(
            request, "BuildPaperPDF/fragments/pdf_table.html", context, status=status
        )


class StartOnePDF(ManagerRequiredView):
    """View to start building one PDF file."""

    def post(self, request: HttpRequest, paper_number: int) -> HttpResponse:
        """Posting here starts building one PDF file."""
        try:
            BuildPapersService().send_single_task(paper_number)
        except PlomDependencyConflict as err:
            messages.add_message(request, messages.ERROR, f"{err}")
            return HttpResponseClientRedirect(reverse("prep_conflict"))

        context = self.build_context()
        d, status = _task_context_and_status()
        context.update(d)
        return render(
            request, "BuildPaperPDF/fragments/pdf_table.html", context, status=status
        )


class CancelAllPDFs(ManagerRequiredView):
    """View to (try) to cancel building all the PDF files."""

    def post(self, request: HttpRequest) -> HttpResponse:
        """Posting here tries to cancel any queued PDF file builds."""
        BuildPapersService().try_to_cancel_all_queued_tasks()

        context = self.build_context()
        d, status = _task_context_and_status()
        context.update(d)
        return render(
            request, "BuildPaperPDF/fragments/pdf_table.html", context, status=status
        )


class RetryAllPDF(ManagerRequiredView):
    def post(self, request: HttpRequest) -> HttpResponse:
        try:
            BuildPapersService().retry_all_task()
        except PlomDependencyConflict as err:
            messages.add_message(request, messages.ERROR, f"{err}")
            return HttpResponseClientRedirect(reverse("prep_conflict"))

        context = self.build_context()
        d, status = _task_context_and_status()
        context.update(d)
        return render(
            request, "BuildPaperPDF/fragments/pdf_table.html", context, status=status
        )


class DeleteAllPDFs(ManagerRequiredView):
    """View to delete all the built PDF files."""

    def post(self, request: HttpRequest) -> HttpResponse:
        """Posting here deletes all built PDF files."""
        try:
            BuildPapersService().reset_all_tasks()
        except PlomDependencyConflict as err:
            messages.add_message(request, messages.ERROR, f"{err}")
            return HttpResponseClientRedirect(reverse("prep_conflict"))

        return HttpResponseClientRedirect(reverse("paperPDFs_landing"))
