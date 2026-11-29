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
| 6 | Asistente de clonado | Alta | Crea una unidad nueva desde otra: ebps, sbps, armas, textos `.ucs`, iconos, menú de construcción y requisitos. Vista previa y opción de deshacer obligatorias |
| 7 | Gestor de `.ucs` | Baja-media | Edición en tabla, IDs libres automáticos, duplicados, textos sin usar o que faltan |
| 8 | Empaquetador | Media | Validar el `.module`, detectar archivos sin usar y generar el `.sga` |
| 9 | Árbol tecnológico | Visor: media. Editor: alta | Diagrama de investigaciones, requisitos y desbloqueos. Detectar unidades imposibles de construir. Primero el visor, después la edición |
| 10 | Detector de conflictos | Baja-media | Archivos que se pisan entre mods (fácil) y diferencias campo por campo (media) |

Lo más riesgoso: el diccionario de RGD, el asistente de clonado y el editor del árbol tecnológico.
Lo que más rinde por esfuerzo: la búsqueda, el gestor de `.ucs`, el revisor de rutas y el detector de conflictos.

## Etapas

1. **Cimientos:** `.ucs`, SGA (lectura), chunky, RGD + diccionario, indexador. Además la búsqueda (5), que casi sale gratis con el indexador.
2. **Balance:** editor de daño (1) y visor de herencia (4).
3. **Texturas:** revisor de rutas (2a) y visor 3D (2b).
4. **Errores:** intérprete de errores (3) y lanzador de pruebas (abrir Dark Crusade con el mod en modo `-dev`, sin videos, y pasar el log al intérprete al cerrar el juego).
5. **Estructura y publicación:** gestor de `.ucs` (7), detector de conflictos (10), empaquetador (8) con escritura de SGA, asistente de clonado (6) y árbol tecnológico (9).

Cada etapa debe dejar algo usable desde la interfaz, no solo código interno.

### Estado (2026-11-29)

**Etapa 1 terminada.** Probada con 3rd Generation (92.804 rutas): `.ucs`, SGA (lectura perezosa), chunky, RGD con hash y diccionario, `.module`, resolver, indexador, transacciones con deshacer y búsqueda (5). Interfaz con tres pestañas: Resumen (cadena de módulos, orígenes y problemas), Archivos (versiones de cada archivo y árbol de campos de los RGD) y Buscar. Comandos de consola `config`, `indexar`, `buscar` y `versiones`. Hay 209 tests; los marcados `real` usan la instalación local.

**Etapa 2 (2026-11-29), parte principal hecha:**
- Editor de daño (1), en la pestaña «Daño»: elegir la unidad (ebps), ver todas sus armas (todos los hardpoints y las ranuras de mejora) con su daño mínimo, máximo y de moral, y cuántas unidades comparten cada una. El cambio en % tiene vista previa de antes y después, aviso si el arma es compartida y la opción de duplicarla para cambiar solo esa unidad. Se aplica con respaldo y se puede deshacer. Todo se escribe en la primera carpeta de datos del mod elegido; el juego base y los mods requeridos no se tocan.
- Visor de herencia (4), con el botón «De dónde sale cada valor» de «Archivos»: compara campo por campo todas las versiones de un RGD y dice qué módulo define el valor que usa el juego. Los RGD de Dark Crusade guardan los valores ya resueltos: la cadena `Inherit(...)` solo se ve en los `.lua`, que casi ningún mod trae.
- Selección por squad: la pestaña «Daño» lista los sbps con su nombre del `.ucs` (600 de 607 en 3rd Generation; si el mod no trae el idioma activo, usa su `Locale\English`) y deja elegir el miembro: tropa (`squad_loadout_ext/trooper_base/type`) o líderes (`squad_leader_ext/leader_N/leader/type`). Los edificios de `squad_requirement_ext` no cuentan como miembros.
- `$REF`: el árbol de «Archivos» muestra la plantilla de cada tabla, y «De dónde sale cada valor» agrega la columna «Plantilla ($REF)».
- Falta: la herencia Lua (`Inherit(...)`) cuando el mod traiga los `.lua`.

**Etapa 3 (2026-11-29), revisor de texturas (2a) hecho:** la pestaña «Texturas» revisa todos los modelos `.whm` (las texturas externas de `RSGM/SSHR` y las incrustadas de `RSGM/TXTR`). Dice qué falta, si existe con otra extensión y qué archivos parecidos hay, con su causa y qué hacer. En «Archivos», al elegir un `.whm` se ven sus texturas.

**Visor 3D (2b) hecho (2026-11-29):** el botón «Ver en 3D» de «Archivos» abre el modelo con sus texturas, en OpenGL de función fija con PyOpenGL. Se rota arrastrando y se acerca con la rueda. Cada pieza se puede ocultar, y las piezas sin textura se ven con cuadros magenta y un aviso de qué `.rsh` falta. La pestaña «UV» muestra la textura de la pieza elegida con sus triángulos encima. Lee las texturas incrustadas en el `.whm` y las `.rsh` del índice (DXT1, DXT3, DXT5 y sin comprimir). Sin animaciones. Pendiente: color de equipo (`.wtp`) y texturas `.rtx`.

Pendiente para etapas siguientes:
- Comprobar en el juego el orden entre `DataFolder` y `ArchiveFile` (`resolver.PRIORITY_VERIFIED`).
- Escritura de SGA (etapa 5), caché del índice y la carpeta `Engine`.
- Una revisión de "archivos dañados" (hay 7 en 3rd Generation, ver `docs/REFERENCIA.md`).
- El ejecutable con PyInstaller: `gui/app.py` ya llama a `multiprocessing.freeze_support()`.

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
