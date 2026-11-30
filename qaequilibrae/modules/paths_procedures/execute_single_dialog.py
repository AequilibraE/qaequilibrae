from os.path import dirname, join

from qaequilibrae.modules.common_tools import Debouncer, BaseDialog
from qaequilibrae.modules.paths_procedures.plot_route_choice import plot_results
from qaequilibrae.modules.processing_provider.paths_procedures.route_choice import run_single_route_choice


class ExecuteSingleDialog(BaseDialog):
    def __init__(self, qgis_project, link_layer, parameters, *, network=None):
        super().__init__(
            ui_file=join(dirname(__file__), "forms/ui_execute_single.ui"),
            qgis_project=qgis_project,
            link_layer=link_layer,
            parameters=parameters,
            network=network,
        )

    def _base_ui_setup(self, **kwargs):
        parameters = kwargs["parameters"]
        self.configuration = parameters["configuration"]
        self.network = kwargs["network"] or self.project.road.build_network(modes=[self.configuration["mode"]])
        self._kwargs = self.configuration["kwargs"]
        self.demand = parameters["matrix"]
        self.link_layer = kwargs.get("link_layer")

        self.node_from.setText(str(parameters["node_from"]))
        self.node_to.setText(str(parameters["node_to"]))
        self.sld_max_routes.setValue(self._kwargs["max_routes"])
        self.label_4.setText(f"Number of routes: {self._kwargs['max_routes']}")

        self.debouncer = Debouncer(delay_ms=700, callback=self.execute_single)
        self.finished.connect(self.debouncer.cancel)

        self.node_from.editingFinished.connect(self.execute_single)
        self.node_from.textChanged.connect(self._on_node_from_changed)
        self.node_to.editingFinished.connect(self.execute_single)
        self.node_to.textChanged.connect(self._on_node_to_changed)
        self.sld_max_routes.valueChanged.connect(self._on_slider_changed)
        self.sld_max_routes.sliderReleased.connect(self.execute_single)

    def execute_single(self):
        self.debouncer.cancel()
        try:
            from_node = int(self.node_from.text())
            to_node = int(self.node_to.text())
            results = run_single_route_choice(
                None, self.configuration, from_node, to_node, self.demand, network=self.network
            )
        except (KeyError, ValueError) as error:
            self.qgis_project.iface_error_message(str(error), self.tr("Route choice error"))
            return
        plot_results(results, from_node, to_node, self.link_layer)

    def exit_procedure(self):
        self.close()

    def _on_node_from_changed(self):
        self.debouncer()

    def _on_node_to_changed(self):
        self.debouncer()

    def _on_slider_changed(self, value):
        self.label_4.setText(f"Number of routes: {value}")
        self._kwargs["max_routes"] = value
