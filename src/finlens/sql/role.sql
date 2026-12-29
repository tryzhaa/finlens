-- The login used to answer questions. It reads invoices and nothing personal.
-- The password is for a local database only; set another one before any shared deployment.
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'finlens_ask') THEN
        CREATE ROLE finlens_ask LOGIN PASSWORD 'finlens_ask';
    END IF;
END $$;
ALTER ROLE finlens_ask SET statement_timeout = '3s';
ALTER ROLE finlens_ask SET default_transaction_read_only = on;
