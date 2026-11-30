from qgis.PyQt.QtCore import Qt

from qaequilibrae.modules.paths_procedures.impedance_matrix_dialog import ImpedanceMatrixDialog


def test_import_impedance_matrix(sf_project, qtbot):
    dialog = ImpedanceMatrixDialog(sf_project)
    dialog.cb_modes.setCurrentText("car (c)")
    dialog.cb_minimizing.setCurrentText("distance")

    dialog.block_paths.setChecked(False)
    dialog.line_matrix.setText("imped_matrix_car")
    for field in ("free_flow_time", "distance"):
        table = dialog.available_skims_table
        row = next(i for i in range(table.rowCount()) if table.item(i, 0).text() == field)
        table.selectRow(row)
        qtbot.mouseClick(dialog.but_adds_to_links, Qt.MouseButton.LeftButton)

    qtbot.mouseClick(dialog.do_dist_matrix, Qt.MouseButton.LeftButton)

    assert dialog.error is None
    with dialog.project.matrices.get_matrix("imped_matrix_car.omx") as matrix:
        assert set(matrix) == {"free_flow_time", "distance"}
