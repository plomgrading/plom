# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Colin B. Macdonald

from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from model_bakery import baker

from plom_server.TestingSupport.utils import config_test
from plom_server.Mark.services import MarkingPriorityService


class TaskOrderPermissionTests(TestCase):
    """Task ordering must be manager-only, for every entry point."""

    def setUp(self) -> None:
        self.manager = baker.make(User)
        self.manager.groups.add(baker.make(Group, name="manager"))
        self.marker = baker.make(User)
        self.marker.groups.add(baker.make(Group, name="marker"))

        self.manager_cli = Client()
        self.manager_cli.force_login(self.manager)
        self.marker_cli = Client()
        self.marker_cli.force_login(self.marker)

    def test_anonymous_denied(self) -> None:
        for name in (
            "task_order_landing",
            "upload_task_priorities",
            "download_priorities",
        ):
            with self.subTest(name=name):
                response = Client().get(reverse(name))
                self.assertEqual(response.status_code, 302)
                self.assertIn("/login/", response["Location"])

    def test_marker_denied(self) -> None:
        for name in (
            "task_order_landing",
            "upload_task_priorities",
            "download_priorities",
        ):
            with self.subTest(name=name):
                response = self.marker_cli.get(reverse(name))
                self.assertEqual(response.status_code, 403)

    def test_marker_cannot_upload(self) -> None:
        response = self.marker_cli.post(
            reverse("upload_task_priorities"), {"order_tasks_by": "shuffle"}
        )
        self.assertEqual(response.status_code, 403)
        self.assertNotEqual(
            MarkingPriorityService.get_mark_priority_strategy(), "shuffle"
        )


class TaskOrderViewTests(TestCase):
    """Manager can use the page and its endpoints."""

    @config_test(
        {
            "test_spec": "demo",
            "num_to_produce": 3,
            "first_paper_number": 41,
            "auto_init_tasks": True,
        }
    )
    def setUp(self) -> None:
        self.manager = baker.make(User)
        self.manager.groups.add(baker.make(Group, name="manager"))
        self.cli = Client()
        self.cli.force_login(self.manager)

    def test_get_landing(self) -> None:
        response = self.cli.get(reverse("task_order_landing"))
        self.assertEqual(response.status_code, 200)

    def test_upload_shuffle(self) -> None:
        response = self.cli.post(
            reverse("upload_task_priorities"), {"order_tasks_by": "shuffle"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(MarkingPriorityService.get_mark_priority_strategy(), "shuffle")

    def test_upload_bad_choice(self) -> None:
        response = self.cli.post(
            reverse("upload_task_priorities"), {"order_tasks_by": "nonsense"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertNotEqual(
            MarkingPriorityService.get_mark_priority_strategy(), "nonsense"
        )

    def test_upload_custom(self) -> None:
        csv = SimpleUploadedFile(
            "priorities.csv",
            b"Paper Number,Question Index,Priority Value\n41,1,7.5\n",
            content_type="text/csv",
        )
        response = self.cli.post(
            reverse("upload_task_priorities"),
            {"order_tasks_by": "custom", "file": csv},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(MarkingPriorityService.get_mark_priority_strategy(), "custom")

    def test_upload_custom_without_file(self) -> None:
        response = self.cli.post(
            reverse("upload_task_priorities"), {"order_tasks_by": "custom"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertNotEqual(
            MarkingPriorityService.get_mark_priority_strategy(), "custom"
        )

    def test_upload_custom_bad_value(self) -> None:
        csv = SimpleUploadedFile(
            "priorities.csv",
            b"Paper Number,Question Index,Priority Value\n41,1,not-a-number\n",
            content_type="text/csv",
        )
        response = self.cli.post(
            reverse("upload_task_priorities"),
            {"order_tasks_by": "custom", "file": csv},
        )
        self.assertEqual(response.status_code, 302)
        self.assertNotEqual(
            MarkingPriorityService.get_mark_priority_strategy(), "custom"
        )

    def test_download(self) -> None:
        response = self.cli.get(reverse("download_priorities"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv")
        self.assertIn(b"Paper Number", response.content)
