# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Aidan Murphy

r"""Examples of TeX fragments that Plom will and won't render.

The fragment renderer (``texFragmentToPNG``) wraps the submitted string in a
fixed preamble. These tests codify the practical boundary. Each successful render is a
multi-pass TeX run, so the parametrized suites are relatively slow.
"""

import pytest

from plom.textools import texFragmentToPNG as processFragment

# Fragments that should compile and produce a PNG.
RENDERS = [
    # --- math delimiters ---
    r"\(x^2+1\)",
    r"$x^2+1$",
    r"\[x^2+1\]",
    r"$$x^2+1$$",
    # --- fractions and roots ---
    r"$\frac{1}{2}$",
    r"$\dfrac{1}{2}$",
    r"$\tfrac{1}{2}$",
    r"$\cfrac{1}{1+\frac{1}{x}}$",
    r"$\sqrt{2}$",
    r"$\sqrt[3]{x}$",
    r"$\frac{\frac{\frac{\frac{1}{2}}{3}}{4}}{5}$",
    # --- big operators and functions ---
    r"$\sum_{i=1}^{n} i$",
    r"$\prod_{i=1}^n i$",
    r"$\int_0^1 x\,dx$",
    r"$\oint_C f$",
    r"$\iint_D f$",
    r"$\iiint_V f$",
    r"$\lim_{x\to 0}\frac{\sin x}{x}$",
    r"$\sin x+\cos x+\tan x$",
    r"$\log x+\ln x+\exp x$",
    r"$\max(x,y)\min(x,y)\sup S\inf S$",
    r"$\det A+\gcd(a,b)$",
    r"$\operatorname{lcm}(a,b)$",
    r"$a \bmod b$",
    r"$a \pmod{n}$",
    r"$a \mod n$",
    r"$\int\limits_0^1$",
    r"$\sum\nolimits_{i}$",
    # --- math fonts ---
    r"$\mathbb{RQZN}$",
    r"$\mathfrak{g}$",
    r"$\mathcal{L}$",
    r"$\mathbf{v}$",
    r"$\mathsf{A}$",
    r"$\mathtt{x}$",
    r"$\mathrm{d}x$",
    r"$\bf x$",
    # --- layout in math ---
    r"$\binom{n}{k}$",
    r"$\boxed{x^2}$",
    r"$\overset{a}{=}$",
    r"$\underset{a}{=}$",
    r"$\stackrel{a}{=}$",
    r"$\substack{\sum_{\substack{i=1\\j=2}} x}$",
    r"$\overbrace{a+b}^{n}$",
    r"$\underbrace{a+b}_{n}$",
    r"$\displaystyle \frac{1}{2}$",
    r"$\textstyle\sum_i$",
    r"$\scriptstyle x$",
    r"$\mathchoice{a}{b}{c}{d}$",
    r"$\genfrac{}{}{0pt}{}{a}{b}$",
    r"$\sum\limits_{i=1}^n$",
    r"$\left(\frac{1}{2}\right)$",
    r"$\left\{ x \middle| x>0 \right\}$",
    r"$\big( \Big( \bigg( \Bigg($",
    r"$\langle x \rangle$",
    r"$\lfloor x \rfloor \lceil y \rceil$",
    r"$\phantom{x}y$",
    r"$\smash{x}y$",
    r"$\overline{AB}$",
    r"$\underline{x}$",
    r"$\hat{x}\bar{x}\vec{x}\dot{x}\ddot{x}\tilde{x}\widehat{xy}$",
    r"$\overrightarrow{AB}$",
    r"$\overleftarrow{AB}$",
    r"$\widetilde{abc}$",
    r"$f'(x) f''(x)$",
    r"$f\colon A\to B$",
    r"$\{x \mid x>0\}$",
    r"$|x| \Vert x \Vert$",
    r"$90^\circ$",
    r"$x \text{ and } y$",
    r"$\frac{\text{a}}{\text{b}}$",
    r"$\begin{cases} 1 & x>0\\ 0 & x\le 0\end{cases}$",
    r"$\begin{cases} x & a\\ y & b\end{cases}$",
    # --- greek ---
    r"$\alpha\beta\gamma\delta\epsilon\zeta\eta\theta\lambda\mu\pi\sigma\phi\omega$",
    r"$\Gamma\Delta\Theta\Lambda\Xi\Pi\Sigma\Phi\Psi\Omega$",
    # --- miscellaneous symbols (base + amsmath + amsfonts) ---
    r"$\hbar \ell \wp \Re \Im \aleph$",
    r"$\partial f$",
    r"$\nabla f$",
    r"$\infty$",
    r"$\ldots \cdots \vdots \ddots$",
    r"$a\dotsc b$",
    r"$a\dotsb b$",
    r"$1,2,\dots,n$",
    r"$\to \rightarrow \Rightarrow \leftrightarrow \mapsto \uparrow \downarrow$",
    r"$a\Longleftrightarrow b$",
    r"$a\hookrightarrow b$",
    r"$a\rightleftharpoons b$",
    r"$\implies$",
    r"$\iff$",
    r"$\le \ge \ne \approx \sim \simeq \cong \propto \equiv$",
    r"$a\asymp b$",
    r"$a\prec b$",
    r"$a\ll b$",
    r"$a\gg b$",
    r"$a\perp b$",
    r"$a\parallel b$",
    r"$\in \notin \ni \subset \subseteq \supset \cup \cap \setminus \emptyset$",
    r"$a\sqsubseteq b$",
    r"$\forall \exists \neg \land \lor$",
    r"$\pm \mp \times \div \cdot \ast \star \oplus \otimes \odot$",
    r"$\triangle \angle ABC \Box \diamond \checkmark$",
    r"$\dag \ddag$",
    r"$\S \P \copyright \pounds$",
    # --- environments ---
    r"\begin{align} a&=b\\ c&=d \end{align}",
    r"\begin{align*} a&=b \end{align*}",
    r"\begin{gather} a=b\\ c=d \end{gather}",
    r"\begin{equation} a=b \end{equation}",
    r"\begin{multline} a+b\\ c+d \end{multline}",  # codespell:ignore
    r"\begin{displaymath} x \end{displaymath}",
    r"\begin{equation}\begin{split} a&=b\\&=c\end{split}\end{equation}",
    r"$\begin{aligned} a&=b\\c&=d\end{aligned}$",
    r"$\begin{gathered} a\\b\end{gathered}$",
    r"$\begin{alignedat}{2} a&=b & c&=d\end{alignedat}$",
    r"\begin{eqnarray} a&=&b \end{eqnarray}",
    r"$\begin{matrix} a&b\\c&d\end{matrix}$",
    r"$\begin{pmatrix} a&b\\c&d\end{pmatrix}$",
    r"$\begin{bmatrix} a&b\\c&d\end{bmatrix}$",
    r"$\begin{vmatrix} a&b\\c&d\end{vmatrix}$",
    r"$\begin{Vmatrix} a&b\\c&d\end{Vmatrix}$",
    r"$\begin{smallmatrix} a&b\\c&d\end{smallmatrix}$",
    r"$\begin{array}{cc} a&b\\c&d\end{array}$",
    r"$\sum_{\begin{subarray}{l}i\\j\end{subarray}}$",
    r"\begin{equation}\label{eq1}x=1\end{equation}see \ref{eq1}",
    r"\begin{equation}x\tag{1}\end{equation}",
    r"\begin{align}a&=b\notag\end{align}",
    r"\begin{align}a&=b\intertext{so}c&=d\end{align}",
    r"\begin{enumerate}\item a\end{enumerate}",
    r"\begin{itemize}\item a\end{itemize}",
    r"\begin{tabular}{cc}a&b\\c&d\end{tabular}",
    r"\begin{minipage}{3cm} x \end{minipage}",
    r"\begin{quote} quoted \end{quote}",
    r"\begin{center} centered \end{center}",
    r"\begin{verbatim}code\end{verbatim}",
    r"\begin{thebibliography}{9}\bibitem{a} x\end{thebibliography}",
    r"\newtheorem{thm}{T}\begin{thm} hi \end{thm}",
    r"\section{Title}",
    # --- colour ---
    r"\textcolor{blue}{hello}",
    r"\textcolor[RGB]{255,0,0}{x}",
    r"\textcolor[HTML]{FF0000}{x}",
    r"\color{green}hello",
    r"\colorbox{yellow}{hi}",
    r"\fcolorbox{red}{yellow}{hi}",
    r"\definecolor{mycol}{RGB}{10,20,30}\textcolor{mycol}{x}",
    r"\definecolor{orange}{rgb}{1,0.5,0}",
    # --- text mode ---
    r"\textbf{bold} \textit{ital} \emph{emph} \underline{under}",
    r"{\bf bold} {\it ital}",
    r"\Huge big \tiny small",
    r"\LaTeX\ and \TeX",
    r"\TeX{}",
    r"\LaTeXe",
    r"line one\\line two",
    r"line one\newline line two",
    r"a~b",
    r"a\quad b\qquad c\,d\;e\!f\:g",
    r"a\hspace{2cm}b",
    r"a\vspace{1cm}b",
    r"\rule{1cm}{1pt}",
    r"\parbox{3cm}{some text}",
    r"\mbox{hi}",
    r"\mbox{$x$}",
    r"\raisebox{2pt}{hi}",
    r"\fbox{hi}",
    r"a\hfill b",
    r"a\dotfill b",
    r"a\hrulefill b",
    r"a\smallskip b",
    r"a\bigskip b",
    r"a\medskip b",
    r"\hrule",
    r"a\vfill b",
    r"a\clearpage b",
    r"a\newpage b",
    r"\pagestyle{empty}",
    r"\today",
    r"\thepage",
    r"\numberline{3}",
    r"\romannumeral3",
    r"\tableofcontents",
    r"text\footnote{note}",
    r"\label{x}hi",
    r"\ref{nowhere}",
    r"\pageref{x}",
    r"\cite{key}",
    r"\verb|a_b|",
    r"\renewcommand{\arraystretch}{2}",
    r"\newtheorem{thm2}{Theorem}",
    # --- escapes, accents, specials ---
    r"100\% \$5 \& \# \_ \{x\}",
    r"Tom \& Jerry",
    r"snake\_case",
    r"50\%",
    r"\$5",
    r"set \{1,2\}",
    r"\~{n}",
    r"\c{c}",
    r"\'{e}",
    r"\"{o}",
    r"``hi''",
    r"it's",
    r"< >",
    r"|",
    r"hello % this is a comment",
    r"% just a comment",
    r"\slash",
    r"\textbackslash",
    r"a\ldots b",
    r"{{{{}}}}",
    "{" * 50 + "x" + "}" * 50,
    # --- plain text / empty ---
    r"Hello world",
    "Hello\nworld",
    r"",
    r"   ",
    "\n",
    # --- misc control sequences that resolve in the body ---
    r"\ensuremath{x^2}",
    r"\[ \text{some text here} \]",
    r"\[ x = \text{ if } y \]",
]

# A small, fragile subset of Unicode that happens to work via the OT1 font
# encoding.  This is environment/font dependent; keep it separate.
RENDERS_UNICODE = [
    "3 × 4",
    "½",
    "→",
    "“hello”",
    "a – b",
    "a — b",
    "45°",
    "…",
    "a\u00a0b",
]

# Fragments that should NOT render: either TeX errors, or they are blocked
# by the security settings.  All should return ``(False, <str>)``.
FAILS = [
    # --- \usepackage / \documentclass are not allowed in the body ---
    r"\usepackage{amsmath}$x$",
    r"\usepackage{amssymb}$\mathbb{R}$",
    r"\usepackage{cancel}$\cancel{x}$",
    r"\usepackage{mathtools}$\coloneqq$",
    r"\usepackage{tikz}",
    r"\usepackage{pgfplots}",
    r"\usepackage{hyperref}\url{http://x.com}",
    r"\usepackage{siunitx}\SI{3}{m}",
    r"\usepackage{mhchem}\ce{H2O}",
    r"\usepackage{graphicx}\includegraphics{idBox4}",
    r"\usepackage{pstricks}\psline(0,0)(1,1)",
    r"\usepackage{enumitem}\begin{enumerate}[label=(\alph*)]\item a\end{enumerate}",
    r"\usepackage{array}",
    r"\usepackage{booktabs}",
    r"\usepackage{multicol}",
    r"\usepackage[T1]{fontenc}é",
    r"\usepackage[utf8]{inputenc}é",
    r"\usepackage{geometry}",
    r"\usepackage[active]{preview}",
    r"\usepackage{xcolor}",
    # --- symbols from packages that are not loaded ---
    r"$\cancel{x}$",
    r"$\varnothing$",
    r"$\nexists$",
    r"$\therefore$",
    r"$\because$",
    r"$a\nmid b$",
    r"$A\nsubseteq B$",
    r"$a\leqslant b$",
    r"$a\nleq b$",
    r"$\blacksquare$",
    r"$a\nRightarrow b$",
    r"$a\twoheadrightarrow b$",
    r"$\coloneqq$",
    r"\begin{dcases} x&a\\y&b\end{dcases}",
    r"\begin{proof} obvious \end{proof}",
    r"\begin{figure} x \end{figure}",
    r"\rotatebox{90}{hi}",
    r"\lstinline|a|",
    r"\begin{lstlisting}code\end{lstlisting}",
    r"\url{http://example.com}",
    r"\href{javascript:alert(1)}{x}",
    # --- environment breakouts are not allowed ---
    r"\end{document}",
    r"\end{preview}",
    r"\begin{document}",
    r"\begin{preview}",
    r"\endinput",
    # --- file access is blocked / missing ---
    r"\input{/etc/passwd}",
    r"\include{/etc/passwd}",
    r"\input{nothere}",
    r"\input{frag}",
    # --- unescaped text specials / lone delimiters ---
    r"Tom & Jerry",
    r"snake_case",
    r"#1",
    r"&",
    r"$",
    r"#",
    r"_",
    r"^",
    # --- commands not defined in the body ---
    r"\roman{3}",
    r"\arabic{3}",
    r"\alph{3}",
    r"\Roman{3}",
    r"\value{page}",
    r"\fnsymbol{1}",
    r"\number",
    r"\BibTeX",
    r"\euro",
    r"\maketitle",
    r"\undefinedcmd",
    r"\saidTheCat",
    # --- syntax errors ---
    r"$x^{2$",
    r"$x+1",
    "a\x00b",
    # --- non-Latin-1 unicode ---
    "α + β",
    "π",
    "x ≤ y",
    "∞",
    "√2",
    "e\u0301",
    "😀",
    "你好",
    "مرحبا",
]


@pytest.mark.parametrize("frag", RENDERS)
def test_renders(frag: str) -> None:
    ok, val = processFragment(frag)
    assert ok, f"expected to render: {frag!r}"
    assert isinstance(val, bytes)


@pytest.mark.parametrize("frag", RENDERS_UNICODE)
def test_renders_unicode(frag: str) -> None:
    ok, val = processFragment(frag)
    assert ok, f"expected to render: {frag!r}"
    assert isinstance(val, bytes)


@pytest.mark.parametrize("frag", FAILS)
def test_fails(frag: str) -> None:
    ok, val = processFragment(frag)
    assert not ok, f"expected NOT to render: {frag!r}"
    assert isinstance(val, str)


def test_empty_renders() -> None:
    ok, val = processFragment("")
    assert ok
    assert isinstance(val, bytes)


def test_timeout() -> None:
    ok, val = processFragment(r"\loop\iftrue\repeat", timeout=1.0)
    assert not ok
    assert val == "LaTeX compilation timed out"


def test_write18_no_side_effect(tmp_path) -> None:
    r"""Shell escape must not create a file, even though the fragment compiles."""
    canary = tmp_path / "pwned"
    ok, val = processFragment(rf"\write18{{touch {canary}}}")
    assert ok
    assert isinstance(val, bytes)
    assert not canary.exists()


def test_absolute_read_blocked(tmp_path) -> None:
    canary = tmp_path / "canary.tex"
    canary.write_text("you get so dizzy even walking in a straight line")
    ok, val = processFragment(rf"\input{{{canary.with_suffix('')}}}")
    assert not ok
    assert isinstance(val, str)
    assert "dizzy even walking" not in val
