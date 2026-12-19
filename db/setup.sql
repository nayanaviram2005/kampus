-- Creates the application role and database. Run once, as the postgres superuser:
--   scripts\setup-db.ps1
-- The password is passed in as the psql variable :pw and never stored in this file.

SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'app_user', :'pw')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'app_user')
\gexec

SELECT format('ALTER ROLE %I PASSWORD %L', :'app_user', :'pw')
WHERE EXISTS (SELECT FROM pg_roles WHERE rolname = :'app_user')
\gexec

SELECT format('CREATE DATABASE %I OWNER %I', :'app_db', :'app_user')
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = :'app_db')
\gexec
