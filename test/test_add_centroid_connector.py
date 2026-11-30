import pytest
from aequilibrae import Project
from qgis.core import QgsFeature, QgsGeometry, QgsProject, QgsVectorLayer
from shapely.geometry import LineString, Point, box

from qaequilibrae.modules.network.adds_connectors_dialog import AddConnectorsDialog
from qaequilibrae.modules.network.adds_connectors_procedure import AddsConnectorsProcedure


@pytest.fixture
def connector_model(tmp_path, menu_factory):
    path = tmp_path / "network"
    with Project.create(path) as project:
        project.tables.links.insert(direction=0, modes="c", geometry=LineString([(0, 0), (0.01, 0)]))
        project.tables.zones.insert(zone_id=90, geometry=box(-0.002, -0.002, 0.002, 0.003))
    return menu_factory(path)


def point_layer():
    layer = QgsVectorLayer("Point?crs=EPSG:4326&field=ID:integer", "Centroids", "memory")
    feature = QgsFeature(layer.fields())
    feature.setAttributes([90])
    feature.setGeometry(QgsGeometry.fromWkt("POINT(0 0.001)"))
    assert layer.dataProvider().addFeatures([feature])[0]
    QgsProject.instance().addMapLayer(layer)
    return layer


def assert_connector(project):
    assert project.tables.nodes.data.query("is_centroid == 1").node_id.tolist() == [90]
    links = project.tables.links.data
    assert len(links) == 2
    assert 90 in set(links.a_node) | set(links.b_node)


@pytest.mark.parametrize("source", ["zone", "network", "layer"])
def test_add_connectors_dialog(connector_model, qtbot, source):
    if source == "network":
        connector_model.project.tables.nodes.new_centroid(90, Point(0, 0.001))
    layer = point_layer() if source == "layer" else None
    dialog = AddConnectorsDialog(connector_model)
    qtbot.addWidget(dialog)
    getattr(dialog, f"rdo_{source}").setChecked(True)
    dialog.lst_modes.setCurrentRow(
        next(i for i in range(dialog.lst_modes.count()) if dialog.modes[dialog.lst_modes.item(i).text()] == "c")
    )
    dialog.connectors.setValue(1)
    dialog.sb_radius.setValue(3000)
    if layer is not None:
        dialog.layer_box.setLayer(layer)
        dialog.set_fields()
        dialog.field_box.setField("ID")
    dialog.run()
    assert dialog.worker_thread.error is None
    assert_connector(connector_model.project)


@pytest.mark.parametrize("limit_to_zone", [True, False])
def test_add_connectors_from_zones(connector_model, limit_to_zone):
    worker = AddsConnectorsProcedure(None, connector_model, "", ["c"], 1, "zone", limit_to_zone=limit_to_zone)
    worker.doWork()
    assert worker.error is None
    assert_connector(connector_model.project)
