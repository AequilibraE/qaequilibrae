"""Open or reuse matrices for Processing algorithms."""

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


@contextmanager
def open_matrix(path: str, cores: str, matrix: Any | None = None) -> Iterator[Any]:
    """Reuse a matrix or load selected cores from a file."""
    from aequilibrae.matrix import MatrixStore, from_file

    selected = [core.strip() for core in cores.split(",") if core.strip()] if cores else None
    if matrix is None:
        matrix = from_file(Path(path), subset=selected)
    elif selected is not None or isinstance(matrix, MatrixStore):
        matrix = matrix.subset(selected if selected is not None else list(matrix))
    if not len(matrix):
        raise ValueError("The matrix contains no cores")
    yield matrix
