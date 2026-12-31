"""A biber stopped while it unpacked itself is mended, not dead for good.

biber is one packed file that unpacks into the temporary directory the first
time it runs. It writes `libcrypt.so.1` there in place, needs it to start,
and never looks at it again. A build is stopped whenever a newer one
replaces it, and one stopped inside that write left every later build on the
machine without a bibliography (issue 55, seen on GitHub on 24 and 31
December 2026).
"""

import asyncio
import os
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from nexttex import tools
from nexttex.compile import CompileScheduler, ProjectPaths
from nexttex.latexlog import parse

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the stand-in is a script")

NAME = "a3" * 20

#: Unpacks a library when it is not there, and needs it whole.
PACKED = f"""#!/bin/sh
echo run >> "$0.runs"
cache="$TMPDIR/par-72/cache-{NAME}"
mkdir -p "$cache"
[ -e "$cache/libcrypt.so.1" ] || printf whole > "$cache/libcrypt.so.1"
[ "$(cat "$cache/libcrypt.so.1")" = whole ] && [ ! -e "$0.dead" ] && exit 0
echo "$cache/biber: error while loading shared libraries: libcrypt.so.1: file too short" >&2
exit 127
"""


@pytest.fixture
def biber(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "UNPACK_WAIT", 0)
    folder = tmp_path / "bin"
    folder.mkdir()
    path = folder / "biber"
    path.write_bytes(PACKED.encode() + f"{NAME}\0CACHE\nPAR.pm\n".encode())
    path.chmod(0o755)
    return path


@pytest.fixture
def env(tmp_path):
    temporary = tmp_path / "tmp"
    temporary.mkdir()
    return {"PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin", "TMPDIR": str(temporary)}


def _cut_off(env) -> Path:
    library = Path(env["TMPDIR"], "par-72", f"cache-{NAME}", "libcrypt.so.1")
    library.parent.mkdir(parents=True)
    library.write_text("who")
    return library


def _runs(biber) -> int:
    return len(Path(f"{biber}.runs").read_text().splitlines())


def _scheduler(tmp_path):
    root = tmp_path / "project"
    (root / "build").mkdir(parents=True)
    (root / "main.tex").write_text("\\usepackage{biblatex}\n", encoding="utf-8")
    (root / "build" / "main.bcf").write_text("<bcf/>", encoding="utf-8")
    paths = ProjectPaths(root=root, main=root / "main.tex", build_dir=root / "build")
    log = parse("LaTeX Warning: Citation `a' on page 1 undefined on input line 9.\n",
                root, root / "main.tex")
    return CompileScheduler(paths), log


def test_a_cut_off_library_is_unpacked_again(biber, env):
    library = _cut_off(env)
    assert tools.start_biber(biber, env) == ("", True)
    assert library.read_text() == "whole"
    assert tools.start_biber(biber, env) == ("", False)


def test_only_its_own_copy_is_thrown_away(biber, env):
    _cut_off(env)
    other = Path(env["TMPDIR"], "par-72", "cache-" + "b4" * 20, "kept")
    other.parent.mkdir()
    other.write_text("")
    outside = Path(env["TMPDIR"], "elsewhere")
    outside.mkdir()
    (outside / "kept").write_text("")
    Path(env["TMPDIR"], "par-73").mkdir()
    Path(env["TMPDIR"], "par-73", f"cache-{NAME}").symlink_to(outside)
    assert tools.start_biber(biber, env) == ("", True)
    assert other.exists() and (outside / "kept").exists()


def test_a_biber_with_nothing_to_mend_is_reported_and_unpacked_once(biber, env):
    Path(f"{biber}.dead").write_text("")
    said, mended = tools.start_biber(biber, env)
    assert "file too short" in said and not mended
    before = _runs(biber)
    assert tools.start_biber(biber, env)[0] == said
    assert _runs(biber) == before + 1


def test_a_full_pass_finds_biber_ready(tmp_path, biber, env):
    library = _cut_off(env)
    build, _ = _scheduler(tmp_path)
    build._ready_biber(env)
    assert library.read_text() == "whole"
    assert build._rerun_pending  # latexmk will not run it again unasked


def test_a_document_without_biblatex_does_not_start_it(tmp_path, biber, env):
    build, _ = _scheduler(tmp_path)
    (build.paths.build_dir / "main.bcf").unlink()
    build.paths.main.write_text("\\documentclass{article}\n", encoding="utf-8")
    build._ready_biber(env)
    assert not Path(f"{biber}.runs").exists()


def test_biblatex_loaded_by_another_file_counts_on_the_first_build(tmp_path, biber, env):
    build, _ = _scheduler(tmp_path)
    (build.paths.build_dir / "main.bcf").unlink()
    build.paths.main.write_text("\\input{preamble}\n", encoding="utf-8")
    (build.paths.root / "preamble.tex").write_text("\\usepackage{biblatex}\n", encoding="utf-8")
    build._ready_biber(env)
    assert _runs(biber) == 1


def test_a_cleared_temporary_directory_means_it_is_unpacked_beforehand_again(tmp_path, biber, env):
    build, _ = _scheduler(tmp_path)
    build._ready_biber(env)
    build._ready_biber(env)
    assert _runs(biber) == 1
    shutil.rmtree(Path(env["TMPDIR"], "par-72"))
    build._ready_biber(env)
    assert _runs(biber) == 2


def test_two_builds_at_once_mend_it_once(biber, env):
    _cut_off(env)
    with ThreadPoolExecutor(4) as pool:
        said = list(pool.map(lambda _: tools.start_biber(biber, env), range(4)))
    assert sorted(said) == [("", False)] * 3 + [("", True)]


def test_one_that_could_not_be_mended_is_tried_again_later(biber, env, monkeypatch):
    dead = Path(f"{biber}.dead")
    dead.write_text("")
    assert tools.start_biber(biber, env)[0]
    dead.unlink()
    library = Path(env["TMPDIR"], "par-72", f"cache-{NAME}", "libcrypt.so.1")
    library.write_text("who")
    assert tools.start_biber(biber, env)[0]
    monkeypatch.setattr(tools, "TRY_AGAIN", 0)
    assert tools.start_biber(biber, env) == ("", True)


def test_a_slow_one_is_left_to_finish_and_not_called_mended(biber, env, monkeypatch):
    monkeypatch.setattr(tools, "START_TIMEOUT", 0.2)
    biber.write_bytes(biber.read_bytes().replace(b'mkdir -p "$cache"', b'sleep 1; mkdir -p "$cache"'))
    library = Path(env["TMPDIR"], "par-72", f"cache-{NAME}", "libcrypt.so.1")
    assert tools.start_biber(biber, env) == ("", False)
    assert not tools.biber_ready(biber, env)
    until = time.monotonic() + 20
    while not library.exists() and time.monotonic() < until:
        time.sleep(0.05)
    assert library.exists()


def test_a_copy_unpacked_past_a_missing_temporary_directory_is_found(tmp_path, biber, env, monkeypatch):
    library = _cut_off(env)
    monkeypatch.setattr(tools.tempfile, "gettempdir", lambda: env["TMPDIR"])
    folders = tools._unpacked(biber, {"TMPDIR": str(tmp_path / "gone")})
    assert folders == [library.parent]


@pytest.mark.asyncio
async def test_a_newer_build_does_not_wait_for_it(tmp_path):
    build, _ = _scheduler(tmp_path)
    slow = asyncio.sleep(30, "late")
    waiting = asyncio.create_task(build._while_wanted(slow, build._generation))
    await asyncio.sleep(0.05)
    build._generation += 1
    assert await asyncio.wait_for(waiting, 5) is None


def test_one_damaged_after_it_was_seen_to_start_is_mended_and_said(tmp_path, biber, env):
    build, log = _scheduler(tmp_path)
    assert tools.start_biber(biber, env) == ("", False)
    library = Path(env["TMPDIR"], "par-72", f"cache-{NAME}", "libcrypt.so.1")
    library.write_text("who")
    why = build._biber_missing(log, env)
    assert "repaired" in why and "press Rebuild" in why
    assert build._rerun_pending
    assert library.read_text() == "whole"


def test_a_biber_that_ran_in_this_pass_is_not_started_again(tmp_path, biber, env):
    build, log = _scheduler(tmp_path)
    tools.start_biber(biber, env)
    before = _runs(biber)
    blg = build.paths.build_dir / "main.blg"
    blg.write_text("", encoding="utf-8")
    assert "main.blg" in build._biber_missing(log, env, os.stat(blg).st_mtime - 1)
    assert _runs(biber) == before
