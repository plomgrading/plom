# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025 Bryan Tanady
# Copyright (C) 2025-2026 Colin B. Macdonald
# Copyright (C) 2026 Aidan Murphy

import json
from typing import Any

import pytest
import pytest_mock
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status
from rest_framework.reverse import reverse
from rest_framework.test import APIClient

from plom_server.Papers.models import Paper
from plom_server.Papers.services import PaperInfoService
from plom_server.Mark.models import MarkingTask, MarkingTaskTag
from plom_server.Mark.services import QuestionMarkingService, PageDataService
from plom_server.TestingSupport.utils import config_test


@pytest.mark.usefixtures("minimum_client_setup")
class TestMarkQuestionAPI:

    @pytest.fixture(autouse=True)
    @config_test(
        {
            "test_spec": "demo",
            "test_sources": "demo",
            "classlist": "demo",
            "num_to_produce": 10,
            "auto_init_tasks": True,
        }
    )
    def setup(self, minimum_client_setup) -> None:
        """For each testcase we call this setup."""
        self.non_auth_client: APIClient = minimum_client_setup["non_auth_client"]
        self.auth_client: APIClient = minimum_client_setup["auth_client"]

        self.paper: Paper = Paper.objects.get(paper_number=1)
        self.all_tasks = MarkingTask.objects.all()
        self.task: MarkingTask = MarkingTask.objects.get(
            paper=self.paper,
            question_index=2,
        )
        self.tag: MarkingTaskTag = MarkingTaskTag.objects.create(text="tag")
        self.tag.task.add(self.task)
        self.tag.save()

        # marking/annot data
        self.fake_mark_data: dict[str, Any] = {
            "integrity_check": self.task.pk,
            "score": 1,
            "marking_time": 1,
        }
        self.dummy_file = SimpleUploadedFile(
            "sample.png",
            json.dumps({}).encode("utf-8"),
            content_type="application/json",
        )

    def test_get_next_available(self) -> None:
        """Test GET: /MK/tasks/available endpoint with valid params.

        This test case verifies when there's unclaimed task and:
            a. It returns 200 (SUCCESS) status.
            b. It returns the taskcode (identified as "code" attribute)
                of the task returned by the service level.
        """
        url = reverse("api_mark_task_next")
        resp = self.auth_client.get(
            url, {"q": self.task.question_index, "tags": "foo, bar"}
        )
        assert resp.status_code == status.HTTP_200_OK
        assert resp.json() == self.task.code

    def test_claim_task_invalid_code(self) -> None:
        """Test PATCH: /MK/tasks/{code} with invalid code format."""
        code = "123invalid7"
        url = reverse("api_mark_task", kwargs={"code": code})
        resp = self.auth_client.patch(url)
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

    def test_claim_non_existent_task(self) -> None:
        """Test PATCH: /MK/tasks/{code} for non-existent task."""
        # lazy, we assume Q400 doesn't exist
        code = "0001g400"
        url = reverse("api_mark_task", kwargs={"code": code})
        resp = self.auth_client.patch(url)
        assert resp.status_code == status.HTTP_404_NOT_FOUND

    def test_claim_task_valid_code(
        self,
        mocker: pytest_mock.MockerFixture,
    ) -> None:
        """Test PATCH: /MK/tasks/{code} with valid code.

        This test implicitly enforces the data is obtained from
        PageDataService.get_pagedata.

        This test verifies:
            a. On success, the API returns [question_data, tags, task.pk] and 200 status.
            b. If attempting to claim an assigned task return a 409 (CONFLICT) status.
        """
        # mock PageDataService that provides question_data
        dummy_question_data = [{"a": 1, "b": 2, "contents": [2]}]

        mocker.patch.object(
            PageDataService,
            PageDataService.get_pagedata.__name__,
            return_value=dummy_question_data,
        )

        # attempt to claim that task
        url = reverse("api_mark_task", kwargs={"code": self.task.code})
        resp = self.auth_client.patch(url)

        # ensure 200 status
        assert resp.status_code == status.HTTP_200_OK

        # ensure correct return format as documented in the API
        print(resp.json())
        print("*" * 50)
        assert resp.json() == [dummy_question_data, [self.tag.text], self.task.pk]

        # attempt to reclaim that task
        url = reverse("api_mark_task", kwargs={"code": self.task.code})
        auth_client: APIClient = self.auth_client
        resp = auth_client.patch(url)

        assert resp.status_code == status.HTTP_409_CONFLICT

    def test_submit_malformed_input(self) -> None:
        """Test POST: /MK/tasks/{code} with incorrect code formatting."""
        invalid_code = "123invalid7"
        url = reverse("api_mark_task", kwargs={"code": invalid_code})

        response = self.auth_client.post(
            url,
            {
                "score": 10,
                "annotation_image": self.dummy_file,
                "md5sum": 1,
            },
            format="multipart",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_submit_malformed_data(self) -> None:
        """Posting with missing required key in data."""
        url = reverse("api_mark_task", kwargs={"code": "123g7"})
        response = self.auth_client.post(
            url,
            {
                "marking_time": 1.23,
                "md5sum": 1,
                "annotation_image": self.dummy_file,
            },
            format="multipart",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "must provide" in response.reason_phrase
        assert "score" in response.reason_phrase
        response = self.auth_client.post(
            url,
            {
                "score": 10,
                "md5sum": 1,
                "annotation_image": self.dummy_file,
            },
            format="multipart",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "must provide" in response.reason_phrase
        assert "marking_time" in response.reason_phrase
        response = self.auth_client.post(
            url,
            {
                "score": 10,
                "marking_time": 1.23,
                "annotation_image": self.dummy_file,
            },
            format="multipart",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "must provide" in response.reason_phrase
        assert "integrity_check" in response.reason_phrase

    def test_submit_non_existing_task(self) -> None:
        """Test POST: /MK/tasks/{code} where code is valid but refers to non-existing task.

        Ensures that server responds with status 410.
        """
        # assume Q400 doesn't exist
        code = "0001g400"
        url = reverse("api_mark_task", kwargs={"code": code})

        # Prepare mock file
        payload = {"dummy": ["data"]}
        dummy_file = SimpleUploadedFile(
            "sample.plom",
            json.dumps(payload).encode("utf-8"),
            content_type="application/json",
        )

        response = self.auth_client.post(
            url,
            {
                "score": 5,
                "marking_time": 1.23,
                "integrity_check": 1,
                "annotation_image": dummy_file,
                "md5sum": 1,
            },
            format="multipart",
        )

        assert response.status_code == status.HTTP_410_GONE

    # ======== Integration of MarkTaskNextAvailable(APIView) MarkTask(APIView) ========
    def test_get_zero_task(self) -> None:
        """Test GET: /MK/tasks/available when all tasks have been claimed.

        Ensure server responses with 204 (NO CONTENT).
        """
        # first test to get available task
        url = reverse("api_mark_task_next")
        resp = self.auth_client.get(url, {"q": self.task.question_index})
        assert resp.status_code == status.HTTP_200_OK
        assert resp.json() == self.task.code

        # claim all tasks in the setup
        for t in self.all_tasks:
            url = reverse("api_mark_task", kwargs={"code": t.code})
            resp = self.auth_client.patch(url, {"version": 0})
            assert resp.status_code == status.HTTP_200_OK

        # now try to claim another task
        url = reverse("api_mark_task_next")
        resp = self.auth_client.get(url, {"q": self.task.question_index})
        assert resp.status_code == status.HTTP_204_NO_CONTENT

    def test_successful_task_submission(
        self, mocker: pytest_mock.MockerFixture
    ) -> None:
        """Test POST: /MK/tasks/{code} successful case.

        This test first claim the task through PATCH: /MK/tasks/{code}, so
        the task status goes from TO_DO to OUT. Then calls POST: /MK/tasks/{code}.
        Here we mock the mark_task function such that we manually set task status to COMPLETE.

        This test verifies at the end of the call:
            - status: 200
            - server returns total_task == 1 (there is only 1 task in marking_test_setup)
            - server returns total_tasks_marked == 1 (as a result of the POST API call).
        """
        code = "0001g2"

        # claim the task
        url = reverse("api_mark_task", kwargs={"code": code})
        resp = self.auth_client.patch(url)
        assert resp.status_code == status.HTTP_200_OK

        # submit annotation for the task

        # Make a stub for mark_task function
        mocker.patch.object(
            QuestionMarkingService,
            QuestionMarkingService.mark_task.__name__,
        )
        # I don't like this: should we not just actually test instead of mocking?
        mocker.patch.object(
            PaperInfoService,
            PaperInfoService.get_version_from_paper_question.__name__,
            return_value=1,
        )
        self.task.status = MarkingTask.COMPLETE
        self.task.save()

        response = self.auth_client.post(
            url,
            {
                "score": 10,
                "marking_time": 1.23,
                "integrity_check": 9,
                "annotation_image": self.dummy_file,
                "md5sum": 1,
            },
            format="multipart",
        )
        assert response.status_code == status.HTTP_200_OK

        response_body = response.json()

        assert response_body["total_tasks"] == 10
        assert response_body["total_tasks_marked"] == 1

    def test_submit_too_much_data(self) -> None:
        code = "0001g1"
        url = reverse("api_mark_task", kwargs={"code": code})

        # mock file
        dummy_file = SimpleUploadedFile(
            "sample.png",
            b"hi",
            content_type="image/png",
        )

        from plom_server.API.views.mark_question import user_data_limit

        s = "the very hungry caterpillar "
        num_copies = int((1.5 * user_data_limit) // len(s))
        big_ol_string = s * num_copies

        assert len(big_ol_string) >= user_data_limit

        response = self.auth_client.post(
            url,
            {
                "score": 5,
                "marking_time": 1.23,
                "integrity_check": 1,
                "annotation_image": dummy_file,
                "md5sum": 1,
                "user_agent_data": big_ol_string,
            },
            format="multipart",
        )

        assert response.status_code == status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
