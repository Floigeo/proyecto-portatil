# -*- coding: utf-8 -*-
# Proyecto portátil (Portable Project) · Copyright (C) 2026 Florencio García · Distrito Geo
# Licencia / License: GNU GPL v2 o posterior (GPL-2.0-or-later). Ver / see LICENSE.
import os
from qgis.core import (QgsProcessingAlgorithm, QgsProcessingException, QgsProcessingParameterBoolean,
                       QgsProcessingParameterExtent, QgsProcessingParameterFileDestination,
                       QgsProcessingParameterMultipleLayers, QgsProcessingOutputFile, QgsProject,
                       QgsReferencedRectangle)
from qgis.PyQt.QtGui import QIcon

from . import nucleo
from .idioma import t

TIPO_CAPAS = nucleo._e("Qgis.ProcessingSourceType.MapLayer", "QgsProcessing.SourceType.TypeMapLayer",
                       "QgsProcessing.TypeMapLayer")
SIN_HILOS = nucleo._e("Qgis.ProcessingAlgorithmFlag.NoThreading",
                      "QgsProcessingAlgorithm.Flag.FlagNoThreading", "QgsProcessingAlgorithm.FlagNoThreading")
AVANZADO = nucleo._e("Qgis.ProcessingParameterFlag.Advanced", "QgsProcessingParameterDefinition.Flag.FlagAdvanced",
                     "QgsProcessingParameterDefinition.FlagAdvanced")

AYUDA_ES = (
    "<p>Crea un <b>GeoPackage autocontenido</b> con el proyecto que tienes abierto: todas las capas, "
    "sus estilos, los layouts y las imágenes (logos, gráficos, símbolos SVG). En otra computadora se abre "
    "con <i>Proyecto → Abrir desde → GeoPackage</i>.</p>"
    "<p><b>Tu proyecto original no se modifica</b>: se lee una copia del archivo guardado. "
    "Por eso hay que <b>guardar el proyecto</b> antes de ejecutar.</p>"
    "<p><b>Todas las capas se copian completas</b>, tal como están en tu proyecto.</p>"
    "<p><b>Recortar capas grandes</b> (opcional, en <i>Parámetros avanzados</i>): por ejemplo localidades de todo el país o un ráster "
    "nacional, que se reducen al área de trabajo. Si no indicas el área, se usa la de los mapas "
    "de los layouts con un margen de 25 % (sin contar los mapas de ubicación que muestran el recuadro "
    "de otro mapa). <b>De las capas que marques solo se conservan las entidades que tocan el área</b>; "
    "no marques las que necesites completas. "
    "Si una capa no se puede recortar (p. ej. por su sistema de coordenadas), se copia completa "
    "y se avisa en el registro.</p>"
    "<p><b>Rásters</b>: se copian como GeoTIFF comprimido en la carpeta <i>&lt;nombre&gt;_archivos</i> "
    "junto al GeoPackage y se crea un <b>ZIP</b> con todo para compartir.</p>"
    "<p><b>Servicios en línea</b> (mapas base, WMS, XYZ): se dejan igual y requieren internet.</p>"
    "<p>Al final se <b>verifica</b> el paquete abriéndolo desde otra carpeta. "
    "No cambies el nombre del .gpkg y asegúrate de que la otra PC tenga las fuentes tipográficas "
    "que se listan en el registro.</p>")

AYUDA_EN = (
    "<p>Creates a <b>self-contained GeoPackage</b> with the project you have open: all layers, "
    "their styles, the layouts and the images (logos, charts, SVG symbols). On another computer, open it "
    "with <i>Project → Open From → GeoPackage</i>.</p>"
    "<p><b>Your original project is not modified</b>: a copy of the saved file is read. "
    "That is why you must <b>save the project</b> before running.</p>"
    "<p><b>Every layer is copied in full</b>, exactly as it is in your project.</p>"
    "<p><b>Clip large layers</b> (optional, under <i>Advanced parameters</i>): for example nationwide localities or a national raster, "
    "that are reduced to the working area. If you leave the area empty, the extent of the layout maps "
    "plus a 25 % margin is used (locator maps that show the frame of another map are not counted). "
    "<b>For the layers you tick, only the features touching the area are kept</b>; "
    "do not tick the ones you need complete. "
    "If a layer cannot be clipped (e.g. because of its coordinate system), it is copied in full "
    "and a warning is logged.</p>"
    "<p><b>Rasters</b>: copied as compressed GeoTIFF into the <i>&lt;name&gt;_files</i> folder next to the "
    "GeoPackage, and a <b>ZIP</b> with everything is created for sharing.</p>"
    "<p><b>Online services</b> (basemaps, WMS, XYZ): left as they are; they require internet.</p>"
    "<p>At the end, the package is <b>verified</b> by opening it from another folder. "
    "Do not rename the .gpkg, and make sure the other computer has the fonts listed in the log.</p>")


class EmpaquetarProyecto(QgsProcessingAlgorithm):
    SALIDA = "SALIDA"
    RECORTAR = "RECORTAR"
    EXTENSION = "EXTENSION"
    WEB = "COPIAR_WEB"
    ZIP = "ZIP"
    ZIP_SALIDA = "ZIP_SALIDA"
    ROTAS = "OMITIR_ROTAS"

    def name(self):
        return "empaquetar"

    def displayName(self):
        return t("Empaquetar proyecto portátil", "Package portable project")

    def createInstance(self):
        return EmpaquetarProyecto()

    def icon(self):
        return QIcon(os.path.join(os.path.dirname(__file__), "icono.svg"))

    def flags(self):
        return super().flags() | SIN_HILOS

    def shortHelpString(self):
        return t(AYUDA_ES, AYUDA_EN)

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterFileDestination(
            self.SALIDA, t("GeoPackage portátil a crear", "Portable GeoPackage to create"), "GeoPackage (*.gpkg)"))
        self.addParameter(QgsProcessingParameterBoolean(
            self.ROTAS, t("Continuar aunque haya capas que no cargan (se dejan tal cual, sin copiar)",
                          "Continue even if some layers do not load (they are left as is, not copied)"), False))
        # El recorte es opcional y avanzado: lo normal es llevarse el proyecto completo, tal cual.
        r = QgsProcessingParameterMultipleLayers(
            self.RECORTAR, t("Capas grandes a recortar al área de trabajo (opcional; solo conservan las entidades "
                             "del área, las demás capas se copian completas)",
                             "Large layers to clip to the working area (optional; they keep only the features "
                             "in the area, every other layer is copied in full)"), TIPO_CAPAS, optional=True)
        r.setFlags(r.flags() | AVANZADO)
        self.addParameter(r)
        e = QgsProcessingParameterExtent(
            self.EXTENSION, t("Área de recorte (vacío = área de los mapas del layout + 25 %)",
                              "Clipping area (empty = extent of the layout maps + 25 %)"), optional=True)
        e.setFlags(e.flags() | AVANZADO)
        self.addParameter(e)
        w = QgsProcessingParameterBoolean(self.WEB, t("Copiar también capas vectoriales en línea (WFS/ArcGIS)",
                                                      "Also copy online vector layers (WFS/ArcGIS)"), False)
        w.setFlags(w.flags() | AVANZADO)
        self.addParameter(w)
        z = QgsProcessingParameterBoolean(self.ZIP, t("Crear ZIP para compartir cuando haya rásters u otros archivos",
                                                      "Create a ZIP for sharing when there are rasters or other files"),
                                          True)
        z.setFlags(z.flags() | AVANZADO)
        self.addParameter(z)
        self.addOutput(QgsProcessingOutputFile(self.ZIP_SALIDA, t("ZIP para compartir", "ZIP for sharing")))

    def processAlgorithm(self, parameters, context, feedback):
        proyecto = context.project() or QgsProject.instance()
        origen = proyecto.fileName()
        if not origen:
            raise QgsProcessingException(t("El proyecto no está guardado. Guárdalo y vuelve a ejecutar.",
                                           "The project is not saved. Save it and run again."))
        if proyecto.isDirty():
            raise QgsProcessingException(t("El proyecto tiene cambios sin guardar. Guárdalo y vuelve a ejecutar "
                                           "(el paquete se hace a partir del archivo guardado).",
                                           "The project has unsaved changes. Save it and run again "
                                           "(the package is built from the saved file)."))
        salida = self.parameterAsFileOutput(parameters, self.SALIDA, context)
        capas = self.parameterAsLayerList(parameters, self.RECORTAR, context) or []
        ids = [c.id() for c in capas]
        extension = None
        if ids:
            if parameters.get(self.EXTENSION):
                r = self.parameterAsExtent(parameters, self.EXTENSION, context)
                crs = self.parameterAsExtentCrs(parameters, self.EXTENSION, context)
                extension = QgsReferencedRectangle(r, crs if crs.isValid() else proyecto.crs())
                if nucleo.capas_cobertura_atlas(proyecto):
                    feedback.pushWarning(t("El proyecto tiene atlas: revisa que el área de recorte que indicaste cubra "
                                           "todas sus páginas (si la dejas vacía se calcula sola).",
                                           "The project has an atlas: make sure the clipping area you set covers all "
                                           "its pages (leave it empty to compute it automatically)."))
            else:
                extension = nucleo.extension_layouts(proyecto)
                if extension is None:
                    raise QgsProcessingException(t("Indica el área de recorte: el proyecto no tiene layouts con mapa.",
                                                   "Set the clipping area: the project has no layouts with a map."))
                feedback.pushInfo(t("Área de recorte: mapas de los layouts + 25 % de margen.",
                                    "Clipping area: layout maps + 25 % margin."))
        try:
            res = nucleo.empaquetar(origen, salida, ids, extension,
                                    copiar_web=self.parameterAsBoolean(parameters, self.WEB, context),
                                    crear_zip=self.parameterAsBoolean(parameters, self.ZIP, context),
                                    feedback=feedback, proyecto_vivo=proyecto,
                                    omitir_rotas=self.parameterAsBoolean(parameters, self.ROTAS, context))
        except nucleo.ErrorEmpaquetado as ex:
            raise QgsProcessingException(str(ex))
        return {self.SALIDA: res["gpkg"], self.ZIP_SALIDA: res["zip"] or ""}
