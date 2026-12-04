from string import ascii_letters

from qgis.core import Qgis, QgsProcessingException, QgsProcessingMultiStepFeedback, QgsProcessingParameterField
from qgis.core import QgsProcessingParameterVectorLayer

from qaequilibrae.modules.common_tools import geodataframe_from_layer

from ..project import open_project
from ..project_algorithm import ProjectAlgorithm


class AddLinksFromLayer(ProjectAlgorithm):
    algorithm_name = "addlinksfromlayer"
    display_name = "Add links from layer to project"
    group_name = "Model building"
    group_id = "model_building"

    PROJECT_PATH = "project_path"

    def initAlgorithm(self, configuration=None):
        self.add_project_folder_parameter(self.PROJECT_PATH)
        self.addParameter(
            QgsProcessingParameterVectorLayer(
                "links",
                self.tr("Links"),
                types=[Qgis.ProcessingSourceType.VectorLine],
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                "direction",
                self.tr("Direction"),
                type=Qgis.ProcessingFieldParameterDataType.Numeric,
                parentLayerParameterName="links",
                allowMultiple=False,
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                "link_type",
                self.tr("Link type"),
                type=Qgis.ProcessingFieldParameterDataType.String,
                parentLayerParameterName="links",
                allowMultiple=False,
            )
        )
        self.addParameter(
            QgsProcessingParameterField(
                "modes",
                self.tr("Modes"),
                type=Qgis.ProcessingFieldParameterDataType.String,
                parentLayerParameterName="links",
                allowMultiple=False,
            )
        )

    def processAlgorithm(self, parameters, context, feedback):
        feedback = QgsProcessingMultiStepFeedback(5, feedback)
        feedback.pushInfo(self.tr("Opening project"))

        project_path = parameters.get(self.PROJECT_PATH) or self.project_folder(parameters, context, self.PROJECT_PATH)
        with open_project(project_path) as project:
            feedback.pushInfo(self.tr("Importing links layer"))

            layer = self.parameterAsVectorLayer(parameters, "links", context)
            if layer is None:
                raise QgsProcessingException(self.tr("Links layer could not be loaded"))
            gdf = geodataframe_from_layer(layer).infer_objects()

            columns = [parameters["link_type"], parameters["direction"], parameters["modes"], "geometry"]
            gdf = gdf[columns]
            gdf.columns = ["link_type", "direction", "modes", "geometry"]

            all_modes = set("".join(gdf["modes"].unique()))
            modes = project.tables.modes
            for mode_id in sorted(all_modes - {mode.mode_id for mode in modes}):
                modes.insert(
                    mode_id=mode_id,
                    mode_name=mode_id,
                    description="Mode automatically added during project creation from layers",
                )

            all_link_types = gdf["link_type"].unique()
            link_types = project.tables.link_types
            current_link_types = {link_type.link_type for link_type in link_types}
            letters = link_types.available_ids(list(ascii_letters))
            for link_type_name in all_link_types:
                if link_type_name in current_link_types:
                    continue
                if not letters:
                    raise QgsProcessingException(self.tr("No unused link type identifiers are available"))
                link_types.insert(
                    link_type_id=letters.pop(0),
                    link_type=link_type_name,
                    description="Link type automatically added during project creation from layers",
                )

            feedback.pushInfo(self.tr("Adding links"))
            links = project.tables.links
            for _, record in gdf.iterrows():
                if feedback.isCanceled():
                    break
                links.insert(
                    direction=int(record.direction),
                    modes=record.modes,
                    link_type=record.link_type,
                    geometry=record.geometry,
                )
            link_count = project.tables.count_links()

        feedback.pushInfo(self.tr("Closing project"))
        return {"Output": link_count}

    def shortHelpString(self):
        return self.tr("Adds links from a layer to an existing AequilibraE project.")
