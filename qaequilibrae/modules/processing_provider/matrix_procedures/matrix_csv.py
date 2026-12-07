"""Write named matrix cores as origin–destination records."""

import csv

import numpy as np
from scipy.sparse import issparse


def write_matrix_csv(matrix, path):
    names = list(matrix)
    cores = [matrix[name] for name in names]
    cores = [core.tocsr() if issparse(core) else core for core in cores]
    with open(path, "w", newline="", encoding="utf-8") as output:
        writer = csv.writer(output)
        writer.writerow(["row", "column", *names])
        for i, origin in enumerate(matrix.index):
            rows = [core[i : i + 1].toarray().ravel() if issparse(core) else core[i] for core in cores]
            for destination, values in zip(matrix.index, zip(*rows, strict=True), strict=True):
                writer.writerow([origin, destination, *("" if np.isnan(value) else value for value in values)])
