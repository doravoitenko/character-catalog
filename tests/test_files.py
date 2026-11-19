import pytest
from unittest.mock import patch

from infra.files import write_atomic


def test_write_atomic_creates_file(tmp_path):
    file = tmp_path / "a.bin"

    write_atomic(file, b"data")

    assert file.read_bytes() == b"data"


def test_write_atomic_replaces_existing_file(tmp_path):
    file = tmp_path / "a.bin"
    file.write_bytes(b"old")

    write_atomic(file, b"new")

    assert file.read_bytes() == b"new"


def test_write_atomic_leaves_no_temporary_file(tmp_path):
    write_atomic(tmp_path / "a.bin", b"data")

    assert [p.name for p in tmp_path.iterdir()] == ["a.bin"]


def test_write_atomic_keeps_old_file_when_replace_fails(tmp_path):
    file = tmp_path / "a.bin"
    file.write_bytes(b"old")

    with patch("os.replace", side_effect=OSError):
        with pytest.raises(OSError):
            write_atomic(file, b"new")

    assert file.read_bytes() == b"old"
    assert [p.name for p in tmp_path.iterdir()] == ["a.bin"]  # тимчасовий файл прибрано


def test_write_atomic_to_missing_folder_raises_os_error(tmp_path):
    with pytest.raises(OSError):
        write_atomic(tmp_path / "немає_папки" / "a.bin", b"data")
