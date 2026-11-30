import numpy as np
from aequilibrae.matrix import from_dict
from aequilibrae.utils.interface.worker_thread import WorkerThread
from qgis.PyQt.QtCore import pyqtSignal


class MatrixReblocking(WorkerThread):
    signal = pyqtSignal(object)

    def __init__(self, parentThread, **kwargs):
        WorkerThread.__init__(self, parentThread)
        self.matrix = None
        self.matrices = kwargs["matrices"]
        self.file_name = kwargs.get("file_name")
        self.report = []

    def doWork(self):
        zone_columns = [matrix[field] for matrix in self.matrices.values() for field in ("from", "to")]
        indices = np.unique(np.concatenate(zone_columns))
        shape = (indices.size, indices.size)
        values = {}
        self.signal.emit(["start", len(self.matrices), self.tr("Reblocking matrices")])
        for step, (name, matrix) in enumerate(self.matrices.items(), start=1):
            rows = np.searchsorted(indices, matrix["from"])
            columns = np.searchsorted(indices, matrix["to"])
            core = np.zeros(shape, dtype=np.float64)
            np.add.at(core, (rows, columns), matrix["flow"])
            present = np.zeros(shape, dtype=bool)
            present[rows, columns] = True
            core[~present] = np.nan
            values[str(name)] = core
            self.signal.emit(["update", step, str(name)])

        self.matrix = from_dict(values, index=indices)
        if self.file_name:
            self.matrix.save_as_omx(self.file_name)
        self.signal.emit(["set_text", self.tr("Matrix reblocking complete")])
        self.signal.emit(["finished", "REBLOCKED MATRICES"])
