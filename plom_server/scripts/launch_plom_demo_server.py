#!/usr/bin/env python3

# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2023-2026 Colin B. Macdonald
# Copyright (C) 2024-2026 Andrew Rechnitzer
# Copyright (C) 2025 Philip D. Loewen
# Copyright (C) 2025-2026 Aidan Murphy
# Copyright (C) 2026 Deep Shah

"""Command line tool to start a Plom demonstration server."""

__copyright__ = "Copyright (C) 2018-2026 Andrew Rechnitzer, Colin B. Macdonald, et al"
__credits__ = "The Plom Project Developers"
__license__ = "AGPL-3.0-or-later"

import argparse
import csv
import logging
import logging.config
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from shlex import split
from tempfile import TemporaryDirectory
from time import sleep

import tomllib

from plom.textools import buildLaTeX
from plom_server import __version__

from plom_server.scripts.launch_plom_server import (
    launch_gunicorn_production_server_process,
    launch_django_dev_server_process,
    launch_huey_processes,
)
from plom_server.plom_logging import get_logging_config_dict

# We duplicate the Django logging config because we don't
# want to import django in this script.
# The alternative to some of this config is:

# from django import setup as django_setup
# django_setup()
debug = os.environ.get("PLOM_DEBUG", 1) != 0
log_config_dict = get_logging_config_dict(dev=debug)
logging.config.dictConfig(log_config_dict)
log = logging.getLogger("launcher")

# TODO: not a fan of global variables, and mypy needs this to be defined
global demo_files
# so temporarily set it to "."; we'll fix it in main()
demo_files = Path(".")

global _demo_script_launch_time
_demo_script_launch_time: None | float = None


def saytime(comment: str) -> None:
    """Echo information about how long we've been running."""
    global _demo_script_launch_time
    now = time.localtime()

    if _demo_script_launch_time is None:
        _demo_script_launch_time = time.monotonic()
        log.info(f"\n{time.strftime('%H:%M:%S', now)}: Launching the timer.\n")
    if comment:
        elapsed = time.monotonic() - _demo_script_launch_time
        log.info(
            f"\n{time.strftime('%H:%M:%S', now)}: "
            f"{comment} "
            f"[{elapsed:.0f} s since launch]\n"
        )

    sys.stdout.flush()
    sys.stderr.flush()


def wait_for_user_to_type_quit() -> None:
    """Wait for correct user input and then return."""
    while True:
        x = input("Type 'quit' and press Enter to exit the demo: ")
        if x.casefold() == "quit":
            break


def get_parser() -> argparse.ArgumentParser:
    """Build the command-line parser.

    Also used by the sphinx docs: do not rename without changing there.
    """
    parser = argparse.ArgumentParser(
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
    The --stop-after and --wait-after options take many possible values.
    If both are omitted, the code behaves like `--wait-after rubrics`.

    * users = the basic plom-system (server, db, etc) are set up, and demo-users are created.
    * spec = a demo assessment specification is uploaded.
    * sources = demo assessment sources are uploaded. Also a classlist and (if selected) solutions.
    * populate = the database is populated with papers.
    * papers-built = assessment PDFs are created from the sources.
    * bundles-created = PDF bundles are created to simulate scanned student work.
    * bundles-uploaded = those PDF bundles are uploaded and their qr-codes read (but not processed further).
    * bundles-pushed = those bundles are "pushed" so that they can be graded.
    * rubrics = system and demo rubrics are created for marking.
    * qtags = demo question-tags are created.
    * auto-id = run the auto-id-reader if the external digit service is configured
    * randoiding = run rando-id'er to identify papers, will use best predictions to ID papers and else random.  You will need to have the `plom-client` installed.
    * randomarking = several rando-markers are run in parallel to leave comments and annotations on student work.  You will need to have the `plom-client` installed.
    * tagging = (future/not-yet-implemented) = pedagogy tags will be applied to questions to label them with learning goals.
    * spreadsheet = a marking spreadsheet is downloaded.
    * reassembly = marked papers are reassembled (along, optionally, with solutions).
    * reports = (future/not-yet-implemented) = instructor and student reports are built.
    """,
    )
    parser.add_argument(
        "--version", action="version", version="%(prog)s " + __version__
    )
    parser.add_argument(
        "--port", type=int, default=8000, help="Port number on which to launch server"
    )
    parser.add_argument(
        "--length",
        action="store",
        choices=["quick", "normal", "long", "plaid"],
        default="normal",
        help="Describe length of demo",
    )
    parser.add_argument(
        "--solutions",
        default=True,
        action="store_true",
        help="Upload solutions to demo server",
    )
    parser.add_argument("--no-solutions", dest="solutions", action="store_false")
    parser.add_argument("--versioned-id", dest="versioned_id", action="store_true")
    parser.add_argument(
        "--multiversion",
        action="store_true",
        default=True,
        help="Run the demo with multiple-versions (ie 3) when true (which is default) or only a single version of the assessment when false.",
    )
    parser.add_argument("--no-multiversion", dest="multiversion", action="store_false")
    parser.add_argument("--half-marks", dest="half_marks", action="store_true")
    parser.add_argument(
        "--muck",
        default=True,
        action="store_true",
        help="Run pdf-mucking to simulate poor scanning of papers (not functional yet)",
    )
    parser.add_argument("--no-muck", dest="muck", action="store_false")
    stop_wait_choices = [
        "users",
        "spec",
        "sources",
        "populate",
        "papers-built",
        "bundles-created",
        "bundles-uploaded",
        "bundles-pushed",
        "rubrics",
        "qtags",
        "auto-id",
        "randoiding",
        "randomarking",
        "tagging",
        "spreadsheet",
        "reassembly",
        "reports",
    ]
    stop_wait_group = parser.add_mutually_exclusive_group()
    stop_wait_group.add_argument(
        "--stop-after",
        action="store",
        choices=stop_wait_choices,
        nargs=1,
        help="Stop the demo sequence at a certain breakpoint. Terminate the server.",
    )
    stop_wait_group.add_argument(
        "--wait-after",
        action="store",
        choices=stop_wait_choices,
        nargs=1,
        help="Stop the demo sequence at a certain breakpoint. Leave the server running.",
    )
    prod_dev_group = parser.add_mutually_exclusive_group()
    prod_dev_group.add_argument(
        "--development",
        action="store_true",
        default=True,
        help="""
            Run the Django development webserver
            (this is the default for the demo
            but do not use this in production)."
        """,
    )
    prod_dev_group.add_argument(
        "--production",
        action="store_false",
        dest="development",
        help="Run a production Gunicorn server.",
    )
    return parser


def run_django_manage_command(cmd) -> None:
    """Run the given Django command and wait for return.

    Command must finish successfully (zero return code).

    Args:
        cmd: the command to run.
    """
    full_cmd = get_django_cmd_prefix() + " " + cmd
    subprocess.run(split(full_cmd), check=True)


def run_plom_cli_command(cmd: str) -> None:
    """Run the given plom-cli command and wait for return.

    Command must finish successfully (zero return code).

    Args:
        cmd: the command to run, in a form close to what would be entered
            after `plom-cli` or `python3 -m plom.cli` on the command line.
            The full command will be echoed to stdout.
    """
    cmd = "python3 -m plom.cli " + cmd
    log.info(f"\nIssuing this command: {cmd}\n")
    # Some gitlab CI environments do not expose plom-cli
    # (but things are in a bad way if python3 -m doesn't work)
    subprocess.run(split(cmd), check=True)


def popen_django_manage_command(cmd) -> subprocess.Popen:
    """Run the given Django command using a process Popen and return a handle to the process.

    The stdout and stderr of the process will be merged into the
    usual stdout and stderr.

    Args:
        cmd: the command to run.

    Returns:
        A subprocess.Popen class that can be used to terminate the
        background command.  You'll probably want to do some checking
        that the process is up, as it could fail almost instantly
        following this command.  Or at any time really.

    Raises:
        OSError: such as FileNotFoundError if the command cannot be
            found.  But note lack of failure here is no guarantee
            the process is still running at any later time; such is
            the nature of inter-process communication.
    """
    full_cmd = get_django_cmd_prefix() + " " + cmd
    # perhaps unnecessary?
    # return subprocess.Popen(split(full_cmd), stdout=sys.stdout, stderr=sys.stderr)
    return subprocess.Popen(split(full_cmd))


def get_django_cmd_prefix() -> str:
    """Return the basic command to be used to run Django commands."""
    if os.environ.get("DJANGO_SETTINGS_MODULE"):
        return "django-admin"
    return "python3 manage.py"


def _get_demo_num_questions() -> int:
    """Helper to grab the default spec and report how many questions it has."""
    spec_file = demo_files / "demo_assessment_spec.toml"
    with spec_file.open("rb") as f:
        spec = tomllib.load(f)
    return spec["numberOfQuestions"]


def _get_demo_num_versions() -> int:
    """Helper to grab the default spec and report how many versions it has."""
    spec_file = demo_files / "demo_assessment_spec.toml"
    with spec_file.open("rb") as f:
        spec = tomllib.load(f)
    return spec["numberOfVersions"]


def upload_demo_assessment_spec_file(*, multiversion=True) -> None:
    """Upload a demo assessment spec.

    Keyword Args:
        multiversion: if True upload demo soln spec for multiversion assessment,
            else upload spec for a single assessment version.
    """
    spec_file = demo_files / "demo_assessment_spec.toml"
    if multiversion:
        log.info("Uploading demo assessment spec")
        run_plom_cli_command(f"upload-spec {spec_file}")
        return

    log.info("Hacking spec for single version...")
    with spec_file.open("r") as fh:
        s = fh.read()
    s = re.sub(r"numberOfVersions = .*", r"numberOfVersions = 1", s)
    s = re.sub(r"select = .*", r"", s)
    with TemporaryDirectory() as tmpdir:
        spec_file = Path(tmpdir) / "demo_assessment_spec_single_version.toml"
        with spec_file.open("w") as fh:
            fh.writelines(s)
        run_plom_cli_command(f"upload-spec {spec_file}")


def _build_with_and_without_soln(source_path: Path) -> None:
    """Build soln and non-soln form of the assessment, writing PDF files into the CWD."""
    source_path_tex = source_path.with_suffix(".tex")
    if not source_path_tex.exists():
        raise ValueError(f"Cannot open file {source_path_tex}")

    # read in the .tex as a big string
    with source_path_tex.open("r") as fh:
        original_data = fh.read()

    # comment out the '\printanswers' line
    no_soln_data = re.sub(r"\\printanswers", r"% \\printanswers", original_data)
    # just the filename, in the CWD
    no_soln_pdf_filename = Path(source_path.stem + ".pdf")
    if no_soln_pdf_filename.exists():
        log.info(f"  - skipping build of {no_soln_pdf_filename} b/c it already exists")
    else:
        with open(no_soln_pdf_filename, "wb") as f:
            r, stdouterr = buildLaTeX(no_soln_data, f)
        if r != 0:
            log.error(stdouterr)
            raise RuntimeError(
                f"LaTeX build {no_soln_pdf_filename} failed with exit code {r}: "
                "stdout/stderr shown above"
            )
        log.info(f"  - successfully built {no_soln_pdf_filename}")

    # remove any %-comments on line with '\printanswers'
    yes_soln_data = re.sub(r"%\s+\\printanswers", r"\\printanswers", original_data)
    yes_soln_pdf_filename = Path(source_path.stem + "_solutions.pdf")
    if yes_soln_pdf_filename.exists():
        log.info(f"  - skipping build of {yes_soln_pdf_filename} b/c it already exists")
    else:
        with open(yes_soln_pdf_filename, "wb") as f:
            r, stdouterr = buildLaTeX(yes_soln_data, f)
        if r != 0:
            log.error(stdouterr)
            raise RuntimeError(
                f"LaTeX build {yes_soln_pdf_filename} failed with exit code {r}: "
                "stdout/stderr shown above"
            )
        log.info(f"  - successfully built {yes_soln_pdf_filename}")


def build_demo_assessment_source_pdfs(*, multiversion=True) -> None:
    """Build the demo source PDF files.

    Keyword Args:
        multiversion: if True build multiple sources, else only build
            the version-1 source pdf.
    """
    log.info("Building assessment / solution source pdfs from tex in temp dirs")
    num_versions = _get_demo_num_versions() if multiversion else 1
    for v in range(1, num_versions + 1):
        filename = f"assessment_v{v}"
        _build_with_and_without_soln(demo_files / filename)


def upload_demo_assessment_source_files(*, multiversion=True):
    """Upload demo assessment source pdfs.

    Keyword Args:
        multiversion: if True upload multiple source pdfs, else only upload
            the version-1 source pdf.
    """
    log.info("Uploading demo assessment source pdfs")
    num_versions = _get_demo_num_versions() if multiversion else 1
    for v in range(1, num_versions + 1):
        source_pdf = f"assessment_v{v}.pdf"
        # run_django_manage_command(f"plom_preparation_source upload -v {v} {source_pdf}")
        run_plom_cli_command(f"upload-source {source_pdf} -v {v}")


def upload_demo_solution_files(*, multiversion=True):
    """Upload demo solution spec and solution pdfs.

    Keyword Args:
        multiversion: if True upload multiple soln pdfs, else only upload
            the version-1 solution pdf.
    """
    log.info("Uploading demo solution spec")
    soln_spec_path = demo_files / "demo_solution_spec.toml"
    log.info("Uploading demo solution pdfs")
    run_django_manage_command(f"plom_soln_spec upload {soln_spec_path}")
    num_versions = _get_demo_num_versions() if multiversion else 1
    for v in range(1, num_versions + 1):
        soln_pdf_path = f"assessment_v{v}_solutions.pdf"
        run_django_manage_command(f"plom_soln_sources upload -v {v} {soln_pdf_path}")


def upload_demo_classlist(length="normal"):
    """Upload a classlist for the demo."""
    if length == "long":
        cl_path = demo_files / "cl_for_long_demo.csv"
    elif length == "plaid":
        cl_path = demo_files / "cl_for_plaid_demo.csv"
    elif length == "quick":
        cl_path = demo_files / "cl_for_quick_demo.csv"
    else:  # for normal
        cl_path = demo_files / "cl_for_demo.csv"

    run_plom_cli_command("delete-classlist")
    # run_django_manage_command(f"plom_preparation_classlist upload {cl_path}")
    run_plom_cli_command(f"upload-classlist {cl_path}")


def populate_the_database(length="normal"):
    """Build a qv-map for the demo and populate the database."""
    production = {"quick": 35, "normal": 70, "long": 600, "plaid": 1200}
    log.info(
        f"Building a question-version map and populating the database with {production[length]} papers"
    )
    run_plom_cli_command(f"set-pqvmap -n {production[length]} -i 1 --foreground")
    log.info("Paper database is now populated")


def download_the_qvmap(filepath: Path):
    """Download the qv-map."""
    log.info("Downloading the question-version map")
    run_plom_cli_command(f"get-pqvmap -o {filepath}")


def depopulate_the_database():
    """Clear the qv-map and database.

    Note - runs in foreground; blocks until completed.
    """
    log.info("Clearing the database and qv-map")
    run_plom_cli_command("delete-pqvmap --foreground")


def read_hack_and_resave_qvmap(filepath: Path):
    """Read qvmap file, set odd rows id.version to 2, resave.

    Note - we do not use version 3 id page at all.
    """
    num_versions = _get_demo_num_versions()
    assert num_versions >= 2

    with open(filepath) as fh:
        reader = csv.DictReader(fh)
        qvmap_rows = [row for row in reader]
    # even paper numbers should get id-version 2
    for n, row in enumerate(qvmap_rows):
        if int(row["paper_number"]) % 2 == 0:
            qvmap_rows[n]["id.version"] = 2
    headers = list(qvmap_rows[0].keys())
    with open(filepath, "w") as fh:
        writer = csv.DictWriter(fh, fieldnames=headers)
        writer.writeheader()
        for row in qvmap_rows:
            writer.writerow(row)


def upload_the_qvmap(filepath: Path):
    """Upload a qv-map from a file."""
    log.info("Uploading the question-version map")
    run_plom_cli_command(f"set-pqvmap --file {filepath} --foreground")


def build_all_papers_and_wait():
    """Trigger build all the printable paper pdfs and wait for completion."""
    run_django_manage_command("plom_build_paper_pdfs --start-all")
    # since this is a background Huey job, we need to
    # wait until all those pdfs are actually built -
    # we can get that by looking at output from plom_build_paper_pdfs --status
    pdf_status_cmd = get_django_cmd_prefix() + " plom_build_paper_pdfs --count-done"
    while True:
        out_papers = subprocess.check_output(split(pdf_status_cmd)).decode("utf-8")
        if "all" in out_papers.casefold():
            break
        else:
            log.info(out_papers.strip())
            sleep(1)
    log.info("All paper PDFs are now built.")


def download_zip() -> None:
    """Use 'plom_build_paper_pdfs' to download a zip of all paper-pdfs."""
    run_django_manage_command("plom_build_paper_pdfs --download-all")
    log.info("Downloaded a zip of all the papers")


def run_demo_preparation_commands(
    *,
    length="normal",
    stop_after=None,
    solutions=True,
    versioned_id=False,
    multiversion=True,
) -> bool:
    """Run commands to prepare a demo assessment.

    In order it runs:
        * (users): create demo users,
        * (spec): upload the demo spec,
        * (sources): upload the source pdfs
            >> will also upload solutions at this point if instructed by user
            >> will also upload the classlist
        * (populate): make the qv-map and populate the database
        * (papers-built): make the paper-pdfs
        * finally - download a zip of all the papers, and set preparation as completed.

    KWargs:
        length = the length of the demo: quick, normal, long, plaid.
        stop_after = after which step should the demo be stopped, see list above.
        solutions = whether or not to upload solutions as part of the demo.
        versioned_id = whether or not to use multiple versions of the id pages.
        multiversion= if True run with 3 versions of the assessment, else run demo with only a single assessment version

    Returns: a bool to indicate if the demo should continue (true) or stop (false).
    """
    # in order the demo will

    # TODO = remove this demo-specific command
    run_django_manage_command("plom_create_demo_users")
    run_django_manage_command("plom_leadmarker_membership --toggle demoMarker1")
    run_django_manage_command("plom_leadmarker_membership --toggle demoMarker2")

    saytime("Users created.")

    if stop_after == "users":
        log.info("Stopping after users created.")
        return False

    upload_demo_assessment_spec_file(multiversion=multiversion)

    saytime("Assessment specification is uploaded.")

    if stop_after == "spec":
        log.info("Stopping after assessment specification uploaded.")
        return False

    build_demo_assessment_source_pdfs(multiversion=multiversion)
    upload_demo_assessment_source_files(multiversion=multiversion)
    if solutions:
        upload_demo_solution_files(multiversion=multiversion)
    upload_demo_classlist(length)
    run_plom_cli_command("region-subdivide-page 9 23.5 38.5")
    # run_plom_cli_command("set-region 1 0.02 0.03 0.98 0.97")
    run_plom_cli_command("get-regions")

    saytime("Finished uploading assessment sources and classlist.")

    if stop_after == "sources":
        log.info("Stopping after assessment sources and classlist uploaded.")
        return False

    populate_the_database(length)
    # if using multiple versions of the id page, then
    # after populating, download the qvmap, clear the db,
    # hack the qvmap and then upload the new qvmap.
    if versioned_id and multiversion:
        with TemporaryDirectory() as tdir:
            tmp_qv_path = Path(tdir) / "tmp_qv_filename.csv"
            download_the_qvmap(tmp_qv_path)
            depopulate_the_database()
            read_hack_and_resave_qvmap(tmp_qv_path)
            upload_the_qvmap(tmp_qv_path)

    saytime("Finished populating the database and tweaking the qvmap.")

    if stop_after == "populate":
        log.info("Stopping after paper-database populated.")
        return False

    build_all_papers_and_wait()

    saytime("Finished building the papers.")

    if stop_after == "papers-built":
        log.info("Stopping after papers_built.")
        return False
    # download a zip of all the papers.
    download_zip()

    # now set preparation status as done
    # note that this also creates system rubrics and
    # builds substitute page images
    log.info("Setting papers are printed")
    run_django_manage_command("plom_preparation_status --set finished")
    log.info("For testing purposes, set papers are not printed and then set it again.")
    run_django_manage_command("plom_preparation_status --set todo")
    run_django_manage_command("plom_preparation_status --set finished")

    saytime("")

    return True


def build_the_bundles(length="normal", versioned_id=False):
    """Create bundles of papers to simulate scanned student papers.

    Note: takes the pdf of each paper directly from the file
        system, not the downloaded zip. The bundles are then
        saved in the current directory.

    KWargs:
        length = the length of the demo.
        versioned_id = whether using multiple versions of id-page
    """
    if versioned_id:
        run_django_manage_command(
            f"plom_demo_bundles --length {length} --action build --versioned-id"
        )
    else:
        run_django_manage_command(f"plom_demo_bundles --length {length} --action build")


def upload_the_bundles(length="normal"):
    """Uploads the demo bundles from the working directory.

    Note that this waits for the uploads to process and then also
    triggers the qr-code reading and waits for that to finish.

    KWargs:
        length = the length of the demo.
    """
    run_django_manage_command(f"plom_demo_bundles --length {length} --action upload")
    run_django_manage_command("plom_staging_bundles wait")
    # delete the first bundle and upload it again so that we exercise
    # that part of the code-base.
    log.info("For testing purposes, delete first bundle and upload it again.")
    run_django_manage_command(f"plom_demo_bundles --length {length} --action delreup")
    run_django_manage_command("plom_staging_bundles wait")
    # now trigger reading of qr-codes
    run_django_manage_command(f"plom_demo_bundles --length {length} --action read")
    run_django_manage_command("plom_staging_bundles wait")
    run_django_manage_command(f"plom_demo_bundles --length {length} --action map_hw")


def push_the_bundles(length):
    """Pushes the demo bundles from staging to the server.

    Only pushes 'perfect' bundles (those without errors). It
    also IDs any (pushed) homework bundles.
    """
    run_django_manage_command(f"plom_demo_bundles --length {length} --action push")
    run_django_manage_command(f"plom_demo_bundles --length {length} --action id_hw")


def run_demo_bundle_scan_commands(
    *,
    stop_after=None,
    length="normal",
    muck=False,
    versioned_id=False,
) -> bool:
    """Run commands to step through the scanning process in the demo.

    In order it runs:
        * (bundles-created): create bundles of papers; system will also make random annotations on these papers to simulate student work. (Optionally) the system will "muck" the papers to simulate poor scanning.
        * (bundles-uploaded): upload the bundles and read their qr-codes
        * finally - push the bundles and id any homework bundles.

    KWargs:
        stop_after = after which step should the demo be stopped, see list above.
        length = the length of the demo: quick, normal, long, plaid.
        muck = whether or not to "muck" with the mock bundles - this is intended to imitate the effects of poor scanning. Not yet functional.

    Returns: a bool to indicate if the demo should continue (true) or stop (false).
    """
    build_the_bundles(length, versioned_id=versioned_id)
    if stop_after == "bundles-created":
        return False

    upload_the_bundles(length)
    if stop_after == "bundles-uploaded":
        return False

    push_the_bundles(length)
    if stop_after == "bundles-pushed":
        return False

    return True


def run_the_auto_id_reader() -> None:
    """Run the auto ID reader when the external digit service is configured."""
    if not os.environ.get("PLOM_ML_SERVICE_URL", "").strip():
        log.info(
            "Skipping the auto ID reader because PLOM_ML_SERVICE_URL is not "
            "configured. The rando-IDer will identify the remaining papers."
        )
        return

    run_django_manage_command("plom_run_id_reader --run")
    run_django_manage_command("plom_run_id_reader --wait")


def _ensure_client_available():
    try:
        # tell MyPy to ignore this for testing
        from plom.client import __version__ as clientversion  # type: ignore
    except ImportError as err:
        # We should be able to delete this "plomclient" try-except-else in say 2027 or so
        try:
            from plomclient.client import __version__ as clientversion  # type: ignore
        except ImportError:
            pass
        else:
            raise RuntimeError(
                "The randoiding and randomarking utilities depend on plom-client,"
                f" which is installed but is too old: {clientversion}\n"
                "Either upgrade plom-client, or stop the demo earlier."
            ) from None
        raise RuntimeError(
            "The randoiding and randomarking utilities depend on plom-client, "
            f"which is not installed:\n  {err}.\n"
            "Either install plom-client, or stop the demo earlier."
        ) from None
    log.info(f"Good, we have plom-client installed, version {clientversion}")


def run_the_randoider(*, port):
    """Run the rando-IDer.

    All papers will be ID'd after this call.
    """
    _ensure_client_available()

    # TODO: hardcoded http://
    srv = f"http://localhost:{port}"
    # list of markers and their passwords
    users = [
        ("demoMarker1", "demoMarker1"),
    ]

    cmd = f"python3 -m plom.client.randoIDer -s {srv} -u {users[0][0]} -w {users[0][1]} --use-predictions"
    log.info(f"RandoIDing!  calling: {cmd}")
    subprocess.check_call(split(cmd))


def run_the_randomarker(*, port, half_marks=False):
    """Run the rando-Marker.

    All papers will be marked after this call.
    """
    _ensure_client_available()

    # TODO: hardcoded http://
    srv = f"http://localhost:{port}"
    # list of markers and their passwords and percentage to mark
    users = [
        ("demoMarker1", "demoMarker1", 100),
        ("demoMarker2", "demoMarker2", 75),
        ("demoMarker3", "demoMarker3", 75),
        ("demoMarker4", "demoMarker4", 50),
        ("demoMarker5", "demoMarker5", 50),
    ]

    randomarker_processes = []
    for X in users[1:]:
        cmd = f"python3 -m plom.client.randoMarker -s {srv} -u {X[0]} -w {X[1]} --partial {X[2]} --download-rubrics"
        if half_marks:
            cmd += " --allow-half"
        log.info(f"RandoMarking!  calling: {cmd}")
        randomarker_processes.append(subprocess.Popen(split(cmd)))
        sleep(0.5)
    # now wait for those markers
    while True:
        poll_values = [X.poll() for X in randomarker_processes]
        # check for errors = non-zero non-None return values
        for pv in poll_values:
            if pv not in [0, None]:
                raise subprocess.SubprocessError(
                    "One of the rando-marker processes finished with a non-zero exit status."
                )
        if any(X is None for X in poll_values):
            # we are still waiting on a rando-marker.
            sleep(2)
        else:  # all rando-markers are done
            break

    # now a final run to do any remaining tasks
    for X in users[:1]:
        cmd = f"python3 -m plom.client.randoMarker -s {srv} -u {X[0]} -w {X[1]} --partial 100 --download-rubrics"
        if half_marks:
            cmd += " --allow-half"
        log.info(f"RandoMarking!  calling: {cmd}")
        subprocess.check_call(split(cmd))


def push_demo_rubrics(*, multiversion=True):
    """Push demo rubrics from toml."""
    num_questions = _get_demo_num_questions()
    for question_idx in range(1, num_questions + 1):
        rubric_toml = demo_files / f"demo_assessment_rubrics_q{question_idx}.toml"
        run_django_manage_command(f"plom_rubrics push manager {rubric_toml}")
    if multiversion:
        rubric_toml = demo_files / "demo_assessment_rubrics_q4_version_specific.toml"
        run_django_manage_command(f"plom_rubrics push manager {rubric_toml}")


def create_and_link_question_tags():
    """Create the demo question tags and link them to some questions."""
    num_questions = _get_demo_num_questions()
    qtags_csv = demo_files / "demo_assessment_qtags.csv"
    # upload question-tags as user "manager"
    run_django_manage_command(f"upload_qtags_csv {qtags_csv} manager")
    # link questions to tags as user "manager"
    # WARNING - HARDCODED LIST
    # TODO: what is the connection between this hardcoded stuff and the contents of the CSV above?
    # TODO: presumably these "tag" must each appear in the csv above (?)
    for tag, question_idx in [
        ("limits", 1),
        ("derivatives", 2),
        ("derivatives", 3),
        ("applications", 3),
        ("applications", 4),
        ("arithmetic", 5),
    ]:
        assert question_idx in range(1, num_questions + 1)
        run_django_manage_command(
            f"link_question_with_tag {question_idx} {tag} manager"
        )


def run_marking_commands(
    *, port: int, stop_after=None, half_marks=False, multiversion=True
) -> bool:
    """Run commands to step through the marking process in the demo.

    In order it runs:
        * (rubrics): Make system and demo rubrics.
        * (qtags): Make and apply question/pedagogy-tags
        * (auto-id): Run the auto ID reader when the digit service is configured
        * (randoder): make random id-er on papers (this will use the best predictions to id.)
        * (randomarker): make random marking-annotations on papers.

    KWargs:
        stop_after = after which step should the demo be stopped, see list above.
        port = the port on which the demo is running.
        half_marks = whether or not to use +/- half-mark rubrics
        multiversion= whether or not to run with multiple versions of the assessment

    Returns: a bool to indicate if the demo should continue (true) or stop (false).
    """
    # add rubrics, question-tags and then run the randomaker.
    # add system rubrics first, then push the demo ones from toml
    if half_marks:
        log.info("Using +/- 0.5 rubrics")
        run_django_manage_command("plom_rubrics half manager")
    push_demo_rubrics(multiversion=multiversion)
    if stop_after == "rubrics":
        return False

    create_and_link_question_tags()
    if stop_after == "qtags":
        return False

    run_the_auto_id_reader()
    if stop_after == "auto-id":
        return False

    run_the_randoider(port=port)
    if stop_after == "randoiding":
        return False

    run_the_randomarker(port=port, half_marks=half_marks)
    if stop_after == "randomarking":
        return False

    return True


def run_finishing_commands(*, stop_after=None, solutions=True) -> bool:
    """Run the finishing commands."""
    log.info("Reassembling all marked papers.")
    run_django_manage_command("plom_reassemble")
    run_django_manage_command("plom_reassemble --wait")
    # if errors, status has non-zero return code, raising an exception
    run_django_manage_command("plom_reassemble --status")
    if solutions:
        log.info("Constructing individual solution pdfs for students.")
        run_django_manage_command("plom_build_all_soln")

    if stop_after == "reassembly":
        return False

    log.info("Downloading a csv of student marks.")
    run_django_manage_command("plom_download_marks_csv")
    if stop_after == "spreadsheet":
        return False

    log.info(">> Future plom dev will include instructor-report download here.")
    log.info(">> Future plom dev will include student-reports download here.")
    return True


def main():
    """The Plom demo script."""
    saytime("")  # Launch the chatty timer.

    args = get_parser().parse_args()

    # cast stop-after, wait-after from list of options to a singleton or None
    if args.stop_after:
        stop_after = args.stop_after[0]
        wait_at_end = False
    else:
        wait_at_end = True
        if args.wait_after:
            stop_after = args.wait_after[0]
        else:
            # default if no stop/wait after specified
            stop_after = "rubrics"

    if not args.development and not args.port:
        log.warning("You must supply a port for the production server.")

    # TODO: I guess?
    os.environ["DJANGO_SETTINGS_MODULE"] = "plom_server.settings"
    # TODO: needed for plom-cli, not entirely comfortable with the hardcoding here
    os.environ["PLOM_SERVER"] = f"http://localhost:{args.port}"
    os.environ["PLOM_USERNAME"] = "manager"
    os.environ["PLOM_PASSWORD"] = "1234"

    # we specify this directory relative to the plom_server
    global demo_files
    # TODO: better to just port all of this to importlib.resources
    import plom_server

    (_path,) = plom_server.__path__
    demo_files = Path(_path) / "demo_files/"

    assert demo_files.exists(), "cannot continue w/o demo files"

    run_django_manage_command("plom_clean_misc")
    run_django_manage_command("plom_database --drop-database --yes")
    run_django_manage_command("plom_database --create-database")
    run_django_manage_command("migrate")
    run_django_manage_command("plom_database --create-database-metadata")
    log.info("Database initial migrate complete")

    saytime("Finished refreshing the database.")

    # build the user-groups and the admin and manager users
    run_django_manage_command("plom_create_groups")
    run_django_manage_command(
        f"plom_make_first_users --manager-login manager 1234 --port {args.port}"
    )
    # build extra-page and scrap-paper PDFs
    run_django_manage_command("plom_build_scrap_extra_pdfs")

    run_django_manage_command("plom_get_static_javascript")

    saytime("Finished making groups and early users, extra pages, and scrap paper.")

    if not args.development:
        run_django_manage_command("collectstatic --clear --no-input")

    # now put main things inside a try/finally so that we
    # can clean up the Huey/server processes on exit.
    huey_processes, server_process = None, None
    try:
        log.info("v" * 50)
        huey_processes = launch_huey_processes()
        if args.development:
            server_process = launch_django_dev_server_process(port=args.port)
        else:
            server_process = launch_gunicorn_production_server_process(port=args.port)
        # processes still running after small delay? probably working
        sleep(0.25)
        for hp in huey_processes:
            r = hp.poll()
            if r is not None:
                raise RuntimeError(f"Problem with Huey process {hp.pid}: exit code {r}")
        r = server_process.poll()
        if r is not None:
            raise RuntimeError(f"Problem with server process: exit code {r}")
        log.info("^" * 50)

        log.info("*" * 50)
        log.info("> Running demo specific commands")
        log.info(">> Preparation of assessment")
        while True:
            if not run_demo_preparation_commands(
                length=args.length,
                stop_after=stop_after,
                solutions=args.solutions,
                versioned_id=args.versioned_id,
                multiversion=args.multiversion,
            ):
                break

            saytime("Launching scanning process ...")
            log.info(">> Scanning of papers")
            if not run_demo_bundle_scan_commands(
                length=args.length,
                stop_after=stop_after,
                muck=args.muck,
                versioned_id=args.versioned_id,
            ):
                break

            log.info("*" * 50)
            saytime("Launching marking process ...")
            log.info(">> Ready for marking")
            if not run_marking_commands(
                port=args.port,
                stop_after=stop_after,
                half_marks=args.half_marks,
                multiversion=args.multiversion,
            ):
                break

            log.info("*" * 50)
            log.info(">> Ready for finishing")
            saytime("Launching finishing process ....")
            run_finishing_commands(stop_after=stop_after, solutions=args.solutions)
            break

        if args.development:
            saytime("Development server is running, with all setup complete.")
            if wait_at_end:
                wait_for_user_to_type_quit()
            else:
                log.info("Demo process finished.")
        else:
            log.info("Running production server, will not quit on user-input.")
            server_process.wait()
    finally:
        log.info("v" * 50)
        log.info("Shutting down Huey and Django dev server")
        for hp in huey_processes:
            hp.terminate()
        if server_process:
            server_process.terminate()
        saytime("Cleanup commands all issued. Stopping now.")
        log.info("^" * 50)


if __name__ == "__main__":
    main()
