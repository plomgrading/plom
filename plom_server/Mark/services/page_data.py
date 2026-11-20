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
from plom_server.Papers.models import Image, PaperSegment, FixedPage, MobilePage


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

    @staticmethod
    @transaction.atomic
    def get_pagedata(
        papernum: int,
        *,
        question_index: int | None = None,
        include_idpage: bool = False,
        include_dnmpages: bool = True,
        _include_pagenames: bool = True,
    ) -> list[dict[str, Any]]:
        """Return a list of metadata for all pages in a paper.

        The pages are "in order".  FixedPages ("expected" pages that have
        QR-codes and predictable positions in the paper) will appear in
        order of their page number.  MobilePages will appear after the
        FixedPages.

        Args:
            papernum: paper number

        Keyword Args:
            question_index: Throw an error if out of range for this assessment.
                Eventually will filter on question index, but API and backwards
                compatibility prevent this.
            include_idpage (bool): whether to include ID pages in this
                request (default: False)
            include_dnmpages (bool): whether to include any DNM pages in
                this request (default: True)
            _include_pagenames: temporary (?) means to include or not the
                "pagenames", which are a bit hacky and perhaps need
                refactoring.

        Returns:
            list, e.g. [
                {
                    'pagename': (str) 't{page_number}' for test-pages, 'e{page_number}' for extra pages, etc,
                    'md5': (str) image hash,
                    'contents' (list[str | int]): the question indices (int) to which
                        this page was originally assigned, or strings "DNM" or "ID" if
                        the page was a "do-not-mark" or ID page.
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

        # get all the relevant paper segments
        all_paper_segments = PaperSegment.objects.filter(paper__paper_number=papernum)
        if not include_idpage:
            all_paper_segments.exclude(segment_type=PaperSegment.ID)
        if not include_dnmpages:
            all_paper_segments.exclude(segment_type=PaperSegment.DNM)

        # TODO: probably some weird/wrong interactions with "include_idpage"
        # and "include_dnmpage".
        # We can't filter on the question index yet, uncomment after API
        # version 119 is deprecated.
        # if question_index is not None:
        #     all_paper_segments.filter(question_index=question_index)

        all_paper_segments = all_paper_segments.prefetch_related(
            "fixedpage_set__image__baseimage", "mobilepage_set__image__baseimage"
        )

        # use dicts to dedupe
        fixedpage_dict: dict[FixedPage, list[PaperSegment]] = {}
        mobilepage_dict: dict[MobilePage, list[PaperSegment]] = {}
        for seg in all_paper_segments:
            fixed_pages = seg.fixedpage_set.all()
            for fp in fixed_pages:
                fixedpage_dict.setdefault(fp, []).append(seg)
            mobile_pages = seg.mobilepage_set.all()
            for mp in mobile_pages:
                mobilepage_dict.setdefault(mp, []).append(seg)

        # sort fixedpage dict on page number
        fixedpage_dict = dict(
            sorted(fixedpage_dict.items(), key=lambda t: t[0].page_number)
        )
        # sort mobilepage dict on id
        mobilepage_dict = dict(sorted(mobilepage_dict.items(), key=lambda t: t[0].id))

        # TODO: for future consideration:
        # "img_height": image.height, "img_width": image.width,
        # We may wish to also pass height/width info
        # if we do so then we need to confirm how django automagically computes
        # these for the imagefield - they are raw image height/width before any
        # exif or plom rotations. So will need to document precisely what these
        # are for any consumers of this API.

        for fp, seg_list in fixedpage_dict.items():
            contents_set = set()
            for seg in seg_list:
                if seg.segment_type == PaperSegment.QUESTION:
                    contents_set.add(seg.question_index)
                elif seg.segment_type == PaperSegment.ID:
                    contents_set.add("ID")
                elif seg.segment_type == PaperSegment.DNM:
                    contents_set.add("DNM")
                else:
                    raise RuntimeError(
                        f"Encountered unexpected segment type: {seg.segment_type}"
                    )

            d = {
                "md5": fp.image.baseimage.image_hash,
                "contents": list(contents_set),
                "order": fp.page_number,
                "id": fp.image.pk,
                "orientation": fp.image.rotation,
                "server_path": str(fp.image.baseimage.image_file.path),
            }
            if _include_pagenames:
                d["pagename"] = f"#{papernum} pg {fp.page_number}"
            pages_metadata.append(d)

        # to give an index to the extra pages
        counter = 0
        for fp, seg_list in mobilepage_dict.items():
            counter += 1
            contents_set = set()
            for seg in seg_list:
                if seg.segment_type == PaperSegment.QUESTION:
                    contents_set.add(seg.question_index)
                elif seg.segment_type == PaperSegment.ID:
                    contents_set.add("ID")
                elif seg.segment_type == PaperSegment.DNM:
                    contents_set.add("DNM")
                else:
                    raise RuntimeError(
                        f"Encountered unexpected segment type: {seg.segment_type}"
                    )

            d = {
                "md5": fp.image.baseimage.image_hash,
                "contents": list(contents_set),
                # TODO: need some way to properly order mobile pages
                "order": len(pages_metadata) + 1,
                "id": fp.image.pk,
                "orientation": fp.image.rotation,
                "server_path": str(fp.image.baseimage.image_file.path),
            }
            if _include_pagenames:
                d["pagename"] = f"#{papernum} e{counter}"
            pages_metadata.append(d)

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
