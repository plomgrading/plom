# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2022-2023 Edith Coates
# Copyright (C) 2022 Brennen Chiu
# Copyright (C) 2023 Colin B. Macdonald
# Copyright (C) 2024 Andrew Rechnitzer
# Copyright (C) 2024 Aden Chan
# Copyright (C) 2026 Aidan Murphy

from django.db import models, transaction
from pathlib import Path

from django.dispatch import receiver
from django.db.models.signals import post_delete

from plom_server.Base.models import HueyTaskTracker
from plom_server.Papers.models import Paper


class BuildPaperPDFChore(HueyTaskTracker):
    """Represents the chore for building PDF files for papers.

    This model exists for symmetry with other models, and to document
    that the "obsolete" field on these particular task tracker is
    meaningless and should be ignored.
    """

    pass


class PaperPDF(models.Model):
    """Represents the PDF file built for each paper.

    paper (ForeignKey): a link to the associated paper being built
    pdf_file (FileField): stores the pdf when it is built. Should not
        be directly exposed to users. Note that the name attribute
        associated with this field should not be exposed to users since
        it is simply the stub of the file which django has saved to
        disc and may contain superfluous characters for avoiding collisions.
    display_filename (TextField): a recommended filename for this PDF file,
        for example to be shown to users.
    student_name (TextField): None or stores the student name used to
        pre-name the paper when built.
    student_id (TextField): None or stores the student id used to
        pre-name the paper when built.
    built_by (ForeignKey): An FK to an async task tracker. If the filefield
        is null, this can be used to check if something is planning to build
        this file. If this field is null, it should be assumed nothing is
        planning to build the file.
    """

    # TODO: this should be one-to-one?
    paper = models.ForeignKey(Paper, null=False, on_delete=models.CASCADE, unique=True)
    pdf_file = models.FileField(upload_to="papersToPrint/", null=True)
    display_filename = models.TextField(null=True)
    # only used for UI display, but also a record of what was on the PDF file
    student_name = models.TextField(default=None, null=True)
    student_id = models.TextField(default=None, null=True)
    built_by = models.ForeignKey(
        BuildPaperPDFChore, null=True, on_delete=models.SET_NULL
    )
    # TODO:
    # qvmap = models.JsonField(null=False) or whatever it's called

    def unlink_pdf(self):
        """Remove the stored PDF file from storage, if there is one."""
        if self.pdf_file:
            Path(self.pdf_file.path).unlink(missing_ok=True)


# We delete the file on disc after we commit row deletions to the db
# this function executes once for each row. If there are performance issues
# Plom should instead handle this deletion more manually...
# post_delete signal: https://docs.djangoproject.com/en/6.1/ref/signals/#post-delete
# transaction.on_commit: https://docs.djangoproject.com/en/6.1/topics/db/transactions/#performing-actions-after-commit
@receiver(post_delete, sender=PaperPDF)
def paperpdf_ondelete(sender, instance, **kwargs):
    """Whenever a row is deleted, unlink the associated file."""
    transaction.on_commit(instance.unlink_pdf)
