"""Display a single matrix core with its zone labels."""

import numpy as np
from qgis.PyQt import QtCore


class NumpyModel(QtCore.QAbstractTableModel):
    def __init__(self, values, zones, separator, decimals, parent=None):
        super().__init__(parent)
        self._array = np.asarray(values)
        self.headers = [f"{zone:,}" if separator else str(zone) for zone in zones]
        self.integer = np.issubdtype(self._array.dtype, np.integer)
        self.format_spec = ("," if separator else "") + ("d" if self.integer else f".{decimals}f")

    def rowCount(self, parent=None):
        return self._array.shape[0]

    def columnCount(self, parent=None):
        return self._array.shape[1]

    def data(self, index, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or role != QtCore.Qt.ItemDataRole.DisplayRole:
            return None
        value = self._array[index.row(), index.column()]
        if (self.integer and value == np.iinfo(self._array.dtype).min) or np.isnan(value):
            return ""
        return format(value, self.format_spec)

    def headerData(self, section, orientation, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if role == QtCore.Qt.ItemDataRole.DisplayRole and 0 <= section < len(self.headers):
            return self.headers[section]
        return super().headerData(section, orientation, role)
