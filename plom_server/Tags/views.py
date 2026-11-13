# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2023 Julian Lapenna
# Copyright (C) 2024-2026 Colin B. Macdonald

from django.contrib import messages
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render, redirect
from django.urls import reverse
from django_htmx.http import HttpResponseClientRedirect

from plom_server.Base.base_group_views import ManagerRequiredView
from .forms import TagFormFilter, TagEditForm
from .services import TagService


class TagLandingPageView(ManagerRequiredView):
    """A landing page for displaying and analyzing papers by tag."""

    def get(self, request: HttpRequest) -> HttpResponse:
        template_name = "Tags/tags_landing.html"
        ts = TagService()

        context = self.build_context()
        text_field_form = TagFormFilter()

        tag_filter_text = request.session.get("tag_filter_text", "")
        tag_filter_strict = request.session.get("strict_match", "off")

        text_field_form.fields["tag_filter_text"].initial = tag_filter_text
        text_field_form.fields["strict_match"].initial = False
        if tag_filter_strict == "on":
            text_field_form.fields["strict_match"].initial = True

        if tag_filter_strict == "on":
            task_tags = ts.get_task_tags_with_tag_exact(tag_filter_text)
        else:
            task_tags = ts.get_task_tags_with_tag(tag_filter_text)

        papers = ts.get_papers_from_task_tags(task_tags)
        tag_counts = ts.get_task_tags_counts()

        context.update(
            {
                "tag_count": task_tags.__len__(),
                "task_tags": task_tags,
                "papers": papers,
                "tag_counts": tag_counts,
                "text_field_form": text_field_form,
                "tag_filter_text": tag_filter_text,
                "tag_filter_strict": tag_filter_strict,
            }
        )

        return render(request, template_name, context=context)


class TagFilterView(ManagerRequiredView):
    """Store the tag filter, then return to the landing page."""

    def post(self, request: HttpRequest) -> HttpResponse:
        """Filter papers by tag."""
        request.session["tag_filter_text"] = request.POST.get("tag_filter_text", "")
        request.session["strict_match"] = request.POST.get("strict_match", "off")

        return redirect("tags_landing")


class TagItemView(ManagerRequiredView):
    """A page for displaying a single tag and related information."""

    def get(self, request: HttpRequest, tag_id: int) -> HttpResponse:
        template_name = "Tags/tag_item.html"
        ts = TagService()

        context = self.build_context()

        tag = ts.get_tag_from_id(tag_id=tag_id)
        context.update({"tag": tag, "form": TagEditForm(instance=tag)})

        return render(request, template_name, context=context)


class TagEditView(ManagerRequiredView):
    """Update the content of a tag."""

    def post(self, request: HttpRequest, tag_id: int) -> HttpResponse:
        form = TagEditForm(request.POST)
        if not form.is_valid():
            messages.error(request, form.errors.as_text())
            return redirect("tag_item", tag_id=tag_id)

        tag = TagService().get_tag_from_id(tag_id=tag_id)
        TagService().update_tag_content(tag=tag, content=form.cleaned_data)
        return redirect("tag_item", tag_id=tag_id)


class TagDeleteView(ManagerRequiredView):
    """Delete a tag.

    Called by HTMX; redirects back to the landing page because the tag
    being viewed no longer exists.
    """

    def delete(self, request: HttpRequest, tag_id: int) -> HttpResponse:
        TagService().delete_tag(tag_id=tag_id)
        return HttpResponseClientRedirect(reverse("tags_landing"))
