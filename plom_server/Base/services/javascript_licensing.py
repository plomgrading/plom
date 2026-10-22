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

from plom_server import get_js


class JavascriptLicensingService:
    """Collect licence information about the JavaScript Plom serves.

    This powers the "Web Labels" page (see
    https://www.gnu.org/software/librejs/free-your-javascript.html#step3)
    that LibreJS reads to determine whether Plom's scripts are free
    software.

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

    #: map the ``license`` strings used in the get_js.py downloader table to
    #: what LibreJS's license_definitions.json calls them (and a canonical URL)
    _LICENSE_URLS = {
        "MIT": ("Expat", "http://www.jclark.com/xml/copying.txt"),
        "X11": (
            "X11",
            "magnet:?xt=urn:btih:5305d91886084f776adcf57509a648432709a7c7&dn=x11.txt",
        ),
        # 0BSD is not in LibreJS's license_definitions.json
        "0BSD": ("0BSD", "https://opensource.org/license/0bsd/"),
    }

    @classmethod
    def _librejs_license(cls, license_name: str) -> tuple[str, str | None]:
        """Map a table license string to a LibreJS-recognizable name and URL.

        Returns a ``(name, url)`` pair.  If the license is unknown to
        LibreJS the name is passed through unchanged (so the page is
        still informative) with a ``None`` URL.
        """
        mapped = cls._LICENSE_URLS.get(license_name)
        if mapped:
            return mapped
        return (license_name, None)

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
    def _third_party_static_path(cls, filename: str) -> str:
        """Return the static-relative path for a downloaded third-party file.

        Mirrors the filetype routing in ``get_js.download_javascript_and_css_to_static``.
        """
        fcf = filename.casefold()
        if fcf.endswith(".js") or fcf.endswith(".js.map"):
            return f"js3rdparty/{filename}"
        elif fcf.endswith(".css") or fcf.endswith(".css.map"):
            return f"css3rdparty/{filename}"
        elif fcf.endswith(".woff") or fcf.endswith(".woff2"):
            return f"css3rdparty/fonts/{filename}"
        else:
            raise RuntimeError(f"unexpected filetype: {filename}")

    @classmethod
    def third_party_entries(cls) -> list[dict]:
        """Return licence entries for the third-party JavaScript and CSS.

        These are downloaded by ``get_js.py`` and served from
        ``plom_extra_static/{js,css}3rdparty/``.  The licences come
        from the downloader table.
        """
        entries: list[dict] = []
        for row in get_js.table:
            assert isinstance(row, dict)
            license_name, license_url = cls._librejs_license(row.get("license"))
            if row.get("files"):
                for f in row["files"]:
                    filename = f.get("filename")
                    if not filename:
                        filename = f["url"].split("/")[-1]
                    static_path = cls._third_party_static_path(filename)
                    entries.append(
                        {
                            "script": static_path,
                            "license_name": license_name,
                            "license_url": license_url,
                            "source_url": f.get("url"),
                        }
                    )
            elif row.get("zip"):
                filename = row["filename"]
                static_path = cls._third_party_static_path(filename)
                entries.append(
                    {
                        "script": static_path,
                        "license_name": license_name,
                        "license_url": license_url,
                        "source_url": row.get("zip"),
                    }
                )
            else:
                raise RuntimeError(f"unexpected format in row {row}")
        return entries

    @classmethod
    def entries(cls) -> list[dict]:
        """Return all JavaScript licence entries.

        This includes Plom's own JavaScript and the third-party
        libraries downloaded by ``get_js.py``.
        """
        return cls.first_party_entries() + cls.third_party_entries()
