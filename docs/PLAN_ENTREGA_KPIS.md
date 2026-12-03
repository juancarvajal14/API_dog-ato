# DOG-ATO · Plan de la entrega de KPIs (MongoDB + ETL + Dashboard)

> Creado el 2026-11-20 a partir de una auditoría completa de los dos repositorios y de la BD viva.
> Estado: **propuesta de trabajo**. Los KPIs (`KPIs_DOG-ATO.xlsx`) aún no los valida el profesor y el tercer rol no está definido.
> Se trabaja con los roles existentes (Administrador y Veterinario). El diseño deja listo el terreno para agregar el tercer rol.

## 1. Qué exige la entrega
| # | Entregable | Estado hoy |
|---|---|---|
| E1 | Libro de KPIs por rol (rol, descripción, KPI, fuentes, meta, periodo, fórmula) | Hecho en borrador: 19 KPIs (11 Administrador, 8 Veterinario). Hay 7 que corregir (sección 3) |
| E2 | Un tercer rol, distinto de Administrador y Veterinario, con sus propios KPIs | Propuesta previa: **Recepcionista** (`Propuesta_Nuevo_Rol_DOG-ATO.docx`). Falta que la valide el profesor |
| E3 | El proceso ETL de cada KPI y su resultado, con los datos sacados de MongoDB | No existe |
| E4 | MongoDB como almacén de los datos de análisis | No está instalado en ninguna máquina |
| E5 | Módulo Dashboard en la plataforma con todos los KPIs (porcentajes, metas, mediciones) | No existe |

## 2. Arquitectura propuesta
```
PostgreSQL (dogato) ──────────────┐                         ┌─> API  GET /dashboard/...  ─> Frontend: módulo «Dashboard de indicadores»
Redis bitácora (Stream            ├─> ETL (Python, 1 módulo ─┤
  bitacora:login + SET actividad) ┘    por KPI)  ─> MongoDB ─┘
                                       E → T → C   dogato_analitica
```
- **PostgreSQL** sigue siendo la fuente de verdad del negocio. **Redis** solo maneja el login. **MongoDB** guarda lo analítico: eventos y resultados de los KPIs. El dashboard lee **solo de MongoDB**.
- Base de datos `dogato_analitica`, con estas colecciones:
  | Colección | Contenido | Quién escribe |
  |---|---|---|
  | `kpi_catalogo` | Definición de cada KPI (código `ADM-01`, nombre, rol, fórmula, meta y su operador, periodo, fuentes y versión) | Semilla, sacada del xlsx |
  | `kpi_resultados` | Un documento por KPI × periodo × ámbito (clínica o `id_veterinario`): valor, numerador, denominador, meta, cumple, fecha de cálculo y `id_ejecucion` | ETL (upsert) |
  | `eventos_login` | Copia permanente del Stream de Redis `dogato:bitacora:login` (el API escribe en Redis desde el 2026-11-20; el Stream tiene un tope de ~100 000 entradas) | ETL |
  | `actividad_diaria` | Copia de los SET `dogato:actividad:{día}` (duran 40 días en Redis) | ETL |
  | `etl_ejecuciones` | Bitácora: inicio, fin, KPIs procesados, filas extraídas y errores (sirve de evidencia para la entrega) | ETL |
- **ETL**: un módulo por KPI (`etl/kpis/adm_01_usuarios_conectados.py`, …) con la misma interfaz `extraer() → transformar() → cargar()`. El orquestador es `python -m etl.run --periodo 2026-11 [--kpi ADM-07]`. Se puede ejecutar a mano, con el Programador de tareas de Windows, o con el botón «Actualizar» del dashboard (`POST /dashboard/actualizar`, solo para el administrador).
- **Módulo en la BD** (el menú vive en la BD, como pide el profesor): carpeta `ANALITICA` y opción `ANA_DASHBOARD`, ruta `/analitica/dashboard`. Se crean con INSERT en el DDL, con permiso LEER para los dos perfiles. El API filtra por rol: el administrador ve los KPIs de la clínica y los de administración; el veterinario ve solo los suyos (`id_veterinario` se obtiene de la sesión).
- **Preparado para el tercer rol**: `kpi_catalogo.rol` determina qué ve cada perfil. Para agregar el Recepcionista basta con INSERTs de rol, perfil y permisos, sus módulos ETL y sus entradas en el catálogo. El dashboard no cambia.

## 3. Validación de los KPIs (contra el código y la BD real)
Se ejecutaron las 17 consultas SQL del libro sobre `dogato`. Todas corren sin error. Los 2 KPIs de Redis se revisaron contra `services/auth_service.py`.

> ✅ **Resuelto en `KPIs_DOG-ATO_v2.xlsx` (2026-11-20; está en Descargas, junto al original).** Se corrigieron las 7 consultas de la tabla y se parametrizó el periodo de todas como `[:inicio, :fin)`. Las 19 consultas se ejecutaron con parámetros reales: las de PostgreSQL contra `dogato` y `dogato_test`, y las 2 de Redis contra la bitácora real. No hubo errores. El detalle de cada cambio está en la hoja «Control de cambios». No hizo falta descartar ningún KPI.

| KPI | Veredicto | Problema | Corrección |
|---|---|---|---|
| ADM Usuarios conectados | ⚠️ | Cuenta las claves `usuario_sesiones:*`. Ese SET no renueva su TTL con la sesión deslizante, y `invalidar_todas` no lo limpia, así que el conteo se desvía. Además Redis solo da una foto del momento, no un histórico diario | Contar `id_usuario` distintos a partir de `sesion:*`, con un snapshot cada 15 min en `snapshots_sesiones`. KPI diario = máximo de usuarios concurrentes / usuarios activos |
| ADM Cuentas bloqueadas | ❌ como está | `intentos:*` dura 15 min y se borra al entrar bien, así que no se puede medir un mes desde Redis. También cuenta correos que no existen (el API registra el fallo con cualquier email), y el resultado puede pasar de 100 % | Que el API escriba en `eventos_login` y el ETL cuente los bloqueos del mes de usuarios que **sí existen** |
| ADM Equilibrio de carga | ⚠️ | El CTE parte de `cita`, así que un veterinario activo sin citas no entra al cálculo y la dispersión sale menor de lo real (hoy el veterinario 3 tiene 0 citas) | Partir de `veterinario` activo con `LEFT JOIN cita` |
| VET Cumplimiento de la agenda diaria | ⚠️ | Cuenta también las citas que faltan del día, así que penaliza a mitad de jornada. No es coherente con el KPI global, que excluye el futuro | Agregar `AND c.fecha_hora < now()`, o calcularlo al cierre del día (ETL nocturno) |
| VET Tasa de seguimiento | ⚠️ | La cita de control cuenta aunque esté **cancelada**. Las citas de los últimos 30 días todavía no completan su ventana y bajan el valor | Excluir las canceladas y tomar como base solo las citas completadas hasta `now() - 30 días` |
| VET Oportunidad del registro | ⚠️ menor | Nada impide completar una cita antes de su hora. Esas diferencias negativas cuentan como «a tiempo» | Exigir `fecha_registro >= fecha_hora` en el numerador, o reportarlas aparte |
| VET Completitud del historial | ⚠️ menor | El API ya exige el diagnóstico (un texto vacío da 422), así que en la práctica solo mide el tratamiento | Aclararlo en la descripción, o medir solo el tratamiento |
| Los otros 12 | ✅ | — | — |

Observaciones generales:
- Los datos demo son de ago–sep 2026. Con la fecha de hoy, los KPIs mensuales dan `NULL` (no hay citas en noviembre). Para el dashboard hace falta un **histórico demo** (sección 5, sprint 2).
- Algunos KPIs dan trivialmente 100 % o 0 con los datos demo (vigencia, cobertura, perfiles sin usuarios). Son válidos, pero conviene que el histórico demo los mueva.
- El criterio «1. Medible hoy» de la hoja Guía no es cierto para los 2 KPIs de Redis mientras no exista `eventos_login`.

## 4. Correcciones previas (deuda que afecta a la entrega)
1. ✅ **Bug de sesiones (seguridad)**, corregido el 2026-11-20: `obtener_sesion` renovaba el TTL de `dogato:sesion:{token}`, pero no el de `dogato:usuario_sesiones:{id}`. Si un usuario usaba la plataforma más de 8 h desde su login, el SET vencía, y desactivarlo o cambiarle permisos **ya no cerraba su sesión**. Ahora el SET se renueva (y se vuelve a crear si venció) en cada petición, e `invalidar_todas` lo limpia. Las pruebas `tests/test_bitacora.py` reproducen el escenario: fallan con el código anterior y pasan con el nuevo.
2. La BD viva ya no es igual al script: Diego Salazar (sembrado como **inactivo**) está activo, y la fila de Andrés se modificó después de la siembra. Antes de la demo, volver a ejecutar `db/DDL.sql` o el script de histórico demo.
3. ✅ Limpieza de BD (2026-11-20): se borraron `bd_dog-ato` (esquema v1, vacía) y `dogato_kpi` (copia de trabajo de la sesión anterior). Se verificó antes que nada las usaba. Siguen pendientes los worktrees `.claude/worktrees/veterinary-platform-kpis-analysis-*`; antes de borrar el del API hay que rescatar `entregables/Propuesta_Nuevo_Rol_DOG-ATO.docx`.
4. ✅ Pruebas aisladas: `DDL.sql` acepta `-v bd=dogato_test` y las pruebas usan el prefijo `dogato_test:` en Redis (`tests/conftest.py`). Hay 56 pruebas, todas verdes.
5. WSL se apaga cuando se cierra la ventana de Ubuntu, y Redis (y MongoDB, si va en WSL) se apaga con él. Hay que dejar Ubuntu abierto durante las pruebas y la demo.
6. Frontend: el commit «CRUD completo (editar - eliminar)» de un compañero se descartó en el merge del 2026-10-04. Sigue pendiente la edición de propietarios y mascotas desde la interfaz (el API ya tiene PUT).

## 5. Plan por sprints
| Sprint | Objetivo | Tareas | Criterio de terminado |
|---|---|---|---|
| 0 · Correcciones ✅ (falta el commit) | Partir de una base sana | ✅ bug de sesiones con su prueba · ✅ bitácora de login en Redis · ✅ xlsx v2 · ✅ limpieza de BD · ✅ pruebas aisladas · ⏳ worktrees · ⏳ commit | 56 pruebas verdes; xlsx v2 |
| 1 · MongoDB ✅ | Almacén analítico | ✅ MongoDB 9.0.8 + mongosh en WSL (Ubuntu 26.04) con autenticación (`admin`, `dogato_api`) · ✅ `MONGO_URL` · ✅ `core/mongo_client.py` · ✅ 5 colecciones con validadores e índices (`etl/esquema.py`) · ✅ catálogo de 19 KPIs (`etl/catalogo.py`, `python -m etl.inicializar`) · ✅ `/health` con mongo · guía `docs/MONGO_WSL.md` | `mongosh` muestra las colecciones y el catálogo |
| 2 · ETL ✅ | Un proceso por KPI | ✅ `etl/kpis.py` (extracción y transformación de los 19 KPIs) · ✅ `etl/run.py` (orquestador, bitácora en `etl_ejecuciones`, upsert en `kpi_resultados`) · ✅ `etl/redis_a_mongo.py` · ✅ `db/historico_demo.py` (6 meses: 320 propietarios, 540 mascotas, ~2 700 citas, bitácora de accesos marcada `demo: true`) · ✅ `tests/test_etl.py` · ✅ verificación cruzada: las 288 comparaciones contra el SQL del xlsx v2 coinciden · ✅ `scripts/iniciar_servicios.ps1` | 956 resultados en ~1 s; 63 pruebas verdes |
| 3 · API dashboard ✅ | Exponer los resultados | ✅ Módulo `ANALITICA/ANA_DASHBOARD` en el DDL (LEER para los dos perfiles, ACTUALIZAR solo el administrador) y aplicado en `dogato` sin recrearla · ✅ `routers/dashboard.py`: `GET /dashboard/resumen`, `GET /dashboard/kpis`, `GET /dashboard/kpis/{codigo}/serie`, `GET /dashboard/kpis/{codigo}/comparativo`, `GET /dashboard/ejecuciones`, `POST /dashboard/actualizar` · ✅ alcance por rol: cada usuario ve los KPIs de sus roles (`kpi_catalogo.rol`); quien puede leer el directorio de veterinarios ve a todos, el resto solo lo suyo · ✅ MongoDB caído responde 503 · ✅ `tests/test_dashboard.py` · ✅ paso 7 de `scripts/e2e_flujo.py` | 70 pruebas verdes; prueba de punta a punta sin fallos |
| 4 · Frontend dashboard ✅ | Módulo visible | ✅ `features/dashboard/` (APP_dog-ato): porcentaje de KPIs en meta, tarjetas con valor, meta, medidor, estado con ícono y variación frente al periodo anterior · ✅ detalle con gráfica de evolución (tooltip, teclado) o tabla, fórmula y fuentes · ✅ comparativo entre veterinarios para el administrador · ✅ filtro por veterinario y botón «Actualizar KPIs» · ✅ `ANA_DASHBOARD` en `config/modulos.jsx` · gráficas en SVG propio, sin librerías nuevas · ✅ recorrido en Edge sin pantalla con las dos cuentas, sin errores de consola | Capturas del administrador y del veterinario; prueba de punta a punta sin fallos |
| 5 · Documento de entrega ✅ | Evidencia | ✅ `Entrega_KPIs_ETL_MongoDB_DOG-ATO.docx` y `.pdf` (Descargas, 37 páginas): arquitectura, MongoDB, proceso ETL y una ficha por KPI con fuente, extracción, transformación, carga y resultado real · ✅ `COMANDOS_MONGO_DOGATO.md` para que cada integrante muestre la instalación y ejecute comandos · ✅ `KPIs_DOG-ATO_final.xlsx` (v2 + hoja «ETL y resultados»; la columna Cumple se calcula con fórmula y coincide con MongoDB) | Documento listo para el profesor; prueba de punta a punta sin fallos |
| 6 · KPIs en vivo ✅ | Cálculos siempre al día | ✅ Sección «KPIs EN VIVO» en `db/DDL.sql`: triggers `trg_kpi_*` en las 12 tablas que usan los KPIs (`pg_notify('dogato_kpi', tabla)`), historial de activación `usuario_estado` (trigger `trg_usuario_estado`) y `fn_usuarios_activos_en(momento)` · ✅ `etl/en_vivo.py`: el API escucha el canal, agrupa los avisos y recalcula solo los KPIs afectados; la bitácora de Redis avisa los primeros accesos del día y los bloqueos · ✅ ADM-01, ADM-02 y ADM-09 con historia real (cada periodo cuenta a quienes estaban activos en esa fecha) · ✅ el dashboard se refresca solo cada 5 s · ✅ MongoDB Compass · ✅ `tests/test_en_vivo.py` y `scripts/e2e_flujo.py` sin ETL manual · ✅ auditoría de 25 pasos (crear, editar y eliminar por API y por SQL) | 74 pruebas verdes; recálculo en 0,4 a 3,7 s; punta a punta sin fallos |
| R · Tercer rol (cuando se apruebe) | Rol con KPIs propios | Módulo genérico de usuarios (CONTEXT §7b) · separar el permiso de «completar cita» del de «cancelar» · INSERT de rol, perfil y permisos · sus KPIs: catálogo y módulos ETL | Aparecen en el dashboard sin cambiar la interfaz |

## 6. Decisiones abiertas
1. ~~¿MongoDB en Windows o en WSL?~~ Decidido: **en WSL, junto a Redis**. Si se complica, se pasa al instalador de Windows. Falta confirmar si el profesor espera una instalación por integrante, como con Redis.
2. ¿Cuándo se ejecuta el ETL? Manual con botón, programado o ambos. Propuesta: ambos.
3. ¿El tercer rol es Recepcionista? Hay que validarlo con el profesor junto con los KPIs.
4. ¿El histórico demo va en un script aparte (propuesta) o dentro de `DDL.sql`?
