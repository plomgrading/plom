# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Deep Shah
# Copyright (C) 2026 Aidan Murphy

from django.test import SimpleTestCase
import numpy as np
import requests

from plom_server.QuestionClustering.services.mcq_checkbox_ml import (
    MCQCheckboxCrop,
    MCQCheckboxMLClient,
)


class FakeResponse:
    ok = True
    status_code = 200
    text = ""

    def json(self):
        return {
            "predictions": [
                {
                    "id": "opaque-0",
                    "marked": True,
                    "uncertain": False,
                    "confidence": 0.9,
                    "prob_fill": 0.95,
                    "fill_ratio": 0.31,
                }
            ]
        }


class FakeSession(requests.Session):
    """Records requests and replies with a prediction for every id it receives."""

    def __init__(self):
        super().__init__()
        self.calls = []

    def post(self, url, *, json, headers, timeout):
        self.calls.append(
            {"url": url, "json": json, "headers": headers, "timeout": timeout}
        )
        return FakeResponse()


class MCQCheckboxMLClientTests(SimpleTestCase):
    def test_client_sends_only_opaque_id_and_image(self):
        session = FakeSession()
        crop = MCQCheckboxCrop(
            box_id="opaque-0",
            label="A",
            image=np.zeros((8, 8), dtype=np.uint8),
            paper_number=17,
        )

        predictions = MCQCheckboxMLClient(
            "http://ml.example",
            token="secret",
            timeout=5,
            batch_size=128,
            _session=session,
        ).predict([crop])

        (call,) = session.calls
        item = call["json"]["items"][0]
        self.assertEqual(call["url"], "http://ml.example/omr/infer")
        self.assertEqual(set(item), {"id", "image"})
        self.assertEqual(item["id"], "opaque-0")
        self.assertEqual(call["headers"], {"Authorization": "Bearer secret"})
        self.assertEqual(predictions[0].label, "A")
        self.assertEqual(predictions[0].paper_number, 17)
