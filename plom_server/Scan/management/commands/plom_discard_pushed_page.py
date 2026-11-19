# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2023-2024 Andrew Rechnitzer
# Copyright (C) 2023-2024 Colin B. Macdonald
# Copyright (C) 2026 Aidan Murphy

from typing import Union

from django.core.management.base import BaseCommand, CommandError

from ...services import ManageDiscardService


class Command(BaseCommand):
    """python3 manage.py plom_discard_pushed_page (username) -f (fixedpage pk)."""

    help = (
        "Discard a pushed page. Note that at present this can only discard dnm pages."
    )

    def discard_pushed_page(
        self,
        username: str,
        *,
        fixedpage_pk: Union[int, None] = None,
        mobilepage_pk: Union[int, None] = None,
    ):
        mds = ManageDiscardService()

        try:
            ret = mds.discard_pushed_page_cmd(
                username,
                fixedpage_pk=fixedpage_pk,
                mobilepage_pk=mobilepage_pk,
            )
        except ValueError as e:
            raise CommandError(e)
        self.stdout.write(ret)

    def add_arguments(self, parser):
        parser.add_argument(
            "username", type=str, help="The user performing this operation"
        )
        grp = parser.add_mutually_exclusive_group()
        grp.add_argument(
            "-f",
            "--fixed",
            type=int,
            help="The pk of the fixedpage to be discarded",
        )
        grp.add_argument(
            "-m",
            "--mobile",
            type=int,
            help="The pk of the mobilepage to be discarded",
        )

    def handle(self, *args, **options):
        self.discard_pushed_page(
            options["username"],
            fixedpage_pk=options["fixed"],
            mobilepage_pk=options["mobile"],
        )
