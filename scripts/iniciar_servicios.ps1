param(
    [switch]$SoloServicios,
    [string]$Distro = "",
    [string]$Frontend = (Join-Path (Split-Path $PSScriptRoot -Parent | Split-Path -Parent) "APP_dog-ato")
)

$ErrorActionPreference = "Stop"
$api = Split-Path $PSScriptRoot -Parent

function Test-Puerto([int]$puerto) {
    foreach ($ip in "127.0.0.1", "::1") {
        $tcp = New-Object System.Net.Sockets.TcpClient([System.Net.IPAddress]::Parse($ip).AddressFamily)
        try { if ($tcp.ConnectAsync($ip, $puerto).Wait(500) -and $tcp.Connected) { return $true } } catch { } finally { $tcp.Dispose() }
    }
    return $false
}

function Wait-Puerto([string]$nombre, [int]$puerto, [int]$segundos = 30) {
    for ($i = 0; $i -lt $segundos; $i++) {
        if (Test-Puerto $puerto) { Write-Host ("  {0,-11} ok (puerto {1})" -f $nombre, $puerto) -ForegroundColor Green; return $true }
        Start-Sleep -Seconds 1
    }
    Write-Host ("  {0,-11} no responde en el puerto {1}" -f $nombre, $puerto) -ForegroundColor Red
    return $false
}

Write-Host "Servicios de DOG-ATO"

$pg = Get-Service postgresql* -ErrorAction SilentlyContinue | Select-Object -First 1
if ($pg -and $pg.Status -ne "Running") {
    try { Start-Service $pg.Name } catch { Write-Host "  PostgreSQL está detenido y se necesita una consola de administrador para iniciarlo" -ForegroundColor Yellow }
}
$ok = Wait-Puerto "PostgreSQL" 5432 10

if (-not $Distro) {
    $Distro = (wsl.exe --list --quiet) -replace "`0", "" | ForEach-Object { $_.Trim() } | Where-Object { $_ -match "^Ubuntu" } | Select-Object -First 1
}
if (-not $Distro) { Write-Host "No se encontró Ubuntu en WSL (usa -Distro <nombre>, ver wsl -l -v)" -ForegroundColor Red; exit 1 }

$vivo = Get-CimInstance Win32_Process -Filter "Name='wsl.exe'" | Where-Object { $_.CommandLine -match "sleep infinity" }
if (-not $vivo) {
    Start-Process wsl.exe -ArgumentList "-d", $Distro, "--exec", "sleep", "infinity" -WindowStyle Hidden
}
wsl.exe -d $Distro -u root -- systemctl start redis-server mongod | Out-Null
$ok = (Wait-Puerto "Redis" 6379) -and $ok
$ok = (Wait-Puerto "MongoDB" 27017) -and $ok

if (-not $ok) { Write-Host "Revisa los servicios que fallaron antes de continuar." -ForegroundColor Red; exit 1 }
if ($SoloServicios) { exit 0 }

if (-not (Test-Puerto 8000)) {
    Start-Process powershell -WorkingDirectory $api -WindowStyle Minimized -ArgumentList "-NoExit", "-Command",
        "`$Host.UI.RawUI.WindowTitle = 'DOG-ATO API'; .\venv\Scripts\python -m uvicorn main:app --reload"
}
Wait-Puerto "API" 8000 40 | Out-Null

if (Test-Path $Frontend) {
    if (-not (Test-Puerto 5173)) {
        Start-Process powershell -WorkingDirectory $Frontend -WindowStyle Minimized -ArgumentList "-NoExit", "-Command",
            "`$Host.UI.RawUI.WindowTitle = 'DOG-ATO Frontend'; npm run dev"
    }
    Wait-Puerto "Frontend" 5173 40 | Out-Null
    Write-Host "Plataforma: http://localhost:5173   API: http://localhost:8000/docs"
} else {
    Write-Host "No se encontró el frontend en $Frontend (usa -Frontend <ruta>)" -ForegroundColor Yellow
}
