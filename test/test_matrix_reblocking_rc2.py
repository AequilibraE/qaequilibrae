import numpy as np
from aequilibrae.matrix import from_file

from qaequilibrae.modules.matrix_procedures.mat_reblock import MatrixReblocking


def test_reblocking_preserves_zone_labels_and_distinguishes_missing_cells(tmp_path):
    path = tmp_path / "demand.omx"
    records = np.array(
        [(100, 200, 2.0), (100, 200, 3.0), (200, 100, 0.0)],
        dtype=[("from", np.int64), ("to", np.int64), ("flow", np.float64)],
    )
    worker = MatrixReblocking(None, matrices={"demand": records}, file_name=path)
    worker.doWork()

    demand = from_file(path)
    np.testing.assert_array_equal(demand.index, [100, 200])
    np.testing.assert_array_equal(demand["demand"], [[np.nan, 5.0], [0.0, np.nan]])
