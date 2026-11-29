# Cambios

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
