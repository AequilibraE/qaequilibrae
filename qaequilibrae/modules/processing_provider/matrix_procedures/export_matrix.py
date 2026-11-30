from pathlib import Path
from shutil import copyfile

from qgis.core import Qgis, QgsProcessingException, QgsProcessingParameterEnum, QgsProcessingParameterFile

from qaequilibrae.modules.processing_provider.project_algorithm import ProcessingAlgorithm


def export_matrix_csv(path, index, cores):
    import pandas as pd
    from scipy.sparse import coo_array

    frames = []
    for name, values in cores.items():
        entries = coo_array(values)
        data = {"row": index[entries.row], "column": index[entries.col], name: entries.data}
        frames.append(pd.DataFrame(data).set_index(["row", "column"]))
    if not frames:
        raise ValueError("The matrix file has no cores")
    pd.concat(frames, axis=1).to_csv(path)


class ExportMatrix(ProcessingAlgorithm):
    algorithm_name = "exportmatrices"
    display_name = "Export matrices"
    group_name = "Data"
    group_id = "data"

    def initAlgorithm(self, configuration=None):
        self.addParameter(
            QgsProcessingParameterFile(
                "matrix_path",
                self.tr("Matrix path"),
                behavior=Qgis.ProcessingFileParameterBehavior.File,
            )
        )
        self.addParameter(
            QgsProcessingParameterFile(
                "file_path",
                self.tr("File path"),
                behavior=Qgis.ProcessingFileParameterBehavior.Folder,
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                "output_format",
                self.tr("File format"),
                options=[".csv", ".omx"],
                defaultValue=".csv",
            )
        )

    def processAlgorithm(self, parameters, context, feedback):
        from aequilibrae.matrix import from_file

        output_format = ("csv", "omx")[parameters["output_format"]]
        matrix_path = Path(parameters["matrix_path"])

        if matrix_path.suffix.lower() != ".omx":
            raise QgsProcessingException(self.tr("Only OpenMatrix (*.omx) files can be exported"))

        dst_path = Path(parameters["file_path"]) / f"{matrix_path.stem}.{output_format}"
        if output_format == "omx":
            copyfile(matrix_path, dst_path)
        else:
            with from_file(matrix_path, store=True) as matrix:
                try:
                    export_matrix_csv(dst_path, matrix.index, matrix)
                except ValueError as error:
                    raise QgsProcessingException(str(error)) from error

        return {"Output": str(dst_path)}

    def shortHelpString(self):
        return self.tr("Exports an existing *.omx matrix file into *.csv or *.omx")
