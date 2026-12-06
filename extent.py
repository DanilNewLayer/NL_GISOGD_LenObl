# -*- coding: utf-8 -*-
"""Охват карты или слоя в EPSG:3857."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Tuple

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsProject,
    QgsRectangle,
)

BBox = Tuple[float, float, float, float]
WORK_CRS = "EPSG:3857"


class ExtentError(Exception):
    pass


@dataclass
class ExtentInfo:
    bbox: BBox
    source: str

    @property
    def width_km(self) -> float:
        return max(0.0, self.bbox[2] - self.bbox[0]) / 1000.0

    @property
    def height_km(self) -> float:
        return max(0.0, self.bbox[3] - self.bbox[1]) / 1000.0

    @property
    def area_km2(self) -> float:
        return self.width_km * self.height_km


def _transform_rect(rect: QgsRectangle, source_crs) -> QgsRectangle:
    target = QgsCoordinateReferenceSystem(WORK_CRS)
    if not source_crs.isValid():
        raise ExtentError("не определена система координат источника")
    transform = QgsCoordinateTransform(
        source_crs, target, QgsProject.instance()
    )
    try:
        transformed = transform.transformBoundingBox(rect)
    except Exception as exc:  # noqa: BLE001
        raise ExtentError(f"не удалось пересчитать охват: {exc}") from exc
    if transformed.isEmpty() or not math.isfinite(transformed.xMinimum()):
        raise ExtentError("пустой охват после пересчёта")
    return transformed


def _to_info(rect: QgsRectangle, source: str) -> ExtentInfo:
    bbox = (
        rect.xMinimum(),
        rect.yMinimum(),
        rect.xMaximum(),
        rect.yMaximum(),
    )
    if bbox[2] <= bbox[0] or bbox[3] <= bbox[1]:
        raise ExtentError("нулевая ширина или высота охвата")
    return ExtentInfo(bbox, source)


def canvas_extent(iface) -> ExtentInfo:
    canvas = iface.mapCanvas()
    rect = canvas.extent()
    crs = canvas.mapSettings().destinationCrs()
    return _to_info(_transform_rect(rect, crs), "Текущее окно карты")


def layer_extent(layer) -> ExtentInfo:
    if layer is None:
        raise ExtentError("слой не выбран")
    rect = layer.extent()
    if rect.isEmpty():
        raise ExtentError("у слоя нет охвата")
    return _to_info(
        _transform_rect(rect, layer.crs()),
        f"Охват слоя: {layer.name()}",
    )


def bbox_size_text(info: ExtentInfo) -> str:
    return (
        f"{info.width_km:.2f} × {info.height_km:.2f} км · "
        f"{info.area_km2:.2f} км²"
    )


def estimate_tiles(info: ExtentInfo, tile_size_m: float = 2000.0) -> int:
    cols = max(1, math.ceil((info.bbox[2] - info.bbox[0]) / tile_size_m))
    rows = max(1, math.ceil((info.bbox[3] - info.bbox[1]) / tile_size_m))
    return cols * rows


def project_layers() -> list:
    return [
        layer for layer in QgsProject.instance().mapLayers().values()
        if layer is not None and layer.isValid() and not layer.extent().isEmpty()
    ]
