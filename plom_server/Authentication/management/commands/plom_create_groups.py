# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2022 Brennen Chiu
# Copyright (C) 2022 Edith Coates
# Copyright (C) 2023 Andrew Rechnitzer
# Copyright (C) 2023-2025 Colin B. Macdonald
# Copyright (C) 2026 Aidan Murphy

import logging

from django.core.management.base import BaseCommand

from plom_server.Authentication.services import AuthService

log = logging.getLogger(__name__)


class Command(BaseCommand):
    """Create the user groups.

    This is the command for "python manage.py plom_create_groups".
    It creates the groups needed for Plom to work.

    Any existing superusers will be automatically added to the admin
    group (but you can add others later).

    Idempotent - can be run multiple times without raising errors.
    """

    def handle(self, *args, **options):
        [added, already] = AuthService.create_groups()
        for group in already:
            log.warning(f'Group "{group}" already exists')
        for group in added:
            log.info(f'Group "{group}" has been added')
        [added, already] = AuthService.ensure_superusers_in_admin_group()
        admin = "admin"
        for u in already:
            log.warning(f'Superuser "{u}" is already in the "{admin}" group')
        for u in added:
            log.info(f'Added superuser "{u}" to the "{admin}" group')
