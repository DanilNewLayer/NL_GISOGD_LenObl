# -*- coding: utf-8 -*-
"""Константы плагина NL_GISOGD_LenObl."""

from __future__ import annotations

PLUGIN_NAME = "NL_GISOGD_LenObl"
PLUGIN_VERSION = "1.0.0"
PLUGIN_TITLE = "Слои ГИСОГД ЛО"

MENU_NAME = "&Модули newlayer.ru"
GROUP_NAME = "ГИСОГД Ленинградской области"
EXTENT_GROUP = "ГИСОГД ЛО — по охвату"
PREFIX = "nl_gisogd_lenobl"

HOMEPAGE = "https://github.com/DanilNewLayer/NL_GISOGD_LenObl#readme"
BRAND_URL = "https://newlayer.ru/"
REPOSITORY = "https://github.com/DanilNewLayer/NL_GISOGD_LenObl"
TRACKER = "https://github.com/DanilNewLayer/NL_GISOGD_LenObl/issues"
SITE_URL = "https://gisogd.lenobl.ru/app/7/search"

FOOTER_TEXT = "разработано в градостроительной мастерской «Новый слой»"

# Публичный каталог приложения «Поиск» ГИСОГД ЛО.
API_BASE = "https://gisogd.lenobl.ru"
CATALOG_URL = API_BASE + "/api/layers/7"

# GeoServer ГИСОГД ЛО. GetCapabilities и DescribeFeatureType публичны,
# а GetMap/GetFeature требуют Basic-авторизацию. Открытую учётную запись
# портал публикует в каталоге слоёв; плагин получает её во время работы
# (см. credentials.py) и не хранит в исходном коде.
WMS_URL = API_BASE + "/geoserver/wms"
WFS_URL = API_BASE + "/geoserver/wfs"

# WFS-параметры выборки «поиск в полигоне».
WFS_VERSION = "1.1.0"
WFS_CRS = "EPSG:3857"
GEOMETRY_FIELD = "geom"
FEATURE_LIMIT = 1000
SPLIT_THRESHOLD = 900
WORKERS = 4
MAX_REQUESTS_PER_LAYER = 800
MAX_DEPTH = 10
MIN_TILE_SIZE = 20.0

REQUEST_TIMEOUT = 45

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
