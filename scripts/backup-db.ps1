# Back up the database and the uploaded photos into one dated folder.
#   .\scripts\backup-db.ps1                 -> backups\campus-YYYYMMDD-HHMMSS\
# Restore with scripts\restore-db.ps1. Run this nightly (Task Scheduler) and copy the folder off the machine.
param([string]$Out = "backups", [switch]$Encrypt)

$ErrorActionPreference = "Stop"

# PostgreSQL's tools are often not on PATH on Windows; look in the usual install folder.
if (-not (Get-Command pg_dump -ErrorAction SilentlyContinue)) {
    $bin = Get-ChildItem "C:\Program Files\PostgreSQL" -Directory -ErrorAction SilentlyContinue |
        Sort-Object Name -Descending | ForEach-Object { Join-Path $_.FullName "bin" } |
        Where-Object { Test-Path (Join-Path $_ "pg_dump.exe") } | Select-Object -First 1
    if ($bin) { $env:PATH = "$bin;$env:PATH" } else { throw "pg_dump not found. Add PostgreSQL's bin folder to PATH." }
}
$root = Split-Path $PSScriptRoot -Parent
$envFile = Join-Path $root ".env"
$cfg = @{}
Get-Content $envFile | Where-Object { $_ -match "^\s*[A-Z_]+=" } | ForEach-Object {
    $k, $v = $_ -split "=", 2
    $cfg[$k.Trim()] = $v.Trim()
}

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$dir = Join-Path (Join-Path $root $Out) "campus-$stamp"
New-Item -ItemType Directory -Force $dir | Out-Null

$env:PGPASSWORD = $cfg["POSTGRES_PASSWORD"]
& pg_dump --host $cfg["POSTGRES_HOST"] --port $cfg["POSTGRES_PORT"] --username $cfg["POSTGRES_USER"] `
    --format custom --file (Join-Path $dir "campus.dump") $cfg["POSTGRES_DB"]
if ($LASTEXITCODE -ne 0) { throw "pg_dump failed" }

$uploads = Join-Path $root "uploads"
if (Test-Path $uploads) { Copy-Item $uploads (Join-Path $dir "uploads") -Recurse }

$size = [math]::Round((Get-ChildItem $dir -Recurse | Measure-Object Length -Sum).Sum / 1MB, 2)
Write-Host "Backup written to $dir ($size MB)"

if ($Encrypt) {
    & (Join-Path $PSScriptRoot "backup-crypt.ps1") -Encrypt $dir
}
