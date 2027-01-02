\set ON_ERROR_STOP on
BEGIN;
\i /opt/verity/store.sql
COMMIT;
ANALYZE;

