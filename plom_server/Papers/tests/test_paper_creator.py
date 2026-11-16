# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2022 Edith Coates
# Copyright (C) 2023 Andrew Rechnitzer
# Copyright (C) 2023 Julian Lapenna
# Copyright (C) 2023-2026 Colin B. Macdonald
# Copyright (C) 2026 Aidan Murphy

from django.test import TestCase
from django.db import IntegrityError
from model_bakery import baker

from plom_server.TestingSupport.utils import config_test
from ..services import PaperCreatorService
from ..models import Paper, PaperSegment, FixedPage, Specification


class PaperCreatorTests(TestCase):
    """Tests for services.PaperCreatorService."""

    @config_test({"test_spec": "demo"})
    def setUp(self):
        return super().setUp()

    def get_n_models(self):
        """Helper function for getting the current number of papers/pages."""
        count_dict = {
            "papers": Paper.objects.all().count(),
            "paper_segments": PaperSegment.objects.all().count(),
            "fixed_pages": FixedPage.objects.all().count(),
        }

        return count_dict

    def test_create_with_qvmapping(self) -> None:
        """Basic tests for creating paper tables."""
        qv_map = {1: 2, 2: 1, 3: 1}
        PaperCreatorService._create_single_paper_from_qvmapping_and_pages(1, qv_map)

        count_dict = self.get_n_models()

        self.assertEqual(count_dict["papers"], 1)
        self.assertEqual(count_dict["paper_segments"], 5)
        self.assertEqual(count_dict["fixed_pages"], 0)

        paper = Paper.objects.get(paper_number=1)

        q_1 = PaperSegment.objects.get(
            paper=paper,
            question_index=1,
            segment_type=PaperSegment.QUESTION,
        )
        self.assertEqual(q_1.version, 2)

        q_2 = PaperSegment.objects.get(
            paper=paper,
            question_index=2,
            segment_type=PaperSegment.QUESTION,
        )
        self.assertEqual(q_2.version, 1)

        q_3 = PaperSegment.objects.get(
            paper=paper,
            question_index=3,
            segment_type=PaperSegment.QUESTION,
        )
        self.assertEqual(q_3.version, 1)

    def test_remake_paper_raises(self) -> None:
        """Test creating paper tables raises an IntegrityError if called on a paper that already exists."""
        qv_map = {1: 2, 2: 1, 3: 1}
        PaperCreatorService._create_single_paper_from_qvmapping_and_pages(1, qv_map)

        with self.assertRaises(IntegrityError):
            PaperCreatorService._create_single_paper_from_qvmapping_and_pages(1, qv_map)

    def test__evacuate_qvmapping(self) -> None:
        """Test PaperCreatorService._evacuate_qvmapping()."""
        baker.make(Specification)

        paper = baker.make(Paper)
        baker.make(PaperSegment, paper=paper, segment_type=PaperSegment.ID)
        baker.make(PaperSegment, paper=paper, segment_type=PaperSegment.DNM)
        baker.make(PaperSegment, paper=paper, segment_type=PaperSegment.QUESTION)

        count_dict = self.get_n_models()

        self.assertEqual(count_dict["papers"], 1)
        self.assertEqual(count_dict["paper_segments"], 3)
        self.assertEqual(count_dict["fixed_pages"], 0)

        # this functions yields, so need to iterate
        for idx, papernum in PaperCreatorService._evacuate_qvmapping():
            pass

        count_dict = self.get_n_models()

        self.assertEqual(count_dict["papers"], 0)
        self.assertEqual(count_dict["paper_segments"], 0)
        self.assertEqual(count_dict["fixed_pages"], 0)

    def test__populate_from_qvmapping(self) -> None:
        """Test PaperCreatorService._populate_from_qvmapping()."""
        qv_map: dict[int, dict[int | str, int]] = {
            1: {1: 2, 2: 1, 3: 1},
            2: {1: 1, 2: 2, 3: 1},
            3: {1: 2, 2: 2, 3: 2},
        }

        # this functions yields, so need to iterate
        for idx, qv_row in PaperCreatorService._populate_from_qvmapping(qv_map):
            pass

        count_dict = self.get_n_models()

        self.assertEqual(count_dict["papers"], 3)
        self.assertEqual(count_dict["paper_segments"], 15)
        self.assertEqual(count_dict["fixed_pages"], 0)
