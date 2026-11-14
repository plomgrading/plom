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

    # map SPDX licenses to something GNU LibreJS recognises, and a canonical
    # URL/magnet link (e.g. SPDX's "MIT" versus LibreJS's "Expat").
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
        """Return licence entries for Plom's own JavaScript."""
        entries: list[dict] = []
        static_dir = Path(settings.BASE_DIR) / "static"
        js_dir = static_dir / "js"
        if not js_dir.is_dir():
            return entries
        for script in sorted(js_dir.glob("*.js")):
            static_path = f"js/{script.name}"
            spdx = cls._spdx_identifier(script)
            assert isinstance(spdx, str)
            license_name, license_url = cls._SPDX_TO_LIBREJS[spdx]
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
    def third_party_entries(cls) -> list[dict]:
        """Return licence entries for the third-party JavaScript and CSS."""
        entries: list[dict] = []
        for row in get_js.table:
            assert isinstance(row, dict)
            spdx = row.get("spdx_license")
            assert isinstance(spdx, str)
            license_name, license_url = cls._SPDX_TO_LIBREJS[spdx]
            if row.get("files"):
                for f in row["files"]:
                    filename = f.get("filename")
                    if not filename:
                        filename = f["url"].split("/")[-1]
                    static_path = get_js.third_party_static_path(filename)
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
                static_path = get_js.third_party_static_path(filename)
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
