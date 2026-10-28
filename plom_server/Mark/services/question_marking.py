# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2023 Edith Coates
# Copyright (C) 2023 Julian Lapenna
# Copyright (C) 2023-2026 Colin B. Macdonald
# Copyright (C) 2023 Andrew Rechnitzer
# Copyright (C) 2024 Bryan Tanady

from typing import Any

from django.core.exceptions import ObjectDoesNotExist
from django.core.files.uploadedfile import InMemoryUploadedFile
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Count, Q

from plom.common.misc_utils import unpack_task_code
from plom.common.exceptions import (
    PlomConflict,
    PlomTaskDeletedError,
    PlomTaskChangedError,
    PlomQuotaLimitExceeded,
)

from ..models import MarkingTask
from . import mark_task
from . import create_new_annotation_in_database
from .marking_task_service import MarkingTaskService


class QuestionMarkingService:
    """Handles the workflow of markers grading individual tasks.

    Takes care of handing out tasks and accepting marks:
        1. Marker makes a request for a new task to grade
        2. Server returns the best available task based on
            status and priority
        3. Marker makes a request to be assigned to that task
        4. Server double-checks if the task is available:
            - the status must be TO_DO
            - there must not be a user already assigned to the task
            and if so, assigns the user to the task.
        5. Marker annotates page-images and sends the annotations and
            mark to the server
        6. Server double-checks that the marker is still allowed to
            mark the task:
            - if the manager has assigned the task to someone else,
                the server rejects the annotations + mark
            - also, if the task's status has been changed to out-of-date,
                the server rejects the request
        7. Server saves mark, annotation data, and annotation image
        8. Return to step 5 - Marker is free to keep sending new marks for the task.
    """

    @staticmethod
    @transaction.atomic
    def get_first_available_task(
        *,
        question_idx: int | None = None,
        version: int | None = None,
        user: User | None = None,
        min_paper_num: int | None = None,
        max_paper_num: int | None = None,
        all_tags: list[str] = [],
        prefer_tags: list[str] = [],
        exclude_tagged_for_others: bool = True,
    ) -> MarkingTask | None:
        """Return the first marking task with a 'todo' status, sorted by `marking_priority`.

        If ``question`` and/or ``version``, restrict tasks appropriately.

        If ``min_paper_num`` and/or ``max_paper_num`` are set, paper numbers in this
        range (including end points) are required.

        The results are sorted by priority.
        If the priority is the same, defer to paper number and then question index.

        Keyword Args:
            question_idx: optional question index for the task.
            version: optional question version for the task.
            user: reference to a user instance, used to filter out
                tasks that are tagged for someone else.
            min_paper_num: optional minimum paper number of the task.
            max_paper_num: optional maximum paper number of the task.
            all_tags: a task must match all of these strings.
            prefer_tags: tasks are chosen preferentially by how many of
                these strings match the task's tags.
            exclude_tagged_for_others: don't return papers that are
                tagged for users other than the one in ``user``,
                true by default.  Note if a username is explicitly
                listed in ``tags`` that takes precedence.

        Returns:
            A reference to the first available task, or
            `None` if no such task exists.  The task contains
            a field ``num_prefer_tags_match`` which records
            how many of the preferred tags it matched.
        """
        available = MarkingTask.objects.filter(status=MarkingTask.TO_DO)

        if question_idx is not None:
            available = available.filter(question_index=question_idx)

        if version is not None:
            available = available.filter(question_version=version)

        if min_paper_num is not None:
            available = available.filter(paper__paper_number__gte=min_paper_num)

        if max_paper_num is not None:
            available = available.filter(paper__paper_number__lte=max_paper_num)

        # Count matches in prefer_tags and all_tags
        # Notes:
        #   * `distinct=True` (defensive): without it, the separate
        #     tag-table joins might multiply and inflate the counts.
        #     (not observed in practice).
        #   * `annotate` adds the fields to the returned value, see also
        #     `alias` if that is undesirable.
        available = available.annotate(
            num_prefer_tags_match=Count(
                "markingtasktag",
                filter=Q(markingtasktag__text__in=prefer_tags),
                distinct=True,
            )
        )
        if all_tags:
            available = available.annotate(
                num_required_tags_match=Count(
                    "markingtasktag",
                    filter=Q(markingtasktag__text__in=all_tags),
                    distinct=True,
                )
            )
            available = available.filter(num_required_tags_match__gte=len(all_tags))

        if exclude_tagged_for_others:
            users = User.objects.values_list("username", flat=True)
            other_user_tags = [f"@{u}" for u in users if u != user]
            # anything explicitly in tags should not be filtered here
            other_user_tags = [x for x in other_user_tags if x not in prefer_tags]
            other_user_tags = [x for x in other_user_tags if x not in all_tags]
            available = available.exclude(markingtasktag__text__in=other_user_tags)

        available = available.order_by(
            "-num_prefer_tags_match",
            "-marking_priority",
            "paper__paper_number",
            "question_index",
        )
        # Potentially useful for debugging:
        # print(available.query())
        # print(available.explain())
        return available.first()

    @staticmethod
    def _user_can_update_task(user: User, task: MarkingTask) -> bool:
        """Return true if a user is allowed to update a certain task, false otherwise.

        TODO: what if its not the latest task?
        """
        if task.assigned_user and task.assigned_user != user:
            return False

        if task.status not in (MarkingTask.OUT, MarkingTask.COMPLETE):
            return False

        return True

    # @staticmethod
    # def user_can_update_task_code(user: User, code: str) -> bool:
    #     """Return true if a user is allowed to update a certain task, false otherwise.
    #
    #     TODO: should be possible to remove the "assigned user" and "status" fields
    #     and infer both from querying ClaimTask and MarkAction instances.
    #
    #     Args:
    #         user: reference to a User instance.
    #         code: task code.
    #     """
    #     the_task = self.get_task_from_code(code)
    #     return _user_can_update_task(user, the_task)

    @classmethod
    @transaction.atomic
    def mark_task(
        cls,
        code: str,
        *,
        user: User,
        score: float,
        marking_time: float,
        integrity_check: int,
        annotation_image: InMemoryUploadedFile,
        annotation_image_md5sum: str,
        rubric_list: list[tuple[int, int | None]],
        user_agent: str = "",
        user_agent_version: str = "",
        user_agent_data: dict[str, Any],
        require_latest_rubrics: bool = True,
    ) -> None:
        """Accept a marker's annotation and grade for a task, store them in the database.

        Args:
            code: a string like "0123g4".

        Keyword Args:
            user: which user.
            score: the score to be assigned.
            marking_time: TODO: document whether cumulative or not?
            integrity_check: integer thing, safety feature, details long forgotten.
            annotation_image: the rendered bitmap of the annotations.
                This is generally the user_agent_data rendered on top of the
                underlying images.  Its the image that should be shown back
                to users.
            annotation_image_md5sum: the md5sum of the annotated image.
            rubric_list: a list of the rubrics used in these annotations.
            user_agent: the client software.
            user_agent_version: version of the client software.
            user_agent_data: whatever the client sent, something like svg.
            require_latest_rubrics: TODO.

        Raises:
            ValueError: anything related to a poorly formed bad request,
                such as invalid code, or wrong image format.
            PlomTaskChangedError: not the assigned user.
            PlomTaskDeletedError: task isn't there anymore, either you asked
                for garbage or something has changed on the server.
            PlomConflict: fails "integrity check": client is trying
                to submit to an out-of-date task.
                Or client is trying submit out-of-date rubrics when
                ``require_latest_rubrics`` is True.
        """
        papernum, question_idx = unpack_task_code(code)

        # Lock the latest task for this paper/question and validate everything
        # against the locked row.  The client's `integrity_check` tells us which
        # generation they were working against; if it no longer matches the
        # latest, their submission is stale and we reject it with a conflict.
        try:
            task = mark_task.get_latest_task_for_update(
                papernum, question_idx
            )
        except ObjectDoesNotExist as e:
            raise PlomTaskDeletedError(f"{str(e)}: perhaps something was deleted?")

        old_pk = integrity_check
        if old_pk != task.pk:
            raise PlomConflict(
                f'Integrity failed: trying to modify "{old_pk}"'
                f' but current server task is "{task.pk}"'
            )

        if not cls._user_can_update_task(user, task):
            raise PlomTaskChangedError(
                "User cannot create annotations for this task:"
                " perhaps task has been reassigned"
            )

        tag_marked_during_quota = "during_quota"

        # Check if the user has quota limits
        from plom_server.Progress.services import UserInfoService

        progress = UserInfoService.get_user_progress(username=user.username)
        if progress["user_has_quota_limit"]:
            if progress["user_tasks_marked"] < progress["user_quota_limit"] or (
                task.status == MarkingTask.COMPLETE
            ):
                MarkingTaskService().create_tag_and_attach_to_task(
                    user=user,
                    task_pk=task.pk,
                    tag_text=tag_marked_during_quota,
                )
            else:
                raise PlomQuotaLimitExceeded(
                    "You have reached your task limit."
                    " Contact your instructor to mark more tasks."
                )

        # Mark the task complete before handing it to the helper below: the
        # helper performs `task.save()` itself, which will persist both the
        # latest_annotation link and the status.  Setting the status here (as
        # opposed to after) avoids a second full-row write.  This method is
        # atomic, so if anything below raises, the status change is rolled back.
        task.status = MarkingTask.COMPLETE
        # Various work in creating the new Annotation object: linking it to the
        # associated Rubrics and managing the task's latest annotation link.
        create_new_annotation_in_database(
            task,
            score,
            marking_time,
            annotation_image_md5sum,
            annotation_image,
            rubric_list,
            user_agent=user_agent,
            user_agent_version=user_agent_version,
            user_agent_data=user_agent_data,
            require_latest_rubrics=require_latest_rubrics,
        )
        # Note the helper function above also performs `task.save`; it persists
        # the COMPLETE status set just before the call.

        if require_latest_rubrics:
            # strip any "rubric_changed" tags
            try:
                MarkingTaskService().remove_tag_text_from_task_code(
                    "rubric_changed", task.code
                )
            except ValueError:
                pass
