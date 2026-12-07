"""Assign traffic demand to a project network."""

import json
from dataclasses import replace
from pathlib import Path
from string import ascii_letters

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsProcessingContext,
    QgsProcessingException,
    QgsProcessingFeedback,
    QgsProcessingOutputFile,
    QgsProcessingOutputFolder,
    QgsProcessingOutputString,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterMatrix,
    QgsProcessingParameterNumber,
    QgsProcessingParameterString,
)

from ..feedback import connect_progress, push_info
from ..project import borrow_project
from ..project_algorithm import ProjectAlgorithm


class TrafficAssignmentError(ValueError):
    """An invalid traffic-assignment configuration."""


VDF_PARAMETERS = {
    "bpr": ("alpha", "beta"),
    "bpr2": ("alpha", "beta"),
    "conical": ("alpha", "beta"),
    "inrets": ("alpha",),
    "akcelik": ("alpha", "tau", "length"),
}


def run_traffic_assignment(parameters, project=None, feedback=None):
    """Run traffic assignment from the dialog or a project runner."""
    algorithm = RunTrafficAssignment()
    algorithm.initAlgorithm()
    algorithm.project = project
    return algorithm.processAlgorithm(parameters, QgsProcessingContext(), feedback or QgsProcessingFeedback())


def _run_assignment(project_folder, configuration, feedback):
    assignment_options = configuration["assignment"]
    result_name = assignment_options["result_name"]

    push_info(feedback, "Opening AequilibraE project")
    with borrow_project(project_folder) as project:
        _check_canceled(feedback)
        _check_output_names(project, configuration)
        assignment = _build_assignment(project, configuration, feedback)
        _check_canceled(feedback)
        connect_progress(assignment, feedback)
        push_info(feedback, "Running traffic assignment")
        assignment.execute(max_iterations=assignment_options["max_iter"], rgap=assignment_options["rgap"])
        _check_canceled(feedback)
        if feedback is not None:
            feedback.setProgress(100)
        push_info(feedback, "Saving traffic-assignment results")
        outputs = _save_outputs(assignment, configuration)

    push_info(feedback, f"Saved traffic-assignment results as {result_name}")
    return outputs


def _build_assignment(project, configuration, feedback):
    import numpy as np
    from aequilibrae.matrix import from_dict
    from aequilibrae.traffic import TrafficAssignment, TrafficClass
    from aequilibrae.traffic.vdf import builtin_vdfs

    assignment_options = configuration["assignment"]
    selection = configuration.get("select_links")
    class_options = configuration["traffic_classes"]
    network = project.road.build_network(
        modes=list({options["network_mode"] for item in class_options for options in item.values()})
    )
    network, class_modes = _apply_link_exclusions(network, class_options)
    traffic_classes = []
    used_result_fields = set()
    class_names = set()
    for class_option in class_options:
        class_name, options = next(iter(class_option.items()))
        if class_name.lower() in class_names:
            raise TrafficAssignmentError(f"Traffic class name is repeated: {class_name}")
        class_names.add(class_name.lower())

        matrix_cores = options["matrix_cores"]
        file_name = options["matrix_name"]
        if Path(file_name).name != file_name or "\\" in file_name or ":" in file_name or file_name == "..":
            raise TrafficAssignmentError("Enter a matrix filename, not a path.")
        if not file_name.endswith(".omx"):
            file_name += ".omx"
        matrix = project.matrices.get_matrix(file_name, subset=matrix_cores, sparse=False)
        demand = {}
        for core in matrix_cores:
            field = class_name if len(matrix_cores) == 1 else f"{class_name}_{core}"
            if field.casefold() in used_result_fields:
                raise TrafficAssignmentError(f"Repeated result field: {field}")
            used_result_fields.add(field.casefold())
            values = np.array(matrix[core], dtype=np.float64, copy=True)
            missing = np.isnan(values)
            if missing.any():
                values[missing] = 0
                push_info(feedback, f"Replaced NaN demand with zero for traffic class '{class_name}'")
            demand[field] = values

        traffic_classes.append(
            TrafficClass(
                name=class_name,
                mode=class_modes.get(class_name, options["network_mode"]),
                cost=assignment_options["time_field"],
                demand=from_dict(demand, index=matrix.index),
                pce=options["pce"],
                skimming=tuple(options["skims"]),
                fixed_cost_field=options.get("fixed_cost"),
                vot=options.get("vot", 1),
                select_link_sets=selection["selection"] if selection else {},
                select_link_od=bool(selection and selection["save_matrix"]),
                graph_options={"block_centroid_flows": options["blocked_centroid_flows"]},
            )
        )

    return TrafficAssignment(
        network=network,
        classes=traffic_classes,
        time_field=assignment_options["time_field"],
        capacity_field=assignment_options["capacity_field"],
        vdf=builtin_vdfs()[assignment_options["vdf"].lower()],
        name_mapping=assignment_options["vdf_parameters"],
        algorithm=assignment_options["algorithm"],
        project=project,
    )


def _apply_link_exclusions(network, class_options):
    """Give each affected class a temporary mode without changing the project network."""
    import pandas as pd

    exclusions = [(name, opt) for entry in class_options for name, opt in entry.items() if opt.get("excluded_links")]
    if not exclusions:
        return network, {}

    links = network.links.copy()
    turns = network.turn_restrictions
    modes = tuple(network.modes)
    used = set("".join(links.modes.fillna(""))) | set(modes)
    if turns is not None and "modes" in turns:
        used.update("".join(turns.modes.fillna("")))
    available = iter(code for code in ascii_letters if code not in used)
    class_modes = {}
    aliases = {}
    extra_turns = []
    if turns is not None and "modes" not in turns:
        turns = turns.assign(modes="".join(modes))
    for name, options in exclusions:
        mode = options["network_mode"]
        excluded = frozenset(options["excluded_links"])
        key = (mode, excluded)
        if key in aliases:
            class_modes[name] = aliases[key]
            continue
        allowed = network.mode_mask(mode) & ~links.link_id.isin(excluded)
        if not allowed.any():
            raise TrafficAssignmentError(f"Link exclusions leave no links for class '{name}'.")
        alias = next(available, None)
        if alias is None:
            raise TrafficAssignmentError("No unused mode codes are available for class-specific link exclusions.")
        aliases[key] = class_modes[name] = alias
        links.loc[allowed, "modes"] += alias
        if turns is not None and not turns.empty:
            # A restriction is relevant only if both directed legs are still present.
            open_links = links.loc[allowed]
            forward = open_links.loc[open_links.direction >= 0, ["a_node", "b_node"]]
            backward = open_links.loc[open_links.direction <= 0, ["b_node", "a_node"]].set_axis(forward.columns, axis=1)
            edges = pd.MultiIndex.from_frame(pd.concat([forward, backward]))
            keep = turns.modes.fillna("").str.contains(mode, regex=False)
            for endpoints in (["from_node", "via_node"], ["via_node", "to_node"]):
                keep &= pd.MultiIndex.from_frame(turns[endpoints]).isin(edges)
            extra_turns.append(turns.loc[keep].assign(modes=alias))
    if extra_turns:
        turns = pd.concat([turns, *extra_turns], ignore_index=True)
    return replace(network, links=links, modes=(*modes, *aliases.values()), turn_restrictions=turns), class_modes


def _save_outputs(assignment, configuration):
    result_name = configuration["assignment"]["result_name"]
    select_link_options = configuration.get("select_links")
    assignment.save_results(result_name)
    project = assignment.project
    outputs = {
        RunTrafficAssignment.OUTPUT_RESULT_NAME: result_name,
        RunTrafficAssignment.OUTPUT_DATABASE: str(project.project_base_path / "results_database.sqlite"),
        RunTrafficAssignment.OUTPUT_SKIMS: json.dumps(_save_skims(assignment, configuration)),
        RunTrafficAssignment.OUTPUT_MATRIX_FOLDER: str(project.matrices.folder),
        RunTrafficAssignment.OUTPUT_SELECT_LINK_MATRIX: "",
        RunTrafficAssignment.OUTPUT_SELECT_LINK_FLOWS: "",
    }
    if select_link_options is None:
        return outputs
    output_name = select_link_options["output_name"]
    if select_link_options["save_matrix"]:
        outputs[RunTrafficAssignment.OUTPUT_SELECT_LINK_MATRIX] = _save_select_link_matrices(assignment, output_name)
    if select_link_options["save_result"]:
        assignment.save_select_link_flows(output_name)
        outputs[RunTrafficAssignment.OUTPUT_SELECT_LINK_FLOWS] = output_name
    return outputs


def _save_skims(assignment, configuration):
    """Export only the final/blended cores requested for each traffic class."""
    class_options = {name: options for item in configuration["traffic_classes"] for name, options in item.items()}
    paths = []
    needs_final = any("final" in kinds for options in class_options.values() for kinds in options["skims"].values())
    final_fields = sorted(
        {field for options in class_options.values() for field, kinds in options["skims"].items() if "final" in kinds}
    )
    final_skims = assignment.skim_congested(skim_fields=final_fields, return_matrices=True) if needs_final else {}
    for cls in assignment.classes:
        choices = class_options[cls.name]["skims"]
        cores = [(field, kind) for field, kinds in choices.items() for kind in kinds]
        if not cores:
            continue
        name = f"{configuration['assignment']['result_name']}_{cls.name}"
        blended = assignment.class_results[cls.name].skims
        final = final_skims.get(cls.name)
        data = []
        for field, kind in cores:
            skims = final if kind == "final" else blended
            if skims is None:
                raise TrafficAssignmentError(f"No {kind} skims were produced for class '{cls.name}'")
            data.append((f"{field}_{kind}", skims.matrices[field]))
        paths.append(_save_matrix(assignment, name, data, cls.demand.index, f"Assignment skims for class {cls.name}"))
    return paths


def _save_select_link_matrices(assignment, name):
    """Export the select-link OD cores for use by the matrix viewer and Processing."""
    data = []
    for traffic_class in assignment.classes:
        selected = assignment.class_results[traffic_class.name].select_link_od
        if selected is None:
            continue
        for query, cores in selected.matrices.items():
            data.extend((f"{query}_{core}", values.toarray()) for core, values in cores.items())
    return _save_matrix(assignment, name, data, assignment.classes[0].demand.index, "Select-link OD demand")


def _save_matrix(assignment, name, data, centroids, description):
    from aequilibrae.matrix import from_dict

    manager = assignment.project.matrices
    file_name = f"{name}.omx"
    manager.save_matrix(
        file_name,
        from_dict(dict(data), index=centroids),
        procedure="Traffic Assignment",
        procedure_id=assignment.procedure_id,
        timestamp=assignment.procedure_date,
        description=description,
    )
    return str(manager.folder / file_name)


def _check_canceled(feedback):
    if feedback is not None and feedback.isCanceled():
        raise TrafficAssignmentError("Traffic assignment canceled; results were not saved")


def _check_output_names(project, configuration):
    name = configuration["assignment"]["result_name"]
    tables = [name]
    matrices = [
        f"{name}_{class_name}"
        for item in configuration["traffic_classes"]
        for class_name, options in item.items()
        if options["skims"]
    ]
    if selection := configuration.get("select_links"):
        output = selection["output_name"]
        if selection["save_result"]:
            tables.append(output)
        if selection["save_matrix"]:
            matrices.append(output)
    if len({item.lower() for item in tables}) != len(tables):
        raise TrafficAssignmentError("Assignment and select-link flows require different result names")
    if len({item.lower() for item in matrices}) != len(matrices):
        raise TrafficAssignmentError("Skims and select-link matrices require different names")
    with project.results_connection as connection:
        existing = {row[0].lower() for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for table in tables:
        if table.lower() in existing:
            raise TrafficAssignmentError(f"Result table '{table}' already exists")
    for matrix in matrices:
        if Path(matrix).name != matrix or "\\" in matrix:
            raise TrafficAssignmentError("Matrix output names must not contain directory separators")
        if project.matrices.file_exists(f"{matrix}.omx"):
            raise TrafficAssignmentError(f"Matrix '{matrix}' already exists")


class RunTrafficAssignment(ProjectAlgorithm):
    """Run traffic assignment and save the configured project outputs."""

    algorithm_name = "traffic_assignment"
    display_name = "Traffic assignment"
    group_name = "Traffic assignment"
    group_id = "traffic_assignment"

    TRAFFIC_CLASSES = "TRAFFIC_CLASSES"
    SELECT_LINKS = "SELECT_LINKS"
    SELECT_LINK_NAME = "SELECT_LINK_NAME"
    SAVE_SELECT_LINK_MATRICES = "SAVE_SELECT_LINK_MATRICES"
    SAVE_SELECT_LINK_FLOWS = "SAVE_SELECT_LINK_FLOWS"
    EXCLUDED_LINKS = "EXCLUDED_LINKS"
    ALGORITHM = "ALGORITHM"
    MAX_ITERATIONS = "MAX_ITERATIONS"
    RELATIVE_GAP = "RELATIVE_GAP"
    VDF = "VDF"
    ALPHA = "ALPHA"
    BETA = "BETA"
    TAU = "TAU"
    LENGTH = "LENGTH"
    CAPACITY_FIELD = "CAPACITY_FIELD"
    TIME_FIELD = "TIME_FIELD"
    RESULT_NAME = "RESULT_NAME"
    OUTPUT_RESULT_NAME = "OUTPUT_RESULT_NAME"
    OUTPUT_FLOWS = "OUTPUT_FLOWS"
    OUTPUT_DATABASE = "OUTPUT_DATABASE"
    OUTPUT_MATRIX_FOLDER = "OUTPUT_MATRIX_FOLDER"
    OUTPUT_SKIMS = "OUTPUT_SKIMS"
    OUTPUT_SELECT_LINK_MATRIX = "OUTPUT_SELECT_LINK_MATRIX"
    OUTPUT_SELECT_LINK_FLOWS = "OUTPUT_SELECT_LINK_FLOWS"
    project = None

    def initAlgorithm(self, configuration=None):
        self.add_project_folder_parameter()
        self.addParameter(
            QgsProcessingParameterMatrix(
                self.TRAFFIC_CLASSES,
                self.tr("Traffic classes"),
                headers=[
                    self.tr("Name"),
                    self.tr("Matrix"),
                    self.tr("Cores (comma-separated)"),
                    self.tr("Mode"),
                    self.tr("PCE"),
                    self.tr("Block centroid flows"),
                    self.tr("Fixed-cost field"),
                    self.tr("Value of time"),
                    self.tr("Skims (field, field:final, or field:blended)"),
                ],
            )
        )
        self.addParameter(
            QgsProcessingParameterMatrix(
                self.SELECT_LINKS,
                self.tr("Select-link queries"),
                headers=[self.tr("Name"), self.tr("Link IDs (comma-separated)"), self.tr("Direction: AB, BA, Both")],
                optional=True,
            )
        )
        self.addParameter(QgsProcessingParameterString(self.ALGORITHM, self.tr("Assignment algorithm"), "bfw"))
        self.addParameter(
            QgsProcessingParameterMatrix(
                self.EXCLUDED_LINKS,
                self.tr("Excluded links by traffic class"),
                headers=[self.tr("Class"), self.tr("Link IDs (comma-separated)")],
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.SELECT_LINK_NAME, self.tr("Select-link output name (default: result name + _sl)"), optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.SAVE_SELECT_LINK_MATRICES, self.tr("Save select-link OD matrices"), defaultValue=True
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.SAVE_SELECT_LINK_FLOWS, self.tr("Save select-link flows"), defaultValue=True
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.MAX_ITERATIONS,
                self.tr("Maximum iterations"),
                type=Qgis.ProcessingNumberParameterType.Integer,
                defaultValue=100,
                minValue=1,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.RELATIVE_GAP,
                self.tr("Relative gap"),
                type=Qgis.ProcessingNumberParameterType.Double,
                defaultValue=0.001,
                minValue=0,
            )
        )
        self.addParameter(QgsProcessingParameterString(self.VDF, self.tr("Volume-delay function"), "bpr"))
        self.addParameter(QgsProcessingParameterString(self.ALPHA, self.tr("VDF alpha field or value"), "0.15"))
        self.addParameter(QgsProcessingParameterString(self.BETA, self.tr("VDF beta field or value"), "4.0"))
        self.addParameter(QgsProcessingParameterString(self.TAU, self.tr("Akcelik tau field or value"), "0.0"))
        self.addParameter(QgsProcessingParameterString(self.LENGTH, self.tr("Akcelik length field or value")))
        self.addParameter(QgsProcessingParameterString(self.CAPACITY_FIELD, self.tr("Capacity field"), "capacity"))
        self.addParameter(
            QgsProcessingParameterString(self.TIME_FIELD, self.tr("Free-flow time field"), "free_flow_time")
        )
        self.addParameter(QgsProcessingParameterString(self.RESULT_NAME, self.tr("Results table name"), "assignment"))
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT_FLOWS,
                self.tr("Assigned flows layer"),
                type=Qgis.ProcessingSourceType.VectorLine,
                optional=True,
            )
        )
        self.addOutput(QgsProcessingOutputString(self.OUTPUT_RESULT_NAME, self.tr("Results table name")))
        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_DATABASE, self.tr("Results database")))
        self.addOutput(QgsProcessingOutputFolder(self.OUTPUT_MATRIX_FOLDER, self.tr("Matrix folder")))
        self.addOutput(QgsProcessingOutputString(self.OUTPUT_SKIMS, self.tr("Skim OMX paths (JSON array)")))
        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_SELECT_LINK_MATRIX, self.tr("Select-link OMX")))
        self.addOutput(QgsProcessingOutputString(self.OUTPUT_SELECT_LINK_FLOWS, self.tr("Select-link flows table")))

    def processAlgorithm(self, parameters, context, feedback):
        try:
            configuration = self._configuration(parameters, context)
            project_folder = self.project or self.project_folder(parameters, context)
            outputs = _run_assignment(project_folder, configuration, feedback)
            result_name = configuration["assignment"]["result_name"]
            outputs.update(self._flows_layer(project_folder, result_name, parameters, context, feedback))
            return outputs
        except Exception as error:
            raise QgsProcessingException(self.tr(str(error))) from error

    def _flows_layer(self, project_folder, result_name, parameters, context, feedback):
        if not parameters.get(self.OUTPUT_FLOWS):
            return {}
        from qaequilibrae.modules.matrix_procedures.load_result_table import load_result_table

        from ..geometry_io.common import add_dataframe_to_sink, fields_from_dataframe

        with borrow_project(project_folder) as project:
            links = project.tables.links.data
            results = load_result_table(project, result_name)
            merged = links.merge(results, on="link_id", how="left")
            fields = fields_from_dataframe(merged)
            sink, destination = self.parameterAsSink(
                parameters,
                self.OUTPUT_FLOWS,
                context,
                fields,
                Qgis.WkbType.LineString,
                QgsCoordinateReferenceSystem("EPSG:4326"),
            )
            if sink is None:
                raise QgsProcessingException(self.tr("Could not create the assigned-flows layer"))
            add_dataframe_to_sink(merged, sink, fields, feedback)
        return {self.OUTPUT_FLOWS: destination}

    def shortHelpString(self):
        return self.tr(
            "Assigns demand for one or more traffic classes and saves link flows in the project's "
            "results_database.sqlite file. Each class specifies a demand matrix, cores and network mode.\n\n"
            "Select-link queries specify a name, link IDs, and AB, BA, or both directions. Reuse a "
            "name to combine directions. Skims are saved as <result_name>_<class_name>.omx with "
            "final and blended cores unless you choose one with field:final or field:blended. "
            "Optional outputs include a select-link OD matrix and flows table (both named "
            "<result_name>_sl by default) and a layer of links joined to flows. Cancellation stops before "
            "saving once computation finishes. Existing outputs are not overwritten."
        )

    def _configuration(self, parameters, context):
        vdf = self.parameterAsString(parameters, self.VDF, context).lower()
        assignment = {
            "algorithm": self.parameterAsString(parameters, self.ALGORITHM, context),
            "max_iter": self.parameterAsInt(parameters, self.MAX_ITERATIONS, context),
            "rgap": self.parameterAsDouble(parameters, self.RELATIVE_GAP, context),
            "vdf": vdf,
            "vdf_parameters": self._vdf_parameters(vdf, parameters, context),
            "capacity_field": self.parameterAsString(parameters, self.CAPACITY_FIELD, context),
            "time_field": self.parameterAsString(parameters, self.TIME_FIELD, context),
            "result_name": self.parameterAsString(parameters, self.RESULT_NAME, context),
        }
        traffic_class_values = self.parameterAsMatrix(parameters, self.TRAFFIC_CLASSES, context)
        configuration = {
            "traffic_classes": _traffic_classes(traffic_class_values),
            "assignment": assignment,
        }
        classes = {name: options for item in configuration["traffic_classes"] for name, options in item.items()}
        excluded_values = (
            self.parameterAsMatrix(parameters, self.EXCLUDED_LINKS, context)
            if parameters.get(self.EXCLUDED_LINKS)
            else []
        )
        excluded = excluded_values if _matrix_has_rows(excluded_values) else []
        for name, links in _matrix_rows(excluded, 2, "excluded links"):
            if name not in classes:
                raise TrafficAssignmentError(f"Unknown traffic class '{name}' in excluded links")
            classes[name]["excluded_links"] = [int(link) for link in str(links).split(",") if link.strip()]
        select_link_values = (
            self.parameterAsMatrix(parameters, self.SELECT_LINKS, context) if parameters.get(self.SELECT_LINKS) else []
        )
        select_links = _select_links(select_link_values)
        if select_links:
            configuration["select_links"] = {
                "selection": select_links,
                "output_name": self.parameterAsString(parameters, self.SELECT_LINK_NAME, context)
                or f"{assignment['result_name']}_sl",
                "save_matrix": self.parameterAsBool(parameters, self.SAVE_SELECT_LINK_MATRICES, context),
                "save_result": self.parameterAsBool(parameters, self.SAVE_SELECT_LINK_FLOWS, context),
            }
        return configuration

    def _vdf_parameters(self, vdf, parameters, context):
        try:
            names = VDF_PARAMETERS[vdf]
        except KeyError as error:
            raise TrafficAssignmentError(f"Unknown volume-delay function '{vdf}'") from error
        values = {}
        for name in names:
            value = self.parameterAsString(parameters, name.upper(), context).strip()
            if not value:
                raise TrafficAssignmentError(f"{vdf} requires {name} field or value")
            try:
                value = float(value)
            except ValueError:
                pass
            values[name] = value
        return values


def _traffic_classes(values):
    rows = _matrix_rows(values if _matrix_has_rows(values) else [], 9, "traffic classes")
    traffic_classes = []
    for name, matrix_name, cores, mode, pce, blocked, fixed_cost, vot, skims in rows:
        options = {
            "matrix_name": _required(name, matrix_name, "matrix"),
            "matrix_cores": _comma_separated(cores, name, "matrix cores"),
            "network_mode": _required(name, mode, "mode"),
            "pce": _float(pce, name, "PCE"),
            "blocked_centroid_flows": _boolean(blocked, name, "block centroid flows"),
            "skims": _skim_choices(skims, name),
        }
        if fixed_cost:
            options["fixed_cost"] = str(fixed_cost)
            options["vot"] = _float(vot, name, "value of time")
        traffic_classes.append({_required(name, name, "name"): options})
    if not traffic_classes:
        raise TrafficAssignmentError("At least one traffic class is required")
    return traffic_classes


def traffic_classes_from_project(project) -> list[dict]:
    """Suggest one traffic class per matrix core for a project.

    Matrices do not record their mode. Match core names to mode IDs or names,
    using the first mode if no match is found.
    """
    modes = {mode.mode_id: mode for mode in project.tables.modes}
    modes_by_name = {mode.mode_name.lower(): mode_id for mode_id, mode in modes.items()}
    default_mode = next(iter(modes), "")
    used_names = set()
    traffic_classes = []
    for file_name in project.matrices.list().index:
        with project.matrices.get_matrix(file_name) as store:
            cores = list(store)
        for core in cores:
            name = core
            if name in used_names:
                name = f"{Path(file_name).stem}_{core}"
            used_names.add(name)
            mode_id = _match_mode(core, modes, modes_by_name, default_mode)
            mode = modes.get(mode_id) if mode_id else None
            traffic_classes.append(
                {
                    name: {
                        "matrix_name": file_name,
                        "matrix_cores": [core],
                        "network_mode": mode_id,
                        "pce": getattr(mode, "pce", None) or 1.0,
                        "blocked_centroid_flows": False,
                        "skims": {},
                    }
                }
            )
    return traffic_classes


def _match_mode(core, modes, modes_by_name, default_mode):
    key = core.lower()
    if key in modes:
        return key
    if key in modes_by_name:
        return modes_by_name[key]
    for name, mode_id in modes_by_name.items():
        if key in name or name in key:
            return mode_id
    return default_mode


def _skim_choices(value, class_name):
    choices = {}
    for item in _comma_separated(value, class_name, "skims", required=False):
        field, separator, kind = item.partition(":")
        kinds = [kind.strip().lower()] if separator else ["final", "blended"]
        if not field.strip() or any(kind not in {"final", "blended"} for kind in kinds):
            raise TrafficAssignmentError(f"Traffic class '{class_name}' has invalid skim '{item}'")
        selected = choices.setdefault(field.strip(), [])
        selected.extend(kind for kind in kinds if kind not in selected)
    return choices


def _select_links(values):
    if not any(value is not None and str(value).strip() for value in values):
        return {}
    selections = {}
    directions = {"ab": 1, "ba": -1, "both": 0}
    for name, link_ids, direction in _matrix_rows(values, 3, "select-link queries"):
        direction_key = str(direction).strip().lower()
        if direction_key not in directions:
            raise TrafficAssignmentError(f"Select-link query '{name}' has invalid direction '{direction}'")
        query_name = str(name or "").strip()
        if not query_name:
            raise TrafficAssignmentError("Select-link queries require a name")
        try:
            selections.setdefault(query_name, []).extend(
                (int(link_id), directions[direction_key]) for link_id in str(link_ids).split(",")
            )
        except ValueError as error:
            raise TrafficAssignmentError(f"Select-link query '{name}' has invalid link IDs") from error
    return selections


def _matrix_has_rows(values):
    """Ignore empty QGIS matrix cells: None, NULL or empty strings, depending on Qt."""
    if values is None:
        return False
    return any(value is not None and str(value).strip() not in ("", "NULL", "None") for value in values)


def _matrix_rows(values, columns, description):
    if len(values) % columns:
        raise TrafficAssignmentError(f"The {description} table has incomplete rows")
    return [values[index : index + columns] for index in range(0, len(values), columns)]


def _required(name, value, description):
    if value is None or not str(value).strip():
        raise TrafficAssignmentError(f"Traffic class '{name}' requires {description}")
    return str(value).strip()


def _comma_separated(value, name, description, required=True):
    values = [item.strip() for item in str(value or "").split(",") if item.strip()]
    if required and not values:
        raise TrafficAssignmentError(f"Traffic class '{name}' requires {description}")
    return values


def _float(value, name, description):
    try:
        return float(value)
    except (TypeError, ValueError) as error:
        raise TrafficAssignmentError(f"Traffic class '{name}' has invalid {description}") from error


def _boolean(value, name, description):
    if str(value).lower() in {"true", "1", "yes"}:
        return True
    if str(value).lower() in {"false", "0", "no", ""}:
        return False
    raise TrafficAssignmentError(f"Traffic class '{name}' has invalid {description}")
