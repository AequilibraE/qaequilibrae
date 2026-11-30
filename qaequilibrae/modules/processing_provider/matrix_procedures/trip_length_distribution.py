from contextlib import ExitStack
from math import ceil, floor, log10

import matplotlib.pyplot as plt
import numpy as np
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
            selected = {}
            index = None
            for kind in ("demand", "skim"):
                name = self.parameterAsString(parameters, f"{kind}_mat_name", context)
                core = self.parameterAsString(parameters, f"{kind}_mat_core", context)
                matrix = project.matrices.get_matrix(name, subset=[core], sparse=False)
                if index is not None and not np.array_equal(index, matrix.index):
                    raise QgsProcessingException(self.tr("Demand and skim matrices must have the same zone order"))
                index = matrix.index
                selected[kind] = matrix[core]
            demand, skim = selected["demand"], selected["skim"]

            figure, axis = plt.subplots()
            resources.callback(plt.close, figure)
            zone_count = skim.shape[0]
            zone_scale = floor(zone_count / 10)
            bin_count = max(1, floor(log10(max(zone_count, 1)) * zone_scale))
            counts, bin_edges, _ = axis.hist(
                np.nan_to_num(skim.ravel(), nan=0),
                bins=bin_count,
                weights=np.nan_to_num(demand.ravel()),
                density=False,
                facecolor="#146DB3",
                alpha=0.75,
            )

            counts = np.asarray(counts)
            # Ignore the first bin when scaling the axes to keep short trips from hiding the tail.
            tail = counts[1:] if len(counts) > 1 else counts
            total = tail.sum()
            if total > 0:
                cutoff = np.searchsorted(tail.cumsum(), 0.99 * total)
                right_edge = bin_edges[len(counts) - len(tail) + cutoff + 1]
            else:
                right_edge = bin_edges[-1]

            axis.set_xlim(left=0, right=max(1, ceil(right_edge)))
            axis.set_ylim(bottom=0, top=max(1, ceil(tail.max() * 1.1)))
            axis.set_xlabel("Trip length")
            axis.set_ylabel("Trips")
            axis.set_title(parameters.get("plot_name", "Trip length distribution"))
            figure.savefig(parameters["file_path"])

        return {"Output": f"Success: TLD plot saved in {parameters['file_path']}"}

    def shortHelpString(self):
        return self.tr("Creates a trip-length distribution histogram in the output folder.")
