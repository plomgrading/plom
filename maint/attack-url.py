#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Aidan Murphy

"""Attempt to access a url without authentication.

This is to be updated whenever an exploit is found.
"""

import argparse
import re
import requests
import sys

# every item in this list needs to be justified
ALLOW_LIST = [
    # expect a 200 even if not logged in
    "/admin/logout/",
    # admins need a place to login
    "/admin/login/",
    # users need a place to login
    "/login/",
    # password reset needs to be exposed to set password for the first time
    "/reset/<slug:uidb64>/<slug:token>/",
    # Generic information for Plom API clients
    "/Version/",
    # Generic information for Plom API clients
    "/info/server/",
    # the equivalent of "login" for Plom API clients
    "/get_token/",
    # This regex is annoying to deal with, see comments in API/views/rubrics.py
    "/MK/rubrics/(?P<question>[0-9]{,5})$",
]

# replace Django url matching stuff with these
URL_PATH_REPLACEMENTS = {
    "int": "1",
    "str": "example",
    "slug": "example-slug",
    "uuid": "123e4567-e89b-12d3-a456-426614174000",
    "path": "1",
}


def _get_parser():
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n")[0],
        epilog="\n".join(__doc__.split("\n")[1:]),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument(
        "origin",
        type=str,
        help="The origin to test. origin is scheme+domain+port, e.g, http://localhost:8000",
    )

    parser.add_argument(
        "url_paths",
        type=str,
        help='One or more url paths to test on the given origin. It should start with a "/".',
        nargs="+",
    )

    return parser


def sub_django_url(path: str, sub_dict: dict[str, str] = URL_PATH_REPLACEMENTS) -> str:
    """Replace Django <converter:name> placeholders with sample values.

    sub_django_url("/maxmark/<int:question>")  ->  "/maxmark/1"
    """

    def repl(m):
        return sub_dict.get(m.group(1) or "str")

    return re.sub(r"<(?:(\w+):)?\w+>", repl, path)


def clean_url(url_path: str) -> str:
    """Substitute django placeholders and remove illegal chars."""
    url_path = sub_django_url(url_path)

    # remove characters not caught by the substitution
    for char in [
        "<",
        ">",
        "(",
        ")",
        "[",
        "]",
        "{",
        "}",
        ":",
        "?",
        ",",
        "*",
        "|",
        "$",
        "^",
    ]:
        url_path = url_path.replace(char, "-")

    return url_path


def assert_auth_required(resp: requests.Response) -> None:
    """Assert a request requires authentication.

    As of Nov 2026, we assume this means:
     - a 401 for dedicated API endpoints
     - a 302 redirect to either /admin/login or /login for non-api endpoints
    """
    if resp.status_code == 302:
        # confirm we've been told to login
        redirect_path = resp.headers["Location"]
        redirected_to_login = redirect_path.startswith(
            "/login"
        ) or redirect_path.startswith("/admin/login")
        assert (
            redirected_to_login
        ), f"Redirect wasn't to the login page: {redirect_path}"
    elif resp.status_code == 401:
        pass
    else:
        raise AssertionError(f"Expected status in [302, 401], got: {resp.status_code}")


def test_url(url_path: str) -> None:
    """See if a plain request with a valid CSRF token works.

    I.e., this will work if there's no auth.
    """
    resp = requests.get("http://localhost:8000/login/")
    csrf_token = resp.cookies.get("csrftoken")

    target_resp = requests.get(
        url_path,
        headers={"X-CSRFToken": csrf_token},
        allow_redirects=False,
    )
    assert_auth_required(target_resp)


def main():
    parser = _get_parser()
    args = parser.parse_args()

    skipped = []
    failures = []
    passed_count = 0
    for url_path in args.url_paths:
        if url_path in ALLOW_LIST:
            reason = f'"{url_path}" is in the allow list, skipping'
            skipped.append(
                {
                    "path": url_path,
                    "reason": reason,
                }
            )
            continue

        valid_url_path = clean_url(url_path)
        valid_url = f"{args.origin}{valid_url_path}"
        print(f'testing "{valid_url}"')
        try:
            test_url(valid_url)
            print("    PASSED :D")
            passed_count += 1
        except Exception as e:
            print(f"    FAILED: {e}")
            failures.append(
                {
                    "path": url_path,
                    "reason": str(e),
                }
            )

    # summary
    print("=" * 30)
    print(f"checked {len(args.url_paths)} paths")
    print(f"\n{passed_count} url paths passed")

    print(f"\n{len(skipped)} url paths skipped")
    for skip_dict in skipped:
        print(f' * {skip_dict["path"]:<30} - {skip_dict["reason"]}')

    print(f"\n{len(failures)} url paths failed")
    for err_dict in failures:
        print(f' * {err_dict["path"]:<30} - {err_dict["reason"]}')
    print("")

    if failures:
        sys.exit(1)


if __name__ == "__main__":
    main()
