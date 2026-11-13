# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2022-2023 Edith Coates
# Copyright (C) 2023-2025 Colin B. Macdonald
# Copyright (C) 2023 Andrew Rechnitzer
# Copyright (C) 2023 Julian Lapenna
# Copyright (C) 2023 Natalie Balashov

"""Services for data related to specific marking tasks."""

from django.core.exceptions import ObjectDoesNotExist

from ..models import MarkingTask


def get_latest_task(
    paper_number: int, question_idx: int, *, question_version: int | None = None
) -> MarkingTask:
    """Get a marking task from its paper number and question index, and optionally version.

    No locks are held or atomic operations made, nor select for update:
    this is a low-level routine.  Apply whatever safeguards you need in
    the caller.

    We prefetch the ``assigned_user`` fields as some callers want that.

    Args:
        paper_number: which paper.
        question_idx: which question, by 1-based question index.

    Keyword Args:
        question_version: which version, or None/omit to ignore versions.

    Returns:
        The MarkingTask object.

    Raises:
        ObjectDoesNotExist: no such marking task, either b/c the paper
            does not exist or the question does not exist for that paper.
        ValueError: that paper/question pair does exist but not with the
            specified version.
    """
    r = (
        MarkingTask.objects.filter(
            paper__paper_number=paper_number, question_index=question_idx
        )
        .prefetch_related("assigned_user")
        .order_by("-time", "-pk")
        .first()
    )
    if r is None:
        raise ObjectDoesNotExist(
            f"Task for paper number {paper_number}"
            f" question index {question_idx} does not exist"
        )
    if question_version is not None:
        if r.question_version != question_version:
            raise ValueError(
                f"Task for paper {paper_number} question index {question_idx} "
                f"exists with version {r.question_version} not {question_version}."
                "  You're likely asking for the wrong version."
            )
    return r


def get_latest_task_for_update(
    paper_number: int, question_idx: int, *, question_version: int | None = None
) -> MarkingTask:
    """Get the latest marking task, locking the row for update.

    Like :func:`get_latest_task`, but acquires a row lock
    (``select_for_update``) so the caller can safely inspect or modify the
    task without racing against another transaction.

    The caller must be inside an atomic block (``@transaction.atomic`` or
    ``atomic()``); otherwise ``select_for_update`` has no effect and raises
    ``TransactionManagementError``.

    We prefetch the ``assigned_user`` fields as some callers want that.

    Args:
        paper_number: which paper.
        question_idx: which question, by 1-based question index.

    Keyword Args:
        question_version: which version, or None/omit to ignore versions.

    Returns:
        The MarkingTask object, locked.

    Raises:
        ObjectDoesNotExist: no such marking task, either b/c the paper
            does not exist or the question does not exist for that paper.
        ValueError: that paper/question pair does exist but not with the
            specified version.
    """
    r = (
        MarkingTask.objects.select_for_update()
        .filter(
            paper__paper_number=paper_number, question_index=question_idx
        )
        .prefetch_related("assigned_user")
        .order_by("-time", "-pk")
        .first()
    )
    if r is None:
        raise ObjectDoesNotExist(
            f"Task for paper number {paper_number}"
            f" question index {question_idx} does not exist"
        )
    if question_version is not None:
        if r.question_version != question_version:
            raise ValueError(
                f"Task for paper {paper_number} question index {question_idx} "
                f"exists with version {r.question_version} not {question_version}."
                "  You're likely asking for the wrong version."
            )
    return r
