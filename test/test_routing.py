import pytest
import numpy as np
from aequilibrae.routing import Network
import pandas as pd
from qgis.core import QgsProject

from qaequilibrae.modules.routing_procedures.tsp_dialog import TSPDialog
from qaequilibrae.modules.routing_procedures.tsp_procedure import TSPProcedure


@pytest.mark.parametrize("in_selection", [False, True])
def test_create_from_centroids(sf_project, in_selection):
    dialog = TSPDialog(sf_project)
    dialog.cob_mode.setCurrentText("car (c)")

    dialog.chb_block.setChecked(True)
    dialog.rdo_new_layer.setChecked(in_selection)
    dialog.close_window = True
    dialog.cob_minimize.setCurrentText("distance")

    dialog.run()

    if in_selection:
        layers = list(QgsProject.instance().mapLayers().values())
        names = [layer.name() for layer in layers]

        assert "TSP Solution" in names
        assert "TSP Stops" in names
    else:
        assert len(dialog.worker_thread.node_sequence) == 25

    sf_project.run_close_project()


@pytest.mark.parametrize("in_selection", [False, True])
def test_create_from_nodes(sf_project, in_selection):
    nodes = sf_project.layers["nodes"][0]
    node_selection = [1, 2, 3]
    nodes.select([f.id() for f in nodes.getFeatures() if f["node_id"] in node_selection])

    dialog = TSPDialog(sf_project)
    dialog.cob_mode.setCurrentText("car (c)")
    dialog.rdo_centroids.setChecked(False)
    dialog.rdo_selected.setChecked(True)
    dialog.populate_node_source()
    dialog.rdo_new_layer.setChecked(in_selection)
    dialog.close_window = True
    dialog.cob_minimize.setCurrentText("distance")
    dialog.cob_start.setCurrentText("1")

    dialog.run()

    if in_selection:
        layers = list(QgsProject.instance().mapLayers().values())
        names = [layer.name() for layer in layers]

        assert "TSP Solution" in names
        assert "TSP Stops" in names
    else:
        assert len(dialog.worker_thread.node_sequence) == 4

    nodes.removeSelection()
    sf_project.run_close_project()


def test_nodes_error(sf_project):
    nodes = sf_project.layers["nodes"][0]
    node_selection = [1, 2]
    nodes.select([f.id() for f in nodes.getFeatures() if f["node_id"] in node_selection])

    dialog = TSPDialog(sf_project)

    dialog.rdo_selected.setChecked(True)
    dialog.rdo_new_layer.setChecked(False)
    dialog.close_window = True
    dialog.cob_minimize.setCurrentText("distance")

    dialog.run()

    msg = "Error:You need at least three nodes to route."
    messagebar = sf_project.iface.messageBar()
    assert messagebar.messages[2][-1] == msg, "Level 2 error message is missing"

    nodes.removeSelection()
    sf_project.run_close_project()


def test_centroid_error(tmp_path, menu_factory):
    from aequilibrae import Project

    path = tmp_path / "model"
    with Project.create(path):
        pass
    menu = menu_factory(path)
    dialog = TSPDialog(menu)

    dialog.rdo_centroids.setChecked(True)
    dialog.rdo_new_layer.setChecked(False)
    dialog.close_window = True
    dialog.cob_minimize.setCurrentText("distance")

    dialog.run()

    msg = "Error:You need at least three centroids to route."
    messagebar = menu.iface.messageBar()
    assert messagebar.messages[2][-1] == msg, "Level 2 error message is missing"

    menu.run_close_project()


@pytest.mark.parametrize("has_solution", [True, False])
def test_routing_procedure(has_solution):
    links = pd.DataFrame(
        {
            "link_id": [10, 20],
            "a_node": [1, 2],
            "b_node": [2, 3],
            "direction": [0, 0 if has_solution else 1],
            "distance": [1.0, 1.0],
        }
    )
    network = Network(links, centroids=np.array([1, 2, 3]))
    procedure = TSPProcedure(None, network, 1, mode="c", cost="distance")
    procedure.doWork()

    if has_solution:
        assert procedure.error is None
        assert "Objective function value:" in procedure.report[0]
        assert len(procedure.node_sequence) == 4
        assert set(procedure.link_ids) == {10, 20}
    else:
        assert procedure.error == "Solution not found"
        assert procedure.link_ids == []
