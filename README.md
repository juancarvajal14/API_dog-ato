# DOG-ATO · API

API REST (FastAPI + SQLAlchemy) de la plataforma de gestión veterinaria DOG-ATO. PostgreSQL guarda los datos y la seguridad
(menú, roles, perfiles y permisos); Redis maneja el login (sesiones, intentos fallidos y caché de credenciales) y la bitácora de
accesos; MongoDB guarda los resultados de los KPIs que calcula el ETL y que muestra el Dashboard de KPIs.

> **¿Eres compañero?** Si ya tenías el proyecto de la primera entrega, sigue [`ACTUALIZACION_COMPANEROS.md`](ACTUALIZACION_COMPANEROS.md)
> (revisa lo que tienes y agrega lo que falta; trae un prompt para que lo haga una IA contigo). Si empiezas de cero,
> [`INSTALACION_COMPANEROS.md`](INSTALACION_COMPANEROS.md).
>
> Contexto completo del proyecto: [`CONTEXT.md`](CONTEXT.md) · Plan por fases: [`docs/PLAN_FASES.md`](docs/PLAN_FASES.md) ·
> Entrega de KPIs: [`docs/PLAN_ENTREGA_KPIS.md`](docs/PLAN_ENTREGA_KPIS.md) ·
> Demostración de la rúbrica: [`docs/DEMO_RUBRICA.md`](docs/DEMO_RUBRICA.md) · Redis en WSL: [`docs/REDIS_WSL.md`](docs/REDIS_WSL.md) ·
> MongoDB en WSL: [`docs/MONGO_WSL.md`](docs/MONGO_WSL.md) · Comandos de MongoDB: [`docs/COMANDOS_MONGO_DOGATO.md`](docs/COMANDOS_MONGO_DOGATO.md) ·
> Despliegue: [`docs/DESPLIEGUE.md`](docs/DESPLIEGUE.md)

## Requisitos
PostgreSQL 13+ · Redis y MongoDB 9.0 (nativos en WSL/Ubuntu, ver `docs/REDIS_WSL.md` y `docs/MONGO_WSL.md`) · Python 3.12+ · Node 20+ (frontend).

## Puesta en marcha (desarrollo)
1. **Base de datos** (borra y recrea `dogato` con datos demo; solo desarrollo):
   ```powershell
   & "C:\Program Files\PostgreSQL\18\bin\psql.exe" -U postgres -f db\DDL.sql
   ```
2. **Redis y MongoDB** (en Ubuntu/WSL): `sudo service redis-server start` y `sudo systemctl start mongod`
3. **Variables:** copiar `.env.example` a `.env` y completar `DATABASE_URL`, `REDIS_PASSWORD` y `MONGO_URL`. La primera vez: `.\venv\Scripts\python -m etl.inicializar` (ver `docs/MONGO_WSL.md`).
4. **API:**
   ```powershell
   python -m venv venv
   .\venv\Scripts\python -m pip install -r requirements.txt
   .\venv\Scripts\python -m uvicorn main:app --reload
   ```
   Documentación interactiva: http://localhost:8000/docs · Estado: http://localhost:8000/health
5. **Frontend:** ver el README de `APP_dog-ato` (`npm install`, `.env.local`, `npm run dev`).

Ya instalado todo, el día a día es un solo comando: deja WSL encendido, verifica PostgreSQL, Redis y MongoDB y abre el API y el frontend en ventanas minimizadas (`-SoloServicios` para no abrirlos):
```powershell
powershell -ExecutionPolicy Bypass -File scripts\iniciar_servicios.ps1
```

## Analítica (KPIs)
```powershell
.\venv\Scripts\python -m db.historico_demo     # una vez: seis meses de operación de demostración
.\venv\Scripts\python -m etl.run               # ETL de los 19 KPIs, desde hace seis meses hasta hoy
.\venv\Scripts\python -m etl.run --desde 2026-08-01 --hasta 2026-09-30 --kpi ADM-07 VET-02
```
El dashboard (`/dashboard/*`) lee solo de MongoDB: cada usuario ve los KPIs de su rol y el veterinario solo los suyos. El administrador puede recalcularlos desde la plataforma (`POST /dashboard/actualizar`).

**KPIs en vivo.** No hace falta correr el ETL después de cada cambio. Los triggers de la sección «KPIs EN VIVO» de `db/DDL.sql`
avisan a la API (canal `dogato_kpi` de PostgreSQL) cada vez que se crea, edita o borra un dato que usa algún KPI, desde la
plataforma o directamente en la base; la bitácora de Redis avisa cuando alguien se conecta por primera vez en el día o se
bloquea una cuenta. La API recalcula solo los KPIs afectados en uno o dos segundos (`etl/en_vivo.py`) y el dashboard se
refresca solo cada 5 s. Al iniciar, la API instala esos triggers si faltan y recalcula todo. Para que cada periodo cuente a
los usuarios que estaban activos en esa fecha, `usuario_estado` guarda el historial de activación de cada usuario (lo llena
un trigger) y `fn_usuarios_activos_en(momento)` lo consulta. Cada recálculo queda en `etl_ejecuciones` con `origen: en_vivo`
y el motivo (la tabla que cambió). Se puede apagar con `KPI_EN_VIVO=false` en el `.env`.

Para ver MongoDB con interfaz gráfica: MongoDB Compass (ver `docs/MONGO_WSL.md`, sección 5).

El ETL copia la bitácora de Redis a MongoDB, calcula cada KPI por periodo (y por veterinario cuando aplica) y deja el resultado en `kpi_resultados`, con numerador, denominador, meta y si cumple. Cada ejecución queda registrada en `etl_ejecuciones`. Repetirlo no duplica resultados.

## Cuentas de desarrollo (las crea el script)
| Correo | Contraseña | Perfil |
|---|---|---|
| admin@veterinaria.com | `Admin12345*` | Administrador del sistema |
| andres.gomez@dogato.com | `Vet12345*` | Médico veterinario |
| laura.martinez@dogato.com | `Vet12345*` | Médico veterinario |
| diego.salazar@dogato.com | `Vet12345*` | Médico veterinario (inactivo) |

## Pruebas
```powershell
.\venv\Scripts\python -m pip install -r requirements-dev.txt
# BD de pruebas aislada (no toca "dogato"):
& "C:\Program Files\PostgreSQL\18\bin\psql.exe" -U postgres -v bd=dogato_test -f db/DDL.sql
$env:DATABASE_URL = "postgresql+psycopg://postgres:<clave>@localhost:5432/dogato_test"
.\venv\Scripts\python -m pytest tests -q
```
Son pruebas de integración: necesitan Postgres con la BD demo, Redis y MongoDB encendidos. Los datos que crean se borran al terminar
(prefijo `T9`), pero conviene correrlas sobre `dogato_test` como arriba para no alterar la BD de trabajo. En Redis usan el
prefijo `dogato_test:` (`tests/conftest.py`), así no mezclan sus sesiones ni su bitácora con los datos que alimentan los KPIs.
WSL debe seguir encendido (el script de inicio lo mantiene así): si se apaga, Redis y MongoDB se apagan con él.

Prueba de punta a punta contra las instancias en ejecución (con `scripts\iniciar_servicios.ps1` encendido): crea un
veterinario, un propietario, mascotas y citas por el API, corre el ETL, revisa los KPIs en MongoDB y en el dashboard, y al
final borra lo que creó y comprueba que PostgreSQL, Redis y MongoDB quedaron igual. No toca los datos existentes.
```powershell
.\venv\Scripts\python -m scripts.e2e_flujo
```

| Archivo | Cubre |
|---|---|
| `tests/test_bd.py` | funciones, triggers y restricciones de la BD (cada prueba se revierte) |
| `tests/test_auth.py` | login, caché y sesión en Redis, bloqueo por intentos, `require_permiso` |
| `tests/test_negocio.py` | propietarios, mascotas, veterinarios, citas, historial y catálogos |
| `tests/test_seguridad.py` | roles, perfiles, módulos, matriz de permisos y sincronización de sesiones |
| `tests/test_bitacora.py` | renovación del índice de sesiones y bitácora de login para los KPIs (Stream y actividad diaria) |
| `tests/test_etl.py` | ETL de los KPIs con valores conocidos, periodos sin datos, repetición sin duplicados y paso de Redis a MongoDB |
| `tests/test_dashboard.py` | dashboard: KPIs visibles por rol, series, comparativo entre veterinarios, recálculo y MongoDB caído |
| `tests/test_en_vivo.py` | KPIs en vivo: triggers y avisos de PostgreSQL, historial de usuarios y recálculo automático en MongoDB |

## Estructura
```
core/          configuración, conexión a BD, cliente Redis, seguridad (bcrypt), dependencias de permisos, errores
models/        modelos SQLAlchemy        schemas/   contratos de entrada/salida (Pydantic)
routers/       endpoints HTTP            services/  reglas de negocio y acceso a datos
repositories/  SQL de autenticación      db/        DDL.sql (único script SQL) y generador del script de producción
tests/         pruebas                   docs/      guías, plan, modelo ER (modelo_er.md/.png)
```

## Endpoints principales
`POST /auth/login` · `GET /auth/me` · `POST /auth/logout` · `/propietarios` · `/mascotas` · `/citas` (`/cancelar`, `/completar`) ·
`/historial` (solo lectura) · `/veterinarios` · `/roles` · `/perfiles` (`/{id}/permisos`) · `/modulos` · `/catalogos/*` ·
`/dashboard` (`/resumen`, `/kpis/{codigo}/serie`, `/kpis/{codigo}/comparativo`, `/ejecuciones`, `/actualizar`).
Todos (salvo el login y `/health`) exigen `Authorization: Bearer <token>` y el permiso del módulo correspondiente.
