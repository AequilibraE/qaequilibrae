from pathlib import Path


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

    from .upgrade_project import MIGRATION_GUIDE, prepare_project

    if proj_path is None or proj_path == "":
        return

    proj_path = prepare_project(qgis_project, Path(_project_root(proj_path)))
    if proj_path is None:
        return

    qgis_project.contents = []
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
    except RuntimeError as error:
        qgis_project.iface_error_message(
            f"{error}\n\nSee the AequilibraE 2 migration guide: {MIGRATION_GUIDE}", "Could not open the project"
        )
        return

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

    # An OSM import can restore AequilibraE's triggers.
    reserve_node_ids_for_centroids(qgis_project.project)

    qgis_project.update_project_layers()

    qgis_project.message_log(f"Opened project on: {proj_path}")
