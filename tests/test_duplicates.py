"""Tests of "Possible duplicates"."""
import os
import time

import pytest

from pcscopio import duplicates, texts
from tools.sample import duplicates as sample

MB = 2**20


@pytest.mark.parametrize("name, plain", [
    ("photo.jpg", "photo.jpg"), ("Photo (1).JPG", "photo.jpg"), ("photo(2).jpg", "photo.jpg"),
    ("photo - Copy.jpg", "photo.jpg"), ("foto - copia (2).jpg", "foto.jpg"), ("Copy of photo.jpg", "photo.jpg"),
    ("Copia de foto.jpg", "foto.jpg"), ("photo copy 2.jpg", "photo.jpg"), ("photo (another copy).jpg", "photo.jpg"),
    ("report (Alex's conflicted copy 2024-01-02).docx", "report.docx"), ("IMG_0001.JPG", "img_0001.jpg"),
    ("(1).pdf", "(1).pdf"), ("photo.png", "photo.png"),
])
def test_names_without_what_copying_adds(name, plain):
    assert duplicates.plain_name(name) == plain


def write(path, size, modified):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as file:
        file.truncate(size)  # empty space: the content is never compared anyway
    os.utime(path, (modified, modified))


def test_finds_possible_duplicates(tmp_path):
    then = time.time() - 86400 * 30
    write(tmp_path / "Pictures" / "beach.jpg", 3 * MB, then)
    write(tmp_path / "Pictures" / "beach (1).jpg", 3 * MB, then + 999)           # name
    write(tmp_path / "Desktop" / "IMG_2231.mov", 5 * MB, then)                    # date, another folder
    write(tmp_path / "Videos" / "Holidays.mov", 5 * MB, then)
    write(tmp_path / "Music" / "left.wav", 7 * MB, then)                          # same folder: made together
    write(tmp_path / "Music" / "right.wav", 7 * MB, then)
    write(tmp_path / "Pictures" / "small.jpg", 1000, then)                        # too small
    write(tmp_path / "Pictures" / "small (1).jpg", 1000, then)
    write(tmp_path / "Pictures" / "other.jpg", 3 * MB + 1, then)                  # another size
    write(tmp_path / "Code" / "app.dll", 2 * MB, then)                            # a program: left out
    write(tmp_path / "Code" / "data.bin", 9 * MB, then)
    write(tmp_path / "Code2" / "data.bin", 9 * MB, then)
    data = duplicates.look([str(tmp_path)])
    found = [sorted(f["name"] for f in g["files"]) for g in data["groups"]]
    assert found == [["Holidays.mov", "IMG_2231.mov"], ["beach (1).jpg", "beach.jpg"]]
    assert data["groups"][0]["why"] == ["date"] and data["groups"][1]["why"] == ["name"]
    assert data["free"] == 8 * MB and data["total"] == 2 and data["programs"] == 1 and not data["stopped"]


def test_never_follows_links(tmp_path):
    write(tmp_path / "a" / "film.mkv", 2 * MB, 1e9)
    try:
        os.symlink(tmp_path / "a", tmp_path / "b", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this system doesn't let us make links")
    assert duplicates.look([str(tmp_path)])["total"] == 0


def test_only_opens_folders_it_found(tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(duplicates.disk, "open_folder", lambda folder: opened.append(folder) or True)
    write(tmp_path / "x" / "song.mp3", 2 * MB, 1e9)
    write(tmp_path / "y" / "song.mp3", 2 * MB, 1e9)
    duplicates.look([str(tmp_path)])
    assert duplicates.open_folder(str(tmp_path / "x"))
    assert not duplicates.open_folder(str(tmp_path))
    assert opened == [str(tmp_path / "x")]


@pytest.mark.parametrize("lang", texts.LANGUAGES)
def test_tells_the_sample(lang):
    told = duplicates.tell(sample.look(), lang)
    assert told["found"] and len(told["groups"]) == 9 and told["pairs"]
    assert told["groups"][0]["name"] == "Wedding.mp4"
    for g in told["groups"]:
        assert g["why"] and g["free_text"] and all(f["modified_text"] for f in g["files"])


def test_says_when_nothing_was_found(tmp_path):
    told = duplicates.tell(duplicates.look([str(tmp_path)]), "en")
    assert not told["found"] and not told["groups"] and told["headline"]
