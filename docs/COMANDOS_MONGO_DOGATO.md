# Comandos de MongoDB para la demostración · DOG-ATO

> Guía rápida para mostrar al profesor cómo se usa MongoDB en el proyecto: qué hace cada comando y qué se espera ver. Los números cambian según el día y los datos de cada equipo.

**Cómo usar este documento:** los comandos de las secciones 2 y 9 se ejecutan en la terminal de **Ubuntu**. Los demás se escriben **dentro de `mongosh`, uno por línea**.

```bash
# Entrar a MongoDB (en Ubuntu). Cambia TU_CLAVE_MONGO por la contraseña del usuario dogato_api
mongosh "mongodb://dogato_api:TU_CLAVE_MONGO@localhost:27017/dogato_analitica?authSource=dogato_analitica"
```

## Contenido
1. [Qué guarda MongoDB en DOG-ATO](#1-qué-guarda-mongodb-en-dog-ato)
2. [Verificar la instalación](#2-verificar-la-instalación)
3. [Conexión y seguridad](#3-conexión-y-seguridad)
4. [Comandos básicos: insertar, consultar, actualizar y borrar](#4-comandos-básicos-insertar-consultar-actualizar-y-borrar)
5. [Consultas sobre los KPIs](#5-consultas-sobre-los-kpis)
6. [La bitácora de accesos](#6-la-bitácora-de-accesos)
7. [El proceso ETL](#7-el-proceso-etl)
8. [Validación e índices](#8-validación-e-índices)
9. [Instalación en la máquina de cada integrante](#9-instalación-en-la-máquina-de-cada-integrante)
10. [Comandos que podrían pedirte y precauciones](#10-comandos-que-podrían-pedirte-y-precauciones)
11. [Guion corto de demostración](#11-guion-corto-de-demostración-6-pasos)
12. [Preguntas frecuentes](#12-preguntas-frecuentes)

---

## 1. Qué guarda MongoDB en DOG-ATO

MongoDB es el **almacén analítico**: guarda los resultados de los KPIs y lo necesario para calcularlos. Todo está en la base `dogato_analitica`.

| Colección | Qué guarda | Lo escribe |
|---|---|---|
| `kpi_catalogo` | Los 19 KPIs: nombre, rol, periodicidad, meta, fórmula y fuentes | `python -m etl.inicializar` |
| `kpi_resultados` | Un resultado por KPI, periodo y veterinario: valor, numerador, denominador y si cumple la meta | El ETL |
| `eventos_login` | Copia de la bitácora de accesos de Redis (inicios de sesión, fallos, bloqueos, cierres) | El ETL |
| `actividad_diaria` | Usuarios que usaron la plataforma cada día | El ETL |
| `etl_ejecuciones` | Registro de cada ejecución del ETL | El ETL |

> PostgreSQL sigue siendo la **fuente de verdad** del negocio. MongoDB guarda solo los datos de análisis que muestra el Dashboard de KPIs.

---

## 2. Verificar la instalación

En la terminal de Ubuntu:

| Comando | Función | Esperado |
|---|---|---|
| `mongod --version \| head -1` | Versión del servidor | `db version v9.0.8` |
| `mongosh --version` | Versión del shell | `2.14.3` |
| `systemctl is-active mongod` | El servicio está encendido | `active` |
| `sudo systemctl status mongod` | Estado detallado del servicio | `Active: active (running)` |
| `ss -ltn \| grep 27017` | Puerto en el que escucha | `127.0.0.1:27017` (solo local) |
| `grep -A1 "^security" /etc/mongod.conf` | La autenticación está activa | `authorization: enabled` |
| `mongosh --quiet --eval 'db.getSiblingDB("dogato_analitica").getCollectionNames()'` | Intentar entrar **sin** credenciales | `MongoServerError: Command listCollections requires authentication` |

---

## 3. Conexión y seguridad

Dentro de `mongosh`, ya conectado con `dogato_api`:

| Comando | Función | Esperado |
|---|---|---|
| `db.version()` | Versión del servidor | `9.0.8` |
| `db.getName()` | Base de datos actual | `dogato_analitica` |
| `db.runCommand({ connectionStatus: 1 }).authInfo.authenticatedUsers` | Usuario conectado | `[ { user: 'dogato_api', db: 'dogato_analitica' } ]` |
| `show dbs` | Bases a las que tiene acceso | solo `dogato_analitica` y `dogato_analitica_test` |
| `show collections` | Colecciones de la base | las 5 de la sección 1 |
| `db.stats()` | Tamaño de la base, colecciones, documentos e índices | 5 colecciones, 12 índices |

El usuario `dogato_api` solo puede leer y escribir en `dogato_analitica`; no ve ni administra las demás bases. Para administrar se usa el usuario `admin`.

---

## 4. Comandos básicos: insertar, consultar, actualizar y borrar

Se hacen sobre una colección de prueba, `demo`, que se borra al final.

| Comando | Función | Esperado |
|---|---|---|
| `db.demo.insertOne({ nombre: "Firulais", especie: "Perro", edad: 3 })` | Inserta un documento | `acknowledged: true` y un `insertedId` |
| `db.demo.insertMany([{ nombre: "Misu", especie: "Gato", edad: 2 }, { nombre: "Rocky", especie: "Perro", edad: 7 }])` | Inserta varios | dos `insertedIds` |
| `db.demo.find()` | Lista todos | los 3 documentos |
| `db.demo.find({ especie: "Perro" }, { _id: 0 })` | Filtra y oculta el `_id` | Firulais y Rocky |
| `db.demo.find({ edad: { $gte: 3 } }).sort({ edad: -1 })` | Filtra por rango y ordena | Rocky, Firulais |
| `db.demo.updateOne({ nombre: "Firulais" }, { $set: { edad: 4 } })` | Modifica un documento | `matchedCount: 1, modifiedCount: 1` |
| `db.demo.countDocuments()` | Cuenta documentos | `3` |
| `db.demo.deleteOne({ nombre: "Rocky" })` | Borra uno | `deletedCount: 1` |
| `db.demo.drop()` | Borra la colección de prueba | `true` |

---

## 5. Consultas sobre los KPIs

| Comando | Qué muestra |
|---|---|
| `db.kpi_catalogo.countDocuments()` | `19` KPIs |
| `db.kpi_catalogo.find({ rol: "Veterinario" }, { nombre: 1, periodo: 1, "meta.texto": 1 })` | Los 8 KPIs del veterinario con su meta |
| `db.kpi_catalogo.findOne({ _id: "ADM-07" })` | Definición completa de un KPI: fórmula, fuentes y meta |
| `db.kpi_resultados.countDocuments()` | Total de resultados guardados (956 al corte) |
| `db.kpi_resultados.find({ codigo: "ADM-07" }, { _id: 0, "periodo.inicio": 1, valor: 1, numerador: 1, denominador: 1, cumple: 1 }).sort({ "periodo.inicio": -1 }).limit(3)` | Los últimos 3 meses del cumplimiento de la agenda |
| `db.kpi_resultados.find({ codigo: "VET-04", "periodo.inicio": ISODate("2026-11-01") }, { _id: 0, "ambito.id_veterinario": 1, valor: 1, cumple: 1 })` | La tasa de cancelación de cada veterinario en noviembre |
| `db.kpi_resultados.find({ cumple: false, parcial: false }).count()` | Resultados de periodos cerrados que no cumplieron la meta |

Agregación: qué KPIs mensuales de la clínica cumplen la meta en noviembre.
```js
db.kpi_resultados.aggregate([
  { $match: { "periodo.tipo": "mensual", "periodo.inicio": ISODate("2026-11-01"), "ambito.tipo": "clinica" } },
  { $group: { _id: "$cumple", kpis: { $push: "$codigo" } } }
])
```
Esperado: un grupo `_id: true` con los que cumplen (por ejemplo ADM-02, ADM-07, ADM-08) y otro `_id: false` con los que no (ADM-10).

Promedio de un KPI por veterinario en todos los meses calculados:
```js
db.kpi_resultados.aggregate([
  { $match: { codigo: "VET-04", valor: { $ne: null } } },
  { $group: { _id: "$ambito.id_veterinario", promedio: { $avg: "$valor" }, meses: { $sum: 1 } } },
  { $sort: { _id: 1 } }
])
```

---

## 6. La bitácora de accesos

El API escribe cada inicio de sesión en Redis y el ETL la copia a MongoDB. Primero inicia sesión en la plataforma y luego ejecuta el ETL (sección 7).

| Comando | Qué muestra |
|---|---|
| `db.eventos_login.aggregate([{ $group: { _id: "$tipo", total: { $sum: 1 } } }, { $sort: { total: -1 } }])` | Cuántos eventos hay de cada tipo: `login_ok`, `logout`, `login_fallido`, `bloqueo`, `login_bloqueado` |
| `db.eventos_login.find({ demo: { $exists: false } }).sort({ fecha: -1 }).limit(5)` | Los últimos accesos reales (sin los de demostración) |
| `db.eventos_login.find({ tipo: "bloqueo" })` | Cuentas que se bloquearon por 5 intentos fallidos |
| `db.actividad_diaria.find().sort({ fecha: -1 }).limit(1)` | Los usuarios que usaron la plataforma hoy |

---

## 7. El proceso ETL

En PowerShell, desde la carpeta del API:
```powershell
.\venv\Scripts\python -m etl.run                     # los 19 KPIs, desde hace seis meses hasta hoy
.\venv\Scripts\python -m etl.run --kpi ADM-07 VET-02 # solo algunos KPIs
```
Esperado: `Ejecución ...: ok · 19 KPIs · 956 resultados · 1.0 s`. También se puede ejecutar con el botón **Actualizar KPIs** del dashboard (cuenta de administrador).

Luego, en `mongosh`:

| Comando | Qué muestra |
|---|---|
| `db.etl_ejecuciones.find({}, { _id: 0, inicio: 1, fin: 1, estado: 1, origen: 1 }).sort({ inicio: -1 }).limit(1)` | La última ejecución: inicio, fin, estado `ok` y origen (`manual` o `plataforma`) |
| `db.kpi_resultados.countDocuments()` | El mismo número que antes: repetir el ETL actualiza, no duplica |
| `db.kpi_resultados.find({ codigo: "ADM-01" }).sort({ "periodo.inicio": -1 }).limit(1)` | El KPI de usuarios conectados de hoy, que sube con cada inicio de sesión |

---

## 8. Validación e índices

| Comando | Qué muestra |
|---|---|
| `db.getCollectionInfos({ name: "kpi_resultados" })[0].options.validator.$jsonSchema.required` | Campos obligatorios de un resultado |
| `db.kpi_resultados.insertOne({ codigo: "ADM-07", valor: "alto" })` | Se rechaza: `MongoServerError: Document failed validation` |
| `db.kpi_resultados.getIndexes()` | Los índices: `_id_`, `uq_resultado` (único) y `periodo.inicio_-1` |
| `db.kpi_resultados.find({ codigo: "ADM-07", "periodo.tipo": "mensual", "periodo.inicio": ISODate("2026-11-01"), "ambito.tipo": "clinica", "ambito.id_veterinario": null }).explain("executionStats").queryPlanner.winningPlan` | La consulta usa el índice `uq_resultado` (`IXSCAN`) y revisa un solo documento |

---

## 9. Instalación en la máquina de cada integrante

Resumen; el paso a paso completo está en `docs/MONGO_WSL.md` del API.

```bash
# 1. Instalar MongoDB 9.0 en Ubuntu (WSL)
FP=B3B42B6C39E5CDDEC0A27E3CF366D55B602E502D
curl -fsSL "https://keyserver.ubuntu.com/pks/lookup?op=get&search=0x$FP" | sudo gpg --dearmor -o /usr/share/keyrings/mongodb-server-9.0.gpg
echo "deb [ arch=amd64,arm64 signed-by=/usr/share/keyrings/mongodb-server-9.0.gpg ] https://repo.mongodb.org/apt/ubuntu $(lsb_release -cs)/mongodb-org/9.0 multiverse" | sudo tee /etc/apt/sources.list.d/mongodb-org-9.0.list
sudo apt update && sudo apt install -y mongodb-org
sudo systemctl enable --now mongod
```

```js
// 2. Crear los usuarios (en mongosh, antes de activar la autenticación)
use admin
db.createUser({ user: "admin", pwd: "<clave_admin>", roles: ["root"] })
use dogato_analitica
db.createUser({ user: "dogato_api", pwd: "<clave_api>",
  roles: [{ role: "readWrite", db: "dogato_analitica" }, { role: "dbAdmin", db: "dogato_analitica" }] })
```

```bash
# 3. Activar la autenticación
printf '\nsecurity:\n  authorization: enabled\n' | sudo tee -a /etc/mongod.conf
sudo systemctl restart mongod
```

4. En el `.env` del API: `MONGO_URL=mongodb://dogato_api:<clave_api>@localhost:27017/dogato_analitica?authSource=dogato_analitica`
5. En PowerShell: `.\venv\Scripts\python -m etl.inicializar` y luego `.\venv\Scripts\python -m etl.run`.
6. `http://localhost:8000/health` debe responder `"mongo": "ok"`.

---

## 10. Comandos que podrían pedirte y precauciones

| Comando | Qué hace | Precaución |
|---|---|---|
| `db.currentOp()` | Operaciones en curso | Solo lectura |
| `db.serverStatus().connections` | Conexiones abiertas | Solo lectura |
| `db.kpi_resultados.distinct("codigo")` | Valores distintos de un campo | Solo lectura |
| `db.kpi_resultados.find().limit(1).pretty()` | Un documento con formato | Solo lectura |
| `db.kpi_resultados.deleteMany({})` | Borra todos los resultados | Se recuperan corriendo el ETL otra vez |
| `db.dropDatabase()` | Borra **toda** la base | No pide confirmación; luego hay que repetir `etl.inicializar` y `etl.run` |
| `sudo systemctl stop mongod` | Apaga el servidor | El dashboard muestra «La analítica no está disponible»; el resto de la plataforma sigue funcionando |

---

## 11. Guion corto de demostración (6 pasos)

1. **Instalación:** en Ubuntu, `mongod --version`, `systemctl is-active mongod` y el intento sin credenciales que falla.
2. **Seguridad:** entrar con `dogato_api` → `db.runCommand({ connectionStatus: 1 })` → `show dbs` (solo ve su base).
3. **Comandos básicos:** `insertOne`, `find`, `updateOne`, `deleteOne` y `drop` sobre `demo`.
4. **KPIs:** `db.kpi_catalogo.find({ rol: "Veterinario" })` y la serie de ADM-07 en `kpi_resultados`.
5. **En vivo:** con Compass abierto en `kpi_resultados` (filtro `{ codigo: "ADM-01" }`, orden `{ "periodo.inicio": -1 }`), crear un veterinario en la plataforma: en uno o dos segundos el total de usuarios del día sube en 1, sin pulsar nada. En `etl_ejecuciones` aparece la ejecución con `origen: "en_vivo"` y `motivo: ["usuario", ...]`, y el dashboard se actualiza solo.
6. **Calidad de los datos:** el `insertOne` inválido que MongoDB rechaza y el `explain` que usa el índice.

---

## 12. Preguntas frecuentes

**¿Por qué MongoDB y no otra tabla en PostgreSQL?**
PostgreSQL guarda la operación de la clínica; MongoDB guarda la parte analítica, que cambia de forma con cada KPI (algunos tienen numerador y denominador, otros solo un conteo, otros son por veterinario). Así el análisis no carga a la base transaccional y el dashboard lee de un solo lugar.

**¿Qué pasa si borro los resultados?**
Nada grave: el ETL los vuelve a calcular desde PostgreSQL y la bitácora. Solo se pierden los eventos de acceso que ya no estén en Redis.

**¿Hay que correr el ETL después de cada cambio?**
No. PostgreSQL avisa a la API con un trigger cada vez que cambia un dato que usa algún KPI (crear, editar o borrar, desde la plataforma o directamente en la base), y la API recalcula solo esos KPIs. `python -m etl.run` y el botón **Actualizar KPIs** siguen sirviendo para recalcular todo a mano.

**Si creo un usuario hoy, ¿cambia el KPI de meses anteriores?**
No. Cada periodo cuenta a los usuarios que estaban activos en esa fecha (tabla `usuario_estado` en PostgreSQL). Crear, desactivar o reactivar un usuario cambia los resultados desde ese momento en adelante.

**¿Repetir el ETL duplica los datos?**
No. Cada resultado tiene una clave única (KPI, periodo y veterinario); repetirlo actualiza el mismo documento.

**¿Por qué algunos resultados dicen `parcial: true`?**
Son del periodo en curso (el día, la semana o el mes que todavía no termina). Su valor cambia en la siguiente ejecución.

**¿Si MongoDB se apaga, la plataforma deja de funcionar?**
No. Solo el dashboard muestra que la analítica no está disponible. El login, las citas y lo demás siguen funcionando, porque dependen de PostgreSQL y Redis.

**¿Cómo lo veo en una interfaz gráfica?**
Con MongoDB Compass en Windows, pegando la misma cadena de conexión de `MONGO_URL` (ver `docs/MONGO_WSL.md`, sección 5). Ahí se ven las cinco colecciones, sus documentos, el validador (pestaña *Validation*), los índices (*Indexes*) y se pueden armar consultas y agregaciones (*Aggregations*) sin escribir comandos.

**¿Por qué se apaga MongoDB cuando cierro Ubuntu?**
WSL se apaga cuando no queda ninguna ventana ni proceso abierto, y MongoDB y Redis se apagan con él. El script `scripts\iniciar_servicios.ps1` lo deja encendido.
