# -*- coding: utf-8 -*-
# Proyecto portátil (Portable Project) · Copyright (C) 2026 Florencio García · Distrito Geo
# Licencia / License: GNU GPL v2 o posterior (GPL-2.0-or-later). Ver / see LICENSE.
import os
from qgis.core import QgsProcessingProvider
from qgis.PyQt.QtGui import QIcon
from .algoritmo import EmpaquetarProyecto
from .idioma import t


class ProveedorPortatil(QgsProcessingProvider):
    def loadAlgorithms(self):
        self.addAlgorithm(EmpaquetarProyecto())

    def id(self):
        return "proyectoportatil"

    def name(self):
        return t("Proyecto portátil", "Portable Project")

    def icon(self):
        return QIcon(os.path.join(os.path.dirname(__file__), "icono.svg"))
