# Plan de Dawn Tool

## Cimientos

Se construyen una vez y los usan todas las herramientas.

| Pieza | Para qué sirve | Complejidad |
|---|---|---|
| Lector y escritor de `.ucs` | Textos del juego (UTF-16 LE, `ID<tab>texto`) | Baja |
| Lector y escritor de SGA | Abrir los archivos del juego base y empaquetar el mod | Media |
| Lector de Relic Chunky | Modelos `.whm`, texturas `.rsh` y color de equipo `.wtp` | Media |
| Lector y escritor de RGD + diccionario de nombres | Attrib completo (daño, vida, costos, herencia). Los RGD guardan un hash de cada nombre de campo, así que hace falta un diccionario de hashes a nombres | Media-alta |
| Indexador del mod | Combina el mod, los mods requeridos y el juego base según el `.module`, y resuelve qué archivo gana en cada ruta | Media, y es la pieza clave |

## Herramientas

| # | Herramienta | Complejidad | Notas |
|---|---|---|---|
| 1 | Editor de daño | Media | Elegir la unidad, seguir la cadena unidad → squad → armas, subir o bajar el daño en %, ver antes y después. Avisar si un arma es compartida y ofrecer duplicarla |
| 2a | Revisor de rutas de texturas | Baja-media | Qué texturas pide cada modelo y si existen. Se puede pasar por todo el mod de una vez |
| 2b | Visor 3D estático | Media-alta | Malla y UV del `.whm` con la textura del `.rsh` y color de equipo opcional. Rotar y hacer zoom. Pieza sin textura con patrón de cuadros. Vista 2D de la textura con las líneas UV encima. **Sin animaciones** |
| 3 | Intérprete de errores | Media | Lee `warnings.log` y da causa + acción recomendada, revisando el mod (archivo que no existe, archivo parecido con otra mayúscula, herencia rota, error de SCAR/Lua con su línea). Apoyo opcional de la API de Claude para errores que las reglas no cubran |
| 4 | Visor de herencia | Media | De qué nivel sale cada valor del attrib y qué archivos heredan de uno |
| 5 | Búsqueda en todo el mod | Baja-media | Responder cosas como "¿qué unidades usan esta arma?" o "¿dónde aparece este valor?", buscando también dentro de los RGD |
| 6 | Asistente de clonado | Alta | Crea una unidad nueva desde otra: ebps, sbps, armas, textos `.ucs`, iconos, menú de construcción y requisitos. Vista previa y opción de deshacer obligatorias Es el caso simple del trasplante (11): origen y destino son el mismo mod |
| 7 | Gestor de `.ucs` | Baja-media | Edición en tabla, IDs libres automáticos, duplicados, textos sin usar o que faltan |
| 8 | Empaquetador | Media | Validar el `.module`, detectar archivos sin usar y generar el `.sga` |
| 9 | Árbol tecnológico | Visor: media. Editor: alta | Diagrama de investigaciones, requisitos y desbloqueos. Detectar unidades imposibles de construir. Primero el visor, después la edición |
| 10 | Detector de conflictos | Baja-media | Archivos que se pisan entre mods (fácil) y diferencias campo por campo (media) |
| 11 | Trasplante entre mods | Alta | Copiar unidades o edificios de un mod a otro con todo su árbol. Se hace en tres fases (ver abajo). Comparte el motor con el clonado (6) |

### Trasplante entre mods (11)

Eliges una unidad (sbps o ebps) o un edificio en un mod de origen y un mod de destino.

1. **Árbol de dependencias:** a partir del sbps o ebps, seguir todas las referencias: armas, habilidades, investigaciones y addons que la desbloquean o mejoran, modificadores, tipos de armadura, modelo (`.whm`/`.whe`), texturas (externas `.rsh`/`.rtx`/`.wtp` o incrustadas en el `.whm`), `.events`, efectos, sonidos, iconos y textos `.ucs`. En un edificio se suman sus addons y lo que produce. Cada tipo de archivo necesita su extractor de referencias (textos en RGD, nombres de chunk en `.whm`, rutas en los `.lua` de eventos, etc.).
2. **Comparación con el destino**, archivo por archivo: ya existe igual (no se copia), no existe (se copia), existe distinto (conflicto) o viene del juego base (no hace falta).
3. **Conflictos:** copia renombrada con prefijo (por ejemplo, del nombre del mod de origen) y actualización de todas las referencias del árbol. Los IDs `.ucs` que choquen se renumeran a un rango libre del destino. Si un archivo hereda (`$REF`/`Inherit`) de algo que solo existe en el origen, se trae también.
4. **Integración:** agregar la unidad al edificio que la produce en el destino, igual que el clonado.
5. **Seguridad:** vista previa completa y transacción con deshacer.

Límites a avisar en el informe: los `.scar` y la IA (`.ai`) nombran unidades por texto, así que no siempre se pueden rastrear. Las mecánicas propias del mod de origen (recursos especiales, habilidades con lógica en SCAR) pueden quedar incompletas. Recordar dar crédito al autor del mod de origen.

**Fases:** (a) solo análisis: el árbol con lo que falta, lo que choca y lo que ya está (complejidad media, útil por sí solo); (b) copia con renombrado y renumeración; (c) integración al menú de construcción.

Lo más riesgoso: el diccionario de RGD, el asistente de clonado y el editor del árbol tecnológico.
Lo que más rinde por esfuerzo: la búsqueda, el gestor de `.ucs`, el revisor de rutas y el detector de conflictos.

## Mejoras aprobadas (2026-11-30)

### Cambios de base (afectan a todo lo que viene)

| # | Mejora | Complejidad | Qué es |
|---|---|---|---|
| B1 | Mod de parches | Media | Dawn Tool no escribe en el mod original. Crea un mod propio y pequeño (por ejemplo `DawnTool_<mod>`) con su `.module`, que requiere al mod original (`RequiredMod.1 = <mod>`) y guarda solo los archivos cambiados. Por el orden de prioridad confirmado, el juego usa la versión del parche. Deshacer es borrar el archivo del parche; el original nunca se toca y los cambios sobreviven a una actualización del mod. El lanzador abre el mod de parches |
| B2 | Recetas de cambios | Media | Cada cambio se guarda también como operación declarativa (archivo, campo, operación, valor; por ejemplo "arma X, `max_damage` ×1,2") en un archivo de recetas del mod de parches. Permite volver a aplicar todo sobre una versión nueva del mod, ver una lista legible de cambios y generar un registro de cambios para publicar. Si al reaplicar un campo cambió en el original, se avisa en vez de pisarlo |
| B3 | Modelo de unidad compartido | Media-alta | Una pieza común "Unidad" (squad → miembros → entidades → hardpoints → armas, más costo, vida, moral, habilidades, requisitos, textos y modelo) que usan el editor de daño, la edición masiva, el árbol tecnológico, el clonado y el trasplante. Sale de lo que ya hace el editor de daño |
| B4 | Caché del índice | Media | Guardar el índice en disco y actualizarlo por fecha de modificación y tamaño, para abrir al instante y releer solo lo cambiado. Vigilar las carpetas (`QFileSystemWatcher`) para que la interfaz se actualice si se edita algo por fuera |

Decisiones a tomar al implementar B1 y B2 **[decidir]**: nombre y ubicación del mod de parches, formato del archivo de recetas (JSON legible), qué pasa con los cambios que ya se hicieron directo en el mod con el editor de daño (ofrecer moverlos al parche) y cómo se manejan los textos `.ucs` en el parche (carpeta `Locale` propia).

### Mejoras a herramientas existentes

| # | Mejora | Complejidad | Qué es |
|---|---|---|---|
| M1 | Edición masiva | Media | En el editor de daño (y después en otras estadísticas): filtros por raza, tipo de unidad, nombre o valor, por ejemplo "todas las armas pesadas de los Tiránidos" o "todo lo que tenga *bolter* en el nombre", con un solo cambio y vista previa conjunta. Usa B3 y se guarda como receta (B2) |
| M2 | Diccionario de RGD que aprende | Baja-media | Sacar nombres de campos de los `.lua`, de `ebpextensions`/`sbpextensions` y de otros mods instalados, y mostrar cuántos hashes siguen sin nombre |
| M3 | Visor 3D completo | Media | Color de equipo (`.wtp`), texturas `.rtx` y miniaturas de los modelos en el explorador de archivos |

### Herramientas nuevas

| # | Herramienta | Complejidad | Qué es |
|---|---|---|---|
| 12 | Asistente de traducción | Media | Crear la carpeta del idioma activo cuando el mod no la trae (el caso de 3rd Generation en español), marcar qué textos faltan traducir y conservar las traducciones cuando el mod se actualiza, emparejando por ID y por el texto original. Las traducciones van en el mod de parches (B1). Se apoya en el gestor de `.ucs` (7) |
| 13 | Comparar versiones de un mod | Media | Dos versiones del mismo mod (por ejemplo 3rd Generation 3.2.4 y 3.2.5): qué unidades, armas, valores y textos cambiaron. Sirve para actualizar traducciones y recetas, y para saber qué rompió una actualización. Usa B3 para mostrar diferencias por unidad y no solo por archivo |
| 14 | Historial de errores ligado a cambios | Baja-media | Como los logs se guardan con fecha (intérprete, herramienta 3) y las transacciones y recetas también, avisar cosas como "este error apareció después de que cambiaste el arma X", con enlace para deshacer ese cambio |

## Etapas

1. **Cimientos:** `.ucs`, SGA (lectura), chunky, RGD + diccionario, indexador. Además la búsqueda (5), que casi sale gratis con el indexador.
2. **Balance:** editor de daño (1) y visor de herencia (4).
3. **Texturas:** revisor de rutas (2a) y visor 3D (2b).
4. **Base nueva:** modelo de unidad (B3), mod de parches (B1), recetas (B2) y caché del índice (B4). El editor de daño se adapta a las tres primeras.
5. **Errores:** intérprete de errores (3), lanzador de pruebas (abrir Dark Crusade con el mod de parches en modo `-dev`, sin videos, y pasar el log al intérprete al cerrar el juego) e historial ligado a cambios (14).
6. **Mejoras de herramientas:** edición masiva (M1), diccionario que aprende (M2) y visor 3D completo (M3).
7. **Textos y versiones:** gestor de `.ucs` (7), asistente de traducción (12) y comparación de versiones (13).
8. **Estructura y publicación:** detector de conflictos (10), empaquetador (8) con escritura de SGA y árbol tecnológico (9).
9. **Clonado y trasplante:** motor común del clonado (6) y del trasplante entre mods (11), en el orden de fases (a), (b) y (c). Depende del gestor de `.ucs`, del árbol tecnológico y del modelo de unidad.
10. **Interfaz:** ordenar la interfaz y hacerla más clara y amable, sin funciones nuevas. Ver «Próxima sesión: etapa 10».

Cada etapa debe dejar algo usable desde la interfaz, no solo código interno.

### Estado (2026-11-29)

**Etapa 1 terminada.** Probada con 3rd Generation (92.804 rutas): `.ucs`, SGA (lectura perezosa), chunky, RGD con hash y diccionario, `.module`, resolver, indexador, transacciones con deshacer y búsqueda (5). Interfaz con tres pestañas: Resumen (cadena de módulos, orígenes y problemas), Archivos (versiones de cada archivo y árbol de campos de los RGD) y Buscar. Comandos de consola `config`, `indexar`, `buscar` y `versiones`. Hay 209 tests; los marcados `real` usan la instalación local.

**Etapa 2 (2026-11-29), parte principal hecha:**
- Editor de daño (1), en la pestaña «Daño»: elegir la unidad (ebps), ver todas sus armas (todos los hardpoints y las ranuras de mejora) con su daño mínimo, máximo y de moral, y cuántas unidades comparten cada una. El cambio en % tiene vista previa de antes y después, aviso si el arma es compartida y la opción de duplicarla para cambiar solo esa unidad. Se aplica con respaldo y se puede deshacer. Todo se escribe en la primera carpeta de datos del mod elegido; el juego base y los mods requeridos no se tocan.
- Visor de herencia (4), con el botón «De dónde sale cada valor» de «Archivos»: compara campo por campo todas las versiones de un RGD y dice qué módulo define el valor que usa el juego. Los RGD de Dark Crusade guardan los valores ya resueltos: la cadena `Inherit(...)` solo se ve en los `.lua`, que casi ningún mod trae.
- Selección por squad: la pestaña «Daño» lista los sbps con su nombre del `.ucs` (600 de 607 en 3rd Generation; si el mod no trae el idioma activo, usa su `Locale\English`) y deja elegir el miembro: tropa (`squad_loadout_ext/trooper_base/type`) o líderes (`squad_leader_ext/leader_N/leader/type`). Los edificios de `squad_requirement_ext` no cuentan como miembros.
- `$REF`: el árbol de «Archivos» muestra la plantilla de cada tabla, y «De dónde sale cada valor» agrega la columna «Plantilla ($REF)».
- Herencia Lua **hecha (2026-12-01)**, `attrib/lua_inherit.py`: «De dónde sale cada valor» en un `.lua` del attrib sigue los `Inherit(...)`, dice de qué nivel sale cada campo y, si está el RGD compilado, marca los valores que no coinciden. En lo instalado solo hay un `.lua` del attrib (3rd Generation), cuyo padre `projectiles.nil` no está.

**Etapa 3 (2026-11-29), revisor de texturas (2a) hecho:** la pestaña «Texturas» revisa todos los modelos `.whm` (las texturas externas de `RSGM/SSHR` y las incrustadas de `RSGM/TXTR`). Dice qué falta, si existe con otra extensión y qué archivos parecidos hay, con su causa y qué hacer. En «Archivos», al elegir un `.whm` se ven sus texturas.

**Visor 3D (2b) hecho (2026-11-29):** el botón «Ver en 3D» de «Archivos» abre el modelo con sus texturas, en OpenGL de función fija con PyOpenGL. Se rota arrastrando y se acerca con la rueda. Cada pieza se puede ocultar, y las piezas sin textura se ven con cuadros magenta y un aviso de qué `.rsh` falta. La pestaña «UV» muestra la textura de la pieza elegida con sus triángulos encima. Lee las texturas incrustadas en el `.whm` y las `.rsh` del índice (DXT1, DXT3, DXT5 y sin comprimir). Sin animaciones. Pendiente: color de equipo (`.wtp`) y texturas `.rtx`.

**Etapa 5 (errores), adelantada el 2026-11-30:** el intérprete y el lanzador se hicieron antes de que se reordenaran las etapas.
- `dawn_tool/logs/`: `parser` (líneas, categorías, continuaciones sin hora, bloques por mod, cierre normal), `store` (copia con fecha en `%LOCALAPPDATA%\DawnTool\logs`, sin duplicar), `refs` (quién usa cada `$ID` en una sola pasada: 2 s para los 6623 RGD de 3rd Generation), `rules` (las reglas) y `launcher`.
- Reglas, cada una con causa y acción, cruzando el log con el índice y con los `.ucs` de todos los idiomas: cierre normal o no (con las últimas 10 líneas y la fase en que se cortó), mod cargado, carpetas y `.sga` que faltan (separa el ruido normal), `ArchiveFile` vacíos, `.ucs` con rangos que se cruzan (dice si se pierden textos), textos que faltan en la traducción, que ningún `.ucs` define (con el archivo que los usa y en qué `.ucs` agregarlos) o que caen en el rango de un `.ucs` del juego, blueprints y archivos que faltan (con nombres parecidos y el mapa que los pidió), errores de Direct3D, errores de SCAR con su pila, `bad ability name` de la IA, fases de carga lentas y "sin regla" para lo que parece un error y no se reconoce.
- Pestaña «Errores» (funciona aun sin abrir el mod): elegir un log guardado, traer el último del juego o abrir otro; árbol por problema con su detalle; doble clic en una fila azul abre el archivo en «Archivos». Botón «Lanzar Dark Crusade con el mod» (`-modname <mod> -dev -nomovies`): guarda antes el log anterior, espera a que se cierre el juego (también si Steam lo relanza en otro proceso) y analiza el log nuevo.
- Consola: `dawn-tool errores [LOG] [--ruido] [--sin-mod]` y `dawn-tool lanzar`.
- Probado con el `warnings.log` real del 2026-11-30 (736 líneas): 2,4 s con el índice.
- **Sin comprobar:** la regla de `bad ability name` (el error no salió en el log nuevo; la causa que da, que ninguna unidad tiene la habilidad, es una hipótesis) y la de SCAR (formato tomado de Soulstorm y Company of Heroes). Tampoco se probó el lanzador abriendo el juego de verdad.

**Etapa 4 (base nueva) hecha (2026-11-30):**
- **Modelo de unidad (B3), `attrib/unit.py`:** `UnitModel` da squads (`Unit`) con sus miembros (tropa y líderes, con el costo de cada líder) y entidades (`Entity`) con vida, moral al morir, tipo de armadura, velocidad, visión, costo y tiempo, habilidades, modelo (`.whm` desde `entity_blueprint_ext/animator`), armas y requisitos (separa los de construcción, `squad_requirement_ext`, de los de habilidades). La raza sale de la ruta. Rutas de campo comprobadas con 3rd Generation: los 607 sbps cargan sin errores. El editor de daño lo usa (resumen del squad, y `weapon_users`); `attrib/squads.py` quedó como capa de compatibilidad.
- **Mod de parches (B1), `patch/patchmod.py`:** `DawnTool_<mod>.module` en la carpeta del juego, con `DawnTool_<mod>\Data`, que requiere al mod y a sus mismos requeridos. Se crea con vista previa y deshacer. La interfaz lo esconde de la lista y, si existe, abre el mod a través de él. Todo lo que escribe el editor de daño va al parche (`target_folder` ya no apunta al mod original; sin parche da `PatchMissing` y la interfaz ofrece crearlo). El lanzador abre lo que esté abierto, o sea, el parche.
- **Recetas (B2), `patch/recipes.py`:** `DawnTool_<mod>\recetas.json` (JSON legible) con operaciones `multiplicar`, `fijar` y `copiar`. Se escriben en la misma transacción que los archivos, así que deshacer también quita la receta. «Volver a aplicar las recetas» rehace los archivos del parche desde el original y, si un valor original cambió, no lo pisa y lo avisa; si un archivo del parche queda igual al original, lo borra para que se vea el original.
- **Traer cambios anteriores (`patch/migrate.py`):** encuentra las transacciones aplicadas directo en el mod (la del +10 % a las armas de los Caballeros Grises del 29-11), copia esos archivos al parche, guarda la diferencia como receta (`fijar` por campo) y deshace el cambio en el mod. Probado en seco con la instalación real: 12 operaciones.
- **Caché (B4), `index/cache.py`:** guarda lo que se extrae de cada RGD (unidades, entidades, armas que usan), con clave de origen, ruta, tamaño y fecha. Abrir el mod la segunda vez: 0,14 s en vez de unos 20 s para squads y armas. No se guarda la lista de archivos (ver Decisiones). `gui/watcher.py` vigila `attrib` y `Locale` de los mods que no son del juego y los `.module`, y recarga si algo cambia por fuera.
- Pestaña «Parche»: estado, crear, lista de recetas con su detalle, volver a aplicar y traer cambios.
- **Comprobado en el juego (2026-12-01):** el parche carga y sus cambios de daño y de texto se ven (tras recortar el `UIName`; ver REFERENCIA). **Editor de daño, modo «respecto al original» (por defecto):** el porcentaje se calcula sobre el valor del mod original y reemplaza las recetas anteriores de ese campo, así que se puede subir o bajar sin deshacer; 0 % devuelve el arma al original y la borra del parche. La tabla muestra cuánto se aleja cada arma del original.

**Etapa 6 (mejoras de herramientas) hecha (2026-12-01):**
- **Edición masiva (M1), `attrib/bulk.py` y pestaña «Edición masiva»:** armas, entidades o squads filtrados por raza (de la ruta; en armas, la de quien la usa o, si nadie la usa, el prefijo del nombre), tipo (sale de `type_armour`: infantería, infantería pesada, comandante, vehículo, monstruo, edificio), texto y rango de valor. Catálogo fijo de 17 estadísticas (daño, alcance, recarga, precisión; vida, velocidad, visión, costos y tiempo; moral, tamaño y refuerzo de squads). Cambio en % o valor fijo, vista previa conjunta, aviso si un arma la usan otras razas, y una sola receta. Con 3rd Generation: 1622 armas, 2301 entidades y 607 squads; unos 16 s la primera vez y luego desde la caché.
- **Diccionario que aprende (M2), `index/coverage.py`, botón «Diccionario de campos…» en «Resumen» y `dawn-tool diccionario`:** cobertura (campos distintos y apariciones con nombre) y nombres nuevos comprobados por hash: palabras de los valores de texto, hermanos numerados, recursos (`faith`) y combinaciones de dos palabras de los campos del mod (766 palabras, 4,5 s). Con 3rd Generation: de 123 hashes sin nombre a 80 (43 aprendidos) y de 553.000 apariciones sin nombre a unas 115.000. Se guardan en `aprendidos.rgd_dic`; el usuario puede probar un nombre a mano (`manuales.rgd_dic`). También lee los textos de los demás mods instalados.
- **Visor 3D completo (M3):** texturas `.rtx` (y `<textura>_default_0.rtx`), color de equipo con las capas `.wtp` y los esquemas `.teamcolour` (selector en el visor, con los esquemas de la raza primero) y miniaturas de `.whm`, `.rsh`, `.rtx` y `.wtp` en «Archivos» (dibujadas por software, en segundo plano). La fórmula del color es una **aproximación** (ver `art/teamcolour.py` y `docs/REFERENCIA.md`).

**Historial ligado a cambios (14) hecho (2026-12-01), `logs/history.py`:** compara el log con la copia guardada más reciente del mismo mod que empezó antes. Un hallazgo es nuevo si alguna de sus líneas trae un mensaje que no estaba en el log anterior (sin la hora y con los espacios juntados); el cierre anormal solo es nuevo si antes cerraba bien. Las transacciones aplicadas entre las dos ejecuciones, de las carpetas del mod abierto, son los cambios del intervalo; se marcan como sospechosas las que tocaron un archivo que nombra el hallazgo (de sus `files` o de las rutas en sus líneas del log) y, si ninguna lo toca, se muestran todas. También lista los mensajes de error que ya no salen. En «Errores» hay una subpestaña «Historial» con el botón «Deshacer este cambio» (deshace la transacción, y con ella su receta); `dawn-tool errores` imprime el mismo resumen. Probado con el log real del 30-11 y un log anterior armado a mano: 0,07 s, y señala el cambio del 29-11. Límite: una transacción deshecha no guarda cuándo se deshizo, así que se muestra con su estado.

**Etapa 7, gestor de `.ucs` (7) hecho (2026-12-01), `texts/catalog.py` y pestaña «Textos»:** `TextCatalog` lee los `.ucs` del idioma activo de cada módulo en orden de prioridad (más `Engine`) y simula la carga del juego: un archivo cuyo rango se cruza con uno ya cargado no se carga, y dice cuántos de sus textos no se ven. Da el texto que muestra el juego para un ID, IDs libres (huecos del rango y luego por encima, sin llegar a otro rango), si un archivo puede crecer hasta un ID sin cruzarse, IDs repetidos, textos que el mod usa (`$ID` en RGD, `.ai`, `.scar`, `.nis`, `.race`, `.teamcolour`) y nadie define (con el archivo donde agregarlos) y textos que nada nombra (solo una pista). Editar escribe en el parche `DawnTool_<mod>\Locale\<idioma>\<archivo>.ucs`, copia completa del archivo que hoy gana, con recetas `texto` (`campo` = ID); «Volver a aplicar las recetas» rehace esa copia desde el original y no pisa un texto que cambió en el original. En la pestaña: tabla editable con filtro, «Nuevo texto con un ID libre», vista previa y guardar, y la revisión (doble clic en un texto que falta abre su archivo con una fila nueva para ese ID). Con 3rd Generation: 8 archivos en 0,23 s; no se cargan `ZombieApocalypse.ucs` (choca con `DOW3G.ucs`) ni el `W40k.ucs` del juego (lo reemplaza la copia del mod), como decía el log; 7720 IDs usados (2,3 s con el disco en caché, 52 s la primera vez), 355 sin definir (13 fuera de todo rango).

**Asistente de traducción (12) hecho (2026-12-01), `texts/translate.py` y pestaña «Traducción»:** empareja cada `.ucs` del mod en un idioma de origen (por defecto inglés) con el que gana en el idioma activo (el del parche o el de la carpeta del mod) y marca cada ID como traducido, sin traducir (no existe o es igual al original; los vacíos no cuentan) o «el original cambió». Guarda en el parche `Locale/<Idioma>/<archivo>.ucs` (copia completa con los IDs del original, los no traducidos con el texto original y los que solo tenía la traducción) y `traducciones.json`, la memoria con el original de cada traducción: tras una actualización avisa qué revisar y sugiere traducciones para IDs nuevos o movidos con el mismo texto original. «Guardar todos los archivos en el parche» copia una traducción que hoy está solo en la carpeta del mod. Con 3rd Generation: 5 archivos en 0,23 s; en `DOW3G.ucs`, 3548 traducidos, 932 sin traducir y 159 con sugerencia. Las recetas `texto` del gestor y la traducción escriben el mismo archivo: si se usan los dos en un archivo sin versión en el idioma activo en el mod, «Volver a aplicar las recetas» no puede rehacer las `texto` (avisa que el mod no trae ese `.ucs`).

**Comparar versiones (13) hecho (2026-12-01), `diff/versions.py`, botón «Comparar con otra versión…» de «Resumen» y `dawn-tool comparar ANTERIOR NUEVA`:** compara dos carpetas de un mod: archivos nuevos, borrados y cambiados; en los RGD, campo por campo (con los nombres del diccionario), y en los `.ucs`, texto por texto. Los datos (`.rgd`, `.ucs`, `.lua`, `.ai`, `.scar`…) se comparan siempre por contenido; modelos, texturas y sonido, por tamaño (o por contenido con la opción lenta). Con el mod abierto dice qué unidades quedan afectadas (las que cambian y las que usan un arma cambiada) y qué recetas del parche tocan valores que cambiaron. `DOW3G_Assets` (65.000 archivos) se recorre en 8,4 s con `os.scandir` (con `os.walk` y `stat` eran 131 s).

**Etapa 7 terminada.**

**Etapa 8, detector de conflictos (10) hecho (2026-12-01), `diff/conflicts.py`, botón «Conflictos con otro mod…» de «Resumen» y `dawn-tool conflictos OTRO`:** compara los archivos propios (sin el juego base) del mod abierto y de otro instalado. Iguales no cuentan; en los RGD distintos hace una comparación a tres bandas con el ancestro común (la versión de un módulo que comparten los dos, o la del juego base): campos que cambió solo A, solo B, los dos igual, o los dos distinto (conflicto). Los demás archivos distintos se informan como «uno pisa al otro». Con el parche contra 3rd Generation: 65.454 archivos en común en 2,3 s, 8 RGD que se pueden juntar y ningún conflicto. Sin ancestro común, un campo que los dos tienen distinto cuenta como conflicto.

**Empaquetador (8) hecho (2026-12-01), `formats/sga_writer.py`, `pack/packager.py`, botón «Empaquetar para publicar…» de «Resumen» y `dawn-tool empaquetar MÓDULO SALIDA`:** el escritor de SGA v2 rehace `W40kData.sga` con el mismo índice que el del juego (MD5 de cabecera y de archivo válidas, 5526 archivos en 9 s). El empaquetador valida el `.module` (topes de los campos, nombre, requeridos, carpetas), deja fuera los archivos de desarrollo y marca los idénticos al juego base (opcional dejarlos fuera). Escribe solo en una carpeta fuera del juego: `<Mod>.module` (con `ArchiveFile.1 = <ModFolder>Data`, sin la `DataFolder` empaquetada), `<ModFolder>/<ModFolder>Data.sga` y `Locale` suelto. Las `DataFolder` con variables quedan sueltas y se avisa. `recetas.json` y `traducciones.json` del parche no van al paquete (no son del juego). **Falta comprobar en el juego que lea un SGA de Dawn Tool.**

**Prueba del paquete en el juego (2026-12-01):** botón «Probar el paquete en el juego…» del diálogo de empaquetado. Instala el paquete como un módulo aparte `DTprueba_<mod>` (con sus datos solo en el SGA y `UIName` «SGA …»), con respaldo; abre el juego con él, analiza el log y lo desinstala al cerrar. El mod y su parche no se tocan.

**Árbol tecnológico (9), visor hecho (2026-12-01), `tech/tree.py`, pestaña «Árbol» y `dawn-tool arbol [RAZA]`:** nodos de edificios, squads, investigaciones y addons, con lo que produce cada edificio, los requisitos de cada cosa (tipo, destinos, condiciones) y los miembros de cada squad. `reachable(raza)` calcula por punto fijo qué se puede conseguir en una partida (desde lo de inicio y los edificios de la carpeta de la raza) y, para lo demás, la causa: no se puede conseguir (error), lo crea una habilidad o un script, investigación o addon sin usar, o versión de campaña (por el nombre: `_sp`, `_advance_sp`, `_stronghold`…). Con 3rd Generation: 1423 nodos en 22 s; 19 avisos reales en todo el mod, entre ellos dos requisitos de otra raza (ver REFERENCIA). **Editor del árbol hecho (2026-12-01), `tech/edit.py` y botones de la pestaña «Árbol»:** una `TreeEditSession` junta cambios y los guarda en el parche como recetas `fijar` (vista previa, respaldo, deshacer y «Volver a aplicar las recetas»): agregar a un edificio un squad, investigación o addon (primera ranura vacía de su tabla, o una nueva) y quitarlo (la ranura queda en `""`); cambiar el destino de un requisito; quitar uno (su `$REF` pasa a `required_none.lua`) y agregar uno en una ranura `required_none`, con los campos del tipo y vaciando el destino de otro tipo que haya quedado en la ranura. Probado en seco con 3rd Generation: arreglar el requisito del Monolito Activo (`chaos_hq` → `monolith`) escribe solo `addon_necron_hq_3.rgd` en el parche. **Sin comprobar en el juego:** que ignore los campos que quedan en una ranura `required_none` y que acepte una ranura de producción nueva al final de la tabla.

**Etapa 8 terminada.**

**Etapa 9, fase (a) hecha (2026-12-01), `transplant/deps.py`, `transplant/analysis.py` y `dawn-tool dependencias UNIDAD [--de ORIGEN]`:** `deps.build` sigue las referencias desde un sbps o ebps (RGD, modelo y texturas, iconos, eventos, efectos, sonidos y voces, textos) y aparta los requisitos; `analysis.analyze` compara con el destino: cada archivo falta, es igual, es del juego o choca; cada texto falta, es igual o choca; y qué requisitos no existen en el destino. Formas de referencia en REFERENCIA, «Dependencias de una unidad». El juego lee los SGA de Dawn Tool (confirmado por el usuario).

**Fases (b) y (c) hechas (2026-12-01), `transplant/copier.py` y `dawn-tool trasplantar UNIDAD --de ORIGEN [--edificio X] [--textos-destino] [--aplicar]` y `dawn-tool clonar UNIDAD NUEVO [--nombre "…"] [--edificio X] [--aplicar]`:** todo va al mod de parches en un solo plan (vista previa, respaldo, deshacer) con una receta. Trasplante: lo que falta se copia; lo que choca se copia como `<prefijo>_<nombre>` si lo nombra un RGD (datos, modelos, iconos, eventos) y se reescriben las referencias; texturas, efectos y sonidos que chocan usan la versión del destino (aviso). Textos: los que faltan se agregan con su ID si el rango lo permite; los que chocan se renumeran después del rango del `.ucs` principal del destino (o, con `--textos-destino`, usan el texto del destino). Receta `traer` (al volver a aplicar, el archivo traído se deja como está). Clonado: squad y sus entidades (`<entidad>_<sufijo>`), nombre visible nuevo opcional, recetas `copiar` + `fijar` que «Volver a aplicar» rehace. Integración: agregar la unidad a un edificio con el editor del árbol, en el mismo plan. Prueba en seco con datos reales: Dreadknight de Inquisition → 3rd Generation, 98 archivos (1 renombrado: `formations/inquisition_block.rgd`) y agregado al Astra Telepathica; clonar los marines del Caos como «élite» con el templo, 6 archivos. **Sin probar en el juego.**

**Comprobado en el juego (2026-12-01):** el Venerable de Inquisition trasplantado a 3rd Generation, con requisitos quitados desde «Árbol», se produce, habla y muestra sus botones bien después de «Reparar el parche» (los `_default` de sonido y los íconos grises; ver REFERENCIA). Una escaramuza larga sin problemas. Queda uno: desde `inquisition_librarium` hace la animación pero no sale y bloquea la cola (ver REFERENCIA, «Edificio que no puede sacar la unidad»).

**Etapa 9 terminada.**

### Próxima sesión: etapa 10 (interfaz)

Ya no se agregan funciones: la etapa ordena lo que hay para que se entienda sin conocer el código. Hoy son 12 pestañas en una sola fila, más 5 herramientas sueltas en botones de «Resumen» y otros diálogos. Cada pestaña tiene sus propios botones de vista previa, aplicar y deshacer, con nombres distintos.

Propuesta (se ajusta con el usuario antes de empezar):

1. **Agrupar las herramientas por tarea.** Usar un panel lateral o pestañas en dos niveles en vez de 12 pestañas planas. Grupos posibles:
   - Explorar: Resumen, Archivos, Buscar, Texturas.
   - Balance: Daño, Edición masiva.
   - Unidades: Árbol, Clonar y trasplantar.
   - Textos: Textos, Traducción.
   - Probar: Errores, lanzar el juego.
   - Publicar: Parche, conflictos, versiones, empaquetar.

   Las herramientas que hoy son botones de «Resumen» van al grupo que les toca.
2. **Pantalla de inicio.** Sin mod abierto, mostrar los pasos: elegir el juego, elegir el mod y crear el parche si falta. Con el mod abierto, mostrar su estado: parche al día o con reparaciones pendientes, último log con errores y cambios sin guardar.
3. **Un mismo flujo para escribir.** Usar en todas las herramientas los mismos botones y nombres (vista previa, guardar en el parche, deshacer) y el mismo diálogo de vista previa. Agregar un historial de cambios y deshacer siempre a mano, no solo en «Parche».
4. **Avisos y estados.** Usar la barra de estado y una notificación cuando hay que reparar el parche, cuando quedan cambios sin guardar del árbol o cuando cambió algo por fuera. Al cerrar con cambios sin guardar, preguntar.
5. **Textos de la interfaz.** Revisar etiquetas, mensajes y explicaciones con un mismo vocabulario (squad, unidad, entidad, parche, receta), agregar ayudas emergentes en los controles que no se entienden solos y quitar términos internos.
6. **Comodidad.** Recordar el tamaño de la ventana, la pestaña y los filtros. Agregar atajos de teclado (buscar, guardar, deshacer), ordenar y filtrar en todas las tablas, y elegir tema claro u oscuro.
7. **Revisión final.** Recorrer cada herramienta con el mod de ejemplo y anotar lo que confunde. Reconstruir el ejecutable.

Regla: la lógica no cambia. Si un arreglo de la interfaz necesita algo nuevo de la lógica, se anota aquí antes.

**Hecho (2026-12-01):**
- Parte 1: panel lateral (`gui/nav.py`, `Navigator`) con grupos Mod, Explorar, Balance, Unidades, Textos, Probar y Publicar. Cada herramienta tiene título y una línea que explica para qué sirve. Las que necesitan el mod se ven en gris hasta abrirlo. Los cinco diálogos de «Resumen» son ahora páginas (`DialogPage`): se crean al mostrarlas y se rehacen solo si se abre otro mod.
- Parte 2: página «Inicio» (`gui/home_page.py`). Sin mod abierto muestra los pasos para empezar. Con el mod abierto muestra el estado del parche (o si necesita reparación), los avisos de los `.module`, los cambios del árbol sin guardar y el último log, con enlaces a la herramienta que corresponde. Además tiene seis accesos rápidos, y debajo van los detalles técnicos del antiguo «Resumen».
- Parte 3 (2026-12-04): un mismo flujo para escribir (`gui/changes.py`). Todas las herramientas que escriben usan el mismo diálogo de vista previa (`confirmar_plan`): qué archivos son nuevos, cuáles cambian y cuáles se borran, y las diferencias del archivo elegido (los binarios muestran el tamaño). El botón de aceptar dice qué se hace: «Guardar en el parche» casi siempre, y «Crear el mod de parches», «Eliminar» o «Instalar y abrir el juego» en los otros casos. Los botones quedan con los mismos nombres: «Vista previa» (solo en Daño y Edición masiva, que muestran los valores en la página), «Guardar en el parche…», «Vista previa y guardar en el parche…» (en las herramientas que juntan cambios: Textos, Traducción, Árbol y Trasplante) y «Descartar cambios». Para deshacer hay un botón «Deshacer el último cambio» en la barra de arriba y una página nueva, «Mod → Historial de cambios» (`gui/history_page.py`), con los cambios del mod abierto (o de todos), sus archivos y la carpeta del respaldo. Deshacer un cambio viejo deshace también los posteriores que tocaron sus mismos archivos, del más nuevo al más viejo (`changes.cadena`). Esto hace falta porque todos los cambios del parche tocan `recetas.json`: deshacer solo el viejo daba conflicto, y forzarlo borraba las recetas nuevas. Errores, Archivos dañados y la barra usan el mismo `changes.deshacer`. La lógica no cambia: `cadena` y `del_mod` solo leen las transacciones que ya existían.

Pendiente para etapas siguientes:
- ~~Orden entre `DataFolder` y `ArchiveFile`~~: comprobado en el juego (2026-11-29, `resolver.PRIORITY_VERIFIED`).
- ~~Escritura de SGA~~ (etapa 8, comprobada en el juego) y la carpeta `Engine` **hecha (2026-12-01)**: el resolver agrega al final `Engine\Locale\<idioma>\Data`, `Engine\Data`, `EngineExt.sga` y `Engine.sga` (interfaz base, 1366 archivos), con la prioridad más baja; el orden entre los dos SGA del motor queda **[verificar]**.
- ~~Cadena larga de módulos~~: el juego la aguanta (partida de 12 minutos con parche → mod → assets → DXP2 → W40k, 2026-12-01).
- ~~Una revisión de "archivos dañados"~~ **Hecha (2026-12-01):** `check/damaged.py`, botón «Archivos dañados…» en «Resumen» y `dawn-tool danados [--eliminar]`. Con 3rd Generation: los 7 conocidos, `art/events/dowxp_taubaseshield.events` (no es chunky) y 25 `.fda` vacíos (0 bytes) del Reaver Titan y otros. Los sueltos se pueden eliminar con respaldo y deshacer (lo único que escribe fuera del mod de parches, a pedido del usuario).
- Ejecutable con PyInstaller **hecho (2026-12-01)**: `packaging/dawn_tool.spec` (modo carpeta, `DawnTool.exe` + `dawn-tool.exe`, 165 MB, sin los módulos de Qt que no se usan). Probado: la consola revisa el mod y busca; la interfaz abre. Sin probar dentro del ejecutable: el visor 3D (OpenGL).

## Uso de agentes

- **Opus:** arquitectura, interfaces entre módulos, especificaciones y tests que cada módulo debe pasar. También los formatos difíciles (RGD, chunky), herencia, clonado, revisión e integración.
- **Sonnet:** implementar módulos ya especificados y con tests definidos, en paralelo y cada uno en su propio worktree. Por ejemplo: `.ucs`, SGA, gestor de `.ucs`, detector de conflictos.
- **Haiku:** solo lectura acotada, como inventariar archivos del juego o del mod, clasificar muchos logs o resumir documentación. No escribe código de este proyecto.

Los agentes entran recién cuando las interfaces están definidas. Sin una especificación precisa, integrar cuesta más que escribir el código directamente.

## Decisiones

- 2026-11-28: herramienta independiente, no forma parte de Casita Bots.
- 2026-11-28: el visor 3D es estático; no se implementan animaciones.
- 2026-11-28: el daño se edita en los RGD de armas del attrib, no en los `.ucs`, que solo guardan textos.
- 2026-11-28: el proyecto pasa a GPL-3.0-or-later (uso personal, sin distribución). Se permiten dependencias GPL como las de MAK-Relic-Tool. Corsix's Mod Studio queda solo como documentación.
- 2026-11-28: las bibliotecas de MAK-Relic-Tool no se usan en tiempo de ejecución. SGA las descomprime enteras a memoria (1,1 GB solo `DXP2Data.sga`), la escritura de chunky está rota y UCS pierde espacios y CRLF. SGA, chunky y UCS van en código propio; `relic-tool-sga-v2` y `relic-tool-chunky` quedan como dependencias opcionales de desarrollo para comparar resultados en tests locales (detalle en `docs/REFERENCIA.md`, sección 7).
- 2026-11-29: la caché del índice (`index/cache.py`) queda para después. Armar el índice completo de 3rd Generation tarda 7,7 s y usa 54 MB. Se agrega cuando la interfaz lo necesite (por ejemplo, para abrir al instante). La carpeta `Engine` todavía no se indexa: no es un `.module` y no se sabe cómo la monta el juego **[verificar]**.
- 2026-11-28: mod de ejemplo para pruebas: Dawn of War: 3rd Generation (`DOW3G_Data_DC.module`, que requiere `DOW3G_Assets.module`). Es un mod grande, así que sirve como prueba de carga y de casos raros.
- 2026-11-30: se agrega el trasplante entre mods (11). El clonado (6) pasa a ser su caso simple y ambos comparten motor en una etapa 6 propia.
- 2026-11-30: se aprueban las mejoras B1 a B4, M1 a M3 y las herramientas 12 a 14. Las etapas se reordenan: primero la base nueva (etapa 4) y después el intérprete (etapa 5). El indicador continuo del estado del mod se descartó.
- 2026-11-30 (etapa 4, decidido con el usuario): mod de parches `DawnTool_<mod>` en la carpeta del juego; recetas en `DawnTool_<mod>\recetas.json`; los cambios hechos antes directo en el mod se ofrecen mover al parche (con vista previa, nunca solos); los textos `.ucs` del parche irán como copia completa del `.ucs` original, porque un archivo aparte chocaría por rango.
- 2026-11-30 (B4): no se guarda en disco la lista de archivos del índice. Validarla exige mirar la fecha de cada archivo igual (1,6 s para 65.000 archivos con el disco en caché), y mirar solo las carpetas no detecta un archivo editado en su lugar. Se guarda lo que se extrae de cada RGD, que era lo lento (7,6 s solo para saber qué unidades usan cada arma). Esto reemplaza la decisión del 2026-11-29 sobre `index/cache.py`.
