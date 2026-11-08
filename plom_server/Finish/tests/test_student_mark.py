# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Aidan Murphy
# Copyright (C) 2025-2026 Colin B. Macdonald

from django.contrib.auth.models import User
from django.test import TestCase
from model_bakery import baker

from plom_server.TestingSupport.utils import config_test
from plom_server.Papers.models import (
    Bundle,
    FixedPage,
    Image,
    MobilePage,
    Paper,
    PaperSegment,
)
from plom_server.Papers.services import SpecificationService
from plom_server.Mark.models import MarkingTask
from plom_server.Scan.services import ManageDiscardService
from ..services import StudentMarkService


class TestStudentMarkService(TestCase):
    """Tests for StudentMarkService."""

    @config_test(
        {
            "test_spec": "demo",
            "test_sources": "demo",
            "classlist": "demo",
            "num_to_produce": 10,
            "auto_init_tasks": True,
        }
    )
    def setUp(self) -> None:
        self.user0: User = baker.make(User, username="user0")
        # make a spec and a paper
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

    def test_is_paper_marked(self) -> None:
        """Are all questions in a paper marked."""
        # papers 1-5 are "marked"
        # papers 6-8 are "unmarked"
        # papers 9, 10 are "unmarked"
        tasks = MarkingTask.objects.all()
        papers = Paper.objects.all()
        for paper in papers[0:6]:
            for j in range(1, 4):
                task = tasks.get(paper=paper, question_index=j)
                task.status = MarkingTask.COMPLETE
                task.save()
        for paper in papers[6:9]:
            for j in range(1, 3):
                task = tasks.get(paper=paper, question_index=j)
                task.status = MarkingTask.COMPLETE
                task.save()

        for i in range(0, 6):
            assert StudentMarkService.is_paper_marked(papers[i])
        for i in range(6, 10):
            assert not StudentMarkService.is_paper_marked(papers[i])

    def test_are_all_papers_marked(self) -> None:
        """Are all questions on all (relevant) papers marked?"""
        # TODO: include this in config_test decorator
        ord = 0
        papers = Paper.objects.all()
        self.bundle = baker.make(
            Bundle,
            pdf_hash="qwerty",
        )
        # We need each paper to have at least one fixed or mobile page associated
        # so they are returned in queries of "used" papers.
        for paper in papers:
            for qn in [1]:
                ord += 1
                img = baker.make(Image, bundle=self.bundle, bundle_order=ord)
                mp = baker.make(MobilePage, image=img)
                mp.paper_segments.add(
                    PaperSegment.objects.get(paper=paper, question_index=qn)
                )

        # all papers unmarked
        assert not StudentMarkService.are_all_papers_marked()
        # papers 1-5 are "marked"
        # papers 6-8 are "unmarked"
        # papers 9, 10 are "unmarked"
        tasks = MarkingTask.objects.all()
        papers = Paper.objects.all()
        for paper in papers[0:6]:
            for j in range(1, 4):
                task = tasks.get(paper=paper, question_index=j)
                task.status = MarkingTask.COMPLETE
                task.save()
        for paper in papers[6:9]:
            for j in range(1, 3):
                task = tasks.get(paper=paper, question_index=j)
                task.status = MarkingTask.COMPLETE
                task.save()
        assert not StudentMarkService.are_all_papers_marked()
        # papers 1-5 are "marked"
        # papers 6-8 are "unmarked"
        # papers 9, 10 are "marked"
        # all papers have at least one question marked
        for paper in papers[9:11]:
            for j in range(1, 4):
                task = tasks.get(paper=paper, question_index=j)
                task.status = MarkingTask.COMPLETE
                task.save()
        assert not StudentMarkService.are_all_papers_marked()
        # all papers have all questions marked
        for paper in papers[1:11]:
            for j in range(1, 4):
                task = tasks.get(paper=paper, question_index=j)
                task.status = MarkingTask.COMPLETE
                task.save()
        assert StudentMarkService.are_all_papers_marked()

        # discard a paper - this will out of date marking tasks
        # but they belong to a paper which is now 'unused'
        ManageDiscardService().discard_whole_paper_by_number(
            self.user0, papers[9].paper_number
        )
        assert MarkingTask.objects.filter(status=MarkingTask.OUT_OF_DATE).exists()
        assert StudentMarkService.are_all_papers_marked()

        # out of date the first paper:
        for paper in papers[1:2]:
            for j in [1]:
                task = tasks.get(paper=paper, question_index=j)
                task.status = MarkingTask.OUT_OF_DATE
                task.save()
        assert not StudentMarkService.are_all_papers_marked()

    def test__get_marked_unmarked_paper_querysets(self) -> None:
        """Does it correctly fetch marked/unmarked papers?"""
        # copy pasted from another test case
        ord = 0
        papers = Paper.objects.all()
        self.bundle = baker.make(
            Bundle,
            pdf_hash="qwerty",
        )
        # We need each paper to have at least one fixed or mobile page associated
        # so they are returned in queries of "used" papers.
        for paper in papers:
            for qn in [1]:
                ord += 1
                img = baker.make(Image, bundle=self.bundle, bundle_order=ord)
                mp = baker.make(MobilePage, image=img)
                mp.paper_segments.add(
                    PaperSegment.objects.get(paper=paper, question_index=qn)
                )

        def check(marked_correct, unmarked_correct):
            marked_queryset, unmarked_queryset = (
                StudentMarkService._get_marked_unmarked_paper_querysets()
            )
            # equality checks between sets are unordered (and give better fail messages)
            self.assertEqual(set(marked_queryset), set(marked_correct))
            self.assertEqual(set(unmarked_queryset), set(unmarked_correct))

        # all papers unmarked
        check([], papers[0:10])

        # papers 1-5 are "marked"
        # papers 6-8 are "unmarked"
        # papers 9, 10 are "unmarked"
        tasks = MarkingTask.objects.all()
        for paper in papers[0:6]:
            for j in range(1, 4):
                task = tasks.get(paper=paper, question_index=j)
                task.status = MarkingTask.COMPLETE
                task.save()
        for paper in papers[6:9]:
            for j in range(1, 3):
                task = tasks.get(paper=paper, question_index=j)
                task.status = MarkingTask.COMPLETE
                task.save()
        check(papers[0:6], papers[6:11])

        # papers 1-5 are "marked"
        # papers 6-8 are "unmarked"
        # papers 9, 10 are "marked"
        # all papers have at least one question marked
        for paper in papers[9:11]:
            for j in range(1, 4):
                task = tasks.get(paper=paper, question_index=j)
                task.status = MarkingTask.COMPLETE
                task.save()
        check(papers[0:6] + papers[9:10], papers[6:9])

        # all papers have all questions marked
        for paper in papers[1:11]:
            for j in range(1, 4):
                task = tasks.get(paper=paper, question_index=j)
                task.status = MarkingTask.COMPLETE
                task.save()
        check(papers[0:11], [])

        # discard a paper - this will out of date marking tasks
        # but they belong to a paper which is now 'unused'
        ManageDiscardService().discard_whole_paper_by_number(
            self.user0, papers[9].paper_number
        )
        assert MarkingTask.objects.filter(status=MarkingTask.OUT_OF_DATE).exists()
        check(papers[0:9] + papers[10:11], [])

        # out of date the first paper:
        for paper in papers[0:1]:
            for j in [1]:
                task = tasks.get(paper=paper, question_index=j)
                task.status = MarkingTask.OUT_OF_DATE
                task.save()
        check(papers[1:9] + papers[10:11], papers[0:1])
        assert not StudentMarkService.are_all_papers_marked()
