from aequilibrae import Project
from qgis.core import QgsProcessingContext, QgsProcessingFeedback

from qaequilibrae.modules.processing_provider.data_procedures.add_link_type import AddLinkType
from qaequilibrae.modules.processing_provider.data_procedures.add_mode import AddMode
from qaequilibrae.modules.processing_provider.model_building.create_project import new_project


def test_processing_inserts_mode_and_link_type(tmp_path):
    path = tmp_path / "model"
    with new_project(path) as project:
        for algorithm, parameters in (
            (AddMode(), {"MODE_ID": "x", "MODE_NAME": "scooter", "PCE": 0.5}),
            (AddLinkType(), {"LINK_TYPE_ID": "x", "LINK_TYPE": "arterial", "LANES": 3, "LANE_CAPACITY": 1100}),
        ):
            algorithm.initAlgorithm()
            algorithm.project = project
            algorithm.processAlgorithm(parameters, QgsProcessingContext(), QgsProcessingFeedback())

    with Project(path) as project:
        mode = project.tables.modes.get("x")
        link_type = project.tables.link_types.get("x")
        assert (mode.mode_name, mode.pce) == ("scooter", 0.5)
        assert (link_type.link_type, link_type.lanes, link_type.lane_capacity) == ("arterial", 3, 1100)
