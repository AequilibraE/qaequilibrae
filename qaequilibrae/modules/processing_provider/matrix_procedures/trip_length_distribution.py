from contextlib import ExitStack
from math import ceil, floor, log10

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from qgis.core import (
    QgsProcessingException,
    QgsProcessingParameterFileDestination,
    QgsProcessingParameterString,
)

from ..project import borrow_project
from ..project_algorithm import ProjectAlgorithm


class TripLengthDistribution(ProjectAlgorithm):
    algorithm_name = "Trip length distribution"
    display_name = "Trip length distribution"
    translate_algorithm_name = True
    group_name = "Data"
    group_id = "data"

    def initAlgorithm(self, configuration=None):
        self.add_project_folder_parameter()
        self.addParameter(QgsProcessingParameterString("demand_mat_name", self.tr("Demand matrix")))
        self.addParameter(QgsProcessingParameterString("demand_mat_core", self.tr("Demand matrix core")))
        self.addParameter(QgsProcessingParameterString("skim_mat_name", self.tr("Skim matrix")))
        self.addParameter(QgsProcessingParameterString("skim_mat_core", self.tr("Skim matrix core")))
        self.addParameter(QgsProcessingParameterString("plot_name", self.tr("Plot name"), optional=True))
        self.addParameter(
            QgsProcessingParameterFileDestination(
                "file_path",
                self.tr("File path"),
                fileFilter="PNG (*.png)",
            )
        )

    def processAlgorithm(self, parameters, context, feedback):
        with ExitStack() as resources:
            project = resources.enter_context(borrow_project(self.project_folder(parameters, context)))
            matrices = project.matrices

            selected = {}
            for kind in ("demand", "skim"):
                file_name = self.parameterAsString(parameters, f"{kind}_mat_name", context)
                if not file_name.endswith(".omx"):
                    file_name += ".omx"
                store = resources.enter_context(matrices.get_matrix(file_name))
                core = parameters[f"{kind}_mat_core"]
                if core not in store:
                    raise QgsProcessingException(f"{kind.title()} matrix core {core!r} not found in {list(store)}")
                selected[kind] = (store.index, store[core])
            demand_index, demand = selected["demand"]
            skim_index, skim = selected["skim"]
            if not np.array_equal(demand_index, skim_index):
                raise QgsProcessingException(self.tr("Demand and skim matrix zone indices must match"))

            figure, axis = plt.subplots()
            resources.callback(plt.close, figure)
            zone_scale = floor(len(skim_index) / 10)
            bin_count = max(2, floor(log10(len(skim_index)) * zone_scale))
            counts, bin_edges, _ = axis.hist(
                np.nan_to_num(skim.ravel(), nan=0),
                bins=bin_count,
                weights=np.nan_to_num(demand.ravel()),
                density=False,
                facecolor="#146DB3",
                alpha=0.75,
            )

            histogram = pd.DataFrame([counts[1:], bin_edges[1:]]).transpose().fillna(0)
            histogram.columns = ["trips", "position"]
            histogram["cumsum"] = histogram["trips"].cumsum()
            histogram["rate"] = histogram["cumsum"] / histogram["trips"].sum()
            if histogram["rate"].min() == histogram["rate"].max():
                limit_right = ceil(histogram["position"].values[-1])
            else:
                limit_right = ceil(histogram[histogram["rate"] <= 0.99]["position"].values[-1])

            axis.set_xlim(left=0, right=limit_right)
            axis.set_ylim(bottom=0, top=ceil(max(counts[1:]) * 1.1))
            axis.set_xlabel("Trip length")
            axis.set_ylabel("Trips")
            axis.set_title(parameters.get("plot_name", "Trip length distribution"))
            figure.savefig(parameters["file_path"])

        return {"Output": f"Success: TLD plot saved in {parameters['file_path']}"}

    def shortHelpString(self):
        return self.tr("Creates a trip-length distribution histogram in the output folder.")
