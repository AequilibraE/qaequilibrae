from pathlib import PurePosixPath, PureWindowsPath


def delete_matrix(project, filename: str) -> None:
    """Delete an OMX file from the active scenario's matrix folder."""
    if (
        not filename.endswith(".omx")
        or PurePosixPath(filename).name != filename
        or PureWindowsPath(filename).name != filename
    ):
        raise ValueError("Expected an OMX filename without a directory")
    (project.matrices.folder / filename).unlink(missing_ok=True)
