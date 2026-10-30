# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2022-2023 Edith Coates
# Copyright (C) 2023-2024, 2026 Colin B. Macdonald
# Copyright (C) 2023 Julian Lapenna
# Copyright (C) 2023 Andrew Rechnitzer
# Copyright (C) 2025 Aidan Murphy

from django.test import TestCase
from model_bakery import baker

from ..services import QuestionMarkingService
from ..models import MarkingTask


class QuestionMarkingServiceTests(TestCase):
    def test_get_first_available_task(self) -> None:
        baker.make(
            MarkingTask,
            status=MarkingTask.COMPLETE,
            paper__paper_number=1,
            code="1",
        )
        baker.make(MarkingTask, status=MarkingTask.OUT, paper__paper_number=2, code="2")
        task3 = baker.make(
            MarkingTask,
            status=MarkingTask.TO_DO,
            paper__paper_number=3,
            code="3",
            marking_priority=2.0,
        )
        baker.make(
            MarkingTask, status=MarkingTask.COMPLETE, paper__paper_number=4, code="4"
        )
        task5 = baker.make(
            MarkingTask,
            status=MarkingTask.TO_DO,
            paper__paper_number=5,
            code="5",
            marking_priority=1.0,
        )

        task = QuestionMarkingService.get_first_available_task()
        self.assertEqual(task, task3)
        task3.status = MarkingTask.OUT
        task3.save()

        next_task = QuestionMarkingService.get_first_available_task()
        self.assertEqual(next_task, task5)

    def test_get_first_available_task_sorts_by_prefer_tags(self) -> None:
        from ..models import MarkingTaskTag

        t1 = baker.make(MarkingTask, status=MarkingTask.TO_DO, paper__paper_number=1)
        t2 = baker.make(MarkingTask, status=MarkingTask.TO_DO, paper__paper_number=2)
        t3 = baker.make(MarkingTask, status=MarkingTask.TO_DO, paper__paper_number=3)

        tag_a = baker.make(MarkingTaskTag, text="a")
        tag_b = baker.make(MarkingTaskTag, text="b")
        tag_c = baker.make(MarkingTaskTag, text="c")
        tag_a.task.add(t1)
        tag_a.task.add(t2)
        tag_b.task.add(t2)
        tag_c.task.add(t3)

        qms = QuestionMarkingService

        # w/o prefer_tags, the lowest paper number wins (all equal priority).
        task = qms.get_first_available_task()
        self.assertEqual(task, t1)

        # with prefer_tags, sort by count of matching tags: t2 (2) beats t1 (1).
        task = qms.get_first_available_task(prefer_tags=["a", "b"])
        self.assertEqual(task, t2)

        # t2 out; next best is t1 (1 match), then t3 (0 matches)
        t2.status = MarkingTask.OUT
        t2.save()
        task = qms.get_first_available_task(prefer_tags=["a", "b"])
        self.assertEqual(task, t1)

        t1.status = MarkingTask.OUT
        t1.save()
        task = qms.get_first_available_task(prefer_tags=["a", "b"])
        self.assertEqual(task, t3)

    def test_get_first_available_task_all_tags_and_prefer_tags(self) -> None:
        from ..models import MarkingTaskTag

        t1 = baker.make(MarkingTask, status=MarkingTask.TO_DO, paper__paper_number=1)
        t2 = baker.make(MarkingTask, status=MarkingTask.TO_DO, paper__paper_number=2)
        t3 = baker.make(MarkingTask, status=MarkingTask.TO_DO, paper__paper_number=3)

        tag_a = baker.make(MarkingTaskTag, text="a")
        tag_b = baker.make(MarkingTaskTag, text="b")
        tag_c = baker.make(MarkingTaskTag, text="c")
        tag_a.task.add(t1)
        tag_a.task.add(t2)
        tag_b.task.add(t2)
        tag_c.task.add(t3)

        qms = QuestionMarkingService

        # too restrictive all_tags gives None
        task = qms.get_first_available_task(all_tags=["a", "b", "c"])
        self.assertIsNone(task)

        # only t3 satisfies all_tags so prefer_tags irrelevant
        task = qms.get_first_available_task(all_tags=["c"], prefer_tags=["a"])
        self.assertEqual(task, t3)
        task = qms.get_first_available_task(all_tags=["c"], prefer_tags=["a", "b"])
        self.assertEqual(task, t3)
        task = qms.get_first_available_task(all_tags=["c"], prefer_tags=["a", "b", "c"])
        self.assertEqual(task, t3)

        # only t2 matches these all_tags, so preference doesn't matter
        task = qms.get_first_available_task(all_tags=["a", "b"])
        self.assertEqual(task, t2)
        task = qms.get_first_available_task(all_tags=["a", "b"], prefer_tags=["b"])
        self.assertEqual(task, t2)
        task = qms.get_first_available_task(all_tags=["a", "b"], prefer_tags=["a", "b"])
        self.assertEqual(task, t2)

        # require tag_a but preferences including tag_b mean we should get t2
        print("Failures to debug...")
        task = qms.get_first_available_task(all_tags=["a"], prefer_tags=["b"])
        print(task.num_prefer_tags_match)
        self.assertEqual(task, t2)
        task = qms.get_first_available_task(all_tags=["a"], prefer_tags=["a", "b"])
        self.assertEqual(task, t2)
        task = qms.get_first_available_task(all_tags=["a"], prefer_tags=["a", "b", "c"])
        self.assertEqual(task, t2)
