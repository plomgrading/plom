# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2022-2023 Edith Coates
# Copyright (C) 2023 Natalie Balashov
# Copyright (C) 2023 Brennen Chiu
# Copyright (C) 2023-2024 Andrew Rechnitzer
# Copyright (C) 2024-2026 Colin B. Macdonald
# Copyright (C) 2024 Bryan Tanady
# Copyright (C) 2026 Deep Shah
# Copyright (C) 2026 Aidan Murphy

from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.core.exceptions import (
    ObjectDoesNotExist,
    PermissionDenied,
    MultipleObjectsReturned,
)
from django.db import IntegrityError
from django.test import TestCase, override_settings
from django.utils import timezone
from model_bakery import baker

from plom.common.exceptions import PlomConflict
from plom_server.Papers.models import FixedPage, Image, Paper, PaperSegment
from plom_server.Papers.services import SpecificationService
from plom_server.TestingSupport.utils import config_test
from .services import (
    IDBoxProcessorService,
    IdentifyTaskService,
    IDProgressService,
    IDDirectService,
)
from .models import IDPredictionHeatmap, PaperIDTask, PaperIDAction


class IdentifyTaskTests(TestCase):
    """Tests for ``Identify.services.IdentifyTaskService`` and ``Identify.services.IDProgressService`` functions."""

    @config_test(
        {
            "test_spec": "demo",
            "num_to_produce": 11,
        }
    )
    def setUp(self) -> None:
        self.user0: User = baker.make(User, username="user0")
        self.user1: User = baker.make(User, username="user1")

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

        return super().setUp()

    def test_are_there_id_tasks(self) -> None:
        """Test ``IdentifyTaskService.are_there_id_tasks()``."""
        its = IdentifyTaskService()
        self.assertFalse(its.are_there_id_tasks())

        baker.make(PaperIDTask)
        self.assertTrue(its.are_there_id_tasks())

    def test_get_done_tasks(self) -> None:
        self.assertEqual(IdentifyTaskService.get_done_tasks(user=self.user0), [])

        paper = Paper.objects.get(paper_number=1)
        task = baker.make(
            PaperIDTask,
            paper=paper,
            status=PaperIDTask.COMPLETE,
            assigned_user=self.user0,
        )
        id_act = baker.make(
            PaperIDAction,
            user=self.user0,
            task=task,
            student_name="A",
            student_id="1",
            is_valid=True,
        )
        task.latest_action = id_act
        task.save()

        result = IdentifyTaskService.get_done_tasks(user=self.user0)
        self.assertEqual(result, [[1, "1", "A"]])

    def test_get_latest_id_task(self) -> None:
        """Test ``IdentifyTaskService.get_latest_id_results()``."""
        its = IdentifyTaskService()
        paper = Paper.objects.get(paper_number=1)
        task1 = baker.make(PaperIDTask, paper=paper, assigned_user=self.user0)
        self.assertIsNone(its.get_latest_id_results(task=task1))

        start_time = timezone.now()
        first = baker.make(
            PaperIDAction,
            time=start_time,
            task=task1,
            user=self.user0,
            is_valid=True,
        )
        task1.latest_action = first
        task1.save()

        self.assertEqual(its.get_latest_id_results(task1), first)

        first.is_valid = False
        first.save()
        second = baker.make(
            PaperIDAction, time=start_time + timedelta(seconds=1), task=task1
        )
        task1.latest_action = second
        task1.save()

        self.assertEqual(its.get_latest_id_results(task1), second)

    def test_get_id_progress(self) -> None:
        self.assertEqual(IdentifyTaskService.get_id_progress(), [0, 0])

        baker.make(PaperIDTask, status=PaperIDTask.COMPLETE)
        baker.make(PaperIDTask, status=PaperIDTask.TO_DO)
        baker.make(PaperIDTask, status=PaperIDTask.OUT)
        self.assertEqual(IdentifyTaskService.get_id_progress(), [1, 3])

    def test_get_next_task(self) -> None:
        self.assertIsNone(IdentifyTaskService.get_next_task())

        p1 = Paper.objects.get(paper_number=1)
        p2 = Paper.objects.get(paper_number=2)
        p3 = Paper.objects.get(paper_number=3)
        p4 = Paper.objects.get(paper_number=4)

        baker.make(PaperIDTask, status=PaperIDTask.OUT, paper=p1)
        t2 = baker.make(PaperIDTask, status=PaperIDTask.TO_DO, paper=p2)
        baker.make(PaperIDTask, status=PaperIDTask.OUT, paper=p3)
        baker.make(PaperIDTask, status=PaperIDTask.TO_DO, paper=p4)

        claimed = IdentifyTaskService.get_next_task()
        self.assertEqual(claimed, t2)

    def test_claim_task(self) -> None:
        """Test a simple case of ``IdentifyTaskService.claim_task()``."""
        with self.assertRaises(ObjectDoesNotExist):
            IdentifyTaskService.claim_task(self.user0, 1)

        p1 = Paper.objects.get(paper_number=1)
        task = baker.make(PaperIDTask, paper=p1)

        IdentifyTaskService.claim_task(self.user0, 1)
        task.refresh_from_db()

        self.assertEqual(task.status, PaperIDTask.OUT)
        self.assertEqual(task.assigned_user, self.user0)

    def test_out_claim_task(self) -> None:
        """Test that claiming a task throws an error if the task is currently out."""
        p1 = Paper.objects.get(paper_number=1)
        baker.make(PaperIDTask, paper=p1, status=PaperIDTask.OUT)

        with self.assertRaises(PlomConflict):
            IdentifyTaskService.claim_task(self.user0, 1)

    def test_identify_paper(self) -> None:
        with self.assertRaises(ObjectDoesNotExist):
            IdentifyTaskService.identify_paper(self.user1, 1, "1", "A")

        p1 = Paper.objects.get(paper_number=1)

        task = baker.make(
            PaperIDTask, paper=p1, status=PaperIDTask.OUT, assigned_user=self.user0
        )

        IdentifyTaskService.identify_paper(self.user0, 1, "1", "A")
        task.refresh_from_db()

        self.assertEqual(task.status, PaperIDTask.COMPLETE)
        self.assertEqual(
            task.assigned_user, self.user0
        )  # Assumption: user keeps task after ID'ing

        action = PaperIDAction.objects.get(user=self.user0, task=task)
        self.assertEqual(action.student_name, "A")
        self.assertEqual(action.student_id, "1")

    def test_clear_id_from_paper(self) -> None:
        """Test ``IDProgressService().clear_id_from_paper()``."""
        ids = IDProgressService()
        paper = Paper.objects.get(paper_number=1)
        baker.make(PaperIDTask, paper=paper, status=PaperIDTask.COMPLETE)
        ids.clear_id_from_paper(1)

        with self.assertRaises(ValueError):
            ids.clear_id_from_paper(2)

        new_task = PaperIDTask.objects.get(paper=paper, status=PaperIDTask.TO_DO)
        self.assertQuerySetEqual(PaperIDAction.objects.filter(task=new_task), [])

    def test_clear_id_from_all_identified_papers(self) -> None:
        """Test ``IDProgressService().set_all_id_task_todo_and_clear_all_id_cmd()``."""
        ids = IDProgressService()
        for paper_number in range(1, 11):
            paper = Paper.objects.get(paper_number=paper_number)
            task = baker.make(PaperIDTask, paper=paper, status=PaperIDTask.COMPLETE)
            baker.make(PaperIDAction, task=task)

        ids.clear_id_from_all_identified_papers()

        for id_task in PaperIDTask.objects.exclude(status=PaperIDTask.OUT_OF_DATE):
            self.assertEqual(id_task.status, PaperIDTask.TO_DO)

    def test_id_already_used(self) -> None:
        """Test that using same ID twice raises exception."""
        for k in range(1, 3):
            paper = Paper.objects.get(paper_number=k)
            IdentifyTaskService.create_task(paper)
            IdentifyTaskService.claim_task(self.user0, k)

        IdentifyTaskService.identify_paper(self.user0, 1, "1", "ABC")
        with self.assertRaises(IntegrityError):
            IdentifyTaskService.identify_paper(self.user0, 2, "1", "ABC")

    def test_claim_and_surrender(self) -> None:
        for k in range(1, 5):
            paper = Paper.objects.get(paper_number=k)
            IdentifyTaskService().create_task(paper)
        for k in range(1, 3):
            IdentifyTaskService.claim_task(self.user0, k)
        IdentifyTaskService.surrender_all_tasks(self.user0)

    def test_id_task_misc(self) -> None:
        """Test the number of id'd papers."""
        its = IdentifyTaskService()
        for k in range(1, 5):
            paper = Paper.objects.get(paper_number=k)
            IdentifyTaskService.create_task(paper)

        for k in range(1, 3):
            IdentifyTaskService.claim_task(self.user0, k)
            IdentifyTaskService.identify_paper(self.user0, k, f"{k}", f"A{k}")

        # test reclaiming a completed task
        with self.assertRaises(PlomConflict):
            IdentifyTaskService.claim_task(self.user1, 1)

        # test user ID'ing a task that does not belong to them
        with self.assertRaises(PermissionDenied):
            IdentifyTaskService.identify_paper(self.user1, 1, "1", "A1")

        # test re-id'ing a task
        for k in range(1, 3):
            IdentifyTaskService.identify_paper(self.user0, k, f"{k + 2}", f"A{k + 2}")

        # test task existence
        paper = Paper.objects.get(paper_number=10)
        self.assertFalse(its.id_task_exists(paper))
        IdentifyTaskService.create_task(paper)
        self.assertTrue(its.id_task_exists(paper))

        # remove IDPage so the "out-of-date" doesn't make another task.
        # make sure this function shows false when there's only out of date tasks.
        FixedPage.objects.get(paper_segments__paper=paper, page_number=1).delete()
        its.set_paper_idtask_outdated(10)
        self.assertFalse(its.id_task_exists(paper))

    def test_idtask_outdated(self) -> None:
        its = IdentifyTaskService()
        # there is no paper 400
        self.assertRaises(ValueError, its.set_paper_idtask_outdated, 400)

        paper1 = Paper.objects.get(paper_number=1)
        baker.make(PaperIDTask, paper=paper1, status=PaperIDTask.OUT_OF_DATE)

        paper2 = Paper.objects.get(paper_number=2)
        baker.make(PaperIDTask, paper=paper2, status=PaperIDTask.TO_DO)
        baker.make(PaperIDTask, paper=paper2, status=PaperIDTask.TO_DO)
        self.assertRaises(MultipleObjectsReturned, its.set_paper_idtask_outdated, 2)

        paper3 = Paper.objects.get(paper_number=3)
        baker.make(PaperIDTask, paper=paper3, status=PaperIDTask.OUT_OF_DATE)
        baker.make(PaperIDTask, paper=paper3, status=PaperIDTask.TO_DO)
        IdentifyTaskService.claim_task(self.user0, 3)
        IdentifyTaskService.identify_paper(self.user0, 3, "3", "ABC")
        IdentifyTaskService.identify_paper(self.user0, 3, "4", "CBA")
        its.set_paper_idtask_outdated(3)

    def test_idtask_recreate(self) -> None:
        its = IdentifyTaskService()
        # create a paper with at least one out-of-date tasks
        paper1 = Paper.objects.get(paper_number=1)
        baker.make(PaperIDTask, paper=paper1, status=PaperIDTask.OUT_OF_DATE)
        idp1 = FixedPage.objects.get(page_number=1, paper_segments__paper=paper1)
        # make a new task for it, claim it, and id it.
        IdentifyTaskService.create_task(paper1)
        IdentifyTaskService.claim_task(self.user0, 1)
        IdentifyTaskService.identify_paper(self.user0, 1, "3", "ABC")
        # now give the idpage a new image and set task as out of date (will create a new task)
        img2 = baker.make(Image)
        idp1.image = img2
        idp1.save()
        its.set_paper_idtask_outdated(1)
        IdentifyTaskService.claim_task(self.user0, 1)
        IdentifyTaskService.identify_paper(self.user0, 1, "4", "ABCD")

    def test_get_all_id_task_count(self) -> None:
        ids = IDProgressService()
        for n in range(1, 4):
            paper = Paper.objects.get(paper_number=n)
            baker.make(PaperIDTask, paper=paper, status=PaperIDTask.TO_DO)
        for n in range(4, 8):
            paper = Paper.objects.get(paper_number=n)
            baker.make(PaperIDTask, paper=paper, status=PaperIDTask.COMPLETE)
        self.assertEqual(7, ids.get_all_id_task_count())
        self.assertEqual(4, ids.get_completed_id_task_count())

    def test_get_all_id_task_info(self) -> None:
        ids = IDProgressService()

        idpage1 = FixedPage.objects.get(
            paper_segments__paper__paper_number=1, page_number=1
        )
        img1 = idpage1.image
        idpage2 = FixedPage.objects.get(
            paper_segments__paper__paper_number=2, page_number=1
        )
        img2 = idpage2.image
        for n in range(1, 3):
            paper = Paper.objects.get(paper_number=n)
            IdentifyTaskService.create_task(paper)

        for n in range(1, 2):
            IdentifyTaskService.claim_task(self.user0, n)
            IdentifyTaskService.identify_paper(self.user0, n, f"99{n}", f"AB{n}")

        info_dict = {
            1: {
                "idpageimage_pk": img1.pk,
                "status": "Complete",
                "student_id": "991",
                "student_name": "AB1",
                "in_classlist": False,
                "username": "user0",
            },
            2: {"idpageimage_pk": img2.pk, "status": "To Do", "prediction": None},
        }

        self.assertEqual(info_dict, ids.get_all_id_task_info())

    def test_id_hw(self) -> None:
        ids = IDProgressService()

        idpage1 = FixedPage.objects.get(
            paper_segments__paper__paper_number=1, page_number=1
        )
        img1 = idpage1.image
        idpage2 = FixedPage.objects.get(
            paper_segments__paper__paper_number=2, page_number=1
        )
        img2 = idpage2.image
        for n in range(1, 3):
            paper = Paper.objects.get(paper_number=n)
            IdentifyTaskService.create_task(paper)
        for n in range(1, 3):
            IDDirectService.identify_direct(self.user0, n, f"99{n}", f"AB{n}")
        info_dict = {
            1: {
                "idpageimage_pk": img1.pk,
                "status": "Complete",
                "student_id": "991",
                "student_name": "AB1",
                "in_classlist": False,
                "username": "user0",
            },
            2: {
                "idpageimage_pk": img2.pk,
                "status": "Complete",
                "student_id": "992",
                "student_name": "AB2",
                "in_classlist": False,
                "username": "user0",
            },
        }

        self.assertEqual(info_dict, ids.get_all_id_task_info())


class IDPredictionHeatmapTests(TestCase):
    """Tests for safely reusing saved digit probability heatmaps."""

    @staticmethod
    def _probabilities(value: float) -> list[list[float]]:
        return [[value] * 11 for _ in range(8)]

    @override_settings(
        PLOM_ML_SERVICE_URL="https://ml.example",
        PLOM_ML_SERVICE_TOKEN="test-token",
        PLOM_ML_SERVICE_TIMEOUT=12.0,
    )
    def test_resume_recomputes_heatmap_after_source_image_changes(self) -> None:
        """Resume calls the ML service when the current ID box is different."""
        paper = baker.make(Paper, paper_number=1)
        old_probabilities = self._probabilities(0.1)
        new_probabilities = self._probabilities(0.2)

        with TemporaryDirectory() as directory:
            id_box_file = Path(directory) / "id-box.png"
            id_box_file.write_bytes(b"original ID-box image")
            IDPredictionHeatmap.objects.create(
                paper=paper,
                source_image_hash=IDBoxProcessorService.hash_id_box_image(id_box_file),
                probabilities=old_probabilities,
            )
            id_box_file.write_bytes(b"rescanned ID-box image")

            client = Mock()
            client.predict_digits.return_value = {
                (paper.paper_number, position): new_probabilities[position - 1]
                for position in range(1, 9)
            }
            with (
                patch(
                    "plom_server.Identify.services.id_reader.PlomDigitServiceClient",
                    return_value=client,
                ) as client_constructor,
                patch.object(
                    IDBoxProcessorService,
                    "resize_ID_box_and_extract_digit_strip",
                    return_value=object(),
                ),
                patch.object(
                    IDBoxProcessorService,
                    "get_digit_images",
                    return_value=[object()] * 8,
                ),
                patch.object(
                    IDBoxProcessorService,
                    "encode_digit_image_as_png",
                    return_value=b"png",
                ),
            ):
                result = IDBoxProcessorService.get_or_compute_probability_heatmaps(
                    {paper.paper_number: id_box_file}
                )

            self.assertEqual(result, {paper.paper_number: new_probabilities})
            client_constructor.assert_called_once_with(
                "https://ml.example",
                token="test-token",
                timeout=12.0,
            )
            client.check_ready.assert_called_once_with()
            client.predict_digits.assert_called_once()
            saved = IDPredictionHeatmap.objects.get(paper=paper)
            self.assertEqual(
                saved.source_image_hash,
                IDBoxProcessorService.hash_id_box_image(id_box_file),
            )
            self.assertEqual(saved.probabilities, new_probabilities)
