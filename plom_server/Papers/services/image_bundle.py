# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2022-2023 Edith Coates
# Copyright (C) 2022-2023 Brennen Chiu
# Copyright (C) 2023-2025 Andrew Rechnitzer
# Copyright (C) 2023 Natalie Balashov
# Copyright (C) 2023 Julian Lapenna
# Copyright (C) 2024-2026 Colin B. Macdonald
# Copyright (C) 2025-2026 Aidan Murphy

from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import QuerySet, OuterRef, Exists, Q

from plom.common.exceptions import PlomPushCollisionException
from plom.common.misc_utils import format_int_list_with_runs
from plom_server.Scan.models import StagingImage, StagingBundle
from plom_server.Preparation.services import PapersPrinted
from ..models import (
    Bundle,
    Image,
    DiscardPage,
    CreateImageHueyTask,
    FixedPage,
    MobilePage,
    Paper,
    PaperSegment,
)
from ..models.paper_structure import MobilePageLink, FixedPageLink
from . import SpecificationService

from collections import defaultdict
from typing import Any


class ImageBundleService:
    """Class to encapsulate functions around validated page images and bundles."""

    @staticmethod
    def ensure_all_image_ids_exist(id_list: list[int]) -> None:
        """Raises a ValueError if one or more of the Image ids provided does not exist."""
        db_ids = Image.objects.filter(id__in=id_list).values_list("id", flat=True)
        missing = set(id_list) - set(db_ids)
        if missing:
            missing_strs = [str(x) for x in missing]
            raise ValueError(f"nonexistent image ids: {', '.join(missing_strs)}")

    @transaction.atomic
    def get_image_pushing_status(self, staged_image: StagingImage) -> str | None:
        """Return the status of a staged image's associated CreateImageHueyTask instance."""
        try:
            task_obj = CreateImageHueyTask.objects.get(staging_image=staged_image)
            return task_obj.status
        except CreateImageHueyTask.DoesNotExist:
            return None

    @transaction.atomic
    def get_image_pushing_message(self, staged_image: StagingImage) -> str | None:
        """Return the error message of a staged image's CreateImageHueyTask instance."""
        try:
            task_obj = CreateImageHueyTask.objects.get(staging_image=staged_image)
            return task_obj.message
        except CreateImageHueyTask.DoesNotExist:
            return None

    @transaction.atomic
    def is_image_pushing_in_progress(self, completed_images) -> bool:
        """Return True if at least one CreateImageHueyTask for a bundle has the status 'queued' or 'running'."""
        for img in completed_images:
            status = self.get_image_pushing_status(img)
            if status == "queued" or status == "running":
                return True
        return False

    @classmethod
    def push_valid_bundle(cls, staged_bundle: StagingBundle, user_obj: User) -> None:
        """Upload all the pages using bulk calls under certain assumptions.

        Assuming all of the pages in the bundle are valid (i.e. have a valid page number,
        paper number, and don't collide with any currently uploaded pages) upload all the pages
        using bulk ORM calls.

        0. Check that preparation has been finished
        1. Check that all the staging images have page numbers and paper numbers
        2. Check that no staging images collide with each other
        3. Check that no staging images collide with any uploaded images
        4. Bulk-create images

        Note: this does not wrap itself in a transaction: callers will need to be
        careful that they do so, b/c this uses `select_for_update()`.

        Raises:
            RuntimeError: an unexpected error, something we already checked
                has failed.
            PlomPushCollisionException
            ValueError
            ObjectDoesNotExist
        """
        if not PapersPrinted.have_papers_been_printed():
            raise RuntimeError("Papers have not yet been printed.")

        # Note: in arbitrary order, got confusing errors when I sorted here:
        # "ORDER BY not allowed in subqueries of compound statements."
        # Shall sort later..., probably less efficient that sorting here.
        bundle_images = StagingImage.objects.filter(
            bundle=staged_bundle
        ).prefetch_related("baseimage")

        # Staging has checked this - but we check again here to be very sure
        if not cls.all_staged_imgs_valid(bundle_images):
            raise RuntimeError("Some pages in this bundle do not have QR data.")

        # Staging has not checked this - we need to do it here
        collide = cls.find_internal_collisions(bundle_images)
        if len(collide) > 0:
            # just make a list of bundle-orders of the colliding images
            collide_error_list = [[Y.bundle_order for Y in X] for X in collide]
            raise PlomPushCollisionException(
                f"Some images within the staged bundle collide with each-other: {collide_error_list}"
            )

        # Staging has not checked this - we need to do it here
        colliding_stagingimages = cls._find_external_collisions(bundle_images)
        if len(collide) > 0:
            # just make a list of bundle-orders of the colliding images
            colliding_orders = sorted([X.bundle_order for X in colliding_stagingimages])
            collisions = format_int_list_with_runs(colliding_orders)
            raise PlomPushCollisionException(
                f"Some images in the staged bundle collide with uploaded pages: {collisions}"
            )

        uploaded_bundle = Bundle(
            name=staged_bundle.slug,
            pdf_hash=staged_bundle.pdf_hash,
            user=user_obj,
            staging_bundle=staged_bundle,
        )
        uploaded_bundle.save()

        # we create all the images as O(n) but then update
        # fixed-pages and associated structures in O(1) - I hope
        new_mobile_pages = []
        new_discard_pages = []
        new_fixed_pages = []
        # we need all the fixed pages will be touched by these new images
        # to get that we find all the papers that are touched and
        # then get **all** the fixed pages from those papers.
        paper_numbers = set(
            staged.paper_number
            for staged in bundle_images
            if staged.image_type == StagingImage.KNOWN
        )
        # query over this space, rather than all paper segments
        fixed_relevant_paper_segments = PaperSegment.objects.select_related(
            "paper"
        ).filter(paper__paper_number__in=paper_numbers)

        question_pages = SpecificationService.get_question_pages()

        # build a dict with paper/page as the key (i.e., FixedPage),
        # and the list of paper segments it should point to as the values
        paper_segment_dict = {}
        # questions
        for segment in fixed_relevant_paper_segments.filter(
            segment_type=PaperSegment.QUESTION
        ):
            qidx = segment.question_index
            pages = question_pages[qidx]
            for pagenum in pages:
                key = (segment.paper.paper_number, pagenum)
                paper_segment_dict.setdefault(key, []).append(segment)
        # id
        id_pages = [SpecificationService.get_id_page_number()]
        for segment in fixed_relevant_paper_segments.filter(
            segment_type=PaperSegment.ID
        ):
            for pagenum in id_pages:
                key = (segment.paper.paper_number, pagenum)
                paper_segment_dict.setdefault(key, []).append(segment)
        # dnm
        dnm_pages = SpecificationService.get_dnm_pages()
        for segment in fixed_relevant_paper_segments.filter(
            segment_type=PaperSegment.DNM
        ):
            for pagenum in dnm_pages:
                key = (segment.paper.paper_number, pagenum)
                paper_segment_dict.setdefault(key, []).append(segment)

        # now fetch the paper numbers relevant to mobile pages
        mobile_paper_numbers = set(
            staged.paper_number
            for staged in bundle_images
            if staged.image_type == StagingImage.EXTRA
        )
        # query over this space, rather than all paper segments
        mobile_relevant_paper_segments = PaperSegment.objects.select_related(
            "paper"
        ).filter(paper__paper_number__in=mobile_paper_numbers)

        # MobilePage ordering is effected by the order they are created, so loop
        # these in bundle order, and hope the bulk_create code below will be
        # actually respect that.  That is at least predictable.  See #3659 and
        # the comments in paper_structure.py.
        for staged in bundle_images.order_by("bundle_order"):
            # ensure that a pushed image has a defined rotation
            # hard-coded to set rotation=0 if no staging image rotation exists
            # the use of rotation=None for StagingImages is currently unused,
            # but could be in future for user scanning orientation default: see #1825 and #2050
            if staged.rotation is None:
                rot_to_push = 0
            else:
                rot_to_push = staged.rotation
            image = Image(
                bundle=uploaded_bundle,
                bundle_order=staged.bundle_order,
                original_name=staged.baseimage.image_file.name,
                baseimage=staged.baseimage,
                rotation=rot_to_push,
                parsed_qr=staged.parsed_qr,
            )
            image.save()

            if staged.image_type == StagingImage.KNOWN:
                # This handles all types of FixedPages: Question, ID and DNM
                new_fixed_pages.append(
                    {
                        "paper_segments": paper_segment_dict[
                            (staged.paper_number, staged.page_number)
                        ],
                        "image": image,
                        "page_number": staged.page_number,
                    }
                )

            elif staged.image_type == StagingImage.EXTRA:
                paper_segments = list(
                    mobile_relevant_paper_segments.filter(
                        paper__paper_number=staged.paper_number
                    )
                )
                user_chosen_paper_segments = []
                for seg in paper_segments:
                    if seg.question_index in staged.question_idx_list:
                        user_chosen_paper_segments.append(seg)
                # otherwise, if question index list empty, make a non-marked MobilePage
                if not staged.question_idx_list:
                    user_chosen_paper_segments.extend(
                        [
                            seg
                            for seg in paper_segments
                            if seg.segment_type == PaperSegment.DNM
                        ]
                    )

                new_mobile_pages.append(
                    {
                        "paper_segments": user_chosen_paper_segments,
                        "image": image,
                    }
                )
            elif staged.image_type == StagingImage.DISCARD:
                new_discard_pages.append(
                    DiscardPage(image=image, discard_reason=staged.discard_reason)
                )
            else:
                raise ValueError(
                    f"Pushed images must be known, extra or discards - found {staged.image_type}"
                )
        # many-to-many fields aren't handled efficiently by standard bulk create
        # so use custom functions
        cls.bulk_create_mobile_pages(new_mobile_pages)
        DiscardPage.objects.bulk_create(new_discard_pages)
        cls.bulk_create_fixed_pages(new_fixed_pages)

        from plom_server.Mark.services import MarkingTaskService
        from plom_server.Identify.services import IdentifyTaskService
        from plom_server.Identify.services import IDReaderService

        # bulk create the associated marking tasks in O(1)
        ready = cls._get_ready_questions_in_bundle(uploaded_bundle)
        MarkingTaskService.bulk_create_and_update_marking_tasks(ready)
        # bulk create the associated ID tasks in O(1).
        papers = list(cls._get_id_page_papers_in_bundle(uploaded_bundle))
        IdentifyTaskService.bulk_create_id_tasks(papers)
        # now create any prename-predictions
        IDReaderService.bulk_add_or_update_prename_ID_predictions(user_obj, papers)

    def get_staged_img_location(
        self, staged_image: StagingImage
    ) -> tuple[int | None, int | None]:
        """Get the image's paper number and page number from its QR code dict.

        TODO: this same thing is implemented in ScanService. We need to choose which one stays!

        Args:
            staged_image: A StagingImage instance

        Returns:
            (int or None, int or None): paper number and page number
        """
        if not staged_image.parsed_qr:
            return (None, None)

        # The values are the same in all of the child QR dicts, so it's safe to choose any
        any_qr = list(staged_image.parsed_qr.values())[0]
        paper_number = any_qr["paper_id"]
        page_number = any_qr["page_num"]

        return paper_number, page_number

    # TODO: why is this method here instead of in the staging code?
    @staticmethod
    @transaction.atomic
    def all_staged_imgs_valid(staged_imgs: QuerySet[StagingImage]) -> bool:
        """Check that all staged images in the bundle are ready to be uploaded.

        Each image must be "known" or "discard" or be
        "extra" with data. There can be no "unknown", "unread",
        "error" or "extra"-without-data.

        Args:
            staged_imgs: QuerySet, a list of all staged images for a bundle

        Returns:
            True if all images are valid, False otherwise.
        """
        # conflict if imported at top
        from plom_server.Scan.services import ScanService

        # while this is done by staging, we redo it here to be **very** sure.
        if staged_imgs.filter(
            image_type__in=[
                StagingImage.UNREAD,
                StagingImage.UNKNOWN,
                StagingImage.ERROR,
            ]
        ).exists():
            return False
        # All Extra images must be assigned
        extras = staged_imgs.filter(image_type=StagingImage.EXTRA)
        if not ScanService.do_all_these_extra_images_have_data(extras):
            return False
        # to do the complement of this search we'd need to count
        # knowns, discards and extra-with-data and make sure that
        # total matches number of pages in the bundle.
        return True

    @staticmethod
    @transaction.atomic
    def find_internal_collisions(
        staged_imgs: QuerySet[StagingImage],
    ) -> list[list[int]]:
        """Check for collisions *within* a bundle.

        Args:
            staged_imgs: QuerySet, a list of all staged images for a bundle

        Returns:
            A list of unordered collisions so that in each sub-list each image (as
            determined by its primary key) collides with others in that sub-list.
            Looks something like:
            ``[[StagingImage1.pk, StagingImage2.pk, StagingImage3.pk], ...]``
        """
        # temporary dict of (papernum, pagenum) to list of known-images
        known_imgs: dict[tuple[int, int], list[int]] = {}
        # if that list is 2 or more then that it is an internal collision.
        collisions = []

        # note - only known-images will create collisions.
        # extra pages and discards will never collide.
        for img in staged_imgs.filter(image_type=StagingImage.KNOWN):
            key = (img.paper_number, img.page_number)
            # append this image.primary-key to the list of images with that key
            known_imgs.setdefault(key, []).append(img.pk)
        for key, image_list in known_imgs.items():
            if len(image_list) == 1:  # no collision at this key
                continue
            collisions.append(image_list)

        return collisions

    @staticmethod
    @transaction.atomic
    def _find_external_collisions(
        staged_imgs: QuerySet[StagingImage],
    ) -> QuerySet[StagingImage]:
        """Check staged images for collisions with already pushed page images.

        Note that this function can only check unpushed StagedImages.
        If you ask about a pushed StagedImage, it will always be flagged
        as "colliding".

        Args:
            staged_imgs: A queryset of StagedImages.

        Returns:
            A queryset of any input StagedImages which collide with
            already pushed images. If there are no collisions, an
            empty queryset is returned.
        """
        # we want something like this:
        # SELECT *
        # FROM StagingImage INNER JOIN FixedPage
        # WHERE FixedPage.image IS NOT NULL
        # ON StagingImage.paper_number = FixedPage.paper_segments.paper.paper_number AND StagingImage.page_number = FixedPage.page_number;

        # Django can't construct direct JOINs unless there is an
        # explicit reference between each table (i.e., an FK connecting
        # them), so we need to do something less direct.

        # This is logically equivalent to the above query, but
        # not quite as efficient (it's still very efficient)
        fixed_pages = FixedPage.objects.filter(
            image__isnull=False,
            paper_segments__paper__paper_number=OuterRef("paper_number"),
            page_number=OuterRef("page_number"),
        )
        colliding_staged_imgs = staged_imgs.annotate(
            colliding=Exists(fixed_pages)
        ).filter(colliding=True)

        return colliding_staged_imgs

    @classmethod
    @transaction.atomic
    def _get_ready_questions_in_bundle(
        cls, bundle: Bundle
    ) -> list[tuple[int, int, int]]:
        """Find ready questions across all papers affected by this bundle.

        A question is ready when either it has all of its
        fixed-pages, or it has no fixed-pages but has some
        mobile-pages.

        Note: at any given time a paper could have some "ready" and "unready" questions.

        Args:
            bundle: a Bundle instance.

        Returns:
            A list containing tuples of paper_number, question_index, version,
            for each paper question pair that's 'ready'.
        """
        paper_segs_fixed = PaperSegment.objects.filter(
            fixedpage__image__bundle=bundle
        ).distinct()
        paper_segs_mobile = PaperSegment.objects.filter(
            mobilepage__image__bundle=bundle
        ).distinct()
        ready_paper_segs = cls._get_ready_paper_segments(
            papersegment_queryset=(paper_segs_fixed | paper_segs_mobile)
        )
        ready_pqv_list = []
        for seg in ready_paper_segs.select_related("paper"):
            ready_pqv_list.append(
                (seg.paper.paper_number, seg.question_index, seg.version)
            )

        return ready_pqv_list

    @staticmethod
    def _get_id_page_papers_in_bundle(bundle: Bundle) -> QuerySet[Paper]:
        """Get papers with ID pages in an uploaded bundle.

        Args:
            bundle: a Bundle instance.

        Returns:
            A queryset of the Papers with ID pages in the input bundle
        """
        id_bundle_segments = PaperSegment.objects.filter(
            fixedpage__image__bundle=bundle, segment_type=PaperSegment.ID
        )
        return Paper.objects.filter(pk__in=id_bundle_segments.values("paper_id"))

    @staticmethod
    def is_given_paper_ready_for_id_ing(paper_obj: Paper) -> bool:
        """Check if the id page of the given paper has an image and so is ready for id-ing.

        Args:
            paper_obj (Paper): the database paper to check

        Returns:
            bool: true when paper is ready for id-ing (ie the ID page has an image)
        """
        required_pages = [SpecificationService.get_id_page_number()]
        seg = PaperSegment.objects.get(paper=paper_obj, segment_type=PaperSegment.ID)
        for fp in seg.fixedpage_set.distinct():
            try:
                required_pages.remove(fp.page_number)
            except ValueError:
                pass
        # if required_pages empty, it's ready for marking
        return not required_pages

    @staticmethod
    def bulk_create_fixed_pages(fixed_page_dicts: list[dict[str, Any]]) -> None:
        """Create and save a large number of fixed pages efficiently.

        The many-to-many relationship with PaperSegment makes this tricky,
        you will likely need to read the django docs before editing this.

        Args:
            fixed_page_dicts: a list of dicts for each desired FixedPage.
                There should be a key for each field except PaperSegment,
                which should instead be key "paper_segments" with mapped
                to a list of existing PaperSegment db objects.
        """
        # https://stackoverflow.com/a/10116452
        # Many-to-many is always a junction table; Django abstracts
        # this away for the most part, but it can't do bulk create :(
        # We must deal with the junction table (FixedPageLink) ourselves

        # first make the FixedPage rows without paper_segments
        new_fixed_pages = [
            FixedPage(image=d["image"], page_number=d["page_number"])
            for d in fixed_page_dicts
        ]
        with transaction.atomic():
            fixed_page_objects = FixedPage.objects.bulk_create(new_fixed_pages)

            # now create the junction rows
            new_junction_rows = []
            # TODO: there's probably a better way to do this
            for fp_dict, fp_obj in zip(fixed_page_dicts, fixed_page_objects):
                for seg in fp_dict["paper_segments"]:
                    new_junction_rows.append(
                        FixedPageLink(paper_segment=seg, fixed_page=fp_obj)
                    )
            FixedPageLink.objects.bulk_create(new_junction_rows)
        return

    @staticmethod
    def bulk_create_mobile_pages(mobile_page_dicts: list[dict[str, Any]]) -> None:
        """Create and save a large number of mobile pages efficiently.

        The many-to-many relationship with PaperSegment makes this tricky,
        you will likely need to read the django docs before editing this.

        Args:
            mobile_page_dicts: a list of dicts for each desired MobilePage.
                There should be a key for each field except PaperSegment,
                which should instead be key "paper_segments" with mapped
                to a list of existing PaperSegment db objects.
        """
        # https://stackoverflow.com/a/10116452
        # Many-to-many is always a junction table; Django abstracts
        # this away for the most part, but it can't do bulk create :(
        # We must deal with the junction table (MobilePageLink) ourselves

        # first make the MobilePage rows without paper_segments
        new_mobile_pages = [MobilePage(image=d["image"]) for d in mobile_page_dicts]
        with transaction.atomic():
            mobile_page_objects = MobilePage.objects.bulk_create(new_mobile_pages)

            # now create the junction rows
            new_junction_rows = []
            # TODO: there's probably a better way to do this
            for mp_dict, mp_obj in zip(mobile_page_dicts, mobile_page_objects):
                for seg in mp_dict["paper_segments"]:
                    new_junction_rows.append(
                        MobilePageLink(paper_segment=seg, mobile_page=mp_obj)
                    )
            MobilePageLink.objects.bulk_create(new_junction_rows)
        return

    @staticmethod
    @transaction.atomic
    def _get_ready_paper_segments(
        *, papersegment_queryset: QuerySet[PaperSegment] | None = None
    ) -> QuerySet[PaperSegment]:
        """Get all paper question pairs that are ready for marking.

        This function queries database images directly to determine
        if a given paper has enough work submitted to be marked.
        It does **not** check if a question has already been marked,
        or if marking is in progress, for that you must query the
        relevant MarkingTask
        To be 'ready' for marking, a paper segment must either
          * have all its fixed pages with images (and any
            number of mobile pages), or
          * have no fixed pages with images but some mobile pages

        Keyword Args:
            papersegment_queryset: a queryset of PaperSegments to check, if
                you don't care about _all_ papersegments. If unspecified, it
                will check over all PaperSegments, but this may be unperformant.

        Returns:
            a queryset of QUESTION type PaperSegment objects which are ready for
            marking.
        """
        if papersegment_queryset is None:
            papersegment_queryset = PaperSegment.objects.all()
        papersegment_queryset = papersegment_queryset.filter(
            segment_type=PaperSegment.QUESTION
        )

        # Get the fixed pages and mobile pages via the link objects
        # prefetch_related is undesirable here, though there's probably
        # a better way to do this than the current implementation
        segment_fixed_pages = defaultdict(set)
        fixedpage_link_queryset = FixedPageLink.objects.filter(
            paper_segment__in=papersegment_queryset
        ).values_list("paper_segment_id", "fixed_page__page_number")
        for seg_id, page_num in fixedpage_link_queryset:
            segment_fixed_pages[seg_id].add(page_num)

        # We only care about the existence of a single mp attached to a given segment
        # but Aidan wanted symmetry between fixedpage and mobilepage
        segment_mobile_pages = defaultdict(set)
        mobilepage_link_queryset = MobilePageLink.objects.filter(
            paper_segment__in=papersegment_queryset
        ).values_list("paper_segment_id", "mobile_page_id")
        for seg_id, mp_id in mobilepage_link_queryset:
            segment_mobile_pages[seg_id].add(mp_id)

        qp_dict = SpecificationService.get_question_pages()

        ready_paper_seg_ids = []
        for paper_segment in papersegment_queryset:

            required_pages = qp_dict[paper_segment.question_index]
            fp_in_segment = list(segment_fixed_pages[paper_segment.id])

            # if all required fixed pages in segment
            if set(required_pages).issubset(fp_in_segment):
                ready_paper_seg_ids.append(paper_segment.id)
                continue

            # if some fixed pages, but not all, it's not ready
            # TODO: check whole paper for fixedpages, not just this question segment
            if fp_in_segment:
                continue

            # perhaps it's a homework page
            if segment_mobile_pages[paper_segment.id]:
                ready_paper_seg_ids.append(paper_segment.id)
                continue

        return PaperSegment.objects.filter(id__in=ready_paper_seg_ids)

    @classmethod
    def check_if_paper_question_pairs_ready(
        cls, paper_qidx_pairs: list[tuple[int, int]]
    ) -> dict[tuple[int, int], bool]:
        """Check if provided paper/question pairs are ready for marking, returning a dict.

        See :func:`_get_ready_paper_segments` for what 'ready' means.

        Args:
            paper_qidx_pairs: a list of tuples identifying a particular
                question on a particular paper. The tuples should be formatted
                as (paper_number, qidx).  You should not ask about any "meta
                values" such as extra pages assigned to DNM: valid qidx's only
                in the range 1 to the largest question index.

        Returns:
            A dict with the input paper number/qidx tuples as keys, and True/False
            as the values.

        Raises:
            ValueError: asking about invalid question indices.
        """
        valid_question_indices = SpecificationService.get_question_indices()

        query_conditions = Q()
        for papernum, qidx in paper_qidx_pairs:
            if qidx not in valid_question_indices:
                raise ValueError(
                    f"question index '{qidx}' doesn't correspond"
                    " to any question on this assessment."
                )
            query_conditions |= Q(paper__paper_number=papernum, question_index=qidx)

        ready_segments_queryset = cls._get_ready_paper_segments(
            papersegment_queryset=PaperSegment.objects.filter(query_conditions)
        )

        ready_pairs = [
            (seg.paper.paper_number, seg.question_index)
            for seg in ready_segments_queryset.select_related("paper")
        ]
        return ready_pairs

        pq_pair_ready = {}
        for pair in paper_qidx_pairs:
            if pair[1] not in valid_question_indices:
                raise ValueError(
                    f"question index '{pair[1]}' doesn't correspond"
                    " to any question on this assessment."
                )
            pq_pair_ready[pair] = pair in ready_pairs
        return pq_pair_ready
