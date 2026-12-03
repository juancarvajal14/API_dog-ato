# DOG-ATO · Actualizar tu copia a la entrega de KPIs

Esta guía es para quien ya tenía DOG-ATO funcionando con la primera entrega (PostgreSQL, Redis, API y frontend) y necesita llevarlo
al estado actual: MongoDB, el proceso ETL de los KPIs, el Dashboard de KPIs con recálculo en vivo, MongoDB Compass y la
plataforma adaptada a celular.

Si ya habías hecho esta actualización antes, lo nuevo es el recálculo en vivo y Compass: haz `git pull` en los dos repositorios,
reinicia el API (al arrancar instala solo los triggers que necesita) e instala Compass (paso K). Luego revisa V10.

Puedes seguirla a mano, sección por sección, o dársela a un asistente de IA: la sección 1 trae un prompt listo para copiar. El asistente
primero revisa qué tienes, luego te propone solo lo que falta y lo hace contigo paso a paso.

Si no tienes nada instalado todavía, usa [`INSTALACION_COMPANEROS.md`](INSTALACION_COMPANEROS.md) en lugar de esta guía.

---

## 0. Qué cambió

| Área | Cambio | Qué te toca hacer |
|---|---|---|
| Código (API y frontend) | ETL, endpoints `/dashboard`, pantalla del dashboard, diseño para celular | `git pull` en los dos repositorios |
| Librerías de Python | Nueva: `pymongo` | `pip install -r requirements-dev.txt` |
| Librerías del frontend | Ninguna nueva | `npm install` no hace daño, pero no es obligatorio |
| MongoDB | Nueva pieza, en el mismo Ubuntu de WSL donde ya tienes Redis | Instalarlo y crear sus usuarios |
| `.env` del API | Nueva variable `MONGO_URL` | Agregarla con tu clave |
| Base de datos `dogato` | Nuevo módulo de menú «Analítica → Dashboard de KPIs» y sus permisos | Recrear la base o aplicar el SQL de la sección 4.E |
| Redis | Ahora también guarda la bitácora de accesos | Nada: tu usuario `dogato_api` ya tiene los permisos necesarios |
| KPIs en vivo | Triggers en PostgreSQL avisan al API cada vez que cambia un dato y el API recalcula solo los KPIs afectados; nueva tabla `usuario_estado` con el historial de activación de los usuarios | Nada: el API lo instala solo al iniciar (también viene en `db/DDL.sql`) |
| Interfaz de MongoDB | MongoDB Compass en Windows | Instalarlo y conectarlo (paso K) |
| Pruebas | 74 pruebas y una prueba de punta a punta | Opcional, para verificar |

---

## 1. Prompt para el asistente

Copia el bloque y pégalo en el asistente junto con este archivo. Si el asistente puede leer archivos del proyecto, dile también dónde
está la carpeta `API_dog-ato`.

```text
Vas a ayudarme a actualizar mi copia local del proyecto DOG-ATO (Windows 10/11 con WSL2) hasta el estado completo de la entrega de
KPIs, siguiendo el archivo ACTUALIZACION_COMPANEROS.md que te adjunto. Como referencia puedes usar INSTALACION_COMPANEROS.md y
docs/MONGO_WSL.md del mismo repositorio. No inventes comandos, rutas ni versiones: usa los de esos archivos.

Trabaja en cuatro fases y no pases a la siguiente sin terminar la anterior:

1. DIAGNÓSTICO (solo lectura). Ejecuta, o pídeme que ejecute, las revisiones de la sección 3, una por una. No cambies nada en
   esta fase. Al terminar muéstrame una tabla: revisión, resultado y qué significa.
2. PLAN. Con ese diagnóstico, dime qué pasos de la sección 4 me faltan, en orden, y por qué. Omite los que ya estén cumplidos.
   Espera a que lo apruebe.
3. EJECUCIÓN. Haz un paso a la vez. Después de cada uno comprueba el resultado esperado que indica la guía. Si algo falla, muéstrame
   el mensaje completo, búscalo en la sección 6 y propón la solución antes de aplicarla.
4. VERIFICACIÓN. Recorre la sección 5 y entrégame el informe final con el formato de la sección 7.

Reglas:
- Pídeme las contraseñas solo cuando las necesites y no las repitas en tus respuestas. Nunca las escribas en archivos que se suban
  a git. El único lugar donde van es mi archivo .env.
- No hagas commit, push, git reset --hard, git clean ni git stash drop. Si git pull choca con cambios míos, detente y muéstrame
  cuáles son.
- db/DDL.sql BORRA y recrea la base "dogato". Antes de ejecutarlo pregúntame si tengo datos que quiera conservar; si es así, usa
  la opción que no borra (sección 4.E, opción 2).
- No borres bases de MongoDB ni modifiques el código del proyecto para que algo funcione: si hace falta, explícame el problema.
- Si no puedes ejecutar comandos, dámelos uno a la vez, indicando si van en PowerShell o en Ubuntu, y espera mi respuesta.
```

---

## 2. Antes de empezar

Ten a mano:

| Dato | Para qué |
|---|---|
| Contraseña de PostgreSQL (usuario `postgres`) | Revisar y actualizar la base `dogato` |
| Versión de PostgreSQL instalada (por ejemplo 17 o 18) | La ruta de `psql.exe`: `C:\Program Files\PostgreSQL\<versión>\bin\psql.exe` |
| Contraseña de Ubuntu | Los comandos con `sudo` |
| Dos claves nuevas para MongoDB | Una para el usuario `admin` y otra para `dogato_api` (sin espacios, por ejemplo `[A-Za-z0-9_-]`) |
| El nombre de tu distribución de WSL | Sale en `wsl -l -v` (por ejemplo `Ubuntu` o `Ubuntu-24.04`) |

En los comandos de esta guía, `<distro>` es ese nombre y `<psql>` es la ruta completa de `psql.exe`. Los comandos de PowerShell se
ejecutan desde la carpeta `API_dog-ato`, salvo que se indique otra.

---

## 3. Diagnóstico (solo lectura)

Ninguno de estos comandos modifica nada.

| # | Revisión | Comando | Resultado esperado si ya está al día |
|---|---|---|---|
| D1 | Cambios locales en el API | `git status --short` | Vacío, o solo archivos tuyos que conoces |
| D2 | Cambios locales en el frontend | `git -C ..\APP_dog-ato status --short` | Vacío |
| D3 | Código del API actualizado | `Test-Path etl\run.py` | `True` |
| D4 | Código del frontend actualizado | `Test-Path ..\APP_dog-ato\src\features\dashboard\IndicadoresTab.jsx` | `True` |
| D5 | Librería de MongoDB en el venv | `.\venv\Scripts\python -c "import pymongo; print(pymongo.version)"` | `4.20.1` |
| D6 | `MONGO_URL` en el `.env` (sin mostrar la clave) | `Select-String -Path .env -Pattern '^MONGO_URL=mongodb://dogato_api:.+/dogato_analitica\?' -Quiet` | `True` |
| D7 | Distribución de WSL | `wsl -l -v` | Una Ubuntu en VERSION 2 |
| D8 | systemd en WSL | `wsl -d <distro> -- systemctl is-system-running` | `running` o `degraded` |
| D9 | Redis protegido | `wsl -d <distro> -- redis-cli ping` | `NOAUTH Authentication required.` |
| D10 | MongoDB instalado | `wsl -d <distro> -- mongod --version` | `db version v9.0.x` |
| D11 | MongoDB encendido | `wsl -d <distro> -- systemctl is-active mongod` | `active` |
| D12 | MongoDB exige usuario | `wsl -d <distro> -- mongosh --quiet --eval 'db.getSiblingDB("dogato_analitica").getCollectionNames()'` | Error `requires authentication` |
| D13 | Módulo Analítica en la base | `& "<psql>" -U postgres -d dogato -tA -c "select count(*) from modulo where codigo in ('ANALITICA','ANA_DASHBOARD')"` | `2` |
| D14 | Historia de demostración cargada | `& "<psql>" -U postgres -d dogato -tA -c "select count(*) from propietario where documento like 'HD%'"` | `320` (o `0` si nunca se cargó) |
| D15 | Catálogo y resultados en MongoDB | `.\venv\Scripts\python -c "from core.mongo_client import db; print(db.kpi_catalogo.count_documents({}), db.kpi_resultados.count_documents({}))"` | `19` y un número mayor que 0 |
| D16 | Librerías del frontend | `Test-Path ..\APP_dog-ato\node_modules` | `True` |
| D17 | Triggers de KPIs en vivo (con el API ya iniciado una vez con el código nuevo) | `& "<psql>" -U postgres -d dogato -tA -c "select count(*) from pg_trigger where tgname like 'trg_kpi_%'"` | `12` |
| D18 | MongoDB Compass | `Test-Path $env:LOCALAPPDATA\MongoDBCompass\MongoDBCompass.exe` | `True` |

Cómo leer el resultado:
- **D3 o D4 en `False`:** falta el paso A.
- **D5 falla:** falta el paso B.
- **D6 en `False`:** falta el paso D.
- **D8 no da `running` ni `degraded`:** activa systemd (sección 6) antes del paso C.
- **D10, D11 o D12 fallan:** falta el paso C o una parte de él.
- **D13 da `0`:** falta el paso E.
- **D14 da `0`:** el paso G es opcional pero recomendado.
- **D15 falla o da `0`:** faltan los pasos F y H.
- **D17 da `0`:** el API no se ha iniciado con el código nuevo; haz el paso I.
- **D18 en `False`:** falta el paso K.

---

## 4. Pasos para completar

Haz solo los que el diagnóstico marcó como pendientes, en este orden.

### A. Actualizar el código
```powershell
git pull
git -C ..\APP_dog-ato pull
```
Si git dice que tus cambios locales se sobrescribirían, detente: revisa con `git status` qué archivos son y decide con el equipo.

### B. Librerías
```powershell
.\venv\Scripts\python -m pip install -r requirements-dev.txt
cd ..\APP_dog-ato; npm install; cd ..\API_dog-ato
```

### C. Instalar MongoDB (Ubuntu)
Sigue [`INSTALACION_COMPANEROS.md`](INSTALACION_COMPANEROS.md), sección **6b**: instalar, crear los usuarios `admin` y `dogato_api`
(con permisos sobre `dogato_analitica` y `dogato_analitica_test`) y activar la autenticación. La explicación completa está en
[`docs/MONGO_WSL.md`](docs/MONGO_WSL.md).

Si tu equipo tiene poca memoria RAM, limita la caché de MongoDB (Ubuntu):
```bash
sudo nano /etc/mongod.conf
```
Dentro de `storage:` deja así la sección `wiredTiger` (respeta los espacios) y reinicia con `sudo systemctl restart mongod`:
```yaml
storage:
  wiredTiger:
    engineConfig:
      cacheSizeGB: 0.25
```

### D. Agregar `MONGO_URL` al `.env`
Abre el `.env` del API (`notepad .env`) y agrega esta línea al final, con la clave de `dogato_api` en MongoDB:
```ini
MONGO_URL=mongodb://dogato_api:TU_CLAVE_MONGO@localhost:27017/dogato_analitica?authSource=dogato_analitica
```
Si la clave tiene símbolos como `@ : / # ? %`, codifícala igual que la de PostgreSQL (`INSTALACION_COMPANEROS.md`, 7.4).

### E. Actualizar la base `dogato`

**Opción 1 (recomendada): recrearla.** Deja la base igual a la del resto del equipo. Borra los datos que hayas agregado a mano.
```powershell
& "<psql>" -U postgres -f db\DDL.sql
```

**Opción 2: conservar tus datos.** Solo agrega el módulo y sus permisos; se puede repetir sin duplicar nada. La primera línea es
obligatoria: sin ella PowerShell daña las tildes al enviar el texto a `psql` y el perfil «Médico veterinario» queda sin permiso.
```powershell
$OutputEncoding = New-Object System.Text.UTF8Encoding $false
@'
INSERT INTO modulo (codigo, nombre, descripcion, icono, orden)
VALUES ('ANALITICA', 'Analítica', 'Indicadores de gestión (KPIs)', 'chart-pie', 3)
ON CONFLICT (codigo) DO NOTHING;
INSERT INTO modulo (id_modulo_padre, codigo, nombre, ruta, icono, orden)
SELECT id_modulo, 'ANA_DASHBOARD', 'Dashboard de KPIs', '/analitica/dashboard', 'layout-dashboard', 1
FROM modulo WHERE codigo = 'ANALITICA'
ON CONFLICT (codigo) DO NOTHING;
INSERT INTO perfil_modulo_permiso (id_perfil, id_modulo, id_permiso)
SELECT p.id_perfil, m.id_modulo, pe.id_permiso
FROM (VALUES ('Administrador del sistema', ARRAY['LEER','ACTUALIZAR']), ('Médico veterinario', ARRAY['LEER'])) AS v(perfil, permisos)
JOIN perfil p ON p.nombre = v.perfil
JOIN modulo m ON m.codigo = 'ANA_DASHBOARD'
CROSS JOIN LATERAL unnest(v.permisos) AS x(permiso)
JOIN permiso pe ON pe.nombre = x.permiso
ON CONFLICT DO NOTHING;
'@ | & "<psql>" -U postgres -d dogato -v ON_ERROR_STOP=1
```

Con cualquiera de las dos opciones, comprueba que quedaron 2 módulos y 3 permisos:
```powershell
& "<psql>" -U postgres -d dogato -tA -c "select count(*) from modulo where codigo like 'ANA%'"
& "<psql>" -U postgres -d dogato -tA -c "select count(*) from v_matriz_permisos where modulo_codigo = 'ANA_DASHBOARD'"
```

### F. Preparar MongoDB
```powershell
.\venv\Scripts\python -m etl.inicializar
```
Crea las 5 colecciones con sus validaciones e índices y carga el catálogo de 19 KPIs. Se puede repetir.

### G. Historia de demostración (recomendado)
Agrega seis meses de citas, historiales y accesos para que los KPIs y las gráficas tengan datos. Solo funciona una vez por base: si
ya la cargaste, responde «ya estaba cargado» y no hace nada.
```powershell
.\venv\Scripts\python -m db.historico_demo
```

### H. Calcular los KPIs
```powershell
.\venv\Scripts\python -m etl.run
```
Esperado: `Ejecución ...: ok · 19 KPIs · ... resultados · ~1 s`. Después de esto no hace falta repetirlo: el API recalcula todo al
iniciar y, mientras está encendido, recalcula solo lo que cambia.

### I. Arrancar todo
```powershell
powershell -ExecutionPolicy Bypass -File scripts\iniciar_servicios.ps1
```
Mantiene WSL encendido, arranca Redis y MongoDB, revisa PostgreSQL y abre el API y el frontend. Si tienes varias distribuciones de
Ubuntu, agrega `-Distro <distro>`. Si el frontend no está en una carpeta hermana llamada `APP_dog-ato`, agrega `-Frontend <ruta>`.

En la ventana «DOG-ATO API» debe aparecer `KPIs en vivo: escuchando cambios en PostgreSQL (canal dogato_kpi) y en la bitácora de
Redis`. Cada recálculo deja una línea como `KPIs en vivo: propietario -> ADM-10, ADM-11 (0.0 s, ok)`.

### J. Volver a iniciar sesión
Los permisos se guardan en la sesión. Si tenías la plataforma abierta, cierra sesión y entra de nuevo para que aparezca «Analítica».

### K. Instalar MongoDB Compass
Sigue [`docs/MONGO_WSL.md`](docs/MONGO_WSL.md), sección 5: instalar el `.exe` de Windows (no pide administrador) y conectarlo con la
misma cadena de `MONGO_URL`. Las colecciones ya existen, no hay que crearlas.

---

## 5. Verificación final

| # | Qué comprobar | Cómo | Esperado |
|---|---|---|---|
| V1 | Servicios | http://localhost:8000/health | `{"status":"ok","postgres":"ok","redis":"ok","mongo":"ok"}` |
| V2 | Menú del administrador | Entrar con `admin@veterinaria.com` / `Admin12345*` | Seguridad, Gestión clínica y Analítica |
| V3 | Dashboard del administrador | Analítica → Dashboard de KPIs | 11 KPIs de la clínica, filtro por veterinario y botón «Actualizar KPIs» |
| V4 | Dashboard del veterinario | Entrar con `andres.gomez@dogato.com` / `Vet12345*` | Solo «Mi desempeño» con 8 KPIs, sin filtro ni botón |
| V5 | Recálculo desde la plataforma | Botón «Actualizar KPIs» con el administrador | Aviso verde con 19 indicadores |
| V6 | Vista de celular | Achicar la ventana del navegador | Aparece el botón ☰ y el menú se abre como panel |
| V7 | Pruebas automáticas (opcional) | `INSTALACION_COMPANEROS.md`, paso 9.5 | `74 passed` |
| V8 | Prueba de punta a punta (opcional) | `.\venv\Scripts\python -m scripts.e2e_flujo` con todo encendido | `Sin fallos` |
| V9 | Nada sensible en git | `git status` en los dos repositorios | No aparecen `.env` ni `.env.local` |
| V10 | KPIs en vivo | Con el dashboard del administrador abierto, crea un propietario en Gestión clínica y vuelve al dashboard | En menos de 5 s ADM-10 sube en 1 sin pulsar «Actualizar KPIs»; en Compass, `etl_ejecuciones` muestra un documento con `origen: "en_vivo"` y `motivo: ["propietario"]` |

Para practicar la demostración de MongoDB ante el profesor: [`docs/COMANDOS_MONGO_DOGATO.md`](docs/COMANDOS_MONGO_DOGATO.md).

---

## 6. Problemas frecuentes

| Síntoma | Causa probable | Solución |
|---|---|---|
| `git pull` dice que tus cambios se sobrescribirían | Editaste archivos del proyecto | Revisa `git status`; si no los necesitas, coordina con el equipo antes de descartarlos |
| `ModuleNotFoundError: No module named 'pymongo'` | Falta el paso B | `.\venv\Scripts\python -m pip install -r requirements-dev.txt` |
| `System has not been booted with systemd` | WSL sin systemd | Agrega `[boot]` y `systemd=true` a `/etc/wsl.conf`, ejecuta `wsl --shutdown` y abre Ubuntu de nuevo |
| `sudo apt update` con error de firma de MongoDB | La clave no se descargó bien | Repite el primer comando de la sección 6b de `INSTALACION_COMPANEROS.md` |
| `Unable to locate package mongodb-org` | Nombre de versión de Ubuntu distinto | En la línea del repositorio usa `noble` (24.04) o `jammy` (22.04) |
| `/health` con `"mongo":"caido"` | MongoDB apagado o `MONGO_URL` errada | `sudo systemctl start mongod`; revisa usuario y clave de `MONGO_URL` |
| `Authentication failed` en `etl.inicializar` | La clave de `MONGO_URL` no es la de `dogato_api` | Corrige el `.env` |
| Pruebas con `not authorized on dogato_analitica_test` | Al usuario le falta la base de pruebas | `grantRolesToUser` de `docs/MONGO_WSL.md` |
| El puerto 27017 está ocupado en Windows | Hay un MongoDB instalado también en Windows | Detén el servicio de Windows o desinstálalo; DOG-ATO usa el de Ubuntu |
| El menú no muestra Analítica | Falta el paso E o la sesión es anterior | Revisa D13 y vuelve a iniciar sesión |
| El dashboard dice «Sin cálculos» | No se ha ejecutado el ETL | Paso H o el botón «Actualizar KPIs» |
| Los KPIs no cambian solos al crear o editar datos | El API corre con código anterior o `KPI_EN_VIVO=false` en el `.env` | `git pull`, reinicia el API y revisa D17 y la línea «KPIs en vivo: escuchando...» en su ventana |
| Compass no conecta | Cadena distinta a la del `.env` o MongoDB apagado | Copia `MONGO_URL` tal cual y revisa `/health` |
| `historico_demo` dice «ya estaba cargado» | Ya se ejecutó sobre esta base | Es normal |
| El script de inicio no encuentra Ubuntu | La distribución tiene otro nombre | `-Distro <nombre>` según `wsl -l -v` |
| Redis o MongoDB se apagan solos | Se cerró la última ventana de Ubuntu y WSL se apagó | Usa el script de inicio, que mantiene WSL encendido |

Para lo demás (PostgreSQL, Redis, frontend), ver la sección 11 de `INSTALACION_COMPANEROS.md`.

---

## 7. Informe final

Al terminar, el asistente debe entregar un resumen con este formato:

```text
Estado de DOG-ATO en este equipo · <fecha>

Diagnóstico inicial: <revisiones que ya estaban bien> / <revisiones pendientes>
Pasos ejecutados: <letras de la sección 4, en orden>
Pasos omitidos y por qué: <...>

Verificación:
  V1 servicios ............ ok / falla (<detalle>)
  V2 menú administrador ... ok / falla
  V3 dashboard admin ...... ok / falla
  V4 dashboard veterinario  ok / falla
  V5 recálculo ............ ok / falla
  V6 vista de celular ..... ok / falla
  V7 pruebas .............. <n> passed / no ejecutadas
  V8 punta a punta ........ Sin fallos / no ejecutada
  V9 git sin secretos ..... ok / falla
  V10 KPIs en vivo ........ ok / falla

Pendiente: <lo que no se pudo completar y qué hace falta>
```
