# -*- coding: utf-8 -*-
"""Окно NL_GISOGD_LenObl в стиле серии NL_ (как у NL_FGISLK_Layers)."""

from __future__ import annotations

import contextlib
import os

from qgis.core import QgsProject, QgsSettings
from qgis.PyQt.QtCore import QSize, Qt, QUrl, pyqtSignal
from qgis.PyQt.QtGui import QDesktopServices, QIcon, QPixmap
from qgis.PyQt.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSplitter,
    QTabWidget,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import config, credentials, extent as extent_tools
from .catalog import GROUPS, LAYERS
from .loader import (
    add_wms_layer,
    create_wms_layer,
    prepare_groups,
    unique_layer_name,
)
from .ui import ClickableLabel, apply_theme_text, build_stylesheet, theme_icon
from .vector_builder import build_vector_layers
from .wfs import WfsClient, WfsError, fetch_layer

LAYER_ROLE = Qt.ItemDataRole.UserRole


class LayerListPanel(QWidget):
    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск слоя по названию или имени GeoServer…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        top.addWidget(self.search, 1)
        self.count_label = QLabel("")
        self.count_label.setObjectName("Count")
        top.addWidget(self.count_label)
        layout.addLayout(top)

        self.tree = QTreeWidget()
        self.tree.setObjectName("LayerTree")
        self.tree.setHeaderLabels(["Слой"])
        self.tree.setAlternatingRowColors(True)
        self.tree.setRootIsDecorated(True)
        self.tree.setUniformRowHeights(True)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setStretchLastSection(True)
        self.tree.itemChanged.connect(self._on_item_changed)
        self.tree.setMinimumHeight(260)
        layout.addWidget(self.tree, 1)

        tools = QHBoxLayout()
        tools.setSpacing(4)
        self.all_btn = self._tool("Все", "mActionSelectAll.svg", lambda: self.set_all(True))
        self.none_btn = self._tool("Ничего", "mActionDeselectAll.svg", lambda: self.set_all(False))
        self.expand_btn = self._tool("Развернуть", "mActionExpandTree.svg", self.tree.expandAll)
        self.collapse_btn = self._tool("Свернуть", "mActionCollapseTree.svg", self.tree.collapseAll)
        for button in (self.all_btn, self.none_btn, self.expand_btn, self.collapse_btn):
            tools.addWidget(button)
        tools.addStretch(1)
        layout.addLayout(tools)

        self._fill_tree()

    @staticmethod
    def _tool(text, icon_name, callback):
        button = QToolButton()
        button.setIcon(theme_icon(icon_name) or QIcon())
        button.setText(text)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        button.clicked.connect(callback)
        return button

    def _fill_tree(self):
        for title, items in GROUPS:
            group_item = QTreeWidgetItem([f"{title} ({len(items)})"])
            group_item.setToolTip(0, f"{title}: {len(items)} слоёв")
            group_item.setFlags(
                group_item.flags()
                | Qt.ItemFlag.ItemIsUserCheckable
                | Qt.ItemFlag.ItemIsAutoTristate
            )
            group_item.setCheckState(0, Qt.CheckState.Unchecked)
            font = group_item.font(0)
            font.setBold(True)
            group_item.setFont(0, font)
            self.tree.addTopLevelItem(group_item)
            for layer in items:
                child = QTreeWidgetItem([layer.title])
                child.setFlags(child.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                child.setCheckState(0, Qt.CheckState.Unchecked)
                child.setData(0, LAYER_ROLE, layer)
                hint = f"{layer.name}"
                if layer.cql_filter:
                    hint += f"\nфильтр: {layer.cql_filter}"
                child.setToolTip(0, hint)
                group_item.addChild(child)
        self.tree.collapseAll()
        self._update_count()

    def checked_layers(self):
        chosen = []
        for i in range(self.tree.topLevelItemCount()):
            group_item = self.tree.topLevelItem(i)
            for j in range(group_item.childCount()):
                child = group_item.child(j)
                if child.checkState(0) == Qt.CheckState.Checked:
                    layer = child.data(0, LAYER_ROLE)
                    if layer is not None:
                        chosen.append(layer)
        return chosen

    def checked_count(self):
        return len(self.checked_layers())

    def set_all(self, checked):
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        self.tree.blockSignals(True)
        for i in range(self.tree.topLevelItemCount()):
            group_item = self.tree.topLevelItem(i)
            if group_item.isHidden():
                continue
            for j in range(group_item.childCount()):
                child = group_item.child(j)
                if not child.isHidden():
                    child.setCheckState(0, state)
            group_item.setCheckState(0, state)
        self.tree.blockSignals(False)
        self._update_count()
        self.changed.emit()

    def _filter(self, text):
        needle = text.strip().lower()
        for i in range(self.tree.topLevelItemCount()):
            group_item = self.tree.topLevelItem(i)
            visible = False
            for j in range(group_item.childCount()):
                child = group_item.child(j)
                layer = child.data(0, LAYER_ROLE)
                haystack = " ".join(
                    [child.text(0), layer.name if layer is not None else ""]
                ).lower()
                match = not needle or needle in haystack
                child.setHidden(not match)
                visible = visible or match
            group_item.setHidden(not visible)
            if needle and visible:
                group_item.setExpanded(True)

    def _on_item_changed(self, item, column):
        if column != 0:
            return
        if item.parent() is None:
            state = item.checkState(0)
            if state in (Qt.CheckState.Checked, Qt.CheckState.Unchecked):
                self.tree.blockSignals(True)
                for i in range(item.childCount()):
                    item.child(i).setCheckState(0, state)
                self.tree.blockSignals(False)
        self._update_count()
        self.changed.emit()

    def _update_count(self):
        self.count_label.setText(f"Выбрано {self.checked_count()} из {len(LAYERS)}")


class GisogdLenOblDialog(QDialog):
    def __init__(self, iface, parent=None):
        super().__init__(parent or iface.mainWindow())
        self.iface = iface
        self.loading = False
        self.extent_valid = False
        self._meta = {}
        self._style_refreshed = False
        self._build_meta()
        self.setWindowTitle(f"{config.PLUGIN_NAME} — {config.PLUGIN_TITLE}")
        self.resize(1280, 820)
        self.setMinimumSize(1080, 700)
        icon_path = os.path.join(os.path.dirname(__file__), "icon.png")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        self._build_ui()
        self.setStyleSheet(build_stylesheet(self.palette()))
        apply_theme_text(self)
        self._restore_window_state()
        self._reload_project_layers()
        self._update_extent_info()
        self._reset_checks()
        self._update_actions()
        self._log("ГИСОГД Ленинградской области: gisogd.lenobl.ru.")
        self._log("WMS-слои — отрисовка GeoServer; векторные — WFS по охвату.")
        self._log("Поля атрибутов — латиница, подписи полей — русские.")
        self.status_label.setText("Отметьте слои и выберите режим загрузки.")
        with contextlib.suppress(AttributeError, TypeError):
            self.iface.mapCanvas().extentsChanged.connect(
                self._update_extent_info
            )
        with contextlib.suppress(AttributeError, TypeError):
            QgsProject.instance().layersAdded.connect(
                self._reload_project_layers
            )
            QgsProject.instance().layersRemoved.connect(
                self._reload_project_layers
            )

    def _reset_checks(self):
        for panel in (self.wms_panel, self.vector_panel):
            panel.set_all(False)

    def _build_meta(self):
        for title, items in GROUPS:
            for order, layer in enumerate(items):
                self._meta[layer.name] = (title, order)

    # ------------------------------------------------------------------ UI
    def _build_header(self):
        header = QFrame()
        header.setObjectName("Header")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(18, 12, 18, 12)
        layout.setSpacing(12)
        logo_path = os.path.join(
            os.path.dirname(__file__), "assets", "newlayer_logo.png"
        )
        if os.path.exists(logo_path):
            pixmap = QPixmap(logo_path)
            if not pixmap.isNull():
                pixmap = pixmap.scaledToHeight(
                    48, Qt.TransformationMode.SmoothTransformation
                )
                logo = ClickableLabel()
                logo.setObjectName("Logo")
                logo.setPixmap(pixmap)
                logo.setFixedSize(pixmap.size())
                logo.setCursor(Qt.CursorShape.PointingHandCursor)
                logo.setToolTip("newlayer.ru — градостроительная мастерская «Новый слой»")
                logo.clicked.connect(
                    lambda: QDesktopServices.openUrl(QUrl(config.BRAND_URL))
                )
                layout.addWidget(logo)

        titles = QVBoxLayout()
        titles.setSpacing(1)
        title = QLabel(config.PLUGIN_NAME)
        title.setObjectName("HeaderTitle")
        subtitle = QLabel("Слои и данные ГИСОГД Ленинградской области")
        subtitle.setObjectName("HeaderSubtitle")
        subtitle.setWordWrap(True)
        titles.addWidget(title)
        titles.addWidget(subtitle)
        layout.addLayout(titles, 1)

        link = QLabel(
            f"<a style='color:#ffffff;text-decoration:none;' "
            f"href='{config.SITE_URL}'>gisogd.lenobl.ru</a>"
        )
        link.setObjectName("HeaderLink")
        link.setOpenExternalLinks(True)
        link.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(
            link, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        return header

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 12)
        root.setSpacing(10)
        root.addWidget(self._build_header())

        self.tabs = QTabWidget()
        self.tabs.setObjectName("MainTabs")
        self.tabs.setDocumentMode(True)
        self.tabs.setUsesScrollButtons(False)
        with contextlib.suppress(AttributeError):
            self.tabs.tabBar().setExpanding(False)
            self.tabs.tabBar().setElideMode(Qt.TextElideMode.ElideNone)
        self.tabs.addTab(self._build_wms_tab(), "WMS-слои ГИСОГД ЛО")
        self.tabs.addTab(self._build_vector_tab(), "Векторные слои ГИСОГД ЛО")
        root.addWidget(self.tabs, 1)

        self.log_group = QGroupBox("Журнал")
        log_layout = QVBoxLayout(self.log_group)
        log_layout.setContentsMargins(10, 10, 10, 10)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(900)
        self.log.setMaximumHeight(110)
        log_layout.addWidget(self.log)
        self.log_group.setVisible(False)
        root.addWidget(self.log_group)

        bottom = QHBoxLayout()
        bottom.setSpacing(10)
        self.status_label = QLabel("Отметьте слои и выберите режим загрузки.")
        self.status_label.setObjectName("Hint")
        self.status_label.setWordWrap(True)
        bottom.addWidget(self.status_label, 1)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setFixedWidth(180)
        self.progress.setVisible(False)
        bottom.addWidget(self.progress)
        self.log_btn = QToolButton()
        self.log_btn.setText("Журнал")
        self.log_btn.setCheckable(True)
        self.log_btn.toggled.connect(self.log_group.setVisible)
        bottom.addWidget(self.log_btn)
        signature = QLabel(config.FOOTER_TEXT)
        signature.setObjectName("Footer")
        signature.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        bottom.addWidget(signature)
        root.addLayout(bottom)

    def _build_wms_tab(self):
        tab = QWidget()
        layout = QHBoxLayout(tab)
        layout.setContentsMargins(0, 0, 0, 0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        left = QWidget()
        left.setMinimumWidth(330)
        left.setMaximumWidth(410)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 8, 0)
        left_layout.setSpacing(10)

        how = QGroupBox("Как это работает")
        how_layout = QVBoxLayout(how)
        how_layout.setSpacing(6)
        hint = QLabel(
            "WMS-слои отрисовывает GeoServer портала: цвета, обводки и "
            "подписи совпадают с сайтом."
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        how_layout.addWidget(hint)
        left_layout.addWidget(how)
        left_layout.addStretch(1)
        source = QLabel("Данные: gisogd.lenobl.ru · WMS")
        source.setObjectName("Hint")
        source.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left_layout.addWidget(source)
        splitter.addWidget(left)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(8)
        self.wms_panel = LayerListPanel()
        self.wms_panel.changed.connect(self._update_actions)
        right_layout.addWidget(self.wms_panel, 1)
        self.add_btn = QPushButton("Добавить WMS в проект")
        self.add_btn.setObjectName("Primary")
        self.add_btn.setMinimumHeight(42)
        self.add_btn.setIcon(theme_icon("mActionAddLayer.svg") or QIcon())
        self.add_btn.clicked.connect(self._add_selected)
        right_layout.addWidget(self.add_btn)
        splitter.addWidget(right)

        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([370, 760])
        layout.addWidget(splitter)
        return tab

    def _build_vector_tab(self):
        tab = QWidget()
        layout = QHBoxLayout(tab)
        layout.setContentsMargins(0, 0, 0, 0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        left = QWidget()
        left.setMinimumWidth(340)
        left.setMaximumWidth(420)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 8, 0)
        left_layout.setSpacing(10)
        left_layout.addWidget(self._build_extent_group())
        left_layout.addWidget(self._build_vector_how_group())
        self.extent_btn = QPushButton("Загрузить по охвату")
        self.extent_btn.setObjectName("Primary")
        self.extent_btn.setMinimumHeight(42)
        self.extent_btn.setIcon(theme_icon("mActionAddLayer.svg") or QIcon())
        self.extent_btn.clicked.connect(self._add_by_extent)
        left_layout.addWidget(self.extent_btn)
        left_layout.addStretch(1)
        source = QLabel("Данные: gisogd.lenobl.ru · WFS")
        source.setObjectName("Hint")
        source.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left_layout.addWidget(source)
        splitter.addWidget(left)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(8)
        self.vector_panel = LayerListPanel()
        self.vector_panel.changed.connect(self._update_actions)
        right_layout.addWidget(self.vector_panel, 1)
        splitter.addWidget(right)

        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([390, 740])
        layout.addWidget(splitter)
        return tab

    def _build_extent_group(self):
        group = QGroupBox("Охват загрузки")
        layout = QVBoxLayout(group)
        layout.setSpacing(5)
        self.radio_canvas = QRadioButton("Текущее окно карты")
        self.radio_canvas.setChecked(True)
        self.radio_layer = QRadioButton("Охват слоя")
        self.canvas_hint = QLabel(
            "Видимый прямоугольник карты; координаты переводятся в EPSG:3857."
        )
        self.canvas_hint.setObjectName("Hint")
        self.canvas_hint.setWordWrap(True)
        layout.addWidget(self.radio_canvas)
        layout.addWidget(self.canvas_hint)
        layout.addWidget(self.radio_layer)

        layer_row = QHBoxLayout()
        layer_row.setSpacing(4)
        self.layer_combo = QComboBox()
        self.layer_combo.setMinimumContentsLength(18)
        self.layer_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.layer_combo.currentIndexChanged.connect(self._update_extent_info)
        self.refresh_layers_btn = QToolButton()
        self.refresh_layers_btn.setIcon(theme_icon("mActionRefresh.svg") or QIcon())
        self.refresh_layers_btn.setIconSize(QSize(18, 18))
        self.refresh_layers_btn.clicked.connect(self._reload_project_layers)
        layer_row.addWidget(self.layer_combo, 1)
        layer_row.addWidget(self.refresh_layers_btn)
        layout.addLayout(layer_row)

        self.extent_info = QLabel("")
        self.extent_info.setObjectName("Hint")
        self.extent_info.setWordWrap(True)
        layout.addWidget(self.extent_info)
        mode = QLabel(
            "Режим INTERSECTS: в выборку попадают все объекты, "
            "пересекающие рамку. Фильтр актуальности слоя применяется "
            "автоматически."
        )
        mode.setObjectName("Hint")
        mode.setWordWrap(True)
        layout.addWidget(mode)
        self.radio_canvas.toggled.connect(self._on_extent_mode_changed)
        self.radio_layer.toggled.connect(self._on_extent_mode_changed)
        return group

    def _build_vector_how_group(self):
        group = QGroupBox("Как это работает")
        layout = QVBoxLayout(group)
        layout.setSpacing(5)
        hint = QLabel(
            "1. Отметьте слои → 2. Выберите охват → 3. Загрузите. "
            "Запрос повторяет «поиск в полигоне» портала: WFS Intersects. "
            "Плотные фрагменты дробятся, чтобы не упереться в лимит объектов."
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        return group

    # -------------------------------------------------------------- helpers
    def _log(self, text):
        self.log.appendPlainText(text)
        if hasattr(self, "status_label"):
            self.status_label.setText(text)

    def _update_actions(self, *_args):
        if not hasattr(self, "add_btn"):
            return
        wms_count = self.wms_panel.checked_count()
        vec_count = self.vector_panel.checked_count()
        if self.loading:
            self.add_btn.setEnabled(False)
            self.extent_btn.setEnabled(False)
            return
        self.add_btn.setEnabled(wms_count > 0)
        self.add_btn.setText(
            f"Добавить WMS в проект ({wms_count})" if wms_count
            else "Добавить WMS в проект"
        )
        self.extent_btn.setEnabled(vec_count > 0 and self.extent_valid)
        self.extent_btn.setText(
            f"Загрузить по охвату ({vec_count})" if vec_count
            else "Загрузить по охвату"
        )

    def _reload_project_layers(self, *_args):
        if not hasattr(self, "layer_combo"):
            return
        current = self.layer_combo.currentData()
        self.layer_combo.blockSignals(True)
        self.layer_combo.clear()
        for layer in extent_tools.project_layers():
            self.layer_combo.addItem(layer.name(), layer.id())
        index = self.layer_combo.findData(current)
        if index >= 0:
            self.layer_combo.setCurrentIndex(index)
        elif self.layer_combo.count():
            self.layer_combo.setCurrentIndex(0)
        self.layer_combo.blockSignals(False)
        if not self.layer_combo.count():
            self.radio_canvas.setChecked(True)
            self.radio_layer.setEnabled(False)
        else:
            self.radio_layer.setEnabled(True)
        self.layer_combo.setEnabled(self.radio_layer.isChecked())
        self._update_extent_info()

    def _on_extent_mode_changed(self, *_args):
        if hasattr(self, "layer_combo"):
            self.layer_combo.setEnabled(self.radio_layer.isChecked())
        self._update_extent_info()

    def _current_extent(self):
        if self.radio_layer.isChecked():
            layer_id = self.layer_combo.currentData()
            layer = QgsProject.instance().mapLayer(layer_id) if layer_id else None
            return extent_tools.layer_extent(layer)
        return extent_tools.canvas_extent(self.iface)

    def _update_extent_info(self, *_args):
        if not hasattr(self, "extent_info"):
            return
        try:
            info = self._current_extent()
        except extent_tools.ExtentError as exc:
            self.extent_valid = False
            self.extent_info.setText(f"Охват не определён: {exc}")
        else:
            self.extent_valid = True
            tiles = extent_tools.estimate_tiles(info)
            self.extent_info.setText(
                f"{extent_tools.bbox_size_text(info)} · "
                f"ориентировочно {tiles} фрагм."
            )
        self._update_actions()

    def _extent_group(self):
        root = QgsProject.instance().layerTreeRoot()
        group = root.findGroup(config.EXTENT_GROUP)
        if group is None:
            group = root.insertGroup(0, config.EXTENT_GROUP)
        return group

    def _ensure_credentials(self) -> bool:
        try:
            credentials.get_credentials()
            return True
        except credentials.CredentialsError as exc:
            QMessageBox.warning(self, "Доступ к GeoServer", str(exc))
            return False

    # --------------------------------------------------------------- actions
    def _add_selected(self):
        chosen = self.wms_panel.checked_layers()
        if not chosen:
            self._log("Ни один слой не отмечен.")
            return
        if self.loading:
            return
        if not self._ensure_credentials():
            return

        self.loading = True
        self._update_actions()
        self.progress.setVisible(True)
        self.progress.setRange(0, len(chosen))
        self.progress.setValue(0)

        categories = []
        for layer in chosen:
            title = self._meta.get(layer.name, (None, 0))[0]
            if title and title not in categories:
                categories.append(title)
        _group, subgroups = prepare_groups(categories)
        positions = {title: 0 for title in categories}
        added = failed = 0

        for index, layer in enumerate(chosen, start=1):
            title = self._meta.get(layer.name, (None, 0))[0]
            subgroup = subgroups.get(title)
            if subgroup is None:
                failed += 1
                continue
            self.status_label.setText(f"[{index}/{len(chosen)}] {layer.title}")
            QApplication.processEvents()
            try:
                raster = create_wms_layer(layer)
                if raster is None:
                    failed += 1
                    self._log(f"✗ {layer.title} — WMS не открылся")
                else:
                    position = positions[title]
                    add_wms_layer(raster, subgroup, position)
                    added += 1
                    positions[title] = position + 1
                    self._log(f"✓ {layer.title}")
            except (RuntimeError, KeyError, AttributeError) as exc:
                failed += 1
                self._log(f"✗ {layer.title} — ошибка WMS: {exc}")
            self.progress.setValue(index)
            QApplication.processEvents()

        self.loading = False
        self.progress.setVisible(False)
        self._update_actions()
        self._log(f"Готово: слоёв {added}, ошибок {failed}.")
        if added:
            self.iface.messageBar().pushSuccess(
                config.PLUGIN_NAME, f"Добавлено слоёв: {added}"
            )
        self.iface.mapCanvas().refresh()

    def _add_by_extent(self):
        chosen = self.vector_panel.checked_layers()
        if not chosen:
            self._log("Ни один слой не отмечен.")
            return
        if self.loading:
            return
        if not self._ensure_credentials():
            return
        try:
            info = self._current_extent()
        except extent_tools.ExtentError as exc:
            QMessageBox.warning(self, "Охват не подходит", str(exc))
            return

        if info.area_km2 > 200:
            answer = QMessageBox.question(
                self, "Большой охват",
                f"Охват {extent_tools.bbox_size_text(info)}. "
                f"Отмечено слоёв: {len(chosen)}. Для плотных слоёв это "
                "может занять много времени. Продолжить?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        self.loading = True
        self._update_actions()
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        self.status_label.setText("Подготовка WFS…")

        group = self._extent_group()
        subgroups = {}
        for layer in chosen:
            title = self._meta.get(layer.name, (None, 0))[0]
            if title and title not in subgroups:
                subgroup = group.findGroup(title)
                if subgroup is None:
                    subgroup = group.addGroup(title)
                subgroups[title] = subgroup

        client = WfsClient()
        added_layers = features_total = failed = empty = 0

        for index, layer in enumerate(chosen, start=1):
            title = self._meta.get(layer.name, (None, 0))[0]
            subgroup = subgroups.get(title)
            if subgroup is None:
                failed += 1
                continue
            self.status_label.setText(
                f"[{index}/{len(chosen)}] {layer.title}: запрос…"
            )
            QApplication.processEvents()

            def on_progress(requests, queued, found, idx=index, item=layer):
                self.status_label.setText(
                    f"[{idx}/{len(chosen)}] {item.title}: "
                    f"{requests} запросов, в очереди {queued}, объектов {found}"
                )
                QApplication.processEvents()

            try:
                result = fetch_layer(
                    client, layer, info.bbox, on_progress=on_progress
                )
            except WfsError as exc:
                failed += 1
                self._log(f"✗ {layer.title} — {exc}")
                continue
            except (RuntimeError, ValueError) as exc:
                failed += 1
                self._log(f"✗ {layer.title} — ошибка WFS: {exc}")
                continue

            for message in result.errors[:2]:
                self._log(f"  ! {layer.title}: {message}")
            if not result.features:
                empty += 1
                self._log(f"• {layer.title} — объектов в охвате нет")
                continue

            build_failed = False
            try:
                vectors = build_vector_layers(layer, result.features)
            except Exception as exc:  # noqa: BLE001
                build_failed = True
                failed += 1
                self._log(f"✗ {layer.title} — ошибка сборки: {exc}")
            if build_failed:
                continue
            if not vectors:
                empty += 1
                self._log(f"• {layer.title} — геометрия не собрана")
                continue

            for vector in vectors:
                vector.setName(unique_layer_name(vector.name()))
                QgsProject.instance().addMapLayer(vector, False)
                subgroup.addLayer(vector)
                added_layers += 1
            features_total += len(result.features)
            suffix = " (охват сокращён)" if result.incomplete else ""
            self._log(
                f"✓ {layer.title} — {len(result.features)} объектов, "
                f"{len(vectors)} слоёв{suffix}"
            )
            QApplication.processEvents()

        self.loading = False
        self.progress.setVisible(False)
        self.progress.setRange(0, 100)
        self._update_actions()
        self._log(
            f"Готово по охвату: объектов {features_total}, слоёв "
            f"{added_layers}, пустых {empty}, ошибок {failed}."
        )
        if features_total:
            self.iface.messageBar().pushSuccess(
                config.PLUGIN_NAME, f"Загружено объектов: {features_total}"
            )
        self.iface.mapCanvas().refresh()

    # ---------------------------------------------------------------- state
    def _restore_window_state(self):
        geometry = QgsSettings().value(
            f"{config.PREFIX}/window_geometry_v1", None
        )
        if geometry:
            self.restoreGeometry(geometry)

    def _save_window_state(self):
        QgsSettings().setValue(
            f"{config.PREFIX}/window_geometry_v1", self.saveGeometry()
        )

    def closeEvent(self, event):  # noqa: N802
        self._save_window_state()
        super().closeEvent(event)

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if not self._style_refreshed:
            self._style_refreshed = True
            self.setStyleSheet(build_stylesheet(self.palette()))
            apply_theme_text(self)
