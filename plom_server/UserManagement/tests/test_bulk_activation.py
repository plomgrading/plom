# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Colin B. Macdonald

from django.contrib.auth.models import Group, User
from django.test import Client, TestCase
from django.urls import reverse
from model_bakery import baker


class BulkActivationPermissionTests(TestCase):
    """Bulk enabling/disabling users must be manager-only, and must not be a GET."""

    def setUp(self) -> None:
        self.manager = baker.make(User)
        self.manager.groups.add(baker.make(Group, name="manager"))
        self.marker = baker.make(User)
        self.marker.groups.add(baker.make(Group, name="marker"))

        self.manager_cli = Client()
        self.manager_cli.force_login(self.manager)
        self.marker_cli = Client()
        self.marker_cli.force_login(self.marker)

        self.url_names = (
            "enableMarkers",
            "disableMarkers",
            "enableScanners",
            "disableScanners",
        )

    def test_anonymous_denied(self) -> None:
        for name in self.url_names:
            with self.subTest(name=name):
                response = Client().get(reverse(name))
                self.assertEqual(response.status_code, 302)
                self.assertIn("/login/", response["Location"])

    def test_marker_denied(self) -> None:
        for name in self.url_names:
            with self.subTest(name=name):
                response = self.marker_cli.post(reverse(name))
                self.assertEqual(response.status_code, 403)

    def test_marker_cannot_disable_everyone(self) -> None:
        self.marker_cli.post(reverse("disableMarkers"))
        self.assertTrue(User.objects.get(pk=self.marker.pk).is_active)

    def test_get_is_not_allowed(self) -> None:
        """A state change must not be reachable by a plain GET."""
        for name in self.url_names:
            with self.subTest(name=name):
                response = self.manager_cli.get(reverse(name))
                self.assertEqual(response.status_code, 405)


class BulkActivationTests(TestCase):
    """Managers can bulk enable/disable markers and scanners."""

    def setUp(self) -> None:
        self.manager = baker.make(User)
        self.manager.groups.add(baker.make(Group, name="manager"))
        self.marker = baker.make(User)
        self.marker.groups.add(baker.make(Group, name="marker"))
        self.scanner = baker.make(User)
        self.scanner.groups.add(baker.make(Group, name="scanner"))

        self.cli = Client()
        self.cli.force_login(self.manager)

    def test_disable_then_enable_markers(self) -> None:
        self.cli.post(reverse("disableMarkers"))
        self.assertFalse(User.objects.get(pk=self.marker.pk).is_active)

        self.cli.post(reverse("enableMarkers"))
        self.assertTrue(User.objects.get(pk=self.marker.pk).is_active)

    def test_disable_then_enable_scanners(self) -> None:
        self.cli.post(reverse("disableScanners"))
        self.assertFalse(User.objects.get(pk=self.scanner.pk).is_active)

        self.cli.post(reverse("enableScanners"))
        self.assertTrue(User.objects.get(pk=self.scanner.pk).is_active)

    def test_manager_is_not_deactivated(self) -> None:
        self.cli.post(reverse("disableMarkers"))
        self.assertTrue(User.objects.get(pk=self.manager.pk).is_active)
