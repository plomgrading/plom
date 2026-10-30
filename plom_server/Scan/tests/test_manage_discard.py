# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2023-2024 Andrew Rechnitzer
# Copyright (C) 2023-2026 Colin B. Macdonald
# Copyright (C) 2025-2026 Aidan Murphy

from django.test import TestCase
from django.contrib.auth.models import User
from django.core.exceptions import ObjectDoesNotExist
from model_bakery import baker

from plom_server.TestingSupport.utils import config_test
from plom_server.Identify.models import PaperIDTask
from plom_server.Mark.models import MarkingTask
from plom_server.Papers.models import (
    DiscardPage,
    Image,
    FixedPage,
    MobilePage,
    Paper,
    PaperSegment,
)
from plom_server.Papers.services import SpecificationService
from ..services import ManageDiscardService


# TODO: many of these tests don't check everything they should.
# database structure is in flux, so Aidan doesn't want to fix
# them, but maybe he should anyways.
class TestManageDiscard(TestCase):
    """Tests for Scan.services.ManageDiscardService."""

    mds = ManageDiscardService()

    @config_test(
        {
            "test_spec": "demo",
            "test_sources": "demo",
            "classlist": "demo",
            "num_to_produce": 2,
            "auto_init_tasks": True,
        }
    )
    def setUp(self) -> None:
        self.user0: User = baker.make(User, username="user0")
        self.paper1 = Paper.objects.get(paper_number=1)

        tasks = MarkingTask.objects.all()
        papers = Paper.objects.all()
        for paper in papers[0:6]:
            for j in range(1, 2):
                task = tasks.get(paper=paper, question_index=j)
                task.status = MarkingTask.COMPLETE
                task.save()

        # make a spec and a paper
        paper_segments = PaperSegment.objects.filter(paper=self.paper1)

        self.img1 = baker.make(Image)

        spec = SpecificationService.get_the_spec()

        # quick and nasty paper pushed
        # this is abhorrently inefficient (generates many db queries)
        page_count = 0
        for pagenum in SpecificationService.get_list_of_pages():
            fp = baker.make(FixedPage, page_number=pagenum, image=self.img1)
            if pagenum == spec["id"]:
                seg = paper_segments.get(segment_type=PaperSegment.ID)
                fp.paper_segment.add(seg)
            if pagenum in spec["doNotMarkPages"]:
                seg = paper_segments.get(segment_type=PaperSegment.DNM)
                fp.paper_segment.add(seg)
            for qidx_str, q_dict in spec["question"].items():
                if pagenum not in q_dict["pages"]:
                    continue
                seg = paper_segments.get(question_index=int(qidx_str))
                fp.paper_segment.add(seg)
            page_count += 1

        mp = baker.make(MobilePage, image=self.img1)
        page_count += 1
        mp.paper_segment.add(
            PaperSegment.objects.get(paper=self.paper1, question_index=1)
        )
        mp.paper_segment.add(
            PaperSegment.objects.get(paper=self.paper1, question_index=2)
        )

        self.page_count = page_count

        return super().setUp()

    def test_discard_idpage(self) -> None:
        # TODO: check that this does anything
        id1 = FixedPage.objects.get(paper_segment__segment_type=PaperSegment.ID)
        self.mds.discard_pushed_fixed_page(self.user0, id1.pk, dry_run=False)

    def test_discard_dnm(self) -> None:
        # TODO: check that this does anything
        dnm1 = FixedPage.objects.filter(
            paper_segment__segment_type=PaperSegment.DNM
        ).first()
        self.mds.discard_pushed_fixed_page(self.user0, dnm1.pk, dry_run=False)

    def test_discard_questionpage(self) -> None:
        # TODO: check that this does anything
        qp1 = FixedPage.objects.filter(paper_segment__question_index=1).first()
        self.mds.discard_pushed_fixed_page(self.user0, qp1.pk, dry_run=False)

    def test_discard_fixedpage_exceptions(self) -> None:
        # find the largest pk and increase by 1 to get a PK that is not in the table
        pk_not_there = FixedPage.objects.latest("pk").pk + 1
        with self.assertRaisesRegex(ValueError, "does not exist"):
            self.mds.discard_pushed_fixed_page(self.user0, pk_not_there, dry_run=False)

    def test_discard_mobile_page(self) -> None:
        """Test discard_mobile_page."""
        pk_not_there = MobilePage.objects.latest("pk").pk + 1

        self.assertRaises(
            ValueError,
            self.mds.discard_pushed_mobile_page,
            self.user0,
            pk_not_there,
            dry_run=False,
        )

    def test__discard_mobile_page(self) -> None:
        """Test _discard_mobile_page.

        `refresh_from_db` is sort of like 'assert_exists'.
        """
        mp1 = MobilePage.objects.get(
            paper_segment__paper=self.paper1, paper_segment__question_index=1
        )
        mp_img = mp1.image
        task1 = MarkingTask.objects.get(paper=self.paper1, question_index=1)
        self.assertEqual(task1.status, MarkingTask.COMPLETE)

        # this should:
        # (1) out of date the associated marking task
        # (2) delete the mobile page
        # (3) create a Discard page
        self.mds._discard_mobile_page(self.user0, mp1)
        task1.refresh_from_db()
        self.assertEqual(task1.status, MarkingTask.OUT_OF_DATE)
        with self.assertRaises(MobilePage.DoesNotExist):
            mp1.refresh_from_db()
        self.assertEqual(DiscardPage.objects.filter(image=mp_img).count(), 1)

    def test_discard_image_from_pk(self) -> None:
        fps = FixedPage.objects.filter(image=self.img1)
        fp_count = len(fps)

        mps = MobilePage.objects.filter(image=self.img1)
        mp_count = len(mps)

        pk_not_there = Image.objects.latest("pk").pk + 1
        # test when no such image
        self.assertRaises(
            ValueError, self.mds.discard_pushed_image_from_pk, self.user0, pk_not_there
        )

        self.assertFalse(fp_count == 0)
        self.assertFalse(mp_count == 0)
        self.mds.discard_pushed_image_from_pk(self.user0, self.img1.pk)
        # test all fps and mps are discarded
        self.assertFalse(FixedPage.objects.filter(image=self.img1).exists())
        self.assertFalse(MobilePage.objects.filter(image=self.img1).exists())
        self.assertEqual(
            DiscardPage.objects.filter(image=self.img1).count(), fp_count + mp_count
        )

    def test_reassign_discard_page_to_mobile_single_question(self) -> None:
        img1 = baker.make(Image)
        disc1 = baker.make(DiscardPage, image=img1)
        disc1_id = disc1.id
        papernum = 1
        qidx = 1

        seg = PaperSegment.objects.get(
            paper__paper_number=papernum, question_index=qidx
        )
        prior_mpage_count = seg.mobilepage_set.count()

        self.mds._assign_discard_page_to_mobile_page(disc1.pk, papernum, [qidx])

        # ensure disc page no longer exists
        with self.assertRaises(ObjectDoesNotExist):
            DiscardPage.objects.get(id=disc1_id)

        # confirm mobile page correctly assigned
        seg = PaperSegment.objects.get(
            paper__paper_number=papernum, question_index=qidx
        )
        self.assertEqual(seg.mobilepage_set.count(), prior_mpage_count + 1)
        self.assertEqual(seg.mobilepage_set.latest("id").image.id, img1.id)

    def test_reassign_discard_page_to_mobile_multi_question(self) -> None:
        MobilePage.objects.all().delete()

        img1 = baker.make(Image)
        disc1 = baker.make(DiscardPage, image=img1)
        disc1_id = disc1.id
        papernum = 1
        qidx_list = [1, 2]

        # confirm no mobile pages beforehand
        for qidx in qidx_list:
            seg = PaperSegment.objects.get(
                paper__paper_number=papernum, question_index=qidx
            )
            self.assertFalse(seg.mobilepage_set.exists())

        self.mds._assign_discard_page_to_mobile_page(disc1.pk, papernum, qidx_list)

        # ensure disc page no longer exists
        with self.assertRaises(ObjectDoesNotExist):
            DiscardPage.objects.get(id=disc1_id)

        # confirm mobile page correctly assigned
        for qidx in qidx_list:
            seg = PaperSegment.objects.get(
                paper__paper_number=papernum, question_index=qidx
            )
            self.assertEqual(seg.mobilepage_set.count(), 1)
            self.assertEqual(seg.mobilepage_set.first().image.id, img1.id)

    def test_reassign_discard_to_mobile_non_existent(self) -> None:
        """DiscardPage is non-existent."""
        img1 = baker.make(Image)
        baker.make(DiscardPage, image=img1)

        pk_not_there = DiscardPage.objects.latest("pk").pk + 1
        with self.assertRaisesRegex(ValueError, "Cannot find"):
            self.mds._assign_discard_page_to_mobile_page(pk_not_there, 1, [1])

    def test_reassign_discard_page_to_mobile_dnm(self) -> None:
        img1 = baker.make(Image)
        disc1 = baker.make(DiscardPage, image=img1)
        disc1_id = disc1.id
        papernum = 1

        # confirm no mobile DNM pages beforehand
        seg = PaperSegment.objects.get(
            paper__paper_number=1, segment_type=PaperSegment.DNM
        )
        prior_mpage_count = seg.mobilepage_set.count()

        # [] means dnm
        self.mds._assign_discard_page_to_mobile_page(
            disc1.pk,
            papernum,
            [],
        )

        # ensure disc page no longer exists
        with self.assertRaises(ObjectDoesNotExist):
            DiscardPage.objects.get(id=disc1_id)

        # check mobile was created, and it points to the correct DNM segment
        seg = PaperSegment.objects.get(
            paper__paper_number=papernum, segment_type=PaperSegment.DNM
        )
        self.assertEqual(seg.mobilepage_set.count(), prior_mpage_count + 1)
        self.assertEqual(seg.mobilepage_set.first().image.id, img1.id)

    def test_reassign_discard_to_fixed(self) -> None:
        FixedPage
        img1 = baker.make(Image)
        img2 = baker.make(Image)
        img3 = baker.make(Image)
        disc1 = baker.make(DiscardPage, image=img1)
        disc2 = baker.make(DiscardPage, image=img2)
        disc3 = baker.make(DiscardPage, image=img3)

        seg = PaperSegment.objects.get(paper__paper_number=1, question_index=1)
        qp3 = seg.fixedpage_set.get(page_number=3)

        pk_not_there = DiscardPage.objects.latest("pk").pk + 1
        # try with non-existent image pk
        self.assertRaises(
            ValueError,
            self.mds.assign_discard_page_to_fixed_page,
            self.user0,
            pk_not_there,
            1,
            1,
        )
        # try to assign to a page which already exists
        self.assertRaises(
            ValueError,
            self.mds.assign_discard_page_to_fixed_page,
            self.user0,
            disc1.pk,
            self.paper1.paper_number,
            qp3.page_number,
        )
        # now assign to a question page
        self.mds.assign_discard_page_to_fixed_page(
            self.user0,
            disc1.pk,
            2,
            4,
        )
        # and an ID-page
        self.mds.assign_discard_page_to_fixed_page(self.user0, disc2.pk, 2, 1)
        # and a DNM-page
        self.mds.assign_discard_page_to_fixed_page(self.user0, disc3.pk, 2, 2)

    def test_some_reassign_exceptions(self) -> None:
        # there are no discard pages, so can choose pk = 17 and it won't be there.
        pk_not_there = 17
        page_not_there = 12000  # this is lazy, should check spec
        # test non-existent discardpage
        self.assertRaises(
            ValueError,
            self.mds.assign_discard_page_to_fixed_page,
            self.user0,
            pk_not_there,
            1,
            1,
        )
        self.assertRaises(
            ValueError,
            self.mds._assign_discard_page_to_mobile_page,
            pk_not_there,
            1,
            1,
        )
        dp1 = baker.make(DiscardPage)
        # test non-existent paper
        paper_not_there = Paper.objects.latest("paper_number").paper_number + 1
        self.assertRaises(
            ValueError,
            self.mds.assign_discard_page_to_fixed_page,
            self.user0,
            dp1.pk,
            paper_not_there,
            1,
        )
        self.assertRaises(
            ValueError,
            self.mds._assign_discard_page_to_mobile_page,
            dp1.pk,
            paper_not_there,
            1,
        )
        # test non-existent fixed page.
        self.assertRaises(
            KeyError,
            self.mds.assign_discard_page_to_fixed_page,
            self.user0,
            dp1.pk,
            1,
            page_not_there,
        )

    def test_discard_whole_paper_by_number_standard(self) -> None:
        """Test discarding a whole paper."""
        idtask = PaperIDTask.objects.get(paper=self.paper1)
        idtask.status = PaperIDTask.COMPLETE
        idtask.save()

        marking_tasks = MarkingTask.objects.all().filter(paper=self.paper1)
        for mt in marking_tasks:
            mt.status = MarkingTask.COMPLETE
            mt.save()

        # this is for (4) below - confirm 0 discard pages
        self.assertFalse(DiscardPage.objects.filter(image=self.img1).exists())

        # we are checking:
        # (1) id task is invalidated
        # (2) marking tasks are invalidated
        # (3) Fixed pages and MobilePages have been deleted
        # (4) a discard page is created for each Fixed and Mobile Page
        self.mds.discard_whole_paper_by_number(
            self.user0, self.paper1.paper_number, dry_run=False
        )

        # (1)
        idtask.refresh_from_db()
        assert idtask.status == PaperIDTask.OUT_OF_DATE, f"task status:{idtask.status}"

        # (2)
        marking_tasks = MarkingTask.objects.all().filter(paper=self.paper1)
        for mt in marking_tasks:
            assert mt.status == MarkingTask.OUT_OF_DATE

        # (3)
        self.assertFalse(
            FixedPage.objects.filter(paper_segment__paper=self.paper1).exists()
        )
        self.assertFalse(
            MobilePage.objects.filter(paper_segment__paper=self.paper1).exists()
        )

        # (4)
        self.assertEqual(
            DiscardPage.objects.filter(image=self.img1).count(), self.page_count
        )

    def test_discard_whole_paper_by_number_no_id(self) -> None:
        """Test discarding a whole paper without an id page.

        Homework workflows (as of early 2025) used Papers without
        ID pages. Confirm the ID task is still outdated.
        """
        idtask = PaperIDTask.objects.get(paper=self.paper1)
        idtask.status = PaperIDTask.COMPLETE
        idtask.save()

        marking_tasks = MarkingTask.objects.all().filter(paper=self.paper1)
        for mt in marking_tasks:
            mt.status = MarkingTask.COMPLETE
            mt.save()

        # this is for (4) below - confirm 0 discard pages
        self.assertFalse(DiscardPage.objects.filter(image=self.img1).exists())

        # we are checking:
        # (1) id task is invalidated
        # (2) marking tasks are invalidated
        # (3) Fixed pages and MobilePages have been deleted
        # (4) a discard page is created for each Fixed and Mobile Page
        self.mds.discard_whole_paper_by_number(
            self.user0, self.paper1.paper_number, dry_run=False
        )

        # (1)
        idtask.refresh_from_db()
        assert idtask.status == PaperIDTask.OUT_OF_DATE, f"task status:{idtask.status}"

        # (2)
        marking_tasks = MarkingTask.objects.all().filter(paper=self.paper1)
        for mt in marking_tasks:
            assert mt.status == MarkingTask.OUT_OF_DATE

        # (3)
        self.assertFalse(
            FixedPage.objects.filter(paper_segment__paper=self.paper1).exists()
        )
        self.assertFalse(
            MobilePage.objects.filter(paper_segment__paper=self.paper1).exists()
        )

        # (4)
        self.assertEqual(
            DiscardPage.objects.filter(image=self.img1).count(), self.page_count
        )
