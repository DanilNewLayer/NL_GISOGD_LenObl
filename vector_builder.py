# -*- coding: utf-8 -*-
"""Сборка векторных слоёв QGIS из GeoJSON WFS ГИСОГД ЛО.

Поля переносятся как есть, латиницей и по отдельности — в точности как
возвращает GeoServer, без служебных полей и без переименований.
"""

from __future__ import annotations

import json
from typing import Dict, List

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsJsonUtils,
    QgsMemoryProviderUtils,
    QgsPalLayerSettings,
    QgsTextBufferSettings,
    QgsTextFormat,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QVariant
from qgis.PyQt.QtGui import QColor, QFont

from .catalog import Layer

CRS = "EPSG:3857"


def geometry_family(geometry: dict) -> str:
    geom_type = str((geometry or {}).get("type") or "")
    if geom_type in ("Polygon", "MultiPolygon"):
        return "polygon"
    if geom_type in ("LineString", "MultiLineString"):
        return "line"
    if geom_type in ("Point", "MultiPoint"):
        return "point"
    return ""


def _geometry_from_json(geometry: dict) -> QgsGeometry:
    raw = json.dumps(geometry, ensure_ascii=False)
    try:
        return QgsJsonUtils.geometryFromGeoJson(raw)
    except AttributeError:
        feature = {
            "type": "Feature",
            "geometry": geometry,
            "properties": {},
        }
        parsed = QgsJsonUtils.stringToFeatureList(
            json.dumps(feature, ensure_ascii=False)
        )
        return parsed[0].geometry() if parsed else QgsGeometry()


def _field_type(values) -> int:
    non_null = [value for value in values if value is not None]
    if non_null and all(isinstance(value, bool) for value in non_null):
        return QVariant.Bool
    if non_null and all(
        isinstance(value, int) and not isinstance(value, bool)
        for value in non_null
    ):
        return QVariant.LongLong
    if non_null and all(
        isinstance(value, (int, float)) and not isinstance(value, bool)
        for value in non_null
    ):
        return QVariant.Double
    return QVariant.String


def _collect_properties(features: List[dict]) -> List[str]:
    keys: List[str] = []
    for feature in features:
        for key in (feature.get("properties") or {}):
            if key not in keys:
                keys.append(key)
    return keys


def _build_fields(features: List[dict]) -> QgsFields:
    fields = QgsFields()
    for key in _collect_properties(features):
        values = [
            (feature.get("properties") or {}).get(key)
            for feature in features
        ]
        fields.append(QgsField(str(key), _field_type(values)))
    return fields


def _wkb_type(family: str):
    return {
        "polygon": QgsWkbTypes.Type.MultiPolygon,
        "line": QgsWkbTypes.Type.MultiLineString,
        "point": QgsWkbTypes.Type.MultiPoint,
    }[family]


def _style_for(family: str):
    if family == "polygon":
        return QColor("#00538a"), QColor("#00395f")
    if family == "line":
        return QColor("#00538a"), QColor("#00538a")
    return QColor("#00538a"), QColor("#00395f")


def _apply_style(vector: QgsVectorLayer, family: str) -> None:
    from qgis.core import QgsFillSymbol, QgsLineSymbol, QgsMarkerSymbol

    fill, outline = _style_for(family)
    fill.setAlpha(90)
    if family == "polygon":
        symbol = QgsFillSymbol.createSimple(
            {
                "color": fill.name(QColor.NameFormat.HexArgb),
                "outline_color": outline.name(),
                "outline_width": "0.26",
                "outline_style": "solid",
            }
        )
    elif family == "line":
        symbol = QgsLineSymbol.createSimple(
            {"color": outline.name(), "width": "0.6", "line_style": "solid"}
        )
    else:
        symbol = QgsMarkerSymbol.createSimple(
            {
                "name": "circle",
                "color": fill.name(QColor.NameFormat.HexArgb),
                "outline_color": outline.name(),
                "outline_width": "0.2",
                "size": "2.4",
            }
        )
    vector.renderer().setSymbol(symbol)


def _apply_labels(vector: QgsVectorLayer, fields: QgsFields, family: str) -> None:
    label_field = None
    for candidate in ("name", "class_name", "zonename", "label_name"):
        if candidate in fields.names():
            label_field = candidate
            break
    if label_field is None:
        return
    settings = QgsPalLayerSettings()
    settings.fieldName = label_field
    settings.isExpression = False
    settings.displayAll = False
    settings.obstacle = True
    settings.priority = 5
    settings.placement = (
        QgsPalLayerSettings.Placement.AroundPoint
        if family == "point"
        else QgsPalLayerSettings.Placement.OverPoint
    )
    text_format = QgsTextFormat()
    text_format.setFont(QFont("Arial", 8))
    text_format.setSize(8)
    text_format.setColor(QColor("#1f2d1f"))
    buffer = QgsTextBufferSettings()
    buffer.setEnabled(True)
    buffer.setSize(1.0)
    buffer.setColor(QColor("#ffffff"))
    text_format.setBuffer(buffer)
    settings.setFormat(text_format)
    vector.setLabeling(QgsVectorLayerSimpleLabeling(settings))
    vector.setLabelsEnabled(True)


def build_vector_layers(layer: Layer, features: List[dict]) -> List[QgsVectorLayer]:
    groups: Dict[str, List[dict]] = {"polygon": [], "line": [], "point": []}
    for feature in features:
        family = geometry_family(feature.get("geometry") or {})
        if family:
            groups[family].append(feature)

    result: List[QgsVectorLayer] = []
    multi = sum(1 for family, items in groups.items() if items) > 1
    crs = QgsCoordinateReferenceSystem(CRS)

    for family in ("polygon", "line", "point"):
        items = groups[family]
        if not items:
            continue
        fields = _build_fields(items)
        suffix = ""
        if multi:
            suffix = {
                "polygon": " — полигоны",
                "line": " — линии",
                "point": " — точки",
            }[family]
        name = f"{layer.title} — охват{suffix}"
        vector = QgsMemoryProviderUtils.createMemoryLayer(
            name, fields, _wkb_type(family), crs, False
        )
        if vector is None:
            continue
        out_features = []
        for item in items:
            geometry = _geometry_from_json(item.get("geometry") or {})
            if geometry.isNull() or geometry.isEmpty():
                continue
            if family == "polygon" and geometry.isMultipart() is False:
                geometry.convertToMultiType()
            feature = QgsFeature(fields)
            feature.setGeometry(geometry)
            props = item.get("properties") or {}
            for key in fields.names():
                feature.setAttribute(key, props.get(key))
            out_features.append(feature)
        if not out_features:
            continue
        vector.dataProvider().addFeatures(out_features)
        vector.updateExtents()
        vector.setCustomProperty("gisogd_source_layer", layer.name)
        vector.setCustomProperty("gisogd_extent_layer", True)
        _apply_style(vector, family)
        _apply_labels(vector, fields, family)
        result.append(vector)
    return result
