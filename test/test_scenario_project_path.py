import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from qgis.PyQt.QtWidgets import QMessageBox

from qaequilibrae.modules.menu_actions.load_project_action import _project_root, _run_load_project_from_path
from qaequilibrae.modules.menu_actions import upgrade_project


@pytest.mark.parametrize("accept", [True, False])
def test_upgrade_opens_a_copy_without_changing_the_original(ae, sioux_falls_project_path, mocker, accept):
    root = Path(sioux_falls_project_path)
    scenario = root / "scenarios" / "old"
    scenario.mkdir(parents=True)
    source = scenario / "project_database.sqlite"
    shutil.copy2(root / source.name, source)
    with closing(sqlite3.connect(source)) as connection, connection:
        connection.execute("DROP TABLE scenarios")
        connection.execute("UPDATE migrations SET status='MISSING' WHERE id>=10")
    original = source.read_bytes()
    question = mocker.patch.object(
        QMessageBox,
        "question",
        return_value=QMessageBox.StandardButton.Yes if accept else QMessageBox.StandardButton.No,
    )

    try:
        _run_load_project_from_path(ae, root)
        question.assert_called_once()
        assert source.read_bytes() == original
        copies = list(root.parent.glob(f"{root.name}-aeq2-*"))
        if not accept:
            assert ae.project is None
            assert copies == []
            return
        assert len(copies) == 1
        assert ae.project.project_base_path == copies[0]
        with closing(sqlite3.connect(copies[0] / source.relative_to(root))) as connection:
            assert connection.execute("SELECT status FROM migrations WHERE id>=10 ORDER BY id").fetchall() == [
                ("APPLIED",),
                ("APPLIED",),
            ]
            assert connection.execute("SELECT 1 FROM sqlite_master WHERE name='scenarios'").fetchone() is None
    finally:
        if ae.project is not None:
            ae.run_close_project()


def test_failed_upgrade_preserves_original_matrix(ae, sioux_falls_project_path, mocker):
    root = Path(sioux_falls_project_path)
    matrix = root / "matrices" / "demand.omx"
    original = matrix.read_bytes()
    mocker.patch.object(upgrade_project, "_needs_upgrade", return_value=True)
    mocker.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes)
    error = mocker.patch.object(ae, "iface_error_message")

    def fail(folder, network, transit, *, is_child):
        (folder / matrix.relative_to(root)).write_bytes(b"changed")
        raise ValueError("Migration failed")

    mocker.patch.object(upgrade_project, "_upgrade_scenario", side_effect=fail)
    assert upgrade_project.prepare_project(ae, root) is None
    assert matrix.read_bytes() == original
    assert not list(root.parent.glob(f"{root.name}-aeq2-*"))
    assert upgrade_project.MIGRATION_GUIDE in error.call_args.args[0]


def test_failed_load_does_not_claim_project_is_open(ae, tmp_path, sioux_falls_project_path):
    _run_load_project_from_path(ae, str(tmp_path / "missing"))

    assert ae.project is None

    # The failed attempt must not prevent the user from opening a valid project next.
    try:
        _run_load_project_from_path(ae, sioux_falls_project_path)
        assert ae.project is not None
    finally:
        ae.run_close_project()


def test_failed_panel_setup_does_not_leave_project_open(ae, sioux_falls_project_path, mocker):
    def fail_after_changing_panel(qgis_project, _):
        qgis_project.cob_scenarios.addItem("partial")
        qgis_project.available_scenarios.append("partial")
        qgis_project.matrices["partial"] = None
        qgis_project.layers["partial"] = None
        raise RuntimeError("panel setup failed")

    mocker.patch(
        "qaequilibrae.modules.menu_actions.load_project_action.show_project_in_panel",
        side_effect=fail_after_changing_panel,
    )

    with pytest.raises(RuntimeError, match="panel setup failed"):
        _run_load_project_from_path(ae, sioux_falls_project_path)

    assert ae.project is None
    assert ae.cob_scenarios.count() == 0
    assert ae.available_scenarios == []
    assert ae.matrices == {}
    assert ae.layers == {}


def test_base_path_is_root_while_scenario_is_active(sf_project):
    root = Path(sf_project.project.project_base_path)

    sf_project.project.clone_scenario("a_scenario", "Scenario for test")
    sf_project.project.use_scenario("a_scenario")

    assert Path(sf_project.project.project_base_path) == root / "scenarios" / "a_scenario"
    assert Path(sf_project._project_base_path()) == root
    assert Path(sf_project._project_layers_database()) == root / "qgis_layers.sqlite"

    sf_project.project.use_scenario("root")


def test_project_root_maps_scenario_folder_back(sf_project, tmp_path):
    root = Path(sf_project.project.project_base_path)
    sf_project.project.clone_scenario("a_scenario", "Scenario for test")

    assert _project_root(str(root / "scenarios" / "a_scenario")) == str(root)
    assert _project_root(str(root)) == str(root)

    # A folder that merely sits under a directory called "scenarios" is left alone
    stray = tmp_path / "scenarios" / "not_a_scenario"
    stray.mkdir(parents=True)
    assert _project_root(str(stray)) == str(stray)


def test_load_project_from_scenario_folder(qgis_iface, sf_project):
    """QGIS projects saved before the fix stored the scenario folder, and must still open."""
    from qaequilibrae.qaequilibrae import AequilibraEMenu

    root = Path(sf_project.project.project_base_path)
    sf_project.project.clone_scenario("a_scenario", "Scenario for test")

    ae = AequilibraEMenu(qgis_iface)
    try:
        _run_load_project_from_path(ae, str(root / "scenarios" / "a_scenario"))

        assert Path(ae.project.project_base_path) == root
        assert ae.available_scenarios == ["root", "a_scenario"]
    finally:
        ae.run_close_project()
