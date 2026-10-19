# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2022-2023 Edith Coates
# Copyright (C) 2023 Andrew Rechnitzer
# Copyright (C) 2023-2026 Colin B. Macdonald
# Copyright (C) 2026 Aidan Murphy

from typing import Any

from django.db import transaction
from django.core.exceptions import ObjectDoesNotExist
from django.core.files import File

from plom_server.Papers.services import SpecificationService
from plom_server.Papers.models import FixedPage, Image, MobilePage, PaperSegment


@transaction.atomic
def get_question_pages_list(papernum: int, question_index: int) -> list[dict[str, Any]]:
    """Return a list of objects describing pages in a paper related to a question.

    TODO: call get_question_pages_metadata instead

    Args:
        papernum: paper number.
        question_index: which question.
    """
    # get all the question pages of the paper that have images - prefetch the related image
    question_pages = (
        FixedPage.objects.filter(
            paper_segment__paper__paper_number=papernum,
            image__isnull=False,
            paper_segment__question_index=question_index,
            paper_segment__segment_type=PaperSegment.QUESTION,
        )
        .order_by("page_number")
        .prefetch_related("image", "image__baseimage")
    )
    # Papers/models/paper_structure.py claims MobilePages have no order,
    # so sort by id, which is their creation order.
    mobile_pages = (
        MobilePage.objects.filter(
            paper_segment__paper__paper_number=papernum,
            paper_segment__question_index=question_index,
        )
        .order_by("pk")  # TODO: or order_by("image__bundle_order")?
        .prefetch_related("image", "image__baseimage")
    )

    page_list = []
    for page in question_pages:
        page_list.append(
            {
                "id": page.image.pk,
                "md5": page.image.baseimage.image_hash,
                "orientation": page.image.rotation,
                "server_path": str(page.image.baseimage.image_file.path),
                "included": True,
                "order": page.page_number,
                # For Future us vvvvv ?
                # "img_height": image.height, "img_width": image.width,
                # For Future us ^^^^^ ?
                # We may wish to also pass height/width info
                # if we do so then we need to confirm how django automagically computes
                # these for the imagefield - they are raw image height/width before any
                # exif or plom rotations. So will need to document precisely what these
                # are for any consumers of this API.
            }
        )
    # Note: MobilePages are ordered only by their id, as documented in
    # Papers/models/structure.py
    for page in mobile_pages:
        image = page.image
        assert image is not None  # mobile pages will always have images
        page_list.append(
            {
                "id": image.pk,
                "md5": image.baseimage.image_hash,
                "orientation": image.rotation,
                "server_path": image.baseimage.image_file.path,
                "included": True,
                # BEGIN HACKERY
                "order": len(page_list) + 1,
                # END HACKERY
                # For Future us vvvvv ?
                # "img_height": image.height, "img_width": image.width,
                # For Future us ^^^^^ ?
            }
        )

    return page_list


class PageDataService:
    """Class to encapsulate functions for selecting page data and sending it to the client."""

    def get_question_order(self, page, question_pages):
        """Get the order of this page in a question group.

        i.e., if this is the 2nd page of question 5, return 2.

        Args:
            page: a reference to FixedPage
            question_pages: a QuerySet of FixedPages
        """
        page_number = page.page_number
        all_page_numbers = question_pages.values_list("page_number", flat=True)
        offset = min(all_page_numbers) - 1
        return page_number - offset

    @transaction.atomic
    def get_question_pages_metadata(
        self,
        papernum: int,
        *,
        question_index: int | None = None,
        include_idpage: bool = False,
        include_dnmpages: bool = True,
    ) -> list[dict[str, Any]]:
        """Return a list of metadata for all pages in a paper.

        The pages are "in order".  FixedPages ("expected" pages that have
        QR-codes and predictable positions in the paper) will appear in
        order of their page number.  MobilePages will appear after the
        FixedPages.

        Args:
            papernum: paper number

        Keyword Args:
            question_index: restrict by question index, if not None.
            include_idpage (bool): whether to include ID pages in this
                request (default: False)
            include_dnmpages (bool): whether to include any DNM pages in
                this request (default: True)

        Returns:
            list, e.g. [
                {
                    'pagename': (str) 't{page_number}' for test-pages, 'e{page_number}' for extra pages, etc,
                    'md5': (str) image hash,
                    'included' (bool) was this included in the original question?,
                    'order' (int) order within a question,
                    'id' (int) image public key,
                    'orientation' (int) image orientation,
                    'server_path' (str) path to the image in the server's filesystem,
                }
            ]
            The ``included`` key is not meaningful if ``question`` was not passed.

        Raises:
            ObjectDoesNotExist: paper does not exist or question is out of range.
        """
        pages_metadata = []

        # loops below do not actually check if the question is valid: do that first
        if question_index is not None:
            question_indices = SpecificationService.get_question_indices()
            if question_index not in question_indices:
                raise ObjectDoesNotExist(
                    f"question index {question_index} is out of bounds {question_indices}"
                )

        # get all the fixed pages of the paper - prefetch the related image
        # while filtering out ID and DNM pages
        all_paper_segments = PaperSegment.objects.filter(paper__paper_number=papernum)
        if not include_idpage:
            all_paper_segments.exclude(segment_type=PaperSegment.ID)
        if not include_dnmpages:
            all_paper_segments.exclude(segment_type=PaperSegment.DNM)

        all_paper_segments = all_paper_segments.prefetch_related(
            "fixedpage_set", "mobilepage_set"
        )

        # use a dict to dedupe
        fixedpage_dict = {}
        mobilepage_dict = {}
        for seg in all_paper_segments:
            fixed_pages = seg.fixedpage_set.all()
            for fp in fixed_pages:
                fixedpage_dict.setdefault(fp, []).append(seg)
            mobile_pages = seg.mobilepage_set.all()
            for mp in mobile_pages:
                mobilepage_dict.setdefault(mp, []).append(seg)

        for fp, seg_list in fixedpage_dict.items():
            question_list = [
                s.question_index for s in seg_list if s.question_index is not None
            ]
            pages_metadata.append(
                {
                    # TODO: API break here - the client (rudely) relies on the pagename
                    # format for information
                    "pagename": f"pg {fp.page_number}",
                    "md5": fp.image.baseimage.image_hash,
                    "included": question_index in question_list,
                    "order": fp.page_number,
                    "id": fp.image.pk,
                    "orientation": fp.image.rotation,
                    "server_path": str(fp.image.baseimage.image_file.path),
                }
            )

        for index, (mp, seg_list) in enumerate(mobilepage_dict.items()):
            question_list = [
                s.question_index for s in seg_list if s.question_index is not None
            ]
            pages_metadata.append(
                {
                    # TODO: API break here - the client (rudely) relies on the pagename
                    # format for information
                    "pagename": f"extra pg {index+1}",
                    "md5": mp.image.baseimage.image_hash,
                    "included": question_index in question_list,
                    "order": mp.page_number,
                    "id": mp.image.pk,
                    "orientation": mp.image.rotation,
                    "server_path": str(mp.image.baseimage.image_file.path),
                }
            )

        return pages_metadata

    @transaction.atomic
    def get_page_image(self, pk: int, *, img_hash: str | None = None) -> File:
        """Return the path to a page-image from its public key and hash.

        Args:
            pk: image's public key

        Keyword Args:
            img_hash: optionally the image's hash.

        Returns:
            A Django file object.

        Raises:
            ObjectDoesNotExist: no such page image or hash does not match.
        """
        if img_hash:
            image = Image.objects.select_related("baseimage").get(
                pk=pk, baseimage__image_hash=img_hash
            )
        else:
            image = Image.objects.select_related("baseimage").get(pk=pk)
        return image.baseimage.image_file
