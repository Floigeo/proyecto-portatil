# -*- coding: utf-8 -*-
# Proyecto portátil (Portable Project) · Copyright (C) 2026 Florencio García · Distrito Geo
# Licencia / License: GNU GPL v2 o posterior (GPL-2.0-or-later). Ver / see LICENSE.
def classFactory(iface):
    from .plugin import ProyectoPortatilPlugin
    return ProyectoPortatilPlugin(iface)
