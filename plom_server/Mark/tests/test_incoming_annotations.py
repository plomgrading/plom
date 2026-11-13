# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2022-2023 Edith Coates
# Copyright (C) 2023-2026 Colin B. Macdonald
# Copyright (C) 2023 Julian Lapenna
# Copyright (C) 2023-2025 Andrew Rechnitzer
# Copyright (C) 2024-2026 Aidan Murphy

from django.test import TestCase
from django.core.exceptions import MultipleObjectsReturned
from django.contrib.auth.models import User
from model_bakery import baker

from plom_server.Papers.models import FixedPage, Paper, PaperSegment, Image
from plom_server.Rubrics.models import Rubric

from plom.common.exceptions import PlomConflict, PlomInconsistentRubric
from ..services import MarkingTaskService
from ..models import MarkingTask, AnnotationImage
from ..services.annotations import _create_new_annotation_in_database
from plom_server.Papers.services import SpecificationService
from plom_server.TestingSupport.utils import config_test


class MiscIncomingAnnotationsTests(TestCase):
    @config_test(
        {
            "test_spec": "demo",
            "num_to_produce": 2,
            "auto_init_tasks": True,
        }
    )
    def setUp(self) -> None:

        self.paper2 = Paper.objects.get(paper_number=2)

        # push all papers
        paper_segments_dict = {
            p.paper_number: PaperSegment.objects.filter(paper=p)
            for p in Paper.objects.all()
        }
        img = baker.make(Image)
        spec = SpecificationService.get_the_spec()
        # quick and nasty push all pages from all papers
        # this is abhorrently inefficient (generates many db queries)
        for paper_segments in paper_segments_dict.values():
            for pagenum in SpecificationService.get_list_of_pages():
                fp = baker.make(FixedPage, page_number=pagenum, image=img)
                if pagenum == spec["id"]:
                    seg = paper_segments.get(segment_type=PaperSegment.ID)
                    fp.paper_segments.add(seg)
                if pagenum in spec["doNotMarkPages"]:
                    seg = paper_segments.get(segment_type=PaperSegment.DNM)
                    fp.paper_segments.add(seg)
                for qidx_str, q_dict in spec["question"].items():
                    if pagenum not in q_dict["pages"]:
                        continue
                    seg = paper_segments.get(question_index=int(qidx_str))
                    fp.paper_segments.add(seg)

        user1: User = baker.make(User, username="User1")
        self.rubric1_on_3 = baker.make(
            Rubric,
            kind="relative",
            display_delta="+1/3",
            value=1 / 3,
            text="test +1/3",
            question_index=1,
            user=user1,
        )
        self.rubric1_on_3_poor_rounding = baker.make(
            Rubric,
            kind="relative",
            display_delta="+1/3",
            value=0.33,
            text="test +1/3",
            question_index=1,
            user=user1,
        )
        self.rubric3 = baker.make(
            Rubric,
            kind="relative",
            display_delta="+3",
            value=3.0,
            text="test +3",
            question_index=1,
            user=user1,
        )
        self.rubric_q2 = baker.make(
            Rubric,
            kind="relative",
            display_delta="+1",
            value=1.0,
            text="test +1 wrong question",
            question_index=2,
            user=user1,
        )

        return super().setUp()

    # some existing rests imported here and split into multiple parts
    def test_marking_outdated(self) -> None:
        mts = MarkingTaskService()
        self.assertRaises(ValueError, mts.set_paper_marking_task_outdated, 4, 1)
        baker.make(Paper, paper_number=4)
        mts.set_paper_marking_task_outdated(1, 1)  # confirm no errors raised

    def test_marking_outdated2(self) -> None:
        mts = MarkingTaskService()
        paper1 = Paper.objects.get(paper_number=1)

        user0: User = baker.make(User)
        baker.make(
            MarkingTask,
            code="0001g1",
            status=MarkingTask.TO_DO,
            assigned_user=user0,
            paper=paper1,
            question_index=1,
        )
        baker.make(
            MarkingTask,
            code="0001g1",
            status=MarkingTask.TO_DO,
            assigned_user=user0,
            paper=paper1,
            question_index=1,
        )
        self.assertRaises(
            MultipleObjectsReturned, mts.set_paper_marking_task_outdated, 1, 1
        )

    def test_marking_outdated3(self) -> None:
        """Use a question index that doesn't correspond to a test question."""
        mts = MarkingTaskService()
        paper3 = baker.make(Paper, paper_number=3)
        user0: User = baker.make(User)
        baker.make(
            MarkingTask,
            code="0003g1",
            status=MarkingTask.OUT_OF_DATE,
            assigned_user=user0,
            paper=paper3,
            question_index=1,
        )
        self.assertRaises(ValueError, mts.set_paper_marking_task_outdated, 3, 10)

    def test_marking_outdated4(self) -> None:
        """Test marking_outdated when there are multiple editions."""
        mts = MarkingTaskService()
        user0: User = baker.make(User)
        task = MarkingTask.objects.get(code="0002g1")

        MarkingTaskService.assign_task_to_user(task.pk, user0)
        img1 = baker.make(AnnotationImage)
        a1 = _create_new_annotation_in_database(
            task,
            1 / 3,
            17,
            img1,
            [(self.rubric1_on_3.rid, 0)],
        )
        assert task.latest_annotation == a1
        img2 = baker.make(AnnotationImage)
        a2 = _create_new_annotation_in_database(
            task,
            3.0,
            21,
            img2,
            [(self.rubric3.rid, 0)],
        )
        task.refresh_from_db()
        # creating the new annotation replaces the task's latest annotation
        assert task.latest_annotation != a1
        assert task.latest_annotation == a2
        # and sets the task complete
        assert task.status == MarkingTask.COMPLETE

        assert a2.edition > a1.edition

        # now we make the task outdated
        mts.set_paper_marking_task_outdated(2, 1)
        task.refresh_from_db()
        assert task.status == MarkingTask.OUT_OF_DATE
        # Do we care?  Maybe is illdefined what latest should point to?
        assert task.latest_annotation == a2

    def test_marking_submits_non_existent_rubrics(self) -> None:
        user0: User = baker.make(User)
        task = baker.make(
            MarkingTask,
            code="0002g1",
            status=MarkingTask.TO_DO,
            assigned_user=user0,
            paper=self.paper2,
            question_index=1,
        )
        MarkingTaskService.assign_task_to_user(task.pk, user0)
        img = baker.make(AnnotationImage)
        with self.assertRaises(KeyError):
            _create_new_annotation_in_database(task, 3.0, 21, img, [(123456, 42)])

    def test_marking_submits_outofdate_rubric(self) -> None:
        user0: User = baker.make(User)
        task = baker.make(
            MarkingTask,
            code="0002g1",
            status=MarkingTask.TO_DO,
            assigned_user=user0,
            paper=self.paper2,
            question_index=1,
        )
        rold = baker.make(Rubric, question_index=1, revision=9, latest=False)
        baker.make(Rubric, question_index=1, rid=rold.rid, revision=10, latest=True)
        MarkingTaskService.assign_task_to_user(task.pk, user0)
        img = baker.make(AnnotationImage)
        rubs = [(rold.rid, rold.revision)]
        with self.assertRaisesRegex(PlomConflict, "not the latest revision"):
            _create_new_annotation_in_database(
                task, 3.0, 21, img, rubs, require_latest_rubrics=True
            )

    def test_marking_submits_unpublished_rubric(self) -> None:
        user0: User = baker.make(User)
        task = baker.make(
            MarkingTask,
            code="0002g1",
            status=MarkingTask.TO_DO,
            assigned_user=user0,
            paper=self.paper2,
            question_index=1,
        )
        r = baker.make(
            Rubric, question_index=1, revision=9, latest=True, published=False
        )
        MarkingTaskService.assign_task_to_user(task.pk, user0)
        img = baker.make(AnnotationImage)
        rubs = [(r.rid, r.revision)]
        with self.assertRaisesRegex(PlomConflict, "not currently published"):
            _create_new_annotation_in_database(
                task, 3.0, 21, img, rubs, require_latest_rubrics=True
            )

    def test_marking_rubric_from_wrong_question(self) -> None:
        user0: User = baker.make(User)
        task = baker.make(
            MarkingTask,
            code="0002g1",
            status=MarkingTask.TO_DO,
            assigned_user=user0,
            paper=self.paper2,
            question_index=1,
        )
        MarkingTaskService.assign_task_to_user(task.pk, user0)
        img1 = baker.make(AnnotationImage)
        with self.assertRaisesRegex(PlomInconsistentRubric, "does not belong to"):
            _create_new_annotation_in_database(
                task,
                1,
                17,
                img1,
                [(self.rubric_q2.rid, 0)],
            )

    def test_marking_rubric_wrong_scores(self) -> None:
        user0: User = baker.make(User)
        task = baker.make(
            MarkingTask,
            code="0002g1",
            status=MarkingTask.TO_DO,
            assigned_user=user0,
            paper=self.paper2,
            question_index=1,
        )
        MarkingTaskService.assign_task_to_user(task.pk, user0)
        img1 = baker.make(AnnotationImage)
        with self.assertRaisesRegex(PlomConflict, "Conflict between"):
            _create_new_annotation_in_database(
                task,
                1 / 3,
                17,
                img1,
                [(self.rubric1_on_3_poor_rounding.rid, 0)],
            )
        with self.assertRaisesRegex(PlomConflict, "Conflict between"):
            _create_new_annotation_in_database(
                task,
                1,
                17,
                img1,
                [(self.rubric3.rid, 0)],
            )

    def test_marking_rubric_no_rubrics_used(self) -> None:
        user0: User = baker.make(User)
        task = baker.make(
            MarkingTask,
            code="0002g1",
            status=MarkingTask.TO_DO,
            assigned_user=user0,
            paper=self.paper2,
            question_index=1,
        )
        MarkingTaskService.assign_task_to_user(task.pk, user0)
        img1 = baker.make(AnnotationImage)
        with self.assertRaisesRegex(PlomInconsistentRubric, "computed score is None"):
            _create_new_annotation_in_database(task, 0, 17, img1, [])
