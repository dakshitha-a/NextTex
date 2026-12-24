"""The figure helper every agent-drawn script imports, run for real.

Q-005: it had no test at all, and it loaded its style sheet at import time,
so a writer who renamed or deleted `scripts/plotstyle.mplstyle`, which is
handed to them as theirs, broke every figure script with a traceback that
did not say why. Q-044: a script with a plain `savefig('figures/x.pdf')`
failed on a project with no `figures/` yet.
"""

import ast
import asyncio
import importlib.util
import itertools
import math
from pathlib import Path

import pytest

from nexttex import plots

needs_matplotlib = pytest.mark.skipif(
    importlib.util.find_spec("matplotlib") is None, reason="matplotlib is needed",
)

DRAW = (
    "import figure\n"
    "fig, ax = figure.figure()\n"
    "ax.plot([0, 1], [0, 1])\n"
    "print('Saved', figure.save(fig, 'line'))\n"
)


def project(tmp_path: Path) -> Path:
    root = tmp_path / "paper"
    root.mkdir()
    plots.ensure_baseline(root)
    (root / "scripts" / "line.py").write_text(DRAW, encoding="utf-8")
    return root


def run(root: Path, tmp_path: Path, name: str = "line.py") -> dict:
    return asyncio.run(plots.run(root, tmp_path / "state", root / "scripts" / name))


@needs_matplotlib
def test_the_helper_draws_at_the_page_width_and_saves_a_pdf(tmp_path):
    root = project(tmp_path)
    result = run(root, tmp_path)
    assert result["ok"], result
    assert "Saved figures/line.pdf" in result["out"]
    assert (root / "figures" / "line.pdf").read_bytes().startswith(b"%PDF")


@needs_matplotlib
def test_a_missing_style_sheet_is_said_and_the_figure_is_still_drawn(tmp_path):
    root = project(tmp_path)
    (root / "scripts" / "plotstyle.mplstyle").unlink()
    result = run(root, tmp_path)
    assert result["ok"], result
    assert result["err"].splitlines()[0] == (
        "scripts/plotstyle.mplstyle is missing, so this figure uses matplotlib's own style."
    )
    assert (root / "figures" / "line.pdf").is_file()


def test_figures_is_there_before_a_script_runs(tmp_path):
    root = tmp_path / "paper"
    (root / "scripts").mkdir(parents=True)
    (root / "scripts" / "plain.py").write_text(
        "open('figures/square.pdf', 'w').write('not really a pdf')\n", encoding="utf-8",
    )
    result = run(root, tmp_path, "plain.py")
    assert result["ok"], result
    assert (root / "figures" / "square.pdf").is_file()


def draw(tmp_path: Path, body: str) -> tuple[Path, dict]:
    """Run a script that has already imported the helper."""
    root = project(tmp_path)
    (root / "scripts" / "case.py").write_text(
        "import figure\nfrom matplotlib import rcParams\n" + body, encoding="utf-8",
    )
    return root, run(root, tmp_path, "case.py")


@needs_matplotlib
def test_a_journal_sets_the_widths_it_prints_at(tmp_path):
    _, result = draw(tmp_path, (
        "for name, width in [('acs', 'column'), ('ACS', 'page'), ('rsc', 'column'),\n"
        "                    ('nature', 'page'), ('ieee', 'page'), ('acs', 2)]:\n"
        "    fig, ax = figure.figure(width, journal=name)\n"
        "    print(round(fig.get_size_inches()[0] * 25.4, 1))\n"
    ))
    assert result["ok"], result
    assert result["out"].split() == ["84.7", "177.8", "83.0", "183.0", "181.9", "50.8"]


@needs_matplotlib
@pytest.mark.parametrize("styled", [True, False])
def test_nature_holds_the_lettering_to_seven_points(tmp_path, styled):
    root = project(tmp_path)
    if not styled:
        (root / "scripts" / "plotstyle.mplstyle").unlink()
    (root / "scripts" / "case.py").write_text(
        "import figure\n"
        "fig, axes = figure.figure('page', journal='nature', ncols=2)\n"
        "axes[0].plot([0, 1], [0, 1], label='fit')\n"
        "axes[0].set_xlabel('time')\n"
        "shared = fig.supxlabel('shared'), fig.suptitle('title')\n"
        "legend = axes[0].legend()\n"
        "figure.panel_letters(axes)\n"
        "print(axes[0].xaxis.label.get_size(), legend.get_texts()[0].get_size(),\n"
        "      axes[0].get_xticklabels()[0].get_size(), axes[0].texts[0].get_size())\n"
        "print(axes[0].xaxis.label.get_family()[0], *[text.get_size() for text in shared])\n",
        encoding="utf-8",
    )
    result = run(root, tmp_path, "case.py")
    assert result["ok"], result
    # Nature's own numbers: 7 pt at most, and 8 pt bold for a panel's letter.
    assert [float(word) for word in result["out"].split()[:4]] == [7, 7, 7, 8]
    assert result["out"].split()[4:] == ["sans-serif", "7.0", "7.0"]


@needs_matplotlib
def test_the_figure_after_a_nature_one_has_its_own_lettering_back(tmp_path):
    _, result = draw(tmp_path, (
        "keys = [key for key in rcParams if 'size' in key or key.startswith(('font', 'math'))]\n"
        "before = {key: rcParams[key] for key in keys}\n"
        "figure.figure(journal='nature')\n"
        "figure.figure(journal='nature')\n"
        "print(rcParams['font.size'])\n"
        "figure.figure(journal='acs')\n"
        "print({key: rcParams[key] for key in keys} == before)\n"
        "figure.figure(journal='nature')\n"
        "rcParams['font.size'] = 6\n"
        "figure.figure()\n"
        "print(rcParams['font.size'], rcParams['axes.labelsize'])\n"
    ))
    assert result["ok"], result
    assert result["out"].split() == ["7.0", "True", "6.0", "10.0"]


@needs_matplotlib
@pytest.mark.parametrize("call, said", [
    ("figure.figure(journal='nope')", "no journal called 'nope' in figure.py. It has acs, aps"),
    ("figure.use_palette('nope')", "no palette called 'nope' in figure.py. It has ocean, okabe_ito"),
    ("figure.save(figure.figure()[0], 'x', formats=('pdf', 'bmp'))", "cannot be saved as 'bmp'"),
    ("figure.save(figure.figure()[0], 'x', formats=())", "nothing to save"),
    ("figure.panel_letters(figure.figure(ncols=3)[1], 'ab')", "3 panels and only 2 letters"),
])
def test_a_name_that_is_not_there_is_said(tmp_path, call, said):
    root, result = draw(tmp_path, call + "\n")
    assert not result["ok"]
    assert said in result["err"]
    assert list((root / "figures").iterdir()) == []


@needs_matplotlib
def test_one_drawing_is_saved_in_every_format_asked_for(tmp_path):
    root, result = draw(tmp_path, (
        "fig, ax = figure.figure('column', journal='ieee')\n"
        "ax.plot([0, 1], [0, 1])\n"
        "print(*figure.save(fig, 'decay.v2', formats=('pdf', 'PNG', '.svg', 'tiff'), dpi=100))\n"
        "print(figure.save(figure.figure()[0], 'one.pdf', formats='png', dpi=50))\n"
    ))
    assert result["ok"], result
    made = root / "figures"
    assert result["out"].splitlines() == [
        "figures/decay.v2.pdf figures/decay.v2.png figures/decay.v2.svg figures/decay.v2.tiff",
        "['figures/one.png']",
    ]
    assert (made / "decay.v2.pdf").read_bytes().startswith(b"%PDF")
    assert b"<svg" in (made / "decay.v2.svg").read_bytes()
    from PIL import Image

    for name in ("decay.v2.png", "decay.v2.tiff"):
        with Image.open(made / name) as image:
            assert image.size[0] == 350
            assert round(float(image.info["dpi"][0])) == 100


@needs_matplotlib
def test_a_name_with_an_ending_still_means_that_one_file(tmp_path):
    root, result = draw(tmp_path, (
        "for name in ('a.PNG', 'b.svg', 'c.v2', '../d'):\n"
        "    print(figure.save(figure.figure(width=1)[0], name))\n"
    ))
    assert result["ok"], result
    assert result["out"].split() == [
        "figures/a.PNG", "figures/b.svg", "figures/c.v2.pdf", "figures/d.pdf",
    ]
    assert len(list((root / "figures").iterdir())) == 4


@needs_matplotlib
def test_a_palette_is_what_the_next_figure_draws_with(tmp_path):
    _, result = draw(tmp_path, (
        "print(figure.PALETTES['okabe_ito'] == ['#' + c.lstrip('#') for c in\n"
        "      rcParams['axes.prop_cycle'].by_key()['color']])\n"
        "colours = figure.use_palette('vivid')\n"
        "fig, ax = figure.figure()\n"
        "print([ax.plot([0, 1])[0].get_color() for _ in colours] == colours)\n"
    ))
    assert result["ok"], result
    assert result["out"].split() == ["True", "True"]


@needs_matplotlib
def test_panels_are_lettered_along_each_row(tmp_path):
    _, result = draw(tmp_path, (
        "fig, axes = figure.figure(nrows=2, ncols=2)\n"
        "figure.panel_letters(axes)\n"
        "print(*[ax.texts[0].get_text() for row in axes for ax in row])\n"
        "print(axes[0][0].texts[0].get_fontweight())\n"
        "fig, ax = figure.figure()\n"
        "figure.panel_letters(ax, ['(a)'])\n"
        "print(ax.texts[0].get_text())\n"
    ))
    assert result["ok"], result
    assert result["out"].split() == ["a", "b", "c", "d", "bold", "(a)"]


def palettes() -> dict[str, list[str]]:
    """PALETTES as written, read without importing matplotlib."""
    source = Path(plots.__file__).with_name("figure_helper.py").read_text(encoding="utf-8")
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "PALETTES":
            return ast.literal_eval(node.value)
    raise AssertionError("figure_helper.py has no PALETTES")


#: How each common kind of colour blindness sees linear RGB, from Machado,
#: Oliveira and Fernandes (2009) at full severity.
SIGHT = {
    "full": ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
    "protanopia": (
        (0.152286, 1.052583, -0.204868), (0.114503, 0.786281, 0.099216),
        (-0.003882, -0.048116, 1.051998),
    ),
    "deuteranopia": (
        (0.367322, 0.860646, -0.227968), (0.280085, 0.672501, 0.047413),
        (-0.011820, 0.042940, 0.968881),
    ),
}


def times(matrix, vector):
    return [sum(a * b for a, b in zip(row, vector)) for row in matrix]


def linear(colour: str) -> list[float]:
    parts = [int(colour[at:at + 2], 16) / 255 for at in (1, 3, 5)]
    return [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]


def lab(rgb: list[float]) -> tuple[float, float, float]:
    xyz = times((
        (0.4124564, 0.3575761, 0.1804375), (0.2126729, 0.7151522, 0.0721750),
        (0.0193339, 0.1191920, 0.9503041),
    ), [min(1.0, max(0.0, c)) for c in rgb])
    x, y, z = (
        t ** (1 / 3) if t > 216 / 24389 else (24389 / 27 * t + 16) / 116
        for t in (xyz[0] / 0.95047, xyz[1], xyz[2] / 1.08883)
    )
    return 116 * y - 16, 500 * (x - y), 200 * (y - z)


@pytest.mark.parametrize("name", sorted(palettes()))
def test_a_palette_can_be_told_apart_by_a_colour_blind_reader(name):
    colours = palettes()[name]
    for sight, matrix in SIGHT.items():
        seen = {colour: lab(times(matrix, linear(colour))) for colour in colours}
        for one, other in itertools.combinations(colours, 2):
            assert math.dist(seen[one], seen[other]) >= 15, f"{one} and {other}, {sight}"
    # And every one of them shows on white paper.
    for colour in colours:
        luminance = sum(a * b for a, b in zip((0.2126, 0.7152, 0.0722), linear(colour)))
        assert 1.05 / (luminance + 0.05) >= 2, colour


def test_the_agents_are_told_every_journal_and_palette():
    """The tool's text lists them, since a project that has never plotted has
    no `figure.py` to read them from."""
    here = Path(plots.__file__).parent
    source = (here / "figure_helper.py").read_text(encoding="utf-8")
    tables = {
        node.targets[0].id: [key.value for key in node.value.keys]
        for node in ast.parse(source).body
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict)
        and getattr(node.targets[0], "id", "") in ("JOURNALS", "PALETTES")
    }
    claude = (here / "agent.py").read_text(encoding="utf-8")
    openai = (here / "openai_agent.py").read_text(encoding="utf-8")
    claude = claude[claude.index('"run_plot_script",'):][:3500]
    openai = openai[openai.index('"name": "run_plot_script",'):][:1500]
    for name in tables["JOURNALS"]:
        assert name in claude and name in openai, name
    for name in tables["PALETTES"]:
        assert name in claude, name
