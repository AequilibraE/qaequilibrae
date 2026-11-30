"""Open or reuse dense matrices for Processing algorithms."""

from contextlib import contextmanager


@contextmanager
def open_matrix(path, cores, matrix=None):
    """Read named OMX cores without passing a file handle to the operation."""
    from aequilibrae.matrix import from_file

    selected = [core.strip() for core in cores.split(",") if core.strip()]
    if matrix is None:
        matrix = from_file(path, subset=selected or None, sparse=False)
    elif selected:
        matrix = matrix.subset(selected)
    if not matrix:
        raise ValueError("The matrix contains no cores")
    yield matrix
