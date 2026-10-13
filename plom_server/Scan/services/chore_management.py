# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Colin B. Macdonald

"""Functions for managing background "chores" (Huey tasks)."""

import logging

from django_huey import get_queue

from ..models import PagesToImagesChore, ManageParseQRChore

# from ..services.util import (
#     check_any_bundle_push_locked,
#     check_bundle_object_is_neither_locked_nor_pushed,
# )
# from plom.common.exceptions import PlomBundleLockedException, PlomPushCollisionException


# future translation support
def _(x: str) -> str:
    return x


log = logging.getLogger(__name__)


def revoke_chores_for_bundle(bundle_id: int) -> int:
    """Remove any chores associated with this bundle from the queue, if possible.

    If the chores have already started, this won't stop them.  If there
    is no such bundle_id, this does nothing.

    Returns:
        The number of chores we tried to revoke.  This may differ from
        the number actually revoked due to timing issues, or old stuck
        chores, etc.
    """
    queue = get_queue("chores")
    num_revoked = 0
    for x in PagesToImagesChore.objects.filter(bundle__id=bundle_id):
        if x.status in (
            x.StatusChoices.TO_DO,
            x.StatusChoices.STARTING,
            x.StatusChoices.QUEUED,
        ):
            log.debug(f"Chore {x}: revoking Huey task {x.huey_id}")
            queue.revoke_by_id(x.huey_id)
            num_revoked += 1
    for x in ManageParseQRChore.objects.filter(bundle__id=bundle_id):
        if x.status in (
            x.StatusChoices.TO_DO,
            x.StatusChoices.STARTING,
            x.StatusChoices.QUEUED,
        ):
            log.debug(f"Chore {x}: revoking Huey task {x.huey_id}")
            queue.revoke_by_id(x.huey_id)
            num_revoked += 1
    return num_revoked
