# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2023 Julian Lapenna
# Copyright (C) 2026 Colin B. Macdonald

from django import forms

from plom_server.Mark.models import MarkingTaskTag


class TagFormFilter(forms.Form):
    tag_filter_text = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    strict_match = forms.BooleanField(
        required=False, widget=forms.CheckboxInput(attrs={"class": "form-check-input"})
    )


class TagEditForm(forms.ModelForm):
    class Meta:
        model = MarkingTaskTag
        fields = [
            "text",
        ]
        widgets = {
            "text": forms.TextInput(attrs={"class": "form-control"}),
        }
