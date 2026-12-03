# MongoDB en WSL2 (Ubuntu)

MongoDB guarda los datos de análisis (KPIs, bitácora de login y ejecuciones del ETL) en la base `dogato_analitica`. Corre en el mismo Ubuntu de WSL donde está Redis y el API lo alcanza por `localhost:27017`.

Probado con Ubuntu 26.04 y MongoDB 9.0.8. En Ubuntu 26.04 el repositorio 8.0 no trae servidor, por eso se usa 9.0.

## 1. Instalar
Dentro de Ubuntu:
```bash
FP=B3B42B6C39E5CDDEC0A27E3CF366D55B602E502D
curl -fsSL "https://keyserver.ubuntu.com/pks/lookup?op=get&search=0x$FP" | sudo gpg --dearmor -o /usr/share/keyrings/mongodb-server-9.0.gpg
echo "deb [ arch=amd64,arm64 signed-by=/usr/share/keyrings/mongodb-server-9.0.gpg ] https://repo.mongodb.org/apt/ubuntu $(lsb_release -cs)/mongodb-org/9.0 multiverse" | sudo tee /etc/apt/sources.list.d/mongodb-org-9.0.list
sudo apt update
sudo apt install -y mongodb-org
sudo systemctl enable --now mongod
```
La clave se descarga por su huella completa porque la dirección habitual (`pgp.mongodb.com/server-9.0.asc`) no existe. `sudo apt update` debe terminar sin errores de firma.

Si tu Ubuntu es 24.04, cambia `$(lsb_release -cs)` por `noble`; para 22.04, `jammy`.

`systemctl` necesita que WSL arranque con systemd. Si responde `System has not been booted with systemd`, agrega esto a `/etc/wsl.conf`,
ejecuta `wsl --shutdown` en PowerShell y vuelve a abrir Ubuntu:
```ini
[boot]
systemd=true
```

## 2. Usuarios y contraseña
Abre `mongosh` y crea el administrador y el usuario del API (usa tus propias claves):
```js
use admin
db.createUser({ user: "admin", pwd: "<clave_admin>", roles: ["root"] })
use dogato_analitica
db.createUser({ user: "dogato_api", pwd: "<clave_api>",
  roles: [{ role: "readWrite", db: "dogato_analitica" }, { role: "dbAdmin", db: "dogato_analitica" },
          { role: "readWrite", db: "dogato_analitica_test" }, { role: "dbAdmin", db: "dogato_analitica_test" }] })
exit
```
`dogato_analitica_test` es la base que usan las pruebas automáticas. Si ya habías creado el usuario sin ella, agrégasela entrando
con `admin`:
```js
db.getSiblingDB("dogato_analitica").grantRolesToUser("dogato_api",
  [{ role: "readWrite", db: "dogato_analitica_test" }, { role: "dbAdmin", db: "dogato_analitica_test" }])
```
Activa la autenticación:
```bash
printf '\nsecurity:\n  authorization: enabled\n' | sudo tee -a /etc/mongod.conf
sudo systemctl restart mongod
```

## 3. Conectar el API
En el `.env` del API:
```
MONGO_URL=mongodb://dogato_api:<clave_api>@localhost:27017/dogato_analitica?authSource=dogato_analitica
```
Desde la carpeta del API (PowerShell):
```powershell
.\venv\Scripts\python -m pip install -r requirements.txt
.\venv\Scripts\python -m etl.inicializar
```
Crea las colecciones con sus validaciones e índices y carga el catálogo de 19 KPIs. Se puede repetir sin duplicar nada. `GET /health` debe responder `"mongo": "ok"`.

Para que el dashboard tenga datos:
```powershell
.\venv\Scripts\python -m db.historico_demo   # seis meses de operación de demostración (una sola vez por base)
.\venv\Scripts\python -m etl.run             # calcula los 19 KPIs y los guarda en MongoDB
```

## 4. Comprobar
```bash
mongosh "mongodb://dogato_api:<clave_api>@localhost:27017/dogato_analitica?authSource=dogato_analitica"
```
```js
show collections                         // actividad_diaria, etl_ejecuciones, eventos_login, kpi_catalogo, kpi_resultados
db.kpi_catalogo.countDocuments()         // 19
db.kpi_catalogo.find({ rol: "Veterinario" }, { nombre: 1, meta: 1 })
db.getCollectionInfos({ name: "kpi_resultados" })[0].options.validator
```
Sin credenciales debe fallar: `mongosh --eval 'db.getSiblingDB("dogato_analitica").getCollectionNames()'` → `requires authentication`.

## 5. Interfaz gráfica: MongoDB Compass
Compass se instala en Windows y se conecta al MongoDB de Ubuntu por `localhost:27017`, igual que el API.

1. Descarga el instalador `.exe` de Windows de la última versión en https://github.com/mongodb-js/compass/releases
   (archivo `mongodb-compass-<versión>-win32-x64.exe`) y ejecútalo. Se instala para tu usuario, sin permisos de
   administrador, en `%LOCALAPPDATA%\MongoDBCompass`.
2. En Compass: **Add new connection**, pega la misma cadena de `MONGO_URL` de tu `.env`, ponle nombre (por ejemplo
   `DOG-ATO`), marca **Favorite** y pulsa **Save & Connect**.
3. A la izquierda aparecen `dogato_analitica` y `dogato_analitica_test` con sus colecciones: `actividad_diaria`,
   `etl_ejecuciones`, `eventos_login`, `kpi_catalogo` y `kpi_resultados`. No hay que crearlas: las crea
   `python -m etl.inicializar` (y la API al iniciar).

Qué mirar en cada colección:

| Colección | Pestaña | Filtro u orden útil |
|---|---|---|
| `kpi_resultados` | Documents | Filtro `{ codigo: "ADM-01", "periodo.tipo": "diario" }`, orden `{ "periodo.inicio": -1 }` |
| `etl_ejecuciones` | Documents | Orden `{ inicio: -1 }`: cada recálculo en vivo trae `origen: "en_vivo"` y el `motivo` |
| `eventos_login` | Documents | Filtro `{ email: "admin@veterinaria.com" }`, orden `{ fecha: -1 }` |
| `kpi_catalogo` | Documents | Filtro `{ rol: "Veterinario" }` |
| cualquiera | Validation / Indexes | El `$jsonSchema` de cada colección y el índice único `uq_resultado` |

Compass no se actualiza solo: después de un cambio en la plataforma pulsa **Refresh** (o el botón *Find* de nuevo).

## Ojo
WSL se apaga cuando cierras la ventana de Ubuntu, y MongoDB y Redis se apagan con él. El script `scripts\iniciar_servicios.ps1`
lo mantiene encendido, enciende Redis y MongoDB y abre el API y el frontend.
