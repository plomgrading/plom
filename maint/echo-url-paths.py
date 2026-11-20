#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Aidan Murphy

"""Echo all url paths for a given Django project.

Users will need to set the DJANGO_SETTINGS_MODULE env var,
and provide a path to their project as a command line arg, e.g.:

    DJANGO_SETTINGS_MODULE=plom_server.settings ./echo-url-paths.py ../plom_server
"""

import sys
import django

from django.urls import URLPattern, URLResolver, get_resolver

sys.path.insert(0, sys.argv[1])

django.setup()


def url_helper(patterns, prefix=""):
    for entry in patterns:
        if isinstance(entry, URLPattern):
            print(f"/{prefix}{entry.pattern}")
        elif isinstance(entry, URLResolver):
            url_helper(entry.url_patterns, prefix + str(entry.pattern))


def main():
    url_helper(get_resolver().url_patterns)


if __name__ == "__main__":
    main()
