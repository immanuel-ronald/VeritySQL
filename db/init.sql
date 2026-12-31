CREATE EXTENSION IF NOT EXISTS vector;
\getenv reader_password READER_PASSWORD
CREATE ROLE verity_reader LOGIN PASSWORD :'reader_password';
ALTER ROLE verity_reader SET default_transaction_read_only = on;
ALTER ROLE verity_reader SET statement_timeout = '5s';
REVOKE CREATE, TEMPORARY ON DATABASE veritysql FROM PUBLIC;
CREATE SCHEMA analytics;
GRANT USAGE ON SCHEMA analytics TO verity_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA analytics GRANT SELECT ON TABLES TO verity_reader;
