import os

import numpy as np
import pytest
from qgis.core import QgsProject

from qaequilibrae.modules.matrix_procedures.display_aequilibrae_formats_dialog import DisplayAequilibraEFormatsDialog

from .utilities import get_test_data_path


def test_display_data_no_path(ae, mocker):
    function = "qaequilibrae.modules.matrix_procedures.display_aequilibrae_formats_dialog.DisplayAequilibraEFormatsDialog.get_file_name"
    mocker.patch(function, return_value=(None, None))

    dialog = DisplayAequilibraEFormatsDialog(ae)
    dialog.close()

    messagebar = ae.iface.messageBar()
    error_message = "Error:Path provided is not a valid dataset"
    assert messagebar.messages[2][0] == error_message, "Level 2 error message is missing"


@pytest.mark.parametrize("path", ["demand.omx", "SiouxFalls.omx"])
def test_display_data_with_project(tmpdir, ae_with_project, mocker, path):
    file_path = get_test_data_path("SiouxFalls_project", "matrices", path)
    name, extension = path.split(".")
    file_func = "qaequilibrae.modules.matrix_procedures.display_aequilibrae_formats_dialog.DisplayAequilibraEFormatsDialog.get_file_name"
    mocker.patch(file_func, return_value=(file_path, extension.upper()))

    if "/" in name:
        _, name = name.split("/")
    out_func = "qaequilibrae.modules.matrix_procedures.display_aequilibrae_formats_dialog.DisplayAequilibraEFormatsDialog.csv_file_path"
    mocker.patch(out_func, return_value=f"{tmpdir}/{name}.csv")

    dialog = DisplayAequilibraEFormatsDialog(ae_with_project, file_path)
    dialog.export()
    dialog.exit_procedure()

    assert np.sum(dialog.data_to_show["matrix"]) == 360600
    assert "matrix" in dialog.list_cores
    assert "taz" in dialog.list_indices
    assert dialog.error is None
    assert dialog.data_type == extension.upper()
    assert os.path.isfile(f"{tmpdir}/{name}.csv")


@pytest.mark.parametrize("path", ["demand.omx", "SiouxFalls.omx"])
def test_display_data_without_project(tmpdir, ae, mocker, path):
    file_path = get_test_data_path("SiouxFalls_project", "matrices", path)
    name, extension = path.split(".")
    file_func = "qaequilibrae.modules.matrix_procedures.display_aequilibrae_formats_dialog.DisplayAequilibraEFormatsDialog.get_file_name"
    mocker.patch(file_func, return_value=(file_path, extension.upper()))

    if "/" in name:
        _, name = name.split("/")
    out_func = "qaequilibrae.modules.matrix_procedures.display_aequilibrae_formats_dialog.DisplayAequilibraEFormatsDialog.csv_file_path"
    mocker.patch(out_func, return_value=f"{tmpdir}/{name}.csv")

    dialog = DisplayAequilibraEFormatsDialog(ae, file_path)
    dialog.export()
    dialog.exit_procedure()

    assert np.sum(dialog.data_to_show["matrix"]) == 360600
    assert "matrix" in dialog.list_cores
    assert "taz" in dialog.list_indices
    assert dialog.error is None
    assert dialog.data_type == extension.upper()
    assert os.path.isfile(f"{tmpdir}/{name}.csv")


# TODO: Ideally, we would test if the visualization is working
@pytest.mark.parametrize("element", ["row", "columns"])
def test_select_elements(ae_with_project, mocker, element):
    file_path = get_test_data_path("SiouxFalls_project", "matrices", "sfalls_skims.omx")
    _, extension = file_path.split(".")
    file_func = "qaequilibrae.modules.matrix_procedures.display_aequilibrae_formats_dialog.DisplayAequilibraEFormatsDialog.get_file_name"
    mocker.patch(file_func, return_value=(file_path, extension.upper()))

    dialog = DisplayAequilibraEFormatsDialog(ae_with_project, "")
    dialog.no_mapping.setChecked(False)
    if element == "row":
        dialog.by_row.setChecked(True)
        dialog.table.selectRow(0)
    else:
        dialog.by_col.setChecked(True)
        dialog.table.selectColumn(0)

    dialog.exit_procedure()

    # For both columns and rows
    existing_layers = [vector.name() for vector in QgsProject.instance().mapLayers().values()]
    assert "visualize_data" in existing_layers

    layer = QgsProject.instance().mapLayersByName("zones")[0]
    field_names = [field.name() for field in layer.fields()]
    assert "matrix_data" in field_names

    core = dialog.data_to_show[dialog.mat_list.currentText()]

    def mapped_values():
        return {feat["zone_id"]: feat["matrix_data"] for feat in layer.getFeatures()}

    def expected_values(position):
        values = core[position, :] if element == "row" else core[:, position]
        return dict(zip(dialog.indices, values, strict=True))

    assert mapped_values() == expected_values(0)

    # Simulate clicking a zone on the layer instead of selecting the table cell.
    layer.selectByExpression('"zone_id" = 3')
    assert mapped_values() == expected_values(dialog.idx_mapping[3])
