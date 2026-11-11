# Proyecto portátil, complemento de QGIS

Convierte el proyecto que tienes abierto en un **GeoPackage autocontenido**: capas, estilos, layouts e imágenes. Ese archivo abre igual en cualquier computadora.

Compatible con QGIS 3.34 o superior y con QGIS 4.x. Se probó en QGIS 3.44 LTR y en QGIS 4.2.1.

La interfaz aparece en español si QGIS está en español, y en inglés en cualquier otro idioma. *English: see README.md.*

Autor: **Florencio García · Distrito Geo** (distritogeo01@gmail.com). Desarrollado con ayuda de Claude (Anthropic). Licencia GNU GPL v2 o posterior.

## Instalar (una vez por computadora)

1. En QGIS: **Complementos → Administrar e instalar complementos → Instalar a partir de ZIP**.
2. Elige `proyecto_portatil_v1.2.2.zip` → **Instalar complemento**.
3. Aparece el botón (una caja con un mapa) en la barra de herramientas. También está en **Complementos → Proyecto portátil** y en la **Caja de herramientas de Procesamiento → Proyecto portátil**.

## Usar

1. **Guarda tu proyecto** (Ctrl+S). El paquete se arma a partir del archivo guardado, y tu proyecto **no se modifica**.
2. Pulsa el botón **Empaquetar proyecto portátil**.
3. En **GeoPackage portátil a crear**, elige la carpeta y el nombre. Por ejemplo: `Mapa de mi área de estudio.gpkg`.
4. **Todas las capas se copian completas**, tal cual están en tu proyecto. No necesitas marcar nada más.
   - Opcional, en **Parámetros avanzados → Capas grandes a recortar**: marca solo las capas muy grandes que quieras reducir a tu área de trabajo (por ejemplo, localidades de todo el país o un ráster nacional). **De esas capas solo se conservan las entidades del área**; no marques las que necesites completas.
   - Si dejas vacía el **Área de recorte**, se usa el área de los mapas de tus layouts más un 25 % de margen. No se cuentan los mapas de ubicación (los que muestran el recuadro de otro mapa, como un globo terráqueo).
   - El recorte conserva completas las entidades que tocan el área.
   - Si alguna capa no se puede recortar (por ejemplo, por su sistema de coordenadas), se copia completa y se avisa en el registro.
   - **Atlas**: la capa de cobertura del atlas nunca se recorta (se conservan todas las páginas), y el área automática abarca todas las páginas, no solo la que se ve en el layout.
5. Pulsa **Ejecutar** y lee el registro. Al final debe decir **LISTO. Paquete verificado**.

### Qué se genera

| Caso | Resultado | Qué compartir |
|---|---|---|
| Solo capas vectoriales | `Nombre.gpkg` | ese archivo |
| También hay rásters, mallas o nubes de puntos | `Nombre.gpkg`, la carpeta `Nombre_archivos/` y `Nombre.zip` | el **ZIP** |

Si ya existía un paquete con el mismo nombre, **no se borra**: se renombra como `..._anterior_FECHA`.

### Abrir en otra computadora

1. Si te pasaron un ZIP, descomprímelo.
2. En QGIS: **Proyecto → Abrir desde → GeoPackage**, elige el `.gpkg` y luego el proyecto.
   - También puedes buscar el `.gpkg` en el panel **Navegador**, desplegarlo y hacer doble clic en el proyecto.

**Reglas importantes:**
- **No cambies el nombre del .gpkg**: el proyecto lo busca por su nombre. Sí puedes moverlo de carpeta.
- Si hay carpeta `_archivos`, mantenla junto al `.gpkg`.
- **Fuentes tipográficas**: el registro lista las que usa el proyecto, y deben estar instaladas en la otra PC. En QGIS 3.28 o superior puedes activar *Configuración → Opciones → Fuentes → descargar automáticamente las fuentes libres que falten*.
- **Servicios en línea** (mapas base de ArcGIS, OSM, WMS, XYZ): se quedan como están y necesitan internet.

## Qué hace, paso a paso

1. Lee una copia del proyecto guardado. Nunca escribe en tu proyecto ni en tus datos.
2. Copia cada capa vectorial al GeoPackage: shapefiles, GeoPackage, CSV, GeoJSON, KML, capas temporales, capas virtuales, PostGIS…
   - Las uniones (joins) y los campos virtuales se mantienen como uniones y expresiones, no se duplican.
   - Si una capa tiene filtro, solo se copian las entidades filtradas.
   - Si un campo `fid` choca con el identificador del GeoPackage, se conserva como campo normal.
3. Copia los rásters como GeoTIFF comprimido. A los grandes les crea pirámides.
4. Redirige cada capa a su copia. Se conservan estilo, etiquetas, orden, grupos, temas de mapa y layouts.
5. Guarda el estilo de cada capa en la tabla `layer_styles` del GeoPackage. Así, si alguien arrastra la tabla a otro proyecto, también trae su estilo.
6. Incrusta las imágenes externas: imágenes y logos de los layouts, símbolos SVG propios, rellenos con imagen y fondos SVG de etiquetas, también dentro de los estilos guardados de cada capa y de los mapas con «Bloquear estilos de capas». Las imágenes que vienen con QGIS no hace falta incrustarlas.
7. **Imágenes calculadas por expresión** (por ejemplo, el logo de cada página de un atlas tomado de un campo): evalúa la expresión en todas las páginas, copia esas imágenes a `Nombre_archivos/imagenes/` y ajusta la expresión para que las busque junto al GeoPackage. La verificación revisa página por página que cada logo se encuentre.
8. Guarda el proyecto dentro del GeoPackage con rutas relativas.
9. **Verifica**: abre una copia del paquete en otra carpeta y comprueba tres cosas:
   - que todas las capas carguen desde el paquete, sin ninguna ruta hacia tus carpetas originales;
   - que el número de entidades sea el mismo;
   - que las imágenes del layout se encuentren.

   Si algo falla, no entrega nada y explica el motivo.

## Avisos que puedes ver

- **Capa temporal**: sus datos solo existen mientras QGIS está abierto. Ejecuta la herramienta con el proyecto abierto para que se incluyan.
- **Capa que no carga**: hay que repararla o quitarla del proyecto antes de empaquetar.
- **Capa incrustada desde otro proyecto**: quita la incrustación primero.
- **Imagen calculada por expresión que no existe ni en esta PC**: la ruta ya estaba rota en el proyecto original (p. ej. apunta a otra computadora); seguirá faltando.
- **El proyecto menciona un archivo externo**: por ejemplo, un formulario `.ui` o una acción que apunta a un archivo. Se avisa para que decidas.

## Cómo hacerlo a mano (sin complemento)

1. **Empaquetar capas** (Caja de herramientas → Base de datos), con *Guardar estilos de capa* activado.
2. En cada capa: clic derecho → **Cambiar fuente de datos…** → elige su tabla en el GeoPackage nuevo.
3. En los layouts: en cada imagen, menú ▼ junto a la ruta → **Incrustar archivo**.
4. Proyecto → Propiedades → General → **Guardar rutas: Relativas**.
5. **Proyecto → Guardar en → GeoPackage**, y elige el mismo GeoPackage.
6. Prueba copiando el `.gpkg` a otra carpeta y abriéndolo desde ahí.

## Versiones

- **1.2.2**: el recorte pasa a *Parámetros avanzados*, para que lo normal sea llevarse el proyecto completo tal cual; al final del registro se listan las capas que quedaron recortadas (cuántas entidades conservaron de cuántas).
- **1.2.1**: los logos del atlas armados con `@project_folder` también se encuentran en el paquete; se incrustan las imágenes de los mapas con «Bloquear estilos de capas» y de los estilos guardados de cada capa.
- **1.2.0**: atlas: la capa de cobertura ya no se recorta, el área automática cubre todas las páginas y los logos calculados por expresión viajan en el paquete (se verifica página por página).
- **1.1.0**: interfaz en inglés (se elige sola según el idioma de QGIS); si el área de recorte o la capa no tienen un sistema de coordenadas válido, ya no recorta «a ciegas»: copia la capa completa y avisa; probado en QGIS 3.44 LTR y 4.2.1; primera versión pública. En QGIS en inglés la carpeta de rásters se llama `Nombre_files/`.
- **1.0.1**: corrige el error *«Point outside of projection domain»* al recortar en proyectos con un mapa de ubicación en proyección ortográfica (globo) o en otro sistema de coordenadas con dominio limitado. El área automática ya no cuenta los mapas de ubicación.
- **1.0.0**: primera versión.
