#!/usr/bin/env python3

# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2020-2021 Andrew Rechnitzer
# Copyright (C) 2020-2026 Colin B. Macdonald
# Copyright (C) 2021 Elizabeth Xiao
# Copyright (C) 2025 Aidan Murphy

"""Plom script for digital return tasks.

Hasn't been used in a while, maybe deprecated, but could be resurrected.
"""

__copyright__ = "Copyright (C) 2020-2026 Andrew Rechnitzer, Colin B. Macdonald, et al"
__credits__ = "The Plom Project Developers"
__license__ = "AGPL-3.0-or-later"

import argparse
from textwrap import dedent

from plom.finish import __version__
from plom.finish import make_coded_return_webpage


def get_parser():
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n")[0],
        epilog="\n".join(__doc__.split("\n")[1:]),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--version", action="version", version="%(prog)s " + __version__
    )

    sub = parser.add_subparsers(dest="command")

    spCodedReturn = sub.add_parser(
        "webpage",
        help="Create HTML page for digital return",
        description="Prepare HTML page for return using out-of-band per-student secret codes.",
        epilog=dedent("""
            The webpage will be in `codedReturn` and the secret codes in
            `return_codes.csv`.

            There may be scripts in `share/plom/contrib` to assist with
            distributing the secret codes.

            This command must have access to the results of `reassemble`.
        """),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    # TODO: does this *need* to match the server shortname?
    spCodedReturn.add_argument(
        "--shortname",
        type=str,
        help="""
            A short code that represents the assessment, should be something
            like 'm130ex'; probably you want this to match the Plom server
            specification.  See docs.
        """,
    )
    spCodedReturn.add_argument(
        "--longname",
        type=str,
        help="""
            A longer human readable description of the assessment.
            Enclose it in quotes, like "Math 130 Exam".
        """,
    )
    spCodedReturn.add_argument(
        "--solutions",
        action="store_true",
        help="""
            Add a 'get solutions' button to the return website.
        """,
    )
    spCodedReturn.add_argument(
        "--hex",
        action="store_true",
        help="""
            Use a string of hexadecimal instead of decimal digits for the
            secret codes.
            More secure but may cause problems if you use certain Canvas
            workarounds to distribute the codes.
        """,
    )
    spCodedReturn.add_argument(
        "--digits",
        type=int,
        default=9,
        metavar="N",
        action="store",
        help="Length of the secret code.  Defaults to 9.",
    )
    spCodedReturn.add_argument(
        "--salt",
        type=str,
        help="""
            Instead of random codes, use a hash of the student ID, salted
            with the string SALT.  The codes will then be reproducible by
            anyone who knows this string (and the student IDs).
            As its susceptible to offline attacks, a longer string is
            recommended: you can put quotes around a phrase e.g.,
            `--salt "Many a slip twixt the cup and the lip"`.
        """,
    )
    return parser


def main():
    parser = get_parser()
    args = parser.parse_args()

    if args.command == "webpage":
        make_coded_return_webpage(
            args.shortname,
            use_hex=args.hex,
            digits=args.digits,
            longname=args.longname,
            salt=args.salt,
            solutions=args.solutions,
        )
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
