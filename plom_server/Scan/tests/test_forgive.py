# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Colin B. Macdonald
# Copyright (C) 2025-2026 Aidan Murphy

from django.contrib.auth.models import User
from django.core.exceptions import ObjectDoesNotExist
from django.test import TestCase
from model_bakery import baker

from plom_server.Papers.models import Bundle, FixedPage, Image, Paper, PaperSegment
from plom_server.TestingSupport.utils import config_test
from ..services import ForgiveMissingService, ManageDiscardService


class TestForgiveMissingService(TestCase):

    @config_test({"test_spec": "demo", "num_to_produce": 5})
    def setUp(self) -> None:
        pass

    def test_subs_bundle_no_images(self) -> None:
        self.assertEqual(ForgiveMissingService.get_list_of_all_missing_dnm_pages(), [])

    def test_subs_bundle_no_bundle(self) -> None:
        with self.assertRaises(Bundle.DoesNotExist):
            ForgiveMissingService.get_substitute_image(7, 4)

    def test_subs_bundle_get_non_existant_paper(self) -> None:
        with self.assertRaisesRegex(ValueError, "Paper 7 does not exist"):
            ForgiveMissingService.get_substitute_page_info(7, 4)
        user: User = baker.make(User)
        with self.assertRaisesRegex(ValueError, "Paper 7 does not exist"):
            ForgiveMissingService.forgive_missing_fixed_page(user, 7, 4)

    def test_subs_bundle_get_non_existant_page(self) -> None:
        with self.assertRaisesRegex(
            ValueError, "Page 4567.*defined for this assessment"
        ):
            ForgiveMissingService.get_substitute_page_info(5, 4567)

    def test_subs_bundle_no_bundle_erase(self) -> None:
        ForgiveMissingService.erase_all_substitute_images_and_their_bundle()


class TestForgiveService(TestCase):

    @config_test({"test_spec": "demo", "num_to_produce": 5, "test_sources": "demo"})
    def setUp(self) -> None:
        pass

    def test_subs_bundle_get_subs_bundle_not_made(self) -> None:
        user: User = baker.make(User)
        with self.assertRaisesRegex(Bundle.DoesNotExist, "not yet created"):
            ForgiveMissingService.forgive_missing_fixed_page(user, 1, 4)
        ForgiveMissingService.create_system_bundle_of_substitute_pages()
        ForgiveMissingService.forgive_missing_fixed_page(user, 1, 4)

    def test_subs_bundle_create_and_erase(self) -> None:
        ForgiveMissingService.create_system_bundle_of_substitute_pages()
        ForgiveMissingService.erase_all_substitute_images_and_their_bundle()

    def test_discard_and_then_forgive_missing(self) -> None:
        bundle = baker.make(Bundle, pdf_hash="qwerty")
        user: User = baker.make(User)

        ForgiveMissingService.create_system_bundle_of_substitute_pages()

        pn = 2
        pg = 3
        paper = Paper.objects.get(paper_number=pn)
        paperseg = PaperSegment.objects.get(paper=paper, question_index=1)
        fp = baker.make(FixedPage, page_number=pg)
        fp.paper_segments.add(paperseg)

        img = baker.make(Image, bundle=bundle, bundle_order=0)
        fp.image = img
        fp.save()

        # setup complete, now test

        with self.assertRaisesRegex(ValueError, "already a FixedPage"):
            ForgiveMissingService.forgive_missing_fixed_page(user, pn, pg)

        orig_fp_id = fp.id

        # ensure the fixed page isn't there anymore, by discarding it
        ManageDiscardService().discard_pushed_fixed_page(user, fp.pk)
        with self.assertRaises(ObjectDoesNotExist):
            FixedPage.objects.get(paper_segments__paper=paper, page_number=pg)

        ForgiveMissingService.forgive_missing_fixed_page(user, pn, pg)
        fp = FixedPage.objects.get(paper_segments__paper=paper, page_number=pg)
        img = fp.image

        # some checks about the image name, ensure the substitution really happened
        self.assertTrue("__forgive" in img.original_name)
        self.assertTrue(f"p{pg}" in img.original_name)
        self.assertNotEqual(fp.id, orig_fp_id)

        info = ForgiveMissingService.get_substitute_page_info(pn, pg)
        self.assertTrue("QUESTION" in info["kinds"])
        self.assertEqual(len(info["kinds"]), 1)
        self.assertEqual(info["paper_number"], pn)
        self.assertEqual(info["page_number"], pg)


class TestForgiveServiceSharedPages(TestCase):

    @config_test(
        {
            "test_spec": "spec_with_shared_pages.toml",
            "num_to_produce": 5,
            "test_sources": "demo",
        }
    )
    def setUp(self) -> None:
        pass

    def test_discard_and_then_forgive_missing_shared_page(self) -> None:
        """Test discard and forgive.

        Very similar to the non-shared pages test, but we confirm
        everything works as expected
        """
        bundle = baker.make(Bundle, pdf_hash="qwerty")
        user: User = baker.make(User)

        ForgiveMissingService.create_system_bundle_of_substitute_pages()

        pn = 2
        pg = 3
        paper = Paper.objects.get(paper_number=pn)
        paperseg = PaperSegment.objects.get(paper=paper, question_index=1)
        fp = baker.make(FixedPage, page_number=pg)
        fp.paper_segments.add(paperseg)

        img = baker.make(Image, bundle=bundle, bundle_order=0)
        fp.image = img
        fp.save()

        # setup complete, now test

        with self.assertRaisesRegex(ValueError, "already a FixedPage"):
            ForgiveMissingService.forgive_missing_fixed_page(user, pn, pg)

        orig_fp_id = fp.id

        # ensure the fixed page isn't there anymore, by discarding it
        ManageDiscardService().discard_pushed_fixed_page(user, fp.pk)
        with self.assertRaises(ObjectDoesNotExist):
            FixedPage.objects.get(paper_segments__paper=paper, page_number=pg)

        ForgiveMissingService.forgive_missing_fixed_page(user, pn, pg)
        fps = FixedPage.objects.filter(
            paper_segments__paper=paper, page_number=pg
        ).distinct()
        self.assertEqual(len(fps), 1)
        fp = fps.first()
        img = fp.image

        # some checks about the image name, ensure the substitution really happened
        self.assertTrue("__forgive" in img.original_name)
        self.assertTrue(f"p{pg}" in img.original_name)
        self.assertNotEqual(fp.id, orig_fp_id)

        info = ForgiveMissingService.get_substitute_page_info(pn, pg)
        self.assertTrue("QUESTION" in info["kinds"])
        self.assertEqual(len(info["kinds"]), 1)
        self.assertEqual(info["paper_number"], pn)
        self.assertEqual(info["page_number"], pg)


class TestForgiveServiceSharedPagesMixedVersions(TestCase):

    @config_test(
        {
            "test_spec": "spec_with_shared_pages.toml",
            "test_sources": "demo",
            "qvmap": "shared_page_mixed_version_qvmap.csv",
        }
    )
    def setUp(self) -> None:
        pass

    def test_forgive_page_3_multiversioned(self) -> None:
        ForgiveMissingService.create_system_bundle_of_substitute_pages()
        # paper 1 pg 3 has version 1 for all 3 questions
        ForgiveMissingService.get_substitute_page_info(1, 3)
        # but paper 4 pg 3 has mixed versions, still works
        info = ForgiveMissingService.get_substitute_page_info(4, 3)
        # confirm the substitute image is the generic one
        img_id = info["substitute_image_pk"]
        img = ForgiveMissingService.get_generic_substitute_image()
        self.assertEqual(img_id, img.id)
