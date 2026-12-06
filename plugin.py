# -*- coding: utf-8 -*-
"""Точка входа плагина NL_GISOGD_LenObl."""

from __future__ import annotations

import os

from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction

from . import config
from .dialog import GisogdLenOblDialog


class GisogdLenOblPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.action = None
        self.dialog = None

    def initGui(self):  # noqa: N802
        icon_path = os.path.join(os.path.dirname(__file__), "icon.png")
        icon = QIcon(icon_path) if os.path.exists(icon_path) else QIcon()
        self.action = QAction(icon, config.PLUGIN_TITLE, self.iface.mainWindow())
        self.action.setToolTip(
            "Слои ГИСОГД Ленинградской области: растровые (WMS) и "
            "векторные (WFS) с атрибутами"
        )
        self.action.triggered.connect(self.run)
        self.iface.addPluginToMenu(config.MENU_NAME, self.action)
        self.iface.addToolBarIcon(self.action)

    def unload(self):
        if self.action is not None:
            self.iface.removePluginMenu(config.MENU_NAME, self.action)
            self.iface.removeToolBarIcon(self.action)
            self.action = None
        if self.dialog is not None:
            self.dialog.close()
            self.dialog = None

    def run(self):
        if self.dialog is None:
            self.dialog = GisogdLenOblDialog(self.iface)
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()


def classFactory(iface):  # noqa: N802
    return GisogdLenOblPlugin(iface)
