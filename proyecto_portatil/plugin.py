# -*- coding: utf-8 -*-
# Proyecto portátil (Portable Project) · Copyright (C) 2026 Florencio García · Distrito Geo
# Licencia / License: GNU GPL v2 o posterior (GPL-2.0-or-later). Ver / see LICENSE.
import os
from qgis.core import QgsApplication, QgsProject
from qgis.PyQt.QtGui import QIcon

try:
    from qgis.PyQt.QtGui import QAction      # Qt6
except ImportError:
    from qgis.PyQt.QtWidgets import QAction  # Qt5

from .idioma import t
from .proveedor import ProveedorPortatil

ID_ALG = "proyectoportatil:empaquetar"


class ProyectoPortatilPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.proveedor = None
        self.accion = None
        self.menu = t("Proyecto portátil", "Portable Project")

    def initProcessing(self):
        self.proveedor = ProveedorPortatil()
        QgsApplication.processingRegistry().addProvider(self.proveedor)

    def initGui(self):
        self.initProcessing()
        icono = QIcon(os.path.join(os.path.dirname(__file__), "icono.svg"))
        self.accion = QAction(icono, t("Empaquetar proyecto portátil…", "Package portable project…"),
                              self.iface.mainWindow())
        self.accion.setToolTip(t("Empaquetar el proyecto en un GeoPackage portátil para compartir",
                                 "Package the project into a portable GeoPackage to share"))
        self.accion.triggered.connect(self.abrir)
        self.iface.addToolBarIcon(self.accion)
        self.iface.addPluginToMenu(self.menu, self.accion)

    def unload(self):
        if self.accion:
            self.iface.removeToolBarIcon(self.accion)
            self.iface.removePluginMenu(self.menu, self.accion)
        if self.proveedor:
            QgsApplication.processingRegistry().removeProvider(self.proveedor)

    def abrir(self):
        p = QgsProject.instance()
        barra = self.iface.messageBar()
        if not p.fileName():
            barra.pushWarning(self.menu, t("Primero guarda el proyecto (Proyecto → Guardar).",
                                           "Save the project first (Project → Save)."))
            return
        if p.isDirty():
            barra.pushWarning(self.menu, t("El proyecto tiene cambios sin guardar. Guárdalo antes de empaquetar.",
                                           "The project has unsaved changes. Save it before packaging."))
            return
        import processing
        processing.execAlgorithmDialog(ID_ALG, {})
