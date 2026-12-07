from shutil import copytree
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from aequilibrae import Project
from aequilibrae.distribution import Ipf
from qgis.core import QgsProject

from qaequilibrae.modules.gis.compare_scenarios_dialog import CompareScenariosDialog, directional_field_pairs
from qaequilibrae.modules.menu_actions.load_project_action import _run_load_project_from_path
from .utilities import run_sfalls_assignment


@pytest.fixture(scope="module")
def prepared_model_template(tmp_path_factory, sf_assignment_template):
    """Build the comparison data once, then keep it pristine for each test."""
    template_path = tmp_path_factory.mktemp("compare_scenarios") / "model"
    copytree(sf_assignment_template, template_path)

    project = Project(template_path)
    future_assignment(project)
    project.close()

    return template_path


@pytest.fixture
def model_path(prepared_model_template, folder_path):
    """Give every test a writable copy of the prepared comparison model."""
    copytree(prepared_model_template, folder_path)
    return str(folder_path)


@pytest.mark.parametrize("composite", [True, False])
def test_compare_scenarios(ae, model_path, composite):

    _run_load_project_from_path(ae, model_path)

    dialog = CompareScenariosDialog(ae)
    dialog.cob_alternative_result.setCurrentText("future_assignment")
    dialog.radio_compo.setChecked(composite)
    dialog.radio_diff.setChecked(not composite)

    dialog.execute_comparison()

    prj_layers = [lyr.name() for lyr in QgsProject.instance().mapLayers().values()]
    assert prj_layers == ["scenario_comparison"]

    link_layer = QgsProject.instance().mapLayersByName("scenario_comparison")[0]
    field_names = link_layer.fields().names()
    fields = ["base_matrix_ab", "base_matrix_ba", "alternative_matrix_ab", "alternative_matrix_ba"]
    for f in fields:
        assert f in field_names


def test_directional_field_pairs():
    """Result tables mix cases, and the pair has to come back spelled as the table spells it"""
    fields = ["link_id", "matrix_ab", "matrix_ba", "matrix_tot", "VOC_AB", "VOC_BA", "VOC_max", "Preload_AB"]

    assert dict(directional_field_pairs(fields)) == {
        "matrix_*": ("matrix_ab", "matrix_ba"),
        "VOC_*": ("VOC_AB", "VOC_BA"),
    }, "a field without its counterpart, or without a direction at all, is not a pair"

    # Paired on the suffix, so the "ab" in the middle of a class called "cab" is left alone
    assert dict(directional_field_pairs(["cab_ab", "cab_ba"])) == {"cab_*": ("cab_ab", "cab_ba")}


@pytest.mark.parametrize("field", ["matrix_*", "Preload_*", "Congested_Time_*", "VOC_*"])
def test_compare_scenarios_on_every_offered_field(ae, model_path, field):
    """Only the flow columns are lower case; the rest used to reach the layer under a name it did not carry."""
    _run_load_project_from_path(ae, model_path)

    dialog = CompareScenariosDialog(ae)
    dialog.cob_alternative_result.setCurrentText("future_assignment")
    dialog.cob_base_data.setCurrentText(field)
    dialog.cob_alternative_data.setCurrentText(field)
    assert dialog.cob_base_data.currentText() == field, "the field is not on offer"
    base_pair = dialog.cob_base_data.currentData()
    alter_pair = dialog.cob_alternative_data.currentData()
    dialog.radio_compo.setChecked(True)

    dialog.execute_comparison()

    link_layer = QgsProject.instance().mapLayersByName("scenario_comparison")[0]
    names = link_layer.fields().names()
    # Off the combo, not the label: the label is the one thing that need not match the column
    for prefix, pair in [("base", base_pair), ("alternative", alter_pair)]:
        for column in pair:
            assert f"{prefix}_{column}" in names

    # The bandwidths only get built once the maximum is known, so the styling is the proof
    assert link_layer.renderer().symbol().symbolLayerCount() > 1


def future_assignment(project):
    demand = project.matrices.get_matrix("demand.omx", subset=["matrix"])
    origins = demand["matrix"].sum(axis=1)
    destinations = demand["matrix"].sum(axis=0)
    rng = np.random.default_rng(42)
    orig = origins * (1 + rng.random(origins.size) / 10)
    dest = destinations * (1 + rng.random(destinations.size) / 10)
    dest *= orig.sum() / dest.sum()

    vectors = pd.DataFrame({"origins": orig, "destinations": dest}, index=demand.index[:])

    args = {
        "matrix": demand,
        "vectors": vectors,
        "column_field": "destinations",
        "row_field": "origins",
        "nan_as_zero": True,
    }

    ipf = Ipf(**args)
    ipf.fit()

    run_sfalls_assignment(SimpleNamespace(project=project), result_name="future_assignment", demand=ipf.output)
