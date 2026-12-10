# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2019-2020 Andrew Rechnitzer
# Copyright (C) 2019-2026 Colin B. Macdonald
# Copyright (C) 2021 Forest Kobayashi
# Copyright (C) 2026 Deep Shah
# Copyright (C) 2026 Aidan Murphy

"""Tools for working with TeX."""

import logging
import os
import subprocess
import tempfile
from importlib import resources
from pathlib import Path
from textwrap import dedent
from typing import IO

import plom.textools

log = logging.getLogger(__name__)


def _run_tex(
    cmd: list[str], *, cwd: str, env: dict[str, str], timeout: float
) -> tuple[int | None, str]:
    """Run a TeX tool, killing it on timeout.

    Returns:
        ``(returncode, output)`` where ``returncode`` is None if the
        process was killed after exceeding ``timeout``; ``output`` is
        the combined stdout/stderr decoded as text.
    """
    try:
        p = subprocess.run(
            cmd,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            text=True,
            errors="replace",
        )
    except subprocess.TimeoutExpired as exc:
        out = exc.output or b""
        if isinstance(out, bytes):
            out = out.decode(errors="replace")
        return None, out
    return p.returncode, p.stdout


def texFragmentToPNG(
    fragment: str, *, dpi: int = 225, timeout: float = 30.0
) -> tuple[bool, bytes | str]:
    """Process a fragment of latex and produce a png image.

    Args:
        fragment: a string of text to be rendered with LaTeX.

    Keyword Args:
        dpi: controls the resolution of the image by setting
            the dots-per-inch.  Defaults: 225.
        timeout: seconds to allow each subprocess before it is killed.
            Defaults: 30.

    Returns:
        tuple: `(True, imgdata)` or `(False, error_msg)` where `imgdata`
        is the raw contents of a PNG file, and `error_msg` is
        (currently) a string, but this could change in the future.

    Raises:
        Not expected to raise any exceptions.
    """
    head = dedent(r"""
        \documentclass[12pt]{article}
        \usepackage[letterpaper, textwidth=5in]{geometry}
        \usepackage{amsmath, amsfonts}
        \usepackage{xcolor}
        \usepackage[active]{preview}
        \begin{document}
        \begin{preview}
        \color{red}
        %
        """).lstrip()

    foot = dedent(r"""
        %
        \end{preview}
        \end{document}
        """).lstrip()

    tex = head + fragment + "\n" + foot

    # make a temp dir to build latex in
    with tempfile.TemporaryDirectory() as tmpdir:
        with open(Path(tmpdir) / "frag.tex", "w") as fh:
            fh.write(tex)

        # Deliberately minimal env: don't hand PLOM_SECRET_KEY, DB
        # passwords, etc. to TeX.  openin_any=p stops absolute reads.
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": tmpdir,
            "TMPDIR": tmpdir,
            "TEXMFOUTPUT": tmpdir,
            "openin_any": "p",
            "openout_any": "p",
        }

        # we do 4 passes with plain latex
        # do not use latexmk - spawns child processes and user submitted
        # code could be dangerous.
        for i in [1, 2, 3, 4]:
            returncode, output = _run_tex(
                [
                    # don't call latexmk - spawns child+grandchild processes
                    "latex",
                    "-interaction=nonstopmode",
                    "-no-shell-escape",
                    "-output-format=dvi",
                    "frag.tex",
                ],
                cwd=tmpdir,
                env=env,
                timeout=timeout,
            )
            if returncode != 0:
                log.warning(
                    "latexmk failed (rc=%s) on fragment:\n%s\n%s",
                    returncode,
                    tex,
                    output,
                )
                if returncode is None:
                    return (False, "LaTeX compilation timed out")
                return (False, "LaTeX compilation failed")

        returncode, output = _run_tex(
            [
                "dvipng",
                "--width",
                "--picky",
                "-q",
                "--nogs",
                "--norawps",
                "-D",
                str(dpi),
                "-bg",
                "Transparent",
                "frag.dvi",
                "-o",
                "frag.png",
            ],
            cwd=tmpdir,
            env=env,
            timeout=timeout,
        )
        if returncode != 0:
            log.warning("dvipng failed (rc=%s):\n%s", returncode, output)
            return (False, "LaTeX image conversion failed")

        with open(Path(tmpdir) / "frag.png", "rb") as f:
            return (True, f.read())


def buildLaTeX(src: str, out: IO[bytes]) -> tuple[int, str]:
    """Compile a string presentation of a latex file, with the idbox template available.

    Args:
        src: a string of LaTeX code to compile.
        out: a file-like object for writing binary data (such as the result of
            ``open("foo.pdf", "wb") as f:``.  The PDF data will be written into
            this.

    Returns:
        Tuple containing an integer exit value from the subprocess call
        (zero good, non-zero bad), and a string of the combined stdout/stderr
        from the subprocess call.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        with open(Path(tmpdir) / "idBox4.pdf", "wb") as fh:
            fh.write((resources.files(plom.textools) / "idBox4.pdf").read_bytes())
        with open(Path(tmpdir) / "stuff.tex", "w") as fh:
            fh.write(src)

        latexIt = subprocess.run(
            [
                "latexmk",
                "-pdf",
                "-interaction=nonstopmode",
                "-no-shell-escape",
                "stuff.tex",
            ],
            cwd=tmpdir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )

        if latexIt.returncode == 0:
            out.write((Path(tmpdir) / "stuff.pdf").read_bytes())

    return latexIt.returncode, latexIt.stdout.decode()
