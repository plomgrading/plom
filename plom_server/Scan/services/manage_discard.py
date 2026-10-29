# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2023-2025 Andrew Rechnitzer
# Copyright (C) 2023-2026 Colin B. Macdonald
# Copyright (C) 2025 Aidan Murphy

from django.contrib.auth.models import User
from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction

from plom_server.Papers.models import (
    Bundle,
    Paper,
    PaperSegment,
    FixedPage,
    MobilePage,
    DiscardPage,
    Image,
)
from plom_server.Papers.services import SpecificationService
from plom_server.Identify.services import IdentifyTaskService
from plom_server.Mark.services import MarkingTaskService

from ..models import StagingBundle


class ManageDiscardService:
    """Functions for overseeing discarding pushed images."""

    @transaction.atomic
    def _discard_mobile_page(
        self, user_obj: User, mpage_obj: MobilePage
    ) -> None | DiscardPage:
        """Delete a MobilePage object and replace it with a DiscardPage.

        Args:
            user_obj: The user to attribute this action to.
            mpage_obj: The mobile page object to discard.

        Returns:
            A message describing what happened.
        """
        segments = list(mpage_obj.paper_segment.select_related("paper").all())
        used_in = []

        image = mpage_obj.image
        mpage_id = mpage_obj.id
        # we must delete this before we update the marking tasks
        mpage_obj.delete()

        mts = MarkingTaskService()
        for seg in segments:
            papernum = seg.paper.paper_number
            if seg.segment_type == PaperSegment.DNM:
                used_in.append(f"Paper {papernum} DNM")
            elif seg.segment_type == PaperSegment.QUESTION:
                mts.set_paper_marking_task_outdated(papernum, seg.question_index)
                used_in.append(f"Paper {papernum} Q{seg.question_index}")
            # TODO: ID segment
            else:
                raise RuntimeError(f"Unexpected segment type {seg.segment_type}")

        reason = (
            f"Mobile page {mpage_id} discarded by {user_obj.username}."
            f" It was used in {', '.join(used_in)}."
        )
        DiscardPage.objects.create(image=image, discard_reason=reason)

        return reason

    def discard_pushed_staging_bundle_contents(
        self, user_obj: User, staging_bundle_id: int, *, dry_run: bool = True
    ) -> str:
        """Discard all pages pushed in a given StagingBundle.

        This function operates on pushed bundles, it doesn't do anything to
        StagingBundles or their contents (see
        :method:`ScanService.remove_bundle_by_pk` for deleting StagingBundles).

        Args:
            user_obj: the User who is discarding
            staging_bundle_id: the id of the bundle being discarded

        Keyword Args:
            dry_run: really do it or just pretend?

        Returns:
            A status message about what happened (or, if ``dry_run`` is True,
            what would be attempted).

        Raises:
            ValueError: Attempting to discard the contents of an unpushed bundle.
        """
        staging_bundle_obj = StagingBundle.objects.filter(pk=staging_bundle_id).get()
        if not staging_bundle_obj.pushed:
            raise ValueError(
                f"bundle '{staging_bundle_obj.slug}' hasn't been pushed, please modify it in staging."
            )
        bundle_obj = staging_bundle_obj.bundle_set.get()
        return self._discard_whole_bundle(user_obj, bundle_obj, dry_run=dry_run)

    def _discard_whole_bundle(
        self, user_obj: User, bundle_obj: Bundle, *, dry_run: bool = True
    ) -> str:
        """Discard all pages pushed in a given bundle.

        Args:
            user_obj: the User who is discarding
            bundle_obj: the bundle being discarded

        Keyword Args:
            dry_run: really do it or just pretend?

        Returns:
            A status message about what happened (or, if ``dry_run`` is True,
            what would be attempted).
        """
        msg = ""
        with transaction.atomic():
            for fp in FixedPage.objects.filter(image__bundle=bundle_obj):
                if fp.image:
                    msg += self.discard_pushed_fixed_page(
                        user_obj, fp.pk, dry_run=dry_run
                    )
            for mp in MobilePage.objects.filter(image__bundle=bundle_obj):
                msg += self.discard_pushed_mobile_page(user_obj, mp.pk, dry_run=dry_run)
        return msg

    @transaction.atomic
    def discard_whole_paper_by_number(
        self, user_obj: User, paper_number: int, *, dry_run: bool = True
    ):
        """Discard all pushed pages from the given paper.

        Args:
            user_obj (User): the User who is discarding
            paper_number (int): the paper_number of the paper to be discarded

        Keyword Args:
            dry_run: really do it or just pretend?

        Returns:
            A status message about what happened (or, if ``dry_run`` is True,
            what would be attempted).

        Raises:
            ValueError: no such page, no image attached to page, unexpectedly
                unknown page type, maybe other cases.
        """
        try:
            paper_obj = Paper.objects.get(paper_number=paper_number)
        except ObjectDoesNotExist as e:
            raise ValueError(
                f"A paper with paper_number {paper_number} does not exist"
            ) from e

        msg = ""
        for fp in FixedPage.objects.filter(paper_segment__paper=paper_obj).distinct():
            msg += self.discard_pushed_fixed_page(user_obj, fp.pk, dry_run=dry_run)
        # Out of date ID task, even if the paper didn't have an ID page scanned
        if "ID" not in msg:
            IdentifyTaskService().set_paper_idtask_outdated(paper_number)

        for mp in MobilePage.objects.filter(paper_segment__paper=paper_obj).distinct():
            msg += self.discard_pushed_mobile_page(user_obj, mp.pk, dry_run=dry_run)
        return msg

    @transaction.atomic
    def discard_pushed_fixed_page(
        self, user_obj: User, fixedpage_pk: int, *, dry_run: bool = False
    ) -> str:
        """Discard a fixed page, such an ID page, DNM page or Question page.

        Args:
            user_obj: the User who is discarding
            fixedpage_pk: the id of the fixed page to be discarded

        Keyword Args:
            dry_run: by default, we just do it.  Pass True if you want
                to just pretend.

        Returns:
            A status message about what happened (or, if ``dry_run`` is True,
            what would be attempted).

        Raises:
            ValueError: no such page, no image attached to page, unexpectedly
                unknown page type, maybe other cases.
        """
        try:
            fp_obj = FixedPage.objects.get(pk=fixedpage_pk)
        except ObjectDoesNotExist as e:
            raise ValueError(
                f"A fixed page with pk {fixedpage_pk} does not exist"
            ) from e

        segments = list(fp_obj.paper_segment.select_related("paper").all())
        used_in = []

        image = fp_obj.image
        fp_id = fp_obj.id
        # we must delete this before we update the marking tasks
        fp_obj.delete()

        its = IdentifyTaskService()
        mts = MarkingTaskService()
        for seg in segments:
            papernum = seg.paper.paper_number
            # no action required
            if seg.segment_type == PaperSegment.DNM:
                used_in.append(f"Paper {papernum} DNM")
            elif seg.segment_type == PaperSegment.ID:
                its.set_paper_idtask_outdated(papernum)
                used_in.append(f"Paper {papernum} ID")
            elif seg.segment_type == PaperSegment.QUESTION:
                mts.set_paper_marking_task_outdated(papernum, seg.question_index)
                used_in.append(f"Paper {papernum} Q{seg.question_index}")
            else:
                raise RuntimeError(f"Unexpected segment type {seg.segment_type}")

        reason = (
            f"Fixed page {fp_id} discarded by {user_obj.username}."
            f" It was used in {', '.join(used_in)}."
        )
        DiscardPage.objects.create(image=image, discard_reason=reason)

        return reason

    def discard_pushed_mobile_page(
        self, user_obj: User, mobilepage_pk: int, *, dry_run: bool = True
    ) -> str:
        """Discard a mobile page.

        Args:
            user_obj (User): the User who is discarding
            mobilepage_pk (int): the pk of the mobile page to be discarded

        Keyword Args:
            dry_run: really do it or just pretend?

        Returns:
            A status message about what happened (or, if ``dry_run`` is True,
            what would be attempted).

        Raises:
            ValueError: no such page, no image attached to page, unexpectedly
                unknown page type, maybe other cases.
        """
        try:
            mp_obj = MobilePage.objects.get(pk=mobilepage_pk)
        except ObjectDoesNotExist as e:
            raise ValueError(
                f"A mobile page with pk {mobilepage_pk} does not exist"
            ) from e

        if dry_run:
            return f"DRY-RUN: would drop mp_obj {mp_obj.id}"
        return self._discard_mobile_page(user_obj, mp_obj)

    def discard_pushed_image_from_pk(self, user_obj: User, image_pk: int) -> None:
        """Discard all pushed pages referencing the keyed Image.

        Args:
            user_obj: the user to attribute this action to.
            image_pk: the id of the image to discard.
        """
        try:
            image_obj = Image.objects.get(pk=image_pk)
        except ObjectDoesNotExist as e:
            raise ValueError(f"An image with pk {image_pk} does not exist.") from e
        # Assume FixedPage, MobilePage, or DiscardPage
        if image_obj.fixedpage_set.exists():
            self.discard_pushed_fixed_page(
                user_obj, image_obj.fixedpage_set.first().pk, dry_run=False
            )
        elif image_obj.mobilepage_set.exists():
            for mp_obj in image_obj.mobilepage_set.all():
                self._discard_mobile_page(user_obj, mp_obj)
        else:
            pass

    def discard_pushed_page_cmd(
        self,
        username: str,
        *,
        fixedpage_pk: int | None = None,
        mobilepage_pk: int | None = None,
        dry_run: bool = True,
    ) -> str:
        """Given the pk of either a fixed-page or a mobile-page discard it.

        This is a simple wrapper for various 'discard' functions.

        Args:
            username: the name of the user doing the discarding. Note - must be a manager.

        Keyword Args:
            fixedpage_pk: the pk of the fixed page to discard
            mobilepage_pk: the pk of the mobile page to discard
            dry_run: when true, simulate the discard without doing it, else actually do the discard.
        """
        try:
            user_obj = User.objects.get(
                username__iexact=username, groups__name="manager"
            )
        except ObjectDoesNotExist as e:
            raise ValueError(
                f"User '{username}' does not exist or has wrong permissions."
            ) from e

        if fixedpage_pk and mobilepage_pk:
            raise ValueError("You cannot specify both fixedpage AND mobilepage")
        elif fixedpage_pk:
            return self.discard_pushed_fixed_page(
                user_obj, fixedpage_pk, dry_run=dry_run
            )
        elif mobilepage_pk:
            return self.discard_pushed_mobile_page(
                user_obj, mobilepage_pk, dry_run=dry_run
            )
        else:
            raise ValueError("Command needs a pk for a fixedpage or mobilepage")

    @staticmethod
    def _assign_discard_to_fixed_page(
        user_obj: User, discard_obj: DiscardPage, paper_number: int, page_number: int
    ) -> None:
        # we don't need the Paper, but on failure we get a more specific error
        try:
            paper_obj = Paper.objects.get(paper_number=paper_number)
        except ObjectDoesNotExist as e:
            raise ValueError(f"Cannot find a paper with number = {paper_number}") from e

        try:
            fp = FixedPage.objects.get(
                paper_segment__paper__paper_number=paper_number, page_number=page_number
            )
            raise ValueError(
                f"There's already a FixedPage with paper_number '{paper_number}' and page_number '{page_number}' (id: {fp.id})"
            )
        except ObjectDoesNotExist:
            pass

        with transaction.atomic():
            fp_obj = FixedPage.objects.create(
                image=discard_obj.image,
                page_number=page_number,
            )
            paper_segment_list = list(PaperSegment.objects.filter(paper=paper_obj))
            page_contents = SpecificationService.get_page_contents()[int(page_number)]
            relevant_paper_segments = []
            # TODO: inefficient, iterate over page contents instead
            for seg in paper_segment_list:
                if seg.segment_type == PaperSegment.DNM:
                    if "DNM" in page_contents:
                        relevant_paper_segments.append(seg)
                elif seg.segment_type == PaperSegment.ID:
                    if "ID" in page_contents:
                        relevant_paper_segments.append(seg)
                elif seg.segment_type == PaperSegment.QUESTION:
                    if seg.question_index in page_contents:
                        relevant_paper_segments.append(seg)
                else:
                    raise ValueError(f"Unknown segment type: {seg.segment_type}")

            mts = MarkingTaskService()
            its = IdentifyTaskService()
            # this makes one db query per iteration, not efficient for bulk creation.
            for seg in relevant_paper_segments:
                # order matters here - must add segment, then check readiness
                fp_obj.paper_segment.add(seg)
                if seg.segment_type == PaperSegment.QUESTION:
                    mts.set_paper_marking_task_outdated(
                        paper_number, seg.question_index
                    )
                elif seg.segment_type == PaperSegment.ID:
                    its.set_paper_idtask_outdated(paper_number)

            discard_obj.delete()

    @transaction.atomic
    def _assign_discard_page_to_mobile_page(
        self,
        discard_pk: int,
        paper_number: int,
        assign_to_question_indices: list[int],
    ) -> None:
        """Low-level routine to assign a discard image by attaching it to one or more questions.

        Generally, this will be a page without QR codes such as a self-scanned
        "homework" page or an "oops that wasn't scrap" or a sheet of plain paper.

        Args:
            user_obj: which user, as a database object.
            discard_pk: which discarded page.
            paper_number: which paper to assign it o.
            assign_to_question_indices: which questions, by a list of
                one-based indices, should we assign this discarded page to.
                Any empty list indicates the page should be DNM.
        """
        try:
            discard_obj = DiscardPage.objects.get(pk=discard_pk)
        except ObjectDoesNotExist as e:
            raise ValueError(f"Cannot find discard page with pk = {discard_pk}") from e

        try:
            paper_obj = Paper.objects.get(paper_number=paper_number)
        except ObjectDoesNotExist as e:
            raise ValueError(f"Cannot find a paper with number = {paper_number}") from e

        with transaction.atomic():
            mp_obj = MobilePage.objects.create(
                image=discard_obj.image,
            )
            paper_segment_list = list(PaperSegment.objects.filter(paper=paper_obj))
            relevant_paper_segments = []
            # TODO: iterate over question_indices instead
            for seg in paper_segment_list:
                if seg.segment_type == PaperSegment.DNM:
                    if assign_to_question_indices == []:
                        relevant_paper_segments.append(seg)
                elif seg.segment_type == PaperSegment.ID:
                    if "ID" in assign_to_question_indices:
                        relevant_paper_segments.append(seg)
                elif seg.segment_type == PaperSegment.QUESTION:
                    if seg.question_index in assign_to_question_indices:
                        relevant_paper_segments.append(seg)
                else:
                    raise ValueError(f"Unknown segment type: {seg.segment_type}")

            mts = MarkingTaskService()
            its = IdentifyTaskService()
            # this makes one db query per iteration, not efficient for bulk creation.
            for seg in relevant_paper_segments:
                # order matters here - must add segment, then update marking task
                mp_obj.paper_segment.add(seg)
                if seg.segment_type == PaperSegment.QUESTION:
                    mts.set_paper_marking_task_outdated(
                        paper_number, seg.question_index
                    )
                elif seg.segment_type == PaperSegment.ID:
                    its.set_paper_idtask_outdated(paper_number)

            discard_obj.delete()

    @classmethod
    def assign_discard_page_to_fixed_page(
        cls, user_obj: User, discard_pk: int, paper_number: int, page_number: int
    ) -> None:
        """Reassign the given discard page to a fixed page at the given paper/page.

        If there is more than one QuestionPage attached to that page,
        the image from the discard will be assigned to all of them.

        The discard page will be deleted.

        Args:
            user_obj: A django User who is doing the reassignment of the discard page.
            discard_pk: the pk of the discard page.
            paper_number: the number of the paper to which the discard is being reassigned.
            page_number: the number of the page in the given paper to which the discard is reassigned.
        """
        try:
            discard_obj = DiscardPage.objects.get(pk=discard_pk)
        except ObjectDoesNotExist as e:
            raise ValueError(f"Cannot find discard page with id {discard_pk}") from e

        cls._assign_discard_to_fixed_page(
            user_obj, discard_obj, paper_number, page_number
        )

    def reassign_discard_page_to_fixed_page_cmd(
        self, username: str, discard_pk: int, paper_number: int, page_number: int
    ) -> None:
        """A wrapper around the assign_discard_page_to_fixed_page command.

        Args:
            username: the name of the user who is doing the reassignment.
                Must be a manager.
            discard_pk: the pk of the discard page to be reassigned.
            paper_number: the number of the paper containing the fixed page.
            page_number: the page number of the fixed page.
        """
        try:
            user_obj = User.objects.get(
                username__iexact=username, groups__name="manager"
            )
        except ObjectDoesNotExist as e:
            raise ValueError(
                f"User '{username}' does not exist or has wrong permissions."
            ) from e
        try:
            discard_obj = DiscardPage.objects.get(pk=discard_pk)
        except ObjectDoesNotExist as e:
            raise ValueError(f"Cannot find discard page with id {discard_pk}") from e

        self._assign_discard_to_fixed_page(
            user_obj, discard_obj, paper_number, page_number
        )

    def reassign_discard_page_to_mobile_page_cmd(
        self,
        username: str,
        discard_pk: int,
        paper_number: int,
        assign_to_question_indices: list[int],
    ) -> None:
        """Reassign a discard image by attaching it to one or more questions in an ad hoc way.

        Generally, this will be a page without QR codes such as a self-scanned
        "homework" page or an "oops that wasn't scrap" or a sheet of plain paper.

        Args:
            username: the name of the user who is doing the reassignment.
                Must be a manager.
            discard_pk: the pk of the discard page to be reassigned.
            paper_number: the number of the paper containing the fixed page.
            assign_to_question_indices: a list of the questions on the
                discard page. A mobile page is created for each.
                An empty list creates a DNM mobile page.
        """
        try:
            _ = User.objects.get(username__iexact=username, groups__name="manager")
        except ObjectDoesNotExist as e:
            raise ValueError(
                f"User '{username}' does not exist or has wrong permissions."
            ) from e

        self._assign_discard_page_to_mobile_page(
            discard_pk, paper_number, assign_to_question_indices
        )
