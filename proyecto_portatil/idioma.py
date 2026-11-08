# -*- coding: utf-8 -*-
# Proyecto portátil (Portable Project) · Copyright (C) 2026 Florencio García · Distrito Geo
# Licencia / License: GNU GPL v2 o posterior (GPL-2.0-or-later). Ver / see LICENSE.
"""Idioma de la interfaz: español si QGIS está en español, inglés en cualquier otro caso."""
import os

_ES = None


def es_espanol():
    global _ES
    if _ES is None:
        forzado = os.environ.get("PROYECTO_PORTATIL_IDIOMA", "").strip().lower()
        if forzado:
            _ES = forzado.startswith("es")
        else:
            loc = ""
            try:
                from qgis.core import QgsApplication
                loc = QgsApplication.locale() or ""
            except Exception:  # QGIS not available: fall back to the Qt locale
                loc = ""
            if not loc:
                try:
                    from qgis.PyQt.QtCore import QLocale
                    loc = QLocale().name()
                except Exception:
                    loc = ""
            _ES = loc.lower().startswith("es")
    return _ES


def t(es, en):
    """Devuelve el texto en el idioma de QGIS."""
    return es if es_espanol() else en
