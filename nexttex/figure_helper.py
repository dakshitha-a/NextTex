"""Copied into a project as scripts/figure.py the first time it plots.

`figure` and `save` are the two every script needs. `use_palette` and
`panel_letters` are for the figure that wants them. Everything a paper figure
needs decided is decided once here, so the script the agent writes is the
part worth having a model write: read the data, plot it, label the axes.

Edit this file. It is in your project, it is yours, and nothing overwrites
it after the first time. The two numbers most worth changing are at the top.
"""

import string
from pathlib import Path

import matplotlib

# Never a window. This runs in a subprocess with no display, and pyplot.show()
# would otherwise sit waiting for a GUI event loop that will never arrive.
matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402  (after the backend is set)

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
FIGURES = PROJECT / "figures"

# The width your document actually gives a figure, in inches.
#
# This is the number that matters, and the only one here that depends on
# your document rather than on good practice. The rule it exists to keep is
# simple and is what makes a figure look like it belongs: draw it at the
# width it will be printed at, include it at \linewidth with no scaling, and
# the 9 pt labels in plotstyle.mplstyle are 9 pt on the page, the same size
# as the caption under them.
#
# Both mistakes are easy and both look wrong in the same way. Drawing at
# matplotlib's default 6.4 inches and including it at 0.8\linewidth shrinks
# the labels to about 5 pt, which is why every default figure is unreadable.
# Drawing a 3.4 inch figure and including it at the full 6.5 inch text width
# of a one-column article magnifies them by nearly two, and the axis label
# ends up larger than the body text.
#
# So `\linewidth` decides which of these you want, and `\linewidth` means
# different things in different classes:
#
#   \documentclass{article}    one column, so \linewidth is the text
#                              width: use width="page", the default
#   \documentclass[twocolumn]  \linewidth is one column: use width="column"
#   a figure spanning both      figure* in a two-column class: width="page"
#
# 6.5 is a one-column article at the one inch margins NextTex's own template
# sets. 3.4 is roughly a column of a two-column journal page. To be exact
# rather than roughly right, put \showthe\textwidth in your preamble, build
# once, and read the value off the log: divide points by 72.27 for inches.
PAGE_INCHES = 6.5
COLUMN_INCHES = 3.4

#: The height as a fraction of the width, per width, because the right
#: proportion is not the same for both.
#:
#: 0.62 is the golden section and is right for a narrow column figure. A
#: figure at the full text width and that proportion is four inches tall,
#: which is a third of the page for one plot: wide figures want to be
#: proportionally shorter, and the data usually reads better for it.
#:
#: A panel of maps or a correlation matrix wants 1.0, and you pass that.
ASPECT = {"page": 0.45, "column": 0.62}
DEFAULT_ASPECT = 0.5

#: The column and the full width each publisher prints a figure at, in
#: inches, read from its own author guide in December 2026. A journal can
#: differ from its publisher and a guide can change, so check yours before
#: you submit, and add a line here for one that is not listed.
#:
#: `text` is the largest lettering the journal takes, in points, where its
#: guide sets a limit under this style sheet's 10. Nature's does, and asks
#: for a sans-serif face as well.
JOURNALS = {
    "acs": {"column": 240 / 72, "page": 504 / 72},
    "aps": {"column": 8.6 / 2.54, "page": 17.8 / 2.54},
    "elsevier": {"column": 9.0 / 2.54, "page": 19.0 / 2.54},
    "ieee": {"column": 3.5, "page": 7.16},
    "nature": {"column": 8.9 / 2.54, "page": 18.3 / 2.54, "text": 7},
    "rsc": {"column": 8.3 / 2.54, "page": 17.1 / 2.54},
}

#: Colours to draw with, in the order they are used. "okabe_ito" is the one
#: plotstyle.mplstyle already sets. In every one of them any two colours stay
#: apart for a reader with either common kind of colour blindness. They do
#: not all stay apart in greyscale, so give lines a marker or a dash as well
#: when a referee may print the page.
PALETTES = {
    "okabe_ito": [
        "#0072B2", "#D55E00", "#009E73", "#CC79A7", "#56B4E9", "#E69F00",
        "#000000",
    ],
    "vivid": [
        "#4F46E5", "#E8590C", "#0EA5A4", "#D6336C", "#2A2A5A", "#F0A000",
    ],
    "olive": [
        "#3D713B", "#BBAB07", "#920B00", "#5C5BC7", "#3A0D47", "#B3A156",
    ],
    "ocean": [
        "#03396C", "#009C9C", "#0077B6", "#5DB9DE", "#0B1B2B", "#86B04F",
    ],
    "sunset": [
        "#4A0D67", "#E64A19", "#C2185B", "#F2A71B", "#8E5BB5", "#1F0A2E",
    ],
}

STYLE = HERE / "plotstyle.mplstyle"

# The style sheet is yours to edit, rename or delete. Gone, every figure
# script that imports this file failed at import with a traceback that
# did not say why; now it says so on the run's first line and draws with
# matplotlib's own style.
try:
    plt.style.use(str(STYLE))
except OSError:
    import sys

    print(
        f"{STYLE.relative_to(PROJECT).as_posix()} is missing, so this figure "
        "uses matplotlib's own style.",
        file=sys.stderr,
    )


def _named(table, name, kind):
    """One entry of a table above, or an error that lists what there is."""
    try:
        return table[str(name).lower()]
    except KeyError:
        raise ValueError(
            f"There is no {kind} called {name!r} in {Path(__file__).name}. "
            f"It has {', '.join(sorted(table))}."
        ) from None


#: What `_limit_text` changed, as (before, after), so the next figure for
#: somewhere else gets the style sheet's lettering back.
_limited = {}


def _limit_text(points):
    """Hold the lettering to a journal's largest size, or with None let go.

    matplotlib reads a size when it makes the text, so this holds for what is
    written on the figure until the next one is made.
    """
    for key, (before, after) in _limited.items():
        # Unless the script has set it since, which is the script's to do.
        if plt.rcParams[key] == after:
            plt.rcParams[key] = before
    _limited.clear()
    if points is None:
        return
    wanted = {
        "font.family": ["sans-serif"],
        "font.sans-serif": ["Arial", "Helvetica", "Liberation Sans", "DejaVu Sans"],
        "mathtext.fontset": "stixsans",
    }
    for key in (
        "font.size", "axes.labelsize", "axes.titlesize", "xtick.labelsize",
        "ytick.labelsize", "legend.fontsize", "legend.title_fontsize",
        "figure.titlesize", "figure.labelsize",
    ):
        size = plt.rcParams[key]
        # A size can also be a word, "large", or None for the text around it.
        numeric = isinstance(size, (int, float))
        wanted[key] = min(size, points) if numeric else points
    for key, value in wanted.items():
        before = plt.rcParams[key]
        plt.rcParams[key] = value
        _limited[key] = (before, plt.rcParams[key])


def figure(width="page", aspect=None, journal=None, **kwargs):
    r"""A figure and its axes, at the width it will be printed at.

    `width` is "page", "column", or a number of inches. The default is the
    full text width, because that is what `\linewidth` gives in a
    one-column document and a one-column document is what
    `\documentclass{article}` and this app's own template produce. In a
    two-column class, pass width="column".

    `journal` is a name from JOURNALS, and "page" and "column" are then that
    journal's widths: `figure("column", journal="acs")`. Nature also limits
    how large lettering may be, so naming it sets smaller, sans-serif
    lettering until the next figure is made.

    `aspect` is the height as a fraction of the width, and it defaults to
    something sensible for the width you asked for. Pass 1.0 for a matrix or
    a panel of maps.

    Extra arguments go to `plt.subplots`, so `figure(ncols=2)` gives two
    panels side by side that still add up to one text width.
    """
    widths = {"column": COLUMN_INCHES, "page": PAGE_INCHES}
    if journal is not None:
        widths = _named(JOURNALS, journal, "journal")
    _limit_text(widths.get("text"))
    inches = float(widths[width] if width in ("column", "page") else width)
    if aspect is None:
        aspect = ASPECT.get(width, DEFAULT_ASPECT)
    rows = kwargs.get("nrows", 1)
    return plt.subplots(figsize=(inches, inches * float(aspect) * rows), **kwargs)


#: What a name may end in and be taken at its word. Any other gets .pdf.
FORMATS = ("pdf", "svg", "eps", "png", "jpg", "jpeg", "tif", "tiff")


def save(fig, name, formats=None, dpi=None):
    r"""Write the figure into the project's figures/ directory, as a PDF.

    A PDF because a figure in a paper is vector line work, and a PNG of it
    is resolution-locked the moment it is written: it will be the wrong size
    for the next journal that asks. Pass a name ending in .png for the cases
    where a raster is honestly right, a micrograph or a heatmap with a
    million cells.

    `formats` writes several files from the one drawing, the PDF for the
    paper and a TIFF for a journal's upload form or a PNG for a slide:
    `save(fig, "decay", formats=("pdf", "tiff"))`. `dpi` is for the pixels
    in them, and is the style sheet's 600 unless you say.

    Returns the path, project-relative, which is what \includegraphics
    wants, or a list of the paths when you pass `formats`.
    """
    name = Path(str(name)).name
    ending = Path(name).suffix.lower().lstrip(".")
    if formats is None:
        names = [name if ending in FORMATS else f"{name}.pdf"]
    else:
        if isinstance(formats, str):
            formats = (formats,)
        wanted = [str(each).lower().lstrip(".") for each in formats]
        # Before anything is drawn, so a misspelt one leaves nothing behind.
        for each in wanted:
            if each not in FORMATS:
                raise ValueError(
                    f"A figure cannot be saved as {each!r}. "
                    f"It can be {', '.join(FORMATS)}."
                )
        if not wanted:
            raise ValueError("formats is empty, so there is nothing to save.")
        stem = name[: -len(ending) - 1] if ending in FORMATS else name
        names = [f"{stem}.{each}" for each in wanted]
    FIGURES.mkdir(parents=True, exist_ok=True)
    written = []
    for each in names:
        out = FIGURES / each
        options = {} if dpi is None else {"dpi": dpi}
        if each.lower().endswith((".tif", ".tiff")):
            # Uncompressed, a full-width figure at 600 dpi is some 30 MB.
            options["pil_kwargs"] = {"compression": "tiff_lzw"}
        fig.savefig(out, **options)
        written.append(out.relative_to(PROJECT).as_posix())
    plt.close(fig)
    return written[0] if formats is None else written


def use_palette(name):
    """Draw with the colours of one of PALETTES from here on.

    Call it before `figure`, since axes take their colours when they are
    made. Returns the colours, for a script that wants to name one.
    """
    colours = list(_named(PALETTES, name, "palette"))
    plt.rcParams["axes.prop_cycle"] = plt.cycler(color=colours)
    return colours


def panel_letters(axes, letters=string.ascii_lowercase):
    """A bold a, b, c at the top left corner of each panel.

    `axes` is what `figure` returned: one, a row or a grid, lettered along
    each row in turn. Pass `letters` for another set, "ABC" or
    ["(a)", "(b)"].
    """
    panels = list(axes.flat) if hasattr(axes, "flat") else axes
    if not isinstance(panels, (list, tuple)):
        panels = [panels]
    if len(letters) < len(panels):
        raise ValueError(f"{len(panels)} panels and only {len(letters)} letters.")
    size = plt.rcParams["font.size"] + 1
    for panel, letter in zip(panels, letters):
        # Set off from the corner in points, so it sits the same distance
        # from the axes whatever the panel's width.
        panel.annotate(
            letter, xy=(0, 1), xycoords="axes fraction",
            xytext=(-6, 5), textcoords="offset points",
            fontsize=size, fontweight="bold", ha="right", va="bottom",
        )
