import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import openmatrix as omx
import pytest
from aequilibrae.context import get_active_project
from aequilibrae.examples import create_example
from qgis.core import (
    QgsApplication,
    QgsProcessingContext,
    QgsProcessingFeedback,
    QgsProcessingException,
    QgsProcessingModelAlgorithm,
    QgsProcessingModelChildAlgorithm,
    QgsProcessingModelChildParameterSource,
    QgsProcessingModelOutput,
)

from qaequilibrae.modules.processing_provider.traffic_assignment_procedures.traffic_assignment import (
    RunTrafficAssignment,
)
from qaequilibrae.modules.processing_provider.project_algorithm import ProjectAlgorithm
from qaequilibrae.modules.processing_provider.traffic_assignment_procedures import traffic_assignment as operation


@pytest.fixture
def sf_project(tmp_path):
    with create_example(tmp_path / "model") as project:
        yield SimpleNamespace(project=project)


def test_traffic_assignment_runs_from_processing_parameters(tmp_path):
    project_path = tmp_path / "model"
    with create_example(project_path):
        pass

    algorithm = RunTrafficAssignment()
    algorithm.initAlgorithm()
    context = QgsProcessingContext()
    feedback = QgsProcessingFeedback()
    result, succeeded = algorithm.run(
        {
            ProjectAlgorithm.PROJECT_FOLDER: str(project_path),
            RunTrafficAssignment.TRAFFIC_CLASSES: [
                "car",
                "demand",
                "matrix",
                "c",
                1.0,
                False,
                "",
                "",
                "",
            ],
            RunTrafficAssignment.ALGORITHM: "bfw",
            RunTrafficAssignment.MAX_ITERATIONS: 5,
            RunTrafficAssignment.RELATIVE_GAP: 0.001,
            RunTrafficAssignment.VDF: "bpr",
            RunTrafficAssignment.ALPHA: 0.15,
            RunTrafficAssignment.BETA: 4.0,
            RunTrafficAssignment.CAPACITY_FIELD: "capacity",
            RunTrafficAssignment.TIME_FIELD: "free_flow_time",
            RunTrafficAssignment.RESULT_NAME: "processing_assignment",
        },
        context,
        feedback,
    )

    assert succeeded, feedback.textLog()
    assert result[RunTrafficAssignment.OUTPUT_RESULT_NAME] == "processing_assignment"
    assert "Saved traffic-assignment results" in feedback.textLog()


def _parameters(project):
    return {
        RunTrafficAssignment.PROJECT_FOLDER: str(project.project_base_path),
        RunTrafficAssignment.TRAFFIC_CLASSES: ["car", "demand", "matrix", "c", 1.0, False, "", "", ""],
        RunTrafficAssignment.MAX_ITERATIONS: 3,
        RunTrafficAssignment.RESULT_NAME: "processing_assignment",
    }


def _run(parameters):
    algorithm = RunTrafficAssignment()
    algorithm.initAlgorithm()
    feedback = QgsProcessingFeedback()
    outputs, ok = algorithm.run(parameters, QgsProcessingContext(), feedback)
    assert ok, feedback.textLog()
    return outputs


def test_assignment_dialog_builds_processing_parameters(sf_project, qtbot):
    from qaequilibrae.modules.paths_procedures.traffic_assignment_dialog import TrafficAssignmentDialog

    project = sf_project.project
    menu = SimpleNamespace(
        project=project, iface=None, block_change_scenario=lambda: None, allow_change_scenario=lambda: None
    )
    dialog = TrafficAssignmentDialog(menu)
    qtbot.addWidget(dialog)
    dialog.cob_mode_for_class.setCurrentText("car (c)")
    dialog.cob_matrices.setCurrentText("demand.omx")
    dialog.tbl_core_list.selectRow(0)
    dialog._create_traffic_class()
    dialog.cob_capacity.setCurrentText("capacity")
    dialog.cob_ffttime.setCurrentText("free_flow_time")
    dialog.output_scenario_name.setText("dialog_assignment")
    dialog.max_iter.setText("3")
    dialog.tbl_vdf_parameters.cellWidget(0, 1).setText("0.15")
    dialog.tbl_vdf_parameters.cellWidget(1, 1).setText("4")
    assert dialog.check_data(), dialog.error

    outputs = operation.run_traffic_assignment(dialog.processing_parameters(), project=project)
    assert outputs[RunTrafficAssignment.OUTPUT_RESULT_NAME] == "dialog_assignment"


def test_traffic_classes_from_project(sf_project):
    classes = operation.traffic_classes_from_project(sf_project.project)
    by_name = {name: options for item in classes for name, options in item.items()}
    assert by_name
    for options in by_name.values():
        assert options["matrix_name"]
        assert options["matrix_cores"]
        assert options["network_mode"]
        assert options["pce"] > 0
    # Core names that match the mode name, including a singular core for a plural mode
    assert by_name["car"]["network_mode"] == "c"
    assert by_name["motorcycle"]["network_mode"] == "M"
    assert by_name["trucks"]["network_mode"] == "T"


def test_assignment_writes_flows_layer(sf_project):
    parameters = _parameters(sf_project.project)
    parameters[RunTrafficAssignment.OUTPUT_FLOWS] = "TEMPORARY_OUTPUT"
    algorithm = RunTrafficAssignment()
    algorithm.initAlgorithm()
    context = QgsProcessingContext()
    feedback = QgsProcessingFeedback()
    outputs, ok = algorithm.run(parameters, context, feedback)
    assert ok, feedback.textLog()

    layer = context.takeResultLayer(outputs[RunTrafficAssignment.OUTPUT_FLOWS])
    assert layer is not None
    assert layer.featureCount() > 0
    names = {field.name() for field in layer.fields()}
    assert "link_id" in names
    assert "car_tot" in names
    assert "PCE_tot" in names
    assert all(not feature.geometry().isEmpty() for feature in layer.getFeatures())


def test_assignment_reports_progress(sf_project):
    algorithm = RunTrafficAssignment()
    algorithm.initAlgorithm()
    feedback = QgsProcessingFeedback()
    seen = []
    feedback.progressChanged.connect(seen.append)
    _, ok = algorithm.run(_parameters(sf_project.project), QgsProcessingContext(), feedback)
    assert ok, feedback.textLog()
    assert seen
    assert seen[-1] == 100
    assert seen == sorted(seen)


@pytest.mark.parametrize("save_matrix,save_flows", [(True, True), (True, False), (False, True), (False, False)])
def test_select_link_outputs_and_skim_choices(sf_project, save_matrix, save_flows):
    project = sf_project.project
    parameters = _parameters(project)
    parameters[RunTrafficAssignment.TRAFFIC_CLASSES][-1] = "free_flow_time:final,distance:blended"
    parameters.update(
        {
            RunTrafficAssignment.SELECT_LINKS: ["bridge", "1", "AB", "bridge", "2", "AB"],
            RunTrafficAssignment.SAVE_SELECT_LINK_MATRICES: save_matrix,
            RunTrafficAssignment.SAVE_SELECT_LINK_FLOWS: save_flows,
        }
    )
    outputs = _run(parameters)
    assert get_active_project() is project
    assert Path(outputs[RunTrafficAssignment.OUTPUT_DATABASE]).is_file()
    assert Path(outputs[RunTrafficAssignment.OUTPUT_MATRIX_FOLDER]).is_dir()
    skim_paths = json.loads(outputs[RunTrafficAssignment.OUTPUT_SKIMS])
    assert len(skim_paths) == 1
    with omx.open_file(skim_paths[0]) as matrix:
        assert set(matrix.list_matrices()) == {"free_flow_time_final", "distance_blended"}
        assert np.nansum(matrix["distance_blended"][:]) > 0
    matrix_path = outputs[RunTrafficAssignment.OUTPUT_SELECT_LINK_MATRIX]
    if save_matrix:
        with omx.open_file(matrix_path) as matrix:
            assert matrix.list_matrices() == ["bridge_car"]
            assert np.nansum(matrix["bridge_car"][:]) > 0
    else:
        assert matrix_path == ""
        assert not (project.project_base_path / "matrices/processing_assignment_sl.omx").exists()
    flow_table = outputs[RunTrafficAssignment.OUTPUT_SELECT_LINK_FLOWS]
    with project.results_connection as connection:
        exists = connection.execute("SELECT 1 FROM sqlite_master WHERE name='processing_assignment_sl'").fetchone()
        assert bool(exists) == save_flows
        if save_flows:
            assert flow_table == "processing_assignment_sl"
            assert connection.execute(f'SELECT COUNT(*) FROM "{flow_table}"').fetchone()[0] > 0
        else:
            assert flow_table == ""


def test_multicore_select_link_preserves_each_demand_core(sf_project):
    parameters = _parameters(sf_project.project)
    parameters[RunTrafficAssignment.TRAFFIC_CLASSES] = [
        "car",
        "demand_mc",
        "car,motorcycle",
        "c",
        1.0,
        False,
        "",
        "",
        "distance",
    ]
    parameters[RunTrafficAssignment.SELECT_LINKS] = ["bridge", "1", "AB"]
    outputs = _run(parameters)
    with omx.open_file(outputs[RunTrafficAssignment.OUTPUT_SELECT_LINK_MATRIX]) as matrix:
        assert set(matrix.list_matrices()) == {"bridge_car_car", "bridge_car_motorcycle"}
        car = matrix["bridge_car_car"][:]
        motorcycle = matrix["bridge_car_motorcycle"][:]
        assert car.sum() > 0
        assert motorcycle.sum() > 0
        assert not np.allclose(car, motorcycle)


@pytest.mark.parametrize("failure", ["setup", "save"])
def test_failure_preserves_borrowed_project(sf_project, mocker, failure):
    project = sf_project.project
    parameters = _parameters(project)
    if failure == "setup":
        parameters[RunTrafficAssignment.TRAFFIC_CLASSES][2] = "missing_core"
    else:
        mocker.patch("aequilibrae.traffic.TrafficAssignment.save_results", side_effect=OSError("disk full"))
    with pytest.raises(QgsProcessingException):
        operation.run_traffic_assignment(parameters, project=project)
    assert get_active_project() is project
    with project.db_connection as connection:
        assert connection.execute("SELECT COUNT(*) FROM links").fetchone()[0] > 0


def test_matrix_read_failure_is_reported(sf_project, mocker):
    project = sf_project.project
    read = mocker.patch.object(project.matrices, "get_matrix", side_effect=OSError("cannot read matrix"))
    with pytest.raises(QgsProcessingException, match="cannot read matrix"):
        operation.run_traffic_assignment(_parameters(project), project=project)
    read.assert_called_once_with("demand.omx", subset=["matrix"], sparse=False)


def test_existing_output_is_rejected_before_execution(sf_project, mocker):
    parameters = _parameters(sf_project.project)
    outputs = _run(parameters)
    execute = mocker.patch("aequilibrae.traffic.TrafficAssignment.execute")
    with pytest.raises(QgsProcessingException, match="already exists"):
        operation.run_traffic_assignment(parameters, project=sf_project.project)
    execute.assert_not_called()
    assert Path(outputs[RunTrafficAssignment.OUTPUT_DATABASE]).is_file()


def test_cancel_after_computation_does_not_save(sf_project, mocker):
    feedback = QgsProcessingFeedback()
    mocker.patch("aequilibrae.traffic.TrafficAssignment.execute", side_effect=lambda **_: feedback.cancel())
    save = mocker.patch("aequilibrae.traffic.TrafficAssignment.save_results")
    with pytest.raises(QgsProcessingException, match="canceled"):
        operation.run_traffic_assignment(_parameters(sf_project.project), project=sf_project.project, feedback=feedback)
    save.assert_not_called()


def test_generated_result_field_collisions_are_rejected(sf_project):
    parameters = _parameters(sf_project.project)
    parameters[RunTrafficAssignment.TRAFFIC_CLASSES] = [
        "car",
        "demand_mc",
        "car,motorcycle",
        "c",
        1,
        False,
        "",
        "",
        "",
        "CAR_CAR",
        "demand",
        "matrix",
        "c",
        1,
        False,
        "",
        "",
        "",
    ]
    with pytest.raises(QgsProcessingException, match="Repeated result field"):
        operation.run_traffic_assignment(parameters, project=sf_project.project)


def test_link_exclusion_applies_only_to_the_named_class(sf_project):
    project = sf_project.project
    parameters = _parameters(project)
    other_class = parameters[RunTrafficAssignment.TRAFFIC_CLASSES].copy()
    other_class[0] = "other_car"
    parameters[RunTrafficAssignment.TRAFFIC_CLASSES].extend(other_class)
    parameters[RunTrafficAssignment.EXCLUDED_LINKS] = ["car", "1"]
    parameters[RunTrafficAssignment.ALGORITHM] = "all-or-nothing"
    original_modes = project.tables.links.get(1).modes

    operation.run_traffic_assignment(parameters, project=project)

    result = project.results.get_results("processing_assignment").set_index("link_id")
    assert result.at[1, "car_tot"] == 0
    assert result.at[1, "other_car_tot"] > 0
    assert project.tables.links.get(1).modes == original_modes


def test_select_link_rows_keep_mixed_directions():
    assert operation._select_links(["bridge", "1,2", "AB", "bridge", "3", "BA"]) == {
        "bridge": [(1, 1), (2, 1), (3, -1)],
    }


@pytest.fixture
def assignment_provider():
    from qaequilibrae.modules.processing_provider.provider import Provider

    registry = QgsApplication.processingRegistry()
    provider = Provider()
    assert registry.addProvider(provider)
    yield provider
    registry.removeProvider(provider)


def test_model_can_pass_select_link_matrix_to_export(sf_project, tmp_path, assignment_provider):
    """A saved model connects the assignment's file output to the existing exporter."""
    source = QgsProcessingModelChildParameterSource
    model = QgsProcessingModelAlgorithm()
    assignment = QgsProcessingModelChildAlgorithm()
    assignment.setChildId("assignment")
    assignment.setAlgorithmId("qaequilibrae:traffic_assignment")
    parameters = _parameters(sf_project.project)
    parameters[RunTrafficAssignment.SELECT_LINKS] = ["bridge", "1", "AB"]
    for key, value in parameters.items():
        assignment.addParameterSources(key, [source.fromStaticValue(value)])
    output = QgsProcessingModelOutput("SELECT_LINK_MATRIX", "Select-link matrix")
    output.setChildId("assignment")
    output.setChildOutputName(RunTrafficAssignment.OUTPUT_SELECT_LINK_MATRIX)
    assignment.setModelOutputs({"SELECT_LINK_MATRIX": output})
    model.addChildAlgorithm(assignment)

    export = QgsProcessingModelChildAlgorithm()
    export.setChildId("export")
    export.setAlgorithmId("qaequilibrae:exportmatrices")
    export.addParameterSources(
        "matrix_path", [source.fromChildOutput("assignment", RunTrafficAssignment.OUTPUT_SELECT_LINK_MATRIX)]
    )
    export.addParameterSources("file_path", [source.fromStaticValue(str(tmp_path))])
    export.addParameterSources("output_format", [source.fromStaticValue(0)])
    model.addChildAlgorithm(export)
    model.updateDestinationParameters()
    restored = QgsProcessingModelAlgorithm()
    assert restored.loadVariant(model.toVariant())
    feedback = QgsProcessingFeedback()
    _, ok = restored.run({}, QgsProcessingContext(), feedback)
    assert ok, feedback.textLog()
    csv_path = tmp_path / "processing_assignment_sl.csv"
    assert csv_path.is_file()
    assert "bridge_car" in csv_path.read_text().splitlines()[0]
