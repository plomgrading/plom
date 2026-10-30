# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2022-2023 Edith Coates
# Copyright (C) 2023-2024, 2026 Colin B. Macdonald
# Copyright (C) 2023 Julian Lapenna
# Copyright (C) 2023 Andrew Rechnitzer
# Copyright (C) 2025 Aidan Murphy

from django.test import TestCase
from model_bakery import baker

from ..services import QuestionMarkingService
from ..models import MarkingTask, MarkingTaskTag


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

        s = QuestionMarkingService

        # w/o prefer_tags, the lowest paper number wins (all equal priority).
        task = s.get_first_available_task()
        self.assertEqual(task, t1)

        # with prefer_tags, sort by count of matching tags: t2 (2) beats t1 (1).
        task = s.get_first_available_task(prefer_tags=["a", "b"])
        self.assertEqual(task, t2)

        # t2 out; next best is t1 (1 match), then t3 (0 matches)
        t2.status = MarkingTask.OUT
        t2.save()
        task = s.get_first_available_task(prefer_tags=["a", "b"])
        self.assertEqual(task, t1)

        t1.status = MarkingTask.OUT
        t1.save()
        task = s.get_first_available_task(prefer_tags=["a", "b"])
        self.assertEqual(task, t3)

    def test_get_first_available_task_all_tags_and_prefer_tags(self) -> None:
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

        s = QuestionMarkingService

        # too restrictive all_tags gives None
        task = s.get_first_available_task(all_tags=["a", "b", "c"])
        self.assertIsNone(task)

        # only t3 satisfies all_tags so prefer_tags irrelevant
        task = s.get_first_available_task(all_tags=["c"], prefer_tags=["a"])
        self.assertEqual(task, t3)
        task = s.get_first_available_task(all_tags=["c"], prefer_tags=["a", "b"])
        self.assertEqual(task, t3)
        task = s.get_first_available_task(all_tags=["c"], prefer_tags=["a", "b", "c"])
        self.assertEqual(task, t3)

        # only t2 matches these all_tags, so preference doesn't matter
        task = s.get_first_available_task(all_tags=["a", "b"])
        self.assertEqual(task, t2)
        task = s.get_first_available_task(all_tags=["a", "b"], prefer_tags=["b"])
        self.assertEqual(task, t2)
        task = s.get_first_available_task(all_tags=["a", "b"], prefer_tags=["a", "b"])
        self.assertEqual(task, t2)

        # require tag_a but preferences including tag_b mean we should get t2
        task = s.get_first_available_task(all_tags=["a"], prefer_tags=["b"])
        self.assertEqual(task, t2)
        task = s.get_first_available_task(all_tags=["a"], prefer_tags=["a", "b"])
        self.assertEqual(task, t2)
        task = s.get_first_available_task(all_tags=["a"], prefer_tags=["a", "b", "c"])
        self.assertEqual(task, t2)

    def test_num_prefer_tags_match_is_true_count(self) -> None:
        """num_prefer_tags_match must be the true count of matching tags.

        Implementation detail: without ``distinct=True`` in service, some
        separate tag-table joins might multiply and inflate the count.
        """
        t1 = baker.make(MarkingTask, status=MarkingTask.TO_DO, paper__paper_number=1)

        tag_a = baker.make(MarkingTaskTag, text="a")
        tag_b = baker.make(MarkingTaskTag, text="b")
        tag_a.task.add(t1)
        tag_b.task.add(t1)

        s = QuestionMarkingService
        task = s.get_first_available_task(all_tags=["a", "b"], prefer_tags=["a", "b"])
        self.assertEqual(task, t1)
        self.assertEqual(task.num_prefer_tags_match, 2)

    def test_task_missing_required_tag_is_excluded(self) -> None:
        """A task must not be returned if it lacks one of ``all_tags``.

        Implementation detail: without ``distinct=True`` in service, some
        separate tag-table joins might multiply and inflate the count.
        """

        t1 = baker.make(MarkingTask, status=MarkingTask.TO_DO, paper__paper_number=1)

        tag_a = baker.make(MarkingTaskTag, text="a")
        tag_b = baker.make(MarkingTaskTag, text="b")
        tag_a.task.add(t1)
        tag_b.task.add(t1)

        s = QuestionMarkingService
        # t1 has {a, b} but all_tags requires {a, b, c}: must be excluded.
        task = s.get_first_available_task(
            all_tags=["a", "b", "c"], prefer_tags=["a", "b"]
        )
        self.assertIsNone(task)
