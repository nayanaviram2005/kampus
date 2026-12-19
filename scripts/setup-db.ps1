# One-time database setup for local development (native PostgreSQL).
# Reads the app role, database and password from .env, then asks psql to create them.
# psql will prompt for the postgres superuser password; it is typed in your own terminal
# and is never stored or passed on the command line.
param(
  [string]$PsqlPath = "C:\Program Files\PostgreSQL\18\bin\psql.exe",
  [string]$SuperUser = "postgres"
)

$root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $root ".env"
if (-not (Test-Path $envFile)) { throw ".env not found. Copy .env.example to .env first." }

$cfg = @{}
Get-Content $envFile | ForEach-Object {
  if ($_ -match '^\s*([A-Z_]+)\s*=\s*(.*)$') { $cfg[$Matches[1]] = $Matches[2] }
}

& $PsqlPath -h $cfg.POSTGRES_HOST -p $cfg.POSTGRES_PORT -U $SuperUser -d postgres `
  -v ON_ERROR_STOP=1 `
  -v "app_user=$($cfg.POSTGRES_USER)" `
  -v "app_db=$($cfg.POSTGRES_DB)" `
  -v "pw=$($cfg.POSTGRES_PASSWORD)" `
  -f (Join-Path $root "db\setup.sql")

if ($LASTEXITCODE -eq 0) { Write-Host "Database ready." } else { Write-Host "Setup failed." }
