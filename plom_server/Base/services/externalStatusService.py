# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Aidan Murphy

from plom_server.ML.services.client import PlomDigitServiceClient, PlomDigitServiceError
from plom_server.QuestionClustering.services.mcq_checkbox_ml import (
    MCQCheckboxMLClient,
    MCQCheckboxMLServiceError,
)
from django.conf import settings


def check_digit_service_readiness() -> None | str:
    """Check the digit service for readiness.

    Returns:
        Nothing if the service is ready, otherwise a message from the
        service (hopefully describing the issue).
    """
    try:
        PlomDigitServiceClient(
            settings.PLOM_ML_SERVICE_URL,
            token=settings.PLOM_ML_SERVICE_TOKEN,
            timeout=settings.PLOM_ML_SERVICE_TIMEOUT,
        ).check_ready()
    except PlomDigitServiceError as e:
        return str(e)


def check_mcq_service_readiness() -> None | str:
    """Check the mcq service for readiness.

    Returns:
        Nothing if the service is ready, otherwise a message from the
        service (hopefully describing the issue).
    """
    try:
        MCQCheckboxMLClient(
            settings.PLOM_ML_SERVICE_URL,
            token=settings.PLOM_ML_SERVICE_TOKEN,
            timeout=settings.PLOM_ML_SERVICE_TIMEOUT,
        ).check_ready()
    except MCQCheckboxMLServiceError as e:
        return str(e)
