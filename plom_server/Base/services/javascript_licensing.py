# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Colin B. Macdonald

"""Service to describe the licences of the JavaScript used by Plom.

This powers the "Web Labels" page (see
https://www.gnu.org/software/librejs/free-your-javascript.html#step3)
that LibreJS reads to determine whether Plom's scripts are free
software.
"""

from pathlib import Path

from django.conf import settings


class JavascriptLicensingService:
    """Collect licence information about the JavaScript Plom serves.

    This is deliberately independent of the downloader table in
    ``plom_server/get_js.py`` (which also knows the licences) so that
    we do not need to import that module (it pulls in ``requests``
    etc.) just to render a web page.

    Entries are dicts with keys:

    - ``script``: a path relative to the static root at which the
      script is served, e.g. ``js/frontend_utils.js``.
    - ``license_name``: a name LibreJS can recognise, e.g. ``AGPL-3.0``
      or ``CC-BY-3.0`` (see LibreJS's license_definitions.json).
    - ``license_url``: a canonical URL for the licence, if any.
    - ``source_url``: a URL at which the source of the script can be
      obtained, if any.
    """

    #: licence for Plom's own JavaScript
    _PLOM_LICENSE = "AGPL-3.0"
    _PLOM_LICENSE_URL = "https://www.gnu.org/licenses/agpl-3.0.html"

    #: licence of the vendored Bootstrap colour-mode toggler
    _BOOTSTRAP_LICENSE = "CC-BY-3.0"
    _BOOTSTRAP_LICENSE_URL = "https://creativecommons.org/licenses/by/3.0/"

    #: where Plom's first-party JS lives in the repository
    _SOURCE_PREFIX = "https://gitlab.com/plom/plom/-/blob/main/plom_server/static"

    @classmethod
    def first_party_entries(cls) -> list[dict]:
        """Return licence entries for Plom's own JavaScript.

        These live under ``plom_server/static/js/``.  The ``script``
        key is a path relative to the static root, suitable for the
        ``{% static %}`` template tag, so that it matches the URL at
        which the browser actually loads the script.
        """
        entries: list[dict] = []
        static_dir = Path(settings.BASE_DIR) / "static"
        js_dir = static_dir / "js"
        if not js_dir.is_dir():
            return entries
        for script in sorted(js_dir.glob("*.js")):
            static_path = f"js/{script.name}"
            if script.name == "bootstrap_lightdark_mode.js":
                license_name = cls._BOOTSTRAP_LICENSE
                license_url = cls._BOOTSTRAP_LICENSE_URL
            else:
                license_name = cls._PLOM_LICENSE
                license_url = cls._PLOM_LICENSE_URL
            entries.append(
                {
                    "script": static_path,
                    "license_name": license_name,
                    "license_url": license_url,
                    "source_url": f"{cls._SOURCE_PREFIX}/{static_path}",
                }
            )
        return entries

    @classmethod
    def entries(cls) -> list[dict]:
        """Return all JavaScript licence entries.

        Currently this is only Plom's own JavaScript; third-party
        libraries declare their licences with ``@license`` tags that
        ``get_js.py`` adds to the files it downloads.
        """
        return cls.first_party_entries()
