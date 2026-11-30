import numpy as np
from qgis.PyQt.QtCore import QMetaType
from qgis.core import QgsVectorLayer, QgsProject, QgsField, QgsFeature, QgsFeatureRequest, QgsSimpleLineSymbolLayer

from qaequilibrae.modules.common_tools.auxiliary_functions import get_vector_layer_by_name


def plot_results(results, from_node, to_node, link_layer):
    links = set_links_width(results)

    ids = ",".join(str(int(link)) for link in links)
    selected_features = (
        link_layer.getFeatures(QgsFeatureRequest().setFilterExpression(f'"link_id" IN ({ids})')) if ids else ()
    )

    temp_layer_name = f"route_set-{from_node}-{to_node}"

    temp_layer = get_vector_layer_by_name(temp_layer_name)
    is_new = temp_layer is None
    if is_new:
        temp_layer = QgsVectorLayer(f"LineString?crs={link_layer.crs().authid()}", temp_layer_name, "memory")
        temp_layer.dataProvider().addAttributes(
            [QgsField("link_id", QMetaType.Type.QString), QgsField("probability", QMetaType.Type.Double)]
        )
        temp_layer.updateFields()
    provider = temp_layer.dataProvider()
    if not is_new:
        provider.truncate()

    features = []
    for feature in selected_features:
        link_id = feature["link_id"]
        feat = QgsFeature()
        feat.setGeometry(feature.geometry())
        feat.setAttributes([link_id, links[link_id]])
        features.append(feat)

    provider.addFeatures(features)

    temp_layer.updateExtents()
    if is_new:
        symbol = temp_layer.renderer().symbol()
        symbol.appendSymbolLayer(create_style())
        symbol.deleteSymbolLayer(0)
        QgsProject.instance().addMapLayer(temp_layer)
    else:
        temp_layer.triggerRepaint()


def set_links_width(results):
    links = {}
    for _, rec in results.iterrows():
        for lnk in rec["route set"]:
            link = abs(lnk)
            if link not in links:
                links[link] = 0
            links[link] += rec["probability"]

    return links


def create_style():
    r, g, b = np.random.randint(0, 256, (1, 3)).tolist()[0]

    symbol_layer = QgsSimpleLineSymbolLayer.create({})
    props = symbol_layer.properties()
    props["width_dd_expression"] = 'coalesce(scale_linear("probability", 0, 1, 0, 2), 0)'
    props["color_dd_expression"] = f"color_rgb({r}, {g}, {b})"
    symbol_layer = QgsSimpleLineSymbolLayer.create(props)

    return symbol_layer
