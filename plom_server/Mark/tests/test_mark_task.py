# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Colin B. Macdonald

import json

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from model_bakery import baker

from plom_server.Papers.models import Paper
from plom_server.Rubrics.models import Rubric
from plom_server.TestingSupport.utils import config_test

from ..services import MarkingTaskService, QuestionMarkingService
from ..models import MarkingTask


class MarkTaskCompletesItTests(TestCase):

    @config_test({"test_spec": "tiny_spec.toml", "num_to_produce": 1})
    def setUp(self) -> None:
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
        paper = Paper.objects.get(paper_number=1)
        self.task = MarkingTaskService().create_task(paper, 1, user=self.user)
        self.task.status = MarkingTask.OUT
        self.task.save()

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

    def test_marking_task_completes_it(self) -> None:
        """A successful submission flips the task to COMPLETE and links the annotation."""
        self._mark(integrity_check=self.task.pk)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, MarkingTask.COMPLETE)
        self.assertIsNotNone(self.task.latest_annotation)
