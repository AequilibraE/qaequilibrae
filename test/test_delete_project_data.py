import pandas as pd
import pytest
from aequilibrae import Project
from aequilibrae.matrix import from_dict

from qaequilibrae.modules.matrix_procedures.matrix_deleter import delete_matrix
from qaequilibrae.modules.matrix_procedures.matrix_lister import list_matrices
from qaequilibrae.modules.matrix_procedures.results_deleter import delete_result
from qaequilibrae.modules.matrix_procedures.results_lister import list_results


@pytest.fixture
def project(tmp_path):
    with Project.create(tmp_path / "model") as project:
        yield project


def test_matrix_listing_and_deletion_use_omx_files(project):
    assert list_matrices(project).empty
    matrix = from_dict({"trips": [[1.0]]}, index=[1])
    project.matrices.save_matrix("demand.omx", matrix, description="Test demand")
    project.matrices.save_matrix("other.omx", matrix)

    assert list_matrices(project).set_index("file_name").at["demand.omx", "description"] == "Test demand"
    delete_matrix(project, "demand.omx")
    assert list_matrices(project)["file_name"].tolist() == ["other.omx"]


@pytest.mark.parametrize("name", ["../demand.omx", "..\\demand.omx", "C:demand.omx", "demand.aem"])
def test_matrix_deletion_requires_a_local_omx_filename(project, name):
    with pytest.raises(ValueError, match="OMX filename"):
        delete_matrix(project, name)


def test_list_and_delete_transit_result(project):
    data = pd.DataFrame({"link_id": [1], "volume": [10]})
    project.results.create("pt_assignment", data, index=False, procedure="transit assignment")
    assert list_results(project).set_index("table_name").at["pt_assignment", "procedure"] == "transit assignment"

    delete_result(project, "pt_assignment")
    assert list_results(project).empty
    assert not project.results.table_exists("pt_assignment")


def test_can_remove_result_metadata_for_a_missing_table(project):
    project.results.create("missing", pd.DataFrame({"link_id": [1]}), index=False)
    with project.results_connection as connection:
        connection.execute('DROP TABLE "missing"')
    assert list_results(project).loc[0, "WARNINGS"] == "Table not found in the results database"
    delete_result(project, "missing")
    assert list_results(project).empty


def test_unregistered_table_is_not_dropped(project):
    with project.results_connection as connection:
        connection.execute("CREATE TABLE unrelated (link_id INTEGER)")
    delete_result(project, "unrelated")
    assert project.results.table_exists("unrelated")


def test_deleting_a_result_does_not_create_a_database(project):
    delete_result(project, "missing")
    assert not (project.project_base_path / "results_database.sqlite").exists()
