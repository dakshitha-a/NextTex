"""Opening a project reads its records in one call, and its files in none.

Six passes over the manifest each asked for several fields of every record,
and each field was two or three calls across the FFI boundary into Rust; the
walk then read every text file whole to see that it was UTF-8. On a project
of 2,500 files that held the event loop for half a second at every open, and
on a mount that fetches over the network for as long as the files took.
"""

import json
import os
import sys

import pytest
from pycrdt import Array, Map

from nexttex import project as project_module
from nexttex.project import Project
from server.collab.store import CollabStore


def a_project(tmp_path, files: int = 30) -> Project:
    root = tmp_path / "paper"
    (root / "chapters").mkdir(parents=True)
    for n in range(files):
        (root / "chapters" / f"c{n}.tex").write_text(f"Chapter {n}, naïve.\n", encoding="utf-8")
    (root / "figure.png").write_bytes(b"\x89PNG\x00")
    return Project.open(root)


def reopened(project: Project) -> CollabStore:
    first = CollabStore(project)
    first.adopt()
    first.close()
    return CollabStore(project)


def test_a_second_open_reads_no_field_of_a_record_alone(tmp_path, monkeypatch):
    store = reopened(a_project(tmp_path))
    read = []
    real = Map.__getitem__
    monkeypatch.setattr(Map, "__getitem__", lambda self, key: read.append(key) or real(self, key))
    store.adopt()
    store.forget_machinery()
    store.expire_deleted(set())
    assert len(store.records()) == 31
    monkeypatch.undo()
    store.close()
    assert read == []


def test_a_second_open_reads_no_text_file(tmp_path, monkeypatch):
    project = a_project(tmp_path)
    store = reopened(project)
    from pathlib import Path

    read = []
    real = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda self: read.append(self.name) or real(self))
    store.adopt()
    assert [name for name in read if name.endswith(".tex")] == []
    store.close()


def test_a_file_that_stopped_being_utf8_is_still_noticed(tmp_path):
    project = a_project(tmp_path, files=2)
    first = CollabStore(project)
    first.adopt()
    was = first.file_id_for("chapters/c1.tex")
    first.close()

    (project.root / "chapters" / "c1.tex").write_bytes(b"caf\xe9, in Latin-1\n")
    store = CollabStore(project)
    store.adopt()
    assert store.files[was]["trashed"] is True
    now = store.file_id_for("chapters/c1.tex")
    assert now != was and store.files[now]["kind"] == "blob"
    store.close()


def test_a_file_that_cannot_be_read_is_asked_about_again(tmp_path):
    missing = tmp_path / "later.tex"
    assert project_module.not_utf8(missing, 5, 1.0) is False
    missing.write_bytes(b"\xe9\xe9\xe9\xe9\n")
    assert project_module.not_utf8(missing, 5, 1.0) is True


def test_new_files_reach_the_manifest_as_one_change(tmp_path):
    project = a_project(tmp_path)
    store = CollabStore(project)
    heard = []
    store.listeners.append(lambda name, update: heard.append(name))
    store.adopt()
    assert heard == ["manifest"]
    assert len(store.files) == 31
    store.close()

    again = CollabStore(project)
    assert len(again.files) == 31
    again.close()


def test_the_plain_records_are_the_records(tmp_path):
    """Whatever a name holds, and after every kind of change."""
    store = CollabStore(a_project(tmp_path, files=1))
    store.adopt()

    def agree():
        assert store._plain() == {
            file_id: record.to_py() for file_id, record in store.files.items()
        }

    agree()
    awkward = 'a "quoted" \\ back\u2028slash\tand 𝛼 é.tex'
    store.files["ab" * 8] = Map({
        "path": awkward, "kind": "text", "size": 3, "trashed": False,
    })
    agree()
    assert store.file_id_for(awkward) == "ab" * 8
    store.files["ab" * 8]["trashed"] = True
    agree()
    assert store.file_id_for(awkward) is None
    del store.files["ab" * 8]
    agree()
    assert json.dumps(store._plain())
    store.close()


def nested(depth: int):
    value: list = []
    for _ in range(depth):
        value = [value]
    return value


@pytest.mark.parametrize("record", [
    {"path": "b.tex", "kind": "text", "x": nested(2000)},
    {"path": Array(["b.tex"]), "kind": "text"},
    {"path": Map({"b": 1}), "kind": "text"},
    {"path": ["b.tex"], "kind": "text"},
    {"path": b"b.tex", "kind": "text"},
    {"path": 7, "kind": Array([1]), "trashed": Array([])},
    {"kind": "text"},
    "not a record",
], ids=["deep", "array", "map", "list", "bytes", "number", "none", "string"])
def test_a_record_that_is_not_one_costs_only_itself(tmp_path, record):
    """Other people write the manifest. One bad record in it must not stop
    the lookups, or the project opening again, since it is kept on disk."""
    project = a_project(tmp_path, files=2)
    store = CollabStore(project)
    store.adopt()
    held = store.file_id_for("chapters/c1.tex")
    store.files["cd" * 8] = Map(record) if isinstance(record, dict) else record
    assert store.file_id_for("chapters/c1.tex") == held
    assert store.file_id_for("") is None
    store._save_projected()
    store.close()

    again = CollabStore(project)
    again.adopt()
    again.forget_machinery()
    again.expire_deleted(set())
    assert again.file_id_for("chapters/c1.tex") == held
    again.close()


@pytest.mark.skipif(sys.platform != "linux", reason="other systems refuse the name")
def test_a_name_that_is_not_utf8_keeps_no_other_file_out(tmp_path, caplog):
    project = a_project(tmp_path, files=1)
    with open(os.fsencode(project.root) + b"/n\xff.tex", "wb") as handle:
        handle.write(b"x")
    store = CollabStore(project)
    store.adopt()
    store.adopt()
    assert store.file_id_for("chapters/c0.tex") and store.file_id_for("figure.png")
    assert len(store.files) == 2
    assert len([r for r in caplog.records if "not UTF-8" in r.message]) == 1
    store.close()
