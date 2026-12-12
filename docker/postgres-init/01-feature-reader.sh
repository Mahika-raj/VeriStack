#!/bin/bash
# Creates a least-privilege role used only to run user-defined feature SQL.
# Runs once, when the Postgres volume is first initialised.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
     -v reader_pw="$FEATURE_READER_PASSWORD" -v db="$POSTGRES_DB" <<'EOSQL'
CREATE ROLE veristack_reader LOGIN PASSWORD :'reader_pw';
ALTER ROLE veristack_reader SET default_transaction_read_only = on;
ALTER ROLE veristack_reader SET statement_timeout = '15s';
REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db" TO veristack_reader;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO veristack_reader;
-- SELECT on the source tables (events, labels) is granted by the Alembic migration.
EOSQL
