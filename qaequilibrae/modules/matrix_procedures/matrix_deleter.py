def delete_matrix(project, file_name: str) -> None:
    """Remove an OMX file from the current scenario's matrix folder."""
    path = project.matrices.folder / file_name
    if path.parent != project.matrices.folder or path.suffix != ".omx":
        raise ValueError("Expected an OMX filename")
    path.unlink()
