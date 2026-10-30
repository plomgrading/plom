# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2022-2023 Edith Coates
# Copyright (C) 2023-2026 Colin B. Macdonald
# Copyright (C) 2023-2025 Andrew Rechnitzer
# Copyright (C) 2023 Julian Lapenna
# Copyright (C) 2023 Natalie Balashov
# Copyright (C) 2024 Aden Chan
# Copyright (C) 2024 Aidan Murphy

"""Services for annotations and annotation images."""

import pathlib
from math import isclose
from typing import Any

from django.db import transaction
from django.core.files.uploadedfile import InMemoryUploadedFile

from plom.common.exceptions import PlomConflict, PlomInconsistentRubric
from plom.common.rubric_utils import compute_score
from plom_server.Papers.services.SpecificationService import get_question_max_mark
from plom_server.Rubrics.models import Rubric
from plom_server.Rubrics.services import _list_of_rubrics_to_dict_of_dict
from ..models import Annotation, AnnotationImage, MarkingTask


@transaction.atomic
def create_new_annotation_in_database(
    task: MarkingTask,
    score: float,
    time: int,
    annot_img_md5sum: str,
    annot_img_file: InMemoryUploadedFile,
    rubric_list: list[tuple[int, int | None]],
    *,
    user_agent: str = "",
    user_agent_version: str = "",
    user_agent_data: dict[str, Any] = {},
    require_latest_rubrics: bool = True,
    mark_task_complete: bool = False,
) -> Annotation:
    """Save an annotation.

    Args:
        task: the relevant MarkingTask. Assumes that task.assigned_user is
            the user who submitted this annotation.
            *Caution*: this task is also modified; you should probably
            have called `select_for_update` on it.
        score: the points awarded in the annotation.
        time: the amount of time it took to mark the question.
        annot_img_md5sum: the annotation image's hash.
        annot_img_file: the annotation image file in memory.
            The filename including extension is taken from this.
        rubric_list: a list of Rubrics used.

    Keyword Args:
        user_agent: the client software.
        user_agent_version: version of the client software.
        user_agent_data: whatever the client sent, something like svg.
        require_latest_rubrics: if True (the default), we check if the
            rubrics in-use are (a) the latest and (b) published and
            fail if those conditions are not satisfied.
        mark_task_complete: if True, also set the task's status to
            ``COMPLETE`` as part of saving the annotation.  This is
            persisted by the same ``task.save()`` that stores the new
            latest_annotation link, so it does not add an extra write.
            Only ``mark_task`` passes this; direct callers (e.g. tests
            that append multiple revisions to a task) leave it False so
            the task's status is preserved.

    Returns:
        A reference to the new Annotation object, but there are various
        side effects noted above.

    Raises:
        ValueError: unsupported type of image, based on extension.
        KeyError: uses non-existent rubrics.
        PlomConflict: uses the non-latest or unpublished rubrics.
        PlomInconsistentRubric: if a rubric used belongs to another question
    """
    annotation_image = _add_new_annotation_image_to_database(
        annot_img_md5sum,
        annot_img_file,
    )
    # implementation details abstracted for testing purposes
    return _create_new_annotation_in_database(
        task,
        score,
        time,
        annotation_image,
        rubric_list,
        user_agent=user_agent,
        user_agent_version=user_agent_version,
        user_agent_data=user_agent_data,
        require_latest_rubrics=require_latest_rubrics,
        mark_task_complete=mark_task_complete,
    )


def _create_new_annotation_in_database(
    task: MarkingTask,
    score: float,
    time: int,
    annotation_image: AnnotationImage,
    rid_rev_pairs: list[tuple[int, int | None]],
    *,
    user_agent: str = "",
    user_agent_version: str = "",
    user_agent_data: dict[str, Any] = {},
    require_latest_rubrics: bool = True,
    mark_task_complete: bool = False,
) -> Annotation:

    # first check the rubric use is consistent and valid
    _validate_rubric_use_and_score(task.question_index, score, rid_rev_pairs)
    # at this point no exceptions raised, so go ahead and wire things up.

    if task.latest_annotation:
        last_annotation_edition = task.latest_annotation.edition
        old_time = task.latest_annotation.marking_time
    else:  # there was no previous annotation
        last_annotation_edition = 0
        old_time = 0

    new_annotation = Annotation(
        edition=last_annotation_edition + 1,
        score=score,
        image=annotation_image,
        marking_time=time,
        marking_delta_time=time - old_time,
        task=task,
        user=task.assigned_user,
        user_agent=user_agent,
        user_agent_version=user_agent_version,
        user_agent_data=user_agent_data,
    )
    new_annotation.save()
    _add_annotation_to_rubrics(new_annotation, [r for r, __ in rid_rev_pairs])

    # caution: we are writing to an object given as an input
    task.latest_annotation = new_annotation
    if mark_task_complete:
        task.status = MarkingTask.COMPLETE
    task.save()

    return new_annotation


def _validate_rubric_use_and_score(
    question_index: int,
    client_score: float,
    rid_rev_pairs: list[tuple[int, int | None]],
    *,
    tolerance: float = 1e-9,
    require_latest_rubrics: bool = True,
):
    """Run simple validation checks on the rubric meta-data uploaded by client.

    Check that each rubric used is the latest revision and is published.
    Also recompute the score of the annotation (from those rubrics) and
    confirm that it matches the score uploaded by the client. Also
    check that each rubric used belongs to the question.

    Args:
        question_index: the question index that the annotation belongs to.
        client_score: the score for the annotation uploaded by the client.
        rid_rev_pairs: a list of the rubrics and their revisions.  If a
            revision is ``None``, skip the check.

    Keyword Args:
        tolerance: the max floating point error to allow when comparing the
            score uploaded by the client to the score computed by the server.
        require_latest_rubrics: when set true, the function checks that
            the rubrics used are the latest revisions and also published.

    Raises:
        PlomConflict: if an older or unpublished rubric is used
        PlomConflict: if client-reported score does not match score computed
            by server.
        PlomInconsistentRubric: if rubric used belongs to another question
        KeyError: one or more non-existent rubrics where used.
    """
    question_max_mark = get_question_max_mark(question_index)
    rids = list(set([rid for rid, rev in rid_rev_pairs]))  # remove repeats
    # dict of rid to rubric data
    # only get the latest edit of each rid.
    rubric_data = _list_of_rubrics_to_dict_of_dict(
        [r for r in Rubric.objects.filter(rid__in=rids, latest=True)]
    )
    # check if any rid is not in the rubric-data
    # that is - any unknown rids being used.
    for rid in rids:
        if rid not in rubric_data:
            raise KeyError(
                "Unexpectedly, some non-existent Rubrics were used.  "
                f"Please report the following rid: {rid}"
            )
    # check each rubric belongs to this question
    for rid, rub in rubric_data.items():
        if rub["question_index"] != question_index:
            raise PlomInconsistentRubric(
                f"rubric rid {rid} does not belong to question index {question_index}."
            )
    # check we are using latest rev of each rubric and they are published
    if require_latest_rubrics:
        for rid, rev in rid_rev_pairs:
            if not rubric_data[rid]["published"]:
                raise PlomConflict(
                    f"rubric rid {rid} is not currently published.  "
                    "Someone has taken it offline, possibly for editing.  "
                    "Try again later, ask your marking team, "
                    "or use a different rubric."
                )
            if rev is not None and rubric_data[rid]["revision"] != rev:
                raise PlomConflict(
                    f"rubric rid {rid} revision {rev} is not the latest revision: "
                    "refresh your rubrics and try again"
                )
    # Check client-computed score against server-computed score
    used_rubric_list = [rubric_data[rid] for rid, _ in rid_rev_pairs]
    # recompute score on server
    server_score = compute_score(used_rubric_list, question_max_mark)
    if server_score is None:
        raise PlomInconsistentRubric(
            "Server computed score is None - were any mark-changing rubrics used?"
        )

    if not isclose(client_score, server_score, abs_tol=tolerance):
        raise PlomConflict(
            f"Conflict between score computed by client, {client_score}, and score recomputed by server, {server_score}"
        )


def _add_annotation_to_rubrics(annotation: Annotation, rids: list[int]) -> None:
    """Add a relation to this annotation for every rubric that this annotation uses."""
    rubric_data = {r.rid: r for r in Rubric.objects.filter(rid__in=rids, latest=True)}
    # now attach the annotation to each used rubric
    # with multiplicity - so iterate over list.
    for rid in rids:
        rubric_data[rid].annotations.add(annotation)


def _add_new_annotation_image_to_database(
    md5sum: str, annot_img: InMemoryUploadedFile
) -> AnnotationImage:
    """Save an annotation image to disk and the database.

    Args:
        md5sum: the annotation image's hash.
        annot_img: the annotation image file.
            The filename including extension is taken from this.

    Returns:
        Reference to the database object.

    Raises:
        VaueError: unsupported type of image, based on extension.
    """
    imgtype = pathlib.Path(annot_img.name).suffix.casefold()
    if imgtype not in (".png", ".jpg", ".jpeg"):
        raise ValueError(
            f"Unsupported image type: expected png or jpeg, got '{imgtype}'"
        )
    img = AnnotationImage.objects.create(hash=md5sum, image=annot_img)
    return img
