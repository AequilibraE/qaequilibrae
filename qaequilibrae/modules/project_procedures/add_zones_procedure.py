import shapely.wkb
from qgis.PyQt.QtCore import pyqtSignal
from aequilibrae.utils.interface.worker_thread import WorkerThread

from qaequilibrae.modules.processing_provider.project import open_project


class AddZonesProcedure(WorkerThread):
    signal = pyqtSignal(object)

    def __init__(self, parentThread, project, area_layer, select_only, add_centroids, field_correspondence):
        WorkerThread.__init__(self, parentThread)
        self.project_folder = project.root_scenario.base_path
        self.scenario_name = project.scenario.name
        self.error = None
        self.lyr = area_layer
        self.select_only = select_only
        self.field_corresp = field_correspondence
        self.add_centroids = add_centroids

    def doWork(self):
        try:
            with open_project(self.project_folder, scenario=self.scenario_name) as project, project.db_connection:
                self.import_zones(project)
        except Exception as error:
            self.error = str(error)
        finally:
            self.signal.emit(["finished"])

    def import_zones(self, project):
        features = list(self.lyr.selectedFeatures()) if self.select_only else list(self.lyr.getFeatures())

        self.signal.emit(["start", len(features), self.tr("Importing zones")])

        idx_id = self.field_corresp["zone_id"]
        zoning = project.tables.zones
        if not zoning.has_zones:
            zoning.create_zones_table()
        for i, feat in enumerate(features):
            attributes = feat.attributes()
            fields = {
                field: attributes[idx] for field, idx in self.field_corresp.items() if field not in {"zone_id", "area"}
            }
            geometry = shapely.wkb.loads(feat.geometry().asWkb().data())
            zone_id = zoning.insert(zone_id=attributes[idx_id], geometry=geometry, **fields)
            if self.add_centroids:
                zoning.add_centroid(zone_id)
            self.signal.emit(["update", i + 1, f"Num. zones: {i + 1}"])
