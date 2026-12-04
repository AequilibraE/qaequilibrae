from qgis.PyQt.QtCore import Qt

from qaequilibrae.modules.paths_procedures.impedance_matrix_dialog import ImpedanceMatrixDialog


def test_import_impedance_matrix(ae_with_project, qtbot):
    dialog = ImpedanceMatrixDialog(ae_with_project)

    dialog.block_paths.setChecked(False)
    dialog.line_matrix.setText("imped_matrix_car")
    dialog.available_skims_table.selectRow(4)  # add free_flow_time
    qtbot.mouseClick(dialog.but_adds_to_links, Qt.MouseButton.LeftButton)
    dialog.available_skims_table.selectRow(7)  # add distance
    qtbot.mouseClick(dialog.but_adds_to_links, Qt.MouseButton.LeftButton)

    qtbot.mouseClick(dialog.do_dist_matrix, Qt.MouseButton.LeftButton)

    assert dialog.error is None, dialog.error
    matrices = dialog.project.matrices
    with matrices.get_matrix("imped_matrix_car.omx") as store:
        assert len(store) == 2
