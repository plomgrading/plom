# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2022-2024 Andrew Rechnitzer
# Copyright (C) 2022-2023 Edith Coates
# Copyright (C) 2024-2026 Colin B. Macdonald

from django.core.exceptions import ObjectDoesNotExist
from django.http import HttpResponse, HttpRequest
from django.shortcuts import render
from django.urls import reverse
from django.utils.text import slugify
from django_htmx.http import HttpResponseClientRefresh, HttpResponseClientRedirect

from django.contrib import messages

from plom.common.exceptions import PlomDependencyConflict

from plom_server.Base.base_group_views import ManagerRequiredView
from plom_server.BuildPaperPDF.services import BuildPapersService
from plom_server.Papers.services import (
    SpecificationService,
    PaperCreatorService,
    PaperInfoService,
)
from ..services import (
    SourceService,
    StagingStudentService,
    PapersPrinted,
)


class PreparationLandingView(ManagerRequiredView):
    def build_context(self):
        context = super().build_context()
        _context = {
            "num_uploaded_source_versions": SourceService.how_many_source_versions_uploaded(),
            "all_sources_uploaded": SourceService.are_all_sources_uploaded(),
            "student_list_present": StagingStudentService.are_there_students(),
            "is_db_chore_running": PaperInfoService.is_paper_database_being_updated_in_background(),
            "db_population_chore_status": PaperCreatorService.get_chore_status(),
            "is_db_populated": PaperInfoService.is_paper_database_populated(),
            "all_papers_built": BuildPapersService.are_all_papers_built(),
            "any_papers_built": BuildPapersService.are_any_papers_built(),
            "have_papers_been_printed": PapersPrinted.have_papers_been_printed(),
        }
        context.update(_context)
        try:
            spec = SpecificationService.get_the_spec()
            context.update(
                {
                    "valid_spec": True,
                    "can_upload_source_tests": True,
                    "spec_longname": spec["longName"],
                    "spec_shortname": spec["name"],
                    "slugged_spec_shortname": slugify(spec["name"]),
                    "num_versions": spec["numberOfVersions"],
                }
            )
        except ObjectDoesNotExist:
            context.update(
                {
                    "valid_spec": False,
                    "can_upload_source_tests": False,
                    "num_versions": 0,
                }
            )

        return context

    def get(self, request: HttpRequest) -> HttpResponse:
        context = self.build_context()
        return render(request, "Preparation/home.html", context)


class PreparationDependencyConflictView(ManagerRequiredView):
    """This view is used to display a preparation dependency conflict error message to users."""

    def get(self, request: HttpRequest) -> HttpResponse:
        context = self.build_context()
        reasons = []
        for msg in messages.get_messages(request):
            reasons.append(f"{msg}")

        context.update({"reasons": reasons})
        return render(request, "Preparation/dependency_conflict.html", context)


class PreparationFinishedView(ManagerRequiredView):
    """Toggle the PapersPrint state. When True, bundles are allowed to be pushed to the server."""

    def get(self, request: HttpRequest) -> HttpResponse:
        from ..services.preparation_dependency_service import can_unset_papers_printed

        context = {
            "have_papers_been_printed": PapersPrinted.have_papers_been_printed(),
            "can_unset_papers_printed": can_unset_papers_printed,
        }
        return render(request, "Preparation/papers_printed_manage.html", context)

    def post(self, request):
        current_setting = PapersPrinted.have_papers_been_printed()
        try:
            PapersPrinted.set_papers_printed(not current_setting)
            return HttpResponseClientRefresh()
        except PlomDependencyConflict as err:
            messages.add_message(request, messages.ERROR, f"{err}")
            return HttpResponseClientRedirect(reverse("prep_conflict"))
