import pandas as pd
import pytest
from aequilibrae import Project

from qaequilibrae.modules.matrix_procedures.matrix_deleter import delete_matrix
from qaequilibrae.modules.matrix_procedures.results_deleter import delete_result
from .utilities import create_matrix


@pytest.fixture
def project(tmp_path):
    with Project.create(tmp_path / "model") as model:
        yield model


def test_delete_matrix_created_after_project_open(project):
    folder = project.matrices.folder
    folder.mkdir(exist_ok=True)
    for name in ("demand.omx", "skims.omx"):
        create_matrix([1, 2], folder / name)

    delete_matrix(project, "demand.omx")

    assert project.matrices.list().index.tolist() == ["skims.omx"]


@pytest.mark.parametrize("name", ["demand", "../demand.omx"])
def test_delete_matrix_rejects_invalid_filename(project, name):
    with pytest.raises(ValueError, match="OMX filename"):
        delete_matrix(project, name)


@pytest.mark.parametrize("name", ["assignment", "pt_assig", 'odd"name'])
def test_delete_result_removes_table_and_metadata(project, name):
    data = pd.DataFrame({"link_id": [1], "volume": [50]})
    project.results.create(name, data, index=False)
    project.results.create("other", data, index=False)

    delete_result(project, name)

    assert name not in project.results
    assert not project.results.table_exists(name)
    assert project.results.table_exists("other")


def test_delete_result_does_not_drop_unregistered_tables(project):
    with project.scenario.results_connection as conn:
        conn.execute("CREATE TABLE unrelated (link_id INTEGER)")

    with pytest.raises(ValueError, match="no record"):
        delete_result(project, "unrelated")

    assert project.results.table_exists("unrelated")
