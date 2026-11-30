"""Run single-OD route choice for interactive plotting."""

from qgis.PyQt.QtCore import pyqtSignal
from aequilibrae.utils.interface.worker_thread import WorkerThread

from qaequilibrae.modules.processing_provider.paths_procedures.route_choice import run_single_route_choice


class RouteChoiceProcedure(WorkerThread):
    signal = pyqtSignal(object)

    def __init__(self, parentThread, aeq_project, parameters):
        WorkerThread.__init__(self, parentThread)
        self.network = aeq_project.road.build_network(modes=[parameters["configuration"]["mode"]])
        self.parameters = parameters
        self.results = None
        self.error = None

    def doWork(self):
        try:
            self.results = run_single_route_choice(
                None,
                self.parameters["configuration"],
                self.parameters["node_from"],
                self.parameters["node_to"],
                self.parameters["matrix"],
                network=self.network,
            )
        except Exception as error:
            self.error = str(error)
        finally:
            self.signal.emit(["finished"])
