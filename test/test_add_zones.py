import qgis

from qaequilibrae.modules.project_procedures.add_zones_procedure import AddZonesProcedure
from qaequilibrae.modules.project_procedures.adds_zones_dialog import AddZonesDialog
from .utilities import create_polygons_layer


def test_add_zones_dialog(pt_no_feed, qtbot):
    _ = create_polygons_layer([97, 98, 99])

    dialog = AddZonesDialog(pt_no_feed)
    dialog.chb_add_centroids.setChecked(True)

    dialog.changed_layer()
    dialog.run()

    qtbot.waitUntil(
        lambda: {97, 98, 99}.issubset(zone.zone_id for zone in pt_no_feed.project.tables.zones), timeout=3000
    )
    assert dialog.worker_thread.error is None


def test_add_zones_procedure(pt_no_feed):
    layer = create_polygons_layer([97, 98, 99])

    action = AddZonesProcedure(
        qgis.utils.iface.mainWindow(),
        pt_no_feed.project,
        layer,
        False,
        False,
        {"zone_id": layer.fields().indexOf("zone_id")},
    )
    action.doWork()

    assert action.error is None
    assert {97, 98, 99}.issubset(zone.zone_id for zone in pt_no_feed.project.tables.zones)
