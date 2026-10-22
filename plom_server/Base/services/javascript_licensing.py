# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Colin B. Macdonald

"""Service to describe the licences of the JavaScript used by Plom.

This powers the "Web Labels" page (see
https://www.gnu.org/software/librejs/free-your-javascript.html#step3)
that LibreJS reads to determine whether Plom's scripts are free
software.
"""

import re
from pathlib import Path

from django.conf import settings

from plom_server import get_js


class JavascriptLicensingService:
    """Collect licence information about the JavaScript Plom serves.

    This powers the "Web Labels" page (see
    https://www.gnu.org/software/librejs/free-your-javascript.html#step3)
    that LibreJS reads to determine whether Plom's scripts are free
    software.
    """

    # where Plom's first-party JS lives in the repository
    _SOURCE_PREFIX = "https://gitlab.com/plom/plom/-/blob/main/plom_server/static"

    # map SPDX license identifiers (as written in the headers of Plom's
    # own JS files, and in the ``spdx_license`` field of the get_js.py
    # downloader table) to the identifiers GNU LibreJS recognises,
    # together with a canonical URL for the licence.  SPDX and LibreJS
    # sometimes spell the same licence differently, e.g. SPDX's
    # "AGPL-3.0-or-later" versus LibreJS's "AGPL-3.0", and SPDX's
    # "MIT" versus LibreJS's "Expat".  "0BSD" is not (yet) in LibreJS's
    # database, so it is carried through unchanged.
    _SPDX_TO_LIBREJS = {
        "AGPL-3.0-or-later": (
            "AGPL-3.0",
            "https://www.gnu.org/licenses/agpl-3.0.html",
        ),
        "CC-BY-3.0": ("CC-BY-3.0", "https://creativecommons.org/licenses/by/3.0/"),
        "MIT": ("Expat", "http://www.jclark.com/xml/copying.txt"),
        "X11": (
            "X11",
            "magnet:?xt=urn:btih:5305d91886084f776adcf57509a648432709a7c7&dn=x11.txt",
        ),
        "0BSD": ("0BSD", "https://opensource.org/license/0bsd/"),
    }

    @classmethod
    def _spdx_to_librejs(cls, spdx: str) -> tuple[str, str | None]:
        """Map an SPDX license identifier to a LibreJS name and URL.

        Returns a ``(name, url)`` pair.  Raises ``ValueError`` if the
        identifier is not one we know how to present.
        """
        try:
            return cls._SPDX_TO_LIBREJS[spdx]
        except KeyError:
            raise ValueError(f"no LibreJS mapping for SPDX license {spdx!r}") from None

    @classmethod
    def _spdx_identifier(cls, script: Path) -> str:
        """Return the SPDX license identifier declared in a script's header.

        Raises:
            ValueError: if the file does not declare an SPDX identifier.
        """
        text = script.read_text(errors="replace")
        m = re.search(r"SPDX-License-Identifier:\s*(\S+)", text[:2048])
        if m is None:
            raise ValueError(f"no SPDX license identifier in {script}")
        return m.group(1)

    @classmethod
    def first_party_entries(cls) -> list[dict]:
        """Return licence entries for Plom's own JavaScript.

        These live under ``plom_server/static/js/`` and their licence
        comes from the SPDX identifier in each file's header.  The
        ``script`` key is a path relative to the static root, suitable
        for the ``{% static %}`` template tag, so that it matches the
        URL at which the browser actually loads the script.
        """
        entries: list[dict] = []
        static_dir = Path(settings.BASE_DIR) / "static"
        js_dir = static_dir / "js"
        if not js_dir.is_dir():
            return entries
        for script in sorted(js_dir.glob("*.js")):
            static_path = f"js/{script.name}"
            spdx = cls._spdx_identifier(script)
            try:
                license_name, license_url = cls._spdx_to_librejs(spdx)
            except ValueError as err:
                raise ValueError(f"{err} in {script}") from None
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
        from the ``spdx_license`` field of the downloader table, mapped
        here to the identifiers LibreJS recognises.
        """
        entries: list[dict] = []
        for row in get_js.table:
            assert isinstance(row, dict)
            spdx = row.get("spdx_license")
            license_name, license_url = cls._spdx_to_librejs(spdx)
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
