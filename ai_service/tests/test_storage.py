from pathlib import Path

import pytest

from ai_service.storage import StoragePathError, partial_path_for, resolve_storage_path


def test_resolve_storage_path_returns_a_path_inside_the_storage_root(tmp_path: Path) -> None:
    resolved = resolve_storage_path(str(tmp_path), "courses/CS-OS/lecture-001/audio.wav")

    assert resolved == tmp_path.resolve() / "courses/CS-OS/lecture-001/audio.wav"


@pytest.mark.parametrize(
    "relative_path", ["../secret.wav", "courses/../../secret.wav", "/etc/passwd", ""]
)
def test_resolve_storage_path_refuses_paths_that_leave_the_storage_root(
    tmp_path: Path, relative_path: str
) -> None:
    with pytest.raises(StoragePathError, match="points outside STORAGE_ROOT"):
        resolve_storage_path(str(tmp_path / "storage"), relative_path)


def test_partial_path_for_adds_a_partial_suffix_in_the_same_folder() -> None:
    assert partial_path_for(Path("/storage/audio.wav")) == Path("/storage/audio.wav.partial")
