import sys
from os.path import dirname, join

import qgis
from qgis.core import QgsMapLayerProxyModel

from qaequilibrae.modules.common_tools import BaseDialog
from qaequilibrae.modules.network.adds_connectors_procedure import AddsConnectorsProcedure

sys.modules["qgsmaplayercombobox"] = qgis.gui
sys.modules["qgsfieldcombobox"] = qgis.gui


class AddConnectorsDialog(BaseDialog):
    def __init__(self, qgis_project):
        super().__init__(ui_file=join(dirname(__file__), "forms/ui_add_connectors.ui"), qgis_project=qgis_project)

    def _base_ui_setup(self):
        self.NewLinks = False
        self.NewNodes = False

        modes = self.project.tables.modes.data
        link_types = self.project.tables.link_types.data
        self.modes = dict(zip(modes.mode_name, modes.mode_id))
        self.link_types = dict(zip(link_types.link_type, link_types.link_type_id))

        self.lst_modes.addItems(sorted(list(self.modes.keys())))
        self.lst_link_types.addItems(sorted(list(self.link_types.keys())))

        self.lst_modes.setSelectionMode(qgis.PyQt.QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.lst_link_types.setSelectionMode(qgis.PyQt.QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)

        self.rdo_network.toggled.connect(self.centroid_source)
        self.rdo_zone.toggled.connect(self.centroid_source)
        self.rdo_layer.toggled.connect(self.centroid_source)

        self.layer_box.layerChanged.connect(self.set_fields)
        self.layer_box.setFilters(QgsMapLayerProxyModel.Filter.PointLayer)

        self.chb_zone.setVisible(False)

        self.but_process.clicked.connect(self.run)

    def centroid_source(self):
        self.layer_box.setEnabled(self.rdo_layer.isChecked())
        self.field_box.setEnabled(self.rdo_layer.isChecked())
        self.field_box.setVisible(not self.rdo_zone.isChecked())
        self.lbl_radius.setVisible(not self.rdo_zone.isChecked())
        self.sb_radius.setVisible(not self.rdo_zone.isChecked())
        self.layer_box.setVisible(not self.rdo_zone.isChecked())
        self.chb_zone.setVisible(self.rdo_zone.isChecked())

    def set_fields(self):
        self.field_box.setLayer(self.layer_box.currentLayer())

    def run(self):
        source = "network" if self.rdo_network.isChecked() else "zone"
        source = "layer" if self.rdo_layer.isChecked() else source

        num_connectors = self.connectors.value()

        link_types = [item.text() for item in self.lst_link_types.selectedItems()]
        link_types = "".join([self.link_types[lt] for lt in link_types])

        modes = [item.text() for item in self.lst_modes.selectedItems()]
        modes = [self.modes[md] for md in modes]

        parameters = {
            "qgis_project": self.qgis_project,
            "link_types": link_types,
            "modes": modes,
            "num_connectors": num_connectors,
            "source": source,
        }

        if source == "zone":
            parameters["limit_to_zone"] = self.chb_zone.isChecked()
        else:
            parameters["radius"] = self.sb_radius.value()
        if source == "layer":
            parameters["layer"] = self.layer_box.currentLayer()
            parameters["field"] = self.field_box.currentField()

        self.worker_thread = AddsConnectorsProcedure(qgis.utils.iface.mainWindow(), **parameters)
        self.run_thread()

    def run_thread(self):
        self.worker_thread.signal.connect(self.signal_handler)
        self.worker_thread.start()
        self.exec()

    def signal_handler(self, val):
        if val[0] == "start":
            self.progress_label.setText(val[2])
            self.progressbar.setValue(0)
            self.progressbar.setMaximum(val[1])
        elif val[0] == "update":
            self.progressbar.setValue(val[1])
        elif val[0] == "finished":
            self.but_process.setEnabled(True)
            if self.worker_thread.error:
                self.qgis_project.iface_error_message(self.worker_thread.error)
            else:
                for name in ("links", "nodes"):
                    if name in self.qgis_project.layers:
                        layer = self.qgis_project.layers[name][0]
                        layer.reload()
                        layer.triggerRepaint()
            self.exit_procedure()

    def exit_procedure(self):
        self.close()
