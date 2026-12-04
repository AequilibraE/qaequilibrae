import numpy as np
from aequilibrae.matrix import AequilibraeMatrix
from aequilibrae.utils.interface.worker_thread import WorkerThread
from qgis.PyQt.QtCore import pyqtSignal


class MatrixReblocking(WorkerThread):
    signal = pyqtSignal(object)

    def __init__(self, parentThread, **kwargs):
        super().__init__(parentThread)
        self.matrix = None
        self.matrices = kwargs["matrices"]
        self.sparse = kwargs.get("sparse", False)
        self.file_name = kwargs.get("file_name")
        self.report = []

    def doWork(self):
        self.signal.emit(["start", len(self.matrices), self.tr("Reblocking matrices")])
        if self.sparse:
            indices = np.unique(
                np.concatenate([rows[field] for rows in self.matrices.values() for field in ("from", "to")])
            )
        else:
            indices = np.arange(max(len(values) for values in self.matrices.values()))
        matrix = AequilibraeMatrix(index=indices)
        for i, (name, rows) in enumerate(self.matrices.items(), start=1):
            if self.sparse:
                origins = np.searchsorted(indices, rows["from"])
                destinations = np.searchsorted(indices, rows["to"])
                values = np.zeros(matrix.shape)
                present = np.zeros(matrix.shape, dtype=bool)
                np.add.at(values, (origins, destinations), rows["flow"])
                present[origins, destinations] = True
                values[~present] = np.nan
            else:
                values = np.full(matrix.shape, np.nan)
                values[: len(rows), : len(rows)] = rows
            matrix[str(name)] = values
            self.signal.emit(["update", i, str(name)])
        self.matrix = matrix
        if self.file_name:
            matrix.save_as_omx(self.file_name, mode="w")
        self.signal.emit(["finished", "REBLOCKED MATRICES"])
