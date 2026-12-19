# Restore a backup made by backup-db.ps1.
#
# Rehearsal (default, safe): loads the backup into a scratch schema "restore_test" next to the live
# data, prints row counts of both so you can compare, then drops the scratch schema. Needs no
# special database rights, so it can run on any day without risk to live data.
#   .\scripts\restore-db.ps1 -From backups\campus-20261206-120000
#
# Real restore (replaces live tables with the backup; stop the API and the worker first):
#   .\scripts\restore-db.ps1 -From backups\campus-... -Live -Force
param(
    [Parameter(Mandatory = $true)][string]$From,
    [switch]$Live,
    [switch]$Force,
    [switch]$Keep
)

$ErrorActionPreference = "Stop"

# PostgreSQL's tools are often not on PATH on Windows; look in the usual install folder.
if (-not (Get-Command pg_restore -ErrorAction SilentlyContinue)) {
    $bin = Get-ChildItem "C:\Program Files\PostgreSQL" -Directory -ErrorAction SilentlyContinue |
        Sort-Object Name -Descending | ForEach-Object { Join-Path $_.FullName "bin" } |
        Where-Object { Test-Path (Join-Path $_ "pg_restore.exe") } | Select-Object -First 1
    if ($bin) { $env:PATH = "$bin;$env:PATH" } else { throw "pg_restore not found. Add PostgreSQL's bin folder to PATH." }
}
$root = Split-Path $PSScriptRoot -Parent
$cfg = @{}
Get-Content (Join-Path $root ".env") | Where-Object { $_ -match "^\s*[A-Z_]+=" } | ForEach-Object {
    $k, $v = $_ -split "=", 2
    $cfg[$k.Trim()] = $v.Trim()
}
$env:PGPASSWORD = $cfg["POSTGRES_PASSWORD"]
$conn = @("--host", $cfg["POSTGRES_HOST"], "--port", $cfg["POSTGRES_PORT"], "--username", $cfg["POSTGRES_USER"])
$db = $cfg["POSTGRES_DB"]
$dump = Join-Path $From "campus.dump"
if (-not (Test-Path $dump)) { throw "No campus.dump in $From" }

function Count-Rows($schema) {
    $q = "SELECT 'students=' || (SELECT count(*) FROM $schema.student) || ' requests=' || (SELECT count(*) FROM $schema.request) || ' audit=' || (SELECT count(*) FROM $schema.audit_log)"
    (& psql @conn --dbname $db --tuples-only --no-align --command $q).Trim()
}

if ($Live) {
    if (-not $Force) { throw "This replaces the live data. Pass -Force if you mean it." }
    & pg_restore @conn --clean --if-exists --no-owner --dbname $db $dump
    if ($LASTEXITCODE -ne 0) { throw "pg_restore failed" }
    $photos = Join-Path $From "uploads"
    if (Test-Path $photos) { Copy-Item $photos (Join-Path $root "uploads") -Recurse -Force }
    Write-Host "Live data restored: $(Count-Rows 'public')"
    return
}

# Rehearsal: replay the dump's SQL with "public." rewritten to the scratch schema.
$scratch = "restore_test"
& psql @conn --dbname $db --quiet --command "DROP SCHEMA IF EXISTS $scratch CASCADE; CREATE SCHEMA $scratch;"
$sql = & pg_restore --no-owner --schema=public --file=- $dump
if ($LASTEXITCODE -ne 0) { throw "could not read the backup" }
$sql = $sql -replace "(?m)^CREATE SCHEMA public;", "" -replace "\bpublic\.", "$scratch." `
    -replace "set_config\('search_path', '', false\)", "set_config('search_path', '$scratch', false)"
$sqlFile = New-TemporaryFile
try {
    Set-Content -Path $sqlFile -Value $sql -Encoding utf8
    & psql @conn --dbname $db --quiet --set ON_ERROR_STOP=1 --file $sqlFile 2>&1 | Where-Object { $_ -match "ERROR" } | ForEach-Object { throw $_ }
    Write-Host "live    : $(Count-Rows 'public')"
    Write-Host "restored: $(Count-Rows $scratch)"
} finally {
    Remove-Item $sqlFile -ErrorAction SilentlyContinue
    if (-not $Keep) { & psql @conn --dbname $db --quiet --command "DROP SCHEMA IF EXISTS $scratch CASCADE;" }
}
