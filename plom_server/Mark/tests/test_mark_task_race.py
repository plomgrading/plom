# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Colin B. Macdonald

import json
from contextlib import AbstractContextManager
from typing import Any, Callable
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models.query import QuerySet
from django.test import TestCase
from model_bakery import baker

from plom.common.exceptions import PlomConflict, PlomTaskChangedError
from plom_server.Papers.services import SpecificationService
from plom_server.Rubrics.models import Rubric

from ..services import QuestionMarkingService
from ..models import MarkingTask


class MarkTaskAuthorizationTests(TestCase):
    """The locked-row checks in :meth:`QuestionMarkingService.mark_task`.

    These drive the real ``mark_task``, and were written while doing a
    "TOCTOU" fix: authorization and the generation token are both
    checked against the row locked for the write.
    """

    def setUp(self) -> None:
        spec_dict = {
            "idPage": 1,
            "numberOfVersions": 2,
            "numberOfPages": 6,
            "totalMarks": 10,
            "numberOfQuestions": 2,
            "name": "papers_demo",
            "longName": "Papers Test",
            "doNotMarkPages": [2, 5, 6],
            "question": [
                {"pages": [3], "mark": 5},
                {"pages": [4], "mark": 5},
            ],
        }
        SpecificationService.install_spec_from_dict(spec_dict)
        self.user = baker.make(User, username="marker1")
        self.other_user = baker.make(User, username="marker2")
        self.rubric = baker.make(
            Rubric,
            kind="relative",
            display_delta="+1",
            value=1.0,
            text="test +1",
            question_index=1,
            user=self.user,
        )
        self.image = SimpleUploadedFile(
            "sample.png",
            json.dumps({}).encode("utf-8"),
            content_type="application/json",
        )
        self.task = baker.make(
            MarkingTask,
            code="0001g1",
            status=MarkingTask.OUT,
            assigned_user=self.user,
            paper__paper_number=1,
            question_index=1,
        )
        return super().setUp()

    def _mark(self, *, integrity_check: int) -> None:
        QuestionMarkingService.mark_task(
            "0001g1",
            user=self.user,
            score=1.0,
            marking_time=1,
            integrity_check=integrity_check,
            annotation_image=self.image,
            annotation_image_md5sum="deadbeef",
            rubric_list=[(self.rubric.rid, None)],
            user_agent_data={},
        )

    def _race_at_lock(self, inject: Callable[[], None]) -> AbstractContextManager[Any]:
        """Run ``inject`` once, in the window between the read and the lock."""
        real = QuerySet.select_for_update
        done = False

        def hook(qs, *args, **kwargs):
            nonlocal done
            if not done:
                done = True
                inject()
            return real(qs, *args, **kwargs)

        return patch("django.db.models.query.QuerySet.select_for_update", hook)

    def test_stale_integrity_check_conflicts(self) -> None:
        """A client working against a superseded edition is rejected.

        The race: could a newer task for the same paper/question be created
        in the window between the read and the lock?  In older code it
        theoretically could: this test prevents a regression.
        """
        stale_pk = self.task.pk

        def supersede() -> None:
            baker.make(
                MarkingTask,
                code="0001g1",
                status=MarkingTask.OUT,
                assigned_user=self.user,
                paper=self.task.paper,
                question_index=1,
            )

        with self._race_at_lock(supersede):
            with self.assertRaises(PlomConflict):
                self._mark(integrity_check=stale_pk)

    def test_marking_task_completes_it(self) -> None:
        """A successful submission flips the task to COMPLETE and links the annotation."""
        self._mark(integrity_check=self.task.pk)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, MarkingTask.COMPLETE)
        self.assertIsNotNone(self.task.latest_annotation)

    def test_cannot_mark_task_reassigned_before_lock(self) -> None:
        """The permission check must run on the row we are about to write."""

        def reassign() -> None:
            MarkingTask.objects.filter(pk=self.task.pk).update(
                assigned_user=self.other_user
            )

        with self._race_at_lock(reassign):
            with self.assertRaises(PlomTaskChangedError):
                self._mark(integrity_check=self.task.pk)
