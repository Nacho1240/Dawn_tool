# Dawn Tool

Herramienta de escritorio con interfaz para hacer mods de **Warhammer 40,000: Dawn of War – Dark Crusade** (motor Essence, el Dawn of War original). El objetivo es resolver lo que hoy es tosco o lento al hacer mods, no solo poner un intermediario: cada herramienta debe decir la causa de un problema y proponer o aplicar la solución.

El plan completo (herramientas, complejidad, etapas, uso de agentes) está en `docs/PLAN.md`. Léelo antes de empezar cualquier tarea.

Lo que se sabe de los formatos, los logs, las variantes de instalación y las licencias de las fuentes está en `docs/REFERENCIA.md`. Léelo antes de implementar un formato o una regla del intérprete. Los datos marcados **[verificar]** se comprueban con archivos reales antes de depender de ellos. Cuando confirmes o corrijas algo, actualiza ese documento.

## Contexto

- El usuario habla español. Responde, nombra la interfaz y escribe los mensajes de la aplicación en español.
- Sistema: Windows. Dark Crusade instalado desde Steam; los mods (`.module` y su carpeta de datos) están dentro de la carpeta del juego. Pide la ruta exacta si no la tienes.
- Para probar se usa un mod de ejemplo, no el mod de traducción del usuario (ese mezcla unidades de otros mods).

## Reglas

1. **Nunca subir archivos del juego al repositorio.** El repositorio es público. Nada de `.sga`, `.rgd`, `.whm`, `.rsh`, `.ucs`, logs ni otros archivos del juego o de mods ajenos. Para las pruebas se usan archivos locales (ruta por variable de entorno o configuración) o datos sintéticos generados por los tests. `.gitignore` ya bloquea lo más común.
2. **Licencia GPL-3.0-or-later.** El proyecto es de uso personal, no se distribuye. Se pueden usar como dependencias bibliotecas GPL-3.0 (por ejemplo, `relic-tool-sga-v2`, `relic-tool-chunky` y `relic-tool-ucs` de MAK-Relic-Tool) y adaptar código GPL-3.0 indicando de dónde viene en un comentario. Corsix's Mod Studio se usa solo como documentación: no se ejecuta ni se integra como programa. Si una dependencia no cubre bien Dark Crusade, se reemplaza por código propio. Antes de usar código con otra licencia, revisarla.
3. **Nunca dañar el mod del usuario.** Toda operación que escriba archivos debe tener vista previa (simulación sin escribir), respaldo automático y opción de deshacer.
4. **Commits:** no agregar líneas `Co-Authored-By` ni ninguna referencia a Claude o a una IA en los commits ni en los PR.
5. **Probar en Windows.** Cuidado con rutas (mayúsculas y minúsculas, barras invertidas), codificaciones (`.ucs` es UTF-16 LE) y permisos (por ejemplo, los enlaces simbólicos requieren privilegios en Windows).

## Agentes

La sesión principal (Opus) diseña, especifica, revisa e integra. Delega así:

- **`lector`** (Haiku, solo lectura): inventarios, búsquedas, clasificar logs y resumir documentación.
- **`implementador`** (Sonnet): módulos que ya tienen especificación y tests definidos. Lánzalo siempre con aislamiento en worktree. Si hay varios módulos independientes, se pueden lanzar en paralelo.

Todo lo que devuelva un subagente se revisa antes de integrarlo. Los formatos difíciles (RGD, chunky), la herencia, el clonado y la integración los hace la sesión principal.

## Stack propuesto

- Python 3.12, interfaz con PySide6 y visor 3D con OpenGL (QOpenGLWidget o moderngl).
- pytest para los tests. Ejecutable portable con PyInstaller.
- La lógica (formatos, indexador, herramientas) va separada de la interfaz y se puede usar desde consola.

Se puede ajustar si hay una razón concreta, pero hay que anotar la decisión en `docs/PLAN.md`.
