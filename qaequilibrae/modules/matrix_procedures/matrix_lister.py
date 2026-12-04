import pandas as pd


def list_matrices(project) -> pd.DataFrame:
    """List the OMX files in the current scenario's matrix folder."""
    matrices = project.matrices.list().reset_index()
    return matrices.assign(name=matrices["file_name"].str.removesuffix(".omx"), WARNINGS="")
