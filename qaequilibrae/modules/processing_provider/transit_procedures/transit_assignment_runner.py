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
        if is_canceled and is_canceled():
            raise InterruptedError("Transit assignment was canceled")

    if action not in {"create", "assign"}:
        raise ValueError(f"Unknown transit operation: {action}")

    transit_data = transit_data or project.transit
    if action == "create":
        name = configs["matrix_name"]
        if not isinstance(name, str) or not name.strip():
            raise ValueError("A skim matrix name is required")
        filename = _omx_filename(name)
        if project.matrices.file_exists(filename):
            raise ValueError(f"Matrix '{filename}' already exists")

    period_id = configs["period_id"]
    report(1, "Creating transit graph")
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
    centroids = graph.centroids
    if centroids is None or not len(centroids):
        raise ValueError("Transit graph has no centroids")
    if action == "create":
        report(6, "Creating skim demand matrix")
        matrix = from_dict({"pt": np.ones((len(centroids), len(centroids)))}, index=centroids)
    else:
        report(6, "Loading demand matrix")
        core = configs["demand_matrix_core"]
        source = project.matrices.get_matrix(_omx_filename(configs["mat_name"]), subset=[core], sparse=False)
        positions = {zone: i for i, zone in enumerate(source.index)}
        if positions.keys() != set(centroids):
            raise ValueError("Demand matrix and transit graph have different zone sets")
        order = [positions[zone] for zone in centroids]
        values = np.asarray(source[core], dtype=np.float64)[np.ix_(order, order)]
        matrix = from_dict({core: values}, index=centroids)

    report(7, "Creating transit class")
    transit_class = TransitClass(name=configs["class_name"], graph=graph, matrix=matrix)
    assignment = TransitAssignment(project=project)
    assignment.add_class(transit_class)
    assignment.set_time_field(configs["time_field"])
    assignment.set_frequency_field(configs["frequency_field"])
    assignment.set_algorithm("os")
    if action == "create":
        assignment.set_skimming_fields(configs["skim_fields"])
        # rc2 records the requested fields on the assignment but does not forward them.
        graph.set_skimming_fields(configs["skim_fields"])

    report(9, "Running transit assignment")
    _use_python_signals_for_compiled_progress()
    assignment.execute()

    report(10, "Saving transit results")
    if action == "create":
        skim_result = assignment.get_skim_results()[configs["class_name"]]
        project.matrices.save_matrix(
            filename,
            skim_result,
            procedure="Transit skimming",
            procedure_id=assignment.procedure_id,
            timestamp=assignment.procedure_date,
        )
        return {"matrix": str(project.matrices.folder / filename)}

    assignment.save_results(table_name=configs["result_name"])
    return {"result_name": configs["result_name"]}


def _use_python_signals_for_compiled_progress() -> None:
    # rc2's Cython Bar is not a QObject, so its Qt signal cannot be bound.
    from aequilibrae.utils.cython import bar
    from aequilibrae.utils.python_signal import PythonSignal
    from qgis.PyQt.QtCore import pyqtSignal

    if bar.SIGNAL is pyqtSignal:
        bar.SIGNAL = PythonSignal


def _omx_filename(name: str) -> str:
    if Path(name).name != name or "\\" in name:
        raise ValueError("Matrix names must not contain directory separators")
    return name if name.endswith(".omx") else f"{name}.omx"
