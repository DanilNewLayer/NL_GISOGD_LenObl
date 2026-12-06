# -*- coding: utf-8 -*-
"""NL_GISOGD_LenObl — слои ГИСОГД Ленинградской области."""


def classFactory(iface):  # noqa: N802
    from .plugin import GisogdLenOblPlugin

    return GisogdLenOblPlugin(iface)
