import importlib.util as iutil

from qgis.core import QgsProcessingException

from ..project import open_project
from ..project_algorithm import ProjectAlgorithm


class NetworkSimplifier(ProjectAlgorithm):
    algorithm_name = "Network simplifier"
    display_name = "Network simplifier"
    translate_algorithm_name = True
    group_name = "Model building"
    group_id = "model_building"

    def initAlgorithm(self, configuration=None):
        self.add_project_folder_parameter()

    def processAlgorithm(self, parameters, context, feedback):
        project_folder = self.project_folder(parameters, context)

        if iutil.find_spec("aequilibrae") is None:
            raise QgsProcessingException(self.tr("AequilibraE module not found"))

        from aequilibrae.project import NetworkSimplifier

        try:
            with open_project(project_folder) as project:
                return self._simplify(project, project_folder, feedback, NetworkSimplifier)
        except Exception as error:
            raise QgsProcessingException(
                self.tr(f"{project_folder} does not contain an AequilibraE model: {error}")
            ) from error

    def _simplify(self, project, project_folder, feedback, network_simplifier):
        tables = project.tables
        links_before = tables.count_links()
        nodes_before = tables.count_nodes()
        if links_before:
            network = project.road.build_network(modes=["c"])
            centroids = None if network.centroids is not None else network.mapping.node_ids[:1]
            graph = network.build_graph("c", "distance", centroids=centroids, compact=True, block_centroid_flows=False)
            feedback.pushInfo("Simplify network")
            network_simplifier(project).simplify(graph)

        links_after = tables.count_links()
        nodes_after = tables.count_nodes()

        feedback.pushInfo(f"Project closed in {project_folder}")

        summary = f"This project initially had {links_before} links and {nodes_before} nodes"
        summary += f"\nNow it has {links_after} links and {nodes_after} nodes."
        feedback.pushInfo(summary)

        return {"Output": "Ok."}

    def shortHelpString(self):
        return self.tr("Simplifies the network by merging links and removing intermediate nodes.")
