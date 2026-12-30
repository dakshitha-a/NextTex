"""A typed save's version is written on a thread, and nobody can tell.

Each save was eight fsyncs on the event loop, four of them the history's.
Those four go to a thread now. What has to stay true is everything a reader
or another writer could notice: the order, the contents, and that whatever
asks after a save sees that save.
"""

import json
import threading
import time

import pytest

from nexttex import atomic
from nexttex import history as history_module
from nexttex.history import History, slug_for
from nexttex.project import Project
from server.session import ProjectSession


@pytest.fixture
def history(tmp_path):
    made = History(tmp_path / "history")
    yield made
    made.close()


@pytest.fixture
def gate(monkeypatch):
    """Holds every write the history makes until it is set."""
    go = threading.Event()
    real = history_module.write_atomically

    def held(*args, **kwargs):
        assert go.wait(10)
        return real(*args, **kwargs)

    monkeypatch.setattr(history_module, "write_atomically", held)
    yield go
    go.set()


def later(history, text, path="main.tex", **said):
    # The key as a bound store answers it, from the manifest: a history on
    # its own reads its map for it, and so waits like any other reader.
    history.record_later(slug_for(path), path, text, **said)


def test_handing_a_version_over_does_not_wait_for_the_disk(history, gate):
    later(history, "one")
    assert not list(history.log_dir.glob("*.jsonl"))
    gate.set()
    assert history.content("main.tex", history.versions("main.tex")[-1].sha) == "one"


def test_a_reader_waits_for_what_came_before_it(history, gate):
    later(history, "one", source="a")
    later(history, "two", source="b")
    seen = []
    reader = threading.Thread(target=lambda: seen.extend(history.versions("main.tex")))
    reader.start()
    reader.join(0.2)
    assert reader.is_alive() and not seen
    gate.set()
    reader.join(10)
    assert [version.bytes for version in seen] == [3, 3]


@pytest.mark.parametrize("ask, answer", [
    (lambda h: len(h.referenced()), 2),
    (lambda h: len(h.timeline()), 2),
    (lambda h: h.size() > 0, True),
    (lambda h: h.path_of(h.key_of("main.tex")), "main.tex"),
    (lambda h: len(h.have("main.tex")), 2),
    (lambda h: list(h.state_at(float("inf")).values()), [b"two"]),
    (lambda h: h.set_label("main.tex", h.versions("main.tex")[-1].sha, "kept"), True),
])
def test_every_question_counts_the_save_just_made(history, ask, answer):
    later(history, "one", source="a")
    later(history, "two", source="b")
    assert ask(history) == answer


def test_versions_keep_the_order_they_were_made_in(history):
    for n in range(20):
        if n % 3:
            later(history, f"text {n}", source=f"s{n}")
        else:
            history.record("main.tex", f"text {n}", source=f"s{n}")
    found = history.versions("main.tex")
    assert [version.source for version in found] == [f"s{n}" for n in range(20)]
    assert sorted(v.at for v in found) == [v.at for v in found]


def test_a_rename_and_a_purge_take_the_waiting_version_with_them(history):
    later(history, "one")
    history.note_move("main.tex", "paper.tex")
    assert len(history.versions("paper.tex")) == 1
    history.record_later(
        history.key_of("paper.tex"), "paper.tex", "two", source="b")
    history.forget("paper.tex")
    assert history.versions("paper.tex") == []


def test_a_thread_holding_the_lock_does_not_wait_for_the_writer(history):
    """The writer may be waiting for that very lock."""
    done = threading.Event()

    def work():
        with history._locked():
            later(history, "one")
            history.versions("main.tex")
            history.record("main.tex", "zero", source="z")
        done.set()

    threading.Thread(target=work, daemon=True).start()
    assert done.wait(10)
    assert len(history.versions("main.tex")) == 2


def test_closing_finishes_and_what_comes_after_is_written_at_once(history, gate):
    later(history, "one", source="a")
    closing = threading.Thread(target=history.close)
    closing.start()
    gate.set()
    closing.join(10)
    log = history.log_dir / f"{history.key_of('main.tex')}.jsonl"
    assert len(log.read_text().splitlines()) == 1
    later(history, "two", source="b")
    assert len(log.read_text().splitlines()) == 2


def test_every_caller_of_close_waits_for_the_writer(history, gate):
    """An update's restart can come while a session is already closing."""
    later(history, "one")
    closers = [threading.Thread(target=history.close) for _ in range(2)]
    for closer in closers:
        closer.start()
    closers[1].join(0.2)
    assert all(closer.is_alive() for closer in closers)
    gate.set()
    for closer in closers:
        closer.join(10)
    assert not any(closer.is_alive() for closer in closers)


def test_a_version_made_during_the_close_comes_after_the_waiting_ones(history, gate):
    later(history, "one", source="a")
    later(history, "two", source="b")
    closing = threading.Thread(target=history.close)
    closing.start()
    while not history._closed:
        pass
    during = threading.Thread(target=lambda: later(history, "three", source="c"))
    during.start()
    during.join(0.2)
    assert during.is_alive()
    gate.set()
    during.join(10)
    closing.join(10)
    assert not during.is_alive() and not closing.is_alive()
    assert [v.source for v in history.versions("main.tex")] == ["a", "b", "c"]


def test_two_threads_can_keep_the_same_contents(history, monkeypatch):
    """They shared one scratch file, and the slower found it gone."""
    real = atomic.os.replace
    monkeypatch.setattr(atomic.os, "replace", lambda a, b: (time.sleep(0.1), real(a, b))[1])
    history.keep_later(b"the merged text")
    time.sleep(0.03)
    sha = history.blobs.put(b"the merged text")
    history.settle()
    assert history.blobs.get(sha) == b"the merged text"
    assert [p.name for p in history.blobs.path_for(sha).parent.iterdir()] == [sha]


def test_a_version_that_cannot_be_written_stops_nothing(history, monkeypatch, caplog):
    monkeypatch.setattr(history.blobs, "put", lambda data: (_ for _ in ()).throw(OSError("full")))
    later(history, "one", source="a")
    history.settle()
    assert "could not record a version" in caplog.text
    monkeypatch.undo()
    later(history, "two", source="b")
    assert [v.source for v in history.versions("main.tex")] == ["b"]


@pytest.mark.asyncio
async def test_a_save_leaves_the_history_to_its_thread(tmp_path, monkeypatch):
    """Counted, so a write that comes back onto the loop is noticed."""
    root = tmp_path / "paper"
    root.mkdir()
    (root / "main.tex").write_text("As it was.\n")
    session = ProjectSession(Project.open(root), provider="none")
    try:
        text = session.collab.body(session.collab.file_id_for("main.tex"))
        text += "First.\n"
        session.collab.flush()
        # What the file said before NextTex is recorded within the save.
        log = next(session.history.log_dir.glob("*.jsonl"))
        assert json.loads(log.read_text().splitlines()[0])["why"] == History.FIRST_SEEN

        loop_thread = threading.get_ident()
        synced = []
        real = atomic.os.fsync
        monkeypatch.setattr(atomic.os, "fsync", lambda fd: (
            synced.append(threading.get_ident() == loop_thread), real(fd))[1])
        text += "Second.\n"
        session.collab.flush()
        assert (root / "main.tex").read_text() == "As it was.\nFirst.\nSecond.\n"
        newest = session.history.versions("main.tex")[-1]
        assert session.history.content("main.tex", newest.sha).endswith("Second.\n")
        # The file and the projection record, each with its folder; Windows
        # cannot flush a folder.
        folders = 2 if hasattr(atomic.os, "O_DIRECTORY") else 1
        assert synced.count(True) == 2 * folders
        assert synced.count(False) == 2 * folders
    finally:
        await session.close()
