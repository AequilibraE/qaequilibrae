import shapely.wkb
from qgis.PyQt.QtCore import pyqtSignal
from aequilibrae.context import activate_project, get_active_project
from aequilibrae.utils.interface.worker_thread import WorkerThread

from qaequilibrae.modules.processing_provider.project import open_project


class AddZonesProcedure(WorkerThread):
    signal = pyqtSignal(object)

    def __init__(self, parentThread, project, area_layer, select_only, add_centroids, field_correspondence):
        WorkerThread.__init__(self, parentThread)
        self.project_path = project.project_base_path
        self.error = None
        features = area_layer.getSelectedFeatures() if select_only else area_layer.getFeatures()
        self.rows = [(feature.attributes(), bytes(feature.geometry().asWkb())) for feature in features]
        self.field_corresp = field_correspondence
        self.add_centroids = add_centroids

    def doWork(self):
        active = get_active_project(must_exist=False)
        try:
            self.signal.emit(["start", len(self.rows), self.tr("Importing zones")])
            with open_project(self.project_path) as project, project.db_connection:
                zones = project.tables.zones
                for i, (attributes, geometry) in enumerate(self.rows, start=1):
                    values = {
                        field: attributes[idx]
                        for field, idx in self.field_corresp.items()
                        if field != "area" and idx >= 0
                    }
                    values["zone_id"] = int(values["zone_id"])
                    zones.insert(geometry=shapely.wkb.loads(geometry), **values)
                    if self.add_centroids:
                        zones.add_centroid(values["zone_id"])
                    self.signal.emit(["update", i, f"Num. zones: {i}"])
        except Exception as error:
            self.error = str(error)
        finally:
            activate_project(active)
            self.signal.emit(["finished"])
