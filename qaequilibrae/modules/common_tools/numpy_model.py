"""Qt table model for the values and zone IDs of a matrix core.

Adapted from David Douard's example:
https://www.mail-archive.com/pyqt@riverbankcomputing.com/msg17575.html
"""

import numpy as np
from qgis.PyQt import QtCore


class NumpyModel(QtCore.QAbstractTableModel):
    def __init__(self, values, zone_ids, separator, decimals, parent=None):
        super().__init__(parent)
        self._array = values
        grouping = "," if separator else ""
        self._headers = [format(zone, grouping) for zone in zone_ids]
        self._integer = np.issubdtype(values.dtype, np.integer)
        self._number_format = grouping + ("d" if self._integer else f".{decimals}f")

    def rowCount(self, parent=None):
        return self._array.shape[0]

    def columnCount(self, parent=None):
        return self._array.shape[1]

    def data(self, index, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if index.isValid() and role == QtCore.Qt.ItemDataRole.DisplayRole:
            value = self._array[index.row(), index.column()]
            if not self._integer and np.isnan(value):
                return ""
            return format(value, self._number_format)

    def headerData(self, section, orientation, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if role == QtCore.Qt.ItemDataRole.DisplayRole:
            return self._headers[section]
        return super().headerData(section, orientation, role)
