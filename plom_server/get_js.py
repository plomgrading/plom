#!/usr/bin/env -S python3 -u
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Colin B. Macdonald
# Copyright (C) 2026 Aidan Murphy

import argparse
import hashlib
import logging
import re
import shutil
import tempfile
from base64 import b64encode
from pathlib import Path

import requests

log = logging.getLogger(__name__)

# Javascript/CSS 3rd-party-library downloader
# ===========================================
#
# This downloads our Javascript and CSS dependencies for local static
# caching.
#
# FAQ: why not learn `npm` or something?  Yes please help.
#
# Maintenance
# -----------
#
# Bump these sometimes!

# Note: "license" here uses the names that GNU LibreJS recognises (see its
# license_definitions.json).  In particular the MIT/X11 license is called
# "Expat" by LibreJS, so we use "Expat" rather than "MIT".  "0BSD" is not
# (yet) in LibreJS's database.

#: canonical URL for each LibreJS license identifier.  This includes
#: the identifiers used in the table below (for third-party libraries)
#: and the ones used by Plom's own JavaScript.  Imported by
#: plom_server.Base.services.javascript_licensing so the URL mapping
#: lives in one place.
LIBREJS_LICENSE_URLS = {
    "AGPL-3.0": "https://www.gnu.org/licenses/agpl-3.0.html",
    "CC-BY-3.0": "https://creativecommons.org/licenses/by/3.0/",
    "Expat": "http://www.jclark.com/xml/copying.txt",
    "X11": "magnet:?xt=urn:btih:5305d91886084f776adcf57509a648432709a7c7&dn=x11.txt",
    "0BSD": "https://opensource.org/license/0bsd/",
}

table = [
    {
        "name": "Bootstrap-js",
        "license": "Expat",
        "files": [
            {
                "url": "https://cdn.jsdelivr.net/npm/bootstrap@5.3.8/dist/js/bootstrap.bundle.min.js",
                "hash": "sha384-FKyoEForCGlyvwx9Hj09JcYn3nv7wiPVlz7YYwJrWVcXK/BmnVDxM+D2scQbITxI",
            },
            {
                "url": "https://cdn.jsdelivr.net/npm/bootstrap@5.3.8/dist/js/bootstrap.bundle.min.js.map",
                "hash": "sha256-xhEj5YzApLZdc3ugcMSFkRs9vsbXuAK99mKDlavZwIs=",
            },
            {
                "url": "https://cdn.jsdelivr.net/npm/bootstrap@5.3.8/dist/css/bootstrap.min.css",
                "hash": "sha384-sRIl4kxILFvY47J16cr9ZwB07vP4J8+LH7qKQnuqkuIAvNWLzeN8tE5YBujZqJLB",
            },
            {
                "url": "https://cdn.jsdelivr.net/npm/bootstrap@5.3.8/dist/css/bootstrap.min.css.map",
                "hash": "sha256-SBRPr2qg+zzSznSNlzAjj4iPSrcV8F2r0cmvLFZxmIo=",
            },
        ],
    },
    {
        "name": "Bootstrap-Icons",
        "license": "Expat",
        "files": [
            {
                "url": "https://cdn.jsdelivr.net/npm/bootstrap-icons@1.13.2/font/bootstrap-icons.css",
                "hash": "sha256-YNpYiT7G8W7avaxPeaEN1zFRAQQHeC6QI2KG2w7nGZI=",
            },
            {
                "url": "https://cdn.jsdelivr.net/npm/bootstrap-icons@1.13.2/font/fonts/bootstrap-icons.woff",
                "hash": "sha256-JJKeikTaAnWI+DPU6CJA7nNL1lv5YrCLBUWvWKnOgPo=",
            },
            {
                "url": "https://cdn.jsdelivr.net/npm/bootstrap-icons@1.13.2/font/fonts/bootstrap-icons.woff2",
                "hash": "sha256-K3aJdG+H4L7q4lM4vAId0lFcL28APz09Bk2HjTgLIVA=",
            },
        ],
    },
    {
        "name": "HTMX",
        "license": "0BSD",
        "files": [
            {
                "url": "https://unpkg.com/htmx.org@2.0.11/dist/htmx.js",
                "hash": "sha256-MGEsp+PTuvQHSB8XmCgcRIHcuTOQqXItMozgcpAlBCY=",
            },
        ],
    },
    {
        "name": "htmx-ext-response-targets",
        "license": "0BSD",  # ?? probably same as htmx
        "files": [
            {
                "url": "https://cdn.jsdelivr.net/npm/htmx-ext-response-targets@2.0.4/dist/response-targets.js",
                "hash": "sha256-gR2ZLtrUUj8S+Zlohmi3nLKQDlekPEHrDCauf2ZpxBg=",
            },
        ],
    },
    {
        "name": "Alpine",
        "license": "Expat",
        "files": [
            {
                "url": "https://unpkg.com/alpinejs@3.17.4/dist/cdn.min.js",
                "filename": "alpine.js",
                "hash": "sha256-IyUZOUxsj9um82Kx2doWEG21E82/iZAR8A2qtAUd8xw=",
            },
        ],
    },
    {
        "name": "chart.js",
        "license": "Expat",
        "files": [
            {
                "url": "https://cdn.jsdelivr.net/npm/chart.js@4.5.1/dist/chart.umd.js",
                "hash": "sha256-7MPNHuuMNNIXjj9Z/WPsWj2ENYwRcwrwuZWNyIbXZSo=",
            },
        ],
    },
    {
        # Sorttable by Stuart Langridge, https://github.com/stuartlangridge/sorttable
        "name": "sorttable",
        "license": "X11",  # https://www.kryogenix.org/code/browser/sorttable/#licence
        # No, blocks direct download:
        # "url": "https://www.kryogenix.org/code/browser/sorttable/sorttable.js",
        "hash": "sha256-n3657FhpVO0BrpRmnXeQho7yfKvMVBh0QcoYkQr2O8w=",
        "zip": "https://www.kryogenix.org/code/browser/sorttable/sorttable.zip",
        "filename": "sorttable.js",
    },
    {
        # SortableJS (note not Sorttable!) https://github.com/SortableJS/Sortable
        "name": "SortableJS",
        "license": "Expat",
        "files": [
            {
                "url": "https://cdn.jsdelivr.net/npm/sortablejs@1.15.7/Sortable.min.js",
                "hash": "sha256-v0JBvHP+9/EcWaKDpp/oBRzdMcbY/1orm6IZ54Mfz3Y=",
            }
        ],
    },
    {
        # Unfortunate that we use both "Tablesort" and "sorttable"; they seem similar
        "name": "Tablesort",
        "license": "Expat",
        "files": [
            {
                "url": "https://cdn.jsdelivr.net/npm/tablesort@5.7.1/dist/tablesort.min.js",
                "hash": "sha256-7pnxfryYUXCJmgBOn2vwnn9g60tFm2v+ZoPPAUA1LGM=",
            },
            {
                "url": "https://cdn.jsdelivr.net/npm/tablesort@5.7.1/dist/sorts/tablesort.number.min.js",
                "hash": "sha256-4l2tCMUzYRgttnDQ9nDoXuoPV+XTutBDmDHHXhhCCWw=",
            },
        ],
    },
    {
        "name": "select2",
        "license": "Expat",
        "files": [
            {
                "url": "https://cdn.jsdelivr.net/npm/select2@4.1.0/dist/js/select2.min.js",
                "hash": "sha256-FWksJmZJ+8istOv7NF5+lJlIbZVRFIJBojXJ1i7qL1U=",
            },
            {
                "url": "https://cdn.jsdelivr.net/npm/select2@4.1.0/dist/css/select2.min.css",
                "hash": "sha256-XV4U1Ycwi10a159R6a6i+PRpsKArM19Vn1pLt1a4Fzc=",
            },
        ],
    },
    # Not many pages use this, so those that import it should be checked if this is bumped
    {
        "name": "JQuery",
        "license": "Expat",
        "files": [
            {
                "url": "https://code.jquery.com/jquery-3.7.1.min.js",
                "filename": "jquery.min.js",  # otherwise it has the version number
                "hash": "sha256-/JqT3SQfawRcv/BIHPThkBvs0OEvtFFmqPF/lYI/Cxo=",
            },
        ],
    },
]


def download_file(url: str, save_to: Path, *, filename: str | None = None) -> None:
    """Download a file from a URL."""
    r = requests.get(url, timeout=60)
    if filename is None:
        if "Content-Disposition" in r.headers.keys():
            filename = re.findall("filename=(.+)", r.headers["Content-Disposition"])[0]
        else:
            filename = url.split("/")[-1]
    with open(save_to / filename, "wb") as f:
        for chunk in r.iter_content(chunk_size=1024):
            f.write(chunk)


def check_present(f: Path, hash: str | None = None) -> None:
    """Verify an existing file's hash, or raise KeyError if it is missing."""
    if not f.exists():
        log.info(f" X {f}")

        raise KeyError(f"missing {f}")
    log.info(f" - {f}")
    check_file(f, hash=hash)


def check_or_download_file(
    url: str, save_to: Path, filename: str, *, hash: str | None = None
) -> None:
    """Download if not present, then check file hash.

    If hash fails, erase and try to download (once, no loop).
    """
    f = save_to / filename
    if f.exists():
        log.info(f" - {f}")
    else:
        log.info(f"Downloading {f}...")
        download_file(url, save_to, filename=filename)
    try:
        check_file(f, hash=hash)
    except ValueError as e:
        log.warning(f"   Failed hash check:\n{e}")
        log.info(f"   Erasing and trying to re-download {f}...")
        f.unlink()
        download_file(url, save_to, filename=filename)
        check_file(f, hash=hash)


def check_or_download_and_unzip(save_to, filename, zipurl, hash):
    """If file exists, check if hash, else download it by downloading and unpacking a zip."""
    f = save_to / filename
    if f.exists():
        log.info(f" - {f}")
    else:
        log.info(f"Downloading {f}...")
        with tempfile.TemporaryDirectory() as _td:
            td = Path(_td)
            download_file(zipurl, td, filename="meh.zip")
            shutil.unpack_archive(td / "meh.zip", td)
            shutil.copy(td / filename, save_to)
    check_file(f, hash=hash)


def check_file(f, hash: str | None = None) -> None:
    """Raise ValueError if a file does not match a hash, or echo sha256 is hash unknown."""
    with f.open("rb") as fh:
        c = fh.read()
        sha256 = "sha256-" + b64encode(hashlib.sha256(c).digest()).decode("utf-8")
        sha384 = "sha384-" + b64encode(hashlib.sha384(c).digest()).decode("utf-8")
    if hash is None:
        log.info(f"   {sha256}")
    elif hash.startswith("sha384-"):
        if hash != sha384:
            raise ValueError(
                f"Downloaded sha384 for {f} does not match records!\n"
                f"   - records:  {hash}\n"
                f"   - download: {sha384}"
            )
    else:
        if hash != sha256:
            raise ValueError(
                f"Downloaded sha256 for {f} does not match records!\n"
                f"   - records:  {hash}\n"
                f"   - download: {sha256}"
            )


def download_javascript_and_css_to_static(
    destdir: None | str = None, *, check_only: bool = False
):
    """Download javascript to for static caching.

    With ``check_only``, only check existence and hashes; never download.
    """
    if destdir is None:
        # Note: defaults to same dir mentioned in plom_server/settings.py
        destdir = "plom_extra_static"
    static_js = Path(destdir) / "js3rdparty"
    static_css = Path(destdir) / "css3rdparty"
    static_css_fonts = Path(destdir) / "css3rdparty/fonts"

    Path(destdir).mkdir(exist_ok=True)
    static_js.mkdir(exist_ok=True)
    static_css.mkdir(exist_ok=True)
    static_css_fonts.mkdir(exist_ok=True)
    if check_only:
        log.info("Checking for vendored JavaScript and CSS:")
    else:
        log.info("Checking/downloading vendored JavaScript and CSS:")
    for row in table:
        assert isinstance(row, dict)
        if row.get("files"):
            for f in row["files"]:
                filename = f.get("filename")
                if not filename:
                    filename = f["url"].split("/")[-1]
                fcf = filename.casefold()
                if fcf.endswith(".js"):
                    where = static_js
                elif fcf.endswith(".js.map"):
                    where = static_js
                elif fcf.endswith(".css"):
                    where = static_css
                elif fcf.endswith(".css.map"):
                    where = static_css
                elif fcf.endswith(".woff") or fcf.endswith(".woff2"):
                    where = static_css_fonts
                else:
                    raise RuntimeError(f"unexpected filetype: {f}")
                if check_only:
                    check_present(where / filename, hash=f.get("hash"))
                else:
                    check_or_download_file(
                        f["url"], where, filename, hash=f.get("hash")
                    )
        elif row.get("zip"):
            # special case for zip
            if check_only:
                check_present(static_js / row["filename"], hash=row.get("hash"))
            else:
                check_or_download_and_unzip(
                    static_js,
                    row["filename"],
                    row["zip"],
                    row.get("hash"),
                )
        else:
            raise RuntimeError(f"unexpected format in row {row}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Download vendored Javascript/CSS for local static caching."
    )
    parser.add_argument(
        "destdir",
        nargs="?",
        default=None,
        help="target directory (default: plom_extra_static)",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="only check existence and hashes; do not download",
    )
    args = parser.parse_args()
    download_javascript_and_css_to_static(args.destdir, check_only=args.check_only)
