# Referencia de modding de Dark Crusade para Dawn Tool

Recopilación de lo que documenta la comunidad sobre los formatos, los logs y la estructura de los mods de Dawn of War: Dark Crusade. Sirve para que el código funcione con **cualquier** mod y cualquier instalación, no solo con el mod de ejemplo.

Cada dato tiene una marca de confianza:
- **[confirmado]**: aparece en documentación o en varias fuentes.
- **[verificar]**: aparece en una sola fuente, viene de otro juego de Relic con el mismo motor, o es una deducción. Hay que comprobarlo con archivos reales antes de depender de él.

Fecha de la investigación: 2026-11-28.

---

## 1. Principios contra el sobreajuste

1. **No asumir una sola instalación.** Hay al menos tres variantes (ver sección 2). Hay que detectar cuál es y, si no se puede, preguntarle al usuario la ruta.
2. **No hardcodear razas, unidades ni rutas de unidades.** La lista de razas, unidades y armas sale siempre de los datos del juego y del mod.
3. **Todo lo desconocido se conserva.** Un hash de RGD sin nombre, una línea de log que no se entiende o una clave del `.module` desconocida no se descartan. Se muestran como "desconocido" y se reescriben intactos.
4. **Probar la ida y vuelta.** Leer un RGD, un SGA, un `.ucs` o un chunky y volver a escribirlo sin cambios tiene que dar un archivo idéntico byte por byte. Es la prueba principal de cada formato.
5. **Rutas sin distinguir mayúsculas.** Windows y el motor no distinguen mayúsculas y minúsculas. Las referencias dentro del attrib usan barras normales y un prefijo como `Data:` (por ejemplo `Data:Art/Events/...`). Hay que normalizar antes de comparar. **[confirmado]**
6. **Mods empaquetados y sueltos.** Un mod puede tener sus archivos en carpetas sueltas, dentro de un `.sga` o en ambos. El indexador tiene que manejar los dos casos.
7. **Juego para pruebas, mínimo:** Dark Crusade sin mod, el mod de ejemplo y datos sintéticos generados por los tests (archivos corruptos, hashes desconocidos, rutas que faltan, mayúsculas cambiadas).

---

## 2. Variantes de instalación

| Variante | Detalles | Confianza |
|---|---|---|
| Steam, edición clásica | Carpeta `steamapps\common\Dawn of War Dark Crusade`, ejecutable `DarkCrusade.exe`. Los mods se instalan dentro de la carpeta del juego, junto al ejecutable | [confirmado] |
| CD/DVD de THQ | Normalmente `C:\Program Files\THQ\Dawn of War - Dark Crusade`. Ahí también se instalaban los ModTools (`ModTools\DataGeneric`, `ModTools\DataSrc`) | [confirmado] |
| Definitive Edition (2025) | Juego nuevo que puede leer mods de las instalaciones antiguas. Busca sus mods en `%APPDATA%\Relic Entertainment\Dawn of War\mods`, cada uno en su propia subcarpeta. Su jerarquía es DE → Soulstorm → Dark Crusade → Winter Assault → Dawn of War | [confirmado] |

Nombres internos de cada juego, que aparecen en `RequiredMod` y en el log: `W40k` (Dawn of War), `WXP` (Winter Assault), `DXP2` (Dark Crusade) y `DXP3` (Soulstorm). Para abrir Dark Crusade sin mod se usa `-modname Dxp2`. **[confirmado]**

**Implicación:** los mods de Soulstorm (`DXP3`) se parecen mucho, pero no son iguales. Dawn Tool está pensado para Dark Crusade. Si detecta `DXP3` en `RequiredMod`, debe avisar en vez de fallar en silencio.

---

## 3. El archivo `.module`

- Es un INI con una sección `[global]`. **[confirmado]**
- Claves documentadas (en la versión DE): `UIName`, `Description`, `DllName`, `Playable`, `ModFolder`, `ModVersion`, `TextureFE`, `TextureIcon`, `RuntimeMode`, y listas numeradas `DataFolder.N`, `ArchiveFile.N` y `RequiredMod.N`. **[confirmado para DE]**
- En Dark Crusade clásico los valores de `DllName` y `RuntimeMode` son distintos de los de DE. **No exigir valores fijos.** Leer lo que haya y conservar las claves desconocidas. **[verificar]**
- `RequiredMod.N` define de qué mods hereda recursos. Un mod de Dark Crusade típico requiere `DXP2`, y a través de él `WXP` y `W40k`. **[confirmado]**
- **El orden de prioridad entre `DataFolder`, `ArchiveFile` y `RequiredMod` no está documentado.** Hay que deducirlo con pruebas: poner el mismo archivo con contenido distinto en dos lugares y ver cuál usa el juego. Hasta tener esa prueba, el indexador debe mostrar todas las versiones de un archivo y no solo "la ganadora". **[verificar]**
- Opciones de línea de comandos que aparecen en guías de la comunidad: `-modname <nombre>`, `-nomovies`, `-dev`, `-forcehighpoly`. **[confirmado]**

---

## 4. Logs

### Ubicación y nombre
- Clásico: `warnings.log` en la carpeta del juego. Algunos usuarios lo reportan como `warnings.txt`. Buscar ambos. **[confirmado]**
- Definitive Edition: guarda los warnings en `%APPDATA%\Relic Entertainment\...`. **[verificar la ruta exacta]**
- Puede haber un log aparte solo para errores de SCAR. Un mod de Soulstorm muestra uno que empieza con un encabezado "Log file for all error messages related to the Scar". **[verificar nombre y ubicación en Dark Crusade]**

### Formato de línea
Cada línea empieza con una hora `HH:MM:SS.cc`. Luego suele venir una categoría y `--`. **[confirmado]**

Encabezado típico al iniciar:
```
HH:MM:SS.cc <JUEGO> started at AAAA-MM-DD HH:MM
HH:MM:SS.cc OS NT x.y, NNNNMB Physical Memory
HH:MM:SS.cc RUN-OPTIONS -nomovies ...
HH:MM:SS.cc WORKING-DIR C:\...\Dawn of War Dark Crusade
HH:MM:SS.cc USER <usuario>
```

Líneas observadas en logs reales del Dawn of War original y sus expansiones:

| Patrón | Significado probable | Acción sugerida | Confianza |
|---|---|---|---|
| `MOD -- Initializing Mod <nombre>, <versión>` | Qué mod cargó el juego | Comparar con el mod esperado. Si es `dxp2`, se abrió el juego sin el mod | [confirmado] |
| `MOD -- Warning: Failed to load archive '<ruta>'` | Un `ArchiveFile` del `.module` no existe o no se pudo abrir | Revisar la ruta en el `.module` y que el `.sga` exista | [confirmado] |
| `GAME -- Failed to load '<archivo>'` | Falta un archivo que el juego necesita | Buscar el archivo en el mod y en los mods requeridos; sugerir nombres parecidos | [confirmado] |
| `DivXMovie -- ERROR 1005 ...` / `Could not decode frame ...` | Fallo de los videos de introducción. Suele ser ruido | Recomendar `-nomovies`; no contarlo como error del mod | [confirmado] |
| `SCAR ERROR Callstack:` seguido de líneas `Lua <archivo> Ln <n> (<función>)` | Error de script con pila de llamadas | Mostrar archivo y línea de cada nivel; abrir el archivo en esa línea | [confirmado en Soulstorm] |
| `Could not execute rule: <regla>` | Una regla de SCAR falló al ejecutarse | Relacionarla con la pila anterior | [confirmado en Soulstorm] |
| `FATAL Scar Error while running rules - Execution has been paused.` | El juego pausa la simulación por un error de script | Es la consecuencia; la causa está en las líneas anteriores | [confirmado en Soulstorm] |
| `GameObj::OnFatalScarError: [...]:<línea>: attempt to call global '<x>' (a nil value)` | Llamada a una función que no existe (nombre mal escrito o falta un import) | Buscar el nombre en los scripts; sugerir nombres parecidos | [verificar: visto en Company of Heroes, mismo motor] |
| `Error loading script file (...). Check script syntax!` | Error de sintaxis en un `.scar` | Revisar sintaxis de Lua del archivo indicado | [verificar: visto en Company of Heroes] |

Causas de fallo que **no** aparecen bien explicadas en el log y que el intérprete debería conocer:
- Falta la carpeta `Engine\Data` en la instalación y el juego no arranca o no encuentra datos. **[confirmado]**
- Mensaje de que no encuentra los datos necesarios al abrir las opciones gráficas, que se resuelve creando una carpeta `Data` que falta. **[confirmado]**
- Accesos directos sin carpeta de inicio correcta: el juego no encuentra el módulo. **[confirmado]**
- Falta de memoria en mods grandes (más común en Soulstorm; la comunidad usa un parche de 4 GB). **[verificar en Dark Crusade]**

### Diseño del intérprete
- La causa de un cierre inesperado suele estar en **las últimas líneas** del log. La comunidad pide siempre las últimas 10 líneas. Leer el log de atrás hacia adelante y agrupar por bloques. **[confirmado]**
- Clasificar por categoría (`MOD`, `GAME`, `SCAR`, `DivXMovie`, otras) y tratar las categorías desconocidas como "sin regla", no como error.
- Muchas advertencias son normales incluso en el juego sin mods. Para separar lo nuevo de lo de siempre, guardar un log de referencia del juego sin mod y compararlo.
- Las reglas tienen que apoyarse en el estado real del mod (si el archivo existe, si hay uno parecido, quién lo referencia), no solo en el texto del log.

---

## 5. Formatos

### SGA (archivos empaquetados)
- Dawn of War usa la **versión 2**. Company of Heroes usa la 4 y Dawn of War II la 5. **[confirmado]**
- Impossible Creatures también marca sus SGA como versión 2, pero los dos formatos **no son compatibles**. Validar con archivos reales de Dark Crusade. **[confirmado]**
- Estructura general: encabezado, tabla de contenidos (unidades virtuales, carpetas, archivos) y bloque de datos. Los archivos pueden ir comprimidos. **[confirmado]**
- Documentación: proyecto open-compote, documento de esquema `SGA-V2.md`.

### Relic Chunky
- Contenedor común de muchos formatos: RGD, WHM, RSH, RTX, WTP y mapas. **[confirmado]**
- Hay varias versiones del formato chunky. Un chunk de datos puede llevar campos extra según la versión. **Leer el número de versión y no asumir uno.** **[confirmado]**
- Al escribir, recalcular tamaños y checksums de cada chunk.

### RGD (attrib compilado)
- Es un chunky con uno o más chunks `DATAAEGD`. Cada chunk trae un descriptor de texto, un CRC32 de los datos, el largo de los datos y los datos. En la versión 3 de chunky hay dos campos desconocidos adicionales. **[confirmado]**
- Tabla binaria: un `uint32` con la cantidad de claves y luego descriptores de 12 bytes (hash, tipo, offset), seguidos de la sección de datos. Las tablas anidadas tienen la misma estructura. **[confirmado]**
- Tipos: `0x00` sin dato, `0x01` booleano (1 byte), `0x02` float de 32 bits, `0x03` entero sin signo de 32 bits, `0x04` texto ASCII terminado en cero, `0x05` texto UTF-16 LE terminado en cero, `0x06` tabla, `0x65` tabla con claves numéricas. Los valores se alinean a su tamaño natural. **[confirmado]**
- **Los nombres de las claves no se guardan, solo un hash** (hash "lookup" de Bob Jenkins). La variante exacta, el valor inicial y si distingue mayúsculas hay que confirmarlos: calcular el hash de nombres conocidos (`GameData`, `combat_ext`, `max_damage`) y compararlo con hashes reales. **[verificar detalles]**
- Diccionario de nombres (formato `RGD_DIC`): primera línea `#RGD_DIC`, entradas `0xHEX=nombre`, `#` para comentarios. Es la forma estándar en la comunidad. Los hashes sin nombre se muestran como `0xHHHHHHHH`. **[confirmado]**
- Herencia: los RGD guardan una referencia al archivo padre, que en el Lua equivalente se ve como `GameData = Inherit("...")`. Las extensiones se declaran con `Reference("...")`. **[confirmado]**
- Documentación: `docs/rgd-game-data-format.md`, `docs/relic-chunky-format.md` y `docs/hash-algorithms.md` en el repositorio `jbelford/CorsixsModStudio` en GitHub. Leer la documentación, no copiar el código fuente.

### Texturas
- **RSH:** textura con datos de shader (chunk `SHDR`). La imagen va adentro, en formatos como DXT1, DXT3 o DXT5. **[confirmado]**
- **RTX:** variante usada en las campañas de Winter Assault y Dark Crusade. **[confirmado]**
- **WTP:** textura con color de equipo, incluidas zonas para insignias y estandartes. **[confirmado]**
- También se usan archivos `.dds` sueltos, por ejemplo en la interfaz. **[confirmado]**
- Las unidades de la campaña de Dark Crusade usan texturas RTX en `texture_share`, excepto la Guardia Imperial, que usa RSH. **No asumir un único tipo de textura por unidad.** **[confirmado]**
- Herramienta de referencia: Dawn of War Texture Tool (IBBoard), con documentación detallada de RSH.

### WHM (modelos)
- Chunky con mallas, texturas, huesos, marcadores y animaciones. Para el visor estático basta con mallas, UV y referencias a texturas. **[confirmado]**
- Ubicación típica: `Data/art/ebps/races/<raza>/troops`. **[confirmado]**
- Referencias: Santos Tools (3ds Max), Relic-Game-Tool, Mudflaps WHM Model Converter y el addon `blender_dow` (importa y exporta WHM y RSH).

### UCS (textos)
- UTF-16 LE, una entrada por línea: ID y texto. **[confirmado]**
- Los mods de razas suelen traer varios `.ucs` con cientos de entradas, y es común que varios mods usen los mismos IDs. El gestor de `.ucs` debe detectar choques contra el juego base, los mods requeridos y otros mods instalados. **[confirmado]**
- Que haya varios `.ucs` en la carpeta de idioma puede causar textos incorrectos. **[verificar: visto en Dawn of War II]**

---

## 6. Estructura del attrib

- `attrib/ebps`: plano de cada entidad (soldado, vehículo, edificio). Declara modelo, hardpoints y extensiones. **[confirmado]**
- `attrib/sbps`: plano de cada squad (escuadrón), con extensiones como el refuerzo. **[confirmado]**
- `attrib/weapon`: armas, referenciadas por nombre desde los hardpoints. **[confirmado]**
- `attrib/ebpextensions` y `attrib/sbpextensions`: definen qué campos acepta cada extensión. Sirven como fuente de nombres para el diccionario de hashes. **[confirmado]**
- `combat_ext`: hasta **4 hardpoints**, cada uno con un `weapon_table` de hasta **5 armas**. La primera es el arma por defecto y las demás son mejoras. **[confirmado]**
- Daño: la cadena va por `area_effect` → `weapon_damage` → efectos por tipo de armadura. **[confirmado]**. Los nombres exactos de los campos de daño mínimo, máximo y perforación hay que confirmarlos con los archivos reales. **[verificar]**
- La campaña de Dark Crusade tiene versiones propias de algunas unidades (por ejemplo, comandantes con sufijo `_advance_sp`), separadas de las de escaramuza. El editor de daño y el asistente de clonado deben mostrar ambas versiones o dejar elegir. **[confirmado]**

**Implicaciones:**
- El editor de daño tiene que recorrer **todos** los hardpoints y **todas** las armas de cada `weapon_table`, incluidas las de mejora, no solo la primera.
- Hay que distinguir unidades de escaramuza y de campaña.
- Un arma puede estar referenciada por muchas unidades. Antes de cambiarla, mostrar quién más la usa.

---

## 7. Licencias de las fuentes

| Fuente | Licencia | Uso permitido en Dawn Tool |
|---|---|---|
| MAK-Relic-Tool (Python: SGA v2, chunky, UCS) | GPL-3.0 | Leer documentación y usar como referencia para comparar resultados en pruebas locales. No copiar código |
| `blender_dow` (WHM, RSH) | GPL-3.0 | Igual que arriba |
| Corsix's Mod Studio | La documentación se publica bajo GPL; la licencia del programa no queda clara en su sitio | Leer la documentación. No copiar código |
| `jbelford/CorsixsModStudio` (docs de formatos) | No indicada en las páginas consultadas | Leer la documentación. Revisar la licencia antes de usar cualquier otra cosa |
| open-compote (`SGA-V2.md`) | No revisada | Leer la documentación |

**Decisión pendiente para el usuario:** si Dawn Tool dependiera de una biblioteca GPL-3.0 (por ejemplo, `relic-tool-sga-v2`), el programa distribuido también tendría que ser GPL-3.0. La regla actual es código propio, así que **no se agregan como dependencias**. Sí se pueden instalar en la PC de desarrollo para comparar resultados en pruebas, sin incluirlas en el repositorio ni en el ejecutable.

---

## 8. Fuentes

- Relic: guía del Mod Assistant de Definitive Edition (formato `.module`, jerarquía, ubicación de mods): https://help.relic.com/hc/en-us/articles/45716637039251
- Corsix's Mod Studio: https://modstudio.corsix.org/
- Documentación de formatos (RGD, chunky, hash): https://github.com/jbelford/CorsixsModStudio/blob/master/docs/rgd-game-data-format.md
- Versiones de SGA según el juego: https://corsix.org/content/sga4to5
- open-compote (SGA): https://vojcermak.github.io/open-compote
- MAK-Relic-Tool: https://github.com/MAK-Relic-Tool
- blender_dow: https://github.com/amorgun/blender_dow
- Formato `RGD_DIC` (README de RGD Edit): https://www.gamefront.com/games/dawn-of-war/file/rgd-edit
- Wiki antigua de Relic (formatos de Dawn of War): http://dow.finaldeath.co.uk/rdnwiki/www.relic.com/rdn/wiki/DOWFileFormats.html
- Estructura de ebps, sbps y hardpoints: https://www.moddb.com/tutorials/palii-tutorials-for-everything-dow
- Unidades de campaña (`_advance_sp`): https://www.moddb.com/mods/modders-resources-and-tutorials/tutorials/ae-basics-wargear-works-with-corsix-too
- Texturas de campaña de Dark Crusade (RTX y RSH en `texture_share`): https://steamcommunity.com/app/4580/discussions/0/517142253879630762/
- Herramientas de texturas y chunky (IBBoard): https://skins.hiveworldterra.co.uk/Downloads/detail_IChunkyViewer.html
- Logs reales: hilos de Steam de Dark Crusade (https://steamcommunity.com/app/4580/discussions/0/611701360819487409), Winter Assault (https://steamcommunity.com/app/9310/discussions/0/1471969431604115217) y Ultimate Apocalypse en ModDB (https://www.moddb.com/mods/ultimate-apocalypse-mod/forum/thread/fatal-scar-error-on-1025-maps)
- Errores de SCAR en Company of Heroes (mismo motor): https://coh2.org/topic/90598/title/post/746206
