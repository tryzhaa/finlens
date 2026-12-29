CREATE EXTENSION IF NOT EXISTS vector SCHEMA public;

-- One row per distinct file content.
CREATE TABLE IF NOT EXISTS documents (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    file_hash      text NOT NULL UNIQUE,
    pages          int NOT NULL,
    status         text NOT NULL CHECK (status IN ('extracted', 'failed')),
    model          text NOT NULL,
    prompt_version text NOT NULL
);

-- One row per arrival. The same file received twice is what duplicate detection looks for.
CREATE TABLE IF NOT EXISTS receipts (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id bigint NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    filename    text NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE receipts DROP CONSTRAINT IF EXISTS receipts_document_id_filename_key;

CREATE TABLE IF NOT EXISTS invoices (
    document_id  bigint PRIMARY KEY REFERENCES documents (id) ON DELETE CASCADE,
    number       text NOT NULL,
    vendor       text NOT NULL,
    vendor_gstin text,
    issue_date   date NOT NULL,
    due_date     date NOT NULL,
    currency     text NOT NULL,
    subtotal     numeric(14, 2) NOT NULL,
    cgst         numeric(14, 2) NOT NULL,
    sgst         numeric(14, 2) NOT NULL,
    igst         numeric(14, 2) NOT NULL,
    total        numeric(14, 2) NOT NULL,
    bank_account text,
    po_number    text
);

-- "approved", "queued" or "rejected". Questions never see a rejected one.
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS status text NOT NULL DEFAULT 'approved';

-- Originals behind the placeholders. The read-only role for questions must not be granted this table.
CREATE TABLE IF NOT EXISTS pii (
    document_id bigint NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    token       text NOT NULL,
    kind        text NOT NULL,
    value       text NOT NULL,
    PRIMARY KEY (document_id, token)
);

-- One chunk per page, masked, for search.
CREATE TABLE IF NOT EXISTS pages (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id bigint NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    page        int NOT NULL,
    text        text NOT NULL,
    embedding   vector(768) NOT NULL,
    UNIQUE (document_id, page)
);

CREATE TABLE IF NOT EXISTS purchase_orders (
    number text PRIMARY KEY,
    vendor text NOT NULL,
    total  numeric(14, 2) NOT NULL
);

-- The exception queue. One row per arrival that code would not approve on its own.
CREATE TABLE IF NOT EXISTS reviews (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    file_hash  text NOT NULL,
    filename   text NOT NULL,
    reasons    text[] NOT NULL,
    status     text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    reviewer   text,
    decided_at timestamptz
);

ALTER TABLE reviews ADD COLUMN IF NOT EXISTS uploader text NOT NULL DEFAULT 'system';
ALTER TABLE reviews ADD COLUMN IF NOT EXISTS payload jsonb;  -- a purchase order waiting to be accepted

-- Append only: the triggers refuse every change.
CREATE TABLE IF NOT EXISTS audit_log (
    id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at        timestamptz NOT NULL DEFAULT now(),
    actor     text NOT NULL,
    event     text NOT NULL,
    file_hash text,
    detail    jsonb NOT NULL
);
CREATE OR REPLACE FUNCTION audit_is_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'the audit log is append only';
END $$;
CREATE OR REPLACE TRIGGER audit_rows BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_is_append_only();
CREATE OR REPLACE TRIGGER audit_truncate BEFORE TRUNCATE ON audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION audit_is_append_only();

-- The status column arrived with 'approved' as its default. Put right any row that no one approved.
UPDATE invoices i SET status = CASE WHEN EXISTS (SELECT 1 FROM reviews r WHERE r.file_hash = d.file_hash
                                                 AND r.status = 'pending') THEN 'queued' ELSE 'rejected' END
FROM documents d
WHERE d.id = i.document_id AND i.status = 'approved'
  AND EXISTS (SELECT 1 FROM reviews r WHERE r.file_hash = d.file_hash AND r.status IN ('pending', 'rejected'))
  AND NOT EXISTS (SELECT 1 FROM reviews r WHERE r.file_hash = d.file_hash AND r.status = 'approved')
  AND NOT EXISTS (SELECT 1 FROM audit_log a WHERE a.file_hash = d.file_hash
                  AND a.event IN ('approved', 'review_approved'));
