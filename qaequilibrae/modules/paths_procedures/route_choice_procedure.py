"""Run single-OD route choice for interactive plotting."""

from qgis.PyQt.QtCore import pyqtSignal
from aequilibrae.utils.interface.worker_thread import WorkerThread

from qaequilibrae.modules.processing_provider.paths_procedures.route_choice import run_single_route_choice
from qaequilibrae.modules.processing_provider.project import open_project


class RouteChoiceProcedure(WorkerThread):
    signal = pyqtSignal(object)

    def __init__(self, parentThread, aeq_project, parameters):
        WorkerThread.__init__(self, parentThread)
        self.project_folder = aeq_project.root_scenario.base_path
        self.scenario_name = aeq_project.scenario.name
        self.error = None
        self.parameters = parameters
        self.graph = None
        self.rc = None

    def doWork(self):
        try:
            with open_project(self.project_folder, scenario=self.scenario_name) as project:
                self.rc, self.graph = run_single_route_choice(
                    project,
                    self.parameters["configuration"],
                    self.parameters["node_from"],
                    self.parameters["node_to"],
                    self.parameters["matrix"],
                )
        except Exception as error:
            self.error = str(error)
        finally:
            self.signal.emit(["finished"])
