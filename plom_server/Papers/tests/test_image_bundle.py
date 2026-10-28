# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2022-2023 Edith Coates
# Copyright (C) 2022-2025 Andrew Rechnitzer
# Copyright (C) 2023 Julian Lapenna
# Copyright (C) 2024-2026 Colin B. Macdonald
# Copyright (C) 2025-2026 Aidan Murphy

from django.test import TestCase
from model_bakery import baker
from pathlib import Path

from django.contrib.auth.models import User
from django.db import transaction

from plom_server.Base.models import BaseImage
from plom_server.Scan.models import StagingImage, StagingBundle
from plom_server.TestingSupport.utils import config_test
from ..services import ImageBundleService, SpecificationService
from ..models import Bundle, Image, FixedPage, MobilePage, Paper, PaperSegment


class ImageBundleTests(TestCase):
    """Tests for Papers.services.ImageBundelService."""

    @config_test({"test_spec": "demo", "num_to_produce": 10})
    def setUp(self) -> None:
        self.user: User = baker.make(User, username="testScanner")
        self.paper = Paper.objects.get(paper_number=1)
        # make a staged bundle with one known image.
        self.staged_bundle = baker.make(StagingBundle, pdf_hash="abcde", user=self.user)
        self.staged_baseimage = baker.make(
            BaseImage,
            image_hash="abcdef",
        )
        # supply p,p,v to this since we will need to cast it to a short-tpv code
        # and we don't (yet) fix maximum size of p,p,v in our models
        self.staged_known_image = baker.make(
            StagingImage,
            bundle=self.staged_bundle,
            bundle_order=1,
            baseimage=self.staged_baseimage,
            rotation=90,
            image_type=StagingImage.KNOWN,
            _create_files=True,  # argument to tell baker to actually make the file
            paper_number=17,
            page_number=2,
            version=3,
        )

        return super().setUp()

    def test_all_staged_imgs_valid(self) -> None:
        """Test ImageBundleService.all_staged_imgs_valid().

        If the input collection of staging images is empty, return True.
        If there are one or more images that are not "known" return False.
        Otherwise, return True.
        """
        ibs = ImageBundleService()
        imgs = StagingImage.objects.all()
        self.assertTrue(ibs.all_staged_imgs_valid(imgs))

        # make some known_pages
        for paper_num in range(2):
            for page_num in range(5):
                baker.make(
                    StagingImage,
                    parsed_qr={"NW": "Not empty!"},
                    image_type=StagingImage.KNOWN,
                    bundle=self.staged_bundle,
                    _create_files=True,
                    paper_number=paper_num,
                    page_number=page_num,
                    version=1,
                )
        imgs = StagingImage.objects.all()
        self.assertTrue(ibs.all_staged_imgs_valid(imgs))
        # add in an unread page
        baker.make(
            StagingImage,
            image_type=StagingImage.UNREAD,
            bundle=self.staged_bundle,
            _create_files=True,
        )
        imgs = StagingImage.objects.all()
        self.assertFalse(ibs.all_staged_imgs_valid(imgs))

    def test_find_internal_collisions(self) -> None:
        """Test ImageBundleService.find_internal_collisions()."""
        ibs = ImageBundleService()
        imgs = StagingImage.objects.all()
        res = ibs.find_internal_collisions(imgs)
        self.assertEqual(res, [])

        img1 = baker.make(
            StagingImage,
            image_type=StagingImage.KNOWN,
            bundle=self.staged_bundle,
            _create_files=True,
            paper_number=1,
            page_number=1,
            version=1,
        )
        imgs = StagingImage.objects.all()
        self.assertEqual(res, [])

        # Add one collision
        img2 = baker.make(
            StagingImage,
            image_type=StagingImage.KNOWN,
            bundle=self.staged_bundle,
            _create_files=True,
            paper_number=1,
            page_number=1,
            version=1,
        )
        imgs = StagingImage.objects.all()
        res = ibs.find_internal_collisions(imgs)
        self.assertEqual(res, [[img1.pk, img2.pk]])

        # Add more collisions
        img3 = baker.make(
            StagingImage,
            image_type=StagingImage.KNOWN,
            bundle=self.staged_bundle,
            _create_files=True,
            paper_number=1,
            page_number=1,
            version=1,
        )

        img4 = baker.make(
            StagingImage,
            image_type=StagingImage.KNOWN,
            bundle=self.staged_bundle,
            _create_files=True,
            paper_number=2,
            page_number=1,
            version=1,
        )

        img5 = baker.make(
            StagingImage,
            image_type=StagingImage.KNOWN,
            bundle=self.staged_bundle,
            _create_files=True,
            paper_number=2,
            page_number=1,
            version=1,
        )

        img6 = baker.make(
            StagingImage,
            image_type=StagingImage.KNOWN,
            bundle=self.staged_bundle,
            _create_files=True,
            paper_number=2,
            page_number=1,
            version=1,
        )

        imgs = StagingImage.objects.all()
        res = ibs.find_internal_collisions(imgs)
        set_res = set([frozenset(X) for X in res])
        # Make lists into sets in order to compare in an unordered-way.
        # need to use "frozenset" because python does not like sets of sets.
        self.assertEqual(
            set_res,
            set(
                [
                    frozenset([img1.pk, img2.pk, img3.pk]),
                    frozenset([img4.pk, img5.pk, img6.pk]),
                ]
            ),
        )

    def test_find_external_collisions(self) -> None:
        """Test ImageBundleService.find_external_collisions()."""
        res = ImageBundleService._find_external_collisions(StagingImage.objects.all())
        self.assertFalse(res.exists())

        baker.make(
            StagingImage,
            image_type=StagingImage.KNOWN,
            bundle=self.staged_bundle,
            _create_files=True,
            paper_number=2,
            page_number=1,
            version=1,
        )

        baker.make(
            StagingImage,
            image_type=StagingImage.KNOWN,
            bundle=self.staged_bundle,
            _create_files=True,
            paper_number=2,
            page_number=2,
            version=1,
        )

        baker.make(
            StagingImage,
            image_type=StagingImage.KNOWN,
            bundle=self.staged_bundle,
            _create_files=True,
            paper_number=2,
            page_number=3,
            version=1,
        )

        res = ImageBundleService._find_external_collisions(StagingImage.objects.all())
        self.assertFalse(res.exists())

        img4 = baker.make(Image)
        img5 = baker.make(Image)

        baker.make(Paper, paper_number=2)
        paper3 = baker.make(Paper, paper_number=3)
        baker.make(FixedPage, paper=paper3, page_number=1, image=img4)
        baker.make(FixedPage, paper=paper3, page_number=2, image=img5)

        res = ImageBundleService._find_external_collisions(StagingImage.objects.all())
        self.assertFalse(res.exists())

        # this isn't a collision, the FixedPage doesn't have a pushed image
        fixed_page1 = baker.make(FixedPage, paper=paper3, page_number=3, image=None)
        staging_image1 = baker.make(
            StagingImage,
            image_type=StagingImage.KNOWN,
            bundle=self.staged_bundle,
            _create_files=True,
            paper_number=3,
            page_number=3,
            version=1,
        )

        res = ImageBundleService._find_external_collisions(StagingImage.objects.all())
        self.assertFalse(res.exists())

        # now there's a collision
        fixed_page1.image = img5
        fixed_page1.save()

        res = ImageBundleService._find_external_collisions(StagingImage.objects.all())
        self.assertEqual(list(res), [staging_image1])

    def test_push_perfect_bundle(self) -> None:
        """Test that push_valid_bundle() works as intended with a valid staged bundle."""
        bundle = baker.make(StagingBundle, pdf_hash="abcdef", user=self.user)
        paper2 = baker.make(Paper, paper_number=2)
        paper3 = baker.make(Paper, paper_number=3)
        baker.make(
            FixedPage,
            page_type=FixedPage.QUESTIONPAGE,
            paper=paper2,
            page_number=1,
            question_index=1,
        )
        baker.make(FixedPage, page_type=FixedPage.DNMPAGE, paper=paper3, page_number=2)

        bimg1 = baker.make(BaseImage, image_hash="ghijk", _create_files=True)
        baker.make(
            StagingImage,
            bundle=bundle,
            parsed_qr={"NW": "abcde"},
            baseimage=bimg1,
            image_type=StagingImage.KNOWN,
            paper_number=2,
            page_number=1,
            version=1,
        )
        bimg2 = baker.make(BaseImage, image_hash="lmnop", _create_files=True)
        baker.make(
            StagingImage,
            bundle=bundle,
            parsed_qr={"NW": "abcde"},
            baseimage=bimg2,
            image_type=StagingImage.KNOWN,
            paper_number=3,
            page_number=2,
            version=1,
        )

        with transaction.atomic():
            ImageBundleService.push_valid_bundle(bundle, self.user)

        self.assertEqual(Bundle.objects.all()[0].pdf_hash, bundle.pdf_hash)
        self.assertEqual(
            Image.objects.get(
                fixedpage__page_number=1, fixedpage__paper=paper2
            ).baseimage.image_hash,
            bimg1.image_hash,
        )


class ImageBundleReadyTests(TestCase):
    """Test 'ready' checking functions."""

    # this is probably wrong, but works locally
    # fix later
    @config_test(
        {
            "test_spec": Path(
                "../../Preparation/useful_files_for_testing/spec_with_shared_pages.toml"
            ),
            "num_to_produce": 10,
        }
    )
    def setUp(self) -> None:
        # make a spec and a paper
        self.paper = Paper.objects.get(paper_number=1)
        paper_segments = PaperSegment.objects.filter(paper=self.paper)

        spec = SpecificationService.get_the_spec()

        # quick and nasty incomplete paper pushed
        # this is abhorrently inefficient (generates many db queries)
        for pagenum in [1, 2, 3, 6]:
            fp = baker.make(FixedPage, page_number=pagenum)
            if pagenum == spec["id"]:
                seg = paper_segments.get(segment_type=PaperSegment.ID)
                fp.paper_segment.add(seg)
            for qidx_str, q_dict in spec["question"].items():
                if pagenum not in q_dict["pages"]:
                    continue
                seg = paper_segments.get(question_index=int(qidx_str))
                fp.paper_segment.add(seg)
            # we should also be doing the dnm segment (page 2), but I don't care

        # questions that are ready: 1,2,5
        # questions that are not ready: 3,4
        return super().setUp()

    def test_check_if_paper_question_pairs_ready(self) -> None:
        pq_pairs = [
            (self.paper.paper_number, 1),
            (self.paper.paper_number, 2),
            (self.paper.paper_number, 3),
            (self.paper.paper_number, 4),
            (self.paper.paper_number, 5),
        ]
        pair_ready = ImageBundleService.check_if_paper_question_pairs_ready(pq_pairs)
        self.assertTrue(pair_ready[(self.paper.paper_number, 1)])
        self.assertTrue(pair_ready[(self.paper.paper_number, 2)])
        self.assertFalse(pair_ready[(self.paper.paper_number, 3)])
        self.assertFalse(pair_ready[(self.paper.paper_number, 4)])
        self.assertTrue(pair_ready[(self.paper.paper_number, 5)])

    def test_paper_question_pairs_ready_ValueError(self) -> None:
        with self.assertRaises(ValueError):
            ImageBundleService.check_if_paper_question_pairs_ready(
                [
                    (self.paper.paper_number, 42),
                ]
            )

    def test__get_ready_paper_segments(self) -> None:
        ibs = ImageBundleService()
        ready_segments = PaperSegment.objects.filter(
            paper=self.paper, question_index__in=[1, 2, 5]
        )
        ready_segments = sorted(list(ready_segments), key=lambda x: x.id)
        fetched_segments = sorted(
            list(ibs._get_ready_paper_segments()), key=lambda x: x.id
        )
        self.assertTrue(fetched_segments == ready_segments)

        # q index 4 has one fixed page present and one missing, i.e. not ready
        # adding a mobilepage shouldn't cause it to be ready
        mp = baker.make(MobilePage)
        mp.paper_segment.add(
            PaperSegment.objects.get(paper=self.paper, question_index=4)
        )

        fetched_segments = sorted(
            list(ibs._get_ready_paper_segments()), key=lambda x: x.id
        )
        self.assertTrue(fetched_segments == ready_segments)
