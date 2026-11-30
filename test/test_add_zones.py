import pytest
from aequilibrae import Project

from qaequilibrae.modules.project_procedures.add_zones_procedure import AddZonesProcedure
from qaequilibrae.modules.project_procedures.adds_zones_dialog import AddZonesDialog
from .utilities import create_polygons_layer


@pytest.fixture
def empty_model(tmp_path, menu_factory):
    path = tmp_path / "model"
    with Project.create(path):
        pass
    return menu_factory(path)


def test_add_zones_dialog(empty_model, qtbot):
    create_polygons_layer([97, 98, 99])
    dialog = AddZonesDialog(empty_model)
    qtbot.addWidget(dialog)
    dialog.chb_add_centroids.setChecked(True)
    dialog.changed_layer()
    dialog.run()

    qtbot.waitUntil(lambda: not dialog.worker_thread.isRunning(), timeout=5000)
    assert dialog.worker_thread.error is None
    assert len(empty_model.project.tables.zones) == 3
    assert empty_model.project.tables.count_centroids() == 3


def test_add_zones_procedure(empty_model):
    layer = create_polygons_layer([97, 98, 99])
    action = AddZonesProcedure(None, empty_model.project, layer, False, False, {"zone_id": 0})
    action.doWork()

    assert action.error is None
    assert len(empty_model.project.tables.zones) == 3
