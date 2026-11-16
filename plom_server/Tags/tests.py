# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Colin B. Macdonald

from django.contrib.auth.models import Group, User
from django.test import Client, TestCase
from django.urls import reverse
from model_bakery import baker

from plom_server.Mark.models import MarkingTaskTag


class TagPermissionTests(TestCase):
    """Editing and deleting tags must be manager-only, and must not be a GET."""

    def setUp(self) -> None:
        self.manager = baker.make(User)
        self.manager.groups.add(baker.make(Group, name="manager"))
        self.marker = baker.make(User)
        self.marker.groups.add(baker.make(Group, name="marker"))

        self.manager_cli = Client()
        self.manager_cli.force_login(self.manager)
        self.marker_cli = Client()
        self.marker_cli.force_login(self.marker)

        self.tag = baker.make(MarkingTaskTag, text="original")

    def test_anonymous_denied(self) -> None:
        for name, kwargs in (
            ("tags_landing", {}),
            ("tag_filter", {}),
            ("tag_item", {"tag_id": self.tag.pk}),
            ("tag_edit", {"tag_id": self.tag.pk}),
            ("tag_delete", {"tag_id": self.tag.pk}),
        ):
            with self.subTest(name=name):
                response = Client().get(reverse(name, kwargs=kwargs))
                self.assertEqual(response.status_code, 302)
                self.assertIn("/login/", response["Location"])

    def test_marker_denied(self) -> None:
        response = self.marker_cli.delete(
            reverse("tag_delete", kwargs={"tag_id": self.tag.pk})
        )
        self.assertEqual(response.status_code, 403)
        self.assertTrue(MarkingTaskTag.objects.filter(pk=self.tag.pk).exists())

    def test_marker_cannot_edit(self) -> None:
        response = self.marker_cli.post(
            reverse("tag_edit", kwargs={"tag_id": self.tag.pk}), {"text": "pwned"}
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(MarkingTaskTag.objects.get(pk=self.tag.pk).text, "original")

    def test_delete_is_not_a_get(self) -> None:
        """Deleting must not be reachable by a plain GET."""
        response = self.manager_cli.get(
            reverse("tag_delete", kwargs={"tag_id": self.tag.pk})
        )
        self.assertEqual(response.status_code, 405)
        self.assertTrue(MarkingTaskTag.objects.filter(pk=self.tag.pk).exists())

    def test_delete_is_not_a_post(self) -> None:
        """Deleting is a DELETE; POST must not be a second way in."""
        response = self.manager_cli.post(
            reverse("tag_delete", kwargs={"tag_id": self.tag.pk})
        )
        self.assertEqual(response.status_code, 405)
        self.assertTrue(MarkingTaskTag.objects.filter(pk=self.tag.pk).exists())


class TagViewTests(TestCase):
    """Managers can view, filter, edit and delete tags."""

    def setUp(self) -> None:
        self.manager = baker.make(User)
        self.manager.groups.add(baker.make(Group, name="manager"))
        self.cli = Client()
        self.cli.force_login(self.manager)
        self.tag = baker.make(MarkingTaskTag, text="original")

    def test_landing(self) -> None:
        response = self.cli.get(reverse("tags_landing"))
        self.assertEqual(response.status_code, 200)

    def test_filter_stores_selection(self) -> None:
        response = self.cli.post(
            reverse("tag_filter"), {"tag_filter_text": "abc", "strict_match": "on"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.cli.session["tag_filter_text"], "abc")
        self.assertEqual(self.cli.session["strict_match"], "on")

    def test_item_page(self) -> None:
        response = self.cli.get(reverse("tag_item", kwargs={"tag_id": self.tag.pk}))
        self.assertEqual(response.status_code, 200)

    def test_edit_updates_tag(self) -> None:
        response = self.cli.post(
            reverse("tag_edit", kwargs={"tag_id": self.tag.pk}), {"text": "changed"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(MarkingTaskTag.objects.get(pk=self.tag.pk).text, "changed")

    def test_invalid_edit_does_not_crash(self) -> None:
        """An empty tag text is invalid; this used to raise AttributeError."""
        response = self.cli.post(
            reverse("tag_edit", kwargs={"tag_id": self.tag.pk}), {"text": ""}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(MarkingTaskTag.objects.get(pk=self.tag.pk).text, "original")

    def test_delete_removes_tag(self) -> None:
        response = self.cli.delete(
            reverse("tag_delete", kwargs={"tag_id": self.tag.pk})
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(MarkingTaskTag.objects.filter(pk=self.tag.pk).exists())
