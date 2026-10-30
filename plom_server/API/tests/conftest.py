# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025 Bryan Tanady
# Copyright (C) 2025 Colin B. Macdonald
# Copyright (C) 2026 Aidan Murphy

"""conftest.py is a default configuration file for Pytest.

We use it to define resources that are shared across API testcases.
"""

import os
from typing import Any

import django
import pytest
from rest_framework.test import APIClient

from plom_server.Authentication.services import AuthService
from plom_server.Base.models import User

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "plom_server.settings")
django.setup()


# #4319 these fixtures should minimally emulate a client. Assessment-based database
# config should be handled by testing utils:
# from plom_server.TestingSupport.utils import config_test


@pytest.fixture
def api_client() -> APIClient:
    """Represents a non-authenticated client.

    Returns:
        A non-authenticated APIClient.
    """
    return APIClient()


@pytest.fixture
def user(db):
    """Creates and returns a fresh Django user that is a "marker".

    Args:
        db: pytest-django fixture that provides database access.

    Returns:
        A new User instance saved to the test database.
    """
    AuthService.create_groups()
    username, __ = AuthService.create_user_and_add_to_group("alice", "marker")
    return User.objects.get(username=username)


@pytest.fixture
def auth_client(api_client: APIClient, user: User) -> APIClient:
    """Represents an authenticated client.

    Args:
        api_client: a non-authenticated APIClient.
        user: django app user.

    Returns:
        An authenticated APIClient.
    """
    api_client.force_authenticate(user=user)
    return api_client


@pytest.fixture
def minimum_client_setup(
    db, api_client: APIClient, auth_client: APIClient
) -> dict[str, Any]:
    """This setup minimum environment for testing.

    Returns:
        A dict with these keys: [non_auth_client, auth_client, paper]
    """
    return {"non_auth_client": api_client, "auth_client": auth_client}
