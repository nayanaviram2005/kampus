#Requires -RunAsAdministrator
# One-time database setup for when the postgres superuser password is unknown.
#
# What it does, in order:
#   1. Backs up pg_hba.conf (Postgres's login rules).
#   2. Temporarily lets 127.0.0.1 and ::1 log in without a password, and restarts Postgres.
#   3. Creates the app role and database from .env (db\setup.sql). It does NOT read or change
#      the postgres superuser password.
#   4. ALWAYS restores the original pg_hba.conf and restarts Postgres, even if a step fails.
#
# While step 2 is active, any program on this computer could log in as superuser, so the
# window is kept to a few seconds. Run it from an Administrator PowerShell.
param(
  [string]$PgDir = "C:\Program Files\PostgreSQL\18",
  [string]$Service = "postgresql-x64-18"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$hba = Join-Path $PgDir "data\pg_hba.conf"
$backup = "$hba.campus-backup"
$psql = Join-Path $PgDir "bin\psql.exe"
$isReady = Join-Path $PgDir "bin\pg_isready.exe"

if (Test-Path $backup) {
  throw "Found $backup from an earlier run. Copy it over pg_hba.conf, delete it, restart $Service, then run this again."
}

$cfg = @{}
Get-Content (Join-Path $root ".env") | ForEach-Object {
  if ($_ -match '^\s*([A-Z_]+)\s*=\s*(.*)$') { $cfg[$Matches[1]] = $Matches[2] }
}

function Restart-AndWait {
  Restart-Service $Service -Force
  for ($i = 0; $i -lt 30; $i++) {
    & $isReady -h 127.0.0.1 -p $cfg.POSTGRES_PORT -q
    if ($LASTEXITCODE -eq 0) { return }
    Start-Sleep -Seconds 1
  }
  throw "Postgres did not come back within 30 seconds."
}

Copy-Item $hba $backup
try {
  $open = Get-Content $hba | ForEach-Object {
    if ($_ -match '^\s*host\s+\S+\s+\S+\s+(127\.0\.0\.1/32|::1/128)\s') {
      $_ -replace '\b(scram-sha-256|md5|password)\b', 'trust'
    } else { $_ }
  }
  Set-Content -Path $hba -Value $open -Encoding ascii
  Restart-AndWait

  & $psql -h 127.0.0.1 -p $cfg.POSTGRES_PORT -U postgres -d postgres -w `
    -v ON_ERROR_STOP=1 `
    -v "app_user=$($cfg.POSTGRES_USER)" `
    -v "app_db=$($cfg.POSTGRES_DB)" `
    -v "pw=$($cfg.POSTGRES_PASSWORD)" `
    -f (Join-Path $root "db\setup.sql")
  if ($LASTEXITCODE -ne 0) { throw "psql failed (exit $LASTEXITCODE)." }
  Write-Host "Database ready."
}
finally {
  Copy-Item $backup $hba -Force
  Remove-Item $backup -Force
  Restart-AndWait
  Write-Host "Original pg_hba.conf restored; password logins are required again."
}
