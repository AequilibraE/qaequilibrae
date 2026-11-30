from aequilibrae import Project
from aequilibrae.utils.interface.worker_thread import WorkerThread
from qgis.PyQt.QtCore import pyqtSignal
from shapely.geometry import box

from qaequilibrae.modules.common_tools import reporter


class ProjectFromOSMProcedure(WorkerThread):
    signal = pyqtSignal(object)

    def __init__(self, parentThread, output_path, bbox=None, place_name=None):
        WorkerThread.__init__(self, parentThread)

        self.output_path = output_path
        self.bbox = bbox
        self.place_name = place_name
        self.project = None
        self.report = []
        self.error = None

    def doWork(self):
        try:
            self.signal.emit(["set_text", self.tr("Creating project")])
            self.project = Project.create(self.output_path)
            self.signal.emit(["set_text", self.tr("Downloading and building the OSM network")])
            if self.bbox is not None:
                self.project.tables.importer.osm(model_area=box(*self.bbox))
            else:
                self.project.tables.importer.osm(place_name=self.place_name)

            self.report.append(reporter(f"{self.project.tables.count_links():,} links generated"))
            self.report.append(reporter(f"{self.project.tables.count_nodes():,} nodes generated"))
        except Exception as e:
            # The dialog is the only one who can talk to the user, so we hand the failure over to it
            self.error = str(e) or e.__class__.__name__
        finally:
            self.signal.emit(["finished"])
