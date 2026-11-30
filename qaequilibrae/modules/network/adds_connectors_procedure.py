from aequilibrae.context import activate_project, get_active_project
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
        self.project_path = qgis_project.project.project_base_path
        self.error = None
        self.link_types = link_types
        self.radius = radius
        self.modes = modes
        self.num_connectors = num_connectors
        self.source = source
        self.points = (
            []
            if layer is None
            else [
                (int(feature[field]) if field else feature.id(), bytes(feature.geometry().asWkb()))
                for feature in layer.getFeatures()
            ]
        )
        self.limit_to_zone = limit_to_zone

    def doWork(self):
        active = get_active_project(must_exist=False)
        try:
            with open_project(self.project_path) as project, project.db_connection:
                if self.source == "zone":
                    self.do_from_zones(project.tables.zones)
                elif self.source == "network":
                    self.do_from_network(project.tables.nodes)
                else:
                    self.do_from_layer(project.tables.nodes)
        except Exception as error:
            self.error = str(error)
        finally:
            activate_project(active)
            self.signal.emit(["finished"])

    def do_from_zones(self, zones):
        zone_ids = zones.data.zone_id.tolist()
        self.signal.emit(["start", len(zone_ids), "Adding connectors from zones"])
        for idx, zone_id in enumerate(zone_ids, start=1):
            zones.add_centroid(zone_id)
            self.signal.emit(["update", idx, f"Centroid for zone: {zone_id}"])
        for mode_id in self.modes:
            zones.connect_mode(
                mode_id=mode_id,
                link_types=self.link_types,
                connectors=self.num_connectors,
                limit_to_zone=self.limit_to_zone,
                bulk=True,
            )

    def do_from_network(self, nodes):
        centroids = nodes.data.query("is_centroid == 1")
        self.signal.emit(["start", len(centroids), "Adding connectors from nodes"])
        for counter, node in enumerate(centroids.itertuples(), start=1):
            self.connect_node(nodes, node.node_id, node.geometry)
            self.signal.emit(["update", counter, f"Connector from node: {node.node_id}"])

    def do_from_layer(self, nodes):
        self.signal.emit(["start", len(self.points), "Adding connectors from layer"])
        for counter, (node_id, wkb) in enumerate(self.points, start=1):
            geometry = shapely.wkb.loads(wkb)
            nodes.new_centroid(node_id, geometry)
            self.connect_node(nodes, node_id, geometry)
            self.signal.emit(["update", counter, f"Connector from layer centroid: {node_id}"])

    def connect_node(self, nodes, node_id, geometry):
        area = polygon_from_radius(geometry, self.radius)
        for mode_id in self.modes:
            nodes.connect_mode(node_id, mode_id, self.link_types, self.num_connectors, area=area)
