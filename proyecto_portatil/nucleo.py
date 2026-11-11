# -*- coding: utf-8 -*-
# Proyecto portátil (Portable Project) · Copyright (C) 2026 Florencio García · Distrito Geo
# Licencia / License: GNU GPL v2 o posterior (GPL-2.0-or-later). Ver / see LICENSE.
"""
Motor de "Proyecto portátil": convierte un proyecto de QGIS en un GeoPackage autocontenido.

El proyecto ORIGINAL nunca se modifica: se lee en un QgsProject independiente, se copian
los datos a un GeoPackage nuevo (construido en una carpeta temporal local), se redirigen
las capas, se incrustan las imágenes, se guarda el proyecto dentro del GeoPackage y, antes
de entregarlo, se abre una copia en otra carpeta para comprobar que todo carga desde ahí.

Compatible con QGIS 3.28+ (Qt5) y QGIS 4.x (Qt6).
"""
import base64
import datetime
import io
import math
import os
import re
import shutil
import sqlite3
import tempfile
import unicodedata
import zipfile

import qgis.core as _qc

from .idioma import t
from qgis.core import (
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCsException,
    QgsDataProvider,
    QgsExpression,
    QgsPointXY,
    QgsProperty,
    QgsLayoutItemMap,
    QgsLayoutItemPicture,
    QgsMapLayerStyle,
    QgsMeshLayer,
    QgsProject,
    QgsProviderRegistry,
    QgsRasterLayer,
    QgsRectangle,
    QgsReferencedRectangle,
    QgsRenderContext,
    QgsVectorFileWriter,
    QgsVectorLayer,
    QgsVectorTileLayer,
)

try:  # no existe en todas las versiones
    from qgis.core import QgsPointCloudLayer
except ImportError:  # pragma: no cover
    QgsPointCloudLayer = None


# --------------------------------------------------------------------------- compatibilidad
def _e(*rutas):
    """Devuelve el primer enum que exista (QGIS 4 usa enums con alcance, QGIS 3 a veces no)."""
    for r in rutas:
        obj = _qc
        try:
            for parte in r.split("."):
                obj = getattr(obj, parte)
            return obj
        except AttributeError:
            continue
    raise AttributeError("Ninguno de: " + ", ".join(rutas))


CREAR_CAPA = _e("QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer",
                "QgsVectorFileWriter.CreateOrOverwriteLayer")
SIN_ERROR = _e("QgsVectorFileWriter.WriterError.NoError", "QgsVectorFileWriter.NoError")
ORIGEN_EXPR = _e("Qgis.FieldOrigin.Expression", "QgsFields.FieldOrigin.OriginExpression",
                 "QgsFields.OriginExpression")
ORIGEN_JOIN = _e("Qgis.FieldOrigin.Join", "QgsFields.FieldOrigin.OriginJoin", "QgsFields.OriginJoin")
PIC_SVG = _e("Qgis.PictureFormat.SVG", "QgsLayoutItemPicture.Format.FormatSVG",
             "QgsLayoutItemPicture.FormatSVG")
PIC_RASTER = _e("Qgis.PictureFormat.Raster", "QgsLayoutItemPicture.Format.FormatRaster",
                "QgsLayoutItemPicture.FormatRaster")
FONDO_SVG = _e("QgsTextBackgroundSettings.ShapeType.ShapeSVG", "QgsTextBackgroundSettings.ShapeSVG")
FONDO_MARCADOR = _e("QgsTextBackgroundSettings.ShapeType.ShapeMarkerSymbol",
                    "QgsTextBackgroundSettings.ShapeMarkerSymbol")
try:
    RUTAS_RELATIVAS = _e("Qgis.FilePathType.Relative")
except AttributeError:  # QGIS < 3.22
    RUTAS_RELATIVAS = None


class ErrorEmpaquetado(Exception):
    """Error que se muestra al usuario tal cual (ya viene redactado en su idioma)."""


# --------------------------------------------------------------------------- utilidades
PROVEEDORES_VECTOR_WEB = {"wfs", "arcgisfeatureserver", "oapif", "sensorthings"}
PROVEEDORES_RASTER_WEB = {"wms", "arcgismapserver", "wcs", "xyz", "mbtilesraster_remote"}
EXT_IMAGEN = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp")


def nombre_seguro(texto, largo=55):
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii").lower()
    t = re.sub(r"[^a-z0-9]+", "_", t).strip("_")
    return (t or "capa")[:largo]


def _es_url(texto):
    t = (texto or "").strip().lower()
    return t.startswith(("http:", "https:", "ftp:", "/vsicurl", "/vsis3", "/vsigs", "/vsiaz", "wfs:", "wms:"))


def _ruta_archivo(fuente):
    """Ruta local de una fuente tipo 'C:/x.shp|layername=..' o None si no es archivo local."""
    if not fuente or _es_url(fuente):
        return None
    ruta = fuente.split("|")[0].strip()
    if ruta.upper().startswith(("GPKG:", "NETCDF:", "HDF5:", "HDF4:")):
        m = re.match(r'^[A-Za-z0-9]+:"?(.+?)"?:[^:/\\]+$', ruta)
        ruta = m.group(1) if m else ruta
    return os.path.normpath(ruta) if os.path.exists(ruta) else None


def _dentro_de(ruta, carpeta):
    try:
        ruta, carpeta = os.path.normcase(os.path.abspath(ruta)), os.path.normcase(os.path.abspath(carpeta))
        return os.path.commonpath([ruta, carpeta]) == carpeta
    except ValueError:  # discos distintos
        return False


def _carpetas_qgis():
    c = {QgsApplication.prefixPath(), QgsApplication.pkgDataPath()}
    return [os.path.abspath(x) for x in c if x]


def _familias_instaladas():
    from qgis.PyQt.QtGui import QFontDatabase
    try:
        return set(QFontDatabase.families())      # Qt6
    except TypeError:
        return set(QFontDatabase().families())    # Qt5


class Reporte:
    """Acumula mensajes y los envía al feedback de Processing (o a print)."""

    def __init__(self, feedback=None):
        self.fb = feedback
        self.avisos, self.errores, self.lineas = [], [], []

    def info(self, txt):
        self.lineas.append(txt)
        if self.fb:
            self.fb.pushInfo(txt)
        else:
            print(txt)

    def aviso(self, txt):
        if txt in self.avisos:  # p. ej. el mismo mapa base cargado varias veces
            return
        self.avisos.append(txt)
        if self.fb:
            self.fb.pushWarning(t("AVISO: ", "WARNING: ") + txt) if hasattr(self.fb, "pushWarning") else self.fb.reportError(t("AVISO: ", "WARNING: ") + txt, False)
        else:
            print(t("AVISO:", "WARNING:"), txt)

    def error(self, txt):
        self.errores.append(txt)
        if self.fb:
            self.fb.reportError(txt, False)
        else:
            print("ERROR:", txt)

    def progreso(self, pct):
        if self.fb:
            self.fb.setProgress(pct)

    def cancelado(self):
        return bool(self.fb and self.fb.isCanceled())


# --------------------------------------------------------------------------- incrustar imágenes
class Incrustador:
    def __init__(self, rep):
        self.rep = rep
        self.qgis = _carpetas_qgis()
        self.cache = {}
        self.n = 0

    def base64(self, ruta):
        """'base64:...' para un archivo local que no venga con QGIS; None si no hace falta."""
        if not ruta or not isinstance(ruta, str) or ruta.startswith(("base64:", ":/")) or _es_url(ruta):
            return None
        if not os.path.isfile(ruta):
            return None
        if any(_dentro_de(ruta, c) for c in self.qgis):
            return None  # viene con la instalación de QGIS
        clave = os.path.normcase(os.path.abspath(ruta))  # la misma imagen puede venir escrita con \ o con /
        if clave not in self.cache:
            with open(ruta, "rb") as f:
                self.cache[clave] = "base64:" + base64.b64encode(f.read()).decode("ascii")
            self.rep.info(t(f"   imagen incrustada: {os.path.basename(ruta)}", f"   embedded image: {os.path.basename(ruta)}"))
        self.n += 1
        return self.cache[clave]

    def simbolo(self, sym):
        if sym is None:
            return
        for sl in sym.symbolLayers():
            for get, put in (("path", "setPath"), ("svgFilePath", "setSvgFilePath"),
                             ("imageFilePath", "setImageFilePath")):
                if hasattr(sl, get) and hasattr(sl, put):
                    try:
                        valor = getattr(sl, get)()
                    except TypeError:
                        continue
                    b = self.base64(valor)
                    if b:
                        getattr(sl, put)(b)
            sub = sl.subSymbol() if hasattr(sl, "subSymbol") else None
            if sub is not None:
                self.simbolo(sub)

    def renderer(self, r):
        if r is None:
            return
        for s in r.symbols(QgsRenderContext()):
            self.simbolo(s)
        for extra in ("clusterSymbol", "centerSymbol"):
            if hasattr(r, extra):
                self.simbolo(getattr(r, extra)())
        if hasattr(r, "embeddedRenderer") and r.embeddedRenderer() is not None:
            self.renderer(r.embeddedRenderer())

    def _formato(self, fmt):
        bg = fmt.background()
        cambio = False
        if bg.enabled() and bg.type() == FONDO_SVG:
            b = self.base64(bg.svgFile())
            if b:
                bg.setSvgFile(b)
                cambio = True
        if bg.enabled() and bg.type() == FONDO_MARCADOR and bg.markerSymbol() is not None:
            ms = bg.markerSymbol().clone()
            antes = self.n
            self.simbolo(ms)
            if self.n != antes:
                bg.setMarkerSymbol(ms)
                cambio = True
        if cambio:
            fmt.setBackground(bg)
        return cambio

    def etiquetas(self, capa):
        lab = capa.labeling() if hasattr(capa, "labeling") else None
        if lab is None:
            return
        if hasattr(lab, "rootRule"):
            for regla in lab.rootRule().descendants():
                s = regla.settings()
                if s is not None:
                    s = _qc.QgsPalLayerSettings(s)
                    fmt = s.format()
                    if self._formato(fmt):
                        s.setFormat(fmt)
                        regla.setSettings(s)
        elif hasattr(lab, "settings"):
            s = _qc.QgsPalLayerSettings(lab.settings())
            fmt = s.format()
            if self._formato(fmt):
                s.setFormat(fmt)
                lab.setSettings(s)

    # rutas absolutas a imágenes dentro de un XML de estilo: value="D:/.../logo.svg"
    _RE_RUTA_IMG = re.compile(r'"((?:[A-Za-z]:[\\/]|[\\/]{2})[^"<>|*?\r\n]*?\.(?:svg|png|jpe?g|gif|bmp|webp))"',
                              re.IGNORECASE)

    def xml_texto(self, xml):
        """Incrusta las imágenes locales que aparezcan en un XML de estilo guardado como texto."""
        import html

        def cambiar(m):
            b = self.base64(html.unescape(m.group(1)))
            return f'"{b}"' if b else m.group(0)
        return self._RE_RUTA_IMG.sub(cambiar, xml)

    def estilos(self, capa):
        """Estilos guardados de la capa (Estilos → Añadir) y, como red de seguridad, el estilo activo completo."""
        sm = capa.styleManager() if hasattr(capa, "styleManager") else None
        if sm is None:
            return
        actual = sm.currentStyle()
        for nombre in list(sm.styles()):
            if nombre == actual:
                continue
            xml = sm.style(nombre).xmlData()
            nuevo = self.xml_texto(xml)
            if nuevo != xml:
                sm.removeStyle(nombre)
                sm.addStyle(nombre, QgsMapLayerStyle(nuevo))
        st = QgsMapLayerStyle()
        st.readFromLayer(capa)
        xml = st.xmlData()
        nuevo = self.xml_texto(xml)
        if nuevo != xml:
            QgsMapLayerStyle(nuevo).writeToLayer(capa)

    def layouts(self, proyecto):
        for lay in proyecto.layoutManager().layouts():
            for it in lay.items():
                if isinstance(it, QgsLayoutItemMap) and it.keepLayerStyles():
                    # «Bloquear estilos de capas»: el mapa guarda su propia copia del estilo de cada capa
                    ov = dict(it.layerStyleOverrides())
                    nuevo = {k: self.xml_texto(v) for k, v in ov.items()}
                    if nuevo != ov:
                        it.setLayerStyleOverrides(nuevo)
                if isinstance(it, QgsLayoutItemPicture):
                    ruta = it.picturePath()
                    b = self.base64(ruta)
                    if b:
                        fmt = PIC_SVG if ruta.lower().endswith(".svg") else PIC_RASTER
                        it.setPicturePath(b, fmt)
                    elif ruta and not ruta.startswith(("base64:", ":/")) and not _es_url(ruta) \
                            and not os.path.isfile(ruta):
                        self.rep.aviso(t(f"Layout «{lay.name()}»: la imagen ya falta en el proyecto original ({ruta}); se deja igual.",
                                         f"Layout «{lay.name()}»: the image is already missing in the original project ({ruta}); left as is."))
                for nombre in ("symbol",):
                    if hasattr(it, nombre) and hasattr(it, "setSymbol"):
                        try:
                            sym = getattr(it, nombre)()
                        except TypeError:
                            continue
                        if sym is not None and hasattr(sym, "symbolLayers"):
                            c = sym.clone()
                            antes = self.n
                            self.simbolo(c)
                            if self.n != antes:
                                it.setSymbol(c)

    def imagenes_por_expresion(self, proyecto, carpeta, nombre_carpeta):
        """Imágenes de layout cuya ruta se calcula con una expresión (p. ej. el logo de cada página del atlas).

        Evalúa la expresión en todas las páginas, copia los archivos que existen a <carpeta>/imagenes y envuelve
        la expresión para que, en el paquete, cada ruta original se cambie por su copia junto al GeoPackage.
        Devuelve el número de imágenes copiadas.
        """
        K = _clave_imagen()
        copias, usados = {}, set()
        self.esperadas_dd = {}  # (layout, uuid del elemento) -> páginas que deben mostrar una copia
        for lay in proyecto.layoutManager().layouts():
            fotos = [(it, it.dataDefinedProperties().property(K)) for it in lay.items()
                     if isinstance(it, QgsLayoutItemPicture) and it.dataDefinedProperties().property(K).isActive()]
            if not fotos:
                continue
            valores = [{} for _ in fotos]  # valor -> páginas
            for pag in recorrer_paginas(lay):
                for k, (it, pr) in enumerate(fotos):
                    valores[k].setdefault(_valor_texto(pr, it.createExpressionContext()), set()).add(pag)
            faltan, copiadas_lay = [], 0
            for (it, pr), vals in zip(fotos, valores):
                destinos, paginas = {}, set()  # valor normalizado -> copia
                for v in sorted(x for x in vals if x and x.strip()):
                    v2 = v.strip()
                    if v2.startswith(("base64:", ":/")) or _es_url(v2):
                        continue
                    if not os.path.isabs(v2) or not os.path.isfile(v2):
                        faltan.append(v2)  # QGIS tampoco la encuentra en el proyecto original
                        continue
                    if any(_dentro_de(v2, c) for c in self.qgis):
                        continue  # viene con QGIS
                    clave = os.path.normcase(os.path.abspath(v2))
                    if clave not in copias:
                        os.makedirs(os.path.join(carpeta, "imagenes"), exist_ok=True)
                        base, ext = os.path.splitext(os.path.basename(v2))
                        nom, n = base + ext, 2
                        while nom.lower() in usados:
                            nom, n = f"{base}_{n}{ext}", n + 1
                        usados.add(nom.lower())
                        shutil.copy2(v2, os.path.join(carpeta, "imagenes", nom))
                        copias[clave] = f"{nombre_carpeta}/imagenes/{nom}"
                    destinos[v2.replace("\\", "/")] = copias[clave]
                    paginas |= vals[v]
                if destinos:
                    expr = _expresion_portatil(pr.asExpression(), destinos)
                    props = it.dataDefinedProperties()
                    props.setProperty(K, QgsProperty.fromExpression(expr, True))
                    it.setDataDefinedProperties(props)
                    self.esperadas_dd[(lay.name(), it.uuid())] = paginas
                    copiadas_lay += len(destinos)
            if copiadas_lay:
                self.rep.info(t(f"   layout «{lay.name()}»: {copiadas_lay} imagen(es) calculadas por expresión "
                                f"copiadas a {nombre_carpeta}/imagenes",
                                f"   layout «{lay.name()}»: {copiadas_lay} expression-based image(s) "
                                f"copied to {nombre_carpeta}/imagenes"))
            if faltan:
                self.rep.aviso(t(f"Layout «{lay.name()}»: {len(faltan)} imagen(es) calculadas por expresión no "
                                 f"existen ni en esta PC (p. ej. {faltan[0]}); seguirán faltando.",
                                 f"Layout «{lay.name()}»: {len(faltan)} expression-based image(s) do not exist "
                                 f"even on this computer (e.g. {faltan[0]}); they will still be missing."))
        return len(copias)


MARCA_DD = "pp_ruta"


def _cola(ruta, n):
    """Últimos n componentes de una ruta con '/' en minúsculas ('' si no tiene tantos)."""
    partes = [x for x in ruta.split("/") if x]
    return "/".join(partes[-n:]).lower() if len(partes) >= n else ""


def _expresion_portatil(original, destinos):
    """Envuelve la expresión de una imagen para que en el paquete use las copias.

    La ruta que calcula la expresión puede cambiar al abrir el paquete en otra carpeta (p. ej. si usa
    @project_home), así que la copia se busca por: ruta exacta → «carpeta/archivo» → nombre del archivo,
    usando solo las claves que no son ambiguas (las dos últimas, solo para rutas completas, como las que QGIS
    sí encuentra). Si no hay coincidencia se deja la ruta original.
    """
    exacto, dos, uno = {}, {}, {}
    for ruta, copia in destinos.items():
        exacto[ruta.lower()] = copia
        for tabla, n in ((dos, 2), (uno, 1)):
            k = _cola(ruta, n)
            if k:
                tabla.setdefault(k, set()).add(copia)

    def literal(d):
        pares = ", ".join(f"{QgsExpression.quotedString(k)}, {QgsExpression.quotedString(v)}" for k, v in d.items())
        return f"map({pares})"
    dos = {k: next(iter(v)) for k, v in dos.items() if len(v) == 1}
    uno = {k: next(iter(v)) for k, v in uno.items() if len(v) == 1}
    r, c = f"@{MARCA_DD}", f"@{MARCA_DD}_c"
    # @project_folder en un proyecto guardado en GeoPackage devuelve «geopackage:C:/...»: se quita ese prefijo
    return (f"with_variable('{MARCA_DD}', regexp_replace(replace(coalesce(({original}), ''), char(92), '/'), "
            f"'^[A-Za-z][A-Za-z0-9+.-]+:(?=[A-Za-z]:/|/)', ''), "
            f"with_variable('{MARCA_DD}_c', coalesce("
            f"map_get({literal(exacto)}, lower({r})), "
            f"if(regexp_match({r}, '^([A-Za-z]:/|/)'), coalesce("
            f"map_get({literal(dos)}, lower(regexp_substr({r}, '[^/]+/[^/]+$'))), "
            f"map_get({literal(uno)}, lower(regexp_substr({r}, '[^/]+$')))), NULL)), "
            f"if({c} IS NULL, {r}, @project_home || '/' || {c})))")


def _clave_imagen():
    return _e("QgsLayoutObject.DataDefinedProperty.PictureSource", "QgsLayoutObject.PictureSource")


def _valor_texto(prop, ctx):
    v = prop.valueAsString(ctx, "")
    return (v[0] if isinstance(v, tuple) else v) or ""


def _atlas_activo(lay):
    a = lay.atlas() if hasattr(lay, "atlas") else None
    if a is not None and a.enabled() and a.coverageLayer() is not None and a.coverageLayer().isValid():
        return a
    return None


def recorrer_paginas(lay):
    """Recorre las páginas del atlas del layout (una vuelta por página), o una sola vez si no tiene atlas."""
    a = _atlas_activo(lay)
    if a is None:
        yield 0
        return
    # recorrer el atlas mueve los mapas; al terminar se dejan exactamente donde estaban
    mapas = [(m, QgsRectangle(m.extent())) for m in lay.items() if isinstance(m, QgsLayoutItemMap)]
    if not a.beginRender():
        yield 0
        return
    try:
        for i in range(a.count()):
            a.seekTo(i)
            yield i
    finally:
        a.endRender()
        for m, r in mapas:
            m.setExtent(r)


def capas_cobertura_atlas(proyecto):
    """Ids de las capas de cobertura de los atlas activos."""
    ids = set()
    for lay in proyecto.layoutManager().layouts():
        a = _atlas_activo(lay)
        if a is not None:
            ids.add(a.coverageLayer().id())
    return ids


# --------------------------------------------------------------------------- copia de capas
def _campos_a_copiar(capa):
    flds = capa.fields()
    idx = [i for i in range(flds.count()) if flds.fieldOrigin(i) not in (ORIGEN_EXPR, ORIGEN_JOIN)]
    return idx, len(idx) < flds.count()


def _fid_compatible(capa):
    i = next((k for k, f in enumerate(capa.fields()) if f.name().lower() == "fid"), -1)
    if i < 0:
        return True
    vistos = set()
    for f in capa.getFeatures():
        v = f.attribute(i)
        try:
            if v is None or int(v) != v or v in vistos:
                return False
        except (TypeError, ValueError):
            return False
        vistos.add(v)
    return True


def copiar_vector(capa, gpkg, tabla, ctx, extension=None, rep=None, fb=None):
    idx, hay_excluidos = _campos_a_copiar(capa)
    o = QgsVectorFileWriter.SaveVectorOptions()
    o.driverName = "GPKG"
    o.layerName = tabla
    o.fileEncoding = "UTF-8"
    o.actionOnExistingFile = CREAR_CAPA
    if hay_excluidos:
        if idx:
            o.attributes = idx
        else:
            o.skipAttributeCreation = True
    if extension is not None:
        o.filterExtent = extension
    if fb is not None and hasattr(o, "feedback"):
        o.feedback = fb
    if not _fid_compatible(capa):
        # un campo 'fid' con valores repetidos/no enteros chocaría con el id interno del GeoPackage
        o.layerOptions = ["FID=fid_gpkg"]
        if rep:
            rep.info(t("   (su campo 'fid' se conserva como campo normal; id interno: fid_gpkg)",
                       "   (its 'fid' field is kept as a regular field; internal id: fid_gpkg)"))
    res = QgsVectorFileWriter.writeAsVectorFormatV3(capa, gpkg, ctx, o)
    if res[0] != SIN_ERROR:
        raise ErrorEmpaquetado(t(f"No se pudo copiar la capa «{capa.name()}»: {res[1]}",
                                 f"Could not copy layer «{capa.name()}»: {res[1]}"))


def copiar_raster(capa, destino, extension=None):
    from osgeo import gdal
    gdal.PushErrorHandler("CPLQuietErrorHandler")
    try:
        ds = gdal.Open(capa.source())
        if ds is None:
            ruta = _ruta_archivo(capa.source())
            ds = gdal.Open(ruta) if ruta else None
        if ds is None:
            raise ErrorEmpaquetado(t(f"GDAL no pudo abrir el ráster «{capa.name()}».", f"GDAL could not open raster «{capa.name()}»."))
        kw = dict(format="GTiff",
                  creationOptions=["COMPRESS=DEFLATE", "TILED=YES", "BIGTIFF=IF_SAFER", "NUM_THREADS=ALL_CPUS"])
        if extension is not None:
            kw["projWin"] = [extension.xMinimum(), extension.yMaximum(), extension.xMaximum(), extension.yMinimum()]
        out = gdal.Translate(destino, ds, **kw)
        if out is None:
            raise ErrorEmpaquetado(t(f"No se pudo copiar el ráster «{capa.name()}»: {gdal.GetLastErrorMsg()}",
                                     f"Could not copy raster «{capa.name()}»: {gdal.GetLastErrorMsg()}"))
        grande = out.RasterXSize * out.RasterYSize > 16_000_000
        b1 = out.GetRasterBand(1)
        categ = out.RasterCount == 1 and (b1.GetColorTable() is not None
                                          or b1.DataType not in (gdal.GDT_Float32, gdal.GDT_Float64))
        out = None
        if grande:
            dsu = gdal.Open(destino, gdal.GA_Update)
            dsu.BuildOverviews("NEAREST" if categ else "AVERAGE", [2, 4, 8, 16, 32, 64])
            dsu = None
    finally:
        gdal.PopErrorHandler()


def copiar_archivo_fuente(ruta, carpeta_archivos, nombre):
    """Copia un archivo (o carpeta) usado por capas de malla, nube de puntos o teselas locales."""
    os.makedirs(carpeta_archivos, exist_ok=True)
    if os.path.isdir(ruta):
        dst = os.path.join(carpeta_archivos, nombre)
        shutil.copytree(ruta, dst)
        return dst
    base, ext = os.path.splitext(os.path.basename(ruta))
    dst = os.path.join(carpeta_archivos, nombre + ext)
    shutil.copy2(ruta, dst)
    return dst


# --------------------------------------------------------------------------- lectura de un proyecto en GPKG
def leer_xml_proyecto_gpkg(gpkg, nombre):
    con = sqlite3.connect(f"file:{gpkg}?mode=ro", uri=True)
    try:
        fila = con.execute("select content from qgis_projects where name=?", (nombre,)).fetchone()
    finally:
        con.close()
    if not fila:
        return ""
    datos = fila[0]
    datos = bytes.fromhex(datos) if isinstance(datos, str) else bytes(datos)
    z = zipfile.ZipFile(io.BytesIO(datos))
    qgs = [n for n in z.namelist() if n.lower().endswith(".qgs")]
    return z.read(qgs[0]).decode("utf-8", "replace") if qgs else ""


_EXT_REF = ("shp|gpkg|tif|tiff|png|jpg|jpeg|gif|bmp|svg|csv|txt|tsv|geojson|json|kml|kmz|gml|gpx|qml|sld|"
            "sqlite|db|vrt|ecw|jp2|img|asc|xlsx|xls|ods|dxf|mbtiles|las|laz|2dm|nc|html|htm|ui|py|qgz|qgs|pdf|"
            "zip|gdb|xyz|dem|bil|sid")
_RE_REF = re.compile(r'(?:"|>)((?:[A-Za-z]:[\\/]|\.{1,2}[\\/]|[\\/]{2})[^"<>|*?\r\n]*?\.(?:' + _EXT_REF + r'))(?=["<|?])',
                     re.IGNORECASE)
_RE_FUENTE = [re.compile(r'fontFamily="([^"]+)"'), re.compile(r'description="([^",]+),-?\d'),
              re.compile(r'<family>([^<]+)</family>'), re.compile(r'name="font" type="QString" value="([^",]+),'),
              re.compile(r'fontfamily="([^"]+)"', re.IGNORECASE)]


_RE_INOFENSIVAS = [
    re.compile(r'destinationLayerSource="[^"]*"'),                       # GPS: se resuelve por id de capa
    re.compile(r'<properties name="last[^"]*"[^>]*>[^<]*</properties>'),  # últimas carpetas de exportación
    re.compile(r'<(?:originalSource|lastExportDir)[^>]*>[^<]*<'),
    # mapas de layout: guardan capas y estilos fijados como "pista"; se resuelven por id de capa
    re.compile(r'<Layer\s[^>]*source="[^"]*"'),
    re.compile(r'<LayerStyle\s[^>]*source="[^"]*"'),
    re.compile(r'coverageLayerSource="[^"]*"'),                         # atlas: pista; se resuelve por id
]
_FUENTES_GENERICAS = {"ms shell dlg", "ms shell dlg 2", "sans serif", "serif", "monospace", "sans-serif"}


def referencias_externas(xml, carpeta_base):
    """Rutas a archivos locales que quedaron fuera del paquete."""
    for rx in _RE_INOFENSIVAS:
        xml = rx.sub("", xml)
    fuera = set()
    for m in _RE_REF.finditer(xml):
        r = m.group(1)
        ruta = r if re.match(r"^[A-Za-z]:|^[\\/]{2}", r) else os.path.join(carpeta_base, r)
        if not _dentro_de(ruta, carpeta_base):
            fuera.add(r)
    return sorted(fuera)


def fuentes_usadas(xml):
    fam = set()
    for rx in _RE_FUENTE:
        fam.update(x.strip() for x in rx.findall(xml) if x.strip())
    return sorted(f for f in fam if f.lower() not in _FUENTES_GENERICAS)


def _rect_finito(r):
    return (r is not None and not r.isNull() and r.width() >= 0 and r.height() >= 0
            and all(math.isfinite(v) for v in (r.xMinimum(), r.yMinimum(), r.xMaximum(), r.yMaximum())))


def transformar_rectangulo(rect, crs_origen, crs_destino, proyecto, pasos=40):
    """Lleva un rectángulo a otro SRC sin fallar en proyecciones con dominio limitado.

    Primero intenta la transformación normal. Si falla (p. ej. mapa de ubicación con proyección
    ortográfica, cuyas esquinas quedan fuera del globo), muestrea una malla de puntos, ignora los
    que están fuera del dominio y devuelve la caja de los demás. Devuelve None si no hay puntos válidos.
    """
    r = QgsRectangle(rect)
    if not crs_origen.isValid() or not crs_destino.isValid():
        return None  # sin SRC válido no se sabe dónde cae el área: mejor no recortar a ciegas
    if crs_origen == crs_destino:
        return r
    t = QgsCoordinateTransform(crs_origen, crs_destino, proyecto)
    try:
        res = t.transformBoundingBox(r)
        if _rect_finito(res):
            return res
    except QgsCsException:
        pass
    xs, ys = [], []
    for i in range(pasos + 1):
        for j in range(pasos + 1):
            pt = QgsPointXY(r.xMinimum() + r.width() * i / pasos, r.yMinimum() + r.height() * j / pasos)
            try:
                q = t.transform(pt)
            except QgsCsException:
                continue
            if math.isfinite(q.x()) and math.isfinite(q.y()):
                xs.append(q.x())
                ys.append(q.y())
    if not xs:
        return None
    res = QgsRectangle(min(xs), min(ys), max(xs), max(ys))
    res.grow(max(res.width(), res.height()) * 0.02)  # la malla puede no tocar el borde exacto
    return res


# --------------------------------------------------------------------------- principal
def extension_layouts(proyecto, margen=0.25):
    """Unión de las extensiones de los mapas de los layouts (en el SRC del primero).

    Los mapas de ubicación (los que dibujan el recuadro de otro mapa) no cuentan, salvo que no haya otros.
    """
    def es_ubicacion(m):
        try:
            return any(ov.enabled() and ov.linkedMap() is not None and ov.linkedMap() is not m
                       for ov in m.overviews().asList())
        except Exception:
            return False

    mapas = [(lay, it) for lay in proyecto.layoutManager().layouts() for it in lay.items()
             if isinstance(it, QgsLayoutItemMap)]
    principales = [(lay, m) for lay, m in mapas if not es_ubicacion(m)]
    total, crs = None, None
    for lay, it in (principales or mapas):
        a = _atlas_activo(lay)
        if a is not None and it.atlasDriven():
            # el mapa recorre todas las páginas del atlas: cuenta la extensión completa de la cobertura
            c, r = a.coverageLayer().crs(), QgsRectangle(a.coverageLayer().extent())
        else:
            c = it.crs() if it.crs().isValid() else proyecto.crs()
            r = QgsRectangle(it.extent())
        if crs is None:
            crs, total = c, r
        else:
            r = transformar_rectangulo(r, c, crs, proyecto)
            if r is not None:
                total.combineExtentWith(r)
    if total is None:
        return None
    total.grow(max(total.width(), total.height()) * margen)
    return QgsReferencedRectangle(total, crs)


def _recalcular_extensiones(gpkg):
    """Deja correcta la extensión de cada tabla en gpkg_contents."""
    from osgeo import ogr
    ds = ogr.Open(gpkg, 1)
    if ds is None:
        return
    for i in range(ds.GetLayerCount()):
        capa = ds.GetLayerByIndex(i)
        if capa.GetGeomType() != ogr.wkbNone:
            ds.ExecuteSQL(f"RECOMPUTE EXTENT ON {capa.GetName()}")
    ds = None


PREFIJO_TMP = "proyecto_portatil_"


def _borrar_temporal(tmp):
    """Borra la carpeta de trabajo. QGIS/GDAL mantienen algunos archivos abiertos unos segundos
    (agrupación de conexiones), así que lo que no se pueda borrar ahora se reintenta más tarde."""
    shutil.rmtree(tmp, ignore_errors=True)
    if os.path.exists(tmp):
        try:
            from qgis.PyQt.QtCore import QTimer
            for ms in (30000, 120000, 600000):
                QTimer.singleShot(ms, lambda d=tmp: shutil.rmtree(d, ignore_errors=True))
        except Exception:  # without a Qt event loop the leftovers are removed by limpiar_temporales_viejos()
            return


def limpiar_temporales_viejos(horas=2):
    """Elimina carpetas de trabajo de ejecuciones anteriores que hayan quedado en la carpeta temporal."""
    base = tempfile.gettempdir()
    limite = datetime.datetime.now().timestamp() - horas * 3600
    try:
        for n in os.listdir(base):
            ruta = os.path.join(base, n)
            if n.startswith(PREFIJO_TMP) and os.path.isdir(ruta) and os.path.getmtime(ruta) < limite:
                shutil.rmtree(ruta, ignore_errors=True)
    except OSError:
        pass


def _respaldar_si_existe(ruta, rep):
    if os.path.exists(ruta):
        sello = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        base, ext = (ruta, "") if os.path.isdir(ruta) else os.path.splitext(ruta)
        nuevo = f"{base}_anterior_{sello}{ext}"
        try:
            os.replace(ruta, nuevo)
        except OSError:
            raise ErrorEmpaquetado(t(f"«{os.path.basename(ruta)}» ya existe y está en uso (¿abierto en QGIS u otro "
                                     "programa?). Ciérralo o elige otro nombre de salida.",
                                     f"«{os.path.basename(ruta)}» already exists and is in use (open in QGIS or another "
                                     "program?). Close it or choose another output name."))
        rep.aviso(t(f"Ya existía «{os.path.basename(ruta)}»; se renombró a «{os.path.basename(nuevo)}» (no se borró).",
                    f"«{os.path.basename(ruta)}» already existed; it was renamed to «{os.path.basename(nuevo)}» (not deleted)."))


def empaquetar(origen, salida_gpkg, ids_recortar=(), extension=None, copiar_web=False,
               crear_zip=True, feedback=None, proyecto_vivo=None, omitir_rotas=False):
    """
    origen: ruta .qgz/.qgs o URI de proyecto (geopackage:..., postgresql:...).
    salida_gpkg: ruta del GeoPackage portátil a crear.
    ids_recortar: ids de capas que se recortan a 'extension' (QgsReferencedRectangle).
    proyecto_vivo: el proyecto abierto en QGIS (opcional). Se usa como respaldo para leer capas que solo
        resuelven dentro de él (p. ej. capas virtuales que consultan otras capas del proyecto).
    Devuelve un diccionario con el resumen.
    """
    rep = Reporte(feedback)
    salida_gpkg = os.path.abspath(salida_gpkg)
    if not salida_gpkg.lower().endswith(".gpkg"):
        salida_gpkg += ".gpkg"
    destino_dir = os.path.dirname(salida_gpkg)
    tallo = os.path.splitext(os.path.basename(salida_gpkg))[0]
    nombre_proy = nombre_seguro(tallo, 80)
    nombre_archivos = t(f"{tallo}_archivos", f"{tallo}_files")
    if not os.path.isdir(destino_dir):
        raise ErrorEmpaquetado(t(f"No existe la carpeta de salida: {destino_dir}", f"Output folder does not exist: {destino_dir}"))

    # ---------- 1. leer el proyecto original en un objeto independiente (no se toca el original)
    rep.info(t(f"Leyendo el proyecto: {origen}", f"Reading project: {origen}"))
    p = QgsProject()
    if not p.read(origen):
        det = p.error() if hasattr(p, 'error') else origen
        raise ErrorEmpaquetado(t(f"No se pudo leer el proyecto: {det}", f"Could not read the project: {det}"))
    ctx = p.transformContext()
    capas = list(p.mapLayers().values())
    rep.progreso(5)

    # fuentes del proyecto que la salida no puede pisar
    for c in capas:
        r = _ruta_archivo(c.source())
        if r and os.path.normcase(os.path.abspath(r)) == os.path.normcase(salida_gpkg):
            raise ErrorEmpaquetado(t("La salida es el mismo archivo que usa una capa del proyecto. Elige otro nombre.",
                                     "The output is the same file used by a project layer. Choose another name."))
    ruta_proy = _ruta_archivo(origen.replace("geopackage:", "").split("?")[0])
    if ruta_proy and os.path.normcase(os.path.abspath(ruta_proy)) == os.path.normcase(salida_gpkg):
        raise ErrorEmpaquetado(t("La salida es el mismo GeoPackage donde está guardado el proyecto. Elige otro nombre.",
                                 "The output is the same GeoPackage where the project is stored. Choose another name."))

    cobertura = capas_cobertura_atlas(p)
    embebidas = [c.name() for c in capas if p.layerIsEmbedded(c.id())]
    if embebidas:
        raise ErrorEmpaquetado(t("Estas capas están incrustadas desde otro proyecto y no se pueden empaquetar: "
                                 + ", ".join(embebidas) + ". Clic derecho → quitar incrustación, guarda y reintenta.",
                                 "These layers are embedded from another project and cannot be packaged: "
                                 + ", ".join(embebidas) + ". Right click → remove embedding, save and try again."))

    # clasificar
    web, rotas, plan, fuente, omitidas = [], [], [], {}, []
    for c in capas:
        prov = (c.providerType() or "").lower()
        es_web = False
        if isinstance(c, QgsVectorLayer):
            es_web = (prov in PROVEEDORES_VECTOR_WEB or _es_url(c.source())) and not copiar_web
            tipo = "vector"
        elif isinstance(c, QgsRasterLayer):
            es_web = prov in PROVEEDORES_RASTER_WEB or "type=xyz" in c.source() or _es_url(c.source())
            tipo = "raster" if prov == "gdal" else ("web" if es_web else "otro")
        elif isinstance(c, QgsVectorTileLayer):
            partes = QgsProviderRegistry.instance().decodeUri(c.providerType(), c.source())
            local = partes.get("path") or partes.get("url")
            es_web = not (local and os.path.exists(str(local)))
            tipo = "archivo"
        elif isinstance(c, QgsMeshLayer) or (QgsPointCloudLayer and isinstance(c, QgsPointCloudLayer)):
            tipo = "archivo"
        else:
            tipo = "proyecto"  # anotaciones, grupos, etc.: viven en el proyecto
        if es_web:
            web.append(c)
            continue
        fuente[c.id()] = c
        viva = proyecto_vivo.mapLayer(c.id()) if proyecto_vivo is not None else None
        if prov == "memory":
            # las capas temporales NO se guardan en el archivo del proyecto: sus datos solo existen en QGIS abierto
            if viva is not None and viva.isValid() and type(viva) is type(c):
                fuente[c.id()] = viva
            else:
                rep.aviso(t(f"«{c.name()}» es una capa temporal: sus datos no están en el archivo del proyecto "
                            "y se empaqueta vacía. Ejecuta la herramienta con el proyecto abierto en QGIS.",
                            f"«{c.name()}» is a temporary layer: its data is not in the project file "
                            "and it is packaged empty. Run the tool with the project open in QGIS."))
        if tipo != "proyecto" and not c.isValid():
            viva = proyecto_vivo.mapLayer(c.id()) if proyecto_vivo is not None else None
            if viva is not None and viva.isValid() and type(viva) is type(c):
                fuente[c.id()] = viva  # se copian los datos desde la capa del proyecto abierto
            elif omitir_rotas:
                omitidas.append(c)
                rep.aviso(t(f"«{c.name()}» no carga en el proyecto original; se deja tal cual (seguirá sin cargar). "
                            f"Fuente: {c.source()[:150]}",
                            f"«{c.name()}» does not load in the original project; it is left as is (it will still not load). "
                            f"Source: {c.source()[:150]}"))
                continue
            else:
                rotas.append(c.name())
        plan.append((c, tipo))
    if rotas:
        raise ErrorEmpaquetado(t("Estas capas no cargan en el proyecto original (fuente no encontrada): "
                                 + ", ".join(rotas) + ". Repáralas o elimínalas y guarda, o activa la opción "
                                 "«Continuar aunque haya capas que no cargan».",
                                 "These layers do not load in the original project (source not found): "
                                 + ", ".join(rotas) + ". Fix or remove them and save, or enable the option "
                                 "«Continue even if some layers do not load»."))

    # ---------- 2. construir en una carpeta temporal local (evita problemas de OneDrive)
    limpiar_temporales_viejos()
    tmp = tempfile.mkdtemp(prefix=PREFIJO_TMP)
    try:
        gpkg = os.path.join(tmp, tallo + ".gpkg")
        archivos = os.path.join(tmp, nombre_archivos)
        from osgeo import ogr
        ds = ogr.GetDriverByName("GPKG").CreateDataSource(gpkg)
        del ds  # closes the new (empty) GeoPackage

        usadas, ya_copiadas, resumen = set(), {}, []
        recortadas = []  # (nombre, antes, después); después None en rásters
        total = max(1, len(plan))
        for n, (c, tipo) in enumerate(plan):
            if rep.cancelado():
                raise ErrorEmpaquetado(t("Cancelado por el usuario.", "Canceled by the user."))
            rep.progreso(5 + int(70 * n / total))
            crs_orig = QgsCoordinateReferenceSystem(c.crs())
            f = fuente[c.id()]
            recortar = extension is not None and c.id() in set(ids_recortar)
            if recortar and c.id() in cobertura:
                recortar = False
                rep.aviso(t(f"«{c.name()}» es la capa de cobertura de un atlas: se copia completa (sin recortar) "
                            "para conservar todas las páginas.",
                            f"«{c.name()}» is an atlas coverage layer: it is copied in full (not clipped) "
                            "to keep every page."))
            ext_capa = None
            if recortar:
                ext_capa = transformar_rectangulo(extension, extension.crs(), c.crs(), p)
                if ext_capa is None:
                    recortar = False
                    if not extension.crs().isValid() or not c.crs().isValid():
                        rep.aviso(t(f"«{c.name()}»: el área de recorte o la capa no tienen un sistema de coordenadas "
                                    "válido (¿proyecto guardado con otra versión de QGIS o con un SRC personalizado?); "
                                    "se copia completa, sin recortar.",
                                    f"«{c.name()}»: the clipping area or the layer has no valid coordinate system "
                                    "(project saved with another QGIS version, or a custom CRS?); "
                                    "it is copied in full, without clipping."))
                    else:
                        src = c.crs().authid() or c.crs().description()
                        rep.aviso(t(f"«{c.name()}»: el área de recorte no se puede expresar en su sistema de "
                                    f"coordenadas ({src}); se copia completa, sin recortar.",
                                    f"«{c.name()}»: the clipping area cannot be expressed in its coordinate system "
                                    f"({src}); it is copied in full, without clipping."))

            if tipo == "vector":
                clave = (f.providerType(), f.source(), f.subsetString(), f.crs().toWkt(),
                         tuple(_campos_a_copiar(f)[0]), recortar)
                antes = f.featureCount()
                if clave in ya_copiadas:
                    tabla = ya_copiadas[clave]
                    rep.info(t(f"• {c.name()}: reutiliza la tabla «{tabla}» (misma fuente)", f"• {c.name()}: reuses table «{tabla}» (same source)"))
                else:
                    tabla = nombre_seguro(c.name())
                    base, k = tabla, 2
                    while tabla in usadas:
                        tabla, k = f"{base}_{k}", k + 1
                    usadas.add(tabla)
                    rep.info(t(f"• {c.name()}  [{c.providerType()}] → tabla «{tabla}»", f"• {c.name()}  [{c.providerType()}] → table «{tabla}»"))
                    copiar_vector(f, gpkg, tabla, ctx, ext_capa, rep, feedback)
                    ya_copiadas[clave] = tabla
                filtro = f.subsetString()
                c.setDataSource(f"{gpkg}|layername={tabla}", c.name(), "ogr", QgsDataProvider.ProviderOptions())
                if c.subsetString():
                    c.setSubsetString("")
                if not c.isValid():
                    raise ErrorEmpaquetado(t(f"La capa «{c.name()}» no cargó desde el GeoPackage nuevo.",
                                             f"Layer «{c.name()}» did not load from the new GeoPackage."))
                if c.crs() != crs_orig:
                    c.setCrs(crs_orig)
                despues = c.featureCount()
                if filtro:
                    rep.info(t(f"   tenía el filtro [{filtro}]: se copiaron solo sus {despues} entidades",
                               f"   it had the filter [{filtro}]: only its {despues} features were copied"))
                if recortar:
                    rep.info(t(f"   recortada al área: {antes} → {despues} entidades", f"   clipped to the area: {antes} → {despues} features"))
                    if (antes < 0 or despues < antes) and (c.name(), antes, despues) not in recortadas:
                        recortadas.append((c.name(), antes, despues))  # solo las que quedaron incompletas
                elif not filtro and antes >= 0 and despues != antes:
                    raise ErrorEmpaquetado(t(f"«{c.name()}»: se esperaban {antes} entidades y se copiaron {despues}.",
                                             f"«{c.name()}»: {antes} features were expected and {despues} were copied."))
                try:
                    if hasattr(c, "saveStyleToDatabaseV2"):
                        c.saveStyleToDatabaseV2(c.name(), t("Estilo del proyecto portátil", "Portable project style"), True, "")
                    else:
                        c.saveStyleToDatabase(c.name(), t("Estilo del proyecto portátil", "Portable project style"), True, "")
                except Exception as ex:  # el estilo igual queda en el proyecto
                    rep.aviso(t(f"No se guardó el estilo de «{c.name()}» en layer_styles ({ex}); sí queda en el proyecto.",
                                f"The style of «{c.name()}» was not saved in layer_styles ({ex}); it is still in the project."))
                resumen.append((c.name(), f"GeoPackage:{tabla}", despues))

            elif tipo == "raster":
                os.makedirs(archivos, exist_ok=True)
                nom = nombre_seguro(c.name())
                base, k = nom, 2
                while os.path.exists(os.path.join(archivos, nom + ".tif")):
                    nom, k = f"{base}_{k}", k + 1
                dst = os.path.join(archivos, nom + ".tif")
                rep.info(t(f"• {c.name()}  [ráster] → {nombre_archivos}/{nom}.tif", f"• {c.name()}  [raster] → {nombre_archivos}/{nom}.tif"))
                bandas = f.bandCount()
                copiar_raster(f, dst, ext_capa)
                if ext_capa is not None:
                    recortadas.append((c.name(), None, None))
                c.setDataSource(dst, c.name(), "gdal", QgsDataProvider.ProviderOptions())
                if not c.isValid() or c.bandCount() != bandas:
                    raise ErrorEmpaquetado(t(f"El ráster «{c.name()}» no cargó bien desde su copia.",
                                             f"Raster «{c.name()}» did not load correctly from its copy."))
                if c.crs() != crs_orig:
                    c.setCrs(crs_orig)
                resumen.append((c.name(), f"{nombre_archivos}/{nom}.tif", None))

            elif tipo == "archivo":
                reg = QgsProviderRegistry.instance()
                partes = reg.decodeUri(c.providerType(), c.source())
                clave = "path" if partes.get("path") else "url"
                ruta = partes.get(clave)
                if not ruta or not os.path.exists(str(ruta)):
                    rep.aviso(t(f"«{c.name()}» ({c.providerType()}): no se identificó su archivo; queda como estaba.",
                                f"«{c.name()}» ({c.providerType()}): its file could not be identified; left as is."))
                    continue
                nom = nombre_seguro(c.name())
                dst = copiar_archivo_fuente(str(ruta), archivos, nom)
                partes[clave] = dst
                c.setDataSource(reg.encodeUri(c.providerType(), partes), c.name(), c.providerType(),
                                QgsDataProvider.ProviderOptions())
                rep.info(f"• {c.name()}  [{c.providerType()}] → {nombre_archivos}/{os.path.basename(dst)}")
                if not c.isValid():
                    raise ErrorEmpaquetado(t(f"«{c.name()}» no cargó desde su copia.", f"«{c.name()}» did not load from its copy."))
                resumen.append((c.name(), f"{nombre_archivos}/{os.path.basename(dst)}", None))

        for c in web:
            rep.aviso(t(f"«{c.name()}» es un servicio en línea ({c.providerType()}): se deja igual y requiere internet.",
                        f"«{c.name()}» is an online service ({c.providerType()}): left as is, it requires internet."))

        # ---------- 3. imágenes: símbolos, etiquetas y layouts
        rep.progreso(78)
        inc = Incrustador(rep)
        for c in capas:
            if isinstance(c, QgsVectorLayer):
                inc.renderer(c.renderer())
                inc.etiquetas(c)
            if c.isValid() and c.id() not in {o.id() for o in omitidas}:
                inc.estilos(c)
        inc.layouts(p)
        n_dd = inc.imagenes_por_expresion(p, archivos, nombre_archivos)

        # ---------- 4. guardar el proyecto dentro del GeoPackage con rutas relativas
        if RUTAS_RELATIVAS is not None:
            p.setFilePathStorage(RUTAS_RELATIVAS)
        else:
            p.writeEntry("Paths", "/Absolute", False)
        if hasattr(p, "setPresetHomePath"):
            p.setPresetHomePath("")
        for c in capas:  # calcular extensiones ahora: durante el guardado el GeoPackage está bloqueado
            if c.isValid() and c.id() not in {w.id() for w in web + omitidas}:
                c.extent()
        uri = f"geopackage:{gpkg}?projectName={nombre_proy}"
        if not p.write(uri):
            raise ErrorEmpaquetado(t(f"No se pudo guardar el proyecto en el GeoPackage: {p.error()}",
                                     f"Could not save the project in the GeoPackage: {p.error()}"))
        rep.progreso(85)
        ids_web = {w.id() for w in web} | {o.id() for o in omitidas}
        nombres_web = [w.name() for w in web]
        conteos = {c.id(): (c.name(), c.featureCount()) for c in capas
                   if isinstance(c, QgsVectorLayer) and c.id() not in ids_web}
        nombres_omitidas = [o.name() for o in omitidas]
        del p, capas, web, plan, fuente, omitidas
        _recalcular_extensiones(gpkg)

        # ---------- 5. verificación: abrir una COPIA en otra carpeta y comprobar todo
        rep.info(t("Verificando: se abre una copia del paquete en otra carpeta…",
                   "Verifying: opening a copy of the package from another folder…"))
        verif = os.path.join(tmp, "verificacion")
        os.makedirs(verif)
        shutil.copy2(gpkg, verif)
        if os.path.isdir(archivos):
            shutil.copytree(archivos, os.path.join(verif, nombre_archivos))
        gv = os.path.join(verif, tallo + ".gpkg")
        pv = QgsProject()
        if not pv.read(f"geopackage:{gv}?projectName={nombre_proy}"):
            raise ErrorEmpaquetado(t("La verificación falló: el proyecto no abre desde la copia.",
                                     "Verification failed: the project does not open from the copy."))
        problemas = []
        for c in pv.mapLayers().values():
            prov = (c.providerType() or "").lower()
            if c.id() in ids_web:
                continue
            ruta = _ruta_archivo(c.source())
            if ruta and not _dentro_de(ruta, verif):
                problemas.append(t(f"«{c.name()}» sigue apuntando fuera del paquete: {ruta}",
                                   f"«{c.name()}» still points outside the package: {ruta}"))
            elif isinstance(c, (QgsVectorLayer, QgsRasterLayer, QgsMeshLayer)) and not c.isValid():
                problemas.append(t(f"«{c.name()}» no carga desde el paquete", f"«{c.name()}» does not load from the package"))
            elif isinstance(c, QgsVectorLayer) and c.id() in conteos and c.featureCount() != conteos[c.id()][1]:
                problemas.append(t(f"«{c.name()}»: cambió el número de entidades al reabrir",
                                   f"«{c.name()}»: the number of features changed when reopening"))
        for lay in pv.layoutManager().layouts():
            for it in lay.items():
                # solo cuentan las imágenes incrustadas por esta herramienta (las que ya faltaban se avisaron antes)
                if isinstance(it, QgsLayoutItemPicture) and it.picturePath().startswith("base64:") \
                        and hasattr(it, "isMissingImage") and it.isMissingImage():
                    problemas.append(t(f"Layout «{lay.name()}»: una imagen no se encuentra ({it.picturePath()[:80]})",
                                       f"Layout «{lay.name()}»: an image cannot be found ({it.picturePath()[:80]})"))
            # imágenes calculadas por expresión (atlas): cada página debe encontrar su copia dentro del paquete
            K = _clave_imagen()
            fotos = [(it, it.dataDefinedProperties().property(K), inc.esperadas_dd[(lay.name(), it.uuid())])
                     for it in lay.items()
                     if isinstance(it, QgsLayoutItemPicture) and (lay.name(), it.uuid()) in inc.esperadas_dd]
            if fotos:
                faltan_dd = []
                for pag in recorrer_paginas(lay):
                    for it, pr, paginas in fotos:
                        if pag in paginas:
                            v = _valor_texto(pr, it.createExpressionContext())
                            if not (os.path.isfile(v) and _dentro_de(v, verif)):
                                faltan_dd.append((pag + 1, v))
                for pag, v in faltan_dd[:5]:
                    problemas.append(t(f"Layout «{lay.name()}», página {pag}: la imagen no se encuentra dentro del "
                                       f"paquete ({v})",
                                       f"Layout «{lay.name()}», page {pag}: the image is not found inside the "
                                       f"package ({v})"))
                if len(faltan_dd) > 5:
                    problemas.append(t(f"Layout «{lay.name()}»: … y {len(faltan_dd) - 5} casos más.",
                                       f"Layout «{lay.name()}»: … and {len(faltan_dd) - 5} more."))
        del pv
        if problemas:
            raise ErrorEmpaquetado(t("La verificación encontró problemas:", "Verification found problems:")
                                   + "\n  - " + "\n  - ".join(problemas))

        xml = leer_xml_proyecto_gpkg(gv, nombre_proy)
        externas = referencias_externas(xml, verif)
        for r in externas:
            rep.aviso(t(f"El proyecto menciona un archivo externo que no va en el paquete: {r}",
                        f"The project references an external file that is not included in the package: {r}"))
        familias = fuentes_usadas(xml)
        instaladas = _familias_instaladas()
        rep.progreso(92)

        # ---------- 6. entregar en la carpeta de destino (sin borrar nada existente)
        final = os.path.join(destino_dir, tallo + ".gpkg")
        _respaldar_si_existe(final, rep)
        shutil.copy2(gpkg, final)
        zip_final = None
        _respaldar_si_existe(os.path.join(destino_dir, nombre_archivos), rep)
        if os.path.isdir(archivos):
            shutil.copytree(archivos, os.path.join(destino_dir, nombre_archivos))
            if crear_zip:
                zip_final = os.path.join(destino_dir, tallo + ".zip")
                _respaldar_si_existe(zip_final, rep)
                with zipfile.ZipFile(zip_final, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
                    z.write(gpkg, tallo + ".gpkg")
                    for raiz, _, nombres in os.walk(archivos):
                        for nm in nombres:
                            a = os.path.join(raiz, nm)
                            z.write(a, os.path.relpath(a, tmp))
        rep.progreso(100)
    finally:
        _borrar_temporal(tmp)

    # ---------- resumen
    mb = os.path.getsize(final) / 1048576
    rep.info("")
    rep.info("=" * 60)
    rep.info(t(f"LISTO. Paquete verificado: {final}  ({mb:.1f} MB)", f"DONE. Package verified: {final}  ({mb:.1f} MB)"))
    if zip_final:
        rep.info(t(f"Hay rásters u otros archivos en «{nombre_archivos}». Para compartir usa el ZIP: {zip_final}",
                   f"There are rasters or other files in «{nombre_archivos}». To share, use the ZIP: {zip_final}"))
    rep.info(t(f"Proyecto dentro del GeoPackage: «{nombre_proy}»", f"Project inside the GeoPackage: «{nombre_proy}»"))
    rep.info(t(f"Capas copiadas: {len(resumen)} · en línea: {len(nombres_web)} · imágenes incrustadas: {len(inc.cache)}",
               f"Layers copied: {len(resumen)} · online: {len(nombres_web)} · embedded images: {len(inc.cache)}"))
    if recortadas:
        rep.aviso(t(f"{len(recortadas)} capa(s) quedaron RECORTADAS al área de trabajo (no están completas en el paquete):",
                    f"{len(recortadas)} layer(s) were CLIPPED to the working area (they are not complete in the package):"))
        for nom, antes, despues in recortadas:
            if despues is None:
                rep.info(t(f"   – {nom}: ráster recortado al área", f"   – {nom}: raster clipped to the area"))
            elif antes < 0:
                rep.info(t(f"   – {nom}: {despues} entidades", f"   – {nom}: {despues} features"))
            else:
                rep.info(t(f"   – {nom}: {despues} de {antes} entidades", f"   – {nom}: {despues} of {antes} features"))
        rep.info(t("   Si necesitas alguna completa, vuelve a ejecutar sin marcarla en «Capas grandes a recortar» "
                   "(Parámetros avanzados).",
                   "   If you need any of them complete, run again without ticking it in «Large layers to clip» "
                   "(Advanced parameters)."))
    if n_dd:
        rep.info(t(f"Imágenes calculadas por expresión (p. ej. logos del atlas) copiadas: {n_dd}, en «{nombre_archivos}/imagenes».",
                   f"Expression-based images (e.g. atlas logos) copied: {n_dd}, in «{nombre_archivos}/imagenes»."))
    if familias:
        faltan = [f for f in familias if f not in instaladas]
        rep.info(t("Fuentes tipográficas usadas (deben estar instaladas en la otra PC): ",
                   "Fonts used (they must be installed on the other computer): ") + ", ".join(familias))
        if faltan:
            rep.aviso(t("Estas fuentes no están instaladas ni en esta PC: ",
                        "These fonts are not installed even on this computer: ") + ", ".join(faltan))
    rep.info(t("No le cambies el nombre al .gpkg: el proyecto lo busca por su nombre.",
               "Do not rename the .gpkg: the project looks for it by name."))
    rep.info(t("Abrir en otra PC: Proyecto → Abrir desde → GeoPackage.",
               "To open on another computer: Project → Open From → GeoPackage."))
    return {"gpkg": final, "zip": zip_final, "proyecto": nombre_proy, "capas": resumen,
            "web": nombres_web, "omitidas": nombres_omitidas, "fuentes": familias, "avisos": rep.avisos}
