from aequilibrae.examples import create_example
from qgis.core import QgsProcessingContext, QgsProcessingFeedback
from qgis.PyQt.QtCore import QDate, QDateTime, QTime

from qaequilibrae.modules.processing_provider.transit_procedures.add_gtfs_algorithm import AddGTFSFeedAlgorithm
from test.utilities import get_test_data_path


def test_import_creates_transit_database(tmp_path):
    with create_example(tmp_path / "model") as project:
        algorithm = AddGTFSFeedAlgorithm()
        algorithm.initAlgorithm()
        feedback = QgsProcessingFeedback()
        parameters = {
            algorithm.PROJECT: str(project.project_base_path),
            algorithm.GTFS_FEED: get_test_data_path("coquimbo_project", "gtfs_coquimbo.zip"),
            algorithm.DATE: QDateTime(QDate(2016, 6, 17), QTime(0, 0)),
            algorithm.AGENCY: "Processing test agency",
            algorithm.DESCRIPTION: "Processing test feed",
            algorithm.OPTIONS: 2,
        }
        _, succeeded = algorithm.run(parameters, QgsProcessingContext(), feedback)
        assert succeeded, feedback.textLog()
        with project.transit_connection as connection:
            assert connection.execute("SELECT agency FROM agencies").fetchall() == [("Processing test agency",)]
            assert connection.execute("SELECT count(*) FROM trips").fetchone()[0] > 0
