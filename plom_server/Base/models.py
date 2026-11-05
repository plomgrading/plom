# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2022 Brennen Chiu
# Copyright (C) 2022-2023 Edith Coates
# Copyright (C) 2023-2025 Andrew Rechnitzer
# Copyright (C) 2023-2026 Colin B. Macdonald
# Copyright (C) 2024 Aden Chan
# Copyright (C) 2026 Aidan Murphy

import logging

from huey import signals as huey_signals
from huey.api import Task as HueyTask
from huey.contrib.djhuey import HUEY as huey

from django.contrib.auth.models import User
from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone

log = logging.getLogger(__name__)


class HueyTaskTracker(models.Model):
    """A general-purpose model for tracking Huey tasks.

    It keeps track of a Huey task's ID, the time created, and the
    status. Also, this is where we define the functions for handling
    signals sent from the huey consumer.

    TODO: well we don't actually define those here, they are in global
    scope outside this class.  See TODO above.

    When you create one of these, set status to ``TO_DO`` or ``STARTING``,
    choosing ``STARTING`` if just about to enqueue a Huey task.
    The Huey task should (eventually) update the status to ``RUNNING``.
    In the meantime, you can change status to ``QUEUED`` (provided you
    are careful not to overwrite ``RUNNING``!)
    Generally the Huey task itself should set status ``COMPLETE``.

    The difference between STARTING, QUEUED, and RUNNING is rather
    sensitive to timing.  Caller can set STARTING and try to set
    QUEUED (but must defer to the Huey task itself about RUNNING.

    .. caution:: These statuses are not just symbolic constants; they
        also appear as strings through the code as
        "To Do", "Starting", "Queued", "Running", "Error", "Complete".
        Note the difference in cases.  They are displayed to users.
        They are also used in logic tests.

    ``obsolete=True`` is a "light deletion; no one cares for the result
    and it should not be used.  It is ok to change status (e.g., a
    background task finishes a chore that no one cares about anymore is
    free to complete the chore---or not!)  Obsolete is not the same as
    ``ERROR``: a task could be in an error state but still relevant, for
    example, being displayed in a UI to show users it has errored.
    """

    StatusChoices = models.IntegerChoices(
        "status", "TO_DO STARTING QUEUED RUNNING COMPLETE ERROR"
    )
    TO_DO = StatusChoices.TO_DO
    STARTING = StatusChoices.STARTING
    QUEUED = StatusChoices.QUEUED
    RUNNING = StatusChoices.RUNNING
    COMPLETE = StatusChoices.COMPLETE
    ERROR = StatusChoices.ERROR

    huey_id = models.UUIDField(null=True)
    # self.get_status_display is automatically created
    status = models.IntegerField(
        null=False, choices=StatusChoices.choices, default=TO_DO
    )
    created = models.DateTimeField(default=timezone.now, blank=True)
    message = models.TextField(default="")
    last_update = models.DateTimeField(auto_now=True)
    obsolete = models.BooleanField(default=False)
    task_name = models.TextField(null=True)

    def transition_back_to_todo(self) -> None:
        # TODO: which states are allowed to transition here?
        self.huey_id = None
        self.status = self.TO_DO
        self.save()

    def reset_to_do(self) -> None:
        # subclasses might subclass to do more
        self.transition_back_to_todo()

    def _transition_to_starting(self) -> None:
        assert self.status == self.TO_DO, (
            f"Tracker cannot transition from {self.get_status_display()}"
            " to Starting (only from To_Do state)"
        )
        assert self.huey_id is None, (
            "Tracker must have id None to transition to Starting"
            f" but we have id={self.huey_id}"
        )
        self.status = self.STARTING
        self.save()

    @classmethod
    def transition_to_running(
        cls, pk: int, huey_id: str, *, msg: str | None = None
    ) -> None:
        """Move to the Running state in a safe way using locking.

        Args:
            pk: the ID of a tracker to transition.
            huey_id: a uuid of the huey task that is now running.

        Keyword Args:
            msg: set the tracker's message.  If omitted (or ``None``),
                we won't change it.  If you want it to be blank, set
                it to the empty string.

        We don't care if the tracker is obsolete or not; that is the
        callers concern.
        """
        with transaction.atomic(durable=True):
            # Get a lock with select_for_update; this is important b/c this code
            # is used in a race with Queued.
            tr = cls.objects.select_for_update().get(pk=pk)
            if tr.status == cls.RUNNING:
                return
            assert tr.status in (cls.STARTING, cls.QUEUED), (
                f"Tracker cannot transition from {tr.get_status_display()}"
                " to Running (only from Starting or Queued)"
            )
            # Note: could use an inline update if we didn't have the assert
            tr.huey_id = huey_id
            tr.status = cls.RUNNING
            if msg is not None:
                tr.message = msg
            tr.save()

    @classmethod
    def transition_to_queued_or_running(cls, pk: int, huey_id: str) -> None:
        """Move to the Queued state using locking, or a no-op if we're already Running.

        We don't care if the tracker is obsolete or not; that is the
        callers concern.
        """
        with transaction.atomic(durable=True):
            # We are racing with Huey: it will try to update to RUNNING,
            # we try to update to QUEUED, but only if Huey doesn't get
            # there first.  If Huey updated already, we want a no-op.
            cls.objects.select_for_update().filter(pk=pk, status=cls.STARTING).update(
                huey_id=huey_id, status=cls.QUEUED
            )

            # # a slightly stricter implementation:
            # tr = cls.objects.select_for_update().get(pk=pk)
            # if tr.status == cls.RUNNING:
            #     assert tr.huey_id == huey_id, (
            #         f"We were already in the RUNNING state with huey id {tr.huey_id} "
            #         f"when you tried to enqueue with a different huey id {huey_id}"
            #     )
            #     return
            # assert tr.status == cls.STARTING, (
            #     f"Tracker cannot transition from {tr.get_status_display()}"
            #     " to Queued (only from Starting)"
            # )
            # tr.huey_id = huey_id
            # tr.status = cls.QUEUED
            # tr.save()

    @classmethod
    def bulk_transition_to_queued_or_running(
        cls, pk_huey_id_dict: dict[int, str]
    ) -> None:
        """Move to the Queued state using locking, or a no-op if we're already Running.

        A bulk version of method 'transition_to_queued_or_running'. Note that it
        is set as a durable-transaction, so that it must be the outermost atomic
        transaction and ensures that any database changes are committed when it
        runs without errors. See django documentation for more details.

        Args:
            pk_huey_id_dict: a dict of huey task IDs keyed by task tracker
                pks.
        """
        with transaction.atomic(durable=True):
            trackers = cls.objects.select_for_update().filter(
                pk__in=pk_huey_id_dict.keys(), status=cls.STARTING
            )
            for tracker in trackers:
                tracker.huey_id = pk_huey_id_dict[tracker.pk]
                tracker.status = cls.QUEUED
            cls.objects.bulk_update(trackers, ["huey_id", "status"])

    @classmethod
    def transition_to_complete(cls, pk: int, *, msg: str | None = None) -> None:
        """Move to the complete state.

        Args:
            pk: the ID of a tracker to transition.

        Keyword Args:
            msg: set the tracker's message.  If omitted (or ``None``),
                we won't change it.  If you want it to be blank, set
                it to the empty string.

        We don't care if the tracker is obsolete or not; that is the
        callers concern.
        """
        # TODO: should we interact with other non-Obsolete chores?
        # Currently we prevent multiple non-Obsolete Chores at creation
        with transaction.atomic(durable=True):
            tr = cls.objects.select_for_update().get(pk=pk)
            assert tr.status == cls.RUNNING, (
                f"Tracker cannot transition from {tr.get_status_display()}"
                " to Complete (only from Running)"
            )
            tr.huey_id = None
            tr.status = cls.COMPLETE
            if msg is not None:
                tr.message = msg
            tr.save()

    def set_as_obsolete(self):
        """Move to the obsolete state and save, a sort of "light deletion"."""
        self.obsolete = True
        self.save()

    @classmethod
    def set_every_task_obsolete(cls):
        """Set every single task as obsolete."""
        cls.objects.all().update(obsolete=True)

    def transition_to_error(self, errmsg: str) -> None:
        """Move ourself to the error state."""
        self.huey_id = None
        self.status = self.ERROR
        self.message = errmsg
        self.save()

    @classmethod
    def transition_chore_to_error(cls, pk: int, errmsg: str) -> None:
        """Move a chore to the error state via its primary key."""
        with transaction.atomic(durable=True):
            tr = cls.objects.select_for_update().get(pk=pk)
            tr.transition_to_error(errmsg)

    @classmethod
    def set_every_task_with_status_error_obsolete(cls):
        """Set every single task with status=error as obsolete."""
        with transaction.atomic():
            cls.objects.filter(status=cls.ERROR).update(obsolete=True)

    @classmethod
    def set_message(cls, pk: int, msg: str) -> None:
        """Set the user-readible message string."""
        with transaction.atomic(durable=True):
            cls.objects.select_for_update().filter(pk=pk).update(message=msg)


# ---------------------------------
# Define a singleton model as per
# https://steelkiwi.com/blog/practical-application-singleton-design-pattern/
# ---------------------------------


class SingletonABCModel(models.Model):
    """We define a singleton model for the test-specification.

    This abstract model ensures that any derived models have at most a
    single row.
    """

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        pass

    @classmethod
    def load(cls):
        raise NotImplementedError("load() should be overridden in derived classes")


class Tag(models.Model):
    """Represents a text entry that can have a many-to-one relationship with another table.

    This is an abstract class that should be extended in other apps.

    user: reference to a User instance, the user who created the tag
    time: when the tag was first created
    text: the text contents of the tag
    """

    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    time = models.DateField(default=timezone.now)
    text = models.TextField(null=False)

    class Meta:
        abstract = True

    def __str__(self):
        """Return the tag's text."""
        return str(self.text)


class SettingsModel(models.Model):
    """Store settings in key-value pairs where the values can be any JSON."""

    key = models.CharField(max_length=64, unique=True)
    value = models.JSONField(default=str)

    def __str__(self):
        """Convert a key-value setting to a string representation."""
        return f"Key-Value setting id {self.id}: {self.key} = {self.value}"


class SettingsBooleanModel(models.Model):
    """Currently unused."""

    key = models.CharField(max_length=64, unique=True)
    value = models.BooleanField()


class BaseImage(models.Model):
    """Table to store an image (usually a scanned page image).

    image_file (ImageField): the django-imagefield storing the image for the server.
        In the future this could be a url to some cloud storage. Note that this also
        tells django where to automagically compute+store height/width information on save

    image_hash (str): the sha256 hash of the image

    height (int): the height of the image in px (auto-populated on
        save by django). Note that this height is the *raw* height in
        pixels before any exif rotations and any plom rotations.

    width (int): the width of the image in px (auto-populated on
        save by django).  Note that this width is the *raw* width in
        pixels before any exif rotations and any plom rotations.
    """

    def _image_save_path(self, filename: str) -> str:
        """Create a path to which the associated base image file should be saved.

        Args:
            filename: the name of the file to be saved at the created path.

        Returns:
            The string of the path to which the image file will be saved
            (relative to the media directory, and including the actual filename).
        """
        return f"page_images/{filename}"

    image_file = models.ImageField(
        null=False,
        upload_to=_image_save_path,
        # tell Django where to automagically store height/width info on save
        height_field="height",
        width_field="width",
    )
    image_hash = models.CharField(null=True, max_length=64)
    height = models.IntegerField(default=0)
    width = models.IntegerField(default=0)


# ---------------------------------
# Define the signal handlers for huey tasks.
# ---------------------------------

# TODO: I am concerned that these receive signals from unrelated Huey tasks
# on the same computer, such as our test suite Issue #2800.


@huey.signal(huey_signals.SIGNAL_ERROR)
def on_huey_task_error(signal, task: HueyTask, exc):
    """Action to take when a Huey task fails."""
    log.error(f"Error in task {task.id} {task.name} {task.args} - {exc}")

    # Note: using filter except of a exception on DoesNotExist because I think
    # the exception handling was rewinding some atomic transactions
    if not HueyTaskTracker.objects.filter(huey_id=task.id).exists():
        # task has been deleted from underneath us, or did not exist yet b/c of race conditions
        # or perhaps this huey task is not being tracked by a one of our trackers
        log.warning(
            f" Task {task.id} {task.name} with args {task.args}"
            " has no HueyTaskTracker (or maybe its not supposed to?)"
        )
        return

    with transaction.atomic():
        task_obj = HueyTaskTracker.objects.get(huey_id=task.id)
        task_obj.status = HueyTaskTracker.ERROR
        if task_obj.message:
            task_obj.message = f"{exc} (prev: {task_obj.message})"
        else:
            task_obj.message = f"{exc}"
        task_obj.save()


@huey.signal(huey_signals.SIGNAL_INTERRUPTED)
def on_huey_task_interrupted(signal, task: HueyTask):
    log.warning(f"Interrupt was sent to task {task.id} - {task.name} {task.args}")

    # Note: using filter except of a exception on DoesNotExist because I think
    # the exception handling was rewinding some atomic transactions
    if not HueyTaskTracker.objects.filter(huey_id=task.id).exists():
        # task has been deleted from underneath us, or did not exist yet b/c of race conditions
        # or perhaps this huey task is not being tracked by a one of our trackers
        log.warning(
            f" Task {task.id} {task.name} with args {task.args}"
            " has no HueyTaskTracker (or maybe its not supposed to?)"
        )
        return

    with transaction.atomic():
        task_obj = HueyTaskTracker.objects.get(huey_id=task.id)
        task_obj.status = HueyTaskTracker.ERROR
        msg = "Huey task was interrupted, perhaps by the OS?"
        if task_obj.message:
            msg += f" (prev: {task_obj.message})"
        task_obj.message = msg
        task_obj.save()


@huey.signal(huey_signals.SIGNAL_TIMEOUT)
def on_huey_task_timeout(signal, task: HueyTask):
    log.error(f"Timeout for {task.id} - {task.name} {task.args}")

    # Note: using filter except of a exception on DoesNotExist because I think
    # the exception handling was rewinding some atomic transactions
    if not HueyTaskTracker.objects.filter(huey_id=task.id).exists():
        log.error(
            f"Task {task.id} {task.name} with args {task.args}"
            " does not have a HueyTaskTracker in the database."
        )
        return

    with transaction.atomic():
        task_obj = HueyTaskTracker.objects.get(huey_id=task.id)
        task_obj.status = HueyTaskTracker.ERROR
        msg = "Background chore timed out,"
        if task_obj.message:
            msg += f" (prev: {task_obj.message})"
        task_obj.message = msg
        task_obj.save()


@huey.signal(huey_signals.SIGNAL_ENQUEUED)
def on_huey_task_enqueued(signal, task: HueyTask):
    """Action to take when a Huey task is added to the queue.

    This signal handler is executed on the application (Django/gunicorn)
    rather than the Huey instance.
    """
    # signals are emitted in a deterministic order, but this is
    # the only signal emitted by the application, rather than Huey.
    # I.e., we could be racing a few other signal handlers - as of 2026-11-05
    # we are only racing SIGNAL_EXECUTING.
    # https://huey.readthedocs.io/en/latest/signals.html#signal-reference
    # Tasks that are enqueued for the first time will have this signal
    # emitted by the application (Django/gunicorn), but upon retrying
    # this signal is emitted by the consumer (Huey).
    log.info(f"enqueued huey task: ({task.id}) {task.name}")

    # we need to check if the code has provided an existing task tracker (check pk)
    # or if we lost the race and signal_enqueued created one (check huey_id)
    task_trackers = HueyTaskTracker.objects.filter(
        Q(pk=task.kwargs.get("tracker_pk")) | Q(huey_id=task.id)
    )
    if len(task_trackers) == 0:
        task_tracker = HueyTaskTracker.objects.create(
            huey_id=task.id,
            task_name=task.name,
            status=HueyTaskTracker.STARTING,
        )
        log.info(
            f"huey task: ({task.id}) {task.name} didn't have a task tracker,"
            " a generic one was instantiated."
        )
    elif len(task_trackers) > 1:
        raise RuntimeError(
            "Multiple huey task trackers found for ({task.id}): {t.__dict__ for t in task_trackers}"
        )
    else:
        # only one task tracker
        task_tracker = task_trackers[0]

    HueyTaskTracker.transition_to_queued_or_running(task_tracker.pk, task.id)


@huey.signal(huey_signals.SIGNAL_EXECUTING)
def on_huey_task_begin_execution(signal, task: HueyTask):
    """Action to take when a Huey task is about to be executed by a worker."""
    # see above, this code is racing the SIGNAL_ENQUEUED handler

    # we need to check if the code has provided an existing task tracker (check pk)
    # or if we lost the race and signal_enqueued created one (check huey_id)
    task_trackers = HueyTaskTracker.objects.filter(
        Q(pk=task.kwargs.get("tracker_pk")) | Q(huey_id=task.id)
    )
    if len(task_trackers) == 0:
        task_tracker = HueyTaskTracker.objects.create(
            huey_id=task.id,
            task_name=task.name,
            status=HueyTaskTracker.STARTING,
        )
        log.info(
            f"huey task: ({task.id}) {task.name} didn't have a task tracker,"
            " a generic one was instantiated."
        )
    elif len(task_trackers) > 1:
        raise RuntimeError(
            "Multiple huey task trackers found for ({task.id}): {t.__dict__ for t in task_trackers}"
        )
    else:
        # only one task tracker
        task_tracker = task_trackers[0]

    HueyTaskTracker.transition_to_running(task_tracker.pk, task.id)


@huey.signal(huey_signals.SIGNAL_REVOKED, huey_signals.SIGNAL_CANCELED)
def on_huey_task_not_executed(signal, task: HueyTask):
    """Action to take when a Huey task was not executed."""
    log.warning(f"Huey task not executed: {task.id} {task.name} {signal}")

    # Note: using filter except of a exception on DoesNotExist because I think
    # the exception handling was rewinding some atomic transactions
    if not HueyTaskTracker.objects.filter(huey_id=task.id).exists():
        # tracker deleted under us, did not exist yet, or this huey task not being tracked
        log.warning(
            f" Task {task.id} {task.name} with args {task.args}"
            " has no HueyTaskTracker (or maybe its not supposed to?)"
        )
        return

    with transaction.atomic():
        tracker = HueyTaskTracker.objects.get(huey_id=task.id)
        # TODO: maybe we should track the CANCEL/REVOKE state separately?
        tracker.status = HueyTaskTracker.ERROR
        msg = "Background chore was revoked/cancelled before executing."
        if tracker.message:
            msg += f" (prev: {tracker.message})"
        tracker.message = msg
        tracker.save()


@huey.signal(huey_signals.SIGNAL_COMPLETE)
def on_huey_task_complete(signal, task: HueyTask):
    """Action to take when a Huey task has returned a result."""
    tracker = HueyTaskTracker.objects.get(huey_id=task.id)
    HueyTaskTracker.transition_to_complete(tracker.pk)
