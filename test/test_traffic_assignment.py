from dataclasses import replace
from os.path import isfile
from uuid import uuid4

import numpy as np
import openmatrix as omx
import pandas as pd
import pytest
import yaml
from qgis.PyQt.QtCore import QItemSelectionModel, Qt
from qgis.core import QgsProcessingContext, QgsProcessingFeedback

from qaequilibrae.modules.paths_procedures.traffic_assignment_dialog import TrafficAssignmentDialog

from .utilities import get_test_data_path


def build_assignment(dialog, feedback=None):
    from qaequilibrae.modules.processing_provider.traffic_assignment_procedures import traffic_assignment as operation

    dialog.cob_capacity.setCurrentText("capacity")
    dialog.cob_ffttime.setCurrentText("free_flow_time")
    for row, value in enumerate(("0.15", "4.0")):
        dialog.tbl_vdf_parameters.cellWidget(row, 1).setText(value)
    assert dialog.check_data(), dialog.error
    algorithm = operation.RunTrafficAssignment()
    algorithm.initAlgorithm()
    config = algorithm._configuration(dialog.processing_parameters(), QgsProcessingContext())
    return operation._build_assignment(dialog.project, config, feedback)


def test_nan_demand_is_replaced_with_zero(sf_project):
    """A NaN in the demand matrix is zeroed for the assignment, and logged, without touching the file."""
    matrix_path = sf_project.project.project_base_path / "matrices" / "demand.omx"
    with omx.open_file(matrix_path, "a") as omx_file:
        omx_file["matrix"][0, 1] = np.nan

    dialog = TrafficAssignmentDialog(sf_project)
    dialog.cob_matrices.setCurrentText("demand")
    dialog.tbl_core_list.selectRow(0)
    dialog.cob_mode_for_class.setCurrentIndex(0)
    dialog.ln_class_name.setText("car")
    dialog._create_traffic_class()
    dialog.output_scenario_name.setText("nan_demand")
    feedback = QgsProcessingFeedback()
    assignment = build_assignment(dialog, feedback)

    assert assignment.classes[0].demand["car"][0, 1] == 0.0
    assert "Replaced NaN demand with zero for traffic class 'car'" in feedback.textLog()
    with omx.open_file(matrix_path, "r") as omx_file:
        assert np.isnan(omx_file["matrix"][0, 1])
    dialog.close()


def test_double_click_removes_a_skim(sf_project, qtbot):
    """The signal is emitted rather than double-clicked, so the check does not depend on the
    dialog being shown and on where the row lands in the viewport. It still goes through the
    connection, which is the half of this that can break."""
    dialog = TrafficAssignmentDialog(sf_project)

    dialog.cob_matrices.setCurrentText("demand")
    dialog.tbl_core_list.selectRow(0)
    dialog.cob_mode_for_class.setCurrentIndex(0)
    dialog.ln_class_name.setText("car")
    dialog.pce_setter.setValue(1.0)
    dialog.chb_check_centroids.setChecked(False)
    qtbot.mouseClick(dialog.but_add_class, Qt.MouseButton.LeftButton)

    dialog.cob_skims_available.setCurrentText("free_flow_time")
    qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)
    dialog.cob_skims_available.setCurrentText("distance")
    qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)

    assert dialog.skims["car"] == ["free_flow_time", "distance"]
    assert dialog.skim_list_table.rowCount() == 2
    # Listed alphabetically, whichever order they went in
    assert [dialog.skim_list_table.item(i, 1).text() for i in range(2)] == ["distance", "free_flow_time"]

    dialog.skim_list_table.cellDoubleClicked.emit(0, 0)

    assert dialog.skims["car"] == ["free_flow_time"], "the wrong skim was dropped"
    assert dialog.skim_list_table.rowCount() == 1
    assert dialog.skim_list_table.item(0, 1).text() == "free_flow_time"
    assert dialog.skimming

    # Taking the last one back leaves nothing to skim, so nothing should be saved either
    dialog.skim_list_table.cellDoubleClicked.emit(0, 0)

    assert dialog.skims["car"] == []
    assert dialog.skim_list_table.rowCount() == 0
    assert not dialog.skimming

    dialog.close()


def test_delete_shortcut_removes_selected_skim(sf_project, qtbot):
    dialog = TrafficAssignmentDialog(sf_project)
    _add_car_class(dialog, qtbot)

    for field in ("distance", "free_flow_time"):
        dialog.cob_skims_available.setCurrentText(field)
        qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)

    dialog.skim_list_table.selectRow(1)
    dialog.skim_list_shortcut.activated.emit()

    assert dialog.skims["car"] == ["distance"]
    assert dialog.skim_list_table.rowCount() == 1
    assert dialog.skim_list_table.item(0, 1).text() == "distance"

    dialog.skim_list_shortcut.activated.emit()
    assert dialog.skim_list_table.rowCount() == 1

    dialog.close()


def _available_skims(dialog):
    combo = dialog.cob_skims_available
    return [combo.itemText(i) for i in range(combo.count())]


def _add_car_class(dialog, qtbot, name="car", core=0, mode=0, matrix="demand"):
    dialog.cob_matrices.setCurrentText(matrix)
    dialog.tbl_core_list.selectRow(core)
    dialog.cob_mode_for_class.setCurrentIndex(mode)
    dialog.ln_class_name.setText(name)
    dialog.pce_setter.setValue(1.0)
    dialog.chb_check_centroids.setChecked(False)
    qtbot.mouseClick(dialog.but_add_class, Qt.MouseButton.LeftButton)


def test_a_skim_already_added_is_no_longer_on_offer(sf_project, qtbot):
    """Adding the same skim twice used to raise AttributeError, so it is kept off the list."""
    dialog = TrafficAssignmentDialog(sf_project)
    _add_car_class(dialog, qtbot)

    assert "free_flow_time" in _available_skims(dialog)

    dialog.cob_skims_available.setCurrentText("free_flow_time")
    qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)

    assert "free_flow_time" not in _available_skims(dialog)
    assert dialog.skim_list_table.rowCount() == 1

    # Double-clicking it away puts it back up for grabs
    dialog.skim_list_table.cellDoubleClicked.emit(0, 0)

    assert "free_flow_time" in _available_skims(dialog)
    assert dialog.skim_list_table.rowCount() == 0
    assert dialog.skims["car"] == []

    dialog.close()


def test_skim_options_are_per_class(sf_project, qtbot):
    """A field taken for one class is still available to the others."""
    dialog = TrafficAssignmentDialog(sf_project)
    _add_car_class(dialog, qtbot, name="car", core=0, mode=0, matrix="demand_mc")
    _add_car_class(dialog, qtbot, name="trucks", core=2, mode=4, matrix="demand_mc")

    dialog.cob_skim_class.setCurrentText("car")
    dialog.cob_skims_available.setCurrentText("distance")
    qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)
    assert "distance" not in _available_skims(dialog)

    dialog.cob_skim_class.setCurrentText("trucks")
    assert "distance" in _available_skims(dialog), "the other class never claimed this field"

    dialog.cob_skim_class.setCurrentText("car")
    assert "distance" not in _available_skims(dialog)

    dialog.close()


def test_skims_and_classes_are_listed_alphabetically(sf_project, qtbot):
    """Classes, available fields and the skimming table are all ordered by name, not by when they were added."""
    dialog = TrafficAssignmentDialog(sf_project)
    # Added in an order that is neither alphabetical nor reversed
    _add_car_class(dialog, qtbot, name="trucks", core=2, mode=4, matrix="demand_mc")
    _add_car_class(dialog, qtbot, name="car", core=0, mode=0, matrix="demand_mc")

    classes = [dialog.cob_skim_class.itemText(i) for i in range(dialog.cob_skim_class.count())]
    assert classes == ["car", "trucks"]

    assert _available_skims(dialog) == sorted(_available_skims(dialog))

    def add(class_name, field):
        dialog.cob_skim_class.setCurrentText(class_name)
        dialog.cob_skims_available.setCurrentText(field)
        qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)

    add("trucks", "free_flow_time")
    add("car", "free_flow_time")
    add("trucks", "distance")

    table = dialog.skim_list_table
    listed = [(table.item(i, 0).text(), table.item(i, 1).text()) for i in range(table.rowCount())]
    assert listed == [
        ("car", "free_flow_time"),
        ("trucks", "distance"),
        ("trucks", "free_flow_time"),
    ]

    dialog.close()


def test_each_class_gets_its_own_band(sf_project, qtbot):
    """Neighbouring classes have to land on different shades for the blocks to read apart."""
    dialog = TrafficAssignmentDialog(sf_project)
    for name, core, mode in [("car", 0, 0), ("motorcycles", 1, 5), ("trucks", 2, 4)]:
        _add_car_class(dialog, qtbot, name=name, core=core, mode=mode, matrix="demand_mc")

    for class_name, field in [("trucks", "free_flow_time"), ("car", "distance"), ("trucks", "distance")]:
        dialog.cob_skim_class.setCurrentText(class_name)
        dialog.cob_skims_available.setCurrentText(field)
        qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)

    shades, _ = dialog.skim_bands()
    table = dialog.skim_list_table
    banded = [(table.item(i, 0).text(), table.item(i, 1).background().color()) for i in range(table.rowCount())]

    # car sorts first and takes the first band; trucks is the next class listed and takes the other
    assert [name for name, _ in banded] == ["car", "trucks", "trucks"]
    assert banded[0][1] == shades[0]
    assert banded[1][1] == shades[1]
    assert banded[2][1] == shades[1], "rows of one class share a band"

    # 'motorcycles' has no skims, so it must not consume a band and leave car and trucks alike
    assert banded[0][1] != banded[1][1]

    dialog.close()


def test_bands_come_from_the_palette(sf_project, qtbot):
    """Hardcoded shades would be unreadable under a dark QGIS theme."""
    from qgis.PyQt.QtGui import QColor, QPalette

    dialog = TrafficAssignmentDialog(sf_project)
    table = dialog.skim_list_table

    # The stock light theme: the first band is the table's own row colour, the second the very
    # light grey a step away from it
    shades, text_color = dialog.skim_bands()
    assert shades[0] == table.palette().color(QPalette.ColorRole.Base)
    assert shades[0].name() == "#ffffff"
    assert shades[1].name() == "#f0f0f0"
    assert text_color == table.palette().color(QPalette.ColorRole.Text)

    # A dark theme has to give shades of its own, and a text colour that shows up on them
    dark = QPalette(table.palette())
    dark.setColor(QPalette.ColorRole.Base, QColor("#232323"))
    dark.setColor(QPalette.ColorRole.Text, QColor("#e0e0e0"))
    table.setPalette(dark)

    shades, text_color = dialog.skim_bands()
    assert shades[0].name() == "#232323"
    assert shades[1].lightness() > shades[0].lightness(), "the band must lift off a dark base"
    assert text_color.name() == "#e0e0e0"

    dialog.close()


def test_final_and_blended_choices_survive_a_reorder(sf_project, qtbot):
    """The table is rebuilt to keep it sorted, so the check boxes have to be carried across."""
    dialog = TrafficAssignmentDialog(sf_project)
    _add_car_class(dialog, qtbot)

    dialog.cob_skims_available.setCurrentText("free_flow_time")
    qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)

    table = dialog.skim_list_table
    table.cellWidget(0, 3).setChecked(False)  # free_flow_time: final only

    # "distance" sorts ahead of it, so the row it is on has to move
    dialog.cob_skims_available.setCurrentText("distance")
    qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)

    assert [table.item(i, 1).text() for i in range(2)] == ["distance", "free_flow_time"]
    assert table.cellWidget(0, 2).isChecked() and table.cellWidget(0, 3).isChecked(), "the new skim"
    assert table.cellWidget(1, 2).isChecked()
    assert not table.cellWidget(1, 3).isChecked(), "the unticked box did not follow its skim"

    dialog.close()


def test_every_vdf_offers_the_parameters_it_actually_takes(sf_project, qtbot):
    """Akcelik used to land on an empty table, leaving nothing to fill in."""
    dialog = TrafficAssignmentDialog(sf_project)
    table = dialog.tbl_vdf_parameters

    def rows():
        return [table.item(i, 0).text() for i in range(table.rowCount())]

    dialog.cob_vdf.setCurrentText("bpr")
    assert rows() == ["alpha", "beta"]

    dialog.cob_vdf.setCurrentText("akcelik")
    assert rows() == ["alpha", "tau", "length"]

    # INRETS takes alpha alone, and the row the previous function left must not linger
    dialog.cob_vdf.setCurrentText("inrets")
    assert rows() == ["alpha"]

    dialog.close()


def test_akcelik_assignment_and_yaml_round_trip(sf_project, qtbot, mocker):
    """Akcelik runs end to end with alpha, tau and length, and those survive a save and reload."""
    saved_yaml = f"{sf_project.project.project_base_path}/akcelik_config.yml"
    mocker.patch(
        "qaequilibrae.modules.paths_procedures.traffic_assignment_dialog.TrafficAssignmentDialog._browse_yaml_path",
        return_value=saved_yaml,
    )

    dialog = TrafficAssignmentDialog(sf_project)
    test_name = f"TestTrafficAssignment_AK_{uuid4().hex[:6]}"
    dialog.output_scenario_name.setText(test_name)
    _add_car_class(dialog, qtbot)

    dialog.cob_vdf.setCurrentText("akcelik")
    table = dialog.tbl_vdf_parameters
    table.cellWidget(0, 1).setText("0.25")  # alpha, as a scalar
    table.cellWidget(1, 1).setText("0.8")  # tau, as a scalar
    table.cellWidget(2, 2).setCurrentText("distance")  # length, taken from a network field

    dialog.cob_capacity.setCurrentText("capacity")
    dialog.cob_ffttime.setCurrentText("free_flow_time")
    dialog.cb_choose_algorithm.setCurrentText("bfw")
    dialog.max_iter.setText("10")
    dialog.rel_gap.setText("0.01")

    qtbot.mouseClick(dialog.but_save_yaml, Qt.MouseButton.LeftButton)

    dialog.run()
    assert dialog.error is None, f"the assignment refused the configuration: {dialog.error}"

    assert dialog.processing_results["OUTPUT_RESULT_NAME"] == test_name
    dialog.close()

    with sf_project.project.results_connection as conn:
        assert conn.execute(f"SELECT ROUND(SUM(PCE_tot), 4) FROM {test_name}").fetchone()[0] > 0

    # Akcelik's own parameters have to survive the trip out to YAML ...
    with open(saved_yaml, "r") as f:
        saved = yaml.safe_load(f)
    assert saved["assignment"]["alpha"] == 0.25
    assert saved["assignment"]["tau"] == 0.8
    assert saved["assignment"]["length"] == "distance"
    assert "beta" not in saved["assignment"], "beta belongs to another function"

    # ... and back in again
    reopened = TrafficAssignmentDialog(sf_project)
    qtbot.mouseClick(reopened.but_load_yaml, Qt.MouseButton.LeftButton)

    assert reopened.cob_vdf.currentText() == "akcelik"
    table = reopened.tbl_vdf_parameters
    assert [table.item(i, 0).text() for i in range(table.rowCount())] == ["alpha", "tau", "length"]
    assert table.cellWidget(0, 1).text() == "0.25"
    assert table.cellWidget(1, 1).text() == "0.8"
    assert table.cellWidget(2, 2).currentText() == "distance"
    reopened.close()


def test_single_class(sf_project, qtbot, mocker):
    """A single-class BPR assignment produces link flows, both requested skims, and a YAML config."""
    mocker.patch(
        "qaequilibrae.modules.paths_procedures.traffic_assignment_dialog.TrafficAssignmentDialog._browse_yaml_path",
        return_value=f"{sf_project.project.project_base_path}/assignment_config.yml",
    )

    dialog = TrafficAssignmentDialog(sf_project)

    test_name = f"TestTrafficAssignment_SC_{uuid4().hex[:6]}"
    dialog.output_scenario_name.setText(test_name)
    dialog.cob_matrices.setCurrentText("demand")

    dialog.tbl_core_list.selectRow(0)
    dialog.cob_mode_for_class.setCurrentIndex(0)
    dialog.ln_class_name.setText("car")
    dialog.pce_setter.setValue(1.0)
    dialog.chb_check_centroids.setChecked(False)
    qtbot.mouseClick(dialog.but_add_class, Qt.MouseButton.LeftButton)

    # Skimming
    dialog.cob_skims_available.setCurrentText("free_flow_time")
    qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)
    dialog.cob_skims_available.setCurrentText("distance")
    qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)

    dialog.cob_vdf.setCurrentText("bpr")
    dialog.tbl_vdf_parameters.cellWidget(0, 2).setCurrentText("b")
    dialog.tbl_vdf_parameters.cellWidget(1, 2).setCurrentText("power")
    dialog.cob_capacity.setCurrentText("capacity")
    dialog.cob_ffttime.setCurrentText("free_flow_time")
    dialog.cb_choose_algorithm.setCurrentText("bfw")
    dialog.max_iter.setText("25")
    dialog.rel_gap.setText("0.001")

    qtbot.mouseClick(dialog.but_save_yaml, Qt.MouseButton.LeftButton)  # Save configs in YAML

    dialog.run()

    assert dialog.processing_results["OUTPUT_RESULT_NAME"] == test_name
    assert dialog.progressbar.value() == 100

    dialog.close()

    results = sf_project.project._results_database_path
    assert isfile(results)

    # Assert we have a non-null result and that results are actually stored in the file
    with sf_project.project.results_connection as conn:
        assert conn.execute(f"SELECT ROUND(SUM(PCE_tot), 4) FROM {test_name}").fetchone()[0] > 0

    pth = sf_project.project.project_base_path
    skims = pth / "matrices" / f"{test_name}_car.omx"
    assert isfile(skims)

    with omx.open_file(skims, "a") as omx_file:
        assert round(np.sum(np.nan_to_num(omx_file["free_flow_time_final"][:])), 4) > 0
        assert round(np.sum(np.nan_to_num(omx_file["free_flow_time_blended"][:])), 4) > 0
        assert round(np.sum(np.nan_to_num(omx_file["distance_final"][:])), 4) > 0
        assert round(np.sum(np.nan_to_num(omx_file["distance_blended"][:])), 4) > 0

    # Check if YAML was saved
    assert isfile(pth / "assignment_config.yml")


def test_multiclass(sf_project, qtbot, mocker):
    """Three classes assigned together each produce their own flow column and skim matrix."""
    mocker.patch(
        "qaequilibrae.modules.paths_procedures.traffic_assignment_dialog.TrafficAssignmentDialog._browse_yaml_path",
        return_value=f"{sf_project.project.project_base_path}/mc_config.yml",
    )

    dialog = TrafficAssignmentDialog(sf_project)

    test_name = f"TestTrafficAssignment_MC_{uuid4().hex[:6]}"
    dialog.output_scenario_name.setText(test_name)
    dialog.cob_matrices.setCurrentText("demand_mc")

    # Traffic class - Car
    dialog.tbl_core_list.selectRow(0)
    dialog.cob_mode_for_class.setCurrentIndex(0)
    dialog.ln_class_name.setText("car")
    dialog.pce_setter.setValue(1.0)
    dialog.chb_check_centroids.setChecked(False)
    qtbot.mouseClick(dialog.but_add_class, Qt.MouseButton.LeftButton)

    # Adds car skims
    dialog.cob_skims_available.setCurrentText("free_flow_time")
    dialog.cob_skim_class.setCurrentText("car")
    qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)
    dialog.cob_skims_available.setCurrentText("distance")
    dialog.cob_skim_class.setCurrentText("car")
    qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)

    # Traffic Class Trucks
    dialog.tbl_core_list.selectRow(2)
    dialog.cob_mode_for_class.setCurrentIndex(4)
    dialog.ln_class_name.setText("trucks")
    dialog.pce_setter.setValue(2.5)
    dialog.chb_check_centroids.setChecked(False)
    qtbot.mouseClick(dialog.but_add_class, Qt.MouseButton.LeftButton)

    # Adds truck skims
    dialog.cob_skims_available.setCurrentText("free_flow_time")
    dialog.cob_skim_class.setCurrentText("trucks")
    qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)
    dialog.cob_skims_available.setCurrentText("distance")
    dialog.cob_skim_class.setCurrentText("trucks")
    qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)

    # Traffic Class Motorcycle
    dialog.tbl_core_list.selectRow(1)
    dialog.cob_mode_for_class.setCurrentIndex(5)
    dialog.cob_mode_for_class.setCurrentText("motorcycle")
    dialog.pce_setter.setValue(0.2)
    dialog.chb_check_centroids.setChecked(False)
    qtbot.mouseClick(dialog.but_add_class, Qt.MouseButton.LeftButton)

    # Adds motorcycle skims
    dialog.cob_skims_available.setCurrentText("free_flow_time")
    dialog.cob_skim_class.setCurrentText("motorcycles")
    qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)
    dialog.cob_skims_available.setCurrentText("distance")
    dialog.cob_skim_class.setCurrentText("motorcycles")
    qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)

    # Assignment setup
    dialog.cob_vdf.setCurrentText("bpr")
    dialog.tbl_vdf_parameters.cellWidget(0, 1).setText("0.15")
    dialog.tbl_vdf_parameters.cellWidget(1, 1).setText("4.0")
    dialog.cob_capacity.setCurrentText("capacity")
    dialog.cob_ffttime.setCurrentText("free_flow_time")
    dialog.cb_choose_algorithm.setCurrentText("bfw")
    dialog.max_iter.setText("20")
    dialog.rel_gap.setText("0.001")

    qtbot.mouseClick(dialog.but_save_yaml, Qt.MouseButton.LeftButton)  # Save configs in YAML

    dialog.run()

    assert dialog.processing_results["OUTPUT_RESULT_NAME"] == test_name

    dialog.close()

    # Assert we have a non-null result and that results are actually stored in the file
    results = sf_project.project._results_database_path
    assert isfile(results)

    with sf_project.project.results_connection as conn:
        assert conn.execute(f"SELECT ROUND(SUM(PCE_tot), 4) FROM {test_name}").fetchone()[0] > 0
        assert conn.execute(f"SELECT ROUND(SUM(car_tot), 4) FROM {test_name}").fetchone()[0] > 0
        assert conn.execute(f"SELECT ROUND(SUM(motorcycles_tot), 4) FROM {test_name}").fetchone()[0] > 0
        assert conn.execute(f"SELECT ROUND(SUM(trucks_tot), 4) FROM {test_name}").fetchone()[0] > 0

    pth = dialog.project.project_base_path
    assert isfile(pth / "matrices" / f"{test_name}_car.omx")
    assert isfile(pth / "matrices" / f"{test_name}_motorcycles.omx")
    assert isfile(pth / "matrices" / f"{test_name}_trucks.omx")

    # Check if YAML was saved
    assert isfile(sf_project.project.project_base_path / "mc_config.yml")


def test_all_or_nothing(sf_project, qtbot):
    """All-or-nothing loads the whole matrix onto shortest paths, so the total matches the demand exactly."""
    dialog = TrafficAssignmentDialog(sf_project)

    test_name = f"TestTrafficAssignment_AON_{uuid4().hex[:6]}"
    dialog.output_scenario_name.setText(test_name)
    dialog.cob_matrices.setCurrentText("demand")

    dialog.tbl_core_list.selectRow(0)
    dialog.cob_mode_for_class.setCurrentIndex(0)
    dialog.ln_class_name.setText("car")
    dialog.pce_setter.setValue(1.0)
    dialog.chb_check_centroids.setChecked(False)
    qtbot.mouseClick(dialog.but_add_class, Qt.MouseButton.LeftButton)

    # Skimming
    dialog.cob_skims_available.setCurrentText("free_flow_time")
    qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)
    dialog.cob_skims_available.setCurrentText("distance")
    qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)

    dialog.cob_vdf.setCurrentText("bpr")
    dialog.tbl_vdf_parameters.cellWidget(0, 1).setText("0.15")
    dialog.tbl_vdf_parameters.cellWidget(1, 1).setText("4.0")
    dialog.cob_capacity.setCurrentText("capacity")
    dialog.cob_ffttime.setCurrentText("free_flow_time")
    dialog.cb_choose_algorithm.setCurrentText("all-or-nothing")

    dialog.run()

    assert dialog.processing_results["OUTPUT_RESULT_NAME"] == test_name

    dialog.close()

    results = sf_project.project._results_database_path
    assert isfile(results)

    # Assert we have a non-null result and that results are actually stored in the file
    with sf_project.project.results_connection as conn:
        assert conn.execute(f"SELECT ROUND(SUM(car_tot), 4) FROM {test_name}").fetchone()[0] == 885_300.0

    pth = dialog.project.project_base_path
    skims = pth / "matrices" / f"{test_name}_car.omx"
    assert isfile(skims)


def test_select_link_analysis(sf_project, qtbot, mocker):
    """A select link query writes both its own matrix and its own results table."""
    mocker.patch(
        "qaequilibrae.modules.paths_procedures.traffic_assignment_dialog.TrafficAssignmentDialog._browse_yaml_path",
        return_value=f"{sf_project.project.project_base_path}/sl_config.yml",
    )
    dialog = TrafficAssignmentDialog(sf_project)

    test_name = f"TestTrafficAssignment_SLA_{uuid4().hex[:6]}"
    dialog.output_scenario_name.setText(test_name)
    dialog.cob_matrices.setCurrentText("demand")

    # Traffic classes
    dialog.tbl_core_list.selectRow(0)
    dialog.cob_mode_for_class.setCurrentIndex(0)
    dialog.ln_class_name.setText("car")
    dialog.pce_setter.setValue(1.0)
    dialog.chb_check_centroids.setChecked(False)
    qtbot.mouseClick(dialog.but_add_class, Qt.MouseButton.LeftButton)

    # Skimming
    dialog.cob_skims_available.setCurrentText("free_flow_time")
    qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)
    dialog.cob_skims_available.setCurrentText("distance")
    qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)

    # Select link
    dialog.do_select_link.setChecked(True)
    dialog.input_qry_name.setText("Leaving from 1")
    dialog.input_link_id.setText("1")
    qtbot.mouseClick(dialog.but_add_query, Qt.MouseButton.LeftButton)
    dialog.input_link_id.setText("2")
    qtbot.mouseClick(dialog.but_add_query, Qt.MouseButton.LeftButton)
    qtbot.mouseClick(dialog.but_build_query, Qt.MouseButton.LeftButton)
    dialog.sl_mat_name.setText("select_link_analysis")

    # Assignment
    dialog.cob_vdf.setCurrentText("bpr")
    dialog.tbl_vdf_parameters.cellWidget(0, 1).setText("0.15")
    dialog.tbl_vdf_parameters.cellWidget(1, 1).setText("4.0")
    dialog.cob_capacity.setCurrentText("capacity")
    dialog.cob_ffttime.setCurrentText("free_flow_time")
    dialog.cb_choose_algorithm.setCurrentText("bfw")
    dialog.max_iter.setText("25")
    dialog.rel_gap.setText("0.001")

    qtbot.mouseClick(dialog.but_save_yaml, Qt.MouseButton.LeftButton)  # Save configs in YAML

    dialog.run()

    matrices = dialog.project.matrices
    assert matrices.file_exists("select_link_analysis.omx")

    with dialog.project.results_connection as conn:
        results = [x[0] for x in conn.execute("SELECT name FROM sqlite_master WHERE type ='table'").fetchall()]
    assert "select_link_analysis" in results

    # Check if YAML was saved
    assert isfile(sf_project.project.project_base_path / "sl_config.yml")


def test_link_removal(sf_project, qtbot):
    """Links selected on the layer are excluded from the graph, so they carry no flow."""
    links = [9, 10, 11, 13, 23, 25, 26, 27, 28, 31, 32, 34, 40, 41, 43, 44]
    layer = sf_project.layers["links"][0]
    layer.select([f.id() for f in layer.getFeatures() if f["link_id"] in links])

    dialog = TrafficAssignmentDialog(sf_project)

    test_name = "TestTrafficAssignment_LinkRemoval"
    dialog.output_scenario_name.setText(test_name)
    dialog.cob_matrices.setCurrentText("demand")

    dialog.tbl_core_list.selectRow(0)
    dialog.cob_mode_for_class.setCurrentIndex(0)
    dialog.ln_class_name.setText("car")
    dialog.pce_setter.setValue(1.0)
    dialog.chb_check_centroids.setChecked(False)
    dialog.chb_chosen_links.setChecked(True)
    qtbot.mouseClick(dialog.but_add_class, Qt.MouseButton.LeftButton)

    # Skimming
    dialog.cob_skims_available.setCurrentText("free_flow_time")
    qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)
    dialog.cob_skims_available.setCurrentText("distance")
    qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)

    dialog.cob_vdf.setCurrentText("bpr")
    dialog.tbl_vdf_parameters.cellWidget(0, 1).setText("0.15")
    dialog.tbl_vdf_parameters.cellWidget(1, 1).setText("4.0")
    dialog.cob_capacity.setCurrentText("capacity")
    dialog.cob_ffttime.setCurrentText("free_flow_time")
    dialog.cb_choose_algorithm.setCurrentText("bfw")
    dialog.max_iter.setText("25")
    dialog.rel_gap.setText("0.001")

    dialog.run()

    assert dialog.processing_results["OUTPUT_RESULT_NAME"] == test_name

    dialog.close()

    project = sf_project.project
    matrices = project.matrices
    assert matrices.file_exists(f"{test_name}_car.omx")

    with project.results_connection as conn:
        results = pd.read_sql(f"Select link_id, PCE_tot from {test_name}", conn).set_index("link_id")

    for idx, row in results.iterrows():
        if idx in links:
            assert row["PCE_tot"] == 0
        else:
            assert row["PCE_tot"] > 0


def test_single_class_from_yaml(sf_project, qtbot, mocker):
    """A single-class assignment configured entirely from a YAML file produces the same outputs."""
    mocker.patch(
        "qaequilibrae.modules.paths_procedures.traffic_assignment_dialog.TrafficAssignmentDialog._browse_yaml_path",
        return_value=get_test_data_path("SiouxFalls_project", "assignment_config.yml"),
    )

    dialog = TrafficAssignmentDialog(sf_project)
    qtbot.mouseClick(dialog.but_load_yaml, Qt.MouseButton.LeftButton)

    dialog.run()
    dialog.close()

    assert isfile(sf_project.project._results_database_path)

    # Assert we have a non-null result and that results are actually stored in the file
    with sf_project.project.results_connection as conn:
        assert conn.execute("SELECT ROUND(SUM(PCE_tot), 4) FROM result_test_from_yaml").fetchone()[0] > 0

    pth = sf_project.project.project_base_path
    skims = pth / "matrices" / "result_test_from_yaml_car.omx"
    assert isfile(skims)

    with omx.open_file(skims) as mtx:
        assert set(mtx.list_matrices()) == {"free_flow_time_final", "distance_blended"}
        assert round(np.sum(np.nan_to_num(mtx["free_flow_time_final"][:])), 4) > 0
        assert round(np.sum(np.nan_to_num(mtx["distance_blended"][:])), 4) > 0


def test_multi_class_from_yaml(sf_project, qtbot, mocker):
    """A multi-class YAML config restores every class, including a VDF named in the wrong case."""
    mocker.patch(
        "qaequilibrae.modules.paths_procedures.traffic_assignment_dialog.TrafficAssignmentDialog._browse_yaml_path",
        return_value=get_test_data_path("SiouxFalls_project", "mc_config.yml"),
    )

    dialog = TrafficAssignmentDialog(sf_project)
    qtbot.mouseClick(dialog.but_load_yaml, Qt.MouseButton.LeftButton)

    # The config asks for BPR2, and the combo entries are lower case
    assert dialog.cob_vdf.currentText() == "bpr2"

    dialog.run()
    dialog.close()

    # Assert we have a non-null result and that results are actually stored in the file
    assert isfile(sf_project.project._results_database_path)

    with sf_project.project.results_connection as conn:
        assert conn.execute("SELECT ROUND(SUM(PCE_tot), 4) FROM result_test_from_yaml").fetchone()[0] > 0
        assert conn.execute("SELECT ROUND(SUM(car_tot), 4) FROM result_test_from_yaml").fetchone()[0] > 0
        assert conn.execute("SELECT ROUND(SUM(motorcycle_tot), 4) FROM result_test_from_yaml").fetchone()[0] > 0

    pth = sf_project.project.project_base_path
    assert isfile(pth / "matrices" / "result_test_from_yaml_car.omx")
    assert isfile(pth / "matrices" / "result_test_from_yaml_motorcycle.omx")


def test_fixed_cost_from_yaml(sf_project, qtbot, mocker):
    """A fixed cost belongs to the class that declares it, and is not inherited by the next one."""
    mocker.patch(
        "qaequilibrae.modules.paths_procedures.traffic_assignment_dialog.TrafficAssignmentDialog._browse_yaml_path",
        return_value=get_test_data_path("SiouxFalls_project", "fixed_cost_config.yml"),
    )

    dialog = TrafficAssignmentDialog(sf_project)
    qtbot.mouseClick(dialog.but_load_yaml, Qt.MouseButton.LeftButton)

    # The config gives a fixed cost to the car class only
    assert dialog.cob_fixed_cost.currentText() == "toll"
    assert dialog.vot_setter.value() == 2.5
    assert dialog.traffic_classes["car"].fixed_cost_field == "toll"
    assert dialog.traffic_classes["car"].vot == 2.5

    # ... so the class loaded after it must not inherit one
    assert not dialog.chb_fixed_cost.isChecked()
    assert dialog.traffic_classes["motorcycle"].fixed_cost_field is None

    # And that distinction has to survive a round trip through the exporter
    saved_yaml = f"{sf_project.project.project_base_path}/fixed_cost_config.yml"
    mocker.patch(
        "qaequilibrae.modules.paths_procedures.traffic_assignment_dialog.TrafficAssignmentDialog._browse_yaml_path",
        return_value=saved_yaml,
    )
    qtbot.mouseClick(dialog.but_save_yaml, Qt.MouseButton.LeftButton)

    with open(saved_yaml, "r") as f:
        saved = yaml.safe_load(f)

    saved_classes = {name: config for tc in saved["traffic_classes"] for name, config in tc.items()}
    assert saved_classes["car"]["fixed_cost"] == "toll"
    assert saved_classes["car"]["vot"] == 2.5
    assert "fixed_cost" not in saved_classes["motorcycle"]

    dialog.run()
    dialog.close()

    assert isfile(sf_project.project._results_database_path)

    with sf_project.project.results_connection as conn:
        assert conn.execute("SELECT ROUND(SUM(PCE_tot), 4) FROM result_fixed_cost_from_yaml").fetchone()[0] > 0


def test_mixed_case_from_yaml(sf_project, qtbot, mocker):
    """Every option a config names in a different case still resolves to the project's own spelling."""
    mocker.patch(
        "qaequilibrae.modules.paths_procedures.traffic_assignment_dialog.TrafficAssignmentDialog._browse_yaml_path",
        return_value=get_test_data_path("SiouxFalls_project", "mixed_case_config.yml"),
    )

    dialog = TrafficAssignmentDialog(sf_project)
    qtbot.mouseClick(dialog.but_load_yaml, Qt.MouseButton.LeftButton)

    # Every option the config names in a different case still resolves to the project's own spelling
    assert dialog.cob_matrices.currentText() == "demand"
    assert dialog.cob_fixed_cost.currentText() == "toll"
    assert dialog.cb_choose_algorithm.currentText() == "bfw"
    assert dialog.cob_capacity.currentText() == "capacity"
    assert dialog.cob_ffttime.currentText() == "free_flow_time"
    assert dialog.cob_vdf.currentText() == "bpr"
    assert dialog.tbl_vdf_parameters.cellWidget(0, 2).currentText() == "b"
    assert dialog.tbl_vdf_parameters.cellWidget(1, 2).currentText() == "power"

    dialog.run()
    dialog.close()

    with sf_project.project.results_connection as conn:
        assert conn.execute("SELECT ROUND(SUM(PCE_tot), 4) FROM result_mixed_case_from_yaml").fetchone()[0] > 0


@pytest.mark.parametrize(
    "section, key",
    [
        ("traffic_class", "matrix_name"),
        ("traffic_class", "fixed_cost"),
        ("assignment", "algorithm"),
        ("assignment", "capacity_field"),
        ("assignment", "time_field"),
        ("assignment", "vdf"),
        ("assignment", "alpha"),
    ],
)
def test_config_with_unavailable_option(sf_project, mocker, section, key):
    """A config asking for an option the project does not have is refused, naming the option."""
    with open(get_test_data_path("SiouxFalls_project", "mixed_case_config.yml"), "r") as f:
        config = yaml.safe_load(f)

    target = config["traffic_classes"][0]["car"] if section == "traffic_class" else config["assignment"]
    target[key] = "not_an_option"

    config_path = f"{sf_project.project.project_base_path}/invalid_config.yml"
    with open(config_path, "w") as f:
        yaml.dump(config, f)

    mocker.patch(
        "qaequilibrae.modules.paths_procedures.traffic_assignment_dialog.TrafficAssignmentDialog._browse_yaml_path",
        return_value=config_path,
    )

    dialog = TrafficAssignmentDialog(sf_project)

    # Loaded directly instead of through the button: an exception crossing a Qt slot never makes it
    # back here, and refusing the config is the whole point of this test
    with pytest.raises(ValueError, match="'not_an_option' is not an available"):
        dialog._load_configs()

    dialog.close()


def test_select_links_from_yaml(sf_project, qtbot, mocker):
    """A select link analysis configured from YAML writes its matrix and results table."""
    mocker.patch(
        "qaequilibrae.modules.paths_procedures.traffic_assignment_dialog.TrafficAssignmentDialog._browse_yaml_path",
        return_value=get_test_data_path("SiouxFalls_project", "sl_config.yml"),
    )

    dialog = TrafficAssignmentDialog(sf_project)
    qtbot.mouseClick(dialog.but_load_yaml, Qt.MouseButton.LeftButton)

    dialog.run()

    matrices = dialog.project.matrices
    assert matrices.file_exists("select_link_analysis_from_yaml.omx")

    with sf_project.project.results_connection as conn:
        results = [x[0] for x in conn.execute("SELECT name FROM sqlite_master WHERE type ='table'").fetchall()]
        assert "select_link_analysis_from_yaml" in results


def _configure_single_class(dialog, qtbot):
    dialog.output_scenario_name.setText(f"TestTrafficAssignment_Stale_{uuid4().hex[:6]}")
    dialog.cob_matrices.setCurrentText("demand")

    dialog.tbl_core_list.selectRow(0)
    dialog.cob_mode_for_class.setCurrentIndex(0)
    dialog.ln_class_name.setText("car")
    dialog.pce_setter.setValue(1.0)
    dialog.chb_check_centroids.setChecked(False)
    qtbot.mouseClick(dialog.but_add_class, Qt.MouseButton.LeftButton)

    dialog.cob_vdf.setCurrentText("bpr")
    dialog.tbl_vdf_parameters.cellWidget(0, 1).setText("0.15")
    dialog.tbl_vdf_parameters.cellWidget(1, 1).setText("4.0")
    dialog.cob_capacity.setCurrentText("capacity")
    dialog.cob_ffttime.setCurrentText("free_flow_time")
    dialog.cb_choose_algorithm.setCurrentText("all-or-nothing")


def test_network_fix_is_picked_up_when_dialog_reopens(sf_project, qtbot):
    """An assignment that failed on bad link data must succeed once the data is fixed.

    Graphs are cached in the project and outlive the dialog, so a stale one used to make
    the very same assignment fail on every reopen until the project itself was closed.
    """
    project = sf_project.project

    with project.db_connection as conn:
        conn.execute("UPDATE links SET capacity_ab = NULL WHERE link_id = 1")

    dialog = TrafficAssignmentDialog(sf_project)
    _configure_single_class(dialog, qtbot)

    dialog.run()
    assert "Field capacity must contain positive finite values" in dialog.error
    assert not dialog.worker_thread.isRunning()
    assert dialog.processing_results is None

    dialog.close()

    # The user fixes the network and opens the dialog again, without closing the project
    with project.db_connection as conn:
        conn.execute("UPDATE links SET capacity_ab = 1000 WHERE link_id = 1")

    dialog = TrafficAssignmentDialog(sf_project)
    _configure_single_class(dialog, qtbot)

    dialog.run()
    assert dialog.processing_results is not None, dialog.error

    dialog.close()


def test_single_class_from_python(sf_project, qtbot, mocker):
    """The exported Python file reproduces the assignment when run through the project's run module."""
    mocker.patch(
        "qaequilibrae.modules.paths_procedures.traffic_assignment_dialog.TrafficAssignmentDialog._browse_python_path",
        return_value=f"{sf_project.project.project_base_path}/run/traffic_assignment.py",
    )

    dialog = TrafficAssignmentDialog(sf_project)

    test_name = f"TestTrafficAssignment_SC_{uuid4().hex[:6]}"
    dialog.output_scenario_name.setText(test_name)
    dialog.cob_matrices.setCurrentText("demand")

    dialog.tbl_core_list.selectRow(0)
    dialog.cob_mode_for_class.setCurrentIndex(0)
    dialog.ln_class_name.setText("car")
    dialog.pce_setter.setValue(1.0)
    dialog.chb_check_centroids.setChecked(False)
    qtbot.mouseClick(dialog.but_add_class, Qt.MouseButton.LeftButton)

    # Skimming
    dialog.cob_skims_available.setCurrentText("free_flow_time")
    qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)
    dialog.cob_skims_available.setCurrentText("distance")
    qtbot.mouseClick(dialog.but_add_skim, Qt.MouseButton.LeftButton)

    dialog.cob_vdf.setCurrentText("bpr")
    dialog.tbl_vdf_parameters.cellWidget(0, 2).setCurrentText("b")
    dialog.tbl_vdf_parameters.cellWidget(1, 2).setCurrentText("power")
    dialog.cob_capacity.setCurrentText("capacity")
    dialog.cob_ffttime.setCurrentText("free_flow_time")
    dialog.cb_choose_algorithm.setCurrentText("bfw")
    dialog.max_iter.setText("25")
    dialog.rel_gap.setText("0.001")

    dialog.traffic_classes["car"] = replace(dialog.traffic_classes["car"], fixed_cost_field="toll", vot=2.5)
    dialog.class_excluded_links["car"] = [1]
    qtbot.mouseClick(dialog.but_save_python, Qt.MouseButton.LeftButton)  # Save configs in Python file

    dialog.close()

    project = sf_project.project
    from qaequilibrae.modules.processing_provider.traffic_assignment_procedures import traffic_assignment as operation

    configure = mocker.spy(operation, "_build_assignment")
    project.run["run_assignment"]()
    assignment = configure.spy_return
    assert configure.call_args.args[1]["assignment"]["max_iter"] == 25
    assert assignment.classes[0].fixed_cost_field == "toll"
    assert assignment.classes[0].vot == 2.5
    with project.results_connection as connection:
        assert connection.execute(f'SELECT car_tot FROM "{test_name}" WHERE link_id=1').fetchone()[0] == 0

    assert isfile(sf_project.project._results_database_path)

    # Assert we have a non-null result and that results are actually stored in the file
    with sf_project.project.results_connection as conn:
        assert conn.execute(f"SELECT ROUND(SUM(PCE_tot), 4) FROM {test_name}").fetchone()[0] > 0

    skims = sf_project.project.project_base_path / "matrices" / f"{test_name}_car.omx"
    assert isfile(skims)

    with omx.open_file(skims, "a") as omx_file:
        assert round(np.sum(np.nan_to_num(omx_file["free_flow_time_final"][:])), 4) > 0
        assert round(np.sum(np.nan_to_num(omx_file["free_flow_time_blended"][:])), 4) > 0
        assert round(np.sum(np.nan_to_num(omx_file["distance_final"][:])), 4) > 0
        assert round(np.sum(np.nan_to_num(omx_file["distance_blended"][:])), 4) > 0


def add_class(dialog, qtbot, matrix, rows, name, mode_index=0):
    """Fills the class form and clicks Add."""
    dialog.cob_matrices.setCurrentText(matrix)
    table = dialog.tbl_core_list
    table.clearSelection()
    flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
    for row in rows:
        table.selectionModel().select(table.model().index(row, 0), flags)
    dialog.cob_mode_for_class.setCurrentIndex(mode_index)
    dialog.ln_class_name.setText(name)
    dialog.pce_setter.setValue(1.0)
    dialog.chb_check_centroids.setChecked(False)
    qtbot.mouseClick(dialog.but_add_class, Qt.MouseButton.LeftButton)


def test_classes_reading_cores_of_the_same_name(sf_project, qtbot):
    """Both SiouxFalls demand matrices carry a core called `matrix`, which used to collide at save time."""
    dialog = TrafficAssignmentDialog(sf_project)

    add_class(dialog, qtbot, "demand", [0], "car")
    add_class(dialog, qtbot, "demand", [0], "van", mode_index=4)

    assert dialog.class_cores == {"car": ["matrix"], "van": ["matrix"]}, "the cores picked are not remembered"
    dialog.output_scenario_name.setText(f"TestSameCore_{uuid4().hex[:6]}")
    assert {cls.name: list(cls.demand) for cls in build_assignment(dialog).classes} == {"car": ["car"], "van": ["van"]}

    dialog.close()


def test_a_class_reading_several_cores_prefixes_them(sf_project, qtbot):
    """A class reading several cores keeps each core name behind the class name."""
    dialog = TrafficAssignmentDialog(sf_project)

    add_class(dialog, qtbot, "demand_mc", [0, 1], "car")

    assert dialog.class_cores["car"] == ["car", "motorcycle"]
    dialog.output_scenario_name.setText("multiple_cores")
    assert list(build_assignment(dialog).classes[0].demand) == ["car_car", "car_motorcycle"]

    dialog.close()


@pytest.mark.parametrize("second_name", ["car", "CAR", "  car  ", "   "])
def test_class_name_reused_or_empty_is_refused(sf_project, qtbot, second_name):
    """The class names the result columns, so it must be present and unique down to a fold."""
    dialog = TrafficAssignmentDialog(sf_project)

    add_class(dialog, qtbot, "demand", [0], "car")
    first = dialog.traffic_classes["car"]

    add_class(dialog, qtbot, "demand", [0], second_name, mode_index=4)

    assert list(dialog.traffic_classes) == ["car"]
    assert dialog.class_cores["car"] == ["matrix"]
    assert dialog.traffic_classes["car"] is first, "the second class overwrote the first"

    dialog.close()


def test_class_name_is_stripped(sf_project, qtbot):
    """Blanks around the name would follow it into the result column names"""
    dialog = TrafficAssignmentDialog(sf_project)

    add_class(dialog, qtbot, "demand", [0], "  car  ")

    assert list(dialog.traffic_classes) == ["car"]
    assert dialog.class_cores["car"] == ["matrix"]

    dialog.close()


@pytest.mark.parametrize("colliding_name", ["car_car", "Car_Car"])
def test_check_data_catches_result_fields_that_meet_in_the_middle(sf_project, qtbot, colliding_name):
    """Unique class names are not enough: two prefixed names can still land on the same string."""
    dialog = TrafficAssignmentDialog(sf_project)

    add_class(dialog, qtbot, "demand_mc", [0, 1], "car")
    add_class(dialog, qtbot, "demand_mc", [0], colliding_name, mode_index=4)

    dialog.output_scenario_name.setText(f"TestCollision_{uuid4().hex[:6]}")

    assert not dialog.check_data()
    assert colliding_name in dialog.error

    dialog.close()


def test_yaml_carries_the_core_the_matrix_knows(sf_project, qtbot, mocker):
    """The class relabels its view, so the config has to record the core the user actually picked."""
    saved_yaml = f"{sf_project.project.project_base_path}/same_core_config.yml"
    mocker.patch(
        "qaequilibrae.modules.paths_procedures.traffic_assignment_dialog.TrafficAssignmentDialog._browse_yaml_path",
        return_value=saved_yaml,
    )

    dialog = TrafficAssignmentDialog(sf_project)

    add_class(dialog, qtbot, "demand", [0], "car")
    add_class(dialog, qtbot, "demand", [0], "van", mode_index=4)
    add_class(dialog, qtbot, "demand_mc", [0, 1], "multi", mode_index=4)

    dialog.output_scenario_name.setText("result_same_core")
    dialog.cob_vdf.setCurrentText("bpr")
    dialog.tbl_vdf_parameters.cellWidget(0, 1).setText("0.15")
    dialog.tbl_vdf_parameters.cellWidget(1, 1).setText("4.0")
    dialog.cob_capacity.setCurrentText("capacity")
    dialog.cob_ffttime.setCurrentText("free_flow_time")

    qtbot.mouseClick(dialog.but_save_yaml, Qt.MouseButton.LeftButton)
    dialog.close()

    with open(saved_yaml, "r") as f:
        saved = yaml.safe_load(f)

    configs = {name: cfg for entry in saved["traffic_classes"] for name, cfg in entry.items()}
    cores = {name: cfg["matrix_core"] for name, cfg in configs.items() if name != "multi"}
    assert cores == {"car": "matrix", "van": "matrix"}
    assert configs["multi"]["matrix_cores"] == ["car", "motorcycle"]

    # Which is the half that matters: the config has to be loadable again
    reopened = TrafficAssignmentDialog(sf_project)
    qtbot.mouseClick(reopened.but_load_yaml, Qt.MouseButton.LeftButton)

    assert reopened.class_cores == {"car": ["matrix"], "van": ["matrix"], "multi": ["car", "motorcycle"]}
    assert reopened.traffic_classes["van"].matrix_name == "demand"

    reopened.close()
