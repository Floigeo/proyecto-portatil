# Proyecto portátil · Portable Project

**Complemento de QGIS para compartir proyectos sin capas rotas.**
**A QGIS plugin to share projects without broken layers.**

[Español](#español) · [English](#english)

<!-- Captura sugerida: docs/img/antes-despues.png (izquierda: capas con signo de admiración; derecha: el mismo proyecto abierto completo) -->

---

## Español

¿Mandaste un proyecto de QGIS y en la otra computadora salieron capas con signo de admiración, logos que faltan y símbolos rotos? **Proyecto portátil** lo resuelve con un clic. Convierte tu proyecto en **un solo GeoPackage** que contiene:

- ✅ todas las capas: shapefiles, GeoPackage, CSV, KML, capas temporales, virtuales, PostGIS…
- ✅ estilos, etiquetas, grupos, temas de mapa y **layouts**;
- ✅ las imágenes **incrustadas**: logos, gráficos, símbolos SVG propios;
- ✅ **atlas** completos: todas las páginas, cada una con su logo;
- ✅ los rásters como GeoTIFF comprimido, en un ZIP listo para compartir.

**Tu proyecto original no se modifica.** Al final, el complemento **verifica** el paquete abriéndolo desde otra carpeta. Si algo no quedó bien, no entrega nada y te dice por qué.

### Instalar

- **Desde QGIS:** *Complementos → Administrar e instalar complementos*, busca **Proyecto portátil** e instálalo.
- **Desde un ZIP:** descarga `proyecto_portatil_v1.2.2.zip` desde [Releases](https://github.com/Floigeo/proyecto-portatil/releases) y en QGIS usa *Complementos → Administrar e instalar complementos → Instalar a partir de ZIP*.

### Usar

1. Guarda tu proyecto.
2. Pulsa el botón **Empaquetar proyecto portátil** 📦.
3. Elige dónde guardar el `.gpkg` y pulsa **Ejecutar**.
4. En la otra computadora: **Proyecto → Abrir desde → GeoPackage**.

Guía completa: [proyecto_portatil/LEEME.md](proyecto_portatil/LEEME.md)

**¿Quieres probarlo?** La carpeta [ejemplo/](ejemplo/) tiene un proyecto pequeño con datos ficticios: un atlas de 6 páginas con un logo por página, un símbolo SVG propio y una marca en el layout.

Compatible con QGIS 3.34+ y QGIS 4 (probado en 3.44 LTR y 4.2). Interfaz en español e inglés.

---

## English

Ever sent a QGIS project and the other computer showed broken layers, missing logos and lost symbols? **Portable Project** fixes that in one click. It turns your project into **a single GeoPackage** containing:

- ✅ every layer: shapefiles, GeoPackage, CSV, KML, temporary and virtual layers, PostGIS…
- ✅ styles, labels, groups, map themes and **layouts**;
- ✅ **embedded** images: logos, charts, custom SVG symbols;
- ✅ complete **atlases**: every page, each with its own logo;
- ✅ rasters as compressed GeoTIFF, in a ZIP ready to share.

**Your original project is never modified.** At the end, the plugin **verifies** the package by opening it from another folder. If anything is wrong, it delivers nothing and tells you why.

### Install

- **From QGIS:** *Plugins → Manage and Install Plugins*, search for **Portable Project** and install it.
- **From a ZIP:** download `proyecto_portatil_v1.2.2.zip` from [Releases](https://github.com/Floigeo/proyecto-portatil/releases) and in QGIS use *Plugins → Manage and Install Plugins → Install from ZIP*.

### Use

1. Save your project.
2. Click **Package portable project** 📦.
3. Choose where to save the `.gpkg` and click **Run**.
4. On the other computer: **Project → Open From → GeoPackage**.

Full guide: [proyecto_portatil/README.md](proyecto_portatil/README.md)

**Want to try it?** The [ejemplo/](ejemplo/) folder has a small project with fictional data: a 6-page atlas with one logo per page, a custom SVG symbol and a layout badge.

Works with QGIS 3.34+ and QGIS 4 (tested on 3.44 LTR and 4.2). Interface in Spanish and English.

---

## Autor · Author

**Florencio García · Distrito Geo** · distritogeo01@gmail.com

Desarrollado con ayuda de Claude (Anthropic). · Developed with the help of Claude (Anthropic).

¿Encontraste un error o tienes una idea? Abre un [issue](https://github.com/Floigeo/proyecto-portatil/issues).
Found a bug or have an idea? Open an [issue](https://github.com/Floigeo/proyecto-portatil/issues).

## Licencia · License

GNU General Public License v2.0 o posterior · or later. Ver · see [LICENSE](LICENSE).
