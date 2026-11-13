# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2023 Julian Lapenna
# Copyright (C) 2026 Colin B. Macdonald

from django.urls import path

from .views import (
    TagLandingPageView,
    TagFilterView,
    TagItemView,
    TagEditView,
    TagDeleteView,
)

urlpatterns = [
    path("", TagLandingPageView.as_view(), name="tags_landing"),
    path("tag_filter/", TagFilterView.as_view(), name="tag_filter"),
    path("<int:tag_id>/item/", TagItemView.as_view(), name="tag_item"),
    path("<int:tag_id>/edit/", TagEditView.as_view(), name="tag_edit"),
    path("<int:tag_id>/tag_delete/", TagDeleteView.as_view(), name="tag_delete"),
]
