# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Aidan Murphy
# Copyright (C) 2026 Colin B. Macdonald

from typing import Any

from plom_server.ML.services.client import PlomDigitServiceClient, PlomDigitServiceError
from plom_server.QuestionClustering.services.mcq_checkbox_ml import (
    MCQCheckboxMLClient,
    MCQCheckboxMLServiceError,
)
from django.conf import settings


def check_digit_service_readiness() -> None | str:
    """Check the digit service for readiness.

    Returns:
        None if the service is ready, otherwise a message from the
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
    return None


def check_mcq_service_readiness() -> None | str:
    """Check the mcq service for readiness.

    Returns:
        None if the service is ready, otherwise a message from the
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
    return None


def get_external_service_map() -> dict[str, dict[str, Any]]:
    """A generic map to show status of external services."""
    return {
        # note: don't actually call the functions here.
        # Readiness needs to be checked as needed so the main
        # Plom server doesn't timeout.
        "digit_service": {
            "func": check_digit_service_readiness,
            "pretty_name": "Digit Recognition Service",
        },
        "mcq_service": {
            "func": check_mcq_service_readiness,
            "pretty_name": "Multiple Choice Question Checkbox Service",
        },
    }
