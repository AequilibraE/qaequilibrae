import pandas as pd


def list_matrices(project) -> pd.DataFrame:
    return project.matrices.list().reset_index()
