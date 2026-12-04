from aequilibrae.utils.interface.worker_thread import WorkerThread
from qgis.PyQt.QtCore import pyqtSignal
import shapely.wkb

from qaequilibrae.modules.common_tools import polygon_from_radius
from qaequilibrae.modules.processing_provider.project import open_project


class AddsConnectorsProcedure(WorkerThread):
    signal = pyqtSignal(object)

    def __init__(
        self,
        parentThread,
        qgis_project,
        link_types,
        modes,
        num_connectors,
        source,
        limit_to_zone=True,
        radius=None,
        layer=None,
        field=None,
    ):
        WorkerThread.__init__(self, parentThread)
        self.project_folder = qgis_project.project.root_scenario.base_path
        self.scenario_name = qgis_project.project.scenario.name
        self.error = None
        self.link_types = "".join(link_types)
        self.radius = radius
        self.modes = modes
        self.num_connectors = num_connectors
        self.source = source
        self.layer = layer
        self.field = field
        self.limit_to_zone = limit_to_zone

    def doWork(self):
        try:
            with open_project(self.project_folder, scenario=self.scenario_name) as project:
                if self.source == "zone":
                    self.do_from_zones(project)
                elif self.source == "network":
                    self.do_from_network(project)
                else:
                    self.do_from_layer(project)
        except Exception as error:
            self.error = str(error)
        finally:
            self.signal.emit(["finished"])

    def do_from_zones(self, project):
        zoning = project.tables.zones

        nodes = project.tables.nodes
        zones = list(zoning)
        self.signal.emit(["start", len(zones), "Adding connectors from zones"])
        for idx, zone in enumerate(zones, start=1):
            if zone.zone_id not in nodes:
                zoning.add_centroid(zone.zone_id)
            for mode_id in self.modes:
                nodes.connect_mode(
                    zone.zone_id,
                    mode_id,
                    link_types=self.link_types,
                    connectors=self.num_connectors,
                    area=zone.geometry if self.limit_to_zone else None,
                )
            self.signal.emit(["update", idx, f"Connector zone: {zone.zone_id}"])

    def do_from_network(self, project):
        nodes = project.tables.nodes

        centroids = nodes.data[nodes.data["is_centroid"] == 1].node_id.tolist()

        self.signal.emit(["start", project.tables.count_centroids(), "Adding connectors from nodes"])
        for counter, zone_id in enumerate(centroids):
            node = nodes.get(zone_id)
            geo = polygon_from_radius(node.geometry, self.radius)
            for mode_id in self.modes:
                nodes.connect_mode(
                    zone_id, area=geo, mode_id=mode_id, link_types=self.link_types, connectors=self.num_connectors
                )
            self.signal.emit(["update", counter + 1, f"Connector from node: {zone_id}"])

    def do_from_layer(self, project):
        nodes = project.tables.nodes

        self.signal.emit(["start", self.layer.featureCount(), "Adding connectors from layer"])
        for counter, feat in enumerate(self.layer.getFeatures()):
            geometry = shapely.wkb.loads(feat.geometry().asWkb().data())
            zone_id = nodes.new_centroid(feat.id(), geometry)
            geo = polygon_from_radius(geometry, self.radius)
            for mode_id in self.modes:
                nodes.connect_mode(
                    zone_id, area=geo, mode_id=mode_id, link_types=self.link_types, connectors=self.num_connectors
                )
            self.signal.emit(["update", counter + 1, f"Connector from layer feature: {feat.id()}"])
