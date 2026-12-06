# -*- coding: utf-8 -*-
"""Создание растровых (WMS) слоёв ГИСОГД ЛО."""

from __future__ import annotations

from typing import Dict, Optional

from qgis.core import (
    QgsLayerTreeGroup,
    QgsProject,
    QgsRasterLayer,
)

from . import config, credentials
from .catalog import Layer


def unique_layer_name(base: str) -> str:
    project = QgsProject.instance()
    existing = {layer.name() for layer in project.mapLayers().values()}
    if base not in existing:
        return base
    index = 2
    while f"{base} ({index})" in existing:
        index += 1
    return f"{base} ({index})"


def prepare_groups(titles) -> tuple:
    root = QgsProject.instance().layerTreeRoot()
    group = root.findGroup(config.GROUP_NAME)
    if group is None:
        group = root.insertGroup(0, config.GROUP_NAME)
    subgroups: Dict[str, QgsLayerTreeGroup] = {}
    for title in titles:
        subgroup = group.findGroup(title)
        if subgroup is None:
            subgroup = group.addGroup(title)
        subgroups[title] = subgroup
    return group, subgroups


def _wms_uri(layer: Layer) -> str:
    # QGIS WMS поддерживает Basic-авторизацию через username/password в URI.
    login, secret = credentials.get_credentials()
    return (
        f"url={config.WMS_URL}"
        f"&username={login}"
        f"&password={secret}"
        f"&layers={layer.name}"
        "&styles="
        "&format=image/png"
        f"&crs={config.WFS_CRS}"
        "&dpiMode=7&featureCount=10&transparent=true"
    )


def create_wms_layer(layer: Layer) -> Optional[QgsRasterLayer]:
    name = unique_layer_name(layer.title)
    uri = _wms_uri(layer)
    raster = QgsRasterLayer(uri, name, "wms")
    if not raster.isValid():
        return None
    raster.setCustomProperty("gisogd_layer", layer.name)
    return raster


def add_wms_layer(raster: QgsRasterLayer, group: QgsLayerTreeGroup,
                  index: int) -> None:
    QgsProject.instance().addMapLayer(raster, False)
    group.insertLayer(index, raster)
