# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2022 Edith Coates
# Copyright (C) 2022 Brennen Chiu
# Copyright (C) 2023 Colin B. Macdonald
# Copyright (C) 2026 Aidan Murphy

from django.contrib import admin

from .models import BuildPaperPDFChore, PaperPDF

# This makes models appear in the admin interface
admin.site.register(BuildPaperPDFChore)
admin.site.register(PaperPDF)
