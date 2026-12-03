from contextlib import contextmanager
from pathlib import Path
import shutil
import tempfile


# Split loading between Qt action and processing, for easier unit testing
def run_load_project(qgis_project):
    if qgis_project.project:
        qgis_project.message_project_already_open()
        return

    from qaequilibrae.modules.common_tools.get_output_file_name import GetOutputFolderName

    proj_path = GetOutputFolderName(str(Path(qgis_project.path).parent), "AequilibraE Project folder")

    return _run_load_project_from_path(qgis_project, proj_path)


def _project_root(proj_path):
    """Maps a scenario folder back to the project root it belongs to"""
    path = Path(proj_path)
    if path.parent.name == "scenarios" and (path.parent.parent / "project_database.sqlite").is_file():
        return str(path.parent.parent)
    return proj_path


def _run_load_project_from_path(qgis_project, proj_path):
    from aequilibrae import Project

    if proj_path is None or proj_path == "":
        return

    proj_path = _project_root(proj_path)

    qgis_project.contents = []
    if not _upgrade_older_project(qgis_project, Path(proj_path)):
        return
    try:
        project = Project(proj_path)
    except FileNotFoundError as e:
        if e.args[0] == "Model does not exist. Check your path and try again":
            qgis_project.iface_error_message(
                "Check your path and try again", "FOLDER DOES NOT CONTAIN AN AEQUILIBRAE MODEL"
            )
            return
        else:
            raise e

    try:
        qgis_project.project = project
        show_project_in_panel(qgis_project, proj_path)
    except Exception:
        try:
            qgis_project.remove_aequilibrae_layers()
        except Exception:
            pass
        qgis_project.cob_scenarios.clear()
        qgis_project.projectManager.clear()
        qgis_project.available_scenarios.clear()
        qgis_project.matrices.clear()
        qgis_project.layers.clear()
        if qgis_project.project is project:
            qgis_project.project = None
        project.close()
        raise


def _upgrade_older_project(qgis_project, base: Path) -> bool:
    """Upgrades the databases of a project made with an older AequilibraE, once the user agrees.

    AequilibraE 2.0 cannot open such a project at all, so this has to happen before ``Project``,
    for the root and for every scenario, as each scenario has databases of its own. The root goes
    last, so that a scenario failing to upgrade leaves a project that the older version still opens.
    Returns whether the project can be opened.
    """
    if not (base / "project_database.sqlite").is_file():
        return True

    folders = [*(db.parent for db in sorted(base.glob("scenarios/*/project_database.sqlite"))), base]
    outdated = [folder for folder in folders if _needs_upgrade(folder)]
    if not outdated:
        return True

    from aequilibrae import __version__
    from qgis.PyQt.QtWidgets import QMessageBox

    question = (
        f"{base} has databases that need AequilibraE {__version__} migrations. Before upgrading, follow the "
        "AequilibraE 2.0 migration guide: use AequilibraE 1.7.2 to apply all root and scenario migrations, "
        "convert and check legacy matrices, and back up the whole project folder. The 2.0 migration is not "
        "reversible, and the upgraded project will not open in AequilibraE 1.x.\n\n"
        "Continue with the database migrations?"
    )
    buttons = QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
    answer = QMessageBox.question(None, "Upgrade AequilibraE project", question, buttons, QMessageBox.StandardButton.No)
    if answer != QMessageBox.StandardButton.Yes:
        return False

    database_paths = sorted(
        {
            database
            for folder in outdated
            for database in (
                folder / "project_database.sqlite",
                folder / "results_database.sqlite",
                folder / "public_transport.sqlite",
            )
            if database.is_file()
        }
    )
    try:
        # Keep a rollback copy of every database: migration failure must not leave a mixture of
        # old and new scenario schemas. The user must still keep a full project backup because
        # 2.0 migrations can also update OMX matrix files.
        with tempfile.TemporaryDirectory(prefix="qaequilibrae-migration-") as backup_dir:
            backups = {database: Path(backup_dir) / str(index) for index, database in enumerate(database_paths)}
            for database, backup in backups.items():
                shutil.copy2(database, backup)
            try:
                for folder in outdated:
                    with _migrations(folder) as (closure, managers):
                        for manager in managers:
                            manager.upgrade(closure)
            except Exception:
                for database, backup in backups.items():
                    shutil.copy2(backup, database)
                raise
    except Exception as error:
        qgis_project.iface_error_message(
            f"{error}. See https://www.aequilibrae.com/latest/python/aequilibrae2_0.html to prepare it for the upgrade",
            "Could not upgrade the project",
        )
        return False
    return True


def _needs_upgrade(folder: Path) -> bool:
    with _migrations(folder) as (closure, managers):
        return any(manager.find_applicable(closure) for manager in managers)


@contextmanager
def _migrations(folder: Path):
    """The databases in a project or scenario folder, and the migrations that apply to them."""
    from aequilibrae.project import MigrationManager
    from aequilibrae.utils.db_utils import ConnectionClosure

    results, transit = folder / "results_database.sqlite", folder / "public_transport.sqlite"
    closure = ConnectionClosure(
        folder / "project_database.sqlite",
        results_path=results if results.is_file() else None,
        transit_path=transit if transit.is_file() else None,
    )
    try:
        managers = [MigrationManager(MigrationManager.network_migration_file)]
        if transit.is_file():
            managers.append(MigrationManager(MigrationManager.transit_migration_file))
        yield closure, managers
    finally:
        closure.close()


def show_project_in_panel(qgis_project, proj_path):
    """Fills the panel for a project AequilibraE already has open.

    Every way of getting to an open project - the menu, a QGIS project carrying a model, an
    import from OSM - has to come through here, or the plugin ends up holding a project whose
    scenarios and layers the panel knows nothing about.
    """
    from qaequilibrae.modules.common_tools.get_output_file_name import remember_folder
    from qaequilibrae.modules.network.node_numbering import reserve_node_ids_for_centroids

    remember_folder(proj_path)

    outdirs = qgis_project.project.list_scenarios()["scenario_name"].tolist()

    qgis_project.cob_scenarios.addItems(outdirs)
    qgis_project.available_scenarios.extend(outdirs)

    reserve_node_ids_for_centroids(qgis_project.project)

    qgis_project.update_project_layers()

    qgis_project.message_log(f"Opened project on: {proj_path}")
