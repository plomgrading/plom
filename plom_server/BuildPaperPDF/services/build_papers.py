# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2022-2023 Edith Coates
# Copyright (C) 2022 Brennen Chiu
# Copyright (C) 2023-2024 Andrew Rechnitzer
# Copyright (C) 2023 Julian Lapenna
# Copyright (C) 2023-2026 Colin B. Macdonald
# Copyright (C) 2024 Aden Chan
# Copyright (C) 2024, 2026 Aidan Murphy

import logging
import pathlib
import random
import time
from itertools import batched
from tempfile import TemporaryDirectory
from typing import Any

import zipfly
from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist
from django.core.files import File
from django.db import transaction
from huey.api import Task as HueyTask
from huey.contrib.djhuey import db_task
from huey.contrib.djhuey import HUEY as huey

from plom.create import make_PDF

# TODO: why "staging"? We should talk to the "real" student service
from plom_server.Preparation.services import (
    StagingStudentService,
    PQVMappingService,
    PrenameSettingService,
)
from plom_server.Base.services import Settings
from plom_server.Papers.services import SpecificationService, PaperInfoService
from plom_server.Papers.models import Paper
from plom_server.Preparation.services import SourceService
from plom_server.Preparation.services.preparation_dependency_service import (
    assert_can_rebuild_test_pdfs,
)

from ..models import BuildPaperPDFChore, PaperPDF

log = logging.getLogger(__name__)


# The decorated function returns a ``huey.api.Result``
@db_task(context=True, timeout=settings.PLOM_HUEY_TIMEOUT)
def huey_build_multiple_pdfs(
    paper_dicts: dict[int | str, Any],
    spec: dict,
    public_code: str,
    source_versions: dict[int, pathlib.Path],
    *,
    prename_config: dict[str, Any],
    qr_code_size: float | int | None = None,
    tracker_pk: int,
    _debug_be_flaky: bool = False,
    task: HueyTask | None = None,
) -> bool:
    """Build a list of given pdf files and optionally prename them.

    It is important to understand that running this function starts an
    async task in queue that will run sometime in the future.

    Args:
        paper_dicts: A list of dicts specifying how to construct
            each pdf file. Each dict must contain keys:
                papernum (int): which paper to build a pdf for
                qvmap_row (dict): which versions to draw portions of
                    the  pdf from.
            Each dict may optionally contain keys:
                student_info: None for a regular blank paper or a dict with
                    keys ``"id"`` and ``"name"`` for "prenaming" a paper.
        spec: the specification of the assessment.
        public_code: the public code to include in QR codes.
        source_versions: dict of paths to the PDF files for each version.

    Keyword Args:
        prename_config: A dict containing keys ``"xcoord"`` and ``"ycoord"``,
            used to position the prenaming box if student_info isn't None.
        qr_code_size: size of the QR codes or ``None`` to use default.
        tracker_pk: a key into the database for anyone interested in
            our progress.
        _debug_be_flaky: for debugging, all take a while and some
            percentage will fail.
        task: includes our ID in the Huey process queue.  This kwarg is
            passed by `context=True` in decorator: callers should not
            pass this in!

    Returns:
        True, no meaning, just as per the Huey docs: "if you need to
        block or detect whether a task has finished".
    """
    assert task is not None

    papernum_list = [p["papernum"] for p in paper_dicts]

    with TemporaryDirectory() as tempdir:
        # map paper_number to save_path
        save_paths = {}
        for paper_dict in paper_dicts:
            papernum = paper_dict["papernum"]
            save_path = make_PDF(
                spec,
                papernum,
                question_versions=paper_dict["qvmap_row"],
                extra=paper_dict.get("student_info"),
                xcoord=prename_config["xcoord"],
                ycoord=prename_config["ycoord"],
                public_code=public_code,
                where=pathlib.Path(tempdir),
                source_versions=source_versions,
                qr_code_size=qr_code_size,
            )
            assert save_path is not None

            if _debug_be_flaky:
                for i in range(5):
                    log.debug(f"Huey sleep i={i}/4: {task.id}")
                    time.sleep(1)
                roll = random.randint(1, 10)
                if roll % 5 == 0:
                    raise ValueError(
                        f"DEBUG: deliberately failing creating papernum={papernum}"
                    )
            save_paths[papernum] = save_path

        with transaction.atomic(durable=True):
            # double check we aren't obsolete, then start updating rows
            _chore = BuildPaperPDFChore.objects.select_for_update().get(pk=tracker_pk)
            if _chore.obsolete:
                return True

            # get all relevant paperpdfs
            all_paperpdfs = (
                PaperPDF.objects.select_for_update()
                .select_related("paper")
                .filter(paper__paper_number__in=papernum_list)
            )

            for paperpdf_obj in all_paperpdfs:
                papernum = paperpdf_obj.paper.paper_number
                with save_paths[papernum].open("rb") as f:
                    paperpdf_obj.pdf_file = File(f, name=save_paths[papernum].name)
                    paperpdf_obj.display_filename = save_paths[papernum].name
                    paperpdf_obj.save()

    return True


class BuildPapersService:
    """Generate and stamp test-paper PDFs."""

    @staticmethod
    def get_n_built_PDF() -> int:
        """Get the number of built PDF files."""
        # Django seems to store empty strings rather than null
        # for file fields.
        return PaperPDF.objects.exclude(pdf_file="").count()

    @staticmethod
    def get_n_obsolete_tasks() -> int:
        """Get the number of obsolete chores."""
        return BuildPaperPDFChore.objects.filter(obsolete=True).count()

    @staticmethod
    @transaction.atomic
    def get_n_tasks_started_but_not_complete() -> int:
        """Get the number of chores with the status 'STARTING', 'QUEUED' or 'RUNNING'.

        These are the tasks that users could think of as "in-progress" in situations
        where its not important exactly where they are in the progress.
        """
        return (
            BuildPaperPDFChore.objects.filter(obsolete=False)
            .filter(
                status__in=[
                    BuildPaperPDFChore.STARTING,
                    BuildPaperPDFChore.QUEUED,
                    BuildPaperPDFChore.RUNNING,
                ]
            )
            .count()
        )

    @classmethod
    def are_any_papers_built(cls) -> bool:
        """Return true if any papers have had their PDFs built successfully."""
        return cls.get_n_built_PDF() > 0

    @classmethod
    @transaction.atomic
    def are_all_papers_built(cls) -> bool:
        """Return True if all of the papers have had their PDF built successfully.

        If there are no Papers, we still return False (despite this being technically
        trivially true).
        """
        num_papers = PaperInfoService.how_many_papers_in_database()
        if not num_papers:
            # special case for no papers exist
            return False
        # instead of checking that each paper has one, just compare numbers
        return num_papers == cls.get_n_built_PDF()

    @staticmethod
    @transaction.atomic
    def are_there_errors() -> bool:
        """Return True if there are any chores with an 'error' status."""
        return BuildPaperPDFChore.objects.filter(
            obsolete=False, status=BuildPaperPDFChore.ERROR
        ).exists()

    @staticmethod
    def get_completed_pdf_files_and_names() -> list[tuple[File, str]]:
        """Get list of Files and recommended names of pdf-files of completed (built) tests papers."""
        return [(pdf.pdf_file, pdf.display_filename) for pdf in PaperPDF.objects.all()]

    @classmethod
    def send_all_tasks(cls) -> int:
        """For each Paper without a PaperPDF, start building them asynchronously.

        Raises:
            PlomDependencyConflict: if dependencies not met.

        Returns:
            How many papers did we start building?
        """
        assert_can_rebuild_test_pdfs()
        Settings.get_or_create_new_public_code()
        # first we set all tasks with status=error as obsolete.
        BuildPaperPDFChore.set_every_task_with_status_error_obsolete()

        all_papers = Paper.objects.prefetch_related("paperpdf_set").all()
        unbuilt_paper_numbers = []
        for paper in all_papers:
            if len(paper.paperpdf_set.all()) == 0:
                unbuilt_paper_numbers.append(paper.paper_number)
        cls._send_list_of_tasks(unbuilt_paper_numbers)
        return len(unbuilt_paper_numbers)

    @classmethod
    def send_single_task(cls, paper_num: int):
        """Start building the PDF for the given paper, provided it does not have a QUEUED or COMPLETE chore.

        Raises:
            PlomDependencyConflict: if dependencies not met.
        """
        assert_can_rebuild_test_pdfs()
        Settings.get_or_create_new_public_code()
        cls._send_list_of_tasks([paper_num])

    @staticmethod
    def _send_list_of_tasks(paper_number_list: list[int]) -> None:
        """Create a new list of chores and enqueue the tasks to Huey to build PDF for papers.

        If there are any existing chores for those paper numbers, they
        will be set to obsolete.

        Args:
            paper_number_list: which paper number - entries must be unique.

        Raises:
            ObjectDoesNotExist: non-existent paper number.
            PlomDependencyConflict: if dependencies not met
        """
        if not paper_number_list:
            # nothing to do for an empty list
            return

        # get all the qvmap and student-id/name info
        spec = SpecificationService.get_the_spec()
        public_code = Settings.get_public_code()
        qvmap = PQVMappingService.get_pqv_map_dict()
        prenamed = StagingStudentService.get_prenamed_papers()
        prename_config = PrenameSettingService.get_prenaming_config()

        # organise info for huey
        paper_dicts = []
        for papernum in paper_number_list:
            student_id, student_name = prenamed.get(papernum, (None, None))
            if student_id and student_name:
                student_info = {"id": student_id, "name": student_name}
            else:
                student_info = None

            paper_dicts.append(
                {
                    "papernum": papernum,
                    "qvmap_row": qvmap[papernum],
                    "student_info": student_info,
                }
            )
        # now chunk the list
        chunked_paper_dicts = [list(chunk) for chunk in batched(paper_dicts, 16)]

        # TODO: Issue #3888 this probably only works with the default FileSystemStorage
        source_versions = {
            (v + 1): settings.MEDIA_ROOT / x.path
            for v, x in enumerate(SourceService._get_source_files())
        }
        # (I suppose in theory the source versions could change during the lifetime
        # of the chores but Plom presumably prevents changing sources during builds)

        for paper_dict_list in chunked_paper_dicts:
            papernum_list_chunk = [p["papernum"] for p in paper_dict_list]
            paper_objs = Paper.objects.filter(paper_number__in=papernum_list_chunk)

            # make a chore to track this chunk
            chore = BuildPaperPDFChore.objects.create(
                status=BuildPaperPDFChore.STARTING
            )

            # FIXME: can't really do this anymore :/ - a chore doesn't
            # have association to any particular pdf file.
            # first set any existing non-obsolete chores to obsolete
            # for chore in BuildPaperPDFChore.objects.filter(
            #     obsolete=False, paper__paper_number__in=paper_number_list
            # ):
            #     chore.set_as_obsolete()

            paper_pdf_list = []
            for paper in paper_objs:
                paper_pdf_list.append(PaperPDF(paper=paper, built_by=chore))
            # TODO: document exception raised if unique constraint fails on creation
            # FK to paper must be unique, so this line "locks" these db rows and should
            # stop multiple function calls from racing to build the same pdf files.
            PaperPDF.objects.bulk_create(paper_pdf_list)

            # start the async build job
            # TODO: create the PaperPDF objs inside the huey function?
            huey_build_multiple_pdfs(
                paper_dict_list,
                spec,
                public_code,
                source_versions,
                prename_config=prename_config,
                qr_code_size=settings.PLOM_QR_CODE_SIZE,
                tracker_pk=chore.pk,
                _debug_be_flaky=False,
            )

    @staticmethod
    def try_to_cancel_all_queued_tasks() -> int:
        """Try to cancel all the queued tasks in the Huey queue.

        If a task is already running, it is probably difficult to cancel
        but we can try to cancel all of the ones that are enqueued.

        This is a "best effort" function, not a promise that will stop
        running tasks.

        It would be embarrassing if something *became* QUEUED after this...
        So we hold atomic DB so no Trackers can transition from STARTING
        to QUEUED state, although I don't think there is a guarantee.

        Returns:
            The number of tasks we tried to revoke.
        """
        with transaction.atomic(durable=True):
            queue_tasks = BuildPaperPDFChore.objects.filter(
                status__in=[BuildPaperPDFChore.STARTING, BuildPaperPDFChore.QUEUED],
                huey_id__isnull=False,
            ).select_for_update()
            for task in queue_tasks:
                huey.revoke_by_id(str(task.huey_id))
        return len(queue_tasks)

    def try_to_cancel_single_queued_task(self, paper_number: int) -> None:
        """Try to cancel a single queued task from Huey.

        This is a "best effort" function, not a promise that will stop
        running tasks.

        If a task is already running, it is probably difficult to cancel
        but we can try to cancel if starting or enqueued.  Should be harmless
        to call on tasks that have errored out, or are incomplete or are still
        to do.

        If the task is Complete, this should have no effect on it.

        As of Nov 20th 2026, this function isn't used or tested anywhere.
        """
        task = BuildPaperPDFChore.objects.get(
            obsolete=False, paper__paper_number=paper_number
        )
        if task.huey_id:
            huey.revoke_by_id(str(task.huey_id))

    @classmethod
    def retry_all_tasks(cls) -> None:
        """Retry all non-obsolete tasks that have error status.

        Raises:
            PlomDependencyConflict: if dependencies not met.
        """
        assert_can_rebuild_test_pdfs()

        retry_paperpdfs = PaperPDF.objects.filter(
            built_by__status=BuildPaperPDFChore.ERROR, built_by__obsolete=False
        )
        papernums_to_retry = list(
            retry_paperpdfs.values_list("paper__paper_number", flat=True)
        )
        # no atomic transaction, but this is ok because it's supposed to be an error
        retry_paperpdfs.delete()

        cls._send_list_of_tasks(papernums_to_retry)

    @classmethod
    def reset_all_tasks(cls) -> None:
        """Reset all tasks, discarding all in-progress and complete PDF files.

        Raises:
            PlomDependencyConflict: if dependencies not met.
        """
        # if there are no chores, then nothing to do here
        if not BuildPaperPDFChore.objects.exists():
            return

        assert_can_rebuild_test_pdfs()
        cls.try_to_cancel_all_queued_tasks()
        with transaction.atomic():
            BuildPaperPDFChore.set_every_task_obsolete()
            PaperPDF.objects.all().delete()

    @staticmethod
    @transaction.atomic
    def get_all_task_status() -> dict[int, str]:
        """Get the status of every task and return as a dict."""
        return {
            task.pk: task.get_status_display()
            for task in BuildPaperPDFChore.objects.exclude(obsolete=True)
        }

    @staticmethod
    def get_paper_recommended_name_and_bytes(paper_number: int) -> tuple[str, bytes]:
        """Get the bytes of the file generated by the given task."""
        try:
            paperpdf_obj = PaperPDF.objects.get(paper__paper_number=paper_number)
        except ObjectDoesNotExist as e:
            raise ValueError(f"Cannot find PDF for {paper_number}: {e}")
        if paperpdf_obj.pdf_file is None or paperpdf_obj.display_filename is None:
            raise ValueError(f"Paper {paper_number} hasn't been built")

        return (paperpdf_obj.display_filename, paperpdf_obj.pdf_file.read())

    @staticmethod
    @transaction.atomic
    def get_pdf_context(*, include_obsolete: bool = False) -> list[dict[str, Any]]:
        """Get information about all pdfs.

        Keyword Args:
            include_obsolete: include obsolete tasks.
        """
        paper_list = Paper.objects.prefetch_related(
            "paperpdf_set", "paperpdf_set__built_by"
        ).all()

        pdf_context = []
        for paper_obj in paper_list:
            # TODO: some more general logic here to check if the paper is built
            # without checking the huey task
            obsolete = None
            status = None
            message = None
            paperpdf_obj = None
            pdf_filename = None

            try:
                # there can only be one
                paperpdf_obj = paper_obj.paperpdf_set.all()[0]

                obsolete = paperpdf_obj.built_by.obsolete
                status = paperpdf_obj.built_by.get_status_display()
                message = paperpdf_obj.built_by.message
                pdf_filename = paperpdf_obj.display_filename
            except IndexError:
                pass

            if not include_obsolete and obsolete:
                continue

            pdf_context.append(
                {
                    "paper_number": paper_obj.paper_number,
                    "obsolete": obsolete,
                    "status": status,
                    "message": message,
                    "pdf_filename": pdf_filename,
                }
            )

        return pdf_context

    @classmethod
    def get_zipfly_generator(
        cls, short_name: str, *, chunksize: int = 1024 * 1024
    ) -> zipfly.ZipFly:
        """Get a dynamic zip file streamer generator for all the PDF files.

        Raises:
            ValueError: no papers available.
        """
        paths = [
            {
                "fs": pdf_path.path,
                "n": f"papers_for_{short_name}/{display_filename}",
            }
            for pdf_path, display_filename in cls.get_completed_pdf_files_and_names()
        ]
        if len(paths) == 0:
            raise ValueError("No PDF files are built")

        zfly = zipfly.ZipFly(paths=paths, chunksize=chunksize)
        return zfly.generator()
