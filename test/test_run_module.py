import logging

import pandas as pd
import pytest
from aequilibrae.parameters import Parameters
from qgis.core import Qgis
from qgis.PyQt.QtCore import Qt, QTimer
from qgis.PyQt.QtWidgets import QApplication, QMessageBox

from qaequilibrae.modules.project_procedures.run_module_dialog import LogBridge, RunModuleDialog, has_content

functions = {0: "matrix_summary", 1: "graph_summary", 2: "results_summary", 3: "example_function_with_kwargs"}

# Procedures run on a background task now, so every test has to wait for it. Generous because
# the slowest procedure below builds a graph and assigns a matrix.
RUN_TIMEOUT = 60_000


def run_procedure(dialog, qtbot, timeout=RUN_TIMEOUT):
    """Click 'run' and block until the background task has reported back."""
    with qtbot.waitSignal(dialog.run_completed, timeout=timeout):
        qtbot.mouseClick(dialog.but_run, Qt.MouseButton.LeftButton)


def select_function(dialog, name):
    dialog.cob_function.setCurrentIndex(dialog.items.index(name))
    assert dialog.cob_function.currentText() == name


def add_run_function(project, name, source, parameters=None):
    """Drop a procedure into the project's run module and register it in the parameters file."""
    folder = project.project.project_base_path

    with open(folder / "run" / f"{name}.py", "w") as file:
        file.write(source)

    with open(folder / "run" / "__init__.py", "r") as file:
        lines = file.readlines()

    lines.insert(19, f"from .{name} import {name}\n")

    with open(folder / "run" / "__init__.py", "w") as file:
        file.writelines(lines)

    p = Parameters(folder)
    p.parameters["run"][name] = parameters
    p.write_back()


@pytest.mark.parametrize(
    "result,expected",
    [
        (None, False),
        ({}, False),
        ({"a": 1}, True),
        ([], False),
        (pd.DataFrame(), False),
        (pd.DataFrame({"a": [1]}), True),
    ],
)
def test_has_content(result, expected):
    # A procedure returning a DataFrame used to blow up on 'if result', because pandas
    # refuses to give a truth value for one
    assert has_content(result) is expected


def test_example_function_with_kwargs(coquimbo_project, qtbot):
    dialog = RunModuleDialog(coquimbo_project)

    dialog.cob_function.setCurrentIndex(0)
    assert dialog.cob_function.currentText() == functions[3]

    run_procedure(dialog, qtbot)

    messagebar = coquimbo_project.iface.messageBar()
    assert messagebar.messages[3][0] == "example_function_with_kwargs executed:", "Level 3 error message is missing"


def test_run_streams_output_to_log_dialog(coquimbo_project, qtbot):
    dialog = RunModuleDialog(coquimbo_project)
    select_function(dialog, "example_function_with_kwargs")

    run_procedure(dialog, qtbot)

    assert dialog.log_dialog is not None, "No log dialog was created for the run"
    assert dialog.log_dialog.isVisible()

    log_text = dialog.log_dialog.text.toPlainText()
    # The procedure only 'print's, so seeing it here means stdout is relayed to the dialog
    assert "arg1: parameters.yml argument" in log_text
    assert ">>> Model run finished" in log_text

    assert dialog.but_run.isEnabled(), "Run button was left disabled after the run"


def test_second_run_gets_a_fresh_log_window(coquimbo_project, qtbot):
    dialog = RunModuleDialog(coquimbo_project)
    select_function(dialog, "example_function_with_kwargs")

    run_procedure(dialog, qtbot)
    first_log = dialog.log_dialog

    run_procedure(dialog, qtbot)

    assert dialog.log_dialog is not first_log, "The second run reused the first run's log window"
    assert ">>> Model run finished" in dialog.log_dialog.text.toPlainText()

    messagebar = coquimbo_project.iface.messageBar()
    assert len(messagebar.messages[Qgis.MessageLevel.Success]) == 2


def test_dataframe_result_is_reported(coquimbo_project, qtbot):
    dialog = RunModuleDialog(coquimbo_project)
    select_function(dialog, "results_summary")

    run_procedure(dialog, qtbot)

    messagebar = coquimbo_project.iface.messageBar()
    assert messagebar.messages[Qgis.MessageLevel.Success][-1].startswith("results_summary executed")
    assert not messagebar.messages[Qgis.MessageLevel.Critical]


def test_failing_procedure_reports_the_error(coquimbo_project, qtbot):
    add_run_function(
        coquimbo_project,
        "always_fails",
        "def always_fails(project):\n\traise RuntimeError('procedure blew up')\n",
    )

    dialog = RunModuleDialog(coquimbo_project)
    select_function(dialog, "always_fails")

    run_procedure(dialog, qtbot)

    messagebar = coquimbo_project.iface.messageBar()
    errors = messagebar.messages[Qgis.MessageLevel.Critical]
    assert any("procedure blew up" in message for message in errors), errors
    assert not messagebar.messages[Qgis.MessageLevel.Success]
    assert dialog.but_run.isEnabled(), "Run button was left disabled after a failed run"


def test_log_handler_accepts_records_without_indent(coquimbo_project):
    # AequilibraE's own records carry no 'indent_str', and a formatter demanding one would
    # silently drop every line the run logs
    dialog = RunModuleDialog(coquimbo_project)
    dialog.bridge = LogBridge()

    lines = []
    dialog.bridge.log_line.connect(lines.append)

    logger = logging.getLogger("qaequilibrae.test.run_module")
    logger.propagate = False
    handler = dialog.attach_qgis_logging(logger)
    try:
        logger.warning("a record with no indent")
    finally:
        logger.removeHandler(handler)

    assert any("a record with no indent" in line for line in lines), lines


def test_new_function(coquimbo_project, qtbot):
    source = """def add_mode(project, mode_id):
    project.tables.modes.insert(mode_id=mode_id, mode_name="Test mode")
"""
    add_run_function(coquimbo_project, "add_mode", source, parameters={"mode_id": "z"})
    dialog = RunModuleDialog(coquimbo_project)
    select_function(dialog, "add_mode")
    run_procedure(dialog, qtbot)

    assert "z" in coquimbo_project.project.tables.list_modes()


def test_install_external_libraries(coquimbo_project, qtbot):
    folder = coquimbo_project.project.project_base_path

    with open(folder / "run" / "requirements.txt", "w") as file:
        file.write("seaborn")

    with open(folder / "run" / "seaborn_plot.py", "w") as file:
        file.write("import seaborn as sns\n")
        file.write("def seaborn_plot(project):\n")
        file.write("\tsns.set_theme(style='ticks')")

    with open(folder / "run" / "__init__.py", "r") as file:
        lines = file.readlines()

    lines.insert(19, "from .seaborn_plot import seaborn_plot")

    with open(folder / "run" / "__init__.py", "w") as file:
        file.writelines(lines)

    p = Parameters(folder)
    p.parameters["run"]["seaborn_plot"] = None
    p.write_back()

    dialogs_handled = 0

    def handle_dialog():
        nonlocal dialogs_handled
        dialog = QApplication.activeModalWidget() or QApplication.activeWindow()
        if not isinstance(dialog, QMessageBox):
            QTimer.singleShot(10, handle_dialog)
            return

        ok_button = dialog.button(QMessageBox.StandardButton.Ok)
        qtbot.mouseClick(ok_button, Qt.MouseButton.LeftButton)
        dialogs_handled += 1

        # The installer runs synchronously between these two message boxes. Queue the second
        # click now so it runs as soon as the information box starts its nested event loop.
        if dialogs_handled == 1:
            QTimer.singleShot(0, handle_dialog)

    QTimer.singleShot(0, handle_dialog)

    _ = RunModuleDialog(coquimbo_project)

    # We don't test if the '_dependencies' folder exist because the following
    # assertions can only be verified if the folder exists and the external library
    # is installed.
    dialog = RunModuleDialog(coquimbo_project)
    dialog.cob_function.setCurrentIndex(4)
    assert dialog.cob_function.currentText() == "seaborn_plot"

    run_procedure(dialog, qtbot)

    messagebar = coquimbo_project.iface.messageBar()
    assert "seaborn_plot executed" in messagebar.messages[3][0]
