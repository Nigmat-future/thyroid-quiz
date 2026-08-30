from __future__ import annotations

from pathlib import Path

from scripts import restore_data


def test_restore_db_prefers_larger_misplaced_upload(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(restore_data, "DATA", tmp_path)

    target = tmp_path / "thyroid_quiz.db"
    target.write_bytes(b"x" * 69_632)

    misplaced = tmp_path / "misplaced" / "Git" / "Git" / "thyroid_quiz.db"
    misplaced.parent.mkdir(parents=True)
    misplaced.write_bytes(b"valid-db" * 800_000)

    assert restore_data.restore_db() is True
    assert target.read_bytes() == misplaced.read_bytes()


def test_merge_misplaced_images_into_storage_dir(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(restore_data, "DATA", tmp_path)

    misplaced = tmp_path / "misplaced" / "Git" / "Git" / "storage" / "images" / "ab"
    misplaced.mkdir(parents=True)
    (misplaced / "image.jpg").write_bytes(b"image-bytes")

    assert restore_data.merge_misplaced_images() == 1
    assert (tmp_path / "storage" / "images" / "ab" / "image.jpg").read_bytes() == b"image-bytes"


def test_bad_tar_does_not_block_misplaced_image_merge(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(restore_data, "DATA", tmp_path)

    bad_tar = tmp_path / "misplaced" / "Git" / "Git" / "images.tar.gz"
    bad_tar.parent.mkdir(parents=True)
    bad_tar.write_bytes(b"not-a-real-gzip" * 100_000)

    misplaced = tmp_path / "misplaced" / "Git" / "Git" / "storage" / "images" / "cd"
    misplaced.mkdir(parents=True)
    (misplaced / "image.jpg").write_bytes(b"image-bytes")

    assert restore_data.extract_images() == 0
    assert (tmp_path / "storage" / "images" / "cd" / "image.jpg").read_bytes() == b"image-bytes"


def _write_broken_tar(path: Path, filler: bytes = b"not-a-real-gzip") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(filler * 100_000)


def test_unreadable_tar_is_only_attempted_once(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(restore_data, "DATA", tmp_path)
    bad_tar = tmp_path / "railway-2000-data.tar.gz"
    _write_broken_tar(bad_tar)

    assert restore_data.extract_images() == 0
    first = capsys.readouterr().out
    assert "Extracting tar" in first
    assert "Skipping unreadable tar archive" in first

    # Second boot: the archive is untouched, so it must not be decompressed again.
    assert restore_data.extract_images() == 0
    second = capsys.readouterr().out
    assert "Extracting tar" not in second
    assert "Skipping unreadable tar archive" not in second

    # The broken archive itself is left alone -- this script never deletes payloads.
    assert bad_tar.exists()
    state = restore_data.load_state()
    assert str(bad_tar) in state["unreadable_archives"]


def test_replaced_archive_is_retried(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(restore_data, "DATA", tmp_path)
    bad_tar = tmp_path / "images.restore.tar.gz"
    _write_broken_tar(bad_tar)

    restore_data.extract_images()
    capsys.readouterr()

    # A re-upload changes the fingerprint, so the skip list must not mask it.
    _write_broken_tar(bad_tar, filler=b"different-length-payload")
    restore_data.extract_images()
    assert "Extracting tar" in capsys.readouterr().out


def test_state_forgets_archives_that_disappeared(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(restore_data, "DATA", tmp_path)
    bad_tar = tmp_path / "gone.tar.gz"
    _write_broken_tar(bad_tar)

    restore_data.extract_images()
    assert restore_data.load_state()["unreadable_archives"]

    bad_tar.unlink()
    restore_data.extract_images()
    assert restore_data.load_state()["unreadable_archives"] == {}
