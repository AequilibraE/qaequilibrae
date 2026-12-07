"""Build transit graphs and run assignment or skimming."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
from aequilibrae.matrix import from_dict
from aequilibrae.transit import TransitAssignment, TransitClass

Progress = Callable[[int, int, str], None]
Cancelled = Callable[[], bool]


def run_transit_assignment(
    project: Any,
    transit_data: Any,
    configs: dict[str, Any],
    action: str,
    *,
    progress: Progress | None = None,
    is_canceled: Cancelled | None = None,
) -> dict[str, Any]:
    """Run transit skimming or assignment."""

    def report(step: int, message: str) -> None:
        if progress:
            progress(step, 10, message)
        check_canceled()

    def check_canceled() -> None:
        if is_canceled and is_canceled():
            raise InterruptedError("Transit assignment was canceled")

    if action not in {"create", "assign"}:
        raise ValueError(f"Unknown transit operation: {action}")

    transit_data = transit_data or project.transit
    if action == "create":
        matrix_name = configs["matrix_name"]
        if not isinstance(matrix_name, str) or not matrix_name.strip():
            raise ValueError("A skim matrix name is required")
        if Path(matrix_name).name != matrix_name or "\\" in matrix_name:
            raise ValueError("Matrix names must not contain directory separators")
        file_name = f"{matrix_name}.omx"
        if project.matrices.file_exists(file_name):
            raise ValueError(f"Matrix '{matrix_name}' already exists")

    report(1, "Creating transit graph")
    period_id = configs["period_id"]
    if configs["has_graph"]:
        transit_data.load(period_ids=[period_id])
        graph_builder = transit_data.graphs[period_id]
    else:
        graph_builder = transit_data.create_graph(
            period_id=period_id,
            with_outer_stop_transfers=configs["with_outer_stop_transfers"],
            with_inner_stop_transfers=configs["with_inner_stop_transfers"],
            with_walking_edges=configs["with_walking_edges"],
            blocking_centroid_flows=configs["blocking_centroid_flows"],
            connector_method=configs["connector_method"],
        )
        report(3, "Creating line geometry")
        graph_builder.create_line_geometry(method=configs["line_method"], graph=configs["mode_id"])
        if configs["save_graph"]:
            report(4, "Saving transit graph")
            transit_data.save_graphs(period_ids=[period_id])

    report(5, "Converting transit graph")
    graph = graph_builder.to_transit_graph()
    zones = graph.centroids
    if zones is None:
        raise ValueError("Transit graph has no centroids")
    core = configs["demand_matrix_core"]
    if action == "create":
        report(6, "Creating skim demand matrix")
        matrix = from_dict({core: np.ones((len(zones), len(zones)))}, index=zones)
    else:
        report(6, "Loading demand matrix")
        demand_file = configs["mat_name"]
        if not demand_file.endswith(".omx"):
            demand_file += ".omx"
        matrix = project.matrices.get_matrix(demand_file, subset=[core])
        if not np.array_equal(matrix.index, zones):
            positions = {int(zone): i for i, zone in enumerate(matrix.index)}
            if positions.keys() != set(zones):
                raise ValueError("Demand matrix and transit graph have different zone sets")
            order = np.array([positions[int(zone)] for zone in zones], dtype=np.intp)
            matrix = from_dict({core: matrix[core][np.ix_(order, order)]}, index=zones)

    report(7, "Creating transit class")
    transit_class = TransitClass(name=configs["class_name"], graph=graph, matrix=matrix)
    assignment = TransitAssignment(project=project)
    assignment.add_class(transit_class)
    assignment.set_time_field(configs["time_field"])
    assignment.set_frequency_field(configs["frequency_field"])
    assignment.set_algorithm("os")
    if action == "create":
        graph.set_skimming_fields(configs["skim_fields"])
        assignment.set_skimming_fields(configs["skim_fields"])

    report(9, "Running transit assignment")
    assignment.execute()
    check_canceled()

    report(10, "Saving transit results")
    if action == "create":
        skim = assignment.get_skim_results()[configs["class_name"]]
        project.matrices.save_matrix(file_name, skim, procedure="Transit skimming")
        return {"matrix": str(project.matrices.folder / file_name)}

    assignment.save_results(table_name=configs["result_name"])
    return {"result_name": configs["result_name"]}
