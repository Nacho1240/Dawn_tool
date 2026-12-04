# Cambios

## Sin publicar

### Etapa 10: interfaz
- **Panel lateral** con las herramientas agrupadas por tarea (Mod, Explorar, Balance, Unidades, Textos, Probar y Publicar) y página **Inicio** con los pasos para empezar y el estado del mod.
- **Un mismo flujo para escribir:** todas las herramientas usan la misma vista previa, con los archivos que se crean, cambian o borran y sus diferencias, y los botones tienen los mismos nombres. Para deshacer está «Deshacer el último cambio» en la barra y la página **Historial de cambios**, que deshace cualquier cambio (y los posteriores que tocaron los mismos archivos).

## 1.0.0 — 2026-12-01

### Etapas 7 a 9
- **Textos:** gestor de `.ucs` (editar en tabla, IDs libres, duplicados, textos que faltan o sin usar) y asistente de traducción que conserva lo traducido cuando el mod se actualiza.
- **Comparar versiones** de un mod y **detector de conflictos** entre dos mods, campo por campo.
- **Empaquetador:** valida el `.module` y arma el mod con un `.sga` escrito por Dawn Tool (comprobado en el juego), con prueba en el juego desde la interfaz.
- **Árbol tecnológico:** qué produce cada edificio, qué pide cada cosa y qué no se puede conseguir; editor de producción, requisitos y **exclusiones** (descartar algo si se elige una investigación u otro addon). Avisa de los requisitos que no dejan arrancar el juego y de los que ocultan el botón.
- **Clonado y trasplante entre mods:** análisis de dependencias (datos, modelo, texturas, iconos, eventos, efectos, sonidos, textos), copia con renombrado y renumeración de textos, requisitos rotos quitados y la unidad agregada a un edificio. Pestaña «Clonar y trasplantar» y comandos `dependencias`, `trasplantar` y `clonar`.

### Pendientes cerrados
- **Archivos dañados:** lista los modelos, texturas, eventos y sonidos que el juego no puede leer, y permite eliminar los sueltos con respaldo y deshacer.
- **Herencia de los `.lua`** en «De dónde sale cada valor», comparada con el RGD compilado.
- **La carpeta `Engine`** entra en el índice con la prioridad más baja.
- **Ejecutable portable** (`packaging/dawn_tool.spec`): `DawnTool.exe` y `dawn-tool.exe`, sin Python.

### Correcciones comprobadas en el juego
- Quitar un requisito ahora borra sus campos: el juego los lee aunque el `$REF` diga `required_none`, y uno que quedó no lo dejaba arrancar («Fatal Data Error»). El intérprete del log explica ese error y el cuelgue al salir.
- El lanzador espera a que Steam vuelva a abrir el juego.

## 0.4.0 — 2026-12-01

### Etapa 6: mejoras de herramientas
- **Edición masiva:** cambiar juntas muchas armas, unidades o squads filtrados por raza, tipo (infantería, vehículo, monstruo…), texto o rango de valor. Por ejemplo: «armas de los Tiránidos que usa la infantería pesada, daño máximo +10 %». Vista previa conjunta, aviso si un arma la usan otras razas, y queda como una sola receta en el mod de parches.
- **Diccionario que aprende:** dice qué porcentaje de los campos de los RGD tiene nombre y aprende nombres nuevos, cada uno comprobado contra su hash. En 3rd Generation pasa de 123 a 80 campos sin nombre. También se puede probar un nombre a mano. Botón «Diccionario de campos…» en «Resumen» y comando `dawn-tool diccionario`.
- **Visor 3D completo:** texturas `.rtx`, color de equipo con cualquier esquema `.teamcolour` del mod (aproximado) y miniaturas de modelos y texturas en «Archivos».

## 0.3.0 — 2026-11-30

### Etapa 4: base nueva
- **Mod de parches:** Dawn Tool ya no escribe en el mod original. Crea `DawnTool_<mod>`, un mod pequeño que requiere al original y guarda solo los archivos cambiados. Si existe, la interfaz abre el mod a través de él, y el lanzador lo abre en el juego. Los cambios sobreviven a una actualización del mod.
- **Recetas:** cada cambio queda también como operación legible en `recetas.json` ("arma X, `max_damage` ×1,2"). «Volver a aplicar las recetas» rehace el parche sobre una versión nueva del mod y avisa, sin pisarlo, si un valor original cambió.
- **Traer cambios anteriores:** los cambios que el editor de daño hizo directo en el mod se pueden mover al parche, con su receta, y el mod queda como estaba.
- **Modelo de unidad común:** squads con sus miembros, costo, vida, moral, armadura, velocidad, visión, habilidades, requisitos, modelo y armas. El editor de daño lo usa y muestra un resumen de cada squad.
- **Caché:** lo que se extrae de cada RGD se guarda en disco y solo se relee lo que cambió. Abrir 3rd Generation por segunda vez pasa de unos 20 s a menos de 1 s para squads y armas. Dawn Tool vigila las carpetas del mod y recarga si algo cambia por fuera.
- Pestaña «Parche»: estado, recetas, volver a aplicar y traer cambios.
- El intérprete de errores menciona el límite de memoria de 2 GB como causa probable cuando el juego se cuelga en una fase de carga.

## 0.2.0 — 2026-11-30

### Etapa 5: errores (adelantada; la etapa 4, base nueva, sigue pendiente)
- **Intérprete de `warnings.log` (herramienta 3):** agrupa los mensajes del log, dice la causa y qué hacer, y revisa el mod para confirmarlo:
  - Si el juego se cerró normalmente y, si no, en qué fase se cortó y cuáles fueron las últimas líneas.
  - Textos que faltan: si existen en otro idioma (le faltan a la traducción), qué archivo usa cada ID y a qué `.ucs` hay que agregarlo sin que su rango choque con otro.
  - `.ucs` que el juego no carga porque su rango de IDs se cruza con el de otro, y si por eso se pierden textos.
  - Blueprints y archivos que faltan, con nombres parecidos y el mapa que los pidió; `.sga` y carpetas que faltan, separados del ruido normal; `ArchiveFile` vacíos.
  - Errores de Direct3D, de SCAR (con su pila) y de habilidades de la IA, y fases de carga lentas.
  - Lo que parece un error y ninguna regla reconoce se muestra aparte, nunca se descarta.
- **Copias de los logs:** cada `warnings.log` se guarda con fecha en `%LOCALAPPDATA%\DawnTool\logs` antes de analizarlo, porque el juego lo sobrescribe.
- **Lanzador de pruebas:** abre Dark Crusade con el mod (`-dev -nomovies`), espera a que se cierre y analiza el log nuevo.
- Pestaña «Errores» en la interfaz, y comandos `dawn-tool errores` y `dawn-tool lanzar`.

## 0.1.0 — 2026-11-29

Primera versión usable. Probada en Windows con Dark Crusade de Steam y el mod Dawn of War: 3rd Generation (92.804 archivos, unos 12 GB).

### Etapa 1: cimientos
- **Formatos propios**, cada uno con prueba de ida y vuelta byte por byte contra archivos reales:
  - `.ucs`: conserva espacios, tabuladores, BOM y saltos de línea.
  - SGA v2, solo lectura: lee el índice y descomprime cada archivo cuando se pide (0,28 s y 4 MB para abrir `DXP2Data.sga`).
  - Relic Chunky v1.1.
  - RGD: lectura y escritura, con hash `lookup2` y diccionario de nombres de campo armado con los `.lua` y los binarios del juego (cobertura del 99,3 %).
  - `.module`: con avisos sobre problemas de configuración.
- **Resolver e indexador:** cadena recursiva de `RequiredMod`, variables `%LOCALE%` y niveles de detalle tomados de `Regions.ini` y `Local.ini`, y todas las versiones de cada archivo con la que gana. El orden de prioridad está comprobado en el juego.
- **Escritura segura:** toda escritura pasa por una transacción con vista previa, respaldo en `%LOCALAPPDATA%\DawnTool\backups` y deshacer. Si algo falla a mitad, se revierte.
- **Búsqueda (herramienta 5):** en rutas, nombres de campo, valores de RGD y textos (`.lua`, `.ai`, `.scar`). Responde, por ejemplo, qué unidades usan un arma, en 1 o 2 s.
- **Interfaz** (PySide6) con las pestañas Resumen, Archivos y Buscar, y consola (`dawn-tool config | indexar | buscar | versiones`).
- **Detección de problemas:** textos del mod en un idioma distinto al del juego y `ArchiveFile` vacíos.

### Etapa 2: balance
- **Editor de daño (herramienta 1):** se elige la unidad por squad (con su nombre del `.ucs`) o por entidad. Muestra todas las armas de todos los hardpoints, incluidas las mejoras.
  - Cambia el daño mínimo, máximo y de moral en %, con vista previa del antes y el después.
  - Avisa si un arma es compartida y ofrece duplicarla para cambiar solo esa unidad.
  - Escribe en la carpeta de mayor prioridad del mod, sin tocar el juego base, y el cambio se puede deshacer.
- **Visor de herencia (herramienta 4):** compara campo por campo las versiones de un RGD, dice qué módulo define cada valor y muestra la plantilla (`$REF`) de cada tabla.

### Etapa 3: texturas
- **Revisor de texturas (herramienta 2a):** revisa las texturas externas (`SSHR`) e incrustadas (`TXTR`) de todos los modelos. Dice cuáles faltan, si existen con otra extensión o con un nombre parecido, la causa y qué hacer. En 3rd Generation encontró 96 texturas que faltan en 26 modelos.
- **Visor 3D estático (herramienta 2b):** mallas `.whm` con texturas `.rsh` (DXT1, DXT3, DXT5 y sin comprimir).
  - Se rota y se hace zoom; cada pieza se puede ocultar.
  - Las piezas sin textura se ven con cuadros.
  - La vista UV muestra la textura con sus triángulos encima.

### Documentación
- `docs/REFERENCIA.md`: lo comprobado con archivos reales, por ejemplo la distribución exacta de SGA, chunky, RGD, mallas y texturas, los valores de `%LOCALE%` y el orden de prioridad, y los 7 archivos dañados del mod.
- `docs/PLAN.md`: estado de cada etapa, decisiones y pendientes.
- `docs/specs/`: especificaciones de los módulos delegados.

### Pendiente
- Etapa 4: intérprete de errores de `warnings.log` y lanzador de pruebas.
- Etapa 5: gestor de `.ucs`, detector de conflictos, empaquetador (escritura de SGA), asistente de clonado y árbol tecnológico.
- Color de equipo (`.wtp`) y texturas `.rtx` en el visor; herencia Lua (`Inherit`) cuando el mod traiga los `.lua`.
