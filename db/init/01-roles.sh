#!/bin/sh
# Runs once, when the db volume is first initialised (as the bootstrap
# superuser). Creates least-privilege roles:
#   cachai_owner  owns the cachai database/schema; used only by `migrate`
#   cachai_app    DML only (grants are applied by migrate.py); used by the API
#   umami         owns the separate umami database
# The superuser (POSTGRES_USER) is only for administration and backups.
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -v owner_pw="$CACHAI_OWNER_PASSWORD" -v app_pw="$CACHAI_APP_PASSWORD" -v umami_pw="$UMAMI_DB_PASSWORD" <<'SQL'
CREATE ROLE cachai_owner LOGIN PASSWORD :'owner_pw' NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
CREATE ROLE cachai_app   LOGIN PASSWORD :'app_pw'   NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION CONNECTION LIMIT 20;
CREATE ROLE umami        LOGIN PASSWORD :'umami_pw' NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION CONNECTION LIMIT 20;
CREATE DATABASE cachai OWNER cachai_owner;
CREATE DATABASE umami  OWNER umami;
REVOKE ALL ON DATABASE cachai FROM PUBLIC;
REVOKE ALL ON DATABASE umami  FROM PUBLIC;
GRANT CONNECT ON DATABASE cachai TO cachai_owner, cachai_app;
GRANT CONNECT ON DATABASE umami TO umami;
\c cachai
-- PG15+: public schema belongs to the database owner; nobody else may create.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO cachai_app;
-- Tables migrate.py creates later are readable/writable by the app role.
ALTER DEFAULT PRIVILEGES FOR ROLE cachai_owner IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO cachai_app;
ALTER DEFAULT PRIVILEGES FOR ROLE cachai_owner IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO cachai_app;
SQL
