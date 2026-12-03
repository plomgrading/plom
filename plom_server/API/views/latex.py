# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2023 Colin B. Macdonald
# Copyright (C) 2026 Aidan Murphy

from django.http import HttpResponse
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from plom.textools import texFragmentToPNG
from .utils import _error_response

# Generous for a marking comment; also caps request body / TeX work.
_MAX_FRAGMENT_LENGTH = 20_000


class MlatexFragment(APIView):
    # No permission_classes: inherits DRF default IsAuthenticated.
    def post(self, request):
        try:
            fragment = request.data["fragment"]
        except KeyError:
            return _error_response(
                'post: json must contain a "fragment" string',
                status.HTTP_400_BAD_REQUEST,
            )
        if len(fragment) > _MAX_FRAGMENT_LENGTH:
            return _error_response(
                f"fragment too long (max {_MAX_FRAGMENT_LENGTH} characters)",
                status.HTTP_400_BAD_REQUEST,
            )

        try:
            valid, value = texFragmentToPNG(fragment)
        except RuntimeError:
            # TODO: but I don't think texFragmentToPNG raises this, maybe in the future
            valid = False
            value = "Sorry server does not support latex"
        if not valid:
            r = {"error": True, "tex_output": value}
            return Response(r, status=status.HTTP_406_NOT_ACCEPTABLE)
        # see, for example, why to use httpresponse here instead of DRF's Response
        # https://stackoverflow.com/questions/47192986/difference-between-response-and-httpresponse-django
        # TODO: maybe in future, we pack it uuencoded inside json, include the tex output etc
        return HttpResponse(value)
