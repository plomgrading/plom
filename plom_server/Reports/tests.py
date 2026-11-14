# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Colin B. Macdonald

from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.test import Client, TestCase
from django.urls import reverse
from model_bakery import baker

from plom_server.Finish.services import GRAPH_DETAILS
from plom_server.TestingSupport.utils import config_test


class ReportDownloadPermissionTests(TestCase):
    """Report downloading must be manager-only."""

    def setUp(self) -> None:
        self.marker = baker.make(User)
        self.marker.groups.add(baker.make(Group, name="marker"))
        self.marker_cli = Client()
        self.marker_cli.force_login(self.marker)

    def test_anonymous_denied(self) -> None:
        response = Client().get(reverse("report_download"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])

    def test_marker_denied(self) -> None:
        response = self.marker_cli.get(reverse("report_download"))
        self.assertEqual(response.status_code, 403)


class ReportDownloadViewTests(TestCase):
    """The report options arrive as query parameters."""

    @config_test({"test_spec": "demo", "num_to_produce": 3, "auto_init_tasks": True})
    def setUp(self) -> None:
        self.manager = baker.make(User)
        self.manager.groups.add(baker.make(Group, name="manager"))
        self.cli = Client()
        self.cli.force_login(self.manager)

    @patch("plom_server.Reports.views.ReportPDFService.pdf_builder")
    def test_default_is_brief(self, mock_builder) -> None:
        mock_builder.return_value = {"bytes": b"%PDF-1.4", "filename": "r.pdf"}

        response = self.cli.get(reverse("report_download"))

        self.assertEqual(response.status_code, 200)
        mock_builder.assert_called_once_with(
            versions=True,
            brief=True,
            selected_graphs={key: False for key in GRAPH_DETAILS},
        )

    @patch("plom_server.Reports.views.ReportPDFService.pdf_builder")
    def test_full_report_ignores_graphs(self, mock_builder) -> None:
        mock_builder.return_value = {"bytes": b"%PDF-1.4", "filename": "r.pdf"}

        response = self.cli.get(
            reverse("report_download"), {"report_type": "full", "graph2": "on"}
        )

        self.assertEqual(response.status_code, 200)
        mock_builder.assert_called_once_with(versions=True, brief=False)

    @patch("plom_server.Reports.views.ReportPDFService.pdf_builder")
    def test_brief_graph_selection(self, mock_builder) -> None:
        mock_builder.return_value = {"bytes": b"%PDF-1.4", "filename": "r.pdf"}

        self.cli.get(
            reverse("report_download"),
            {"report_type": "brief", "graph1": "on", "graph4": "on"},
        )

        selected = mock_builder.call_args.kwargs["selected_graphs"]
        self.assertTrue(selected["graph1"])
        self.assertTrue(selected["graph4"])
        self.assertFalse(selected["graph2"])
        self.assertFalse(selected["graph8"])

    @patch("plom_server.Reports.views.ReportPDFService.pdf_builder")
    def test_response_is_pdf_attachment(self, mock_builder) -> None:
        mock_builder.return_value = {"bytes": b"%PDF-1.4 fake", "filename": "r.pdf"}

        response = self.cli.get(reverse("report_download"))

        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertEqual(response["Content-Disposition"], "attachment; filename=r.pdf")
        self.assertEqual(response.content, b"%PDF-1.4 fake")

    @patch("plom_server.Reports.views.ReportPDFService.pdf_builder")
    def test_builder_value_error_is_reported(self, mock_builder) -> None:
        mock_builder.side_effect = ValueError("marking incomplete")

        response = self.cli.get(reverse("report_download"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/plain")
        self.assertIn(b"marking incomplete", response.content)

    def test_post_not_allowed(self) -> None:
        """Downloading is a read, so it must not accept POST."""
        response = self.cli.post(reverse("report_download"), {"report_type": "full"})
        self.assertEqual(response.status_code, 405)

    def test_builds_a_real_brief_report(self) -> None:
        response = self.cli.get(reverse("report_download"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response.content.startswith(b"%PDF"))
