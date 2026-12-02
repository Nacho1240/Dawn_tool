# Referencia de modding de Dark Crusade para Dawn Tool

Recopilación de lo que documenta la comunidad sobre los formatos, los logs y la estructura de los mods de Dawn of War: Dark Crusade. Sirve para que el código funcione con **cualquier** mod y cualquier instalación, no solo con el mod de ejemplo.

Cada dato tiene una marca de confianza:
- **[confirmado]**: aparece en documentación o en varias fuentes.
- **[verificar]**: aparece en una sola fuente, viene de otro juego de Relic con el mismo motor, o es una deducción. Hay que comprobarlo con archivos reales antes de depender de él.

Fecha de la investigación: 2026-11-28.

---

## 0. Comprobado en la instalación del usuario (2026-11-28)

Revisado directamente en `C:\Program Files (x86)\Steam\steamapps\common\Dawn of War Dark Crusade` (Steam, edición clásica). Estos datos tienen prioridad sobre el resto del documento.

**Instalación**
- Ejecutable `darkcrusade.exe` (en minúsculas). Carpetas `W40k`, `DXP2`, `Engine`, `Logfiles` y `Profiles`; módulos `W40k.module` y `DXP2.module` en la raíz.
- Los SGA del juego están en `DXP2\` (`DXP2Data.sga`, `DXP2Data-Whm-High.sga`, `DXP2Data-SharedTextures-Full.sga`, `DXP2Data-Sound-*.sga`, `DXP2Data-Music.sga`) y en `W40k\`. El más grande pesa unos 780 MB. **No copiarlos: leerlos en su lugar.**
- `Logfiles` está vacío. El `warnings.log` aparece en la raíz del juego (ver más abajo, "warnings.log real").

**`.module` reales**
- `DllName = WXPMod` en todos (Dark Crusade clásico; en DE es distinto).
- `UIName` puede ser un ID de texto `.ucs` con `$` (por ejemplo `$550000`) o un texto normal.
- Comentario de Relic dentro de `DXP2.module`: el orden importa y lo que se registra primero se busca primero. Es decir, **el índice más bajo tiene prioridad**. Vale para `DataFolder` y `ArchiveFile`. **[confirmado]**
- Las rutas usan variables: `%LOCALE%`, `%TEXTURE-LEVEL%`, `%SOUND-LEVEL%`, `%MODEL-LEVEL%`. `W40k.ini` tiene secciones `[lang:<idioma>]`. **Comprobado (2026-11-29)** con `Local.ini` y el `warnings.log` real:
  - **`%LOCALE%` = `Locale\<idioma>`**, no solo el idioma. `DataFolder.1 = %LOCALE%\Data` produce `Failed to open folder 'Locale\spanish\Data'`, y los SGA de voces están en `DXP2\Locale\Spanish\`. El idioma sale de `Regions.ini`: primero `[mods] <mod> = <idioma>` y si no, `[global] lang`.
  - Los niveles salen de `Local.ini`: `modeldetail` → `%MODEL-LEVEL%`, `sound_quality` → `%SOUND-LEVEL%` y `texturedetail` → `%TEXTURE-LEVEL%`. Con valor `2`, el juego buscó `Data_Whm\High`, `Data_Sound\Full` y `Data_Shared_Textures\Full` **[confirmado]**. Para `0` y `1` se supone `Low` y `Medium` (modelos) o `Low` y `Med` (sonido y texturas) **[verificar]**: los nombres salen de los SGA presentes (`Whm-Low/Medium/High`, `Sound-Low/Med/Full`).
- `ArchiveFile.1 =` puede venir **vacío**. Hay que ignorarlo sin fallar.
- `RequiredMod` no respeta mayúsculas: aparece `W40K` y `W40k`.
- Hay líneas de comentario con `;;`.
- `W40k.module` tiene `Playable = 0` y su `RequiredMod.1` está comentado.

**Mod de ejemplo: Dawn of War: 3rd Generation**
- Son dos módulos: `DOW3G_Data_DC.module` (jugable) requiere `DOW3G_Assets.module` (`Playable = 0`), y ambos requieren `DXP2` y `W40K`. **Un mod puede depender de otro mod**, así que el indexador tiene que resolver la cadena completa de forma recursiva.
- Todo va en carpetas sueltas, sin SGA propio.
- Es un mod grande: cuatro razas nuevas, 1622 RGD de armas. **Corrección (inventario completo, 2026-11-28):** `DOW3G_Assets` tiene unos **65.000 archivos y unos 12 GB** sueltos (no 100 MB). Los que más pesan son `.wtp` (1172, 3,2 GB), `.tga` (7908, 3,2 GB), `.fda` (19.662, 2,4 GB), `.rsh` (1742, 0,9 GB) y `.whm` (1459, 0,9 GB). Hay además 5316 `.rgd`, 8152 `.lua`, 5587 `.dds`, 5600 `.rat`, 4682 `.con`, 885 `.events`, 779 `.whe`, 673 `.rtx`, 450 `.sgb`, 381 `.teamcolour` y 104 `.scar`. `DOW3G_Data_DC` es chico (unos 450 archivos y 20 MB: 363 `.ai`, 25 `.ter`, 12 `.scar`, 11 `.race`, 10 `.nis`, 3 `.sgb`). **El indexador solo puede guardar metadatos (ruta, tamaño, fecha, origen) y leer contenido bajo demanda.**
- El mod trae basura de desarrollo mezclada con los datos: `.ds_store`, `.svn-base`, `.bak`, `.rar`, `.zip`, `.psp`, `.pdn`, `.scar_backup`, `.aibackup`, `.log` y archivos sin extensión. El empaquetador debe excluirlos y el indexador debe mostrarlos como "no usados por el juego".
- Mayúsculas mezcladas en el mismo mod: `DXP2\Data\Scenarios` frente a `DOW3G_Assets\Data\scenarios`, `chaos_Lieutenant.whm` junto a `chaos_lieutenant.whe`, `RequiredMod = W40K` con la carpeta `W40k`. También hay nombres con espacios, corchetes y `&` (`[Red II] Kaladar_icon.tga`, `snow&Ice_01.dds`). **[confirmado]**
- En `attrib` hay: `abilities`, `addons`, `ebps`, `formations`, `modifiers`, `racebps`, `research`, `sbps`, `tables`, `tuning`, `type_abilityactivation`, `type_armour`, `type_modifierapplicationtype`, `type_modifierusagetype`, `type_transportable` y `weapon`.
- En `weapon` solo hay `.rgd`, sin `.lua` al lado. En otras carpetas sí hay `.lua`. **No asumir que existe la fuente Lua de un RGD.**
- Hay archivos `.ai` (IA de escaramuza), `.scar`, `.nis`, `.ter`, `.sgb`, `.events`, `.whm`, `.whe`, `.rsh`, `.sgm`, `.fda`, `.rat` y muchos `.dds` y `.tga`.

**UCS** (comprobado en `DOW3G_Assets\Locale\English\DOW3G.ucs`)
- Ubicación: `<ModFolder>\Locale\<Idioma>\*.ucs`, fuera de `Data`. Este mod trae cinco `.ucs`, entre ellos su propia copia de `W40k.ucs`.
- UTF-16 con BOM, líneas terminadas en CRLF, formato `ID<tab>texto`. **[confirmado]**
- Este archivo tiene 4480 entradas, IDs entre 3.900.080 y 19.003.304 y ningún duplicado interno.
- **Casos que un lector tiene que conservar** (comprobado): 586 textos empiezan o terminan con espacios, 15 líneas tienen tabuladores dentro del texto (por ejemplo `16025005<tab>        BUILDINGS ***<tab> our range ...`) y hay entradas con texto vacío (`16025011<tab>`). No hay CR ni LF sueltos. Regla segura: separar solo en el **primer** tabulador y no recortar nada.
- El juego base trae sus textos en español sueltos: `DXP2\Locale\Spanish\DXP2.ucs` (9072 entradas) y `W40k\Locale\Spanish\W40k.ucs`. La carpeta es `Spanish` con mayúscula, aunque `Regions.ini` diga `spanish`.

**Idioma y `%LOCALE%`** (comprobado)
- `Regions.ini` en la raíz del juego define el idioma: `[global] lang = spanish` y, en `[mods]`, `w40k = spanish` y `wxp = spanish`. Con eso `%LOCALE%` se resuelve como `spanish`, y el juego busca `Locale\spanish\...`. El idioma puede definirse por mod.
- `Local.ini` guarda la configuración del jugador. `currentmoddc` indica el último mod abierto (aquí `dow3g_data_dc`).
- Steam abre primero `GraphicsConfig.exe -rungamedc`, que deja su propio `GraphicsConfig.log`, y después el juego.

**`warnings.log` real** (comprobado: una partida de escaramuza con 3rd Generation, 6520 líneas)
- Está en la raíz del juego y se **sobrescribe** en cada ejecución. El intérprete debe guardar una copia con fecha antes de que se pierda. `Logfiles` sigue vacío. Hay además un `dlltie.log` vacío.
- Formato de línea: `HH:MM:SS.cc` seguido de **tres espacios** y el mensaje. Una línea sin hora al final: `Application closed without errors`, que indica un cierre normal.
- Categorías observadas: `LOCALIZER`, `GAME`, `MOD`, `SPOOGE`, `SPDx9`, `FE`, `Skirmish`, `GFx`, `FILESYSTEM`, `MATHBOX`, `SIM`, `APP`, `Lobby` y líneas sin categoría. El separador varía: casi siempre ` -- `, a veces ` - `.
- Al cambiar de mod, el juego se reinicia dentro de la misma sesión (`GAME -- Restarting with mod '...'`), así que un log puede tener varios bloques `MOD -- Initializing Mod <nombre>, <versión>` / `MOD -- Shutting down Mod '<nombre>'...`. **El intérprete tiene que separar el log por bloques de mod.**
- **Ruido normal** (aparece también sin mod; no son errores):
  - `MOD -- Warning: Failed to open folder '...'` para carpetas opcionales del `.module` que no existen (`Data_Shared_Textures\Full`, `Data_Sound\Full`, `Data_Music`, `Data_Whm\High`, `Locale\spanish\Data`).
  - `MOD -- Warning: Failed to load archive 'W40k\W40kDataGOTY.sga'` en la versión de Steam.
  - `GAME -- Warning: Failed to map folder 'Engine\Locale\spanish\Data'` y su línea `FILESYSTEM -- filepath failure`.
- `ArchiveFile.1 =` vacío produce `MOD -- Warning: Failed to load archive 'DOW3G_Data_DC\.sga'`. Es inofensivo; se puede sugerir borrar esa línea del `.module`.
- **Problema real encontrado:** 6365 líneas `LOCALIZER -- Requested string ID '<id>' does not fit in a valid key range!` con 3238 IDs distintos, y 2914 de ellos están en `DOW3G_Assets\Locale\English\DOW3G.ucs`. **Causa:** el juego está en español (`Regions.ini`) y el mod solo trae `Locale\English`, así que sus `.ucs` no se cargan y sus textos no aparecen. **Acciones posibles:** copiar `Locale\English` a `Locale\Spanish` dentro del mod, o cambiar `lang` en `Regions.ini` a `english`. Es el tipo de diagnóstico que debe dar el intérprete: cruzar el log con el idioma activo y con los `.ucs` del mod.
- `LOCALIZER -- Requested string ID '<id>' does not exist!` (8 casos, IDs como 585400 o 12008): IDs que nadie define. Hay que buscar qué archivo los usa.
- Error de la IA del mod: `info is null:false bad ability name: chaos_forced_labor`. La IA pide una habilidad con ese nombre. Hay que comprobar si existe en `attrib\abilities` y qué `.ai` la nombra.
- Tiempos útiles para detectar cuelgues: `GAME -- Preloading all models...` tardó unos 19 s e `Initializing SCAR (Post SIM)` unos 50 s con este mod.
- El encabezado muestra `OS NT 6.2, 2048MB Physical Memory` aunque el equipo tiene 16 GB (`GAME -- Available memory: 16307MB RAM`). La primera línea no sirve para diagnosticar memoria.

**Segundo `warnings.log` real (2026-11-30, 736 líneas, con la traducción del usuario en `DOW3G_Assets\Locale\Spanish`):**
- Ya no aparecen los 6365 `does not fit in a valid key range`: con los `.ucs` en el idioma activo, los textos se cargan. **Confirma la causa del primer log.**
- **Qué significan los dos mensajes de LOCALIZER [confirmado cruzando con los `.ucs`]:**
  - `does not exist!`: el ID cae dentro del rango (del menor al mayor) de algún `.ucs` cargado, pero ese archivo no lo trae. Hubo 175 IDs: 170 en el rango de `DOW3G.ucs` y 5 en el de `DXP2.ucs` o `Engine.ucs` del juego (por ejemplo `585400`, que usan armas de los Eldar Oscuros). Ninguno existe en ningún `.ucs` instalado.
  - `does not fit in a valid key range!`: ningún `.ucs` cargado tiene un rango que cubra el ID (`19004687` y `19004871` quedan entre `DOW3G.ucs`, que llega a 19.003.304, y `Maps.ucs`, que empieza en 22.000.000).
- **`LOCALIZER -- Failed to load file A due to overlapping range with B` [confirmado]:** el juego no carga un `.ucs` si su rango de IDs (mínimo–máximo) se cruza con el de otro ya cargado, **aunque no repitan ningún ID**. `ZombieApocalypse.ucs` (16.600.000–16.600.030) está dentro del rango de `DOW3G.ucs` y no se carga; en la traducción del usuario `DOW3G.ucs` ya trae sus 31 textos, así que no se pierde nada. `W40k\Locale\spanish\W40k.ucs` del juego tampoco se carga porque el mod trae su propia copia con el mismo rango: **la copia del mod se carga primero y reemplaza a la del juego**. Estas líneas salen antes de `MOD -- Initializing Mod`, con la misma hora.
- **Simulación del gestor de textos (2026-12-01)**, con el orden de los módulos y, dentro de cada carpeta, el alfabético **[verificar el orden dentro de la carpeta]**: da exactamente los dos archivos que el log dice que no se cargan (`ZombieApocalypse.ucs` y `W40k\Locale\spanish\W40k.ucs`). Que la copia de un `.ucs` en el mod de parches reemplace al del mod sale de la misma regla, pero no se probó en el juego **[verificar]**.
- Consecuencia: un texto nuevo no se puede poner en un `.ucs` aparte si su ID cae en el rango de otro archivo. Hay que agregarlo al archivo que cubre ese rango, o ampliar un rango sin cruzarlo con los demás.
- `SIM -- Failed to load blueprint for data:attrib\ebps\environment\jungle\jungle_tree\dead_tree.rgd!` al cargar el mapa `6p_autumn_forest`: el `.rgd` no existe en el mod ni en el juego. La línea siguiente, con la misma hora, es `RENDER ANIM -- Art/EBPs/: Unable to open file!` (el modelo de la entidad que faltó, con nombre vacío).
- 54 errores `Error: D3DERR_INVALIDCALL` en **varias líneas** (las de continuación no llevan hora: `Desc:`, `Code:`, `Call: [m_pStdTexture->LockRect( mip_level, &lockRect, &rect, flags )]`), todos justo al empezar `GAME -- Preloading all models...`. La causa exacta no está comprobada **[verificar]**: la hipótesis es una textura que la tarjeta no acepta (tamaño o formato) o un archivo dañado.
- El log termina en `GAME -- Precaching Events...` sin `Application closed without errors`. **El usuario confirmó que el juego se colgó en esa fase.** Su hipótesis es falta de memoria (el juego es de 32 bits) y activó la opción que deja usar más RAM (parche de 4 GB / Large Address Aware) **[verificar con la próxima partida]**.
- **Tercer `warnings.log` (2026-12-01, pruebas del usuario):**
  - Con la opción de más RAM la partida ya no se cuelga en `Precaching Events...` (el usuario lo confirmó) y **desaparecen los 54 `D3DERR_INVALIDCALL`**. Los dos fallos eran falta de memoria del juego de 32 bits **[confirmado]**. El log termina en `MOD -- Shutting down Mod 'dow3g_data_dc'...` sin `Application closed without errors` **[verificar si el cierre fue normal]**. Otro caso (2026-12-01): tras una partida de 12 minutos, «Salir a Windows» dejó el juego congelado con el ratón capturado y hubo que cerrarlo con el Administrador de tareas; el log terminó en `Ending mission (?)`, `Resetting SIM...`, `MOD -- Shutting down Mod ...`. Es un cuelgue al salir, no un error de datos; falta comprobar si también pasa sin el parche **[verificar]**.
  - **El juego rechazó el mod de parches:** `MOD -- (mod manager) Failed to read field from MOD definition file 'DawnTool_DOW3G_Data_DC.module'` y `GAME -- Unable to load MOD 'DawnTool_DOW3G_Data_DC' -- trying to use default MOD!`. Abrió `dxp2` y luego el usuario eligió 3rd Generation en el menú (`Restarting with mod 'dow3g_data_dc'`), así que no se probó ni el parche ni la prioridad. Con `ArchiveFile.1 =` agregada el juego lo siguió rechazando (segunda prueba, 12:02), así que esa no era la causa.
  - **Causa real, sacada del desensamblado de `darkcrusade.exe`** (función que lee el `.module`, en 0x6e5c29): cada campo se lee en un búfer de tamaño fijo y, si el valor no cabe, la lectura falla y sale «Failed to read field». Topes: `UIName` 32 bytes, `Description` 256, `DllName` 32, `ModFolder` 260, `ModVersion` 16, `TextureFE` 260 y `TextureIcon` 260 (el `\0` final ocupa uno, así que se usa como máximo uno menos). Campos que lee: esos siete más `Playable`, y después `DataFolder.N`, `ArchiveFile.N` y `RequiredMod.N`. El `UIName` del parche, «Dawn of War: 3rd Generation (Dawn Tool)», tenía 39 caracteres. Ahora es `DT: ` + el `UIName` del mod, recortado a 31. **Comprobado en el juego (2026-12-01, tercera prueba): el juego carga el parche y se ven todos sus cambios**, tanto las armas (`Data\attrib\weapon`) como el texto editado (copia completa de `DOW3G.ucs` en `DawnTool_DOW3G_Data_DC\Locale\Spanish`). Con eso quedan confirmados: el parche gana sobre el mod original (`RequiredMod.1`), el juego acepta un mod que solo requiere a otro, y la copia de un `.ucs` en un módulo de más prioridad reemplaza al original **[confirmado]**. El ejecutable también tiene el mensaje «Mod filename is too long! (max 31 chars)» para el nombre del archivo **[verificar si cuenta `.module`]**.
  - `RUN-OPTIONS -modname DawnTool_DOW3G_Data_DC -dev -nomovies -nomovies`: el `-nomovies` repetido no lo agrega Dawn Tool (seguramente sale de las opciones de lanzamiento de Steam). Es inofensivo.
- Fases lentas con este mod: `Initializing Team Colour Systems` 19 s, `Preloading all models` 34 s e `Initializing SCAR (Post SIM)` 38 s.
- Otras categorías vistas: `RENDER ANIM` (con espacio), `SIM`, `Lobby - ...` y `Skirmish - ...` (con un solo guion), y la línea `SetOwnVersionAndDataChecksums ...` sin categoría.

**Lanzar el juego con Steam abierto** (comprobado el 2026-12-01): `darkcrusade.exe -modname X` termina en el acto y Steam vuelve a lanzar el juego (con los mismos parámetros) unos segundos después. Un lanzador que espera solo al primer proceso cree que el juego ya se cerró. Así falló la primera prueba del paquete SGA: el módulo de prueba se desinstaló antes de que el juego arrancara y el log dijo `GAME -- Unable to load MOD 'DTprueba_DOW3G_Data_DC' -- trying to use default MOD!`. Desensamblado de esa ruta: el juego busca el mod con `_stricmp` en la lista que arma con todos los `*.module` (el nombre es el del archivo hasta el último punto, en minúsculas, de menos de 32 caracteres); un `.module` sin `DataFolder` no da error. El SGA de Dawn Tool **sigue sin probarse en el juego**.

**Segundo mod de prueba: Inquisition Daemonhunt 3.5** (`Inquisition_Daemonhunt.module`, instalado el 2026-12-01): `UIName` y `Description` como IDs (`$16021000`), sin `TextureFE`; requiere `FreeUI` y `objective_points_SS`, que no están instalados (el indexador lo marca como error; el juego seguramente no lo abre). 10.856 archivos sueltos (5115 `.fda`, 596 `.rgd`, 551 `.lua` de `art/fx` y `art/ebps`, sin fuentes del attrib) y `Locale` en 14 idiomas; en `Spanish`, 1064 de unos 3050 textos siguen en inglés.
- Diccionario: 74 campos sin nombre, 72 de ellos los mismos que en 3rd Generation (nombres del motor que no aparecen en ningún texto). Sumar las palabras de los RGD de los otros mods no aprendió ninguno (se probó y se descartó: sumaba hasta 37 s por análisis).
- 3rd Generation incluye esta raza: entre los dos hay 5342 archivos en común (4646 iguales, 291 RGD distintos con 4072 campos en conflicto en 260, y 405 archivos que se pisan). El requisito de `chaos_hq` en `addon_necron_hq_3` ya está en este mod: 3rd Generation lo heredó.

**Campos de unidades** (comprobados con `attrib/sbps/races/chaos/chaos_marine_squad.rgd` y `attrib/ebps/races/chaos/troops/chaos_marine_bolter.rgd`, 2026-11-30; los usa `attrib/unit.py`):
- sbps: `squad_loadout_ext/trooper_base/type`, `unit_min` (4) y `unit_max` (10); `squad_leader_ext/leader_N/leader/type` y su costo en `leader_N/cost_time/cost/<recurso>` y `time_seconds`; `squad_leader_ext/max_leaders`; `squad_morale_ext/max` (300); `squad_reinforce_ext/cost/cost/<recurso>`, `cost/time_seconds` y `max_upgrades`; `squad_cap_ext/squad_cap_usage`; `squad_ui_ext/ui_info/screen_name_id` e `icon_name`.
- Requisitos: `squad_requirement_ext/requirements/required_N/structure_name` (edificio, para producir) y `research_name`. **Otras extensiones también tienen `requirements`** (`squad_jump_ext`, `squad_infiltration_ext`): son requisitos de una habilidad, no de la unidad.
- ebps: `health_ext/hitpoints` (390) y `morale_death`; `cost_ext/time_cost/cost/<recurso>` y `time_cost/time_seconds`; `type_ext/type_armour/$REF` (`type_armour\tp_infantry_heavy_med.lua`) y `type_armour_2`; `moving_ext/speed_max`; `sight_ext/sight_radius`; `ability_ext/abilities/ability_NN` (`abilities\chaos_frag_grenades.lua`); `ui_ext/ui_info/screen_name_id`.
- **Modelo:** `entity_blueprint_ext/animator` = `Races/Chaos/Troops/hh_chaos_space_marine`, que corresponde a `art/ebps/races/chaos/troops/hh_chaos_space_marine.whm`. En los 607 squads de 3rd Generation, todos los modelos de los miembros existen.
- Recursos de costo: `requisition`, `power` y `population` (hash `0xa7269bcd`); en otras razas puede haber `faith` o `souls` **[verificar]**.

**Árbol tecnológico** (comprobado con 3rd Generation, 2026-12-01; lo usa `tech/tree.py`):
- Raza: `racebps/<raza>_race.rgd` (la carpeta se llama distinto: `chaos_marine_race` → `chaos`, sale de `race_path/building_path` = `Races/Chaos/Structures`). `starting_buildings/building_NN` y `starting_squads/squad_NN` con nombres cortos (`chaos_hq`); cada tabla trae su `$REF` (`tables\building_table.lua`), que no es un elemento.
- Edificio (ebps): `spawner_ext/squad_table/squad_NN` (squads, con `.rgd` o `.lua`), `research_ext/research_table/research_NN` y `addon_ext/addons/addon_NN`. **Algunas entidades que no son edificios también tienen `addon_ext`** (las torretas del Predator del Caos están en `chaos_predator_new`).
- Requisitos: tablas `required_N` (hasta 11 vistas) en `requirement_ext/requirements` (ebps), `squad_requirement_ext/requirements` (sbps) y `requirements` (investigaciones, addons, armas y habilidades). El tipo es el `$REF` de cada una; `required_none.lua` es una ranura vacía. Cantidades en todo el mod: `required_structure` 1698 (`structure_name`), `required_research` 790 (`research_name`, `research_must_not_be_complete`, `hide_the_button_when_failed`), `global_required_addon` 750 (`global_addon_name`), `required_squad_cap` 283 (`max_squad_cap`), `required_total_pop` 162, `local_required_addon` 140 (`addon_name`, `replace_when_done`), `required_human_player_metamap_game` 136, `local_required_addon_exclusive` 130 (`mutually_exclusive_with`), `required_cap` 104, `required_ownership` 96 (`own_name`, `owned_count`), `required_cumulative_squad_cap` 43, `required_structure_either` 38 (`structure_name_either`/`_or`), `required_structure_ratio` 29, `required_squad` 22 (`squad_name`, `min_count`), `required_mobvalue` 19, `required_health` 10 y `required_research_either` 8. Todos llevan `is_display_requirement`.
- **El juego no mira el `$REF` del requisito: lee los campos que tenga la ranura [confirmado, 2026-12-01].** Un `research_name = 'inquisition_branch_gk'` que quedó en una ranura con `$REF = required_none.lua` (el editor del árbol de entonces solo cambiaba el `$REF`) dio, junto con un `required_structure` a un edificio que no existe, `MOD -- Fatal Data Error loading ResearchPrerequisite - research item 'inquisition_branch_gk' does not exist!`, `Fatal Data Error loading RatioPrerequisite - entity 'inquisition_astra_telepathica_gk' does not exist!`, `Fatal Data Error for squad 'data:attrib\sbps\…\inquisition_squad_dreadnought_venerable.rgd' 'squad_requirement_ext' extension!`, `Failed load for step: 'MOD Data Validation'` y el juego se cerró sin abrir el mod (`Application closed with error code 4`). Por eso quitar un requisito ahora borra sus campos (recetas `quitar`), y el trasplante vacía los requisitos a cosas que el destino no tiene. Pero 3rd Generation trae `ork_squad_kustim_stompa`, que pide `research\ork_waagh_research.lua` (no existe) y no lo produce ningún edificio, y el juego arranca: parece que solo valida lo que está en uso **[verificar]**.
- `is_display_requirement = false`: mientras el requisito no se cumple, el botón **no aparece** (con `true` aparece gris con el requisito en la ayuda) **[probable]**. Lo apoyan los 136 `required_human_player_metamap_game` de 3rd Generation (unidades solo de campaña), todos con `false`, y la primera prueba del Dreadnought Venerable trasplantado (2026-12-01): estaba en la tabla del Librarium y no apareció; le quedaban dos requisitos con `false` (el addon `inquisition_mass_teleporter` y la investigación `inquisition_ultimate_forces`, ambos del Teletransportador de los Caballeros Grises).
- Las referencias a veces vienen solo con el nombre (`structure_name = 'chaos_hq'`, `squad_name = 'chaos_squad_bloodthirster'`) y se resuelven por nombre de archivo.
- `required_squad` con `min_count = 0` (las investigaciones de los demonios mayores del Caos) siempre se cumple. El HQ del Caos y varios edificios tiránidos se piden **a sí mismos** con `required_structure`; Dawn Tool lo trata como condición y no como dependencia **[verificar qué hace el juego]**. Se supone que los constructores levantan todos los edificios de la carpeta de la raza **[verificar]**.
- Hallazgos en 3rd Generation 3.2.5: `addon_necron_hq_3` (Monolito Activo) requiere `chaos_hq` y `tyranids_squad_biovores` requiere `chaos_hq_addon_1`, requisitos de otra raza que parecen copiados; `chaos_renegade_machine_pit` requiere `coming_soon` (desactivado a propósito).

**Color de equipo y `.rtx`** (comprobado con 3rd Generation, 2026-12-01; lo usa `art/teamcolour.py`):
- **`.rtx`:** un `TXTR` en la raíz, igual al de una `.rsh` (`HEAD`, `IMAG/ATTR` y `IMAG/DATA`); los vistos son DXT1 de 512×512. Muchos se llaman `<textura>_default_N.rtx` (3226 en el mod). `<textura>_default_0.rtx` casi no se diferencia de la `.rsh` (diferencia media 0,005 de 1).
- **`.wtp`** (1442 en el mod): `FOLD TPAT` v3 con nombre de patrón (`default`). Dentro: `INFO` (8 B: `uint32` ancho y alto), varias `PTLD` (`uint32` capa, `uint32` tamaño y una máscara de 1 byte por píxel), `IMAG` (`ATTR` código 0, sin comprimir, en **BGRA**) y a veces `PTBD` y `PTBN` (4 `float` cada uno: rectángulo de la insignia y del estandarte). Capas: 0 Primary, 1 Secondary, 2 Trim, 3 Weapons, 4 Eyes y 5 Dirt; la combinación más común tiene las seis (112 de 400). **[confirmado]**
- La `IMAG` es la textura sin color de equipo: fuera de las máscaras coincide con la `.rsh`, y dentro es un gris claro (0,6 a 0,74) que sirve de sombreado.
- `.teamcolour` (398 en el mod, en `art/team_colours/<raza>_race/`): Lua con `UnitCustomization = { Primary = { r, g, b }, Secondary, Trim, Weapons, Eyes }` y `LocalInfo = { associated_race, badge_name, banner_name }`.
- **Fórmula de mezcla sin comprobar:** «gris de la IMAG × color × 2» dentro de cada máscara reproduce la `.rsh` con un error medio de 0,087 con el esquema más parecido. Sirve para ver un esquema, no como copia exacta del juego **[verificar]**.
- `hh_chaos_nightlords_parts_default.wtp` tiene la capa 5 de 512×512 con `INFO` de 256×256 (el único de 1441). El lector la escala y lo anota. `darkeldar_warrior_default.wtp` sigue ilegible (ver los archivos dañados).

**RGD** (comprobado con `weapon\chaos_bolter.rgd`). **Esto corrige la sección 5:**
- Empieza con `Relic Chunky\r\n\x1a\0` y sigue con los campos de versión del chunky. Luego hay un chunk `DATAAEGD` de **versión 1** con descriptor vacío, CRC32 y largo de datos.
- **El hash está confirmado:** es `lookup2` de Bob Jenkins con valor inicial 0. **Corrección (2026-11-29): se aplica al nombre tal cual, respetando mayúsculas.** `$REF` da `0x49d60fae` y `$ref` no. Antes parecía que iba en minúsculas porque todos los nombres probados lo estaban. Hay vectores de prueba con nombres reales de 4 a 44 caracteres en `tests/test_rgd.py`.
- **Datos del chunk `AEGD`:** `uint32` CRC32 del cuerpo, `uint32` largo del cuerpo y el cuerpo, que es la tabla raíz. Los 8645 RGD revisados (5316 del mod más los de `W40kData.sga` y `DXP2Data.sga`) tienen un solo chunk `AEGD`, versión 1 y sin nombre.
- **Tipos observados en todos esos RGD:** `0` float de 32 bits, `2` booleano (1 byte), `3` texto ASCII con `\0`, **`4` texto UTF-16 LE con `\0\0`** (las referencias a `.ucs`, como `$98021`) y `100` tabla. No apareció ningún otro: el entero y la tabla con claves numéricas (quizá `1` y `101`) siguen sin verse **[verificar]**.
- Las claves van ordenadas por hash ascendente y los datos siguen ese mismo orden (2,8 millones de tablas, sin excepción).
- **La alineación no es regular.** Casi siempre los floats y las tablas quedan a 4 bytes del inicio de los datos de su tabla, pero hay 1235 floats y 7283 tablas que no, y huecos raros de hasta 88 bytes antes de algunos textos. Los booleanos y los textos no se alinean. Por eso el escritor copia los bytes originales de cada tabla que no cambió y solo vuelve a armar, con la regla común, las que se modifican. Así la ida y vuelta da exactamente el mismo archivo en los 8645.
- **`$REF` sí aparece**, en las tablas anidadas: guarda la plantilla de la tabla (`tables\ui_info_table.lua`, `type_armour\tp_armour.lua`). En la tabla raíz de `chaos_bolter.rgd` no está.
- **Cobertura del diccionario (2026-12-01, `dawn-tool diccionario`):** 1570 campos distintos en los RGD de 3rd Generation; quedaban 123 sin nombre. Con los nombres aprendidos (palabras de los valores de texto como `squad_cap_ext`, numerados como `modifier_32`…`modifier_45`, el recurso `faith` y combinaciones como `armour_value` o `damage_multiplier`) quedan 80. Los que más aparecen sin nombre: `area_effect/0x7de352c9` (52.760 veces), `…/modifier/0x36550f42` (38.346) y `caster_damage/0xa184fb19` (9.186).
- **Diccionario de nombres:** los `.lua` del juego y del mod solo dan nombre al 16 % de los hashes, porque el juego no trae las fuentes Lua del attrib y el mod trae una sola. Sumando las cadenas ASCII de `darkcrusade.exe` y de las DLL de la raíz del juego (el motor busca los campos por nombre), la cobertura sube a 1443 de 1567 hashes, con un 0,69 % de apariciones sin nombre. `min_damage` y `max_damage` no aparecen en ninguna fuente y se agregan a mano. El diccionario se genera en el equipo del usuario y no se sube al repositorio.
- **Chunky en Dark Crusade = versión 1.1** (comprobado en `.rgd`, `.rsh` y `.whm` sueltos y dentro de `DXP2Data.sga`): tras `Relic Chunky\r\n\x1a\0` vienen `01 00 00 00 01 00 00 00`. Encabezado de chunk: tipo (`FOLD`/`DATA`), 4CC, versión, tamaño, largo del nombre y nombre. Sin campos extra (esos son de la versión 3, de Company of Heroes).
- Estructura real de un `.rsh` (`DOW3G_Assets\Data\art\fx\dehamr.rsh`): `FOLD SHRF` (nombre `Art-FX-dehamr`) → `FOLD TXTR` (`DATA HEAD` 8 B, `FOLD IMAG` → `DATA ATTR` v2 16 B + `DATA DATA` v2 con la imagen) y `FOLD SHDR` (`DATA INFO` 17 B, `DATA CHAN` v3).
- Estructura real de un `.whm` (`art/fx/arrow_attack_01.whm` dentro de `DXP2Data.sga`): `DATA FBIF` y `FOLD RSGM` v3 con `TXTR` y `SHDR` **incrustados** (el nombre del `TXTR` es la ruta de la textura con guiones), y `FOLD MSGR` → `FOLD MSLC` (`DATA DATA` v2 y `DATA BVOL` v2). Un modelo puede traer su textura adentro en vez de pedir un `.rsh` externo; el revisor de rutas tiene que tenerlo en cuenta.
- Los nombres de chunk pueden contener rutas con `/` o `\`. Conservar el nombre tal cual.
- **Barrido completo del mod (2026-11-29):** 33.538 archivos chunky (`.whm`, `.rsh`, `.whe`, `.wtp`, `.rtx`, `.rgd`, `.events`, `.fda`, `.sgb`, `.sgm` y algunos `.bak`/`.tga` mal nombrados) se reescriben idénticos con `formats/chunky.py`. **Solo 7 están dañados de verdad:** cinco `.rtx` de las Sisters (`*_default_6.rtx`, con los encabezados corridos un byte), `darkeldar_warrior_default.wtp` (un chunk de tipo `0000`) y `art\events\chaos\corrosion.events` (un `FOLD` que se sale del archivo). El juego seguramente no los carga o falla en silencio. Una herramienta futura puede listarlos como "archivos dañados". Los `.fda` (sonido) también son chunky.
- **Puede haber bytes sueltos al final del archivo:** `DOW3G_Assets\Data\art\ebps\races\tau\texture_share\tau_wg_build_02.rsh` termina con un byte `0x74` después del último chunk, y el mod funciona igual. El lector los conserva (`ChunkyFile.trailer`) y avisa. Dentro de un `FOLD` no se toleran.
- **Encabezado de chunk exacto** (comprobado byte a byte): `tipo[4]` (`FOLD`/`DATA`), `id[4]`, `uint32 versión`, `uint32 tamaño` (en un `FOLD`, la suma de los hijos con sus encabezados), `uint32 largo del nombre` y el nombre. Si hay nombre, el largo **incluye** el `\0` final (`Art/FX/dehamr\0` → 14); si no hay nombre, el largo es 0 y no hay `\0`. Los hijos ocupan exactamente el tamaño del padre.
- **Un `FOLD` puede tener varios hijos con el mismo id y nombre** (un `SHDR` real tiene seis `DATA CHAN` sin nombre). El árbol es una lista ordenada, no un diccionario por nombre.
- **Malla `RSGM/MSGR/MSLC/DATA` v2 (comprobado en 6831 mallas):** `int32 0`, `byte 1`, `int32` polígonos, `int32 0`, `int32` huesos (cada uno: nombre como `int32` largo + bytes, e `int32` índice), `int32` vértices, `int32` tipo (37 = sin piel, 39 = con pesos). Después: posiciones `3f`; si el tipo es 39, 16 bytes de pesos por vértice; normales `3f`; UV `2f`; `int32 0`; `int32` materiales. Cada material: nombre de la textura (sin extensión), `int32` cantidad de índices, `uint16` × cantidad y 8 bytes **[verificar qué son]**. La suma de índices es 3 × polígonos en todas las mallas. Casi todas terminan con 12 bytes más; 18 traen datos extra. Las piezas atadas a un hueso ya vienen en coordenadas del modelo: el lugarteniente del Caos se ve armado correctamente sin leer el esqueleto.
- **Textura `TXTR/IMAG`:** `ATTR` = `uint32` formato, ancho, alto y cantidad de mips; `DATA` = toda la cadena de mips, el nivel 0 primero. En las 1742 `.rsh` del mod: 1020 con código `11` (DXT5), 667 con `8` (DXT1), 49 con `10` (DXT3) y 6 con `0` (sin comprimir, deducido por el tamaño). Las filas van de arriba abajo y las UV usan `v = 0` arriba (convención de DirectX). **[confirmado]**
- **Revisión de texturas de 3rd Generation (2026-11-29):** 2542 modelos y 5621 texturas, revisados en 21 s. 5028 se encuentran, 497 están incrustadas (`RSGM/TXTR`) y **96 faltan, en 26 modelos**. Casi todas las que faltan las piden modelos de puntos estratégicos (`art/ebps/environment/gameplay/strategic_point*.whm`, `relic.whm`), con texturas de razas que el mod no trae (`blood_angels`, `salamanders`, `dark_angels`, `imperial_fists`, `thousand_sons`). Parecen copiados de otro mod. Ningún modelo pedía la textura con otra extensión.
- Un `.whm` del mod (`chaos_Lieutenant.whm`) no incrusta las texturas: las nombra en chunks `DATA SSHR` v2 dentro de `RSGM`, con la ruta sin extensión como nombre (`art/ebps/races/chaos/texture_share/khorne`). Trae además `DATA SKEL` v5 y `FOLD MSGR` con un `MSLC` por pieza.
- En este RGD no aparece la clave `$REF` en el nivel superior. Los RGD podrían guardar los valores ya resueltos y dejar la herencia solo en los `.lua`. Esto afecta al visor de herencia. **[verificar con más archivos]**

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
- **Comprobado en el juego por el usuario (2026-11-29):** dentro de un módulo, un archivo suelto gana sobre el del `.sga` del mismo módulo cuando tiene la misma ruta; entre módulos se respeta el orden de los módulos. Coincide con el orden que usa el indexador (`resolver.PRIORITY_VERIFIED = True`). **[confirmado]**
- **Orden que usa el indexador:** el mod primero y luego sus requeridos, recorridos en profundidad en el orden de `RequiredMod.N` y sin repetir. Con 3rd Generation da `DOW3G_Data_DC → DOW3G_Assets → DXP2 → W40k`. Dentro de cada módulo van primero los `DataFolder` y después los `ArchiveFile`, cada lista por índice. Resultado con 3rd Generation: 92.804 rutas, 7356 pisadas, índice armado en 7,7 s con 54 MB.
- **Orden de prioridad [confirmado]:** el usuario lo comprobó en el juego el 2026-11-29 (archivo suelto contra el del `.sga` del mismo módulo: gana el suelto) y el 2026-12-01 se jugó con la cadena completa `DawnTool_DOW3G_Data_DC → DOW3G_Data_DC → DOW3G_Assets → DXP2 → W40k`: el parche gana sobre el mod, y el juego aguanta los cinco módulos.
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
| `SIM -- Failed to load blueprint for data:attrib\...rgd!` | Falta el `.rgd` de una entidad (en el log real, un objeto del mapa) | Ver si existe el `.lua` sin compilar o un nombre parecido | [confirmado] |
| `LOCALIZER -- Failed to load file A due to overlapping range with B` | El rango de IDs de A se cruza con el de B y A no se carga | Ver si B ya trae los textos de A; si no, renumerar o juntar | [confirmado] |
| `Error: D3DERR_INVALIDCALL` + líneas `Desc:`/`Code:`/`Call:` | Falla una llamada de Direct3D (en el log real, `LockRect` de una textura) | Revisar texturas; la causa exacta falta comprobarla | [verificar] |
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
- **Comprobado con `DXP2\DXP2Data.sga`** (353,6 MB): versión 2.0, nombre interno `DXP2Data`, una sola unidad virtual `data`, 7644 archivos y 1058 MB descomprimidos. Contiene 2350 `.rgd`, 1811 `.lua`, 1734 `.tga`, 1048 `.dds`, 230 `.events`, 131 `.sgb`, 77 `.ai`, 63 `.whm`, 57 `.teamcolour`, 49 `.scar`, 44 `.whe`, 25 `.ter`, 12 `.nis` y 7 `.race`. Tipos de almacenamiento: 0 = sin comprimir, 16 y 32 = zlib. Cabecera: MD5 del archivo, nombre UTF-16 de 128 bytes, MD5 de la cabecera, tamaño de la cabecera y posición de los datos. **[confirmado]**
- **Distribución exacta de la versión 2** (comprobada con `DXP2Data.sga` y `W40kDataLoc.sga`; la MD5 de cabecera coincide):
  - `_ARCHIVE`, `uint16 2`, `uint16 0`, `MD5 archivo[16]`, `nombre UTF-16 LE[128]`, `MD5 cabecera[16]`, `uint32 tamaño de cabecera`, `uint32 inicio de datos`. La cabecera empieza en el byte 180 y `180 + tamaño de cabecera = inicio de datos`.
  - MD5 de cabecera = `md5(b"DFC9AF62-FC1B-4180-BC27-11CCE87D3EFF" + cabecera)`. MD5 de archivo = `md5(b"E01519D6-2DB7-4640-AF54-0A23319C56C3" + bytes desde el 180 hasta el final)`.
  - Al inicio de la cabecera hay cuatro pares `(uint32 posición, uint16 cantidad)`, con posiciones relativas al inicio de la cabecera: unidades, carpetas, archivos y nombres. La cantidad de nombres es igual a carpetas + archivos.
  - Unidad (138 B): `alias[64]` (`data`), `nombre[64]` (`dxp2data`), `uint16` primera carpeta, última carpeta (exclusiva), primer archivo, último archivo (exclusivo), carpeta raíz.
  - Carpeta (12 B): `uint32` nombre, `uint16` primera subcarpeta, última subcarpeta (exclusiva), primer archivo y último archivo (exclusivo). El nombre es la **ruta completa con `\`** (`art\fx`); la raíz se llama `''`.
  - Archivo (20 B): `uint32` nombre (solo el nombre, sin carpeta), almacenamiento (`0` sin comprimir, `16` y `32` zlib), posición relativa al inicio de datos, tamaño guardado y tamaño descomprimido.
  - Nombres: ASCII terminado en `\0`, con posiciones relativas al inicio de la tabla de nombres.
  - **Antes de los datos de cada archivo hay 264 bytes:** nombre[256] (relleno con `\0`), `uint32` fecha de modificación Unix y `uint32` **CRC32 de los datos descomprimidos** (300 de 300 coinciden). La posición del archivo apunta después de ese bloque. El orden de los datos no sigue el del índice.
- **Orden del índice (comprobado al rehacer `W40kData.sga` con `formats/sga_writer.py`, 2026-12-01; el índice sale idéntico byte a byte salvo el tipo de compresión):** las tablas van seguidas (índice de 24 B, unidad, carpetas, archivos, nombres). Las carpetas se recorren en profundidad y en orden alfabético: al visitar una se reserva el bloque contiguo de sus subcarpetas y se le asignan sus archivos (también en orden alfabético), y después se visita cada subcarpeta; una carpeta sin subcarpetas tiene el rango vacío donde empezarían. En la tabla de nombres van primero los de carpeta, en ese orden, y luego los de archivo. El nombre de la unidad es el del archivo en minúsculas (`dxp2data`). El preámbulo de cada archivo guarda solo el nombre del archivo, sin carpeta.
- **Compresión:** el juego usa `32` en casi todo lo de menos de 4 KB y `16` en lo más grande, pero no siempre (hay `.dds` grandes con `32` y archivos chicos sin comprimir). Los dos son zlib y Dawn Tool escribe 32 bajo 4 KB, 16 sobre eso y 0 si comprimir no ahorra. El juego lee un SGA escrito por Dawn Tool: el usuario probó el paquete de 3rd Generation con «Probar el paquete en el juego» y todo funcionó (2026-12-01) **[confirmado]**.
- SGA del juego y tamaños: `DXP2Data-Music.sga` 746 MB, `DXP2\Locale\Spanish\DXP2Data-Sound-Speech.sga` 464 MB, `DXP2Data.sga` 354 MB, `DXP2Data-SharedTextures-Full.sga` 340 MB, `W40kData-Sound-Speech.sga` 310 MB, `W40kData-SharedTextures-Full.sga` 258 MB; los `-Whm-*` entre 36 y 126 MB; `W40kData.sga` 32 MB; `Engine\Engine.sga` 84 MB. `DXP2DataLoc.sga`, `DXP2DataKeys.sga` y `W40kDataKeys.sga` están casi vacíos. Hay los tres niveles `Whm-High/Medium/Low` y `Sound-Full/Med/Low`, pero solo `SharedTextures-Full`.

### Relic Chunky
- Contenedor común de muchos formatos: RGD, WHM, RSH, RTX, WTP y mapas. **[confirmado]**
- Hay varias versiones del formato chunky. Un chunk de datos puede llevar campos extra según la versión. **Leer el número de versión y no asumir uno.** **[confirmado]**
- Al escribir, recalcular tamaños y checksums de cada chunk.

### RGD (attrib compilado)
- Es un chunky con uno o más chunks `DATAAEGD`. Cada chunk trae un descriptor de texto, un CRC32 de los datos, el largo de los datos y los datos. En la versión 3 de chunky hay dos campos desconocidos adicionales. **[confirmado]**
- Tabla binaria: un `uint32` con la cantidad de claves y luego descriptores de 12 bytes (hash, tipo, offset), seguidos de la sección de datos. Las tablas anidadas tienen la misma estructura. **[confirmado]**
- Tipos: `0x00` sin dato, `0x01` booleano (1 byte), `0x02` float de 32 bits, `0x03` entero sin signo de 32 bits, `0x04` texto ASCII terminado en cero, `0x05` texto UTF-16 LE terminado en cero, `0x06` tabla, `0x65` tabla con claves numéricas. Los valores se alinean a su tamaño natural. **[confirmado]**
- **Los nombres de las claves no se guardan, solo un hash** (`lookup2` de Bob Jenkins, valor inicial 0, nombre en minúsculas; ver sección 0). **[confirmado]**
- **Atención:** la tabla de tipos de abajo viene de documentación general de Mod Studio. En Dark Crusade los códigos observados son otros (ver sección 0). Usar los de la sección 0.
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

### Dependencias de una unidad (2026-12-01, `transplant/deps.py`)

Inventario de los campos de texto de `sbps`, `ebps`, `weapon`, `abilities`, `research` y `addons` de 3rd Generation. Formas de referencia **[confirmado]**:

- **A otro RGD:** `'weapon\chaos_bolter.lua'` o `.rgd` → `attrib/weapon/chaos_bolter.rgd` (armas de los hardpoints, `ability_NN`, `squad_loadout_ext/trooper_base/type`, `leader/type`, `idle_formation`, `spawn_on_death`, `spawned_entity_name`…). Por nombre solo, sin carpeta: `fired_projectile`, `projectile_name` (ebps de proyectiles), `child_ability_name`, `referenced_weapon_name`, `spawned_entity`/`spawned_squad`, `spawn_slot_X_entity`/`_squad`, `squad_replacement_name`.
- **Plantillas:** los `$REF` anidados (`ebpextensions\…`, `sbpextensions\…`, `tables\…`, `requirements\…`) son plantillas del motor, no dependencias.
- **Requisitos:** todo lo que está bajo una tabla `requirements` (`structure_name`, `research_name`, `global_addon_name`… con ruta o con nombre solo, como `'chaos_bloodthirster_research'`).
- **Modelo:** `animator = 'Races/Chaos/Troops/hh_chaos_space_marine'` → `art/ebps/…/hh_chaos_space_marine.whm`, `.whe` y `.lua`, todos con el mismo nombre. Las texturas externas salen del `.whm` (`SSHR`).
- **Iconos:** `icon_name = 'chaos_icons/havocs_icon'` → `art/ui/ingame/chaos_icons/havocs_icon.tga`, más las variantes por arma `havocs_icon__chaos_flamer.tga` y la versión gris en `art/ui/ingame_disabled/` con la misma ruta, que usa el botón cuando no se puede pulsar. **[confirmado]** Sin la versión gris, el botón se ve como un cuadro morado: el Venerable trasplantado sin `ingame_disabled` mostró cuadros morados en los botones de armas tras cambiar una, y dejaron de salir al agregar los íconos grises (2026-12-01).
- **Sonido:** cada carpeta `Data\sound` de un módulo necesita `_default.rat` y `_default.fda` en su raíz, y cada subcarpeta suele tener su `_default.rat`. **[confirmado]** Sin ellos el log anota «SOUND -- missing root default files for file Data:Sound» y cada sonido suena como un pitido: pasó con las voces del Venerable trasplantado al parche, y se arregló al agregar los `_default` (2026-12-01).
- **Botón en el menú de un edificio:** `ui_ext/ui_index_hint` de la entidad (squads) o `ui_index_hint` de la investigación o el addon. En 3rd Generation llega a 12 y nunca pasa de ahí. Muchos edificios repiten números entre alternativas que no se ven a la vez (regimientos de la Guardia, variantes de Eldar). **[probable]** Con dos visibles a la vez en la misma posición se ve uno solo: el Thunderhawk, con el botón 1 de las Tropas de Choque, no apareció en `inquisition_watch`.
- **Unidades que no son jugables:** algunos squads son piezas de escenas o de scripts. Su entidad no se mueve (`moving_ext/speed_max` 0), no tiene `combat_ext` ni `squad_hold_ext`, y nada del mod los produce. En 3rd Generation son 7 de 608 (Thunderhawks, Valkyries, `npc_squad_dummy`). **[probable]** Crear uno de estos desde un edificio cerró el juego sin dejar nada en el log (el Thunderhawk de la Inquisición, 2026-12-01). «Árbol» avisa antes de agregar uno.
- **Edificio que no puede sacar la unidad:** algunos edificios traen `deep_strike_ext` (`is_deepstrike`, `pathfind_size`): lo que producen aparece por teletransporte cerca, en vez de salir por la puerta. **[probable]** Una unidad que en su mod sale de un edificio así puede no salir de uno sin teletransporte: el edificio hace la animación, la unidad no aparece y la cola de producción se bloquea. Pasó con el Venerable de Inquisition. En su mod sale de `inquisition_astra_telepathica_gk`, que tiene `deep_strike_ext`. En 3rd Generation se agregó a `inquisition_librarium`, que no lo tiene. Además, la entidad trae `type_ext/summon_teleport_destination` y un evento de teletransporte en `spawn_ext`. Los otros Dreadnoughts de los Caballeros Grises salen de `inquisition_grey_knights_teleporter`, que tiene `deep_strike_ext`. Falta comprobar que moverlo ahí lo arregla.
- **Eventos:** `event_name`, `death_event`, `trooper_event`, los tipos de suelo (`dirtsand`, `grass`, `rock`, `water`) y otros → `art/events/<valor>.events`; a veces con `data:` y la extensión. Dentro del `.events` (chunky), `'unit_flame_fx\chaos_flamer_hit_combo'` → `art/fx/….lua`, y rutas de sonido `races\chaos\…` → `sound/….rat` o `.con`. El `.whe` también nombra efectos con carpeta.
- **Voces:** `speech_directory = 'Speech/Races/Chaos_Marines/Aspiring'` → la carpeta `sound/speech/…`. Muchas no están en el índice: las voces del idioma vienen en `Locale\<idioma>\…-Sound-Speech.sga`, y hay valores relativos (`'ability/frag_grenades'`).
- **Textos:** `'$90104'` (y `'$0'`, que es vacío).

Resultados: el escuadrón de marines del Caos de 3rd Generation junta 382 archivos (25 RGD, 9 de modelo, 23 texturas, 16 iconos, 50 eventos, 105 efectos, 154 sonidos) y 71 textos en 0,7 s; el templo del Caos, con todo lo que produce, 1812 archivos en 4,7 s. **Inquisition Daemonhunt → 3rd Generation, Dreadknight:** 252 archivos; faltan 97 (13,4 MB), 8 chocan (`formations/block.rgd` y las texturas compartidas `gk_*.rsh`, que 3rd Generation tiene en otra versión), 52 iguales y 95 del juego. Los 15 textos que «chocan» son la traducción al español del mismo texto (3rd Generation trae textos de Inquisition traducidos). El Dreadknight de Inquisition nombra 10 eventos de Dark Eldar y Sisters que el mod no trae (vienen de los mods que requiere).

---

## 7. Licencias de las fuentes

| Fuente | Licencia | Uso permitido en Dawn Tool |
|---|---|---|
| MAK-Relic-Tool (Python: SGA v2, chunky, UCS) | GPL-3.0 | Permitido como dependencia (ver decisión abajo). Tras probarlo, solo se usa como **referencia en los tests** (ver "Prueba de MAK-Relic-Tool") |
| `blender_dow` (WHM, RSH) | GPL-3.0 | Igual que arriba |
| Corsix's Mod Studio | La documentación se publica bajo GPL; la licencia del programa no queda clara en su sitio | Leer la documentación. No copiar código |
| `jbelford/CorsixsModStudio` (docs de formatos) | No indicada en las páginas consultadas | Leer la documentación. Revisar la licencia antes de usar cualquier otra cosa |
| open-compote (`SGA-V2.md`) | No revisada | Leer la documentación |

**Decisión (2026-11-28):** Dawn Tool es GPL-3.0-or-later y de uso personal. Se pueden usar como dependencias las bibliotecas GPL-3.0 de MAK-Relic-Tool (SGA v2, chunky, UCS) y adaptar código GPL-3.0 indicando su origen. MAK-Relic-Tool no cubre RGD ni la decodificación de WHM, así que esas partes se escriben igual. Antes de depender de una biblioteca, comprobar con los archivos reales de Dark Crusade que funcione (por ejemplo, abrir `DXP2Data.sga` completo).

### Prueba de MAK-Relic-Tool con archivos reales (2026-11-28)

Versiones: `relic-tool-sga-v2` 1.0.0, `relic-tool-chunky` 1.0.0 (trae solo `chunky-v1`), `relic-tool-ucs` 1.0.0, en Python 3.12.10.

- **Instalación:** las tres instalan, pero SGA y chunky **no importan** con setuptools actual: dependen de `fs` 2.4.16, que usa `pkg_resources`, ya retirado de setuptools 81. Funcionan fijando `setuptools<81`, con un aviso de que `pkg_resources` desaparece.
- **SGA v2:** abre `DXP2Data.sga` completo y bien (7644 archivos, 5,6 s). Pero descomprime **todo** a memoria al abrir: 1,1 GB de RAM para ese archivo. Con `DXP2Data-Music.sga` y el resto serían varios GB. No sirve para el indexador; sí como referencia en los tests.
- **Chunky v1.1:** lee bien `.rgd`, `.rsh` y `.whm` (árbol, versiones y tamaños correctos). **La escritura está rota:** `ChunkHeaderSerializer.pack` pasa los argumentos en el orden equivocado y falla (`argument for 's' must be a bytes object`). Además cambia los nombres con `/` o `\` por `-` y **pierde chunks**: de los seis `DATA CHAN` de un `SHDR` real solo deja uno, porque guarda el árbol por nombre. Sirve solo como referencia de lectura en los tests.
- **UCS:** lee los seis `.ucs` probados, pero **pierde datos**: recorta los espacios al inicio de 586 de 4480 textos de `DOW3G.ucs`, y al escribir usa LF en vez de CRLF. La ida y vuelta no da el mismo archivo (479.774 contra 481.746 bytes). No sirve.

**Conclusión:** ninguna se usa en tiempo de ejecución. SGA, chunky y UCS se escriben en código propio; las de SGA y chunky quedan como dependencias opcionales de desarrollo, para comparar resultados en tests locales.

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
