from pathlib import Path


class StoragePathError(ValueError):
    pass


def resolve_storage_path(storage_root: str, relative_path: str) -> Path:
    root = Path(storage_root).resolve()
    absolute_path = (root / relative_path).resolve()
    if absolute_path == root or not absolute_path.is_relative_to(root):
        raise StoragePathError(f'Storage path "{relative_path}" points outside STORAGE_ROOT.')
    return absolute_path


def partial_path_for(final_path: Path) -> Path:
    return final_path.with_name(final_path.name + ".partial")
