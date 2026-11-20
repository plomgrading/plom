# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2022 Edith Coates
# Copyright (C) 2023-2024 Andrew Rechnitzer
# Copyright (C) 2023-2026 Colin B. Macdonald
# Copyright (C) 2026 Aidan Murphy

import logging

from django.db import transaction
from django.db.models import Count

from ..models import Paper, PaperSegment
from ..models.paper_structure import FixedPageLink
from ..services import SpecificationService
from .paper_creator import PaperCreatorService

log = logging.getLogger(__name__)


# TODO: haven't tested that this works properly
# also not very useful outside of ID pages.
def papersegment_version_count(segment_type: str) -> dict[int, int]:
    """Get the number of papers using each version of the given paper segment type."""
    return {
        dat["version"]: dat["count"]
        for dat in PaperSegment.objects.filter(segment_type=segment_type)
        .values("version")
        .annotate(count=Count("version"))
    }


class PaperInfoService:
    @staticmethod
    @transaction.atomic
    def how_many_papers_in_database(self):
        """How many papers have been created in the database."""
        return Paper.objects.count()

    @staticmethod
    def is_paper_database_being_updated_in_background() -> bool:
        """Returns true when the paper-db is being updated via background tasks."""
        return PaperCreatorService.is_background_chore_in_progress()

    @staticmethod
    def is_paper_database_populated() -> bool:
        """True if any papers have been created in the DB."""
        return Paper.objects.filter().exists()

    def is_this_paper_in_database(self, paper_number):
        """Check if the given paper is in the database."""
        return Paper.objects.filter(paper_number=paper_number).exists()

    @transaction.atomic
    def which_papers_in_database(self) -> list[int]:
        """List which papers have been created in the database."""
        return list(Paper.objects.values_list("paper_number", flat=True))

    @staticmethod
    @transaction.atomic
    def get_version_from_paper_page(paper_number: int, page_number: int) -> int:
        """Given a paper_number and page_number, return the version of that page.

        .. warning::
            This is a bit poorly defined; pages no longer have versions
            and two questions may share a page while having different
            versions.  Our tooling does not create this situation but
            someone doing something exotic creating their own PDF tests
            could: they will get a return value of zero.

        Args:
            paper_number: which paper.
            page_number: which page.

        Returns:
            The version, or zero if the page is multi-versioned.

        Raises:
            ValueError: paper and/or page does not exist.
        """
        try:
            paper = Paper.objects.get(paper_number=paper_number)
        except Paper.DoesNotExist:
            raise ValueError(f"Paper {paper_number} does not exist in the database.")
        paper_segments = PaperSegment.objects.filter(paper=paper)
        supposed_page_contents = SpecificationService.get_page_contents()

        try:
            content_list = [content for content in supposed_page_contents[page_number]]
        except KeyError:
            raise ValueError(f"Page {page_number} isn't defined for this assessment.")

        qidx_list = [c for c in content_list if c not in ["ID", "DNM"]]
        relevant_paper_segments = paper_segments.filter(question_index__in=qidx_list)
        # This generalisation may cause trouble if multiple ID or DNM segments
        # permitted, but it's fine to assume only one for now.
        if "ID" in content_list:
            relevant_paper_segments |= paper_segments.filter(
                segment_type=PaperSegment.ID
            )
        if "DNM" in content_list:
            relevant_paper_segments |= paper_segments.filter(
                segment_type=PaperSegment.DNM
            )

        vers = [segment.version for segment in relevant_paper_segments]

        try:
            (ver,) = set(vers)
            return ver
        except ValueError:
            # Heterogeneous versions per page
            return 0

    @staticmethod
    def get_version_from_paper_question(paper_number: int, question_idx: int) -> int:
        """Given a paper number and question index, return the version of that question.

        Raises:
            ValueError: no such paper / question_idx exists.  Typically
                because there is no such paper, or no such paper *yet*,
                but also includes the case where question_idx is out of
                bounds, for example, a non-positive integer.
        """
        try:
            paper = Paper.objects.get(paper_number=paper_number)
        except Paper.DoesNotExist:
            raise ValueError(f"Paper {paper_number} does not exist in the database.")
        try:
            # to find the version, find the first fixed question page of that paper/question
            # and extract the version from that. Note - use "filter" and not "get" here.
            segment = PaperSegment.objects.filter(
                segment_type=PaperSegment.QUESTION,
                paper=paper,
                question_index=question_idx,
            )[0]
            # notice we use blah()[0] rather than blah.first() in order
            # to raise the exception. blah.first() will return None if
            # no such object exists. Hence this will either fail with
            # a does-not-exist or index-out-of-range
        except (PaperSegment.DoesNotExist, IndexError):
            raise ValueError(
                f"Question {question_idx} of paper {paper_number}"
                " does not exist in the database."
            )
        return segment.version

    @staticmethod
    def get_paper_numbers_containing_page(
        page_number: int,
        *,
        version: int | None = None,
        limit: int | None = None,
    ) -> list[int]:
        """Return a sorted list of paper numbers that contain a particular page number and optionally, version.

        Note: the paper numbers are ensured to be unique
        TODO: move this into Scan app.

        Args:
            page_number: which page number.

        Keyword Args:
            version: which version, if omitted (or None) then return paper numbers
                independent of version.
            limit: At most how many unique papers to be returns. If not provided, then return all papers
        """
        query = FixedPageLink.objects.filter(fixed_page__page_number=page_number)
        if version is not None:
            query = query.filter(paper_segment__version=version)

        unsorted = list(
            query.select_related("paper_segment", "fixed_page")
            .distinct()
            .values_list("paper_segment__paper__paper_number", flat=True)
        )

        return sorted(unsorted if not limit else unsorted[:limit])

    @staticmethod
    def get_pqv_map_dict() -> dict[int, dict[int | str, int]]:
        """Get the paper-question-version mapping as a dict.

        Note if there is no version map (no papers) then this returns
        an empty dict.  If you'd prefer an error message you have to
        check for the empty return yourself.

        Returns:
            A dict of dicts, keyed first by paper number (int) and then
            by question index (int) and the string ``"id"``.  The values
            are the int versions.
        """
        pqvmapping: dict[int, dict[int | str, int]] = {}

        # huey also operates on the fixed pages table, so we want to fetch
        # everything in a single query to avoid inconsistent data.
        papersegment_queryset = (
            PaperSegment.objects.filter(
                segment_type__in=[PaperSegment.QUESTION, PaperSegment.ID]
            )
            .prefetch_related("paper")
            .order_by("paper__paper_number")
        )

        for segment in papersegment_queryset:
            pn = segment.paper.paper_number

            if segment.segment_type == PaperSegment.QUESTION:
                pqvmapping.setdefault(pn, {})[segment.question_index] = segment.version
            elif segment.segment_type == PaperSegment.ID:
                pqvmapping.setdefault(pn, {})["id"] = segment.version
            else:
                raise RuntimeError(f'segment type "{segment.segment_type}" unhandled')

        return pqvmapping
