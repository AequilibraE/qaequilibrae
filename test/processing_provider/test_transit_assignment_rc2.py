from aequilibrae.examples import create_example
from aequilibrae.matrix import from_dict, from_file
import numpy as np
from qgis.core import QgsProcessingContext, QgsProcessingFeedback

from qaequilibrae.modules.processing_provider.transit_procedures.transit_assignment import TransitAssignmentAlgorithm


def test_transit_skims_and_assignment_using_saved_graph(tmp_path):
    with create_example(tmp_path / "model", "coquimbo") as project:
        algorithm = TransitAssignmentAlgorithm()
        algorithm.initAlgorithm()
        feedback = QgsProcessingFeedback()
        parameters = {
            algorithm.PROJECT_FOLDER: str(project.project_base_path),
            algorithm.PERIOD_ID: 1,
            algorithm.MATRIX_NAME: "transit_skims",
            algorithm.SKIM_FIELDS: "boardings,transfer_time",
            "OUTER_TRANSFERS": False,
            "WALKING_EDGES": False,
            "CONNECTOR_METHOD": 1,
            "SAVE_GRAPH": True,
        }
        outputs, ok = algorithm.run(parameters, QgsProcessingContext(), feedback)
        assert ok, feedback.textLog()
        skims = from_file(outputs["matrix"])
        assert set(skims) == {"boardings", "transfer_time"}

        demand = from_dict({"trips": np.ones((len(skims.index), len(skims.index)))}, index=skims.index[::-1])
        project.matrices.save_matrix("transit_demand.omx", demand)
        parameters.update(
            {
                algorithm.ACTION: 1,
                algorithm.USE_SAVED_GRAPH: True,
                algorithm.MATRIX_NAME: "transit_demand.omx",
                algorithm.MATRIX_CORE: "trips",
                algorithm.RESULT_NAME: "transit_assignment",
            }
        )
        feedback = QgsProcessingFeedback()
        outputs, ok = algorithm.run(parameters, QgsProcessingContext(), feedback)
        assert ok, feedback.textLog()
        assert outputs["result_name"] == "transit_assignment"
        assert not project.results.get_results("transit_assignment").empty
