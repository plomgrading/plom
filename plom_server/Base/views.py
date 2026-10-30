# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2024-2026 Colin B. Macdonald
# Copyright (C) 2024 Aden Chan
# Copyright (C) 2024 Andrew Rechnitzer
# Copyright (C) 2025 Philip D. Loewen
# Copyright (C) 2026 Aidan Murphy

from datetime import datetime, timezone
import importlib.metadata
import logging

from django.contrib import messages
from django.contrib.sites.shortcuts import get_current_site
from django.core.exceptions import ObjectDoesNotExist
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.generic import View
from django_htmx.http import HttpResponseClientRedirect
from huey.contrib.djhuey import HUEY as huey

from plom.common.exceptions import PlomDependencyConflict, PlomDatabaseCreationError
from plom_server.Authentication.services import AuthService
from plom_server.Base.base_group_views import RoleRequiredView
from plom_server.Base.services import Settings, database_service, externalStatusService
from plom_server.Papers.services import SpecificationService
from plom_server.Scan.services import ScanService

from .base_group_views import ManagerRequiredView
from .services import big_red_button

log = logging.getLogger(__name__)


class Home(RoleRequiredView):
    """The landing page for logged in users."""

    def get(self, request: HttpRequest) -> HttpResponse:
        return render(request, "base/home.html")


class TroublesAfootGenericErrorView(View):
    """View class for some kludgey error handling, hopefully not used much."""

    def get(self, request: HttpRequest, *, hint: str) -> HttpResponse:
        """Render an unexpected or semi-expected "error page" using kludges.

        We'd probably like to show a real error page, like 404 or 500.
        But for technical reasons we might not know how (yet!).
        Code calling this should be improved if possible.

        Args:
            request: the incoming request.

        Keyword Args:
            hint: a short hint about why this is happening.  Its going
                to be recovered from inside the URL so its probably
                something easy to encode like
                ``"oh-snap-x-can-be-negative"``.

        Returns:
            A rendered HTML page.
        """
        context = {"hint": hint}
        return render(request, "base/troubles_afoot.html", context)


class ExternalServiceStatusView(ManagerRequiredView):
    """View readiness of external services."""

    def get(self, request: HttpRequest, *, service_name: str) -> HttpResponse:
        """Render a fragment showing which services are ready.

        Note that this will probe each external service.

        Args:
            request: The HTTP request object.
            service_name: The internal name given to an external service.

        Returns:
            An HTTP response object.
        """
        # TODO: this should live in externalStatusService
        service_map = externalStatusService.get_external_service_map()
        context = {
            "service_error": service_map[service_name]["func"](),
            "service_name": service_map[service_name]["pretty_name"],
            # I think this is an anti-pattern :(
            "utc_timestamp": datetime.now(timezone.utc),
        }
        return render(request, "base/fragments/external_services_status.html", context)


class ServerStatusView(ManagerRequiredView):
    """View class for displaying server status."""

    def get(self, request: HttpRequest) -> HttpResponse:
        """Handles the GET request for the server status.

        Args:
            request (HttpRequest): The HTTP request object.

        Returns:
            An HTTP response object.
        """
        # importing at the top seems wasteful
        from django import __version__ as django_version
        from pymupdf import __version__ as pymupdf_version

        context = self.build_context()
        # TODO: need a service
        huey_info = {
            "name": "huey",
            "length": len(huey),
            "result_count": huey.result_count(),
            "other_info": huey.storage_kwargs,
            "pending3": huey.pending(limit=3),
        }

        # stats are behind huey._stats , can change without notice...
        # https://github.com/coleifer/huey/blob/09f28bb17cd77f537e0ee438e5f7b087a211ef3d/huey/contrib/djhuey/stats/admin.py#L54
        # otherwise can use maintainer's suggestion:
        # https://github.com/coleifer/huey/issues/488#issuecomment-1011381796
        huey_stats = getattr(huey, "_stats", None)
        if huey_stats:
            huey_info["inflight"] = huey_stats.inflight()

        all_pending_huey_tasks = huey.pending()
        huey_pending_task_counts: dict[str, int] = {}
        for t in all_pending_huey_tasks:
            huey_pending_task_counts[t.name] = (
                huey_pending_task_counts.get(t.name, 0) + 1
            )
        huey_info["pending_counts"] = huey_pending_task_counts

        # Caution: nginx might be in the way
        # server_url = f"{request.scheme}://{request.get_host()}"
        # Helper code also checks some env vars etc
        server_url = AuthService.get_base_link(
            default_host=get_current_site(request).domain
        )

        external_services_map = externalStatusService.get_external_service_map()

        context.update(
            {
                "server_url": server_url,
                "django_version": django_version,
                "huey_version": importlib.metadata.version("huey"),
                "pymupdf_version": pymupdf_version,
                "zxingcpp_version": importlib.metadata.version("zxing-cpp"),
                "huey_info": huey_info,
                "papersize": Settings.get_paper_size(),
                "papersize_pts": Settings.get_paper_size_in_pts(),
                "database_metadata": database_service.get_database_metadata(),
                "external_services_map": external_services_map,
            }
        )
        return render(request, "base/server_status.html", context)


class HueyTaskView(ManagerRequiredView):
    """Class for managing huey Tasks."""

    def delete(self, request: HttpRequest, *, task_id: str) -> HttpResponse:
        """Revoke a huey task by id."""
        huey.revoke_by_id(task_id)
        log.debug(f"Revoked task: ({task_id})")
        return HttpResponse("Success")


class HueyPendingTaskBulkView(ManagerRequiredView):
    """Class for managing pending huey tasks in bulk."""

    def delete(self, request: HttpRequest, *, task_name: str) -> HttpResponse:
        """Revoke all pending huey tasks with a given task name."""
        count = 0
        # django db objects
        # TODO: this is really slow, not sure how to fix.
        # Possibly some handlers on the signal could improve it.
        for t_obj in huey.pending():
            if t_obj.name != task_name:
                continue
            log.debug(f" attempting to revoke pending task: {t_obj.name} ({t_obj.id})")
            huey.revoke_by_id(t_obj.id)
            count += 1

        return HttpResponse(f"Revoked {count} tasks")


class ResetView(ManagerRequiredView):
    """View class for confirming the reset of a Plom instance."""

    def get(self, request: HttpRequest) -> HttpResponse:
        """Handles the GET request for the reset confirmation view."""
        context = self.build_context()
        try:
            reset_phrase = SpecificationService.get_shortname()
            have_spec = True
        except ObjectDoesNotExist:
            reset_phrase = "yes"
            have_spec = False
        have_bundles_staged = ScanService().staging_bundles_exist()
        context.update(
            {
                "have_spec": have_spec,
                "bundles_staged": have_bundles_staged,
                "reset_phrase": reset_phrase,
            }
        )
        return render(request, "base/reset.html", context=context)

    def post(self, request: HttpRequest) -> HttpResponse:
        """Handles the POST request for the reset confirmation view.

        If the "reset_phrase_box" doesn't match, return a 400.  On success
        redirect to home.  Some other errors (unexpected ones) will also
        return a 400 and an error message that the htmx-based caller can
        render.

        Called by htmx.
        """
        try:
            reset_phrase = SpecificationService.get_shortname()
        except ObjectDoesNotExist:
            reset_phrase = "yes"
        got_phrase = request.POST.get("reset_phrase_box")
        if got_phrase != reset_phrase:
            return HttpResponse(
                f'<b>Error:</b> phrase "{got_phrase}" does not match "{reset_phrase}"',
                status=400,
            )

        try:
            big_red_button.reset_assessment_preparation_database()
        except (PlomDependencyConflict, PlomDatabaseCreationError) as err:
            return HttpResponse(f"<b>Error:</b> {err}", status=400)

        messages.success(request, "Plom instance successfully wiped.")
        return HttpResponseClientRedirect(reverse("home"))
