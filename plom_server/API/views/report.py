# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2023-2026 Colin B. Macdonald
# Copyright (C) 2023 Edith Coates

from django.http import HttpRequest, HttpResponse
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from plom_server.Finish.services import StudentMarkService

from .utils import _error_response


# /REP/spreadsheet
class REPspreadsheet(APIView):
    """API related to spreadsheat-like data."""

    def get(self, request: HttpRequest) -> HttpResponse:
        """API to get information about all marked and ID papers, similar to the contents of Plom's `marks.csv`.

        Only managers and lead_markers can access this, others will receive a 403.

        Returns a list of dicts, with homogeneous keys, appropriate for the headers
        of a csv file, for example.
        """
        group_list = list(request.user.groups.values_list("name", flat=True))
        if not ("manager" in group_list or "lead_marker" in group_list):
            return _error_response(
                'Only "manager" and "lead_marker" users access spreadsheet data',
                status.HTTP_403_FORBIDDEN,
            )

        spreadsheet_data = StudentMarkService.get_all_marking_info()
        return Response(
            spreadsheet_data,
            status=status.HTTP_200_OK,
        )
