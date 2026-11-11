# Portable Project (Proyecto portátil), a QGIS plugin

Turns the project you have open into a **self-contained GeoPackage**: layers, styles, layouts and images. That single file opens exactly the same on any computer.

Compatible with QGIS 3.34 or later and QGIS 4.x. Tested on QGIS 3.44 LTR and QGIS 4.2.1.

The interface is shown in Spanish when QGIS runs in Spanish, and in English for any other language. *Español: ver LEEME.md.*

Author: **Florencio García · Distrito Geo** (distritogeo01@gmail.com). Developed with the help of Claude (Anthropic). License: GNU GPL v2 or later.

## Install (once per computer)

1. In QGIS: **Plugins → Manage and Install Plugins → Install from ZIP**.
2. Choose `proyecto_portatil_v1.2.2.zip` → **Install Plugin**.
3. A button (a box with a map) appears on the toolbar. The tool is also under **Plugins → Portable Project** and in the **Processing Toolbox → Portable Project**.

## Use

1. **Save your project** (Ctrl+S). The package is built from the saved file, and your project is **not modified**.
2. Click **Package portable project**.
3. In **Portable GeoPackage to create**, choose a folder and a name, for example `My study area map.gpkg`.
4. **Every layer is copied in full**, exactly as it is in your project. You do not need to tick anything else.
   - Optional, under **Advanced parameters → Large layers to clip**: tick only the very large layers you want to reduce to your working area (for example nationwide localities or a national raster). **Those layers keep only the features in the area**; do not tick the ones you need complete.
   - If you leave the **Clipping area** empty, the extent of your layout maps plus a 25 % margin is used. Locator maps (maps that show the frame of another map, such as a globe) are not counted.
   - Clipping keeps whole any feature that touches the area.
   - If a layer cannot be clipped (for example because of its coordinate system), it is copied in full and a warning is logged.
   - **Atlas**: the atlas coverage layer is never clipped (every page is kept), and the automatic area spans every page, not just the one shown in the layout.
5. Click **Run** and read the log. It must end with **DONE. Package verified**.

### Output

| Case | Result | What to share |
|---|---|---|
| Vector layers only | `Name.gpkg` | that file |
| There are also rasters, meshes or point clouds | `Name.gpkg`, the folder `Name_files/` and `Name.zip` | the **ZIP** |

If a package with the same name already exists, it is **not deleted**: it is renamed to `..._anterior_DATE`.

### Opening it on another computer

1. If you received a ZIP, extract it.
2. In QGIS: **Project → Open From → GeoPackage**, choose the `.gpkg` and then the project.
   - You can also find the `.gpkg` in the **Browser** panel, expand it and double-click the project.

**Important rules:**
- **Do not rename the .gpkg**: the project looks for it by name. You can move it to another folder.
- If there is a `_files` folder, keep it next to the `.gpkg`.
- **Fonts**: the log lists the fonts used by the project; they must be installed on the other computer. In QGIS 3.28+ you can enable *Settings → Options → Fonts → automatically download missing, freely licensed fonts*.
- **Online services** (ArcGIS, OSM, WMS, XYZ basemaps) stay as they are and need internet.

## What it does, step by step

1. Reads a copy of the saved project. It never writes to your project or your data.
2. Copies every vector layer into the GeoPackage: shapefiles, GeoPackage, CSV, GeoJSON, KML, temporary layers, virtual layers, PostGIS…
   - Joins and virtual fields are kept as joins and expressions, not duplicated.
   - If a layer has a filter, only the filtered features are copied.
   - If an `fid` field clashes with the GeoPackage identifier, it is kept as a regular field.
3. Copies rasters as compressed GeoTIFF and builds overviews for large ones.
4. Points each layer to its copy. Style, labels, order, groups, map themes and layouts are kept.
5. Saves each layer's style in the GeoPackage `layer_styles` table, so a table dragged into another project brings its style too.
6. Embeds external images: layout pictures and logos, custom SVG symbols, raster image fills and SVG label backgrounds, also inside each layer's saved styles and inside layout maps with "Lock styles for layers". Images shipped with QGIS do not need embedding.
7. **Expression-based images** (for example each atlas page's logo taken from a field): evaluates the expression on every page, copies those images to `Name_files/imagenes/` and adjusts the expression so they are found next to the GeoPackage. Verification checks page by page that every logo is found.
8. Saves the project inside the GeoPackage with relative paths.
9. **Verifies**: opens a copy of the package from another folder and checks that:
   - every layer loads from the package, with no path to your original folders;
   - the number of features is the same;
   - the layout images are found.

   If anything fails, it delivers nothing and explains why.

## Warnings you may see

- **Temporary layer**: its data only exists while QGIS is open. Run the tool with the project open so it is included.
- **Layer that does not load**: fix it or remove it from the project before packaging (or enable *Continue even if some layers do not load*).
- **Layer embedded from another project**: remove the embedding first.
- **Expression-based image that does not exist even on this computer**: the path was already broken in the original project (e.g. it points to another computer); it will still be missing.
- **The project references an external file**: for example a `.ui` form or an action pointing to a file. You are warned so you can decide.

## Doing it by hand (without the plugin)

1. **Package layers** (Processing Toolbox → Database), with *Save layer styles into GeoPackage* enabled.
2. For each layer: right click → **Change Data Source…** → choose its table in the new GeoPackage.
3. In layouts: for each picture, ▼ menu next to the path → **Embed File**.
4. Project → Properties → General → **Save paths: Relative**.
5. **Project → Save To → GeoPackage**, choosing the same GeoPackage.
6. Test by copying the `.gpkg` to another folder and opening it from there.

## Changelog

- **1.2.2**: clipping moves to *Advanced parameters*, so the default is to take the whole project as it is; the end of the log lists the layers that were clipped (how many features they kept out of how many).
- **1.2.1**: atlas logos built with `@project_folder` are found in the package too; images inside layout maps with "Lock styles for layers" and inside each layer's saved styles are embedded.
- **1.2.0**: atlas: the coverage layer is no longer clipped, the automatic area covers every page and expression-based logos travel with the package (verified page by page).
- **1.1.0**: English interface (chosen automatically from the QGIS language); if the clipping area or the layer has no valid coordinate system, it no longer clips "blindly": the layer is copied in full with a warning; tested on QGIS 3.44 LTR and 4.2.1; first public release. In an English QGIS, the raster folder is called `Name_files/`.
- **1.0.1**: fixes *"Point outside of projection domain"* when clipping in projects with an orthographic locator map (globe) or other coordinate systems with a limited domain. The automatic area ignores locator maps.
- **1.0.0**: first version.
