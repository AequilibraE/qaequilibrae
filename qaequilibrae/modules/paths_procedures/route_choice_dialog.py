import sys
from os.path import dirname, join

import geopandas as gpd
import qgis
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QTableWidgetItem, QWidget, QHBoxLayout, QCheckBox, QShortcut
from qgis.core import QgsMapLayerProxyModel, QgsFeatureRequest
from qgis.PyQt.QtGui import QKeySequence

from qaequilibrae.modules.common_tools import BaseDialog
from qaequilibrae.modules.common_tools.processing_worker import ProcessingWorker
from qaequilibrae.modules.common_tools import geodataframe_from_layer, get_vector_layer_by_name, model_area_polygon
from qaequilibrae.modules.matrix_procedures import list_matrices
from qaequilibrae.modules.paths_procedures.execute_single_dialog import ExecuteSingleDialog
from qaequilibrae.modules.paths_procedures.plot_route_choice import plot_results
from qaequilibrae.modules.paths_procedures.route_choice_procedure import RouteChoiceProcedure
from qaequilibrae.modules.processing_provider.paths_procedures.route_choice import (
    RouteChoice as RouteChoiceAlgorithm,
    disutility_cutoff,
    run_route_choice,
)

sys.modules["qgsmaplayercombobox"] = qgis.gui


class RouteChoiceDialog(BaseDialog):
    def __init__(self, qgis_project):
        super().__init__(ui_file=join(dirname(__file__), "forms/ui_route_choice.ui"), qgis_project=qgis_project)

    def _base_ui_setup(self, **kwargs):
        self.matrices = self.project.matrices
        self.error = None
        self.matrix = None
        self.cost_function = ""
        self.utility = []

        self.all_modes = {}
        self.link_layer = self.qgis_project.layers["links"][0]
        self.parameters = {}
        self.processing_results = None

        self.select_links = {}
        self.__current_links = []

        self.__populate_project_info()

        self.__project_nodes = self.project.tables.nodes.data.node_id.tolist()
        self.proj_matrices = list_matrices(self.project)

        self.cob_algo.addItems(["BFSLE", "Link Penalization", "BFSLE with Link Penalization"])
        self.cob_direction.addItems(["AB", "Both", "BA"])

        self.cob_matrices.currentTextChanged.connect(self.set_show_matrices)
        self.chb_use_all_matrices.toggled.connect(self.set_show_matrices)
        self.but_add_to_cost.clicked.connect(self.add_cost_function)
        self.but_clear_cost.clicked.connect(self.clear_cost_function)
        self.but_perform_assig.clicked.connect(self.execute_assign)
        self.but_build_and_save.clicked.connect(self.execute_build)
        self.but_visualize.clicked.connect(self.execute_single)
        self.chb_set_sub_area.toggled.connect(self.set_sub_area_use)
        self.chb_set_select_link.toggled.connect(self.set_select_link_use)

        self.but_add_qry.clicked.connect(self.add_query)
        self.but_save_qry.clicked.connect(self.save_query)
        self.tbl_selected_links.cellDoubleClicked.connect(self.__remove_select_link_item)
        self.but_clear_qry.clicked.connect(self.__clean_link_selection)

        self.cell_shortcut = QShortcut(QKeySequence(QKeySequence.StandardKey.Delete), self.tbl_selected_links)
        self.cell_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.cell_shortcut.activated.connect(self.__remove_select_link_item)

        self.list_matrices()
        self.set_show_matrices()
        self.set_sub_area_use()
        self.set_select_link_use()

    def __populate_project_info(self):
        with self.project.db_connection as conn:
            res = conn.execute("""select mode_name, mode_id from modes""")

            modes = []
            for x in res.fetchall():
                modes.append(f"{x[0]} ({x[1]})")
                self.all_modes[f"{x[0]} ({x[1]})"] = x[1]

        self.cob_mode.clear()
        for m in modes:
            self.cob_mode.addItem(m)

        flds = self.project.tables.skimmable_fields()
        self.cob_net_field.clear()
        self.cob_net_field.addItems(flds)

    def list_matrices(self):
        for _, rec in self.proj_matrices.iterrows():
            if len(rec.WARNINGS) == 0:
                self.cob_matrices.addItem(rec["name"])

    def set_matrix(self):
        if self.cob_matrices.currentIndex() < 0:
            self.matrix = None
            return

        if self.cob_matrices.currentText() in self.qgis_project.matrices:
            self.matrix = self.qgis_project.matrices[self.cob_matrices.currentText()]
            return

        with self.project.matrices.get_matrix(f"{self.cob_matrices.currentText()}.omx") as store:
            self.matrix = store.subset(list(store))

    def set_show_matrices(self):
        self.tbl_array_cores.setVisible(not self.chb_use_all_matrices.isChecked())
        self.tbl_array_cores.clear()

        self.set_matrix()

        self.tbl_array_cores.setColumnWidth(0, 200)
        self.tbl_array_cores.setColumnWidth(1, 80)
        self.tbl_array_cores.setHorizontalHeaderLabels(["Matrix", "Use?"])

        def centers_item(item):
            cell_widget = QWidget()
            lay_out = QHBoxLayout(cell_widget)
            lay_out.addWidget(item)
            lay_out.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay_out.setContentsMargins(0, 0, 0, 0)
            cell_widget.setLayout(lay_out)
            return cell_widget

        if self.matrix is not None:
            table = self.tbl_array_cores
            table.setRowCount(len(self.matrix))
            for i, mat in enumerate(list(self.matrix)):
                item1 = QTableWidgetItem(mat)
                item1.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                table.setItem(i, 0, item1)

                chb1 = QCheckBox()
                chb1.setChecked(True)
                chb1.setEnabled(True)
                table.setCellWidget(i, 1, centers_item(chb1))

    def add_cost_function(self):
        self.error = ""
        params = self.ln_parameter.text()

        # parameter needs to be numeric and cannot be null
        if not params.replace(".", "").replace("-", "").isdigit():
            self.error = "Check parameter value input"

        if self.error:
            self.qgis_project.iface_error_message(self.error, self.tr("Input error"))
            return

        parameter = float(params)

        if len(self.cost_function) > 0 and parameter >= 0:
            self.cost_function += " + "
        elif len(self.cost_function) > 0 and parameter < 0:
            params = params.replace("-", " - ")

        self.cost_function += f"{params} * {self.cob_net_field.currentText()}"
        self.txt_cost_func.setText(self.cost_function)

        self.utility.extend([(parameter, self.cob_net_field.currentText())])

    def clear_cost_function(self):
        self.txt_cost_func.clear()
        self.cost_function = ""
        self.utility.clear()

    def _single_route_configuration(self):
        """Return settings for interactive route choice."""
        excluded_links = []
        if self.chb_chosen_links.isChecked():
            index = self.link_layer.fields().lookupField("link_id")
            excluded_links = [feature.attribute(index) for feature in self.link_layer.selectedFeatures()]
        return {
            "mode": self.all_modes[self.cob_mode.currentText()],
            "utility_fields": self.utility,
            "excluded_links": excluded_links,
            "block_centroid_flows": self.chb_check_centroids.isChecked(),
            "algorithm": self.parameters.get("algorithm", "bfsle"),
            "kwargs": self.parameters.get("kwargs", {}),
        }

    ###### For sub-area analysis
    def set_sub_area_use(self):
        for item in [self.cob_zoning_layer, self.chb_selected_zones, self.label_24]:
            item.setEnabled(self.chb_set_sub_area.isChecked())

        self.chb_set_select_link.setEnabled(not self.chb_set_sub_area.isChecked())
        # Only polygon layers as zones
        self.cob_zoning_layer.setFilters(QgsMapLayerProxyModel.Filter.PolygonLayer)

    def __get_project_zones(self):
        zones = get_vector_layer_by_name(self.cob_zoning_layer.currentText())

        if self.chb_selected_zones.isChecked():
            zones = zones.materialize(QgsFeatureRequest().setFilterFids(zones.selectedFeatureIds()))

        zones_gdf = geodataframe_from_layer(zones)

        poly, crs = model_area_polygon(zones_gdf)

        return gpd.GeoDataFrame(geometry=[poly], crs=crs)

    ###### For select link analysis
    def set_select_link_use(self):
        for item in [
            self.ln_qry_name,
            self.ln_link_id,
            self.cob_direction,
            self.but_add_qry,
            self.but_save_qry,
            self.but_clear_qry,
            self.tbl_selected_links,
            self.gridGroupBox,
            self.label_21,
            self.label_22,
            self.label_23,
        ]:
            item.setEnabled(self.chb_set_select_link.isChecked())

        self.chb_set_sub_area.setEnabled(not self.chb_set_select_link.isChecked())

    def add_query(self):
        link_id = int(self.ln_link_id.text())

        direction = self.cob_direction.currentText()

        if direction == "AB":
            self.__current_links.extend([(link_id, 1)])
        elif direction == "BA":
            self.__current_links.extend([(link_id, -1)])
        else:
            self.__current_links.extend([(link_id, 0)])

    def save_query(self):
        self.error = ""
        query_name = self.ln_qry_name.text()

        if len(query_name) == 0 or not query_name:
            self.error = self.tr("Missing query name")

        if query_name in self.select_links:
            self.error = self.tr("Query name already used")

        if not self.__current_links:
            self.error = self.tr("Please set a link selection")

        if self.error:
            self.qgis_project.iface_error_message(self.error, self.tr("Input error"))
            return

        self.select_links[query_name] = [self.__current_links]

        self.tbl_selected_links.clearContents()
        self.tbl_selected_links.setRowCount(len(self.select_links.keys()))

        for i, (name, links) in enumerate(self.select_links.items()):
            self.tbl_selected_links.setItem(i, 0, QTableWidgetItem(str(links)))
            self.tbl_selected_links.setItem(i, 1, QTableWidgetItem(str(name)))

        self.__current_links = []

    def __remove_select_link_item(self, line=None):
        if line is None:
            rows = [index.row() for index in self.tbl_selected_links.selectionModel().selectedRows()]
            if not rows and self.tbl_selected_links.currentRow() >= 0:
                rows = [self.tbl_selected_links.currentRow()]
        else:
            rows = [line]
        rows = sorted({row for row in rows if 0 <= row < self.tbl_selected_links.rowCount()}, reverse=True)
        if not rows:
            return
        for row in rows:
            key = list(self.select_links.keys())[row]
            self.tbl_selected_links.removeRow(row)

            self.select_links.pop(key)

    def __clean_link_selection(self):
        self.ln_qry_name.clear()
        self.ln_link_id.clear()
        self.cob_direction.setCurrentIndex(0)
        self.__current_links = []

    # Validate model inputs
    def _validate_inputs(self):
        self.error = ""

        cob_algo = self.cob_algo.currentText().lower()
        algo = "bfsle" if "bfsle" in cob_algo else "lp"

        # Check parameter data input
        # parameter needs to be numeric
        if not self.max_routes.text().isdigit():
            self.error = "Max. routes needs to be a positive integer value"

        if not self.max_depth.text().isdigit():
            self.error = "Max. depth needs to be a positive integer value"

        # Check cutoff
        if not self.ln_cutoff.text().replace(".", "").isdigit():
            self.error = "Enter a route cost multiplier"

        # Check penalty
        if not self.penalty.text().replace(".", "").isdigit():
            self.error = "Penalty needs to be a positive float value"

        # Check PSL(beta)
        if not self.ln_psl.text().replace(".", "").isdigit():
            self.error = "PSL (beta) needs to be a positive float value"

        # Check saving file names too

        # We return in case of error because in the we'll modify the text input to numbers
        if self.error:
            self.qgis_project.iface_error_message(self.error, self.tr("Input error"))
            return

        # Check parameter values
        max_routes = int(self.max_routes.text())
        max_depth = int(self.max_depth.text())
        if max_depth <= 0 and max_routes <= 0:
            self.error = "One of max. routes or max. depth has to be greater than 0"

        cutoff = float(self.ln_cutoff.text())
        if 0 < cutoff < 1:
            self.error = "Enter a multiplier of at least 1, or 0 to disable the cutoff"

        penalty = float(self.penalty.text())
        if cob_algo == "bfsle with link penalization" and penalty <= 1.0:
            self.error = "Penalty needs to be greater than 1.0 for BFSLE with Link Penalization"

        if self.job == "execute_single":
            nds = {"node_from": self.node_from.text(), "node_to": self.node_to.text()}
            for node in nds.values():
                if not node.isdigit():
                    self.error = "Wrong input value for node ID"
                    break
                if int(node) not in self.__project_nodes:
                    self.error = f"Node ID {node} doesn't exist in project"
                    break

            # Check for execute_single demand
            demand = self.ln_demand.text()
            if not demand.replace(".", "").isdigit():
                self.error = "Wrong input value for demand"

        if self.job in ["assign", "build"]:
            self.set_matrix()
            if self.matrix is None:
                self.error = "Check matrices inputs"
            elif not self.chb_use_all_matrices.isChecked() and not any(
                self.tbl_array_cores.cellWidget(i, 1).findChildren(QCheckBox)[0].isChecked()
                for i in range(len(list(self.matrix)))
            ):
                self.error = "Check matrices inputs"

        if self.error:
            self.qgis_project.iface_error_message(self.error, self.tr("Input error"))
            return

        # Populate with our model parameters
        self.parameters = {
            "algorithm": algo,
            "kwargs": {
                "max_routes": max_routes,
                "max_depth": max_depth,
                "penalty": penalty,
                **disutility_cutoff(cutoff),
                "beta": float(self.ln_psl.text()),
                "store_results": True,
            },
            "set_select_links": self.chb_set_select_link.isChecked(),
            "select_links": self.select_links,
            "save_choice_sets": self.chb_save_choice_set.isChecked(),
        }

        if self.chb_set_sub_area.isChecked():
            self.parameters["set_sub_area"] = True
            self.parameters["zones"] = self.__get_project_zones()
        else:
            self.parameters["set_sub_area"] = False

        self.parameters["matrix"] = float(demand) if self.job == "execute_single" else self.matrix

        if self.job == "execute_single":
            for key, value in nds.items():
                self.parameters[key] = int(value)

        if self.job == "assign" and not self.parameters["save_choice_sets"]:
            self.parameters["kwargs"]["store_results"] = False

    def execute_single(self):
        self.job = "execute_single"
        self.run()

    def execute_assign(self):
        self.job = "assign"
        self.run()

    def execute_build(self):
        self.job = "build"
        self.run()

    def run(self):
        self._validate_inputs()
        if self.error:
            return

        if self.job == "execute_single":
            self.parameters["configuration"] = self._single_route_configuration()
            self.worker_thread = RouteChoiceProcedure(qgis.utils.iface.mainWindow(), self.project, self.parameters)
            self.worker_thread.signal.connect(self.signal_handler)
            self.worker_thread.start()
            self.exec()
            return

        parameters = self.processing_parameters()
        # Both project handles must see the results database when they open.
        if self.job == "assign" or parameters[RouteChoiceAlgorithm.SELECT_LINKS]:
            with self.project.results_connection:
                pass
        self.worker_thread = ProcessingWorker(
            run_route_choice, parameters, self.project, self, zones=self.parameters.get("zones")
        )
        self.worker_thread.finished.connect(self.job_finished_from_thread)
        self.worker_thread.start()
        self.exec()

    def processing_parameters(self):
        """Return Processing parameters from the dialog inputs."""
        algorithm = RouteChoiceAlgorithm
        cores = []
        for index, core in enumerate(list(self.matrix)):
            selected = self.chb_use_all_matrices.isChecked()
            if not selected:
                selected = self.tbl_array_cores.cellWidget(index, 1).findChildren(QCheckBox)[0].isChecked()
            if selected:
                cores.append(core)

        utility_fields = []
        for coefficient, field in self.utility:
            utility_fields.extend([coefficient, field])

        excluded_links = []
        if self.chb_chosen_links.isChecked():
            index = self.link_layer.fields().lookupField("link_id")
            excluded_links = [feature.attribute(index) for feature in self.link_layer.selectedFeatures()]

        select_links = []
        if self.chb_set_select_link.isChecked():
            for name, alternatives in self.select_links.items():
                for link_set in alternatives:
                    encoded = ",".join(
                        f"{link_id}:{ {1: 'AB', -1: 'BA', 0: 'Both'}[direction] }" for link_id, direction in link_set
                    )
                    select_links.extend([name, encoded])

        return {
            algorithm.PROJECT_FOLDER: str(self.project.project_base_path),
            algorithm.MODE: self.all_modes[self.cob_mode.currentText()],
            algorithm.UTILITY_FIELDS: utility_fields,
            algorithm.ALGORITHM: self.parameters["algorithm"],
            algorithm.MAX_ROUTES: self.parameters["kwargs"]["max_routes"],
            algorithm.MAX_DEPTH: self.parameters["kwargs"]["max_depth"],
            algorithm.PENALTY: self.parameters["kwargs"]["penalty"],
            algorithm.MAX_COST_MULTIPLIER: float(self.ln_cutoff.text()),
            algorithm.BETA: self.parameters["kwargs"]["beta"],
            algorithm.BLOCK_CENTROID_FLOWS: self.chb_check_centroids.isChecked(),
            algorithm.MATRIX_NAME: self.cob_matrices.currentText(),
            algorithm.MATRIX_CORES: ",".join(cores),
            algorithm.JOB: self.job,
            algorithm.RESULT_NAME: self.ln_rc_output.text().strip() or "route_choice",
            algorithm.SAVE_CHOICE_SETS: self.parameters["save_choice_sets"],
            algorithm.EXCLUDED_LINKS: ",".join(str(link_id) for link_id in excluded_links),
            algorithm.SELECT_LINKS: select_links,
            algorithm.SELECT_LINK_NAME: self.ln_mat_name.text().strip(),
            algorithm.SUB_AREA: self.parameters["set_sub_area"],
        }

    def job_finished_from_thread(self):
        self.worker_thread.wait()
        self.error = self.worker_thread.error
        self.processing_results = self.worker_thread.result
        if self.error:
            self.qgis_project.iface_error_message(self.error, self.tr("Route choice error"))
        elif self.job == "build" or self.parameters["save_choice_sets"]:
            self.qgis_project.iface_success_message(f"Route choice sets saved to {self.project.project_base_path}")
        self.exit_procedure()

    def signal_handler(self, val):
        if val[0] == "finished":
            if self.worker_thread.error:
                self.qgis_project.iface_error_message(self.worker_thread.error, self.tr("Route choice error"))
                self.exit_procedure()
                return
            res = self.worker_thread.rc.get_results()
            plot_results(res, self.parameters["node_from"], self.parameters["node_to"], self.link_layer)
            dlg2 = ExecuteSingleDialog(
                self.qgis_project,
                self.worker_thread.graph,
                self.link_layer,
                self.parameters,
            )
            dlg2.show()
            dlg2.open()
            # see note in https://doc.qt.io/qt-6/qdialog.html#exec
            self.exit_procedure()

    def exit_procedure(self):
        self.close()
