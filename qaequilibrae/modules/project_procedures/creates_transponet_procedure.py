from string import ascii_letters

import numpy as np
from qgis.PyQt.QtCore import pyqtSignal
from aequilibrae import Project
from aequilibrae.context import activate_project, get_active_project
from aequilibrae.utils.interface.worker_thread import WorkerThread

from qaequilibrae.modules.common_tools.geodataframe_from_data_layer import geodataframe_from_layer
from qaequilibrae.modules.common_tools.sql_identifiers import quote_identifier
from qaequilibrae.qgis_logging import get_logger

logger = get_logger(__name__)


class CreatesTranspoNetProcedure(WorkerThread):
    signal = pyqtSignal(object)

    def __init__(self, parentThread, proj_folder, node_layer, node_fields, link_layer, link_fields):
        WorkerThread.__init__(self, parentThread)

        self.proj_folder = proj_folder
        self.node_fields = node_fields
        self.link_fields = link_fields
        self.nodes = geodataframe_from_layer(node_layer)
        self.links = geodataframe_from_layer(link_layer).infer_objects()
        self.node_schema = self.layer_schema(node_layer)
        self.link_schema = self.layer_schema(link_layer)
        self.link_srid = int(link_layer.crs().authid().split(":")[1])
        self.report = []
        self.error = None

    def doWork(self):
        active = get_active_project(must_exist=False)
        self.signal.emit(["start", 5, self.tr("Initializing project")])
        try:
            with Project.create(self.proj_folder) as project:
                self.create_network(project)
        except Exception as error:
            logger.exception("Could not create a project from layers")
            self.error = str(error)
        finally:
            activate_project(active)
            self.signal.emit(["finished"])

    def create_network(self, project):
        self.signal.emit(["update", 1, "Project created"])

        # Add the required extra fields to the link layer
        self.signal.emit(["update", 2, self.tr("Adding extra fields to links layer")])
        self.additional_fields_to_layers(project.tables.links, self.link_schema, self.link_fields)
        self.signal.emit(["update", 3, self.tr("Adding extra fields to nodes layer")])
        self.additional_fields_to_layers(project.tables.nodes, self.node_schema, self.node_fields)

        self.signal.emit(["update", 4, self.tr("Building links layer")])
        self.transfer_layer_features(project, self.link_fields)

        self.signal.emit(["update", 5, self.tr("Renumbering nodes layer")])
        self.renumber_nodes(project)

    @staticmethod
    def layer_schema(layer):
        return [
            "TEXT" if not field.isNumeric() else "INTEGER" if "integer" in field.typeName().lower() else "REAL"
            for field in layer.fields()
        ]

    def additional_fields_to_layers(self, data, fields, layer_fields):
        existing_fields = data.data.columns.tolist()

        for f in set(layer_fields.keys()):
            if f.lower() in existing_fields or layer_fields[f] < 0:
                continue
            data.fields.add(f, "Field automatically added during project creation from layers", fields[layer_fields[f]])

    def renumber_nodes(self, project):
        nodes = project.tables.nodes.data
        nodes = nodes[["node_id", "geometry"]]
        nodes.columns = ["nid", "geometry"]

        gdf = self.nodes.copy()
        # We ensure that `is_centroid` is always integer
        cnt = gdf.columns[self.node_fields["is_centroid"]]
        gdf[cnt] = gdf[cnt].astype(np.int64)

        columns = [gdf.columns.tolist()[idx] for idx in self.node_fields.values() if idx >= 0]
        columns.extend(["geometry"])
        gdf = gdf[columns]

        gdf = gdf.sjoin(nodes)
        gdf.drop(columns={"geometry", "index_right"}, inplace=True)

        flds = [fld for fld, idx in self.node_fields.items() if idx >= 0]
        # The non-standard column names come from the layer the user picked, so they are quoted
        setting = [f"{quote_identifier(fld)}=?" for fld in flds if fld != "node_id"]
        sql_values = f"UPDATE nodes SET {','.join(setting)} WHERE node_id=?;"

        sql_id = "UPDATE nodes SET node_id=? WHERE node_id=?;"

        with project.db_connection as conn:
            conn.executemany(sql_values, gdf.iloc[:, 1:].to_records(index=False))
            conn.executemany(sql_id, gdf.iloc[:, :1].join(gdf.iloc[:, -1:]).to_records(index=False))

    def transfer_layer_features(self, project, layer_fields):
        gdf = self.links

        all_modes = set("".join(gdf.iloc[:, layer_fields["modes"]].unique()))
        all_link_types = gdf.iloc[:, layer_fields["link_type"]].unique()
        self.__add_linktypes_and_modes(project.tables, all_link_types, all_modes)
        fields = [k for k, v in layer_fields.items() if v >= 0]
        columns = [gdf.columns.tolist()[idx] for idx in layer_fields.values() if idx >= 0]

        # `link_id` does not need to come from the layer, in which case we number the links sequentially
        if layer_fields.get("link_id", -1) < 0:
            gdf = gdf.assign(__aeq_link_id__=np.arange(1, gdf.shape[0] + 1))
            fields.insert(0, "link_id")
            columns.insert(0, "__aeq_link_id__")

        # `a_node` and `b_node` are computed by the database triggers from the link geometry, but the links
        # table only accepts them as integers, so we seed them the same way AequilibraE itself does
        markers = ["?"] * len(fields)
        for fld in ["a_node", "b_node"]:
            if fld not in fields:
                fields.append(fld)
                markers.append("0")

        # The non-standard column names come from the layer the user picked, so they are quoted
        columns_sql = ",".join(quote_identifier(fld) for fld in fields)
        sql = f"""INSERT INTO links ({columns_sql},geometry)
                  VALUES ({",".join(markers)},GeomFromWKB(?, {self.link_srid}))"""

        columns.extend(["geoms"])

        gdf = gdf[columns]

        with project.db_connection as conn:
            conn.executemany(sql, gdf.to_records(index=False))

    def __add_linktypes_and_modes(self, tables, all_link_types, all_modes):
        for mode in sorted(set(all_modes) - set(tables.list_modes())):
            tables.modes.insert(
                mode_id=mode, mode_name=mode, description="Mode automatically added during project creation from layers"
            )
            logger.info("Added mode %s", mode)

        link_types = tables.link_types
        existing = set(link_types.data["link_type"])
        available_ids = iter(link_types.available_ids(list(ascii_letters)))
        for link_type in sorted(set(all_link_types) - existing):
            link_types.insert(
                link_type_id=next(available_ids),
                link_type=link_type,
                description="Link type automatically added during project creation from layers",
            )
            logger.info("Added link type %s", link_type)
